"""Hidden code in free models, and saves that can overwrite a player's progress."""

from __future__ import annotations

import bisect
import re
from collections.abc import Iterator

from .flow import Functions, global_name, place, resolve, service
from .rules import _rule
from .syntax import nodes as n
from .syntax.parser import ParsedChunk

RULES = {
    "RA310": _rule(
        "A failed load can wipe saved data",
        "Data",
        "error",
        "medium",
        "medium",
        description="A failed GetAsync is ignored, and the same data store is saved later without a check.",
        explanation="Data stores fail now and then. If loading fails here, the player continues with "
        "starting values. The next save writes those over the real data, and the player loses everything.",
        fix="Remember that loading failed and do not save for that player. Try again a few times, or ask "
        "the player to rejoin. Test it by making the load fail on purpose.",
        before='local store = game:GetService("DataStoreService"):GetDataStore("Coins")\nlocal coins = {}\n'
        "local function load(player)\n    local ok, saved = pcall(function()\n"
        "        return store:GetAsync(player.UserId)\n    end)\n    coins[player] = ok and saved or 0\nend\n"
        "local function save(player)\n    pcall(function()\n"
        "        store:SetAsync(player.UserId, coins[player])\n    end)\nend",
        after='local store = game:GetService("DataStoreService"):GetDataStore("Coins")\nlocal coins = {}\n'
        "local function load(player)\n    local ok, saved = pcall(function()\n"
        "        return store:GetAsync(player.UserId)\n    end)\n    if not ok then\n"
        '        player:Kick("Your data could not be loaded. Please rejoin.")\n        return\n    end\n'
        "    coins[player] = saved or 0\nend\nlocal function save(player)\n"
        "    if coins[player] == nil then\n        return\n    end\n    pcall(function()\n"
        "        store:SetAsync(player.UserId, coins[player])\n    end)\nend",
        limitation="Only loads and saves in the same script are compared. Another script may stop the save. "
        "Stores that hold no player data may not need this.",
    ),
    "RA502": _rule(
        "Hidden code",
        "Security",
        "error",
        "high",
        "medium",
        description="This script hides what it does.",
        explanation="It pushes code far off the screen, or disguises a call that loads code from someone "
        "else's asset. Free models with a backdoor do this. Such code can give a stranger control of "
        "your game.",
        fix="Do not play or publish the game yet. Look at the marked line, scroll far to the right, and "
        "delete the script unless you know exactly what it does. Then check the rest of that model.",
        before='local environment = getfenv()\nenvironment[string.reverse("eriuqer")](12345 + 67890)',
        after="-- Deleted, together with the free model it came from",
        limitation="Protected code from a seller you trust can look the same. Other tricks are not recognized, "
        "so no finding does not mean that a model is safe.",
    ),
    "RA503": _rule(
        "Loads code from another asset",
        "Security",
        "warning",
        "high",
        "small",
        description="The script calls require with an asset ID.",
        explanation="The code comes from Roblox when the game runs. Its owner can change it at any time, "
        "and your game runs the new version without asking you.",
        fix="Check who owns the asset. If you do not know the owner, remove the script. If you trust it, "
        "consider keeping a copy of the module inside your game.",
        before="local admin = require(1234567890)",
        after='local admin = require(game:GetService("ServerScriptService").AdminModule)',
        limitation="Some well-known admin systems and libraries work this way on purpose.",
    ),
}

_SECRET = {"require", "loadstring", "getfenv"}
_REVERSED = {name[::-1] for name in _SECRET}
_GAP = re.compile(r"[ \t]{150,}(?=\S)")
_STORES = {"GetDataStore", "GetOrderedDataStore", "GetGlobalDataStore"}
_LOGGING = re.compile(r"^(print|warn|log\w*|debug|info)$", re.I)


def _spot(chunk: ParsedChunk, offset: int, end: int) -> n.Node:
    spot = n.Constant("")
    spot.offset, spot.end = offset, end
    spot.line, spot.column = chunk.lines.locate(offset)
    spot.end_line = spot.line
    return spot


