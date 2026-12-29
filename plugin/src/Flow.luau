--!nonstrict
--!optimize 2
-- Conservative reasoning about names, callbacks and guards. Mirrors src/roaudit/flow.py.

local Syntax = require("./Syntax")
local eachChild = Syntax.eachChild

type Node = any
type Set = { [any]: any }

local Flow = {}

local function set(words: string): Set
	local result = {}
	for word in string.gmatch(words, "%S+") do
		result[word] = true
	end
	return result
end
Flow.set = set

local CONNECT = set("Connect ConnectParallel connect")
Flow.CONNECT = CONNECT
local NON_NIL_METHODS = set("GetDescendants GetChildren Clone GetService Connect ConnectParallel connect")

local function strip(node: Node): Node
	while node.kind == "Paren" do
		node = node.expr
	end
	return node
end
Flow.strip = strip

-- Visits everything under a node. The callback returns true to skip a subtree.
local function walk(root: Node, visit: (Node) -> boolean?)
	local stack = { root }
	while #stack > 0 do
		local node = table.remove(stack)
		if not visit(node) then
			eachChild(node, function(child)
				table.insert(stack, child)
			end)
		end
	end
end
Flow.walk = walk

-- Visits one function without its nested functions.
local function scope(func: Node, visit: (Node) -> ())
	walk(func.body, function(node)
		if node.kind == "Function" then
			return true
		end
		visit(node)
		return false
	end)
end
Flow.scope = scope

local function globalName(expr: Node, changed: Set): string?
	expr = strip(expr)
	if expr.kind == "Name" and not expr.binding and not changed[expr.name] then
		return expr.name
	end
	return nil
end
Flow.globalName = globalName

function Flow.changedGlobals(chunk): Set
	local changed = {}
	local function add(target: Node)
		if target.kind == "Name" and not target.binding then
			changed[target.name] = true
		end
	end
	for _, stat in chunk.byKind.Assign or {} do
		for _, target in stat.targets do
			add(target)
		end
	end
	for _, kind in { "CompoundAssign", "FunctionStat" } do
		for _, stat in chunk.byKind[kind] or {} do
			add(stat.target)
		end
	end
	return changed
end

local function resolve(expr: Node): Node
	for _ = 1, 16 do
		expr = strip(expr)
		if expr.kind ~= "Name" then
			break
		end
		local binding = expr.binding
		if not binding or binding.writes > 0 or not binding.init then
			break
		end
		expr = binding.init
	end
	return expr
end
Flow.resolve = resolve

local function service(expr: Node, changed: Set): string?
	expr = resolve(expr)
	local global = globalName(expr, changed)
	if global == "workspace" or global == "Workspace" then
		return "Workspace"
	end
	if expr.kind == "Member" and globalName(expr.object, changed) == "game" then
		return expr.name
	end
	if expr.kind == "MethodCall" and expr.name == "GetService" and #expr.args == 1 then
		local key = resolve(expr.args[1])
		if key.kind == "String" and globalName(expr.object, changed) == "game" then
			return key.value
		end
	end
	return nil
end
Flow.service = service

local function isInstanceNew(node: Node, changed: Set): boolean
	if node.kind ~= "Call" or #node.args == 0 then
		return false
	end
	local target = resolve(node.func)
	return target.kind == "Member" and target.name == "new" and globalName(target.object, changed) == "Instance"
end
Flow.isInstanceNew = isInstanceNew

function Flow.discarded(call: Node): boolean
	local parent = call.parent
	if parent.kind == "CallStat" then
		return true
	end
	if parent.kind == "LocalStat" then
		for _, binding in parent.locals do
			if binding.init == call and #binding.reads == 0 then
				return true
			end
		end
	end
	return false
end

local function nameKey(node: Node): string
	-- Every method has its own "self", which still means the same object.
	return `{node.name}#{if node.binding and node.name ~= "self" then node.binding.id else 0}`
end

-- A comparable key for a variable, field or slot, such as self.parts[id].
local function place(expr: Node): string?
	local path = {}
	while true do
		expr = strip(expr)
		if expr.kind == "Member" then
			table.insert(path, 1, expr.name)
		elseif expr.kind == "Index" then
			local key = strip(expr.key)
			if key.kind == "String" then
				table.insert(path, 1, key.value)
			elseif key.kind == "Number" then
				table.insert(path, 1, `[{key.text}]`)
			else
				local names = {}
				while key.kind == "Member" do
					table.insert(names, 1, key.name)
					key = strip(key.object)
				end
				if key.kind ~= "Name" then
					return nil
				end
				table.insert(path, 1, `[{nameKey(key)}.{table.concat(names, ".")}]`)
			end
		elseif expr.kind == "Name" then
			table.insert(path, 1, nameKey(expr))
			return table.concat(path, "\0")
		else
			return nil
		end
		expr = expr.object
	end
