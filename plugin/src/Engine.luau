--!nonstrict
--!optimize 2
-- Reviews a list of scripts and joins results that need several files. Mirrors src/roaudit/engine.py.

local Flow = require("./Flow")
local Rules = require("./Rules")
local Syntax = require("./Syntax")

local strip = Flow.strip

export type Item = {
	key: any, -- anything that identifies the script to the caller
	names: { string }, -- instance names from the root
	side: string, -- "client", "server", "plugin" or ""
	isModule: boolean, -- true for a ModuleScript
	source: string,
}
export type Finding = {
	rule: string,
	item: Item,
	line: number,
	column: number,
	endLine: number,
	endColumn: number,
	target: Item?,
	targetLine: number?,
	score: number?,
	subject: string?,
	scope: number?, -- line of the handler a finding belongs to
}
export type Options = {
	limit: number?,
	rooted: boolean?, -- true when names start at the game's services
	mergeCopies: boolean?,
	disabled: { [string]: boolean }?,
	step: ((done: number, total: number) -> boolean?)?, -- return true to stop
}

local Engine = {}
Engine.DEFAULT_LIMIT = 40
Engine.MAX_BYTES = 2 * 1024 * 1024
Engine.MIN_COPIES = 3

local function eager(call): boolean
	local child, parent = call, call.parent
	while parent do
		local kind = parent.kind
		if
			kind == "If" or kind == "IfExpr" or kind == "Function" or kind == "While" or kind == "Repeat"
			or kind == "NumericFor" or kind == "GenericFor"
		then
			return false
		end
		if kind == "Binary" and (parent.op == "and" or parent.op == "or") and child == parent.right then
			return false
		end
		child, parent = parent, parent.parent
	end
	return true
end

-- Module paths ---------------------------------------------------------------------