def _asset_number(expr: n.Node) -> str | None:
    """ "literal" for a number, "computed" for arithmetic that hides one."""
    expr = resolve(expr)
    if isinstance(expr, n.Number):
        return "literal"
    pending, numbers = [expr], 0
    while pending:
        part = resolve(pending.pop())
        if isinstance(part, n.Binary) and part.op in {"+", "-", "*", "/", "//"}:
            pending += (part.left, part.right)
        elif isinstance(part, n.Number):
            numbers += 1
        else:
            return None
    return "computed" if numbers else None


def _environment(expr: n.Node, changed: set[str]) -> bool:
    expr = resolve(expr)
    return isinstance(expr, n.Call) and global_name(expr.func, changed) == "getfenv"


def hidden_code(chunk: ParsedChunk, changed: set[str]) -> Iterator[tuple[str, n.Node, str | None]]:
    """Yield at most one finding per trick."""
    offsets = [token[2] for token in chunk.tokens]
    for gap in _GAP.finditer(chunk.source):
        index = bisect.bisect_left(offsets, gap.end())
        if index < len(offsets) - 1 and offsets[index] == gap.end():
            token = chunk.tokens[index]
            yield "RA502", _spot(chunk, token[2], token[2] + len(token[1])), "code far to the right"
            break
    for text in chunk.all(n.String):
        disguised = text.value in _REVERSED or (
            text.value in _SECRET and "\\" in chunk.source[text.offset : text.end]
        )
        if disguised:
            yield "RA502", text, "disguised name"
            break
    for call in chunk.all(n.Call):
        target = resolve(call.func)
        if (isinstance(target, n.Index) and _environment(target.object, changed)) or (
            isinstance(target, n.Member) and target.name in _SECRET and _environment(target.object, changed)
        ):
            yield "RA502", call, "disguised call"
            break
    computed = False
    for call in chunk.all(n.Call):
        if global_name(call.func, changed) == "require" and len(call.args) == 1:
            kind = _asset_number(call.args[0])
            if kind == "literal":
                yield "RA503", call, None
            elif kind == "computed" and not computed:
                computed = True
                yield "RA502", call, "computed asset ID"


# -- loads and saves --------------------------------------------------------------------


def _owner(node: n.Node) -> n.Function | None:
    return next((p for p in node.ancestors() if isinstance(p, n.Function)), None)


def _root(expr: n.Node) -> n.Name | None:
    expr = n.strip_parens(expr)
    while isinstance(expr, (n.Member, n.Index, n.MethodCall)):
        expr = n.strip_parens(expr.object)
    return expr if isinstance(expr, n.Name) else None


def _polarity(read: n.Node) -> tuple[n.If, int, bool] | None:
    """Find the branch a success flag decides: (statement, condition index, runs on success)."""
    node, positive = read, True
    while True:
        parent = node.parent
        if isinstance(parent, n.Paren) or (isinstance(parent, n.Binary) and parent.op in {"and", "or"}):
            node = parent
        elif isinstance(parent, n.Unary) and parent.op == "not":
            node, positive = parent, not positive
        elif isinstance(parent, n.Binary) and parent.op in {"==", "~="}:
            other = n.strip_parens(parent.right if parent.left is node else parent.left)
            if not isinstance(other, n.Constant) or other.value not in {"true", "false"}:
                return None
            if (other.value == "true") != (parent.op == "=="):
                positive = not positive
            node = parent
        elif isinstance(parent, n.If) and node in parent.conds:
            return parent, parent.conds.index(node), positive
        else:
            return None


def _handles_failure(block: n.Block) -> bool:
    """False when a failure branch only logs, returns nothing or falls back to other values."""
    for stat in block.body:
        if isinstance(stat, n.CallStat):
            func = stat.call.func if isinstance(stat.call, n.Call) else stat.call
            name = getattr(n.strip_parens(func), "name", None)
            if not (isinstance(name, str) and _LOGGING.match(name)):
                return True
        elif isinstance(stat, n.Return):
            if any(isinstance(n.strip_parens(v), (n.Constant, n.String)) for v in stat.values):
                return True
        elif isinstance(stat, n.Assign):
            if any(isinstance(n.strip_parens(v), (n.Constant, n.String, n.Number)) for v in stat.values):
                return True
        elif not isinstance(stat, n.LocalStat):
            return True
    return False


