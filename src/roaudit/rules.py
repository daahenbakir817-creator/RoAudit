"""Local Luau rules. Only locations and catalog IDs leave the analysis layer."""

from __future__ import annotations

from collections.abc import Iterator

from .syntax import nodes as n
from .syntax.parser import ParsedChunk


def _rule(
    name: str,
    category: str,
    severity: str,
    confidence: str,
    effort: str,
    *,
    description: str,
    explanation: str,
    fix: str,
    before: str,
    after: str,
    limitation: str,
) -> dict[str, str]:
    return {
        "name": name,
        "category": category,
        "severity": severity,
        "confidence": confidence,
        "effort": effort,
        "description": description,
        "explanation": explanation,
        "fix": fix,
        "before": before,
        "after": after,
        "limitation": limitation,
    }


RULES = {
    "RA101": _rule(
        "Tree traversal in a frame callback",
        "Performance",
        "warning",
        "medium",
        "medium",
        description="A RunService callback calls GetDescendants().",
        explanation="Each call builds a list of the entire subtree. Its cost can grow as your world grows.",
        fix="For a fixed hierarchy, take one snapshot before connecting. For changing trees, track "
        "additions and removals or reduce the scan frequency. Profile a representative scene.",
        before="run.Heartbeat:Connect(function()\n    update(root:GetDescendants())\nend)",
        after="-- Only for a fixed tree\nlocal parts = root:GetDescendants()\n"
        "run.Heartbeat:Connect(function()\n    update(parts)\nend)",
        limitation="The receiver type, tree size and existing throttling are unknown.",
    ),
    "RA102": _rule(
        "Instance creation in a frame callback",
        "Performance",
        "info",
        "medium",
        "medium",
        description="A RunService callback calls Instance.new().",
        explanation="Repeated allocation and disposal can add work. Surviving instances may accumulate.",
        fix="Measure instance counts first. For one persistent visual, create it once, update it "
        "and destroy it when its owner stops.",
        before='run.Heartbeat:Connect(function()\n    draw(Instance.new("Part"))\nend)',
        after='local part = Instance.new("Part")\nlocal connection = run.Heartbeat:Connect(function()\n'
        "    draw(part)\nend)\nowner.Destroying:Once(function()\n"
        "    connection:Disconnect()\n    part:Destroy()\nend)",
        limitation="Conditions may limit allocations. Some effects need separate instances.",
    ),
    "RA103": _rule(
        "Front removal inside a loop",
        "Performance",
        "info",
        "medium",
        "medium",
        description="The loop calls table.remove(list, 1) on an outer variable.",
        explanation="Removing the first element shifts the remaining entries. Draining a large "
        "array this way can take quadratic work.",
        fix="For a fixed batch, process entries in order and clear the table once. For a live "
        "queue, track head and tail indices and release consumed references.",
        before="while #jobs > 0 do\n    work(table.remove(jobs, 1))\nend",
        after="-- A fixed batch that work() does not mutate\nfor _, job in ipairs(jobs) do\n"
        "    work(job)\nend\ntable.clear(jobs)",
        limitation="Small arrays may be fine. The loop may exit early or process different tables.",
    ),
    "RA201": _rule(
        "Discarded connection in a frame callback",
        "Resources",
        "warning",
        "medium",
        "small",
        description="A RunService callback connects a listener and discards the connection.",
        explanation="If the signal survives, successive callbacks may leave multiple listeners "
        "active and retain their captured values.",
        fix="For a persistent signal, connect once outside the frame loop. Keep the handle and "
        "disconnect it when the owner stops.",
        before="run.Heartbeat:Connect(function()\n    button.Activated:Connect(selectItem)\nend)",
        after="local handle = button.Activated:Connect(selectItem)\n"
        "owner.Destroying:Once(function()\n    handle:Disconnect()\nend)",
        limitation="Custom signals and short-lived owners can clean up automatically. Verify the "
        "listener lifetime before changing it.",
    ),
    "RA301": _rule(
        "Legacy scheduler call",
        "Roblox",
        "warning",
        "high",
        "small",
        description="The script calls the global wait, spawn or delay function.",
        explanation="Roblox deprecates these scheduling globals. The task library offers more "
        "explicit control over when work resumes.",
        fix="Consider task.wait, task.defer for deferred spawn, or task.delay. Check timing, "
        "callback arguments and return values before migrating. task.spawn resumes immediately.",
        before="wait(1)\nspawn(refresh)\ndelay(2, stop)",
        after="task.wait(1)\ntask.defer(refresh)\ntask.delay(2, stop)",
        limitation="Direct setfenv calls disable this check for that file. Indirect replacements can still change globals.",
    ),
    "RA302": _rule(
        "Function above complexity limit",
        "Quality",
        "info",
        "high",
        "large",
        description="The function's decision count exceeds the configured complexity threshold.",
        explanation="The score starts at one and adds a point per condition, loop and short-circuit "
        "operator. More branches can make behavior harder to test.",
        fix="Test the branches, then extract coherent decisions into small functions. For repeated "
        "equality checks over fixed keys, consider a lookup table.",
        before="-- Example with a low limit\nlocal function points(rank)\n"
        '    if rank == "gold" then return 3 end\n    if rank == "silver" then return 2 end\n'
        "    return 0\nend",
        after="local scores = {gold = 3, silver = 2}\nlocal function points(rank)\n"
        "    return scores[rank] or 0\nend",
        limitation="The count is structural. A clear dispatcher can score highly. Nested functions "
        "are scored separately.",
    ),
    "RA303": _rule(
        "Repeated literal table key",
        "Quality",
        "warning",
        "high",
        "small",
        description="The same explicit key occurs more than once in one table constructor.",
        explanation="Only one value can survive for this key. An entry may silently disappear.",
        fix="Check which value was intended. Remove the duplicate or give distinct fields "
        "different keys. Preserve any necessary side effects.",
        before='local speed = {walk = 8, ["walk"] = 16}',
        after="local speed = {walk = 8, run = 16}",
        limitation="Checks plain strings, identifiers, booleans and simple decimal integers. "
        "Computed keys and implicit array indices are excluded.",
    ),
    "RA304": _rule(
        "Possible yield in a render callback",
        "Roblox",
        "warning",
        "medium",
        "medium",
        description="A render callback uses task.wait or WaitForChild.",
        explanation="A suspended callback can resume with stale frame state while subsequent "
        "updates are already running.",
        fix="Resolve dependencies before binding. Handle timeouts and streamed-out instances. "
        "Use elapsed frame time to schedule work instead of sleeping in the callback.",
        before='run.PreRender:Connect(function()\n    draw(root:WaitForChild("Marker"))\nend)',
        after='local marker = root:WaitForChild("Marker", 5)\nif marker then\n'
        "    run.PreRender:Connect(function()\n        if marker.Parent == root then draw(marker) end\n"
        "    end)\nend",
        limitation="A present child returns immediately. The receiver can also be a custom object.",
    ),
    "RA305": _rule(
        "Unchecked WaitForChild timeout",
        "Roblox",
        "warning",
        "medium",
        "small",
        description="Code immediately accesses the result of WaitForChild with a numeric timeout.",
        explanation="If the child does not arrive in time, Roblox returns nil. Indexing that "
        "result or calling a method on it can stop this thread.",
        fix="Store the result and handle a missing child explicitly. Decide whether to retry, "
        "load a fallback or skip this update.",
        before='root:WaitForChild("Marker", 5):Destroy()',
        after='local marker = root:WaitForChild("Marker", 5)\nif marker then\n    marker:Destroy()\nend',
        limitation="Only direct accesses with literal numeric timeouts are checked. The child may already "
        "exist. Direct inline pcall and xpcall callbacks are excluded.",
    ),
}

