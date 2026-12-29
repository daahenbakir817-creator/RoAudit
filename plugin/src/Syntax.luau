--!nonstrict
--!optimize 2
-- Luau lexer and parser with local-variable resolution. Mirrors src/roaudit/syntax.
-- Nodes are plain tables: { kind, line, column, endLine, endColumn, first, last, parent, ... }.

export type Local = {
	id: number,
	name: string,
	kind: string,
	init: any,
	decl: any,
	reads: { any },
	writes: number,
	writeNodes: { any },
}
export type Node = any
export type Chunk = {
	body: Node,
	comments: { { offset: number, text: string } },
	byKind: { [string]: { Node } },
	texts: { string },
	source: string,
	locate: (offset: number) -> (number, number),
}

local Syntax = {}

local KEYWORDS: { [string]: boolean } = {}
for word in
	string.gmatch(
		"and break do else elseif end false for function if in local nil not or repeat return then true until while",
		"%a+"
	)
do
	KEYWORDS[word] = true
end

-- Child fields per node kind, in source order. A field holds a node or a list of nodes.
local FIELDS: { [string]: { string } } = {
	Interp = { "parts" },
	Function = { "body" },
	Index = { "object", "key" },
	Member = { "object" },
	Call = { "func", "args" },
	MethodCall = { "object", "args" },
	Binary = { "left", "right" },
	Unary = { "operand" },
	Paren = { "expr" },
	IfExpr = { "parts" },
	Table = { "items" },
	TableItem = { "key", "value" },
	Block = { "body" },
	LocalStat = { "values" },
	LocalFunction = { "func" },
	FunctionStat = { "target", "func" },
	Assign = { "targets", "values" },
	CompoundAssign = { "target", "value" },
	CallStat = { "call" },
	Do = { "body" },
	While = { "cond", "body" },
	Repeat = { "body", "cond" },
	If = { "conds", "blocks" },
	NumericFor = { "start", "limit", "step", "body" },
	GenericFor = { "values", "body" },
	Return = { "values" },
}

local function eachChild(node: Node, visit: (Node) -> ())
	local fields = FIELDS[node.kind]
	if not fields then
		return
	end
	for _, field in fields do
		local value = node[field]
		if value then
			if value.kind then
				visit(value)
			else
				for _, item in value do
					visit(item)
				end
			end
		end
	end
end
Syntax.eachChild = eachChild

-- Lexer -------------------------------------------------------------------------

type Tokens = { kinds: { string }, texts: { string }, starts: { number }, count: number }

local function longClose(source: string, at: number): number?
	local _, open, equals = string.find(source, "^%[(=*)%[", at)
	if not open then
		return nil
	end
	local _, close = string.find(source, "]" .. equals .. "]", open + 1, true)
	return close or -1
end

local fail: (offset: number, message: string) -> never

local interpEnd: (source: string, at: number, braces: { [number]: number }) -> number

-- Offset of the brace that closes the one at `at`. Remembered, so nesting is read once.
local function braceEnd(source: string, at: number, braces: { [number]: number }): number
	local known = braces[at]
	if known then
		return known
	end
	local depth, i, size = 0, at, #source
	while i <= size do
		local c = string.sub(source, i, i)
		if c == "{" then
			depth += 1
			i += 1
		elseif c == "}" then
			depth -= 1
			if depth == 0 then
				braces[at] = i
				return i
			end
			i += 1
		elseif c == "`" then
			i = interpEnd(source, i, braces) + 1
		elseif c == '"' or c == "'" then
			i += 1
			while true do
				local stop = string.find(source, '[\\\n"\']', i)
				if not stop then
					fail(at, "unterminated string")
				end
				local mark = string.sub(source, stop, stop)
				if mark == "\\" then
					i = stop + 2
				elseif mark == c then
					i = stop + 1
					break
				elseif mark == "\n" then
					fail(at, "unterminated string")
				else
					i = stop + 1
				end
			end
		elseif c == "-" and string.sub(source, i, i + 1) == "--" then
			local close = longClose(source, i + 2)
			if close == -1 then
				fail(i, "unterminated comment")
			end
			i = if close then close + 1 else (string.find(source, "\n", i, true) or size) + 1
		elseif c == "[" then
			local close = longClose(source, i)
			if close == -1 then
				fail(i, "unterminated string")
			end
			i = if close then close + 1 else i + 1
		else
			local stop = string.find(source, "[{}`\"'%-%[]", i + 1)
			if not stop then
				break
			end
			i = stop
		end
	end
	return fail(at, "unterminated interpolated string")
