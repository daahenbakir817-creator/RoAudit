"""Recursive-descent parser for Luau with built-in name resolution.

The parser resolves locals while it parses, so each :class:`Name` node already
carries its binding (``None`` means global) when parsing ends.
"""

from __future__ import annotations

from . import nodes as n
from .lexer import LineIndex, LuauSyntaxError, _brace_end, string_value, tokenize

_BINARY = {
    "or": (1, 1), "and": (2, 2),
    "<": (3, 3), ">": (3, 3), "<=": (3, 3), ">=": (3, 3), "~=": (3, 3), "==": (3, 3),
    "..": (5, 4), "+": (6, 6), "-": (6, 6),
    "*": (7, 7), "/": (7, 7), "//": (7, 7), "%": (7, 7),
    "^": (10, 9),
}
_UNARY_PRIORITY = 8
_COMPOUND = frozenset(("+=", "-=", "*=", "/=", "//=", "%=", "^=", "..="))
_BLOCK_END = frozenset(("end", "else", "elseif", "until", "<eof>"))


class ParsedChunk:
    __slots__ = ("body", "comments", "lines", "source", "tokens", "by_type")

    def __init__(self, body: n.Block, comments: list, lines: LineIndex, source: str, tokens: list) -> None:
        self.body = body
        self.tokens = tokens
        self.comments = comments
        self.lines = lines
        self.source = source
        #: All nodes grouped by class, in source order.
        self.by_type: dict[type[n.Node], list[n.Node]] = {}
        stack = [body]
        while stack:
            node = stack.pop()
            self.by_type.setdefault(type(node), []).append(node)
            kids = list(node.children())
            for kid in kids:
                kid.parent = node
            stack.extend(reversed(kids))

    def all(self, *kinds: type[n.Node]) -> list[n.Node]:
        if len(kinds) == 1:
            return self.by_type.get(kinds[0], [])
        found = [node for kind in kinds for node in self.by_type.get(kind, [])]
        found.sort(key=lambda node: node.offset)
        return found


def parse(source: str) -> ParsedChunk:
    """Parse Luau source. Raises LuauSyntaxError on invalid input."""
    lines = LineIndex(source)
    tokens, comments = tokenize(source, lines)
    parser = _Parser(source, tokens, lines)
    try:
        body = parser.chunk()
    except RecursionError:
        raise LuauSyntaxError("code is nested too deeply to analyze", 1, 1) from None
    return ParsedChunk(body, comments, lines, source, tokens)