_RENDER = {"RenderStepped", "PreRender"}
_FRAME = _RENDER | {"Heartbeat", "Stepped", "PreAnimation", "PreSimulation", "PostSimulation"}
# Older projects still use the lowercase alias.
_CONNECT = {"Connect", "ConnectParallel", "connect"}
_LEGACY = {"wait", "spawn", "delay"}


def _scope(func: n.Function) -> Iterator[n.Node]:
    """Visit a single function without attributing nested callbacks to it."""
    stack = [func.body]
    while stack:
        node = stack.pop()
        if isinstance(node, n.Function):
            continue
        yield node
        stack.extend(node.children())


def reach(func: n.Function) -> Iterator[n.Node]:
    """Visit a function and the local helpers it calls unconditionally."""
    seen, pending = {func}, [func]
    while pending:
        current = pending.pop()
        for node in _scope(current):
            yield node
            if not isinstance(node, n.Call):
                continue
            helper = _resolve(node.func)
            if isinstance(helper, n.Function) and helper not in seen and _always_runs(node, current):
                seen.add(helper)
                pending.append(helper)


def _always_runs(node: n.Node, func: n.Function) -> bool:
    for parent in node.ancestors():
        if parent is func:
            return True
        if isinstance(parent, (n.If, n.IfExpr)) or (
            isinstance(parent, n.Binary) and parent.op in {"and", "or"}
        ):
            return False
    return False