end

function interpEnd(source: string, at: number, braces: { [number]: number }): number
	local i = at + 1
	while true do
		local stop = string.find(source, "[\\`{]", i)
		if not stop then
			fail(at, "unterminated interpolated string")
		end
		local mark = string.sub(source, stop, stop)
		if mark == "\\" then
			i = stop + 2
		elseif mark == "`" then
			return stop
		else
			i = braceEnd(source, stop, braces) + 1
		end
	end
end

local THREE = { ["..."] = true, ["..="] = true, ["//="] = true }
local TWO = {
	["//"] = true, ["::"] = true, ["->"] = true, ["=="] = true, ["~="] = true, ["<="] = true,
	[">="] = true, [".."] = true, ["+="] = true, ["-="] = true, ["*="] = true, ["/="] = true,
	["%="] = true, ["^="] = true,
}

local function tokenize(source: string, from: number, to: number, comments: { any }?, braces: { [number]: number }): Tokens
	local kinds, texts, starts, count = {}, {}, {}, 0
	local function push(kind: string, first: number, last: number)
		count += 1
		kinds[count] = kind
		texts[count] = string.sub(source, first, last)
		starts[count] = first
	end
	local i = from
	while true do
		i = string.find(source, "%S", i) or to + 1
		if i > to then
			break
		end
		local c = string.byte(source, i)
		if (c >= 97 and c <= 122) or (c >= 65 and c <= 90) or c == 95 then
			local _, last = string.find(source, "^[%w_]+", i)
			push("name", i, last :: number)
			if KEYWORDS[texts[count]] then
				kinds[count] = "keyword"
			end
			i = last :: number + 1
		elseif (c >= 48 and c <= 57) or (c == 46 and string.find(source, "^%.%d", i)) then
			local _, last = string.find(source, "^0[xXbB][%x_]+%a*", i)
			if not last then
				local _, whole = string.find(source, "^[%d_]*", i)
				last = whole
				-- `1..2` is a concatenation, `1.` is a number.
				if string.find(source, "^%.%f[^%.]", last :: number + 1) and not string.find(source, "^%.%.", last :: number + 1) then
					_, last = string.find(source, "^%.[%d_]*", last :: number + 1)
				end
				local _, exponent = string.find(source, "^[eE][%+%-]?[%d_]+", last :: number + 1)
				last = exponent or last
				local _, suffix = string.find(source, "^%a+", last :: number + 1)
				last = suffix or last
			end
			push("number", i, last :: number)
			i = last :: number + 1
		elseif c == 34 or c == 39 then
			local quote = string.char(c)
			local j = i + 1
			while true do
				local stop = string.find(source, "[\\\n" .. quote .. "]", j)
				if not stop or stop > to then
					fail(i, "unterminated string")
				end
				local mark = string.sub(source, stop, stop)
				if mark == quote then
					push("string", i, stop)
					i = stop + 1
					break
				elseif mark == "\n" then
					fail(i, "unterminated string")
				elseif string.sub(source, stop + 1, stop + 1) == "z" then
					j = string.find(source, "%S", stop + 2) or to + 1
				else
					j = stop + 2
				end
			end
		elseif c == 45 and string.sub(source, i, i + 1) == "--" then
			local close = longClose(source, i + 2)
			if close == -1 or (close and close > to) then
				fail(i, "unterminated comment")
			end
			local last = close or (string.find(source, "\n", i, true) or to + 1) - 1
			last = math.min(last, to)
			if comments then
				table.insert(comments, { offset = i, text = string.sub(source, i, last) })
			end
			i = last + 1
		elseif c == 91 and string.find(source, "^%[=*%[", i) then
			local close = longClose(source, i) :: number
			if close == -1 or close > to then
				fail(i, "unterminated string")
			end
			push("string", i, close)
			i = close + 1
		elseif c == 96 then
			local close = interpEnd(source, i, braces)
			push("interp", i, close)
			i = close + 1
		elseif c == 64 then
			local _, last = string.find(source, "^@[%a_][%w_]*", i)
			if not last and string.sub(source, i + 1, i + 1) == "[" then
				last = i + 1
			end
			if not last then
				fail(i, "unexpected character")
			end
			push("attr", i, last :: number)
			i = last :: number + 1
		else
			local size = if THREE[string.sub(source, i, i + 2)]
				then 3
				elseif TWO[string.sub(source, i, i + 1)] then 2
				else 1
			if size == 1 and not string.find("+-*/%^#=<>()[]{};:,.|&?!", string.sub(source, i, i), 1, true) then
				fail(i, "unexpected character")
			end
			push("op", i, i + size - 1)
			i += size
		end
	end
	count += 1
	kinds[count], texts[count], starts[count] = "eof", "<eof>", to + 1
	return { kinds = kinds, texts = texts, starts = starts, count = count }
