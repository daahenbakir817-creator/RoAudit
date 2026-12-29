"""Roblox lifecycle, networking and data rules. Same contract as rules.py."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import PurePosixPath

from .rules import _CONNECT, _global_name, _resolve, _rule, reach
from .syntax import nodes as n
from .syntax.lexer import tokenize
from .syntax.parser import ParsedChunk

RULES = {
    "RA104": _rule(
        "Parent passed to Instance.new",
        "Performance",
        "info",
        "high",
        "small",
        description="Instance.new receives a parent as its second argument.",
        explanation="The instance enters the tree before its properties are set, so each later "
        "property change can trigger extra replication, layout or physics work. Roblox recommends "
        "setting Parent last.",
        fix="Create the instance without a parent, set its properties, then assign Parent.",
        before='local part = Instance.new("Part", workspace)\npart.Anchored = true',
        after='local part = Instance.new("Part")\npart.Anchored = true\npart.Parent = workspace',
        limitation="The cost is small for rarely created instances or when no property is set afterwards.",
    ),
    "RA202": _rule(
        "Service listener added by a repeating event",
        "Resources",
        "warning",
        "medium",
        "medium",
        description="A repeating event handler connects to a service event and discards the connection.",
        explanation="Services live as long as the server or client. Every time the outer event fires, one "
        "more listener stays active and keeps its captured values, such as a player who already left.",
        fix="Keep the connection and disconnect it when its owner goes away, or connect once outside "
        "the handler and loop over the current owners.",
        before="players.PlayerAdded:Connect(function(player)\n    run.Heartbeat:Connect(function()\n"
        "        update(player)\n    end)\nend)",
        after="players.PlayerAdded:Connect(function(player)\n"
        "    local connection = run.Heartbeat:Connect(function()\n        update(player)\n    end)\n"
        "    player.Destroying:Once(function()\n        connection:Disconnect()\n    end)\nend)",
        limitation="A guard can make the handler connect only once. Handlers reached through other "
        "modules are not followed.",
    ),
    "RA306": _rule(
        "Server waits for a client reply",
        "Roblox",
        "warning",
        "high",
        "medium",
        description="The script calls RemoteFunction:InvokeClient.",
        explanation="If the client never returns, this server thread waits forever. If the client "
        "errors or leaves, the call errors on the server.",
        fix="Send a RemoteEvent and let the client answer with its own RemoteEvent. Track a "
        "deadline on the server and validate the answer.",
        before="local choice = askChoice:InvokeClient(player)",
        after="askChoice:FireClient(player)\n-- The reply arrives through a server-side event handler.",
        limitation="A custom object could have a method with the same name.",
    ),
    "RA307": _rule(
        "Data store request without error handling",
        "Data",
        "warning",
        "medium",
        "small",
        description="A data store request runs outside pcall.",
        explanation="Data store requests are network calls that can fail. An uncaught error stops this "
        "thread, which can skip loading or saving a player's data.",
        fix="Wrap the request in pcall, check the result and decide what happens on failure. Never "
        "save default data after a failed load.",
        before='local store = game:GetService("DataStoreService"):GetDataStore("Coins")\n'
        "local coins = store:GetAsync(key)",
        after='local store = game:GetService("DataStoreService"):GetDataStore("Coins")\n'
        "local ok, coins = pcall(function()\n    return store:GetAsync(key)\nend)\n"
        'if not ok then\n    warn("Load failed", coins)\nend',
        limitation="Only stores created in the same file are recognized. Functions that directly return "
        "the request are skipped. Callers in other files may already handle the error.",
    ),
    "RA308": _rule(
        "ProcessReceipt assigned in several scripts",
        "Data",
        "error",
        "medium",
        "medium",
        description="More than one file assigns MarketplaceService.ProcessReceipt.",
        explanation="The callback holds one function. A later assignment replaces an earlier one, so "
        "some purchases may never be granted.",
        fix="Keep one receipt handler on the server and dispatch by ProductId inside it.",
        before="-- Coins.server.luau and Pets.server.luau\nmarketplace.ProcessReceipt = grant",
        after="-- Purchases.server.luau only\nmarketplace.ProcessReceipt = function(receipt)\n"
        "    return handlers[receipt.ProductId](receipt)\nend",
        limitation="Files used by different places of one experience do not conflict. Pass the "
        "matching Rojo project to scan one place.",
    ),
    "RA309": _rule(
        "Deprecated Roblox API",
        "Roblox",
        "info",
        "high",
        "medium",
        description="The script uses a class or method that Roblox marks as deprecated.",
        explanation="Deprecated APIs keep working for now but receive no improvements.",
        fix="Use mover constraints such as LinearVelocity, AlignOrientation and AlignPosition, or "
        "Workspace:Raycast and Workspace:GetPartBoundsInBox. Test, because behavior differs.",
        before='local mover = Instance.new("BodyVelocity")',
        after='local mover = Instance.new("LinearVelocity")',
        limitation="A short, verified list is checked, not the whole engine API.",
    ),
    "RA402": _rule(
        "Client code reads a server-only container",
        "Structure",
        "error",
        "high",
        "small",
        description="A client script looks inside ServerStorage or ServerScriptService.",
        explanation="Contents of these services never reach clients. A direct access errors and "
        "WaitForChild waits for something that will not arrive.",
        fix="Move shared content to ReplicatedStorage, or ask the server through a remote.",
        before='-- Menu.client.luau\nlocal storage = game:GetService("ServerStorage")\n'
        "local items = require(storage.Items)",
        after='-- Menu.client.luau\nlocal storage = game:GetService("ReplicatedStorage")\n'
        "local items = require(storage.Items)",
        limitation="Client scripts are recognized by the .client suffix or their place in the tree. "
        "Files that check IsServer or IsStudio are skipped.",
    ),
    "RA403": _rule(
        "Duplicated function body",
        "Quality",
        "info",
        "high",
        "medium",
        description="A function body is token-for-token identical to an earlier one.",
        explanation="A fix applied to one copy is easily forgotten in the others.",
        fix="Move the shared code into one module and require it where needed.",
        before="-- The same long function in Shop.luau and Trade.luau",
        after="-- Shop.luau and Trade.luau both require Prices.luau",
        limitation="Only exact copies of at least 10 lines and 80 tokens are found. Identical text can "
        "still refer to different variables outside the function.",
    ),
    "RA501": _rule(
        "Unchecked value from a client",
        "Security",
        "warning",
        "medium",
        "small",
        description="A server remote handler acts on a client argument that it never checks.",
        explanation="A client can send any value of any type. Acting on it directly can let one player "
        "destroy objects or set their own currency.",
        fix="Check the type, range and ownership on the server before using the value. For amounts, "
        "also reject NaN, or look the amount up on the server instead.",
        before="buy.OnServerEvent:Connect(function(player, amount)\n"
        "    player.leaderstats.Coins.Value += amount\nend)",
        after="buy.OnServerEvent:Connect(function(player, itemId)\n    local price = prices[itemId]\n"
        "    if price then\n        purchase(player, itemId, price)\n    end\nend)",
        limitation="Only direct writes and destructive calls inside the handler are checked. Any "
        "comparison, condition or function call that receives the value counts as a check.",
    ),
}

#: Rules whose result depends on more than one file.
PROJECT_WIDE = {"RA308", "RA402", "RA403"}

_REPEATING = {
    "PlayerAdded", "PlayerRemoving", "CharacterAdded", "CharacterRemoving", "ChildAdded", "ChildRemoved",
    "DescendantAdded", "DescendantRemoving", "OnServerEvent", "OnClientEvent", "Activated",
    "MouseButton1Click", "MouseButton1Down", "MouseButton1Up", "MouseEnter", "MouseLeave", "InputBegan",
    "InputChanged", "InputEnded", "Touched", "TouchEnded", "Changed", "Equipped", "Unequipped",
    "Triggered", "MouseClick",
}  # fmt: skip
_SIGNAL_METHODS = {
    "GetPropertyChangedSignal", "GetAttributeChangedSignal", "GetInstanceAddedSignal",
    "GetInstanceRemovedSignal",
}  # fmt: skip
_STORES = {"GetDataStore", "GetOrderedDataStore", "GetGlobalDataStore"}
_REQUESTS = {
    "GetAsync", "SetAsync", "UpdateAsync", "RemoveAsync", "IncrementAsync", "GetSortedAsync",
}  # fmt: skip
_OLD_CLASSES = {"BodyVelocity", "BodyGyro", "BodyPosition", "RocketPropulsion"}
_OLD_WORKSPACE = {
    "FindPartOnRay", "FindPartOnRayWithIgnoreList", "FindPartOnRayWithWhitelist", "FindPartsInRegion3",
}  # fmt: skip
_CLIENT_ROOTS = {"StarterPlayer", "StarterPlayerScripts", "StarterCharacterScripts", "StarterGui",
                 "StarterPack", "ReplicatedFirst"}  # fmt: skip
_SERVER_ROOTS = {"ServerStorage", "ServerScriptService"}
_DESTRUCTIVE = {
    "Destroy", "Remove", "ClearAllChildren", "SetAttribute", "PivotTo", "MoveTo", "TakeDamage",
    "SetPrimaryPartCFrame", "SetNetworkOwner", "Kick", "BreakJoints",
}  # fmt: skip
_COMPARISONS = {"==", "~=", "<", ">", "<=", ">=", "and", "or"}
_PASS_THROUGH = {"Name", "Parent", "ClassName"}
MIN_LINES, MIN_TOKENS = 10, 80


def is_client(path: str, location: tuple[str, ...] | None) -> bool:
    """Decide from the script suffix first, then from the innermost known container."""
    stem = PurePosixPath(path).stem
    if stem.endswith((".client", ".server")):
        return stem.endswith(".client")
    parts = location if location is not None else PurePosixPath(path).parent.parts
    for part in reversed(parts):
        if part in _CLIENT_ROOTS:
            return True
        if part in _SERVER_ROOTS or part == "ReplicatedStorage":
            return False
    return False


def service(expr: n.Node, changed: set[str]) -> str | None:
    """Name the service an expression refers to, through constant local aliases."""
    expr = _resolve(expr)
    if _global_name(expr, changed) in {"workspace", "Workspace"}:
        return "Workspace"
    if isinstance(expr, n.Member) and _global_name(expr.object, changed) == "game":
        return expr.name
    if isinstance(expr, n.MethodCall) and expr.name == "GetService" and len(expr.args) == 1:
        key = _resolve(expr.args[0])
        if isinstance(key, n.String) and _global_name(expr.object, changed) == "game":
            return key.value
    return None


def _discarded(call: n.Node) -> bool:
    parent = call.parent
    if isinstance(parent, n.CallStat):
        return True
    return isinstance(parent, n.LocalStat) and any(
        local.init is call and not local.reads for local in parent.locals
    )


def _service_listeners(chunk: ParsedChunk, changed: set[str]) -> Iterator[n.Node]:
    seen = set()
    for outer in chunk.all(n.MethodCall):
        if outer.name not in _CONNECT or len(outer.args) != 1:
            continue
        event = _resolve(outer.object)
        if isinstance(event, n.Member):
            repeating = event.name in _REPEATING
        else:
            repeating = isinstance(event, n.MethodCall) and event.name in _SIGNAL_METHODS
        handler = _resolve(outer.args[0])
        if not repeating or not isinstance(handler, n.Function):
            continue
        for inner in reach(handler):
            if (
                not isinstance(inner, n.MethodCall)
                or inner.name not in _CONNECT
                or len(inner.args) != 1
                or inner in seen
                or not _discarded(inner)
            ):
                continue
            signal = _resolve(inner.object)
            owned = isinstance(signal, n.Member) or (
                isinstance(signal, n.MethodCall) and signal.name in _SIGNAL_METHODS
            )
            if owned and service(signal.object, changed):
                seen.add(inner)
                yield inner


class _Protected:
    """Functions of one file that run, or are called, under pcall or xpcall."""

    def __init__(self, chunk: ParsedChunk, changed: set[str]) -> None:
        self.changed = changed
        self.locals: set[n.Local] = set()
        self.names: set[str] = set()
        for call in chunk.all(n.Call):
            if _global_name(call.func, changed) not in {"pcall", "xpcall"} or not call.args:
                continue
            target = n.strip_parens(call.args[0])
            if isinstance(target, n.Function):
                for node in target.walk():
                    if isinstance(node, n.Call):
                        self._add(n.strip_parens(node.func))
                    elif isinstance(node, n.MethodCall):
                        self.names.add(node.name)
            else:
                self._add(target)

    def _add(self, target: n.Node) -> None:
        if isinstance(target, n.Name) and target.binding is not None:
            self.locals.add(target.binding)
        elif isinstance(target, (n.Name, n.Member)):
            self.names.add(target.name)

    def covers(self, node: n.Node) -> bool:
        """True when protected, or when an unknown wrapper may handle the error."""
        owner = next((p for p in node.ancestors() if isinstance(p, n.Function)), None)
        if owner is None:
            return False
        if isinstance(node.parent, n.Return):
            return True  # A thin wrapper leaves error handling to its caller.
        parent = owner.parent
        if isinstance(parent, n.LocalFunction):
            return parent.local in self.locals
        if isinstance(parent, n.LocalStat):
            return any(local.init is owner and local in self.locals for local in parent.locals)
        if isinstance(parent, n.FunctionStat):
            target = parent.target
            if isinstance(target, n.Name) and target.binding is not None:
                return target.binding in self.locals
            return target.name in self.names
        if isinstance(parent, n.MethodCall) and parent.name in (*_CONNECT, "Once", "BindToClose"):
            return False
        if isinstance(parent, n.Call):
            callee = n.strip_parens(parent.func)
            return not (
                isinstance(callee, n.Member) and _global_name(callee.object, self.changed) == "task"
            )
        return True


def _is_store(expr: n.Node, changed: set[str]) -> bool:
    store = _resolve(expr)
    return (
        isinstance(store, n.MethodCall)
        and store.name in _STORES
        and service(store.object, changed) == "DataStoreService"
    )


def _remote_handlers(chunk: ParsedChunk) -> Iterator[n.Function]:
    for call in chunk.all(n.MethodCall):
        if call.name in (*_CONNECT, "Once") and len(call.args) == 1:
            event = _resolve(call.object)
            if isinstance(event, n.Member) and event.name == "OnServerEvent":
                yield _resolve(call.args[0])
    for stat in chunk.all(n.Assign):
        for target, value in zip(stat.targets, stat.values, strict=False):
            if isinstance(target, n.Member) and target.name == "OnServerInvoke":
                yield _resolve(value)
    for stat in chunk.all(n.FunctionStat):
        if isinstance(stat.target, n.Member) and stat.target.name == "OnServerInvoke":
            yield stat.func


def _use(read: n.Node) -> str:
    """Classify one read of a client value: "sink", "check" or "other"."""
    node, parent = read, read.parent
    calculated = False
    while True:
        if isinstance(parent, n.Paren):
            pass
        elif isinstance(parent, n.Member) or (isinstance(parent, n.Index) and parent.object is node):
            if isinstance(parent.parent, n.Assign) and parent in parent.parent.targets:
                return "sink"
            if isinstance(parent.parent, n.CompoundAssign) and parent.parent.target is parent:
                return "sink"
        elif isinstance(parent, n.Binary) and parent.op not in _COMPARISONS and parent.op != "..":
            calculated = True
        elif isinstance(parent, n.Unary) and parent.op == "-":
            calculated = True
        else:
            break
        node, parent = parent, parent.parent
    if isinstance(parent, n.MethodCall) and parent.object is node:
        return "sink" if parent.name in _DESTRUCTIVE else "check"
    if isinstance(parent, n.CompoundAssign):
        return "sink" if isinstance(parent.target, n.Member) else "other"
    if isinstance(parent, n.Assign):
        target = parent.targets[min(parent.values.index(node), len(parent.targets) - 1)]
        written = isinstance(target, n.Member) and (calculated or target.name == "Value")
        return "sink" if written else "other"
    if isinstance(parent, (n.TableItem, n.Return, n.Interp)):
        return "other"
    # Conditions, comparisons, calls, lookups and aliases may all validate the value.
    return "check"


def _unchecked_arguments(chunk: ParsedChunk) -> Iterator[n.Node]:
    seen = set()
    for handler in _remote_handlers(chunk):
        if not isinstance(handler, n.Function) or handler in seen:
            continue
        seen.add(handler)
        for param in handler.params[1:]:
            if not param.constant:
                continue
            uses = [(_use(read), read) for read in param.reads]
            if all(kind != "check" for kind, _ in uses):
                yield from (read for kind, read in uses[:] if kind == "sink")


def receipts(chunk: ParsedChunk, changed: set[str]) -> list[n.Node]:
    """Assignments to MarketplaceService.ProcessReceipt."""
    targets = [t for stat in chunk.all(n.Assign) for t in stat.targets]
    targets += [stat.target for stat in chunk.all(n.FunctionStat)]
    return [
        t
        for t in targets
        if isinstance(t, n.Member)
        and t.name == "ProcessReceipt"
        and service(t.object, changed) == "MarketplaceService"
    ]


def bodies(chunk: ParsedChunk) -> Iterator[tuple[n.Function, str]]:
    """Yield large functions with a digest of their body's tokens."""
    for func in chunk.all(n.Function):
        body = func.body
        if func.end_line - func.line + 1 < MIN_LINES or not body.body:
            continue
        tokens, _ = tokenize(chunk.source, chunk.lines, body.offset, body.end)
        if len(tokens) > MIN_TOKENS:
            text = "\0".join(token[1] for token in tokens[:-1])
            names = ",".join(param.name for param in func.params)
            yield func, hashlib.sha256(f"{names}\n{text}".encode("utf-8", "replace")).hexdigest()


