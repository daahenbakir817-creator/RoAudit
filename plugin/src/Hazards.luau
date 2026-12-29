--!nonstrict
--!optimize 2
-- Hidden code in free models, and saves that can overwrite progress. Mirrors src/roaudit/hazards.py.

local Flow = require("./Flow")

type Node = any
type Set = { [any]: any }

local set, strip, walk = Flow.set, Flow.strip, Flow.walk
local resolve, service, place, globalName = Flow.resolve, Flow.service, Flow.place, Flow.globalName

local Hazards = {}

local SECRET = set("require loadstring getfenv")
local REVERSED = set("eriuqer gnirtsdaol vnefteg")
local STORES = set("GetDataStore GetOrderedDataStore GetGlobalDataStore")
local LOOPS = set("While Repeat NumericFor GenericFor")
local MIN_GAP = 150

-- Hidden code ---------------------------------------------------------------------

-- "literal" for a number, "computed" for arithmetic that hides one.
local function assetNumber(expr: Node): string?
	expr = resolve(expr)
	if expr.kind == "Number" then
		return "literal"
	end
	local pending, numbers = { expr }, 0
	while #pending > 0 do
		local part = resolve(table.remove(pending))
		local op = part.op
		if part.kind == "Binary" and (op == "+" or op == "-" or op == "*" or op == "/" or op == "//") then
			table.insert(pending, part.left)
			table.insert(pending, part.right)
		elseif part.kind == "Number" then
			numbers += 1
		else
			return nil
		end
	end
	return if numbers > 0 then "computed" else nil
end

local function unescape(raw: string): string
	raw = string.gsub(raw, "\\x(%x%x)", function(hex)
		return string.char(tonumber(hex, 16) :: number)
	end)
	raw = string.gsub(raw, "\\u{(%x+)}", function(hex)
		local code = tonumber(hex, 16) :: number
		return if code < 128 then string.char(code) else "?"
	end)
	return (string.gsub(raw, "\\(%d%d?%d?)", function(digits)
		local code = tonumber(digits) :: number
		return if code < 256 then string.char(code) else "?"
	end))
end

function Hazards.hidden(chunk, changed: Set, emit: (string, Node, { [string]: any }?) -> ())
	local source, starts = chunk.source, chunk.starts
	local at = 1
	while true do
		local from, to = string.find(source, "[ \t]+", at)
		if not from then
			break
		end
		at = to + 1
		if to - from + 1 >= MIN_GAP then
			local index = table.find(starts, to + 1)
			if index and index < chunk.count then
				local line, column = chunk.locate(to + 1)
				local size = #chunk.texts[index]
				emit(
					"RA502",
					{ line = line, column = column, endLine = line, endColumn = column + size - 1 },
					{ subject = "code far to the right" }
				)
				break
			end
		end
	end
	for _, text in chunk.byKind.String or {} do
		if REVERSED[text.value] or (text.escaped and SECRET[unescape(text.value)]) then
			emit("RA502", text, { subject = "disguised name" })
			break
		end
	end
	local function isEnvironment(expr: Node): boolean
		expr = resolve(expr)
		return expr.kind == "Call" and globalName(expr.func, changed) == "getfenv"
	end
	for _, call in chunk.byKind.Call or {} do
		local target = resolve(call.func)
		if
			(target.kind == "Index" or (target.kind == "Member" and SECRET[target.name]))
			and isEnvironment(target.object)
		then
			emit("RA502", call, { subject = "disguised call" })
			break
		end
	end
	local computed = false
	for _, call in chunk.byKind.Call or {} do
		if #call.args == 1 and globalName(call.func, changed) == "require" then
			local kind = assetNumber(call.args[1])
			if kind == "literal" then
				emit("RA503", call)
			elseif kind == "computed" and not computed then
				computed = true
				emit("RA502", call, { subject = "computed asset ID" })
			end
		end
	end
end

-- Loads and saves -------------------------------------------------------------------

local function owner(node: Node): Node?
	local parent = node.parent
	while parent and parent.kind ~= "Function" do
		parent = parent.parent
	end
	return parent
end

local function rootOf(expr: Node): Node?
	expr = strip(expr)
	while expr.kind == "Member" or expr.kind == "Index" or expr.kind == "MethodCall" do
		expr = strip(expr.object)
	end
	return if expr.kind == "Name" then expr else nil
end

