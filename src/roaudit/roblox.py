"""Roblox lifecycle, networking and data rules. Same contract as rules.py."""

from __future__ import annotations

import bisect
import hashlib
import re
from collections.abc import Iterator
from pathlib import PurePosixPath

from .flow import (
    CONNECT,
    Functions,
    Guards,
    discarded,
    global_name,
    is_instance_new,
    resolve,
    scope,
    service,
)
from .rules import _rule
from .syntax import nodes as n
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
        explanation="Services live as long as the server or client. Every time the outer event fires, or the "
        "interface component appears, one more listener stays active and keeps its captured values, such "
        "as a player who already left.",
        fix="Keep the connection and disconnect it when its owner goes away, or connect once outside "
        "the handler and loop over the current owners.",
        before="players.PlayerAdded:Connect(function(player)\n    run.Heartbeat:Connect(function()\n"
        "        update(player)\n    end)\nend)",
        after="players.PlayerAdded:Connect(function(player)\n"
        "    listeners[player] = run.Heartbeat:Connect(function()\n        update(player)\n    end)\nend)\n"
        "players.PlayerRemoving:Connect(function(player)\n    listeners[player]:Disconnect()\n"
        "    listeners[player] = nil\nend)",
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
    "RA404": _rule(
        "Script copied into many places",
        "Structure",
        "info",
        "high",
        "medium",
        description="The place file contains the same script several times.",
        explanation="Every copy runs separately and must be fixed separately. Forgotten copies are a "
        "common source of bugs that seem to come back.",
        fix="Keep one script. Give the objects a tag and let that script handle every tagged object "
        "through CollectionService.",
        before="-- The same Script inside every coin\nscript.Parent.Touched:Connect(collect)",
        after='-- One Script\nlocal coins = game:GetService("CollectionService")\n'
        'for _, coin in coins:GetTagged("Coin") do\n    watch(coin)\nend\n'
        'coins:GetInstanceAddedSignal("Coin"):Connect(watch)',
        limitation="Only identical text in place and model files is compared. Copies that ship inside "
        "independent models can be intentional.",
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
        limitation="Only writes and destructive calls inside the handler are checked. A comparison, "
        "lookup or function call that receives the value counts as a check. Handlers that test a "
        "permission are skipped.",
    ),
}

#: Rules whose result depends on more than one file.
PROJECT_WIDE = {"RA308", "RA402", "RA403", "RA404"}

_REPEATING = {
    "PlayerAdded", "PlayerRemoving", "CharacterAdded", "CharacterRemoving", "ChildAdded", "ChildRemoved",
    "DescendantAdded", "DescendantRemoving", "OnServerEvent", "OnClientEvent", "Activated",
    "MouseButton1Click", "MouseButton1Down", "MouseButton1Up", "MouseEnter", "MouseLeave", "InputBegan",
    "InputChanged", "InputEnded", "Touched", "TouchEnded", "Changed", "Equipped", "Unequipped",
    "Triggered", "MouseClick", "Event",
}  # fmt: skip
_SIGNAL_METHODS = {
    "GetPropertyChangedSignal", "GetAttributeChangedSignal", "GetInstanceAddedSignal",
    "GetInstanceRemovedSignal",
}  # fmt: skip
_STORES = {"GetDataStore", "GetOrderedDataStore", "GetGlobalDataStore"}
_REQUESTS = {
    "GetAsync", "SetAsync", "UpdateAsync", "RemoveAsync", "IncrementAsync", "GetSortedAsync",
    "ListKeysAsync", "ListVersionsAsync", "GetVersionAsync", "GetVersionAtTimeAsync", "RemoveVersionAsync",
}  # fmt: skip
_OLD_CLASSES = {
    "BodyAngularVelocity", "BodyForce", "BodyGyro", "BodyPosition", "BodyThrust", "BodyVelocity",
    "RocketPropulsion",
}  # fmt: skip
_OLD_WORKSPACE = {
    "FindPartOnRay", "FindPartOnRayWithIgnoreList", "FindPartOnRayWithWhitelist", "FindPartsInRegion3",
    "FindPartsInRegion3WithIgnoreList", "FindPartsInRegion3WithWhiteList",
}  # fmt: skip
_CLIENT_ROOTS = {"StarterPlayer", "StarterPlayerScripts", "StarterCharacterScripts", "StarterGui",
                 "StarterPack", "ReplicatedFirst"}  # fmt: skip