def complexity(func: n.Function) -> int:
    """Count decisions in one function, excluding nested bodies."""
    score = 1
    for node in _scope(func):
        if isinstance(node, n.If):
            score += len(node.conds)
        elif isinstance(node, n.IfExpr):
            score += len(node.parts) // 2
        elif isinstance(node, n.LOOPS):
            score += 1
        elif isinstance(node, n.Binary) and node.op in {"and", "or"}:
            score += 1
    return score


def _global_name(expr: n.Node, changed: set[str]) -> str | None:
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


def _resolve(expr: n.Node) -> n.Node:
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


def _run_service(expr: n.Node, changed: set[str]) -> bool:
    receiver = _resolve(expr)
    if isinstance(receiver, n.Member):
        return receiver.name == "RunService" and _global_name(receiver.object, changed) == "game"
    if not isinstance(receiver, n.MethodCall) or receiver.name != "GetService" or len(receiver.args) != 1:
        return False
    key = _resolve(receiver.args[0])
    return (
        isinstance(key, n.String)
        and key.value == "RunService"
        and _global_name(receiver.object, changed) == "game"
    )


def _callbacks(chunk: ParsedChunk, changed: set[str]) -> dict[n.Function, bool]:
    """Map known frame callbacks to whether any registration is render-bound."""
    frames = {}
    for call in chunk.all(n.MethodCall):
        if call.name in _CONNECT and len(call.args) == 1:
            event = _resolve(call.object)
            if not isinstance(event, n.Member) or event.name not in _FRAME:
                continue
            if not _run_service(event.object, changed):
                continue
            render = event.name in _RENDER
        elif call.name == "BindToRenderStep" and len(call.args) == 3 and _run_service(call.object, changed):
            render = True
        else:
            continue
        func = _resolve(call.args[-1])
        if isinstance(func, n.Function):
            frames[func] = render or frames.get(func, False)
    return frames


def _in_repeating_loop(call: n.Call) -> bool:
    """Ignore one-off for-loop setup and queues declared inside the loop."""
    if len(call.args) != 2:
        return False
    queue, index = map(n.strip_parens, call.args)
    if not isinstance(queue, n.Name) or not isinstance(index, n.Number) or index.text != "1":
        return False
    child = call
    for ancestor in call.ancestors():
        if isinstance(ancestor, n.Function):
            break
        if isinstance(ancestor, n.LOOPS):
            if isinstance(ancestor, (n.While, n.Repeat)) or child is ancestor.body:
                binding = queue.binding
                return binding is None or binding.decl.offset < ancestor.offset
        child = ancestor
    return False


def _duplicate_keys(table: n.Table, source: str) -> Iterator[n.TableItem]:
    seen = set()
    for item in table.items:
        key = n.strip_parens(item.key) if item.key else None
        if item.name is not None:
            value = ("string", item.name)
        elif isinstance(key, n.String) and "\\" not in source[key.offset : key.end]:
            # Luau strings are byte sequences. Don't equate decoded byte escapes
            # with source Unicode code points.
            value = ("string", key.value)
        elif isinstance(key, n.Number) and key.text.isdecimal():
            value = ("number", key.text.lstrip("0") or "0")
        elif isinstance(key, n.Constant) and key.value in {"true", "false"}:
            value = ("boolean", key.value)
        else:
            continue
        if value in seen:
            yield item
        seen.add(value)


def _same_place(a: n.Node, b: n.Node) -> bool:
    if isinstance(a, n.Name) and isinstance(b, n.Name):
        return a.name == b.name and a.binding is b.binding
    if isinstance(a, n.Member) and isinstance(b, n.Member):
        return a.name == b.name and _same_place(a.object, b.object)
    return False