end
Flow.place = place

-- True after `if now - last < 1 then return end`, which skips most runs.
local function throttled(block: Node, child: Node): boolean
	for index = 1, math.min(#block.body, 12) do
		local stat = block.body[index]
		if stat == child then
			break
		end
		if stat.kind == "If" then
			local body = stat.blocks[1].body
			local cond = strip(stat.conds[1])
			if #body > 0 and body[#body].kind == "Return" and cond.kind == "Binary" then
				local op = cond.op
				if op == "<" or op == ">" or op == "<=" or op == ">=" then
					return true
				end
			end
		end
	end
	return false
end

-- True when no condition stands between a function and a node inside it.
local function alwaysRuns(node: Node, func: Node): boolean
	local child, parent = node, node.parent
	while parent do
		if parent == func then
			return true
		end
		if parent.kind == "If" and child ~= parent.conds[1] then
			return false
		elseif parent.kind == "IfExpr" and child ~= parent.parts[1] then
			return false
		elseif parent.kind == "Binary" and (parent.op == "and" or parent.op == "or") and child ~= parent.left then
			return false
		elseif parent.kind == "Block" and throttled(parent, child) then
			return false
		end
		child, parent = parent, parent.parent
	end
	return false
end
Flow.alwaysRuns = alwaysRuns

-- Which function a callback or call refers to, when only one can be meant.
function Flow.functions(chunk)
	local globals: { [string]: { Node } }, fields: { [string]: { any } } = {}, {}
	local function define(target: Node, value: Node)
		if target.kind == "Name" and not target.binding then
			globals[target.name] = globals[target.name] or {}
			table.insert(globals[target.name], value)
		elseif target.kind == "Member" then
			fields[target.name] = fields[target.name] or {}
			table.insert(fields[target.name], { owner = place(target.object), value = value })
		end
	end
	for _, stat in chunk.byKind.FunctionStat or {} do
		define(stat.target, stat.func)
	end
	for _, stat in chunk.byKind.Assign or {} do
		for index, target in stat.targets do
			define(target, stat.values[index] or stat)
		end
	end

	local self = {}
	local function field(owner: Node, name: string): Node?
		local options = fields[name]
		if not options or #options ~= 1 then
			return nil
		end
		local key = place(owner)
		if not key then
			return nil
		end
		local isSelf = string.find(key, "^self#%d+$") ~= nil
		return if isSelf or key == options[1].owner then options[1].value else nil
	end
	function self.find(expr: Node): Node?
		local found: Node? = resolve(expr)
		if found.kind == "Name" and not found.binding then
			local options = globals[found.name]
			found = if options and #options == 1 then options[1] else found
		elseif found.kind == "Member" then
			found = field(found.object, found.name) or found
		end
		return if found.kind == "Function" then found else nil
	end
	function self.called(node: Node): Node?
		if node.kind == "Call" then
			return self.find(node.func)
		elseif node.kind == "MethodCall" then
			local found = field(node.object, node.name)
			return if found and found.kind == "Function" then found else nil
		end
		return nil
	end
	local function spawnedBy(node: Node): Node?
		if node.kind ~= "Call" or #node.args == 0 then
			return nil
		end
		local func = strip(node.func)
		if func.kind == "Name" and not func.binding and func.name == "spawn" then
			return self.find(node.args[1])
		elseif func.kind == "Member" and func.object.kind == "Name" and func.object.name == "task" then
			if func.name == "delay" then
				return self.find(node.args[#node.args])
			elseif func.name == "spawn" or func.name == "defer" then
				return self.find(node.args[1])
			end
		end
		return nil
	end
	-- The given functions plus local helpers they call unconditionally, each once.
	-- With spawned, also functions handed to task.spawn, task.defer and task.delay.
	function self.reachable(roots: { Node }, spawned: boolean?): { Node }
		local order, seen = {}, {}
		for _, root in roots do
			if not seen[root] then
				seen[root] = true
				table.insert(order, root)
			end
		end
		local index = 1
		while index <= #order do
			local current = order[index]
			scope(current, function(node)
				local helper = self.called(node) or (if spawned then spawnedBy(node) else nil)
				if helper and not seen[helper] and alwaysRuns(node, current) then
					seen[helper] = true
					table.insert(order, helper)
				end
			end)
			index += 1
		end
		return order
	end
	return self
end

local function otherThanNil(cond: Node): string?
	for _, sides in { { cond.left, cond.right }, { cond.right, cond.left } } do
		local side = strip(sides[1])
		if side.kind == "Constant" and side.value == "nil" then
			return place(sides[2])
		end
	end
	return nil
end

-- The place a condition proves to be filled: `x` or `x ~= nil`.
local function present(cond: Node): string?
	cond = strip(cond)
	if cond.kind == "Binary" then
		return if cond.op == "~=" then otherThanNil(cond) else nil
	end
	return place(cond)
end

-- Recognizes code that runs once because it fills the variable that guards it.
function Flow.guards(changed: Set)
	local filled, returns, stopped = {}, {}, {}

	local function neverNil(value: Node): boolean
		value = resolve(value)
		local kind = value.kind
		if kind == "Table" or kind == "Function" or kind == "String" or kind == "Number" or kind == "Interp" then
			return true
		elseif kind == "Constant" then
			return value.value == "true"
		elseif kind == "MethodCall" then
			return (value.name == "WaitForChild" and #value.args == 1) or NON_NIL_METHODS[value.name] == true
		end
		return isInstanceNew(value, changed)
	end
	local function assigned(block: Node): Set
		if not filled[block] then
			local result = {}
			for _, stat in block.body do
				if stat.kind == "Assign" then
					for index, target in stat.targets do
						local value = stat.values[index]
						local key = place(target)
						if value and key and neverNil(value) then
							result[key] = true
						end
					end
				end
			end
			filled[block] = result
		end
		return filled[block]
	end
	-- `if x then return end ... x = value` leaves early on later runs.
	local function afterReturn(block: Node, child: Node): boolean
		if not returns[block] then
			local found = {}
			for index, stat in block.body do
				if stat.kind == "If" and #stat.blocks == 1 then
					local body = stat.blocks[1].body
					if #body > 0 and body[#body].kind == "Return" then
						local key = present(stat.conds[1])
						if key and not found[key] then
							found[key] = index
						end
					end
				end
			end
			local positions = {}
			if next(found) then
				for index, stat in block.body do
					positions[stat] = index
				end
			end
			returns[block] = { found = found, positions = positions }
		end
		local position = returns[block].positions[child]
		if not position then
			return false
		end
		for key, index in returns[block].found do
			if index < position and assigned(block)[key] then
				return true
			end
		end
		return false
	end
	-- Code after `connection:Disconnect()` in the same block is the last run.
	local function afterDisconnect(block: Node, child: Node): boolean
		if stopped[block] == nil then
			stopped[block] = false
			for _, stat in block.body do
				local call = if stat.kind == "CallStat" then stat.call else nil
				if call and call.kind == "MethodCall" and (call.name == "Disconnect" or call.name == "UnbindFromRenderStep") then
					stopped[block] = stat
					break
				end
			end
		end
		return stopped[block] ~= false and child.first > stopped[block].first
	end
	-- Does this branch run only while a place that is filled on the way is empty?
	local function fillsMissing(stat: Node, block: Node, known: Set): boolean
		local index = table.find(stat.blocks, block)
		for i = 1, math.min(index - 1, #stat.conds) do
			local key = present(stat.conds[i])
			if key and known[key] then
				return true
			end
		end
		if index <= #stat.conds then
			local pending = { stat.conds[index] }
			while #pending > 0 do
				local cond = strip(table.remove(pending))
				local key
				if cond.kind == "Binary" and (cond.op == "and" or cond.op == "or") then
					table.insert(pending, cond.left)
					table.insert(pending, cond.right)
				elseif cond.kind == "Unary" and cond.op == "not" then
					key = place(cond.operand)
				elseif cond.kind == "Binary" and cond.op == "==" then
					key = otherThanNil(cond)
				end
				if key and known[key] then
					return true
				end
			end
		end
		return false
	end

	return function(node: Node): boolean
		local child, parent, known = node, node.parent, {}
		while parent and parent.kind ~= "Function" do
			if parent.kind == "Block" then
				if afterReturn(parent, child) or afterDisconnect(parent, child) then
					return true
				end
				for key in assigned(parent) do
					known[key] = true
				end
			elseif parent.kind == "If" and child.kind == "Block" then
				if fillsMissing(parent, child, known) then
					return true
				end
			elseif parent.kind == "Binary" and parent.op == "or" and child == parent.right then
				local stat = parent.parent
				if stat.kind == "Assign" and #stat.targets == 1 and #stat.values == 1 then
					local left = place(parent.left)
					if left and left == place(stat.targets[1]) then
						return true
					end
				end
			end
			child, parent = parent, parent.parent
		end
		return false
	end
end

return Flow