_SERVER_ROOTS = {"ServerStorage", "ServerScriptService"}
_DESTRUCTIVE = {
    "Destroy", "Remove", "ClearAllChildren", "SetAttribute", "PivotTo", "MoveTo", "TakeDamage",
    "SetPrimaryPartCFrame", "SetNetworkOwner", "Kick", "BreakJoints",
}  # fmt: skip
#: Argument positions that directly change game state.
_WRITING_METHODS = {"TakeDamage": 0, "SetAttribute": 1, "PivotTo": 0, "MoveTo": 0}
#: Properties where any client-chosen value matters. Plain bookkeeping fields are not reported.
_SENSITIVE = {
    "Value", "Health", "MaxHealth", "WalkSpeed", "JumpPower", "JumpHeight", "CFrame", "Position", "Team",
    "Parent",
}  # fmt: skip
_PERMISSION = re.compile(r"admin|owner|moderator|staff|permission|allowed|authori|rank|creatorid", re.I)
_COMPARISONS = {"==", "~=", "<", ">", "<=", ">=", "and", "or"}
_PASS_THROUGH = {"Name", "Parent", "ClassName"}
MIN_LINES, MIN_TOKENS = 10, 80


def is_client(path: str, location: tuple[str, ...] | None) -> bool:
    """Decide from the script suffix first, then from the outermost known container."""
    stem = PurePosixPath(path).stem
    if stem.endswith((".client", ".server", ".plugin")):
        return stem.endswith(".client")
    parts = location if location is not None else PurePosixPath(path).parent.parts
    for part in parts:
        if part in _CLIENT_ROOTS:
            return True
        if part in _SERVER_ROOTS or part == "ReplicatedStorage":
            return False
    return False


def _service_listeners(
    chunk: ParsedChunk, changed: set[str], functions: Functions, guards: Guards
) -> Iterator[n.Node]:
    handlers = []
    for outer in chunk.all(n.MethodCall):
        if outer.name not in CONNECT or len(outer.args) != 1:
            continue
        event = resolve(outer.object)
        if isinstance(event, n.Member):
            repeating = event.name in _REPEATING
        else:
            repeating = isinstance(event, n.MethodCall) and event.name in _SIGNAL_METHODS
        handler = functions.find(outer.args[0]) if repeating else None
        if handler is not None:
            handlers.append(handler)
    handlers += _component_setups(chunk, functions)
    for handler in functions.reachable(handlers):
        for inner in scope(handler):
            if (
                not isinstance(inner, n.MethodCall)
                or inner.name not in CONNECT
                or len(inner.args) != 1
                or not discarded(inner)
            ):
                continue
            signal = resolve(inner.object)
            owned = isinstance(signal, n.Member) or (
                isinstance(signal, n.MethodCall) and signal.name in _SIGNAL_METHODS
            )
            if owned and service(signal.object, changed) and not guards.once(inner):
                yield inner


def _component_setups(chunk: ParsedChunk, functions: Functions) -> Iterator[n.Function]:
    """Functions that Roact and React run every time a component appears."""
    for stat in chunk.all(n.FunctionStat):
        if isinstance(stat.target, n.Member) and stat.target.name in {"init", "didMount"}:
            component = resolve(stat.target.object)
            if isinstance(component, n.MethodCall) and component.name == "extend":
                yield stat.func
    for call in chunk.all(n.Call):
        hook = resolve(call.func)
        if isinstance(hook, n.Member) and hook.name in {"useEffect", "useLayoutEffect"} and call.args:
            effect = functions.find(call.args[0])
            # An effect that returns something returns its cleanup.
            if effect is not None and not any(isinstance(x, n.Return) and x.values for x in scope(effect)):
                yield effect