local function moduleIndex(items: { Item }, rooted: boolean)
	local byName: { [string]: { Item } } = {}
	for _, item in items do
		local key = table.concat(item.names, "\0")
		byName[key] = byName[key] or {}
		table.insert(byName[key], item)
	end

	local function extend(base: { string }, part: string): { string }
		local result = table.clone(base)
		table.insert(result, part)
		return result
	end
	local function parentOf(base: { string }): { string }?
		if #base == 0 then
			return nil
		end
		local result = table.clone(base)
		table.remove(result)
		return result
	end

	local function path(origin: { string }?, expr, changed, depth: number): { string }?
		if depth >= 48 then
			return nil
		end
		expr = strip(expr)
		if expr.kind == "Name" then
			local binding = expr.binding
			if binding then
				return if binding.writes == 0 and binding.init then path(origin, binding.init, changed, depth + 1) else nil
			elseif not changed[expr.name] then
				if expr.name == "script" then
					return origin
				elseif rooted and expr.name == "game" then
					return {}
				elseif rooted and (expr.name == "workspace" or expr.name == "Workspace") then
					return { "Workspace" }
				end
			end
			return nil
		elseif expr.kind == "String" then
			local raw = expr.value
			local base: { string }?
			if string.sub(raw, 1, 6) == "@self/" and origin then
				base, raw = origin, string.sub(raw, 7)
			elseif string.sub(raw, 1, 6) == "@game/" and rooted then
				base, raw = {}, string.sub(raw, 7)
			elseif (string.sub(raw, 1, 2) == "./" or string.sub(raw, 1, 3) == "../") and origin and #origin > 0 then
				base = parentOf(origin)
			else
				return nil
			end
			for _, part in string.split(raw, "/") do
				if part == ".." then
					base = parentOf(base)
					if not base then
						return nil
					end
				elseif part ~= "" and part ~= "." then
					base = extend(base, part)
				end
			end
			return base
		elseif expr.kind ~= "Member" and expr.kind ~= "Index" and expr.kind ~= "MethodCall" then
			return nil
		end
		local base = path(origin, expr.object, changed, depth + 1)
		if not base then
			return nil
		end
		if expr.kind == "MethodCall" then
			if expr.name == "GetService" then
				if #base > 0 or not rooted or #expr.args ~= 1 then
					return nil
				end
			elseif expr.name ~= "WaitForChild" or (#expr.args ~= 1 and #expr.args ~= 2) then
				return nil
			end
			return if expr.args[1].kind == "String" then extend(base, expr.args[1].value) else nil
		end
		if expr.kind == "Index" and expr.key.kind ~= "String" then
			return nil
		end
		local part = if expr.kind == "Member" then expr.name else expr.key.value
		return if part == "Parent" then parentOf(base) else extend(base, part)
	end

	return function(item: Item, expr, changed): Item?
		local twins = byName[table.concat(item.names, "\0")]
		-- Twins share a name, so only absolute paths are certain.
		local found = path(if #twins == 1 then item.names else nil, expr, changed, 0)
		local choices = found and byName[table.concat(found, "\0")]
		if choices and #choices == 1 and choices[1].isModule then
			return choices[1]
		end
		return nil
	end
end

-- Edges inside a cycle, by Kosaraju's algorithm without recursion.
local function cyclicEdges(edges: { any }): { any }
	local forward, reverse, order, seen = {}, {}, {}, {}
	local roots = {}
	for _, edge in edges do
		if edge.eager then
			if not forward[edge.source] then
				forward[edge.source] = {}
				table.insert(roots, edge.source)
			end
			table.insert(forward[edge.source], edge.target)
			reverse[edge.target] = reverse[edge.target] or {}
			table.insert(reverse[edge.target], edge.source)
		end
	end
	for _, root in roots do
		local stack = { { root, false } }
		while #stack > 0 do
			local entry = table.remove(stack) :: any
			local node, done = entry[1], entry[2]
			if done then
				table.insert(order, node)
			elseif not seen[node] then
				seen[node] = true
				table.insert(stack, { node, true })
				for _, target in forward[node] or {} do
					if not seen[target] then
						table.insert(stack, { target, false })
					end
				end
			end
		end
	end
	local component = {}
	for i = #order, 1, -1 do
		if not component[order[i]] then
			local stack = { order[i] }
			while #stack > 0 do
				local node = table.remove(stack)
				if not component[node] then
					component[node] = order[i]
					for _, source in reverse[node] or {} do
						table.insert(stack, source)
					end
				end
			end
		end
	end
	local result = {}
	for _, edge in edges do
		if edge.eager and component[edge.source] == component[edge.target] then
			table.insert(result, edge)
		end
	end
	return result
end

local function readSuppressions(chunk, known: { [string]: any }): ({ [string]: boolean }, { number })
	local ignored, malformed = {}, {}
	for _, comment in chunk.comments do
		if string.find(comment.text, "^%-%-%s*roaudit%-ignore") then
			local line = chunk.locate(comment.offset)
			local rule = string.match(comment.text, "^%-%-%s*roaudit%-ignore%-next%-line%s+(RA%d%d%d)%s+%-%-%s*%S")
			if rule and known[rule] then
				ignored[`{line + 1}:{rule}`] = true
			else
				table.insert(malformed, line)
			end
		end
	end
	return ignored, malformed
end

function Engine.scan(items: { Item }, catalog: { [string]: any }, options: Options?)
	local settings: Options = options or {}
	local limit = settings.limit or Engine.DEFAULT_LIMIT
	local disabled = settings.disabled or {}
	local report = {
		findings = {} :: { Finding },
		errors = {} :: { any },
		files = {} :: { any },
		links = 0,
		unresolved = 0,
		suppressed = 0,
		stopped = false,
	}
	local findModule = moduleIndex(items, settings.rooted == true)
	local ignoredBy, edges, receipts, bodies, copies, firstCopy = {}, {}, {}, {}, {}, {}

	local function emit(rule: string, item: Item, node, detail: { [string]: any }?)
		if disabled[rule] then
			return
		end
		if ignoredBy[item] and ignoredBy[item][`{node.line}:{rule}`] then
			report.suppressed += 1
			return
		end
		local finding = {
			rule = rule,
			item = item,
			line = node.line,
			column = node.column,
			endLine = node.endLine,
			endColumn = node.endColumn,
		} :: any
		for key, value in detail or {} do
			finding[key] = value
		end
		table.insert(report.findings, finding)
	end

	for number, item in items do
		if settings.step and settings.step(number - 1, #items) then
			report.stopped = true
			break
		end
		local source = string.gsub(string.gsub(item.source, "\r\n", "\n"), "\r", "\n")
		local breaks = select(2, string.gsub(source, "\n", ""))
		local lines = if string.sub(source, -1) == "\n" or source == "" then breaks else breaks + 1
		if settings.mergeCopies then
			local key = `{item.side}\0{item.isModule}\0{source}`
			local original = firstCopy[key]
			if original then
				copies[original] += 1
				-- A copied purchase handler still competes with the original.
				for index = 1, #receipts do
					if receipts[index].item == original then
						table.insert(receipts, { item = item, node = receipts[index].node })
					end
				end
				table.insert(report.files, { item = item, lines = lines, copyOf = original })
				continue
			end
			firstCopy[key] = item
			copies[item] = 1
		end
		local file = { item = item, lines = lines, scores = {} }
		table.insert(report.files, file)
		if #source > Engine.MAX_BYTES then
			table.insert(report.errors, { item = item, line = 1, message = "The script is larger than 2 MiB" })
			continue
		end
		local chunk, message, line = Syntax.parse(source)
		if not chunk then
			table.insert(report.errors, { item = item, line = line or 1, message = `Not valid Luau: {message}` })
			continue
		end
		local malformed
		ignoredBy[item], malformed = readSuppressions(chunk, catalog)
		for _, at in malformed do
			table.insert(report.errors, {
				item = item,
				line = at,
				message = "Expected -- roaudit-ignore-next-line RULE -- reason",
			})
		end
		file.scores = Rules.analyze(chunk, item.side, limit, function(rule, node, detail)
			emit(rule, item, node, detail)
		end)
		local changed = Flow.changedGlobals(chunk)
		for _, node in Rules.receipts(chunk, changed) do
			table.insert(receipts, { item = item, node = node })
		end
		local digests = {}
		for _, body in Rules.bodies(chunk) do
			digests[body.func] = body.key
			local outer, parent = {}, body.func.parent
			while parent do
				if digests[parent] then
					table.insert(outer, digests[parent])
				end
				parent = parent.parent
			end
			local func = body.func
			table.insert(bodies, {
				key = body.key,
				item = item,
				outer = outer,
				-- Keep only the position, so the tree can be released.
				node = { line = func.line, column = func.column, endLine = func.line, endColumn = func.column + 8 },
			})
		end
		if not changed.require then
			for _, call in chunk.byKind.Call or {} do
				local target = strip(call.func)
				if target.kind == "Name" and target.name == "require" and not target.binding then
					local found = if #call.args == 1 then findModule(item, call.args[1], changed) else nil
					if found then
						local node = { line = call.line, column = call.column, endLine = call.endLine, endColumn = call.endColumn }
						table.insert(edges, { source = item, target = found, node = node, eager = eager(call) })
					else
						report.unresolved += 1
					end
				end
			end
		end
	end

	for _, file in report.files do
		local count = copies[file.item]
		if count and count >= Engine.MIN_COPIES and file.lines > 1 then
			emit("RA404", file.item, { line = 1, column = 1, endLine = 1, endColumn = 1 }, { subject = `{count} copies` })
		end
	end
	local receiptItems, receiptCount = {}, 0
	for _, receipt in receipts do
		if not receiptItems[receipt.item] then
			receiptItems[receipt.item] = true
			receiptCount += 1
		end
	end
	if receiptCount > 1 then
		for _, receipt in receipts do
			emit("RA308", receipt.item, receipt.node)
		end
	end
	local amount, first = {}, {}
	for _, body in bodies do
		amount[body.key] = (amount[body.key] or 0) + 1
	end
	for _, body in bodies do
		if amount[body.key] >= 2 then
			local inside = false
			for _, key in body.outer do
				inside = inside or amount[key] > 1
			end
			if inside then
				first[body.key] = first[body.key] or body
			elseif first[body.key] then
				local original = first[body.key]
				emit("RA403", body.item, body.node, { target = original.item, targetLine = original.node.line })
			else
				first[body.key] = body
			end
		end
	end
	for _, edge in cyclicEdges(edges) do
		emit("RA401", edge.source, edge.node, { target = edge.target })
	end
	report.links = #edges
	return report
end

return Engine
