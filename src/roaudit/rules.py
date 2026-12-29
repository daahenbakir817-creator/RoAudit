"""Local Luau rules. Only locations and catalog IDs leave the analysis layer."""

from __future__ import annotations

from collections.abc import Iterator

from .flow import (
    CONNECT,
    Functions,
    Guards,
    always_runs,
    changed_globals,
    discarded,
    global_name,
    is_instance_new,
    place,
    resolve,
    scope,
    service,
)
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
        "Searches all objects every frame",
        "Performance",
        "warning",
        "medium",
        "medium",
        description="GetDescendants() runs inside code that runs every frame.",
        explanation="This builds a list of everything inside an object about 60 times a second. The "
        "bigger your game gets, the slower this becomes.",
        fix="If the objects never change, make the list once before connecting. If they do "
        "change, update the list with DescendantAdded and DescendantRemoving, or search "
        "less often.",
        before="run.Heartbeat:Connect(function()\n    update(root:GetDescendants())\nend)",
        after="-- Only for a fixed tree\nlocal parts = root:GetDescendants()\n"
        "run.Heartbeat:Connect(function()\n    update(parts)\nend)",
        limitation="RoAudit cannot see how many objects there are, or whether something else limits "
        "how often this runs.",
    ),
    "RA102": _rule(
        "Creates new objects every frame",
        "Performance",
        "info",
        "medium",
        "medium",
        description="Instance.new() runs every frame.",
        explanation="New objects appear about 60 times a second. If they are not removed they pile up, "
        "and even removing them costs time.",
        fix="Create the object once, change it every frame, and destroy it when it is no longer needed.",
        before='run.Heartbeat:Connect(function()\n    draw(Instance.new("Part"))\nend)',
        after='local part = Instance.new("Part")\nlocal connection = run.Heartbeat:Connect(function()\n'
        "    draw(part)\nend)\nowner.Destroying:Once(function()\n"
        "    connection:Disconnect()\n    part:Destroy()\nend)",
        limitation="Some effects really need a new object each time. Check how many objects exist "
        "while the game runs.",
    ),
    "RA103": _rule(
        "Slow way to empty a list",
        "Performance",
        "info",
        "medium",
        "medium",
        description="A loop takes items from the front of a list with table.remove(list, 1).",
        explanation="Each removal moves every other item one place. With a long list this gets very slow.",
        fix="If the list does not change meanwhile, loop over it once and clear it afterwards. "
        "For a waiting line that keeps growing, remember the position of the first item "
        "instead.",
        before="while #jobs > 0 do\n    work(table.remove(jobs, 1))\nend",
        after="-- A fixed batch that work() does not mutate\nfor _, job in ipairs(jobs) do\n"
        "    work(job)\nend\ntable.clear(jobs)",
        limitation="With short lists you will not notice any difference.",
    ),
    "RA201": _rule(
        "A new listener is added every frame",
        "Resources",
        "warning",
        "medium",
        "small",
        description="Code that runs every frame connects a listener and forgets the connection.",
        explanation="This connects again about 60 times a second. Old listeners keep running, so one "
        "click can fire hundreds of times and the game gets slower and slower.",
        fix="Connect once, outside the code that runs every frame. Keep the connection and "
        "disconnect it when you no longer need it.",
        before="run.Heartbeat:Connect(function()\n    button.Activated:Connect(selectItem)\nend)",
        after="local handle = button.Activated:Connect(selectItem)\n"
        "owner.Destroying:Once(function()\n    handle:Disconnect()\nend)",
        limitation="If the object with the event is destroyed right away, its listeners disappear with it.",
    ),
    "RA301": _rule(
        "Old wait, spawn or delay",
        "Roblox",
        "info",
        "high",
        "small",
        description="The script uses the old global wait, spawn or delay.",
        explanation="Roblox replaced these with the task library. The old versions can wait longer than"
        " you ask when the game is busy.",
        fix="Use task.wait, task.delay, and task.spawn or task.defer. task.spawn starts at "
        "once, task.defer starts a moment later. Test the timing afterwards.",
        before="wait(1)\nspawn(refresh)\ndelay(2, stop)",
        after="task.wait(1)\ntask.defer(refresh)\ntask.delay(2, stop)",
        limitation="Scripts that call setfenv are skipped, because they can change what these names mean.",
    ),
    "RA302": _rule(
        "Function with very many branches",
        "Quality",
        "info",
        "high",
        "large",
        description="This function makes many more decisions than usual.",
        explanation="With so many paths through one function, it is easy to miss one when you test or "
        "change it.",
        fix="Move parts that belong together into smaller functions with clear names. A long "
        "list of comparisons can often become a table.",
        before="-- Example with a low limit\nlocal function points(rank)\n"
        '    if rank == "gold" then return 3 end\n    if rank == "silver" then return 2 end\n'
        "    return 0\nend",
        after="local scores = {gold = 3, silver = 2}\nlocal function points(rank)\n"
        "    return scores[rank] or 0\nend",
        limitation="Only branches are counted. A long but simple list of choices can be perfectly fine.",
    ),
    "RA303": _rule(
        "The same key is used twice in a table",
        "Quality",
        "warning",
        "high",
        "small",
        description="A table has the same key more than once.",
        explanation="Lua keeps only one of the values. The other one is lost without an error message.",
        fix="Decide which value you meant. Remove the other one, or give it its own key.",
        before='local speed = {walk = 8, ["walk"] = 16}',
        after="local speed = {walk = 8, run = 16}",
        limitation="Only keys that are written out are compared, not keys that are calculated.",
    ),
    "RA304": _rule(
        "Waiting inside code that runs every frame",
        "Roblox",
        "warning",
        "medium",
        "medium",
        description="Code that runs before every frame uses task.wait or WaitForChild.",
        explanation="The next frame does not wait for this one, so several copies run at the same time "
        "and use old values.",
        fix="Find the objects before you connect. To do something less often, add up the time "
        "that passed instead of waiting.",
        before='run.PreRender:Connect(function()\n    draw(root:WaitForChild("Marker"))\nend)',
        after='local marker = root:WaitForChild("Marker", 5)\nif marker then\n'
        "    run.PreRender:Connect(function()\n        if marker.Parent == root then draw(marker) end\n"
        "    end)\nend",
        limitation="WaitForChild returns at once if the object already exists.",
    ),
    "RA305": _rule(
        "WaitForChild can return nil here",
        "Roblox",
        "warning",
        "medium",
        "small",
        description="The result of WaitForChild with a time limit is used without checking it.",
        explanation="If the object does not appear in time, the result is nil and the next step stops "
        "the script with an error.",
        fix="Store the result and check it before you use it. Decide what should happen when "
        "the object is missing.",
        before='root:WaitForChild("Marker", 5):Destroy()',
        after='local marker = root:WaitForChild("Marker", 5)\nif marker then\n    marker:Destroy()\nend',
        limitation="The object may always be there in practice. Only results that are used directly "
        "are checked.",
    ),
}