def _marks_success(func: n.Function | None, chunk: ParsedChunk) -> bool:
    """The loader stores ``true`` somewhere, which the save may check."""

    def is_true(expr: n.Node) -> bool:
        return isinstance(expr, n.Constant) and expr.value == "true"

    for stat in chunk.all(n.Assign):
        if _owner(stat) is func and any(is_true(value) for value in stat.values):
            return True
    return any(
        call.name == "SetAttribute" and _owner(call) is func and any(is_true(arg) for arg in call.args)
        for call in chunk.all(n.MethodCall)
    )


def _failure_ignored(stat: n.LocalStat, ok: n.Local) -> bool:
    for parent in stat.ancestors():
        if isinstance(parent, n.Function):
            break
        if isinstance(parent, n.LOOPS):
            return False  # Probably tries again.
    for read in ok.reads:
        branch = _polarity(read)
        if branch is None:
            call = read.parent
            if isinstance(call, n.Call) and getattr(call.func, "name", "") in {"print", "warn"}:
                continue
            if _is_fallback(read):
                continue
            return False
        decision, index, positive = branch
        failing = decision.blocks[index + 1 :] if positive else decision.blocks[index : index + 1]
        if any(_handles_failure(block) for block in failing):
            return False
    return True


def _is_fallback(read: n.Node) -> bool:
    """``ok and saved or default`` chooses starting values."""
    node, seen_or = read, False
    while isinstance(node.parent, (n.Paren, n.Binary)):
        node = node.parent
        if isinstance(node, n.Binary):
            if node.op not in {"and", "or"}:
                return False
            seen_or = seen_or or node.op == "or"
    if isinstance(node.parent, n.IfExpr):
        return node is node.parent.parts[0]
    return seen_or and isinstance(node.parent, (n.LocalStat, n.Assign, n.Return))


def _only_on_success(stat: n.Node, ok: n.Local) -> bool:
    child = stat
    for parent in stat.ancestors():
        if isinstance(parent, n.Function):
            return False
        for read in ok.reads:
            branch = _polarity(read)
            if branch is None:
                continue
            decision, index, positive = branch
            if parent is decision and positive and child is decision.blocks[index]:
                return True
            if (
                isinstance(parent, n.Block)
                and decision in parent.body
                and not positive
                and child in parent.body
                and parent.body.index(decision) < parent.body.index(child)
                and decision.blocks[index].body
                and isinstance(decision.blocks[index].body[-1], n.Return)
            ):
                return True
        child = parent
    return False