end

-- Parser ------------------------------------------------------------------------

local BINARY: { [string]: { number } } = {
	["or"] = { 1, 1 }, ["and"] = { 2, 2 },
	["<"] = { 3, 3 }, [">"] = { 3, 3 }, ["<="] = { 3, 3 }, [">="] = { 3, 3 }, ["~="] = { 3, 3 }, ["=="] = { 3, 3 },
	[".."] = { 5, 4 }, ["+"] = { 6, 6 }, ["-"] = { 6, 6 },
	["*"] = { 7, 7 }, ["/"] = { 7, 7 }, ["//"] = { 7, 7 }, ["%"] = { 7, 7 },
	["^"] = { 10, 9 },
}
local COMPOUND = {
	["+="] = true, ["-="] = true, ["*="] = true, ["/="] = true, ["//="] = true, ["%="] = true, ["^="] = true, ["..="] = true,
}
local BLOCK_END = { ["end"] = true, ["else"] = true, ["elseif"] = true, ["until"] = true, ["<eof>"] = true }
local MAX_DEPTH = 1000

function fail(offset: number, message: string): never
	error({ offset = offset, message = message }, 0)
end

local ESCAPES = { n = "\n", t = "\t", r = "\r", a = "\a", b = "\b", f = "\f", v = "\v" }

local function decode(body: string): string
	local parts, at = {}, 1
	while true do
		local slash = string.find(body, "\\", at, true)
		if not slash then
			table.insert(parts, string.sub(body, at))
			return table.concat(parts)
		end
		table.insert(parts, string.sub(body, at, slash - 1))
		local mark = string.sub(body, slash + 1, slash + 1)
		local digits = string.match(body, "^%d%d?%d?", slash + 1)
		local hex = string.match(body, "^x(%x%x)", slash + 1)
		local code = string.match(body, "^u{(%x+)}", slash + 1)
		if digits then
			table.insert(parts, utf8.char(tonumber(digits) :: number))
			at = slash + 1 + #digits
		elseif hex then
			table.insert(parts, utf8.char(tonumber(hex, 16) :: number))
			at = slash + 4
		elseif code then
			local value = tonumber(code, 16) :: number
			table.insert(parts, if value < 0x110000 then utf8.char(value) else "?")
			at = slash + 4 + #code
		elseif mark == "z" then
			at = string.find(body, "%S", slash + 2) or #body + 1
		else
			table.insert(parts, ESCAPES[mark] or mark)
			at = slash + 2
		end
	end
end

local function stringValue(raw: string): (string, boolean)
	if string.sub(raw, 1, 1) == "[" then
		local _, open = string.find(raw, "^%[=*%[")
		local body = string.sub(raw, open :: number + 1, -(open :: number) - 1)
		return if string.sub(body, 1, 1) == "\n" then string.sub(body, 2) else body, string.find(raw, "\\", 1, true) ~= nil
	end
	local body = string.sub(raw, 2, -2)
	if string.find(body, "\\", 1, true) then
		return decode(body), true
	end
	return body, false
