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
from .hazards import hidden_code, unsafe_loads
from .rules import _rule
from .syntax import nodes as n
from .syntax.parser import ParsedChunk

RULES = {
    "RA104": _rule(
        "Parent is set before the other properties",
        "Performance",
        "info",
        "high",
        "small",
        description="Instance.new gets a parent, and properties are set afterwards.",
        explanation="The object is already in the game when its properties change. Each change can cost"
        " extra work. Roblox recommends setting Parent last.",
        fix="Create the object without a parent, set its properties, and set Parent as the last step.",
        before='local part = Instance.new("Part", workspace)\npart.Anchored = true',
        after='local part = Instance.new("Part")\npart.Anchored = true\npart.Parent = workspace',
        limitation="The cost is small for rarely created instances or when no property is set afterwards.",
    ),
    "RA202": _rule(
        "Listeners pile up and are never removed",
        "Resources",
        "warning",
        "medium",
        "medium",
        description="An event that fires many times connects to a game service each time and forgets "
        "the connection.",
        explanation="Each time this runs, one more listener is added. It keeps running after the player"
        " has left or the screen has closed, so a server that runs for a long time gets "
        "slower.",
        fix="Keep the connection and disconnect it when the player leaves or the screen closes."
        " Or connect once and loop over the players inside.",
        before="players.PlayerAdded:Connect(function(player)\n    run.Heartbeat:Connect(function()\n"
        "        update(player)\n    end)\nend)",
        after="local listeners = {}\nplayers.PlayerAdded:Connect(function(player)\n"
        "    listeners[player] = run.Heartbeat:Connect(function()\n        update(player)\n    end)\nend)\n"
        "players.PlayerRemoving:Connect(function(player)\n    listeners[player]:Disconnect()\n"
        "    listeners[player] = nil\nend)",
        limitation="It does no harm if this code really runs only once. Code in other scripts is not "
        "followed.",
    ),
    "RA306": _rule(
        "The server waits for a player's answer",
        "Roblox",
        "warning",
        "high",
        "medium",
        description="The server calls InvokeClient.",
        explanation="A player's game may never answer. Then this server code waits forever. If the "
        "player leaves or their script fails, the server gets an error.",
        fix="Send a RemoteEvent, and let the client answer with another RemoteEvent. Stop "
        "waiting after a while and check the answer.",
        before="local choice = askChoice:InvokeClient(player)",
        after="askChoice:FireClient(player)\n-- The reply arrives through a server-side event handler.",
        limitation="A custom object could have a method with the same name.",
    ),
    "RA307": _rule(
        "A data store error can stop this script",
        "Data",
        "warning",
        "medium",
        "small",
        description="A data store request runs without pcall.",
        explanation="Data stores fail now and then. Without pcall, the error stops this code, so "
        "loading or saving can be skipped for a player.",
        fix="Wrap the request in pcall and decide what happens when it fails. After a failed "
        "load, never save starting values over the real data.",
        before='local store = game:GetService("DataStoreService"):GetDataStore("Coins")\n'
        "local coins = store:GetAsync(player.UserId)",
        after='local store = game:GetService("DataStoreService"):GetDataStore("Coins")\n'
        "local ok, coins = pcall(function()\n    return store:GetAsync(player.UserId)\nend)\n"
        'if not ok then\n    player:Kick("Your data could not be loaded. Please rejoin.")\n    return\nend',
        limitation="Only stores created in the same file are recognized. Functions that directly return "
        "the request are skipped. Callers in other files may already handle the error.",
    ),
    "RA308": _rule(
        "Purchases can get lost",
        "Data",
        "error",
        "medium",
        "medium",
        description="More than one script sets ProcessReceipt.",
        explanation="Roblox keeps only one ProcessReceipt function. The last script wins, so players "
        "may pay for products that the other script should have given.",
        fix="Handle all purchases in one server script, and choose what to give by ProductId.",
        before="-- Coins.server.luau and Pets.server.luau\nmarketplace.ProcessReceipt = grant",
        after="-- Purchases.server.luau only\nmarketplace.ProcessReceipt = function(receipt)\n"
        "    return handlers[receipt.ProductId](receipt)\nend",
        limitation="Files used by different places of one experience do not conflict. Pass the "
        "matching Rojo project to scan one place.",
    ),
    "RA309": _rule(
        "Old Roblox feature",
        "Roblox",
        "info",
        "high",
        "medium",
        description="The script uses something that Roblox marks as deprecated.",
        explanation="It still works, but Roblox no longer improves it and advises using the newer version.",
        fix="For FindPartOnRay use workspace:Raycast. For FindPartsInRegion3 use "
        "workspace:GetPartBoundsInBox. For Body movers use constraints such as "
        "LinearVelocity and AlignOrientation. They work a little differently, so test the "
        "result.",
        before="local part, position = workspace:FindPartOnRay(ray)",
        after="local result = workspace:Raycast(origin, direction)\nif result then\n    print(result.Instance, result.Position)\nend",
        limitation="Only a short, checked list is included. Studio reports many more.",
    ),
    "RA402": _rule(
        "Players cannot see this server folder",
        "Structure",
        "error",
        "high",
        "small",
        description="A client script looks inside ServerStorage or ServerScriptService.",
        explanation="Players never receive what is inside these folders. The script gets an error, or "
        "WaitForChild waits forever.",
        fix="Move what players need to ReplicatedStorage, or ask the server for it with a remote.",
        before='-- Menu.client.luau\nlocal storage = game:GetService("ServerStorage")\n'
        "local items = require(storage.Items)",
        after='-- Menu.client.luau\nlocal storage = game:GetService("ReplicatedStorage")\n'
        "local items = require(storage.Items)",
        limitation="RoAudit decides by the type of script or its place in the game. Scripts that check"
        " IsServer or IsStudio are skipped.",
    ),
    "RA403": _rule(
        "The same function exists twice",
        "Quality",
        "info",
        "high",
        "medium",
        description="Two functions contain exactly the same code.",
        explanation="If you fix a bug in one copy, it is easy to forget the other.",
        fix="Put the function in one ModuleScript and use it from both places.",
        before="-- The same long function in Shop.luau and Trade.luau",
        after="-- Shop.luau and Trade.luau both require Prices.luau",
        limitation="Only exact copies of at least 10 lines are found. Copies inside separate models "
        "can be fine.",
    ),
    "RA404": _rule(
        "The same script is copied into many objects",
        "Structure",
        "info",
        "high",
        "medium",
        description="The game contains the same script several times.",
        explanation="Every copy runs by itself, and every copy must be fixed separately. A forgotten "
        "copy is a common reason that a bug seems to come back.",
        fix="Keep one script. Give the objects a tag and let that script handle every tagged object "
        "through CollectionService.",
        before="-- The same Script inside every coin\nscript.Parent.Touched:Connect(collect)",
        after='-- One Script\nlocal coins = game:GetService("CollectionService")\n'
        'for _, coin in coins:GetTagged("Coin") do\n    watch(coin)\nend\n'
        'coins:GetInstanceAddedSignal("Coin"):Connect(watch)',
        limitation="Only exact copies are counted. Scripts inside separate models can be copied on "
        "purpose.",
    ),
    "RA501": _rule(
        "A cheater can choose this value",
        "Security",
        "warning",
        "medium",
        "small",
        description="The server uses a value from a remote without checking it.",
        explanation="Exploiters can call this remote with any value they like. Here that value is used "
        "directly, for example to change coins, deal damage or destroy an object.",
        fix="Let the server decide. Look up prices and amounts on the server, check that the "
        "player owns the item, and check the type and size of every number.",
        before="buy.OnServerEvent:Connect(function(player, amount)\n"
        "    player.leaderstats.Coins.Value += amount\nend)",
        after="buy.OnServerEvent:Connect(function(player, itemId)\n    local price = prices[itemId] -- a table on the server\n"
        "    if price and player.leaderstats.Coins.Value >= price then\n"
        "        player.leaderstats.Coins.Value -= price\n        giveItem(player, itemId)\n    end\nend)",
        limitation="Any comparison or function that receives the value counts as a check, even a weak "
        "one. Remotes that check for an admin or owner are skipped.",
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
_PERMISSION = re.compile(
    r"admin|owner|moderator|staff|permission|allowed|authori|getrank|isingroup|creatorid", re.I
)
_CONVERSIONS = {
    "math.floor", "math.ceil", "math.round", "math.abs", "Vector3.new", "CFrame.new",
}  # fmt: skip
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
    for handler in functions.reachable(handlers, spawned=True):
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
            if owned and _lasting(signal.object, changed) and not guards.once(inner):
                yield inner


def _lasting(expr: n.Node, changed: set[str]) -> bool:
    """A service, or an object with a fixed name inside one, such as a remote or a door."""
    for _ in range(32):
        expr = resolve(expr)
        if service(expr, changed):
            return True
        if isinstance(expr, n.Member):
            if expr.name in {"Character", "Parent"}:
                return False
        elif isinstance(expr, n.Index):
            if not isinstance(n.strip_parens(expr.key), n.String):
                return False
        elif not (
            isinstance(expr, n.MethodCall)
            and expr.name in {"WaitForChild", "FindFirstChild"}
            and expr.args
            and isinstance(expr.args[0], n.String)
        ):
            return False
        expr = expr.object
    return False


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


def _store_places(chunk: ParsedChunk, changed: set[str]) -> set[object]:
    """Fields and variables that only ever receive a data store, such as ``self.store``."""
    places: dict[object, bool] = {}
    for stat in chunk.all(n.Assign):
        for index, target in enumerate(stat.targets):
            value = stat.values[index] if index < len(stat.values) else None
            if isinstance(value, n.Constant) and value.value == "nil":
                continue
            key = _store_key(target)
            if key is not None:
                is_store = value is not None and _creates_store(value, changed)
                places[key] = places.get(key, True) and is_store
    return {key for key, only_stores in places.items() if only_stores}


def _store_key(expr: n.Node) -> object | None:
    expr = n.strip_parens(expr)
    if isinstance(expr, n.Member):
        return expr.name
    if isinstance(expr, n.Name):
        if expr.binding is None:
            return "global", expr.name
        init = expr.binding.init
        # A variable that starts with a value has another meaning before the store arrives.
        empty = init is None or (isinstance(init, n.Constant) and init.value == "nil")
        return expr.binding if empty and expr.binding.kind == "local" else None
    return None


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
            while _passes_on(node):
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
        elif isinstance(parent, n.Call) and _converts(parent) and node in parent.args:
            calculated = True
        elif isinstance(parent, n.Binary) and parent.op == "or" and node is parent.left:
            pass  # A default value.
        elif not isinstance(parent, n.Paren):
            break
        node, parent = parent, parent.parent
    if isinstance(parent, n.Binary) and parent.op == "..":
        return "other"  # Building a message does not check the value.
    if isinstance(parent, n.MethodCall):
        if parent.object is node:
            return "sink" if parent.name in _DESTRUCTIVE else "check"
        if parent.name in {"FireClient", "FireAllClients"}:
            return "other"
        position = parent.args.index(node)
        if _WRITING_METHODS.get(parent.name) == position:
            return "sink"
        return "check"
    if isinstance(parent, n.Call) and isinstance(parent.func, n.Name):
        if parent.func.binding is None and parent.func.name in {"loadstring", "require"}:
            return "sink"
        return "other" if parent.func.name in {"print", "warn"} else "check"
    if isinstance(parent, n.CompoundAssign):
        return "sink" if isinstance(parent.target, (n.Member, n.Index)) else "other"
    if isinstance(parent, n.Assign):
        if len(parent.targets) == 1 and isinstance(parent.targets[0], n.Name):
            own = parent.targets[0].binding
            return "other" if own is not None and own in params else "check"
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


def _converts(call: n.Node) -> bool:
    """Functions that change the form of a value but accept anything a cheater sends."""
    func = n.strip_parens(call.func)
    if isinstance(func, n.Name):
        return func.name in {"tonumber", "tostring"}
    return (
        isinstance(func, n.Member)
        and isinstance(func.object, n.Name)
        and f"{func.object.name}.{func.name}" in _CONVERSIONS
    )


def _passes_on(node: n.Node) -> bool:
    """True when the parent expression still holds whatever the client sent."""
    parent = node.parent
    if isinstance(parent, n.Call):
        return _converts(parent) and node in parent.args
    if isinstance(parent, n.Binary):
        return parent.op == "or" and node is parent.left  # A default value.
    return isinstance(parent, (n.Paren, n.Member))


def _only_converted(param: n.Local) -> bool:
    """True for ``value = tonumber(value) or 0``, which is not a check."""
    for write in param.writes:
        stat = write.parent
        if not isinstance(stat, n.Assign) or len(stat.targets) != 1 or len(stat.values) != 1:
            return False
        for part in stat.values[0].walk():
            if isinstance(part, n.Call):
                if not _converts(part):
                    return False
            elif isinstance(part, n.Binary):
                if part.op in {"==", "~=", "<", ">", "<=", ">="}:
                    return False
            elif not isinstance(part, (n.Name, n.Number, n.Constant, n.Member, n.Paren, n.Unary)):
                return False
    return True


def _unchecked_arguments(chunk: ParsedChunk, functions: Functions) -> Iterator[tuple[n.Node, int]]:
    for handler in dict.fromkeys(_remote_handlers(chunk, functions)):
        if handler is None or _authorized(handler):
            continue
        params = set(handler.params[1:])
        for param in handler.params[1:]:
            if not param.constant and not _only_converted(param):
                continue
            uses = _uses(param, params)
            if all(kind != "check" for kind, _ in uses):
                yield from ((read, handler.line) for kind, read in uses if kind == "sink")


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


def _configured_later(call: n.Node) -> bool:
    """The parent argument only costs something when properties follow. UI modifiers are cheap."""
    kind = resolve(call.args[0])
    if isinstance(kind, n.String) and kind.value.startswith("UI"):
        return False
    node = call
    while isinstance(node.parent, n.Paren):
        node = node.parent
    if isinstance(node.parent, n.Member):
        return isinstance(node.parent.parent, n.Assign)
    if not isinstance(node.parent, n.LocalStat):
        return False
    for local in node.parent.locals:
        if local.init is call:
            return any(
                isinstance(read.parent, n.Member)
                and isinstance(read.parent.parent, n.Assign)
                and read.parent in read.parent.parent.targets
                for read in local.reads
            )
    return False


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
) -> Iterator[tuple[str, n.Node, str | int | None]]:
    """Emit (rule ID, source node, catalogued name, handler line or None)."""
    functions, guards = Functions(chunk), Guards(changed)
    for node in _service_listeners(chunk, changed, functions, guards):
        yield "RA202", node, None
    for node, line in _unchecked_arguments(chunk, functions):
        yield "RA501", node, line
    yield from hidden_code(chunk, changed)
    for node in unsafe_loads(chunk, changed, functions):
        yield "RA310", node, None
    if client:
        yield from _server_access(chunk, changed)
    places = _store_places(chunk, changed)
    protected = None
    for call in chunk.all(n.MethodCall):
        if call.name == "InvokeClient" and call.args:
            yield "RA306", call, None
        elif call.name in _REQUESTS and (
            _creates_store(call.object, changed) or _store_key(call.object) in places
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
            if _configured_later(call):
                yield "RA104", call, None
        kind = resolve(call.args[0])
        if isinstance(kind, n.String) and kind.value in _OLD_CLASSES:
            yield "RA309", call, kind.value