_RENDER = {"RenderStepped", "PreRender"}
_FRAME = _RENDER | {"Heartbeat", "Stepped", "PreAnimation", "PreSimulation", "PostSimulation"}
_LEGACY = {"wait", "spawn", "delay"}


def complexity(func: n.Function) -> int:
    """Count decisions in one function, excluding nested bodies."""
    score = 1
    for node in scope(func):
        if isinstance(node, n.If):
            score += len(node.conds)
        elif isinstance(node, n.IfExpr):
            score += len(node.parts) // 2
        elif isinstance(node, n.LOOPS):
            score += 1
        elif isinstance(node, n.Binary) and node.op in {"and", "or"}:
            score += 1
    return score


def _callbacks(chunk: ParsedChunk, changed: set[str], functions: Functions) -> dict[n.Function, bool]:
    """Map known frame callbacks to whether any registration is render-bound."""
    frames = {}
    for call in chunk.all(n.MethodCall):
        if call.name in CONNECT and len(call.args) == 1:
            event = resolve(call.object)
            if not isinstance(event, n.Member) or event.name not in _FRAME:
                continue
            if service(event.object, changed) != "RunService":
                continue
            render = event.name in _RENDER
        elif (
            call.name == "BindToRenderStep"
            and len(call.args) == 3
            and service(call.object, changed) == "RunService"
        ):
            render = True
        else:
            continue
        func = functions.find(call.args[-1])
        if func is not None:
            frames[func] = render or frames.get(func, False)
    return frames


