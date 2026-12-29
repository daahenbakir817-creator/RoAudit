# Rule reference

Use the location to inspect the code, then decide whether the advice fits its
owner, lifetime and workload. The HTML report includes original before-and-after
examples. They illustrate a change to review, never a patch to apply blindly.

| ID | Finding | Default severity | Confidence | Typical effort |
|---|---|---|---|---|
| [RA101](#ra101) | Searches all objects every frame | Warning | Medium | Medium |
| [RA102](#ra102) | Creates new objects every frame | Info | Medium | Medium |
| [RA103](#ra103) | Slow way to empty a list | Info | Medium | Medium |
| [RA104](#ra104) | Parent is set before the other properties | Info | High | Small |
| [RA201](#ra201) | A new listener is added every frame | Warning | Medium | Small |
| [RA202](#ra202) | Listeners pile up and are never removed | Warning | Medium | Medium |
| [RA301](#ra301) | Old wait, spawn or delay | Info | High | Small |
| [RA302](#ra302) | Function with very many branches | Info | High | Large |
| [RA303](#ra303) | The same key is used twice in a table | Warning | High | Small |
| [RA304](#ra304) | Waiting inside code that runs every frame | Warning | Medium | Medium |
| [RA305](#ra305) | WaitForChild can return nil here | Warning | Medium | Small |
| [RA306](#ra306) | The server waits for a player's answer | Warning | High | Medium |
| [RA307](#ra307) | A data store error can stop this script | Warning | Medium | Small |
| [RA308](#ra308) | Purchases can get lost | Error | Medium | Medium |
| [RA309](#ra309) | Old Roblox feature | Info | High | Medium |
| [RA310](#ra310) | A failed load can wipe saved data | Error | Medium | Medium |
| [RA401](#ra401) | Modules that load each other in a circle | Warning | Medium | Medium |
| [RA402](#ra402) | Players cannot see this server folder | Error | High | Small |
| [RA403](#ra403) | The same function exists twice | Info | High | Medium |
| [RA404](#ra404) | The same script is copied into many objects | Info | High | Medium |
| [RA501](#ra501) | A cheater can choose this value | Warning | Medium | Small |
| [RA502](#ra502) | Hidden code | Error | High | Medium |
| [RA503](#ra503) | Loads code from another asset | Warning | High | Small |

**Severity** separates problems (errors and warnings) from suggestions (info). **High confidence** means RoAudit can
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

- `Connect`, `ConnectParallel` or the older `connect` on `Heartbeat`, `PreAnimation`, `PreSimulation`,
  `PostSimulation`, `Stepped`, `PreRender` or `RenderStepped`.
- `BindToRenderStep` with its third argument as the callback.

The rules examine the callback and the functions of the same file that it calls
unconditionally, including methods such as `self:Update()` when only one method in
the file has that name. They omit nested functions, helpers called inside a condition,
helpers from other modules, event wrappers and `Once` registrations. Code inside
`if cache == nil then cache = ... end`, or after `if cache then return end`, is
skipped when it stores a value that cannot be nil, because it runs once.
If several signals share one function, each suspicious call appears once per
rule. A guard may already limit how often an operation occurs.

## RA101

**Searches all objects every frame.** A call to `root:GetDescendants()`
builds an array for the whole subtree. Consider how often the tree changes.
For a fixed hierarchy, move `local parts = root:GetDescendants()` outside the
callback and reuse `parts`. For a streaming hierarchy, maintain membership
with addition and removal events and clean up on teardown. A snapshot can miss
new descendants or retain destroyed instances. A custom method can have
different semantics. See [Roblox's high-frequency event guidance](https://create.roblox.com/docs/performance-optimization/improve#script-computation).

## RA102

**Creates new objects every frame.** A direct global `Instance.new(...)`
appears in a frame callback. If one visual follows the player, create it once,
update its transform in the callback, disconnect and destroy it on teardown.
Separate effects may need different instances. Check the allocation rate and
instance count before introducing a pool. Creation behind a condition is not reported,
because it is usually a single event. This rule cannot infer object
lifetimes. See [script memory usage](https://create.roblox.com/docs/performance-optimization/improve#script-memory-usage).

## RA103

**Slow way to empty a list.** In an array, removing the first entry
shifts the others. Repeating this to drain the whole array can take quadratic
work. The rule checks `table.remove(queue, 1)` on a variable from outside the
loop, or on a field such as `self.queue`. It skips one-time loop setup, fresh local
queues inside the loop, lists kept below a limit with `#list > limit` and loops that
drop expired entries by testing `list[1]`.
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

## RA104

**Parent is set before the other properties.** `Instance.new("Part", workspace)` puts the part
in the world before its properties are set. Later changes can each trigger
replication, layout or physics work. Roblox marks the parent argument as [not
recommended for performance](https://create.roblox.com/docs/reference/engine/datatypes/Instance#new).
Set `Parent` last. Only calls that are followed by property changes are reported, and small
interface modifiers such as `UICorner` are skipped.

## RA201

**A new listener is added every frame.** A standalone `:Connect(...)`
or `:ConnectParallel(...)` statement drops its handle. If the event source
survives, successive registrations may leave several handlers active.
For a persistent button, move `local handle = button.Activated:Connect(selectItem)`
to setup and call `handle:Disconnect()` on teardown. A custom signal or an
owner destroyed immediately may clean itself up. A saved handle is outside
the rule's scope even if cleanup never occurs.
See [RBXScriptSignal](https://create.roblox.com/docs/reference/engine/datatypes/RBXScriptSignal).

## RA202

**Listeners pile up and are never removed.** A handler such as `PlayerAdded`
connects to an event of a service and drops the connection:

```luau
Players.PlayerAdded:Connect(function(player)
    RunService.Heartbeat:Connect(function()
        update(player)
    end)
end)
```

`RunService` never goes away, so one listener stays behind for every player who
ever joined, and it keeps that player's data in memory. Store the connection and
disconnect it when the player leaves. Connections to the player's own events are
not reported, because [Destroy](https://create.roblox.com/docs/reference/engine/classes/Instance#Destroy)
disconnects them. A handler that starts with `if connected then return end` and then
sets that flag is not reported either.

The same applies to code that runs each time an interface component appears: the
`init` and `didMount` methods of Roact components, and `useEffect` functions in React
that return no cleanup.

## RA301

The check skips files containing a direct call named `setfenv`. Such calls can
change the environment of the script or a function. Indirect calls can still
escape detection.

**Old wait, spawn or delay.** Roblox deprecates three scheduling globals. The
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

**Function with very many branches.** Each function starts at one. Add one
for every `if` and `elseif` condition, including conditional expressions,
every `while`, `repeat` and `for` loop, and every `and` or `or` expression.
Nested functions get separate scores. The file's top level has no score.
The default flag starts at **41** because the threshold is **40** and the
comparison is strictly greater than the threshold.

For example, `if ready and visible then draw() end` adds two points.
Split independent responsibilities into named functions with focused tests,
or replace a long list of equality checks with a fixed lookup table.
A high score can be appropriate for a clear dispatcher. The metric makes
no prediction about runtime cost or defects.

## RA303

**The same key is used twice in a table.** In `{walk = 8, ["walk"] = 16}`, two entries
compete for one key. Check intent, then remove a duplicate or give each field
its own name, such as `{walk = 8, run = 16}`. Preserve any required side
effects from the removed initializer. The rule compares explicit names,
unescaped literal strings, booleans and plain decimal integers within one
constructor. It omits implicit list indices, computed keys and escaped strings.
Luau's [TableLiteral lint](https://luau.org/lint/#tableliteral-19) covers related cases.

## RA304

**Waiting inside code that runs every frame.** A callback registered with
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

**WaitForChild can return nil here.** When a numeric timeout expires,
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

Only literal timeouts below an hour and direct accesses are checked. Assigned
values, assertions, fallback expressions and dynamic durations are outside
the rule's scope. A custom method may guarantee a result.

## RA306

**The server waits for a player's answer.** With `RemoteFunction:InvokeClient`, a client
that never returns leaves the server thread waiting forever, and a client that
errors or leaves raises an error on the server. Roblox [documents these risks](https://create.roblox.com/docs/reference/engine/classes/RemoteFunction#InvokeClient)
and suggests `RemoteEvent:FireClient`. Wrapping the call in `pcall` handles the
errors but not the endless wait.

## RA307

**A data store error can stop this script.** Data store requests can fail, and
Roblox advises [wrapping them in pcall](https://create.roblox.com/docs/cloud-services/data-stores).
The rule recognizes stores obtained from `DataStoreService` in the same file. It
also knows fields such as `self.store`. It is silent when the function runs under
`pcall` in that file, directly or through other functions, when it directly returns
the request to its caller, or when an unknown wrapper receives it. After
a failed load, do not save default data over the player's progress.

## RA308

**Purchases can get lost.** [ProcessReceipt](https://create.roblox.com/docs/reference/engine/classes/MarketplaceService#ProcessReceipt)
holds one callback, so the last script to assign it wins and purchases handled
elsewhere may never be granted. Use one handler that looks up the product.
Several places in one repository can each have their own handler. Scan them with
their own Rojo project to avoid this finding.

## RA309

**Old Roblox feature.** Checks a short list that Roblox marks as deprecated:
the `Body...` movers such as `BodyVelocity` and `BodyGyro`, `RocketPropulsion`, and
the Workspace methods starting with `FindPartOnRay` and `FindPartsInRegion3`. The replacements behave
differently, so test the change. Studio reports many more deprecated members.

## RA310

**A failed load can wipe saved data.** This is one of the most painful bugs in a live
game. `GetAsync` fails, the script continues with starting values, and the next save
writes those over the player's real data:

```luau
local ok, saved = pcall(function()
    return store:GetAsync(key)
end)
profiles[player] = ok and saved or { Coins = 0 }
-- later
store:SetAsync(key, profiles[player])
```

RoAudit reports a load when its failure is ignored and the same store is saved in the
same script without a check that a failed load would stop. It is silent when the
failure kicks the player, is retried in a loop, is remembered in a flag or is returned
to the caller, and when the profile exists only after a successful load. Roblox
explains [errors and retries](https://create.roblox.com/docs/cloud-services/data-stores)
for data stores. Stores that hold no player data may not need the check.

## RA401

**Modules that load each other in a circle.** RoAudit reports each resolved initialization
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

## RA402

**Players cannot see this server folder.** The contents of [ServerStorage](https://create.roblox.com/docs/reference/engine/classes/ServerStorage)
and `ServerScriptService` do not replicate to clients. A client script that looks
inside finds nothing, and `WaitForChild` keeps waiting. A script counts as client
code when its name ends in `.client`, or when it sits under StarterPlayer,
StarterGui, StarterPack or ReplicatedFirst in the Rojo tree or folder path. Shared
modules are not reported. One finding is shown per service and file.

## RA403

**The same function exists twice.** Two functions have the same parameters and exactly
the same code, ignoring comments and whitespace. Only functions of at least 10
lines and 80 tokens count. The finding points to the first copy. Copies in
separate places of one experience can be intentional.

## RA404

**The same script is copied into many objects.** A place or model file contains the same script
three times or more, for example one inside every coin. Each copy runs separately
and must be fixed separately. A single script can handle all tagged objects through
[CollectionService](https://create.roblox.com/docs/reference/engine/classes/CollectionService).
RoAudit reviews the first copy only, so its other findings appear once.

## RA501

**A cheater can choose this value.** Exploiters can fire a remote with any value.
The rule looks at `OnServerEvent` and `OnServerInvoke` handlers and reports an
argument, or a field of it, that is never checked and is used to destroy or change
an object, set a property such as `WalkSpeed` or `Value`, deal damage or change a
number:

```luau
sell.OnServerEvent:Connect(function(player, crate, price)
    player.leaderstats.Coins.Value += price
    crate:Destroy()
end)
```

Look the price up on the server and confirm that the player owns the crate. A
comparison, lookup or function call that receives the value counts as a check, and
handlers that test a permission such as `isAdmin` are skipped. Silence does not mean
the handler is safe. Testing only `if amount then` is not a check. See [securing the
client-server boundary](https://create.roblox.com/docs/scripting/security/client-server-boundary).

Functions such as `tonumber`, `math.floor` and `Vector3.new` only convert a value and do
not count as a check. Running a client value with `loadstring` or `require` is reported
too. Each handler is listed separately.

## RA502

**Hidden code.** Free models sometimes contain a backdoor: a short script that loads
code from a stranger's asset. To stay unnoticed it uses tricks that honest code does
not need. RoAudit reports code placed after at least 150 spaces or tabs, names written
backwards or in number codes (`"eriuqer"`), calls through `getfenv()` with a computed
name, and `require` with an asset ID built from a sum. Look at the marked line without
running the game, and scroll far to the right. If you do not know what it does, delete
the script and check the rest of the model.

Other tricks exist, so no finding does not mean that a model is safe. Code that was
scrambled on purpose by a seller can look the same.

## RA503

**Loads code from another asset.** `require(1234567890)` downloads a public module when
the game runs. The owner can change it later, and your game runs the new version. Some
admin systems work this way. Check who owns the asset, or keep your own copy of the
module. See [require](https://create.roblox.com/docs/reference/engine/globals/LuaGlobals#require).