class _Parser:
    def __init__(self, source: str, tokens: list, lines: LineIndex) -> None:
        self.source = source
        self.toks = tokens
        self.pos = 0
        self.lines = lines
        self.scopes: list[dict[str, n.Local]] = [{}]
        self.functions: list[n.Function] = []
        self.last_end = 0

    # -- token helpers -------------------------------------------------------

    def text(self, ahead: int = 0) -> str:
        """Text of a token usable for matching; string contents never match."""
        index = min(self.pos + ahead, len(self.toks) - 1)
        kind, text, _ = self.toks[index]
        return "" if kind in ("string", "interp") else text

    def kind(self, ahead: int = 0) -> str:
        return self.toks[min(self.pos + ahead, len(self.toks) - 1)][0]

    def advance(self) -> str:
        _, text, offset = self.toks[self.pos]
        self.last_end = offset + len(text)
        if self.pos < len(self.toks) - 1:
            self.pos += 1
        return text

    def accept(self, text: str) -> bool:
        if self.text() == text:
            self.advance()
            return True
        return False

    def fail(self, message: str) -> LuauSyntaxError:
        return LuauSyntaxError(message, *self.lines.locate(self.toks[self.pos][2]))

    def expect(self, text: str) -> None:
        if not self.accept(text):
            raise self.fail(f"expected '{text}' but found '{self.toks[self.pos][1][:40]}'")

    def name(self) -> str:
        if self.kind() != "name":
            raise self.fail(f"expected a name but found '{self.toks[self.pos][1][:40]}'")
        return self.advance()

    def start(self) -> int:
        return self.toks[self.pos][2]

    def finish(self, node: n.Node, offset: int) -> n.Node:
        node.offset = offset
        node.end = max(self.last_end, offset)
        node.line, node.column = self.lines.locate(offset)
        node.end_line = self.lines.locate(max(node.end - 1, offset))[0]
        return node

    # -- scopes ----------------------------------------------------------------

    def declare(self, name: str, kind: str, decl: n.Node | None = None) -> n.Local:
        local = n.Local(name, kind, decl, self.functions[-1] if self.functions else None)
        self.scopes[-1][name] = local
        return local

    def lookup(self, name: str) -> n.Local | None:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def mark_write(self, target: n.Node, also_read: bool = False) -> None:
        if isinstance(target, n.Name) and target.binding is not None:
            target.binding.writes.append(target)
            if not also_read:
                # The read was recorded recently, so search from the end.
                reads = target.binding.reads
                position = len(reads) - 1
                while reads[position] is not target:
                    position -= 1
                del reads[position]

    # -- statements --------------------------------------------------------------

    def chunk(self) -> n.Block:
        block = self.block(new_scope=False)
        if self.kind() != "eof":
            raise self.fail(f"unexpected '{self.text()}'")
        return block

    def block(self, new_scope: bool = True) -> n.Block:
        offset = self.start()
        if new_scope:
            self.scopes.append({})
        body = []
        while self.text() not in _BLOCK_END or self.kind() == "string":
            if self.accept(";"):
                continue
            body.append(self.statement())
        if new_scope:
            self.scopes.pop()
        node = self.finish(n.Block(body), offset)
        if not body:
            node.end = offset
        return node

    def statement(self) -> n.Node:
        offset = self.start()
        text = self.text()
        if self.kind() == "keyword":
            handler = getattr(self, f"_stat_{text}", None)
            if handler is None:
                raise self.fail(f"unexpected '{text}'")
            self.advance()
            return self.finish(handler(offset), offset)
        if self.kind() == "attr":
            self.attributes()
            if self.text() == "local" or self.text() == "const":
                self.advance()
                self.expect("function")
                return self.finish(self.local_function(offset), offset)
            self.expect("function")
            return self.finish(self._stat_function(offset), offset)
        if self.kind() == "name":
            nxt, nxt_kind = self.text(1), self.kind(1)
            if text == "continue" and (nxt_kind in ("name", "keyword", "eof", "attr") or nxt in (";", "}")):
                self.advance()
                return self.finish(n.Continue(), offset)
            if text == "const" and (nxt_kind == "name" or nxt == "function"):
                self.advance()
                return self.finish(self._stat_local(offset), offset)
            if text == "export" and nxt == "type":
                self.advance()
                self.advance()
                return self.finish(self.type_statement(), offset)
            if text == "type" and (nxt_kind == "name" or nxt == "function"):
                self.advance()
                return self.finish(self.type_statement(), offset)
        return self.finish(self.expression_statement(), offset)

    def expression_statement(self) -> n.Node:
        first = self.suffixed()
        if self.text() in _COMPOUND:
            op = self.advance()
            self.check_target(first)
            self.mark_write(first, also_read=True)
            return n.CompoundAssign(first, self.expr(), op)
        if self.text() in ("=", ","):
            targets = [first]
            while self.accept(","):
                targets.append(self.suffixed())
            self.expect("=")
            for target in targets:
                self.check_target(target)
            values = self.expr_list()
            for target in targets:
                self.mark_write(target)
            return n.Assign(targets, values)
        if not isinstance(first, (n.Call, n.MethodCall)):
            raise self.fail("incomplete statement: expected an assignment or a function call")
        return n.CallStat(first)

    def check_target(self, node: n.Node) -> None:
        if not isinstance(node, (n.Name, n.Member, n.Index)):
            raise self.fail("cannot assign to this expression")

    def _stat_local(self, offset: int) -> n.Node:
        if self.accept("function"):
            return self.local_function(offset)
        names = [self.binding()]
        while self.accept(","):
            names.append(self.binding())
        values = self.expr_list() if self.accept("=") else []
        node = n.LocalStat(values, [])
        for index, name in enumerate(names):
            local = self.declare(name, "local", node)
            if index < len(values):
                local.init = values[index]
            node.locals.append(local)
        return node

    def local_function(self, offset: int) -> n.Node:
        name = self.name()
        local = self.declare(name, "function")
        func = self.function_body(offset, name, False)
        local.init = func
        node = n.LocalFunction(func, local)
        local.decl = node
        return node

    def _stat_function(self, offset: int) -> n.Node:
        start = self.start()
        target = self.name_expr()
        label = target.name
        is_method = False
        while self.text() in (".", ":"):
            sep = self.advance()
            name = self.name()
            label += sep + name
            target = self.finish(n.Member(target, name), start)
            if sep == ":":
                is_method = True
                break
        self.mark_write(target)
        return n.FunctionStat(target, self.function_body(offset, label, is_method))

    def _stat_do(self, offset: int) -> n.Node:
        body = self.block()
        self.expect("end")
        return n.Do(body)

    def _stat_while(self, offset: int) -> n.Node:
        cond = self.expr()
        self.expect("do")
        body = self.block()
        self.expect("end")
        return n.While(cond, body)

    def _stat_repeat(self, offset: int) -> n.Node:
        self.scopes.append({})
        body = self.block(new_scope=False)
        self.expect("until")
        cond = self.expr()
        self.scopes.pop()
        return n.Repeat(body, cond)

    def _stat_if(self, offset: int) -> n.Node:
        conds, blocks = [self.expr()], []
        self.expect("then")
        blocks.append(self.block())
        while True:
            if self.accept("elseif"):
                conds.append(self.expr())
                self.expect("then")
                blocks.append(self.block())
            elif self.accept("else"):
                blocks.append(self.block())
                self.expect("end")
                return n.If(conds, blocks)
            else:
                self.expect("end")
                return n.If(conds, blocks)

    def _stat_for(self, offset: int) -> n.Node:
        names = [self.binding()]
        if self.accept("="):
            start = self.expr()
            self.expect(",")
            limit = self.expr()
            step = self.expr() if self.accept(",") else None
            self.expect("do")
            self.scopes.append({})
            local = self.declare(names[0], "loop")
            body = self.block()
            self.scopes.pop()
            self.expect("end")
            node = n.NumericFor(start, limit, step, body, local)
            local.decl = node
            return node
        while self.accept(","):
            names.append(self.binding())
        self.expect("in")
        values = self.expr_list()
        self.expect("do")
        self.scopes.append({})
        locals_ = [self.declare(name, "loop") for name in names]
        body = self.block()
        self.scopes.pop()
        self.expect("end")
        node = n.GenericFor(values, body, locals_)
        for local in locals_:
            local.decl = node
        return node

    def _stat_return(self, offset: int) -> n.Node:
        values = []
        if not (self.text() in _BLOCK_END and self.kind() != "string") and self.text() != ";":
            values = self.expr_list()
        self.accept(";")
        return n.Return(values)

    def _stat_break(self, offset: int) -> n.Node:
        return n.Break()

    def binding(self) -> str:
        name = self.name()
        if self.accept(":"):
            self.type_()
        return name

    # -- functions -----------------------------------------------------------------

    def attributes(self) -> None:
        while self.kind() == "attr":
            if self.advance() != "@[":
                continue
            while not self.accept("]"):
                self.name()
                if self.text() not in (",", "]"):
                    self.call_args()
                self.accept(",")

    def function_body(self, offset: int, name: str | None, is_method: bool) -> n.Function:
        func = n.Function(None, [], name, is_method, False)
        self.functions.append(func)
        self.scopes.append({})
        if is_method:
            func.params.append(self.declare("self", "param"))
        if self.text() == "<":
            self.generics()
        self.expect("(")
        while self.text() != ")":
            if self.accept("..."):
                func.has_vararg = True
                if self.accept(":"):
                    self.type_or_pack()
            else:
                func.params.append(self.declare(self.binding(), "param"))
            if not self.accept(","):
                break
        self.expect(")")
        if self.accept(":"):
            self.return_type()
        func.body = self.block()
        self.expect("end")
        self.scopes.pop()
        self.functions.pop()
        self.finish(func, offset)
        for param in func.params:
            param.decl = func
        return func

    # -- expressions -----------------------------------------------------------------

    def expr_list(self) -> list[n.Node]:
        values = [self.expr()]
        while self.accept(","):
            values.append(self.expr())
        return values

    def expr(self, limit: int = 0) -> n.Node:
        offset = self.start()
        if self.text() in ("not", "-", "#"):
            op = self.advance()
            left = self.finish(n.Unary(self.expr(_UNARY_PRIORITY), op), offset)
        else:
            left = self.simple()
        while True:
            priority = _BINARY.get(self.text())
            if priority is None or priority[0] <= limit:
                return left
            op = self.advance()
            right = self.expr(priority[1])
            left = self.finish(n.Binary(left, right, op), offset)

    def simple(self) -> n.Node:
        offset = self.start()
        kind, text = self.kind(), self.text()
        if kind == "number":
            node = n.Number(self.advance())
        elif kind == "string":
            node = n.String(string_value(self.advance()))
        elif kind == "interp":
            node = self.interpolated()
        elif text in ("nil", "true", "false"):
            node = n.Constant(self.advance())
        elif text == "...":
            self.advance()
            node = n.Vararg()
        elif text == "{":
            node = self.table()
        elif text == "function":
            self.advance()
            node = self.function_body(offset, None, False)
        elif kind == "attr":
            self.attributes()
            self.expect("function")
            node = self.function_body(offset, None, False)
        elif text == "if":
            node = self.if_expr()
        else:
            node = self.suffixed()
        self.finish(node, offset)
        while self.accept("::"):
            self.type_()
        return node

    def if_expr(self) -> n.Node:
        parts = []
        self.expect("if")
        while True:
            parts.append(self.expr())
            self.expect("then")
            parts.append(self.expr())
            if self.accept("elseif"):
                continue
            self.expect("else")
            parts.append(self.expr())
            return n.IfExpr(parts)

    def interpolated(self) -> n.Node:
        _, text, base = self.toks[self.pos]
        parts = []
        i = base + 1
        stop = base + len(text) - 1
        while i < stop:
            ch = self.source[i]
            if ch == "\\":
                i += 2
            elif ch == "{":
                close = _brace_end(self.source, i, self.lines.braces)
                saved = self.toks, self.pos
                self.toks, _ = tokenize(self.source, self.lines, i + 1, close - 1)
                self.pos = 0
                parts.append(self.expr())
                if self.kind() != "eof":
                    raise self.fail("malformed interpolated expression")
                self.toks, self.pos = saved
                i = close
            else:
                i += 1
        self.advance()
        return n.Interp(parts)

    def table(self) -> n.Node:
        items = []
        self.expect("{")
        while self.text() != "}":
            offset = self.start()
            if self.accept("["):
                key = self.expr()
                self.expect("]")
                self.expect("=")
                item = n.TableItem(key, self.expr(), None)
            elif self.kind() == "name" and self.text(1) == "=":
                name = self.advance()
                self.advance()
                item = n.TableItem(None, self.expr(), name)
            else:
                item = n.TableItem(None, self.expr(), None)
            items.append(self.finish(item, offset))
            if not (self.accept(",") or self.accept(";")):
                break
        self.expect("}")
        return n.Table(items)

    def name_expr(self) -> n.Node:
        offset = self.start()
        name = self.name()
        binding = self.lookup(name)
        node = self.finish(n.Name(name, binding), offset)
        if binding is not None:
            binding.reads.append(node)
        return node

    def suffixed(self) -> n.Node:
        offset = self.start()
        if self.accept("("):
            inner = self.expr()
            self.expect(")")
            node = self.finish(n.Paren(inner), offset)
        elif self.kind() == "name":
            node = self.name_expr()
        else:
            raise self.fail(f"unexpected '{self.toks[self.pos][1][:40]}'")
        while True:
            text, kind = self.text(), self.kind()
            if text == ".":
                self.advance()
                node = n.Member(node, self.name())
            elif text == "[":
                self.advance()
                node = n.Index(node, self.expr())
                self.expect("]")
            elif text == ":":
                self.advance()
                name = self.name()
                self.instantiation()
                node = n.MethodCall(node, self.call_args(), name)
            elif text in ("(", "{") or kind in ("string", "interp"):
                node = n.Call(node, self.call_args())
            elif text == "<" and self.text(1) == "<":
                self.instantiation()
                continue
            else:
                return node
            self.finish(node, offset)

    def instantiation(self) -> None:
        """Skip explicit type instantiation: ``f<<T>>()``."""
        if self.text() == "<" and self.text(1) == "<":
            self.advance()
            self.type_args()
            self.close_angle()

    def call_args(self) -> list[n.Node]:
        offset = self.start()
        if self.kind() == "string":
            return [self.finish(n.String(string_value(self.advance())), offset)]
        if self.kind() == "interp":
            return [self.finish(self.interpolated(), offset)]
        if self.text() == "{":
            return [self.finish(self.table(), offset)]
        self.expect("(")
        args = [] if self.text() == ")" else self.expr_list()
        self.expect(")")
        return args

    # -- types (validated, then discarded) ---------------------------------------------

    def close_angle(self) -> None:
        kind, text, offset = self.toks[self.pos]
        if text in (">=", ">>"):  # `Array<string>= {}`
            self.toks[self.pos] = ("op", text[1:], offset + 1)
            self.last_end = offset + 1
            return
        self.expect(">")

    def type_statement(self) -> n.Node:
        if self.accept("function"):
            self.function_body(self.start(), self.name(), False)
            return n.TypeStat()
        self.name()
        if self.text() == "<":
            self.generics()
        self.expect("=")
        self.type_()
        return n.TypeStat()

    def generics(self) -> None:
        self.expect("<")
        while self.text() not in (">", ">="):
            self.name()
            self.accept("...")
            if self.accept("="):
                self.type_or_pack()
            if not self.accept(","):
                break
        self.close_angle()

    def type_args(self) -> None:
        self.expect("<")
        while self.text() not in (">", ">="):
            self.type_or_pack()
            if not self.accept(","):
                break
        self.close_angle()

    def type_or_pack(self) -> None:
        if self.accept("..."):
            self.type_()
        elif self.kind() == "name" and self.text(1) == "...":
            self.advance()
            self.advance()
        else:
            self.type_(allow_pack=True)

    def return_type(self) -> None:
        self.type_or_pack()

    def type_(self, allow_pack: bool = False) -> None:
        if self.text() in ("|", "&"):
            self.advance()
        while True:
            self.simple_type()
            while self.accept("?"):
                pass
            if self.text() in ("|", "&"):
                self.advance()
                continue
            return

    def simple_type(self) -> None:
        text, kind = self.text(), self.kind()
        if kind == "string" or text in ("nil", "true", "false"):
            self.advance()
        elif text == "{":
            self.table_type()
        elif text == "<":
            self.generics()
            self.paren_type()
        elif text == "(":
            self.paren_type()
        elif text == "typeof" and self.text(1) == "(":
            self.advance()
            self.advance()
            self.expr()
            self.expect(")")
        elif kind == "name":
            self.advance()
            while self.accept("."):
                self.name()
            if self.text() == "<":
                self.type_args()
        else:
            raise self.fail(f"expected a type but found '{self.toks[self.pos][1][:40]}'")

    def paren_type(self) -> None:
        self.expect("(")
        while self.text() != ")":
            if self.kind() == "name" and self.text(1) == ":":
                self.advance()
                self.advance()
            self.type_or_pack()
            if not self.accept(","):
                break
        self.expect(")")
        if self.accept("->"):
            self.return_type()

    def table_type(self) -> None:
        self.expect("{")
        while self.text() != "}":
            if self.text() in ("read", "write") and (self.kind(1) == "name" or self.text(1) == "["):
                self.advance()
            if self.accept("["):
                self.type_()
                self.expect("]")
                self.expect(":")
            elif self.kind() == "name" and self.text(1) == ":":
                self.advance()
                self.advance()
            self.type_()
            if not (self.accept(",") or self.accept(";")):
                break
        self.expect("}")