end

local function parseTokens(source: string, tokens: Tokens, braces: { [number]: number }, locate: (number) -> (number, number))
	local kinds, texts, starts, count = tokens.kinds, tokens.texts, tokens.starts, tokens.count
	local pos, lastEnd, depth, localId = 1, 0, 0, 0
	local scopes: { { [string]: Local } } = { {} }

	-- Text for matching. String contents never match a keyword or operator.
	local function text(ahead: number?): string
		local i = math.min(pos + (ahead or 0), count)
		local kind = kinds[i]
		return if kind == "string" or kind == "interp" then "" else texts[i]
	end
	local function kindAt(ahead: number?): string
		return kinds[math.min(pos + (ahead or 0), count)]
	end
	local function advance(): string
		local value = texts[pos]
		lastEnd = starts[pos] + #value - 1
		if pos < count then
			pos += 1
		end
		return value
	end
	local function accept(value: string): boolean
		if text() == value then
			advance()
			return true
		end
		return false
	end
	local function expect(value: string)
		if not accept(value) then
			fail(starts[pos], `expected '{value}'`)
		end
	end
	local function name(): string
		if kindAt() ~= "name" then
			fail(starts[pos], "expected a name")
		end
		return advance()
	end
	local function finish(node: Node, first: number): Node
		node.first = first
		node.last = math.max(lastEnd, first)
		return node
	end
	local function enter()
		depth += 1
		if depth > MAX_DEPTH then
			fail(starts[pos], "code is nested too deeply")
		end
	end

	local function declare(identifier: string, kind: string, decl: Node?): Local
		localId += 1
		local new: Local = { id = localId, name = identifier, kind = kind, init = nil, decl = decl, reads = {}, writes = 0, writeNodes = {} }
		scopes[#scopes][identifier] = new
		return new
	end
	local function lookup(identifier: string): Local?
		for i = #scopes, 1, -1 do
			local found = scopes[i][identifier]
			if found then
				return found
			end
		end
		return nil
	end
	local function markWrite(target: Node, alsoRead: boolean?)
		if target.kind == "Name" and target.binding then
			target.binding.writes += 1
			table.insert(target.binding.writeNodes, target)
			if not alsoRead then
				local reads = target.binding.reads
				local i = #reads
				while reads[i] ~= target do
					i -= 1
				end
				table.remove(reads, i)
			end
		end
	end

	local expr: (limit: number?) -> Node
	local block: (keepScope: boolean?) -> Node
	local parseType: () -> ()
	local typeOrPack: () -> ()

	-- Types are read and dropped.
	local function closeAngle()
		if texts[pos] == ">=" then
			texts[pos] = "="
			starts[pos] += 1
			return
		end
		expect(">")
	end
	local function generics()
		expect("<")
		while text() ~= ">" and text() ~= ">=" do
			name()
			accept("...")
			if accept("=") then
				typeOrPack()
			end
			if not accept(",") then
				break
			end
		end
		closeAngle()
	end
	local function typeArguments()
		expect("<")
		while text() ~= ">" and text() ~= ">=" do
			typeOrPack()
			if not accept(",") then
				break
			end
		end
		closeAngle()
	end
	local function parenType()
		expect("(")
		while text() ~= ")" do
			if kindAt() == "name" and text(1) == ":" then
				advance()
				advance()
			end
			typeOrPack()
			if not accept(",") then
				break
			end
		end
		expect(")")
		if accept("->") then
			typeOrPack()
		end
	end
	local function tableType()
		expect("{")
		while text() ~= "}" do
			if (text() == "read" or text() == "write") and (kindAt(1) == "name" or text(1) == "[") then
				advance()
			end
			if accept("[") then
				parseType()
				expect("]")
				expect(":")
			elseif kindAt() == "name" and text(1) == ":" then
				advance()
				advance()
			end
			parseType()
			if not (accept(",") or accept(";")) then
				break
			end
		end
		expect("}")
	end
	local function simpleType()
		local value, kind = text(), kindAt()
		if kind == "string" or value == "nil" or value == "true" or value == "false" then
			advance()
		elseif value == "{" then
			tableType()
		elseif value == "<" then
			generics()
			parenType()
		elseif value == "(" then
			parenType()
		elseif value == "typeof" and text(1) == "(" then
			advance()
			advance()
			expr()
			expect(")")
		elseif kind == "name" then
			advance()
			while accept(".") do
				name()
			end
			if text() == "<" then
				typeArguments()
			end
		else
			fail(starts[pos], "expected a type")
		end
	end
	function parseType()
		enter()
		if text() == "|" or text() == "&" then
			advance()
		end
		while true do
			simpleType()
			while accept("?") do
			end
			if text() ~= "|" and text() ~= "&" then
				break
			end
			advance()
		end
		depth -= 1
	end
	function typeOrPack()
		if accept("...") then
			parseType()
		elseif kindAt() == "name" and text(1) == "..." then
			advance()
			advance()
		else
			parseType()
		end
	end

	-- Expressions
	local function exprList(): { Node }
		local values = { expr() }
		while accept(",") do
			table.insert(values, expr())
		end
		return values
	end
	local function bindingName(): string
		local identifier = name()
		if accept(":") then
			parseType()
		end
		return identifier
	end
	local function functionBody(first: number, label: string?, isMethod: boolean): Node
		enter()
		local func: Node = { kind = "Function", name = label, params = {} }
		table.insert(scopes, {})
		if isMethod then
			table.insert(func.params, declare("self", "param", func))
		end
		if text() == "<" then
			generics()
		end
		expect("(")
		while text() ~= ")" do
			if accept("...") then
				if accept(":") then
					typeOrPack()
				end
			else
				table.insert(func.params, declare(bindingName(), "param", func))
			end
			if not accept(",") then
				break
			end
		end
		expect(")")
		if accept(":") then
			typeOrPack()
		end
		func.body = block()
		expect("end")
		table.remove(scopes)
		depth -= 1
		return finish(func, first)
	end
	local callArguments: () -> { Node }
	local function attributes()
		while kindAt() == "attr" do
			if advance() == "@[" then
				while not accept("]") do
					name()
					if text() ~= "," and text() ~= "]" then
						callArguments()
					end
					accept(",")
				end
			end
		end
	end
	local function tableConstructor(): Node
		local items = {}
		expect("{")
		while text() ~= "}" do
			local first = starts[pos]
			local item: Node = { kind = "TableItem" }
			if accept("[") then
				item.key = expr()
				expect("]")
				expect("=")
			elseif kindAt() == "name" and text(1) == "=" then
				item.name = advance()
				advance()
			end
			item.value = expr()
			table.insert(items, finish(item, first))
			if not (accept(",") or accept(";")) then
				break
			end
		end
		expect("}")
		return { kind = "Table", items = items }
	end
	local function interpolated(): Node
		local base, raw = starts[pos], texts[pos]
		local parts = {}
		local i, stop = base + 1, base + #raw - 1
		while i < stop do
			local at = string.find(source, "[\\{]", i)
			if not at or at >= stop then
				break
			end
			if string.sub(source, at, at) == "\\" then
				i = at + 2
			else
				local close = braceEnd(source, at, braces)
				local savedKinds, savedTexts, savedStarts, savedCount, savedPos = kinds, texts, starts, count, pos
				local inner = tokenize(source, at + 1, close - 1, nil, braces)
				kinds, texts, starts, count, pos = inner.kinds, inner.texts, inner.starts, inner.count, 1
				table.insert(parts, expr())
				if kindAt() ~= "eof" then
					fail(starts[pos], "malformed interpolated expression")
				end
				kinds, texts, starts, count, pos = savedKinds, savedTexts, savedStarts, savedCount, savedPos
				i = close + 1
			end
		end
		advance()
		return { kind = "Interp", parts = parts }
	end
	local function stringNode(): Node
		local value, escaped = stringValue(advance())
		return { kind = "String", value = value, escaped = escaped }
	end
	function callArguments(): { Node }
		local first = starts[pos]
		if kindAt() == "string" then
			return { finish(stringNode(), first) }
		elseif kindAt() == "interp" then
			return { finish(interpolated(), first) }
		elseif text() == "{" then
			return { finish(tableConstructor(), first) }
		end
		expect("(")
		local args = if text() == ")" then {} else exprList()
		expect(")")
		return args
	end
	local function instantiation()
		if text() == "<" and text(1) == "<" then
			advance()
			typeArguments()
			closeAngle()
		end
	end
	local function nameNode(): Node
		local first = starts[pos]
		local identifier = name()
		local binding = lookup(identifier)
		local node = finish({ kind = "Name", name = identifier, binding = binding }, first)
		if binding then
			table.insert(binding.reads, node)
		end
		return node
	end
	local function suffixed(): Node
		local first = starts[pos]
		local node: Node
		if accept("(") then
			local inner = expr()
			expect(")")
			node = finish({ kind = "Paren", expr = inner }, first)
		elseif kindAt() == "name" then
			node = nameNode()
		else
			fail(starts[pos], "unexpected symbol")
		end
		while true do
			local value, kind = text(), kindAt()
			if value == "." then
				advance()
				node = { kind = "Member", object = node, name = name() }
			elseif value == "[" then
				advance()
				node = { kind = "Index", object = node, key = expr() }
				expect("]")
			elseif value == ":" then
				advance()
				local method = name()
				instantiation()
				node = { kind = "MethodCall", object = node, name = method, args = callArguments() }
			elseif value == "(" or value == "{" or kind == "string" or kind == "interp" then
				node = { kind = "Call", func = node, args = callArguments() }
			elseif value == "<" and text(1) == "<" then
				instantiation()
				continue
			else
				return node
			end
			finish(node, first)
		end
	end
	local function ifExpression(): Node
		local parts = {}
		expect("if")
		while true do
			table.insert(parts, expr())
			expect("then")
			table.insert(parts, expr())
			if not accept("elseif") then
				expect("else")
				table.insert(parts, expr())
				return { kind = "IfExpr", parts = parts }
			end
		end
	end
	local function simple(): Node
		local first = starts[pos]
		local value, kind = text(), kindAt()
		local node: Node
		if kind == "number" then
			node = { kind = "Number", text = advance() }
		elseif kind == "string" then
			node = stringNode()
		elseif kind == "interp" then
			node = interpolated()
		elseif value == "nil" or value == "true" or value == "false" then
			node = { kind = "Constant", value = advance() }
		elseif value == "..." then
			advance()
			node = { kind = "Vararg" }
		elseif value == "{" then
			node = tableConstructor()
		elseif value == "function" then
			advance()
			node = functionBody(first, nil, false)
		elseif kind == "attr" then
			attributes()
			expect("function")
			node = functionBody(first, nil, false)
		elseif value == "if" then
			node = ifExpression()
		else
			node = suffixed()
		end
		finish(node, first)
		while accept("::") do
			parseType()
		end
		return node
	end
	function expr(limit: number?): Node
		enter()
		local minimum = limit or 0
		local first = starts[pos]
		local value = text()
		local left: Node
		if value == "not" or value == "-" or value == "#" then
			advance()
			left = finish({ kind = "Unary", operand = expr(8), op = value }, first)
		else
			left = simple()
		end
		while true do
			local op = text()
			local priority = BINARY[op]
			if not priority or priority[1] <= minimum then
				depth -= 1
				return left
			end
			advance()
			left = finish({ kind = "Binary", left = left, right = expr(priority[2]), op = op }, first)
		end
	end

	-- Statements
	local function localFunction(first: number): Node
		local identifier = name()
		local new = declare(identifier, "function")
		local func = functionBody(first, identifier, false)
		new.init = func
		local node: Node = { kind = "LocalFunction", func = func, binding = new }
		new.decl = node
		return node
	end
	local function localStatement(first: number): Node
		if accept("function") then
			return localFunction(first)
		end
		local names = { bindingName() }
		while accept(",") do
			table.insert(names, bindingName())
		end
		local node: Node = { kind = "LocalStat", values = if accept("=") then exprList() else {}, locals = {} }
		for index, identifier in names do
			local new = declare(identifier, "local", node)
			new.init = node.values[index]
			table.insert(node.locals, new)
		end
		return node
	end
	local function functionStatement(first: number): Node
		local start = starts[pos]
		local target = nameNode()
		local label, isMethod = target.name, false
		while text() == "." or text() == ":" do
			local separator = advance()
			local identifier = name()
			label ..= separator .. identifier
			target = finish({ kind = "Member", object = target, name = identifier }, start)
			if separator == ":" then
				isMethod = true
				break
			end
		end
		markWrite(target)
		return { kind = "FunctionStat", target = target, func = functionBody(first, label, isMethod) }
	end
	local function forStatement(): Node
		local names = { bindingName() }
		if accept("=") then
			local start = expr()
			expect(",")
			local limit = expr()
			local step = if accept(",") then expr() else nil
			expect("do")
			table.insert(scopes, {})
			local counter = declare(names[1], "loop")
			local body = block()
			table.remove(scopes)
			expect("end")
			local node: Node = { kind = "NumericFor", start = start, limit = limit, step = step, body = body }
			counter.decl = node
			return node
		end
		while accept(",") do
			table.insert(names, bindingName())
		end
		expect("in")
		local values = exprList()
		expect("do")
		table.insert(scopes, {})
		local locals = {}
		for _, identifier in names do
			table.insert(locals, declare(identifier, "loop"))
		end
		local body = block()
		table.remove(scopes)
		expect("end")
		local node: Node = { kind = "GenericFor", values = values, body = body }
		for _, item in locals do
			item.decl = node
		end
		return node
	end
	local function ifStatement(): Node
		local conds, blocks = { expr() }, {}
		expect("then")
		table.insert(blocks, block())
		while true do
			if accept("elseif") then
				table.insert(conds, expr())
				expect("then")
				table.insert(blocks, block())
			else
				if accept("else") then
					table.insert(blocks, block())
				end
				expect("end")
				return { kind = "If", conds = conds, blocks = blocks }
			end
		end
	end
	local function typeStatement(): Node
		if accept("function") then
			local label = name()
			functionBody(starts[pos], label, false)
			return { kind = "TypeStat" }
		end
		name()
		if text() == "<" then
			generics()
		end
		expect("=")
		parseType()
		return { kind = "TypeStat" }
	end
	local function checkTarget(node: Node)
		if node.kind ~= "Name" and node.kind ~= "Member" and node.kind ~= "Index" then
			fail(node.first, "cannot assign to this expression")
		end
	end
	local function expressionStatement(): Node
		local first = suffixed()
		local op = text()
		if COMPOUND[op] then
			advance()
			checkTarget(first)
			markWrite(first, true)
			return { kind = "CompoundAssign", target = first, value = expr(), op = op }
		elseif op == "=" or op == "," then
			local targets = { first }
			while accept(",") do
				table.insert(targets, suffixed())
			end
			expect("=")
			for _, target in targets do
				checkTarget(target)
			end
			local values = exprList()
			for _, target in targets do
				markWrite(target)
			end
			return { kind = "Assign", targets = targets, values = values }
		elseif first.kind ~= "Call" and first.kind ~= "MethodCall" then
			fail(starts[pos], "incomplete statement")
		end
		return { kind = "CallStat", call = first }
	end

	local function statement(): Node
		local value, kind = text(), kindAt()
		local first = starts[pos]
		if kind == "keyword" then
			if value == "local" then
				advance()
				return localStatement(first)
			elseif value == "function" then
				advance()
				return functionStatement(first)
			elseif value == "if" then
				advance()
				return ifStatement()
			elseif value == "for" then
				advance()
				return forStatement()
			elseif value == "while" then
				advance()
				local cond = expr()
				expect("do")
				local body = block()
				expect("end")
				return { kind = "While", cond = cond, body = body }
			elseif value == "repeat" then
				advance()
				table.insert(scopes, {})
				local body = block(true)
				expect("until")
				local cond = expr()
				table.remove(scopes)
				return { kind = "Repeat", body = body, cond = cond }
			elseif value == "do" then
				advance()
				local body = block()
				expect("end")
				return { kind = "Do", body = body }
			elseif value == "return" then
				advance()
				local values = {}
				if not (BLOCK_END[text()] and kindAt() ~= "string") and text() ~= ";" then
					values = exprList()
				end
				accept(";")
				return { kind = "Return", values = values }
			elseif value == "break" then
				advance()
				return { kind = "Break" }
			end
			fail(first, `unexpected '{value}'`)
		elseif kind == "attr" then
			attributes()
			if text() == "local" or text() == "const" then
				advance()
				expect("function")
				return localFunction(first)
			end
			expect("function")
			return functionStatement(first)
		elseif kind == "name" then
			local after, afterKind = text(1), kindAt(1)
			if
				value == "continue"
				and (afterKind == "name" or afterKind == "keyword" or afterKind == "eof" or afterKind == "attr" or after == ";" or after == "}")
			then
				advance()
				return { kind = "Continue" }
			elseif value == "const" and (afterKind == "name" or after == "function") then
				advance()
				return localStatement(first)
			elseif value == "export" and after == "type" then
				advance()
				advance()
				return typeStatement()
			elseif value == "type" and (afterKind == "name" or after == "function") then
				advance()
				return typeStatement()
			end
		end
		return expressionStatement()
	end

	function block(keepScope: boolean?): Node
		enter()
		local first = starts[pos]
		if not keepScope then
			table.insert(scopes, {})
		end
		local body = {}
		while not BLOCK_END[text()] do
			if not accept(";") then
				local start = starts[pos]
				table.insert(body, finish(statement(), start))
			end
		end
		if not keepScope then
			table.remove(scopes)
		end
		depth -= 1
		local node = finish({ kind = "Block", body = body }, first)
		if #body == 0 then
			node.last = first - 1
		end
		return node
	end

	local body = block(true)
	if kindAt() ~= "eof" then
		fail(starts[pos], `unexpected '{text()}'`)
	end
	return body
end

local function lineIndex(source: string): (number) -> (number, number)
	local lines = { 1 }
	local at = string.find(source, "\n", 1, true)
	while at do
		table.insert(lines, at + 1)
		at = string.find(source, "\n", at + 1, true)
	end
	return function(offset: number): (number, number)
		local low, high = 1, #lines
		while low < high do
			local middle = (low + high + 1) // 2
			if lines[middle] <= offset then
				low = middle
			else
				high = middle - 1
			end
		end
		return low, offset - lines[low] + 1
	end
end

-- Returns a chunk, or nil with a message and position.
function Syntax.parse(source: string): (Chunk?, string?, number?, number?)
	local locate = lineIndex(source)
	local ok, result = pcall(function()
		local comments = {}
		local braces: { [number]: number } = {}
		local from = 1
		if string.sub(source, 1, 3) == "\239\187\191" then
			from = 4
		elseif string.sub(source, 1, 2) == "#!" then
			from = string.find(source, "\n", 1, true) or #source + 1
		end
		local tokens = tokenize(source, from, #source, comments, braces)
		local body = parseTokens(source, tokens, braces, locate)
		local byKind: { [string]: { Node } } = {}
		-- Preorder walk without recursion.
		local stack = { body }
		while #stack > 0 do
			local node = table.remove(stack) :: Node
			node.line, node.column = locate(node.first)
			node.endLine, node.endColumn = locate(node.last)
			local list = byKind[node.kind]
			if list then
				table.insert(list, node)
			else
				byKind[node.kind] = { node }
			end
			local base = #stack
			eachChild(node, function(child)
				child.parent = node
				table.insert(stack, child)
			end)
			-- Reverse the new part, so the first child is visited first.
			local low, high = base + 1, #stack
			while low < high do
				stack[low], stack[high] = stack[high], stack[low]
				low += 1
				high -= 1
			end
		end
		return {
			body = body,
			comments = comments,
			byKind = byKind,
			texts = tokens.texts,
			starts = tokens.starts,
			count = tokens.count,
			source = source,
			locate = locate,
		}
	end)
	if ok then
		return result
	end
	if type(result) == "table" and result.offset then
		local line, column = locate(math.min(result.offset, #source + 1))
		return nil, result.message, line, column
	end
	return nil, "code is nested too deeply to analyze", 1, 1
end

return Syntax
