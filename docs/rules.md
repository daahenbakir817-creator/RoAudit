# Rule reference

Use the location to inspect the code, then decide whether the advice fits its
owner, lifetime and workload. The HTML report includes original before-and-after
examples. They illustrate a change to review, never a patch to apply blindly.

| ID | Finding | Default severity | Confidence | Typical effort |
|---|---|---|---|---|
| [RA101](#ra101) | Tree traversal in a frame callback | Warning | Medium | Medium |
| [RA102](#ra102) | Instance creation in a frame callback | Info | Medium | Medium |
| [RA103](#ra103) | Front removal inside a loop | Info | Medium | Medium |
| [RA201](#ra201) | Discarded connection in a frame callback | Warning | Medium | Small |
| [RA301](#ra301) | Legacy scheduler call | Warning | High | Small |
| [RA302](#ra302) | Function above complexity limit | Info | High | Large |
| [RA303](#ra303) | Repeated literal table key | Warning | High | Small |
| [RA304](#ra304) | Possible yield in a render callback | Warning | Medium | Medium |
| [RA305](#ra305) | Unchecked WaitForChild timeout | Warning | Medium | Small |
| [RA401](#ra401) | Circular module dependency | Warning | Medium | Medium |

**Severity** helps prioritize review. **High confidence** means RoAudit can
identify the stated syntactic pattern under the documented assumptions.
**Medium confidence** means the recommendation also depends on context such
as a receiver's type or whether a path runs. These labels carry no measured
probability. **Effort** estimates the scope of a typical change, from a local
edit to a larger refactor. Use [Roblox profiling tools](https://create.roblox.com/docs/performance-optimization)
to verify performance and memory changes on representative devices.

## How frame callbacks are identified

RA101, RA102, RA201 and RA304 look for a registration on
`game:GetService("RunService")` or `game.RunService`. They follow inline
functions, local function declarations and short chains of local aliases
without reassignments. A similarly named event on an unknown object is
insufficient. The supported registrations are:

- `Connect` or `ConnectParallel` on `Heartbeat`, `PreAnimation`, `PreSimulation`,
  `PostSimulation`, `Stepped`, `PreRender` or `RenderStepped`.
- `BindToRenderStep` with its third argument as the callback.

The rules examine the callback's own body. They omit nested functions, calls
inside helpers invoked by the callback, event wrappers and `Once` registrations.
If several signals share one function, each suspicious call appears once per
rule. A guard may already limit how often an operation occurs.

## RA101

**Tree traversal in a frame callback.** A call to `root:GetDescendants()`
builds an array for the whole subtree. Consider how often the tree changes.
For a fixed hierarchy, move `local parts = root:GetDescendants()` outside the
callback and reuse `parts`. For a streaming hierarchy, maintain membership
with addition and removal events and clean up on teardown. A snapshot can miss
new descendants or retain destroyed instances. A custom method can have
different semantics. See [Roblox's high-frequency event guidance](https://create.roblox.com/docs/performance-optimization/improve#script-computation).

## RA102

**Instance creation in a frame callback.** A direct global `Instance.new(...)`
appears in a frame callback. If one visual follows the player, create it once,
update its transform in the callback, disconnect and destroy it on teardown.
Separate effects may need different instances. Check the allocation rate and
instance count before introducing a pool. This rule cannot infer object
lifetimes. See [script memory usage](https://create.roblox.com/docs/performance-optimization/improve#script-memory-usage).

## RA103

**Front removal inside a loop.** In an array, removing the first entry
shifts the others. Repeating this to drain the whole array can take quadratic
work. The rule checks `table.remove(queue, 1)` on a variable from outside the
loop. It skips one-time loop setup and fresh local queues inside the loop.
Small arrays or an early exit may make the shift negligible.

```luau
-- Before
while #jobs > 0 do
    work(table.remove(jobs, 1))
end
-- After, for a fixed batch with no mutations or observers during work()
for _, job in ipairs(jobs) do
    work(job)
end
table.clear(jobs)
```

For a live queue, use head and tail indices and clear consumed slots. See
[table.remove](https://create.roblox.com/docs/reference/engine/libraries/table#remove).

## RA201

**Discarded connection in a frame callback.** A standalone `:Connect(...)`
or `:ConnectParallel(...)` statement drops its handle. If the event source
survives, successive registrations may leave several handlers active.
For a persistent button, move `local handle = button.Activated:Connect(selectItem)`
to setup and call `handle:Disconnect()` on teardown. A custom signal or an
owner destroyed immediately may clean itself up. A saved handle is outside
the rule's scope even if cleanup never occurs.
See [RBXScriptSignal](https://create.roblox.com/docs/reference/engine/datatypes/RBXScriptSignal).

## RA301

The check skips files containing a direct call named `setfenv`. Such calls can
change the environment of the script or a function. Indirect calls can still
escape detection.

**Legacy scheduler call.** Roblox deprecates three scheduling globals. The
rule recognizes direct calls in the standard Roblox environment. It skips
locals and names assigned anywhere in the file. It cannot detect all
custom environments or track aliases to a global.

| Existing call | Candidate replacement | Check during migration |
|---|---|---|
| `wait(1)` | `task.wait(1)` | Timing and callers expecting two return values |
| `spawn(f)` | `task.defer(f)` | Deferred order, callback arguments and throttling |
| `delay(1, f)` | `task.delay(1, f)` | Timing, arguments and lifetime of captured objects |

`task.spawn` resumes immediately. Review [Roblox scheduling semantics](https://create.roblox.com/docs/scripting/scheduler)
before choosing between immediate and deferred execution.

## RA302

**Function above complexity limit.** Each function starts at one. Add one
for every `if` and `elseif` condition, including conditional expressions,
every `while`, `repeat` and `for` loop, and every `and` or `or` expression.
Nested functions get separate scores. The file's top level has no score.
The default flag starts at **16** because the threshold is **15** and the
comparison is strictly greater than the threshold.

For example, `if ready and visible then draw() end` adds two points.
Split independent responsibilities into named functions with focused tests,
or replace a long list of equality checks with a fixed lookup table.
A high score can be appropriate for a clear dispatcher. The metric makes
no prediction about runtime cost or defects.

## RA303

**Repeated literal table key.** In `{walk = 8, ["walk"] = 16}`, two entries
compete for one key. Check intent, then remove a duplicate or give each field
its own name, such as `{walk = 8, run = 16}`. Preserve any required side
effects from the removed initializer. The rule compares explicit names,
unescaped literal strings, booleans and plain decimal integers within one
constructor. It omits implicit list indices, computed keys and escaped strings.
Luau's [TableLiteral lint](https://luau.org/lint/#tableliteral-19) covers related cases.

## RA304

**Possible yield in a render callback.** A callback registered with
`PreRender`, `RenderStepped` or `BindToRenderStep` calls `task.wait` or
`:WaitForChild`. A suspended callback may resume with stale frame state.
Use the callback's delta time for periodic updates. Resolve dependencies
before binding and handle timeouts or removal. A child already present
returns immediately, and a custom method can behave differently.
See [RunService](https://create.roblox.com/docs/reference/engine/classes/RunService)
and [task.wait](https://create.roblox.com/docs/scripting/scheduler#taskwait).

## RA305

Inline first-argument functions passed directly to the global `pcall` or
`xpcall` are skipped. This can hide a swallowed error. Named callbacks and
other wrappers are outside the protection check.

**Unchecked WaitForChild timeout.** When a numeric timeout expires,
[Instance:WaitForChild](https://create.roblox.com/docs/reference/engine/classes/Instance#WaitForChild)
can return `nil`. Immediately reading a field, indexing the result or calling
its method can then fail. Choose the correct behavior for an absent child.

```luau
-- Before
root:WaitForChild("Marker", 5):Destroy()
-- After, if a missing marker needs no action
local marker = root:WaitForChild("Marker", 5)
if marker then
    marker:Destroy()
end
```

Only literal numeric timeouts and direct accesses are checked. Assigned
values, assertions, fallback expressions and dynamic durations are outside
the rule's scope. A custom method may guarantee a result.

## RA401

**Circular module dependency.** RoAudit reports each resolved initialization
edge in a cycle between scanned modules, including a direct self-import.
For example, if Inventory imports Prices and Prices imports Inventory, move
their shared constants into Catalog and import Catalog from both modules.
Alternatively, pass one dependency in after both modules initialize.

The graph resolves unambiguous scanned ModuleScripts reached through
`script.Parent`, stable aliases, literal `WaitForChild` paths and relative
`./`, `../` or `@self/` imports. With `--project`, Rojo mappings also support paths
through `game:GetService(...)` and `@game/`. The cycle check excludes imports inside
functions, conditional expressions and statements, loops and the right
side of short-circuit operators. A static edge does not establish that the
module runs or that the inferred tree matches Studio. See
[Roblox module guidance](https://create.roblox.com/docs/scripting/module)
and [require path resolution](https://create.roblox.com/docs/reference/engine/globals/LuaGlobals#require).