def _fills_cache(node: n.Node) -> bool:
    """True inside ``if x == nil then ... x = ... end``, which runs once per cached value."""
    child = node
    for parent in node.ancestors():
        if isinstance(parent, n.Function):
            return False
        if (
            isinstance(parent, n.If)
            and child in parent.blocks
            and parent.blocks.index(child) < len(parent.conds)
        ):
            cond = n.strip_parens(parent.conds[parent.blocks.index(child)])
            cached = None
            if isinstance(cond, n.Unary) and cond.op == "not":
                cached = n.strip_parens(cond.operand)
            elif isinstance(cond, n.Binary) and cond.op == "==":
                sides = [n.strip_parens(cond.left), n.strip_parens(cond.right)]
                empty = [isinstance(side, n.Constant) and side.value == "nil" for side in sides]
                if any(empty):
                    cached = sides[empty.index(False)] if False in empty else None
            if cached is not None and any(
                isinstance(stat, n.Assign) and any(_same_place(cached, target) for target in stat.targets)
                for stat in child.body
            ):
                return True
        child = parent
    return False


def _frame_issues(func: n.Function, render: bool, changed: set[str]) -> Iterator[tuple[str, n.Node]]:
    for call in reach(func):
        if not isinstance(call, (n.MethodCall, n.Call)) or _fills_cache(call):
            continue
        if isinstance(call, n.MethodCall):
            if call.name == "GetDescendants" and not call.args:
                yield "RA101", call
            elif call.name in _CONNECT and len(call.args) == 1 and isinstance(call.parent, n.CallStat):
                yield "RA201", call
            elif render and call.name == "WaitForChild" and len(call.args) in (1, 2):
                yield "RA304", call
        elif isinstance(call, n.Call):
            target = n.strip_parens(call.func)
            if isinstance(target, n.Member):
                namespace = _global_name(target.object, changed)
                if namespace == "Instance" and target.name == "new" and call.args:
                    yield "RA102", call
                elif namespace == "task" and target.name == "wait" and render:
                    yield "RA304", call


def _dereferenced(expr: n.Node) -> bool:
    while isinstance(expr.parent, n.Paren):
        expr = expr.parent
    parent = expr.parent
    return isinstance(parent, (n.Member, n.Index, n.MethodCall)) and parent.object is expr


def _protected(node: n.Node, changed: set[str]) -> bool:
    owner = next((p for p in node.ancestors() if isinstance(p, n.Function)), None)
    if owner is None:
        return False
    parent = owner.parent
    return (
        isinstance(parent, n.Call)
        and parent.args
        and parent.args[0] is owner
        and _global_name(parent.func, changed) in {"pcall", "xpcall"}
    )


def analyze(
    chunk: ParsedChunk, max_complexity: int = 15, *, scores=None, changed=None
) -> Iterator[tuple[str, n.Node]]:
    """Emit (rule ID, source node) pairs. Filtering belongs to the project layer."""
    if changed is None:
        changed = changed_globals(chunk)
    reported = set()
    for func, render in _callbacks(chunk, changed).items():
        for issue in _frame_issues(func, render, changed):
            if issue not in reported:  # Callbacks can share a helper.
                reported.add(issue)
                yield issue
    if scores is None:
        scores = {func: complexity(func) for func in chunk.all(n.Function)}
    for func, score in scores.items():
        if score > max_complexity:
            yield "RA302", func
    for table in chunk.all(n.Table):
        for item in _duplicate_keys(table, chunk.source):
            yield "RA303", item
    for call in chunk.all(n.MethodCall):
        if (
            call.name == "WaitForChild"
            and len(call.args) == 2
            and isinstance(n.strip_parens(call.args[1]), n.Number)
            and _dereferenced(call)
            and not _protected(call, changed)
        ):
            yield "RA305", call
    custom_env = any(
        isinstance(n.strip_parens(call.func), n.Name) and n.strip_parens(call.func).name == "setfenv"
        for call in chunk.all(n.Call)
    )
    for call in chunk.all(n.Call):
        target = n.strip_parens(call.func)
        if not custom_env and _global_name(target, changed) in _LEGACY:
            yield "RA301", call
        elif (
            isinstance(target, n.Member)
            and target.name == "remove"
            and _global_name(target.object, changed) == "table"
            and _in_repeating_loop(call)
        ):
            yield "RA103", call