class _Protected:
    """Functions of one file that run, directly or through helpers, under pcall or xpcall."""

    def __init__(self, chunk: ParsedChunk, changed: set[str], functions: Functions) -> None:
        self.changed = changed
        self.functions: set[n.Function] = set()
        self.names: set[str] = set()
        pending = []

        def add(target: n.Node) -> None:
            func = functions.find(target)
            if func is not None:
                pending.append(func)
            elif isinstance(n.strip_parens(target), n.Member):
                self.names.add(n.strip_parens(target).name)

        for call in chunk.all(n.Call, n.MethodCall):
            if isinstance(call, n.Call) and global_name(call.func, changed) in {"pcall", "xpcall"}:
                for arg in call.args[:1]:
                    add(arg)
            elif not self._uncaught(call):
                for arg in call.args:  # An unknown function may call it safely.
                    if isinstance(n.strip_parens(arg), (n.Name, n.Member)):
                        add(arg)
        while pending:
            func = pending.pop()
            if func in self.functions:
                continue
            self.functions.add(func)
            for node in func.walk():
                if isinstance(node, (n.Call, n.MethodCall)):
                    called = functions.called(node)
                    if called is not None:
                        pending.append(called)
                    elif isinstance(node, n.MethodCall):
                        self.names.add(node.name)
                    else:
                        add(node.func)

    def _uncaught(self, call: n.Node) -> bool:
        """Known callers that let an error in their callback end the thread."""
        if isinstance(call, n.MethodCall):
            return call.name in (*CONNECT, "Once", "BindToClose")
        callee = resolve(call.func)
        if isinstance(callee, n.Member):
            return global_name(callee.object, self.changed) in {"task", "coroutine"}
        return global_name(callee, self.changed) in {"spawn", "delay"}

    def covers(self, node: n.Node) -> bool:
        """True when protected, or when an unknown wrapper may handle the error."""
        owners = [p for p in node.ancestors() if isinstance(p, n.Function)]
        if not owners:
            return False
        owner, parent = owners[0], owners[0].parent
        if any(func in self.functions for func in owners):
            return True
        if isinstance(parent, (n.Call, n.MethodCall)):
            return not self._uncaught(parent) and getattr(parent, "func", None) is not owner
        if isinstance(node.parent, n.Return):
            return True  # A thin wrapper leaves error handling to its caller.
        if isinstance(parent, n.FunctionStat):
            return isinstance(parent.target, n.Member) and parent.target.name in self.names
        return not isinstance(parent, (n.LocalFunction, n.LocalStat))


def _creates_store(expr: n.Node, changed: set[str]) -> bool:
    store = resolve(expr)
    return (
        isinstance(store, n.MethodCall)
        and store.name in _STORES
        and service(store.object, changed) == "DataStoreService"
    )


def _store_fields(chunk: ParsedChunk, changed: set[str]) -> set[str]:
    """Fields such as ``self.store`` that only ever receive a data store in this file."""
    fields: dict[str, bool] = {}
    for stat in chunk.all(n.Assign):
        for index, target in enumerate(stat.targets):
            if isinstance(target, n.Member):
                value = stat.values[index] if index < len(stat.values) else None
                is_store = value is not None and _creates_store(value, changed)
                fields[target.name] = fields.get(target.name, True) and is_store
    return {name for name, only_stores in fields.items() if only_stores}


def _remote_handlers(chunk: ParsedChunk, functions: Functions) -> Iterator[n.Function | None]:
    for call in chunk.all(n.MethodCall):
        if call.name in (*CONNECT, "Once") and len(call.args) == 1:
            event = resolve(call.object)
            if isinstance(event, n.Member) and event.name == "OnServerEvent":
                yield functions.find(call.args[0])
    for stat in chunk.all(n.Assign):
        for target, value in zip(stat.targets, stat.values, strict=False):
            if isinstance(target, n.Member) and target.name == "OnServerInvoke":
                yield functions.find(value)
    for stat in chunk.all(n.FunctionStat):
        if isinstance(stat.target, n.Member) and stat.target.name == "OnServerInvoke":
            yield stat.func


def _uses(local: n.Local, params: set[n.Local]) -> list[tuple[str, n.Node]]:
    """Classify every read of a client value, following constant local aliases."""
    result, pending, seen = [], [local], {local}
    while pending:
        current = pending.pop()
        for read in current.reads:
            node = read
            while isinstance(node.parent, (n.Paren, n.Member)):
                node = node.parent
            stat = node.parent
            names = stat.locals if isinstance(stat, n.LocalStat) else []
            alias = next((name for name in names if name.init is node), None)
            if alias is not None and alias.constant:
                if alias not in seen:
                    seen.add(alias)
                    pending.append(alias)
            else:
                result.append((_use(read, params), read))
    return result


