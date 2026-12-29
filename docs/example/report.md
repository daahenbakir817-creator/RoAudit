# RoAudit

7/7 files · 52 lines · 10 findings · 0 suppressed · 0 errors · 0 unresolved imports

- **client/Beacon.client.luau:8:20** RA101 warning (medium) Tree traversal in a frame callback — For a fixed hierarchy, take one snapshot before connecting. For changing trees, track additions and removals or reduce the scan frequency. Profile a representative scene.
- **client/Beacon.client.luau:15:5** RA201 warning (medium) Discarded connection in a frame callback — For a persistent signal, connect once outside the frame loop. Keep the handle and disconnect it when the owner stops.
- **client/Beacon.client.luau:18:20** RA304 warning (medium) Possible yield in a render callback — Resolve dependencies before binding. Handle timeouts and streamed-out instances. Use elapsed frame time to schedule work instead of sleeping in the callback.
- **client/Board.client.lua:1:16** RA305 warning (medium) Unchecked WaitForChild timeout — Store the result and handle a missing child explicitly. Decide whether to retry, load a fallback or skip this update.
- **client/Board.client.lua:3:5** RA301 warning (high) Legacy scheduler call — Consider task.wait, task.defer for deferred spawn, or task.delay. Check timing, callback arguments and return values before migrating. task.spawn resumes immediately.
- **shared/Berths.luau:1:18** RA401 warning (medium) Circular module dependency → shared/Schedule.luau — Extract shared definitions into an independent module or inject a dependency after initialization.
- **shared/Palette.luau:4:5** RA303 warning (high) Repeated literal table key — Check which value was intended. Remove the duplicate or give distinct fields different keys. Preserve any necessary side effects.
- **shared/Schedule.luau:1:16** RA401 warning (medium) Circular module dependency → shared/Berths.luau — Extract shared definitions into an independent module or inject a dependency after initialization.
- **client/Beacon.client.luau:13:18** RA102 info (medium) Instance creation in a frame callback — Measure instance counts first. For one persistent visual, create it once, update it and destroy it when its owner stops.
- **server/Queue.server.luau:3:21** RA103 info (medium) Front removal inside a loop — For a fixed batch, process entries in order and clear the table once. For a live queue, track head and tail indices and release consumed references.