-- The branch a success flag decides: statement, condition index, runs on success.
local function polarity(read: Node): (Node?, number, boolean)
	local node, positive = read, true
	while true do
		local parent = node.parent
		if not parent then
			return nil, 0, false
		elseif parent.kind == "Paren" or (parent.kind == "Binary" and (parent.op == "and" or parent.op == "or")) then
			node = parent
		elseif parent.kind == "Unary" and parent.op == "not" then
			node, positive = parent, not positive
		elseif parent.kind == "Binary" and (parent.op == "==" or parent.op == "~=") then
			local other = strip(if parent.left == node then parent.right else parent.left)
			if other.kind ~= "Constant" or other.value == "nil" then
				return nil, 0, false
			end
			if (other.value == "true") ~= (parent.op == "==") then
				positive = not positive
			end
			node = parent
		elseif parent.kind == "If" and table.find(parent.conds, node) then
			return parent, table.find(parent.conds, node) :: number, positive
		else
			return nil, 0, false
		end
	end
end

local function isLogging(name: any): boolean
	if type(name) ~= "string" then
		return false
	end
	local lower = string.lower(name)
	return lower == "print" or lower == "warn" or lower == "debug" or lower == "info"
		or string.find(lower, "^log[%w_]*$") ~= nil
end

-- False when a failure branch only logs, returns nothing or falls back to other values.
local function handlesFailure(block: Node): boolean
	for _, stat in block.body do
		if stat.kind == "CallStat" then
			local func = if stat.call.kind == "Call" then strip(stat.call.func) else stat.call
			if not isLogging(func.name) then
				return true
			end
		elseif stat.kind == "Return" or stat.kind == "Assign" then
			for _, value in stat.values do
				local kind = strip(value).kind
				if kind == "Constant" or kind == "String" or (kind == "Number" and stat.kind == "Assign") then
					return true
				end
			end
		elseif stat.kind ~= "LocalStat" then
			return true
		end
	end
	return false
end

local function isTrue(expr: Node): boolean
	return expr.kind == "Constant" and expr.value == "true"
end

local function marksSuccess(func: Node?, chunk): boolean
	for _, stat in chunk.byKind.Assign or {} do
		if owner(stat) == func then
			for _, value in stat.values do
				if isTrue(value) then
					return true
				end
			end
		end
	end
	for _, call in chunk.byKind.MethodCall or {} do
		if call.name == "SetAttribute" and owner(call) == func then
			for _, arg in call.args do
				if isTrue(arg) then
					return true
				end
			end
		end
	end
	return false
end

-- `ok and saved or default` chooses starting values.
local function isFallback(read: Node): boolean
	local node, seenOr = read, false
	while node.parent.kind == "Paren" or node.parent.kind == "Binary" do
		node = node.parent
		if node.kind == "Binary" then
			if node.op ~= "and" and node.op ~= "or" then
				return false
			end
			seenOr = seenOr or node.op == "or"
		end
	end
	local parent = node.parent
	if parent.kind == "IfExpr" then
		return parent.parts[1] == node
	end
	return seenOr and (parent.kind == "LocalStat" or parent.kind == "Assign" or parent.kind == "Return")
end

local function failureIgnored(stat: Node, ok: any): boolean
	local parent = stat.parent
	while parent and parent.kind ~= "Function" do
		if LOOPS[parent.kind] then
			return false -- Probably tries again.
		end
		parent = parent.parent
	end
	for _, read in ok.reads do
		local decision, index, positive = polarity(read)
		if not decision then
			local call = read.parent
			if call.kind == "Call" and (call.func.name == "print" or call.func.name == "warn") then
				continue
			end
			if isFallback(read) then
				continue
			end
			return false
		end
		if positive then
			for i = index + 1, #decision.blocks do
				if handlesFailure(decision.blocks[i]) then
					return false
				end
			end
		elseif handlesFailure(decision.blocks[index]) then
			return false
		end
	end
	return true
end

local function onlyOnSuccess(stat: Node, ok: any): boolean
	local child, parent = stat, stat.parent
	while parent and parent.kind ~= "Function" do
		for _, read in ok.reads do
			local decision, index, positive = polarity(read)
			if decision then
				if parent == decision and positive and child == decision.blocks[index] then
					return true
				end
				if parent.kind == "Block" and not positive then
					local at, own = table.find(parent.body, decision), table.find(parent.body, child)
					local body = decision.blocks[index].body
					if at and own and at < own and #body > 0 and body[#body].kind == "Return" then
						return true
					end
				end
			end
		end
		child, parent = parent, parent.parent
	end
	return false
end

local CHECKS = set("type typeof pcall xpcall next")

