"""Shared, conservative reasoning about names, callbacks and guards in one file."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from .syntax import nodes as n
from .syntax.parser import ParsedChunk

# Older projects still use the lowercase alias.
CONNECT = {"Connect", "ConnectParallel", "connect"}
#: Calls that never return nil, so storing their result fills a cache.
_NON_NIL_METHODS = {"GetDescendants", "GetChildren", "Clone", "GetService", *CONNECT}


def scope(func: n.Function) -> Iterator[n.Node]:
    """Visit a single function without attributing nested callbacks to it."""
    stack = [func.body]
    while stack:
        node = stack.pop()
        if isinstance(node, n.Function):
            continue
        yield node
        stack.extend(node.children())


def global_name(expr: n.Node, changed: set[str]) -> str | None:
    expr = n.strip_parens(expr)
    if isinstance(expr, n.Name) and expr.binding is None and expr.name not in changed:
        return expr.name
    return None


def changed_globals(chunk: ParsedChunk) -> set[str]:
    """Conservatively skip built-ins written anywhere in this file."""
    changed = set()
    for kind in (n.Assign, n.CompoundAssign, n.FunctionStat):
        for stat in chunk.all(kind):
            targets = stat.targets if kind is n.Assign else (stat.target,)
            for target in targets:
                if isinstance(target, n.Name) and target.binding is None:
                    changed.add(target.name)
    return changed


def resolve(expr: n.Node) -> n.Node:
    """Follow short, immutable local alias chains. Stop on reassignment."""
    for _ in range(16):
        expr = n.strip_parens(expr)
        if not isinstance(expr, n.Name):
            break
        local = expr.binding
        if local is None or not local.constant or local.init is None:
            break
        expr = local.init
    return expr


def service(expr: n.Node, changed: set[str]) -> str | None:
    """Name the service an expression refers to, through constant local aliases."""
    expr = resolve(expr)
    if global_name(expr, changed) in {"workspace", "Workspace"}:
        return "Workspace"
    if isinstance(expr, n.Member) and global_name(expr.object, changed) == "game":
        return expr.name
    if isinstance(expr, n.MethodCall) and expr.name == "GetService" and len(expr.args) == 1:
        key = resolve(expr.args[0])
        if isinstance(key, n.String) and global_name(expr.object, changed) == "game":
            return key.value
    return None


def is_instance_new(node: n.Node, changed: set[str]) -> bool:
    if not isinstance(node, n.Call):
        return False
    target = resolve(node.func)
    return (
        isinstance(target, n.Member)
        and target.name == "new"
        and global_name(target.object, changed) == "Instance"
        and bool(node.args)
    )


def discarded(call: n.Node) -> bool:
    """True when nothing can use the returned value."""
    parent = call.parent
    if isinstance(parent, n.CallStat):
        return True
    return isinstance(parent, n.LocalStat) and any(
        local.init is call and not local.reads for local in parent.locals
    )


def place(expr: n.Node) -> tuple | None:
    """A comparable key for a variable, field or table slot, such as ``self.parts[id]``."""
    path = []
    while True:
        expr = n.strip_parens(expr)
        if isinstance(expr, n.Member):
            path.append(expr.name)
        elif isinstance(expr, n.Index):
            key = n.strip_parens(expr.key)
            if isinstance(key, n.String):
                path.append(key.value)
            elif isinstance(key, n.Number):
                path.append(("number", key.text))
            else:
                # One dynamic part is enough for cache[player] and cache[player.UserId].
                names = []
                while isinstance(key, n.Member):
                    names.append(key.name)
                    key = n.strip_parens(key.object)
                if not isinstance(key, n.Name):
                    return None
                path.append(("name", key.name, id(key.binding), *names))
        elif isinstance(expr, n.Name):
            # Every method has its own "self", which still means the same object.
            identity = 0 if expr.name == "self" else id(expr.binding)
            return (expr.name, identity, *reversed(path))
        else:
            return None
        expr = expr.object


class Functions:
    """Find the function a callback or call refers to, when only one can be meant."""

    def __init__(self, chunk: ParsedChunk) -> None:
        self._globals: dict[str, list[n.Node]] = {}
        self._fields: dict[str, list[tuple[tuple | None, n.Node]]] = {}
        for stat in chunk.all(n.FunctionStat):
            self._define(stat.target, stat.func)
        for stat in chunk.all(n.Assign):
            for index, target in enumerate(stat.targets):
                self._define(target, stat.values[index] if index < len(stat.values) else stat)

    def _define(self, target: n.Node, value: n.Node) -> None:
        if isinstance(target, n.Name) and target.binding is None:
            self._globals.setdefault(target.name, []).append(value)
        elif isinstance(target, n.Member):
            self._fields.setdefault(target.name, []).append((place(target.object), value))

    def find(self, expr: n.Node) -> n.Function | None:
        expr = resolve(expr)
        if isinstance(expr, n.Name) and expr.binding is None:
            options = self._globals.get(expr.name, [])
            expr = options[0] if len(options) == 1 else expr
        elif isinstance(expr, n.Member):
            expr = self._field(expr.object, expr.name) or expr
        return expr if isinstance(expr, n.Function) else None

    def called(self, node: n.Node) -> n.Function | None:
        """The local function run by a call, including ``self:Update()``."""
        if isinstance(node, n.Call):
            return self.find(node.func)
        if isinstance(node, n.MethodCall):
            found = self._field(node.object, node.name)
            return found if isinstance(found, n.Function) else None
        return None

    def _spawned(self, node: n.Node) -> n.Function | None:
        if not isinstance(node, n.Call) or not node.args:
            return None
        func = n.strip_parens(node.func)
        starts = isinstance(func, n.Name) and func.binding is None and func.name == "spawn"
        if isinstance(func, n.Member) and isinstance(func.object, n.Name) and func.object.name == "task":
            starts = func.name in {"spawn", "defer", "delay"}
        return (
            self.find(node.args[-1] if starts and func.name == "delay" else node.args[0])
            if starts
            else None
        )

    def _field(self, owner: n.Node, name: str) -> n.Node | None:
        options = self._fields.get(name, [])
        if len(options) != 1:
            return None
        key = place(owner)
        is_self = key is not None and len(key) == 2 and key[0] == "self"
        return options[0][1] if key is not None and (is_self or key == options[0][0]) else None

    def reachable(self, roots: Iterable[n.Function], spawned: bool = False) -> list[n.Function]:
        """The given functions plus local helpers they call unconditionally, each once.

        With spawned, also functions handed to task.spawn, task.defer and task.delay.
        """
        order = list(dict.fromkeys(roots))
        seen = set(order)
        for current in order:  # Grows while iterating.
            for node in scope(current):
                helper = self.called(node)
                if helper is None and spawned:
                    helper = self._spawned(node)
                if helper is not None and helper not in seen and always_runs(node, current):
                    seen.add(helper)
                    order.append(helper)
        return order


def always_runs(node: n.Node, func: n.Function) -> bool:
    """True when no condition stands between a function and a node inside it."""
    child = node
    for parent in node.ancestors():
        if parent is func:
            return True
        if isinstance(parent, n.If) and child is not parent.conds[0]:
            return False
        if isinstance(parent, n.IfExpr) and child is not parent.parts[0]:
            return False
        if isinstance(parent, n.Binary) and parent.op in {"and", "or"} and child is not parent.left:
            return False
        if isinstance(parent, n.Block) and _throttled(parent, child):
            return False
        child = parent
    return False


def _throttled(block: n.Block, child: n.Node) -> bool:
    """True after ``if now - last < 1 then return end``, which skips most runs."""
    for stat in block.body[:12]:
        if stat is child:
            break
        if isinstance(stat, n.If) and stat.blocks[0].body and isinstance(stat.blocks[0].body[-1], n.Return):
            cond = n.strip_parens(stat.conds[0])
            if isinstance(cond, n.Binary) and cond.op in {"<", ">", "<=", ">="}:
                return True
    return False


class Guards:
    """Recognize code that runs once because it fills the variable that guards it."""

    def __init__(self, changed: set[str]) -> None:
        self.changed = changed
        self._filled: dict[n.Block, set[tuple]] = {}
        self._returns: dict[n.Block, dict[tuple, int]] = {}
        self._index: dict[n.Block, dict[n.Node, int]] = {}
        self._stopped: dict[n.Block, int | None] = {}

    def once(self, node: n.Node) -> bool:
        child, filled = node, set()
        for parent in node.ancestors():
            if isinstance(parent, n.Function):
                return False
            if isinstance(parent, n.Block):
                if self._after_return(parent, child) or self._after_disconnect(parent, child):
                    return True
                filled |= self._assigned(parent)
            elif isinstance(parent, n.If) and isinstance(child, n.Block):
                if self._missing(parent, child) & filled:
                    return True
            elif isinstance(parent, n.Binary) and parent.op == "or" and child is parent.right:
                stat = parent.parent
                if isinstance(stat, n.Assign) and len(stat.targets) == len(stat.values) == 1:
                    left = place(parent.left)
                    if left is not None and left == place(stat.targets[0]):
                        return True
            child = parent
        return False

    def _never_nil(self, value: n.Node) -> bool:
        value = resolve(value)
        if isinstance(value, (n.Table, n.Function, n.String, n.Number, n.Interp)):
            return True
        if isinstance(value, n.Constant):
            return value.value == "true"
        if isinstance(value, n.MethodCall):
            waits = value.name == "WaitForChild" and len(value.args) == 1
            return waits or value.name in _NON_NIL_METHODS
        return is_instance_new(value, self.changed)

    def _assigned(self, block: n.Block) -> set[tuple]:
        if block not in self._filled:
            filled = set()
            for stat in block.body:
                if isinstance(stat, n.Assign):
                    for target, value in zip(stat.targets, stat.values, strict=False):
                        key = place(target)
                        if key is not None and self._never_nil(value):
                            filled.add(key)
            self._filled[block] = filled
        return self._filled[block]

    def _after_disconnect(self, block: n.Block, child: n.Node) -> bool:
        """Code after ``connection:Disconnect()`` in the same block is the last run."""
        if block not in self._stopped:
            self._stopped[block] = next(
                (
                    index
                    for index, stat in enumerate(block.body)
                    if isinstance(stat, n.CallStat)
                    and isinstance(stat.call, n.MethodCall)
                    and stat.call.name in {"Disconnect", "UnbindFromRenderStep"}
                ),
                None,
            )
        stop = self._stopped[block]
        return stop is not None and child.offset > block.body[stop].offset

    def _after_return(self, block: n.Block, child: n.Node) -> bool:
        """``if x then return end ... x = value`` leaves early on later runs."""
        if block not in self._returns:
            returns: dict[tuple, int] = {}
            for index, stat in enumerate(block.body):
                if (
                    isinstance(stat, n.If)
                    and len(stat.blocks) == 1
                    and stat.blocks[0].body
                    and isinstance(stat.blocks[0].body[-1], n.Return)
                ):
                    key = _present(stat.conds[0])
                    if key is not None:
                        returns.setdefault(key, index)
            self._returns[block] = returns
            self._index[block] = {stat: index for index, stat in enumerate(block.body)} if returns else {}
        returns = self._returns[block]
        if not returns:
            return False
        position = self._index[block].get(child, -1)
        return any(index < position and key in self._assigned(block) for key, index in returns.items())

    @staticmethod
    def _missing(stat: n.If, block: n.Block) -> set[tuple]:
        """Places known to be empty when this branch runs."""
        index = stat.blocks.index(block)
        missing = {key for cond in stat.conds[:index] if (key := _present(cond)) is not None}
        if index < len(stat.conds):
            pending = [stat.conds[index]]
            while pending:
                cond = n.strip_parens(pending.pop())
                if isinstance(cond, n.Binary) and cond.op in {"and", "or"}:
                    pending += (cond.left, cond.right)
                elif isinstance(cond, n.Unary) and cond.op == "not":
                    missing.add(place(cond.operand))
                elif isinstance(cond, n.Binary) and cond.op == "==":
                    missing.add(_other_than_nil(cond))
        return missing - {None}


def _other_than_nil(cond: n.Node) -> tuple | None:
    for side, other in ((cond.left, cond.right), (cond.right, cond.left)):
        side = n.strip_parens(side)
        if isinstance(side, n.Constant) and side.value == "nil":
            return place(other)
    return None


def _present(cond: n.Node) -> tuple | None:
    """The place a condition proves to be filled: ``x`` or ``x ~= nil``."""
    cond = n.strip_parens(cond)
    if isinstance(cond, n.Binary):
        return _other_than_nil(cond) if cond.op == "~=" else None
    return place(cond)