def _in_repeating_loop(call: n.Call) -> bool:
    """Ignore one-off for-loop setup, queues declared inside the loop and bounded trimming."""
    if len(call.args) != 2:
        return False
    queue, index = map(n.strip_parens, call.args)
    key = place(queue)
    if key is None or not isinstance(index, n.Number) or index.text != "1":
        return False
    root = queue
    while not isinstance(root, n.Name):
        root = n.strip_parens(root.object)
    child = call
    for ancestor in call.ancestors():
        if isinstance(ancestor, n.Function):
            break
        if isinstance(ancestor, n.If) and child in ancestor.blocks and _trims(ancestor.conds, key):
            return False
        if isinstance(ancestor, n.While) and child is ancestor.body:
            if _trims([ancestor.cond], key) or _reads_first(ancestor.cond, key):
                return False
        if isinstance(ancestor, n.LOOPS):
            if isinstance(ancestor, (n.While, n.Repeat)) or child is ancestor.body:
                binding = root.binding
                return binding is None or binding.decl.offset < ancestor.offset
        child = ancestor
    return False


def _reads_first(cond: n.Node, key: tuple) -> bool:
    """``list[1].time < limit`` drops expired entries, it does not process a batch."""
    first = (*key, ("number", "1"))
    return any(isinstance(node, n.Index) and place(node) == first for node in cond.walk())


def _trims(conds: list[n.Node], key: tuple) -> bool:
    """``#list > limit`` keeps a list bounded, it does not drain it."""
    for cond in map(n.strip_parens, conds):
        if isinstance(cond, n.Binary) and cond.op in {">", ">="}:
            size, limit = n.strip_parens(cond.left), n.strip_parens(cond.right)
            if isinstance(size, n.Unary) and size.op == "#" and place(size.operand) == key:
                return not (isinstance(limit, n.Number) and limit.text in {"0", "1"})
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


#: Methods that return a new object each time, whose events end with it.
_CREATORS = {"Clone", "Create", "LoadAnimation"}


def _new_object(expr: n.Node, changed: set[str]) -> bool:
    """True for a signal on an instance created in the same place it is connected."""
    while isinstance(expr, (n.Member, n.MethodCall)):
        if isinstance(expr, n.MethodCall) and expr.name in _CREATORS:
            return True
        expr = resolve(expr.object)
    return is_instance_new(expr, changed)


def _frame_issues(
    func: n.Function, render: bool, changed: set[str], guards: Guards
) -> Iterator[tuple[str, n.Node]]:
    for call in scope(func):
        found = None
        if isinstance(call, n.MethodCall):
            if call.name == "GetDescendants" and not call.args:
                found = "RA101"
            elif call.name in CONNECT and len(call.args) == 1 and discarded(call):
                found = None if _new_object(resolve(call.object), changed) else "RA201"
            elif render and call.name == "WaitForChild" and len(call.args) in (1, 2):
                found = "RA304"
        elif isinstance(call, n.Call):
            target = resolve(call.func)
            if is_instance_new(call, changed):
                # Behind a condition it is usually a single event, such as a hit effect.
                found = "RA102" if always_runs(call, func) else None
            elif render and isinstance(target, n.Member) and target.name == "wait":
                found = "RA304" if global_name(target.object, changed) == "task" else None
        if found and not guards.once(call):
            yield found, call


def _short_timeout(expr: n.Node) -> bool:
    """False for values such as 9e9, which authors use to wait forever without a warning."""
    try:
        text = expr.text.replace("_", "") if isinstance(expr, n.Number) else ""
        value = int(text, 0) if text[:2].lower() in {"0x", "0b"} else float(text)
        return value < 3600
    except ValueError:
        return False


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
        and global_name(parent.func, changed) in {"pcall", "xpcall"}
    )


def analyze(
    chunk: ParsedChunk, max_complexity: int = 40, *, scores=None, changed=None
) -> Iterator[tuple[str, n.Node]]:
    """Emit (rule ID, source node) pairs. Filtering belongs to the project layer."""
    if changed is None:
        changed = changed_globals(chunk)
    functions, guards = Functions(chunk), Guards(changed)
    callbacks = _callbacks(chunk, changed, functions)
    render = set(functions.reachable(func for func, bound in callbacks.items() if bound))
    for func in functions.reachable(callbacks):
        yield from _frame_issues(func, func in render, changed, guards)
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
            and _short_timeout(n.strip_parens(call.args[1]))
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
        if not custom_env and global_name(target, changed) in _LEGACY:
            yield "RA301", call
        elif (
            isinstance(target, n.Member)
            and target.name == "remove"
            and global_name(target.object, changed) == "table"
            and _in_repeating_loop(call)
        ):
            yield "RA103", call
