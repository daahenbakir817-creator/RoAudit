"""AST node definitions.

Every node knows its source position and, after parsing, its parent. Type
annotations are validated for shape by the parser but are not kept: no rule
needs them, and dropping them keeps the tree small.
"""

from __future__ import annotations

from collections.abc import Iterator


class Local:
    """A local variable, parameter or loop variable, and how it is used."""

    __slots__ = ("name", "kind", "init", "decl", "reads", "writes", "function")

    def __init__(self, name: str, kind: str, decl: Node | None, function: Function | None) -> None:
        self.name = name
        #: "local", "param", "loop" or "function"
        self.kind = kind
        self.decl = decl
        #: The initializer, only when it maps one-to-one to this name.
        self.init: Node | None = None
        self.reads: list[Name] = []
        self.writes: list[Name] = []
        #: The function the variable is declared in (None at script level).
        self.function = function

    @property
    def constant(self) -> bool:
        return not self.writes


class Node:
    __slots__ = ("offset", "end", "line", "column", "end_line", "parent")
    fields: tuple[str, ...] = ()

    def children(self) -> Iterator[Node]:
        for field in self.fields:
            value = getattr(self, field)
            if isinstance(value, Node):
                yield value
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, Node):
                        yield item

    def walk(self) -> Iterator[Node]:
        """Yield this node and all descendants in source order."""
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(list(node.children())))

    def ancestors(self) -> Iterator[Node]:
        node = self.parent
        while node is not None:
            yield node
            node = node.parent


def _node(name: str, fields: str, extra: str = "") -> type[Node]:
    names = tuple(fields.split())
    attrs = tuple(extra.split())

    def __init__(self: Node, *args: object) -> None:
        self.parent = None
        for key, value in zip(names + attrs, args, strict=True):
            setattr(self, key, value)

    return type(name, (Node,), {"__slots__": names + attrs, "fields": names, "__init__": __init__})


# Expressions
Name = _node("Name", "", "name binding")
Constant = _node("Constant", "", "value")  # nil, true, false
Number = _node("Number", "", "text")
String = _node("String", "", "value")
Interp = _node("Interp", "parts")
Vararg = _node("Vararg", "")
Function = _node("Function", "body", "params name is_method has_vararg")
Index = _node("Index", "object key")  # a[b]
Member = _node("Member", "object", "name")  # a.b
Call = _node("Call", "func args")
MethodCall = _node("MethodCall", "object args", "name")
Binary = _node("Binary", "left right", "op")
Unary = _node("Unary", "operand", "op")
Paren = _node("Paren", "expr")
IfExpr = _node("IfExpr", "parts")  # cond, value, cond, value, ..., else
Table = _node("Table", "items")
TableItem = _node("TableItem", "key value", "name")  # [key]=value, name=value, value

# Statements
Block = _node("Block", "body")
LocalStat = _node("LocalStat", "values", "locals")
LocalFunction = _node("LocalFunction", "func", "local")
FunctionStat = _node("FunctionStat", "target func")
Assign = _node("Assign", "targets values")
CompoundAssign = _node("CompoundAssign", "target value", "op")
CallStat = _node("CallStat", "call")
Do = _node("Do", "body")
While = _node("While", "cond body")
Repeat = _node("Repeat", "body cond")
If = _node("If", "conds blocks")  # len(blocks) == len(conds) + 1 when there is an else
NumericFor = _node("NumericFor", "start limit step body", "local")
GenericFor = _node("GenericFor", "values body", "locals")
Return = _node("Return", "values")
Break = _node("Break", "")
Continue = _node("Continue", "")
TypeStat = _node("TypeStat", "")

LOOPS = (While, Repeat, NumericFor, GenericFor)


def strip_parens(node: Node) -> Node:
    while isinstance(node, Paren):
        node = node.expr
    return node