function Hazards.unsafeLoads(chunk, changed: Set, functions, emit: (Node) -> ())
	local calls = chunk.byKind.MethodCall or {}
	local usesStores = false
	for _, call in calls do
		usesStores = usesStores or STORES[call.name] == true
	end
	if not usesStores then
		return
	end
	local writes: { [string]: { Node } } = {}
	for _, call in calls do
		if (call.name == "SetAsync" or call.name == "UpdateAsync") and #call.args >= 2 then
			if call.name == "UpdateAsync" then
				local update = functions.find(call.args[2])
				if not update or (update.params[1] and #update.params[1].reads > 0) then
					continue -- It looks at the stored value first.
				end
			end
			local key = place(call.object)
			if key then
				writes[key] = writes[key] or {}
				table.insert(writes[key], call)
			end
		end
	end
	if not next(writes) then
		return
	end

	-- The save tests something. Does a failed load leave it empty?
	local function filledOnlyAfterSuccess(root: Node, loader: Node?, ok: any): boolean
		local any = false
		for _, stat in chunk.byKind.Assign or {} do
			if owner(stat) == loader then
				for index, target in stat.targets do
					local own = rootOf(target)
					if own and own.name == root.name and (own.binding == root.binding or root.name == "self") then
						local given = stat.values[index]
						if not (given and given.kind == "Constant" and given.value == "nil") then
							any = true
							if not onlyOnSuccess(stat, ok) then
								return false
							end
						end
					end
				end
			end
		end
		-- Nothing in the loader fills it, so the test belongs to something this script cannot explain.
		return true
	end

	local function stops(cond: Node, store: string, saver: Node?, loader: Node?, ok: any): boolean
		local pending = { cond }
		while #pending > 0 do
			local test = strip(table.remove(pending))
			if test.kind == "Unary" then
				table.insert(pending, test.operand)
				continue
			elseif test.kind == "Binary" then
				table.insert(pending, test.left)
				table.insert(pending, test.right)
				continue
			elseif test.kind == "Constant" or test.kind == "Number" or test.kind == "String" or place(test) == store then
				continue
			end
			local value = resolve(test)
			if value.kind == "Table" or value.kind == "Constant" then
				continue
			elseif value.kind == "Call" then
				local name = globalName(value.func, changed)
				if name and CHECKS[name] then
					continue
				end
			end
			local root = rootOf(value)
			if not root then
				return true
			end
			if service(root, changed) or root.name == "script" or root.name == "game" then
				continue
			end
			if saver and root.binding and root.name ~= "self" and table.find(saver.params, root.binding) then
				if value.kind == "MethodCall" then
					return true -- Such as player:GetAttribute("Loaded").
				end
				continue
			end
			if filledOnlyAfterSuccess(root, loader, ok) then
				return true
			end
		end
		return false
	end

	local function guarded(write: Node, store: string, loader: Node?, ok: any): boolean
		local saver = owner(write)
		while saver and saver.parent.kind == "Call" do
			local name = globalName(saver.parent.func, changed)
			if name ~= "pcall" and name ~= "xpcall" then
				break
			end
			saver = owner(saver)
		end
		local child, parent = write, write.parent
		while parent and parent ~= saver do
			if parent.kind == "If" then
				for _, cond in parent.conds do
					if stops(cond, store, saver, loader, ok) then
						return true
					end
				end
			elseif parent.kind == "Block" then
				for _, stat in parent.body do
					if stat == child then
						break
					end
					if stat.kind == "If" then
						local leaves = false
						for _, block in stat.blocks do
							local last = block.body[#block.body]
							leaves = leaves or (last ~= nil and (last.kind == "Return" or last.kind == "Continue"))
						end
						if leaves then
							for _, cond in stat.conds do
								if stops(cond, store, saver, loader, ok) then
									return true
								end
							end
						end
					end
				end
			end
			child, parent = parent, parent.parent
		end
		return false
	end

	for _, stat in chunk.byKind.LocalStat or {} do
		local attempt = if stat.values[1] then strip(stat.values[1]) else nil
		if not attempt or attempt.kind ~= "Call" or #attempt.args == 0 then
			continue
		end
		local caller = globalName(attempt.func, changed)
		if caller ~= "pcall" and caller ~= "xpcall" then
			continue
		end
		local body = strip(attempt.args[1])
		local load, store
		if body.kind == "Function" then
			walk(body, function(node)
				if node.kind == "MethodCall" and node.name == "GetAsync" and (not load or node.first < load.first) then
					load = node
				end
				return false
			end)
			store = if load then place(load.object) else nil
		elseif body.kind == "Member" and body.name == "GetAsync" then
			load, store = attempt, place(body.object)
		end
		if not load or not store or not writes[store] then
			continue
		end
		local ok, loader = stat.locals[1], owner(stat)
		if failureIgnored(stat, ok) and not marksSuccess(loader, chunk) then
			for _, write in writes[store] do
				if not guarded(write, store, loader, ok) then
					emit(load)
					break
				end
			end
		end
	end
end

return Hazards