class _Saves:
    def __init__(self, chunk: ParsedChunk, changed: set[str]) -> None:
        self.chunk = chunk
        self.changed = changed

    def guarded(self, write: n.Node, store: tuple, loader: n.Function | None, ok: n.Local) -> bool:
        """True when some condition may stop the save after a failed load."""
        saver = _owner(write)
        while saver is not None and isinstance(saver.parent, (n.Call, n.MethodCall)):
            caller = saver.parent
            if not isinstance(caller, n.Call) or global_name(caller.func, self.changed) not in {
                "pcall",
                "xpcall",
            }:
                break
            saver = _owner(saver)
        return any(self._stops(cond, store, saver, loader, ok) for cond in self._conditions(write, saver))

    @staticmethod
    def _conditions(write: n.Node, saver: n.Function | None) -> Iterator[n.Node]:
        child = write
        for parent in write.ancestors():
            if parent is saver:
                return
            if isinstance(parent, n.If):
                yield from parent.conds
            elif isinstance(parent, n.Block) and child in parent.body:
                for stat in parent.body[: parent.body.index(child)]:
                    if isinstance(stat, n.If) and any(
                        block.body and isinstance(block.body[-1], (n.Return, n.Continue))
                        for block in stat.blocks
                    ):
                        yield from stat.conds
            child = parent

    def _stops(
        self, cond: n.Node, store: tuple, saver: n.Function | None, loader: n.Function | None, ok: n.Local
    ) -> bool:
        pending = [cond]
        while pending:
            test = n.strip_parens(pending.pop())
            if isinstance(test, n.Unary):
                pending.append(test.operand)
                continue
            if isinstance(test, n.Binary):
                pending += (test.left, test.right)
                continue
            if isinstance(test, (n.Constant, n.Number, n.String)) or place(test) == store:
                continue
            value = resolve(test)
            if isinstance(value, n.Call) and global_name(value.func, self.changed) in {
                "type",
                "typeof",
                "pcall",
                "xpcall",
                "next",
            }:
                continue
            if isinstance(value, (n.Table, n.Constant)):
                continue
            root = _root(value)
            if root is None:
                return True
            if service(root, self.changed) or root.name in {"script", "game"}:
                continue
            local = root.binding
            if saver is not None and local is not None and local in saver.params and root.name != "self":
                if isinstance(value, n.MethodCall):
                    return True  # Such as player:GetAttribute("Loaded").
                continue
            if self._filled_only_after_success(root, value, loader, ok):
                return True
        return False

    def _filled_only_after_success(
        self, root: n.Name, value: n.Node, loader: n.Function | None, ok: n.Local
    ) -> bool:
        """The save tests something. Does a failed load leave it empty?"""
        first = value
        while isinstance(first, (n.Member, n.Index, n.MethodCall)) and not isinstance(
            n.strip_parens(first.object), n.Name
        ):
            first = n.strip_parens(first.object)
        fills = []
        for stat in self.chunk.all(n.Assign):
            if _owner(stat) is not loader:
                continue
            for index, target in enumerate(stat.targets):
                own = _root(target)
                if own is None or own.name != root.name:
                    continue
                if own.binding is not root.binding and root.name != "self":
                    continue
                given = stat.values[index] if index < len(stat.values) else None
                if not (isinstance(given, n.Constant) and given.value == "nil"):
                    fills.append(stat)
        # Nothing in the loader fills it, so the test belongs to something this file cannot explain.
        return not fills or all(_only_on_success(stat, ok) for stat in fills)


def unsafe_loads(chunk: ParsedChunk, changed: set[str], functions: Functions) -> Iterator[n.Node]:
    """Loads whose failure is ignored while the same store is saved without a check."""
    calls = chunk.all(n.MethodCall)
    if not any(call.name in _STORES for call in calls):
        return
    writes: dict[tuple, list[n.Node]] = {}
    for call in calls:
        if call.name not in {"SetAsync", "UpdateAsync"} or len(call.args) < 2:
            continue
        if call.name == "UpdateAsync":
            update = functions.find(call.args[1])
            if update is None or (update.params and update.params[0].reads):
                continue  # It looks at the stored value first.
        key = place(call.object)
        if key is not None:
            writes.setdefault(key, []).append(call)
    if not writes:
        return
    saves = _Saves(chunk, changed)
    for stat in chunk.all(n.LocalStat):
        attempt = n.strip_parens(stat.values[0]) if stat.values else None
        if not isinstance(attempt, n.Call) or not attempt.args:
            continue
        if global_name(attempt.func, changed) not in {"pcall", "xpcall"}:
            continue
        body, load, store = n.strip_parens(attempt.args[0]), None, None
        if isinstance(body, n.Function):
            load = next(
                (x for x in body.walk() if isinstance(x, n.MethodCall) and x.name == "GetAsync"), None
            )
            store = place(load.object) if load is not None else None
        elif isinstance(body, n.Member) and body.name == "GetAsync":
            load, store = attempt, place(body.object)
        if load is None or store not in writes:
            continue
        ok, loader = stat.locals[0], _owner(stat)
        if not _failure_ignored(stat, ok) or _marks_success(loader, chunk):
            continue
        if any(not saves.guarded(write, store, loader, ok) for write in writes[store]):
            yield load