def _server_access(chunk: ParsedChunk, changed: set[str]) -> Iterator[tuple[str, n.Node, str]]:
    for node in chunk.all(n.Member, n.MethodCall, n.Name):
        if node.name in {"IsServer", "IsStudio"}:
            return
    reported = set()
    for node in chunk.all(n.Member, n.Index, n.MethodCall):
        name = service(node.object, changed)
        if name not in _SERVER_ROOTS or name in reported:
            continue
        if not isinstance(node, n.Index) and node.name in _PASS_THROUGH:
            continue
        reported.add(name)
        yield "RA402", node, name


def analyze(
    chunk: ParsedChunk, changed: set[str], client: bool = False
) -> Iterator[tuple[str, n.Node, str | None]]:
    """Emit (rule ID, source node, catalogued API name or None)."""
    for node in _service_listeners(chunk, changed):
        yield "RA202", node, None
    for node in _unchecked_arguments(chunk):
        yield "RA501", node, None
    if client:
        yield from _server_access(chunk, changed)
    protected = None
    for call in chunk.all(n.MethodCall):
        if call.name == "InvokeClient" and call.args:
            yield "RA306", call, None
        elif call.name in _REQUESTS and _is_store(call.object, changed):
            protected = protected or _Protected(chunk, changed)
            if not protected.covers(call):
                yield "RA307", call, None
        elif call.name in _OLD_WORKSPACE and service(call.object, changed) == "Workspace":
            yield "RA309", call, call.name
    for call in chunk.all(n.Call):
        target = n.strip_parens(call.func)
        if (
            not isinstance(target, n.Member)
            or target.name != "new"
            or _global_name(target.object, changed) != "Instance"
            or not call.args
        ):
            continue
        if len(call.args) == 2 and not (
            isinstance(call.args[1], n.Constant) and call.args[1].value == "nil"
        ):
            yield "RA104", call, None
        kind = _resolve(call.args[0])
        if isinstance(kind, n.String) and kind.value in _OLD_CLASSES:
            yield "RA309", call, kind.value