def _use(read: n.Node, params: set[n.Local]) -> str:
    """Classify one read of a client value: "sink", "check" or "other"."""
    node, parent = read, read.parent
    calculated = False
    while True:
        if isinstance(parent, n.Member) or (isinstance(parent, n.Index) and parent.object is node):
            if isinstance(parent.parent, n.Assign) and parent in parent.parent.targets:
                return "sink"
            if isinstance(parent.parent, n.CompoundAssign) and parent.parent.target is parent:
                return "sink"
        elif isinstance(parent, n.Binary) and parent.op not in _COMPARISONS and parent.op != "..":
            calculated = True
        elif isinstance(parent, n.Unary) and parent.op == "-":
            calculated = True
        elif not isinstance(parent, n.Paren):
            break
        node, parent = parent, parent.parent
    if isinstance(parent, n.MethodCall):
        if parent.object is node:
            return "sink" if parent.name in _DESTRUCTIVE else "check"
        position = parent.args.index(node)
        if _WRITING_METHODS.get(parent.name) == position:
            return "sink"
        return "check"
    if isinstance(parent, n.Call) and isinstance(parent.func, n.Name):
        return "other" if parent.func.name in {"print", "warn"} else "check"
    if isinstance(parent, n.CompoundAssign):
        return "sink" if isinstance(parent.target, (n.Member, n.Index)) else "other"
    if isinstance(parent, n.Assign):
        target = parent.targets[min(parent.values.index(node), len(parent.targets) - 1)]
        if isinstance(target, n.Member):
            return "sink" if calculated or target.name in _SENSITIVE else "other"
        if isinstance(target, n.Index):
            key = n.strip_parens(target.key)
            chosen_slot = isinstance(key, n.Name) and key.binding in params
            return "sink" if calculated or chosen_slot else "other"
        return "check"
    if isinstance(parent, (n.TableItem, n.Return, n.Interp)):
        return "other"
    # Being present is not a check: `if amount then` accepts any number.
    if isinstance(parent, (n.If, n.IfExpr)) or (isinstance(parent, n.Unary) and parent.op == "not"):
        return "other"
    if isinstance(parent, n.Binary) and parent.op in {"and", "or"}:
        return "other"
    # Comparisons, calls, lookups and reassigned aliases may all validate the value.
    return "check"


def _authorized(handler: n.Function) -> bool:
    """True when a condition names a permission, so the caller may be trusted."""
    for node in scope(handler):
        if isinstance(node, n.If):
            for cond in node.conds:
                for part in cond.walk():
                    name = getattr(part, "name", None)
                    if isinstance(name, str) and _PERMISSION.search(name):
                        return True
    return False


def _unchecked_arguments(chunk: ParsedChunk, functions: Functions) -> Iterator[n.Node]:
    for handler in dict.fromkeys(_remote_handlers(chunk, functions)):
        if handler is None or _authorized(handler):
            continue
        params = set(handler.params[1:])
        for param in handler.params[1:]:
            if not param.constant:
                continue
            uses = _uses(param, params)
            if all(kind != "check" for kind, _ in uses):
                yield from (read for kind, read in uses if kind == "sink")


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
    offsets = None
    for func in chunk.all(n.Function):
        body = func.body
        if func.end_line - func.line + 1 < MIN_LINES or not body.body:
            continue
        if offsets is None:
            offsets = [token[2] for token in chunk.tokens]
        first, last = bisect.bisect_left(offsets, body.offset), bisect.bisect_left(offsets, body.end)
        if last - first >= MIN_TOKENS:
            text = "\0".join(token[1] for token in chunk.tokens[first:last])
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
    functions, guards = Functions(chunk), Guards(changed)
    for node in _service_listeners(chunk, changed, functions, guards):
        yield "RA202", node, None
    for node in _unchecked_arguments(chunk, functions):
        yield "RA501", node, None
    if client:
        yield from _server_access(chunk, changed)
    fields = _store_fields(chunk, changed)
    protected = None
    for call in chunk.all(n.MethodCall):
        if call.name == "InvokeClient" and call.args:
            yield "RA306", call, None
        elif call.name in _REQUESTS and (
            _creates_store(call.object, changed)
            or (isinstance(call.object, n.Member) and call.object.name in fields)
        ):
            protected = protected or _Protected(chunk, changed, functions)
            if not protected.covers(call):
                yield "RA307", call, None
        elif call.name in _OLD_WORKSPACE and service(call.object, changed) == "Workspace":
            yield "RA309", call, call.name
    for call in chunk.all(n.Call):
        if not is_instance_new(call, changed):
            continue
        if len(call.args) == 2 and not (
            isinstance(call.args[1], n.Constant) and call.args[1].value == "nil"
        ):
            yield "RA104", call, None
        kind = resolve(call.args[0])
        if isinstance(kind, n.String) and kind.value in _OLD_CLASSES:
            yield "RA309", call, kind.value
