# RoAudit

10/10 files · 79 lines · 16 findings · 0 suppressed · 0 errors · 0 unresolved imports

- **client/Manifest.client.luau:2:18** RA402 error (high) Client code reads a server-only container (ServerStorage) — Move shared content to ReplicatedStorage, or ask the server through a remote.
- **client/Beacon.client.luau:8:20** RA101 warning (medium) Tree traversal in a frame callback — For a fixed hierarchy, take one snapshot before connecting. For changing trees, track additions and removals or reduce the scan frequency. Profile a representative scene.
- **client/Beacon.client.luau:15:5** RA201 warning (medium) Discarded connection in a frame callback — For a persistent signal, connect once outside the frame loop. Keep the handle and disconnect it when the owner stops.
- **client/Beacon.client.luau:18:20** RA304 warning (medium) Possible yield in a render callback — Resolve dependencies before binding. Handle timeouts and streamed-out instances. Use elapsed frame time to schedule work instead of sleeping in the callback.
- **client/Board.client.lua:1:16** RA305 warning (medium) Unchecked WaitForChild timeout — Store the result and handle a missing child explicitly. Decide whether to retry, load a fallback or skip this update.
- **client/Board.client.lua:3:5** RA301 warning (high) Legacy scheduler call — Consider task.wait, task.defer for deferred spawn, or task.delay. Check timing, callback arguments and return values before migrating. task.spawn resumes immediately.
- **server/Arrivals.server.luau:8:20** RA307 warning (medium) Data store request without error handling — Wrap the request in pcall, check the result and decide what happens on failure. Never save default data after a failed load.
- **server/Arrivals.server.luau:10:5** RA202 warning (medium) Service listener added by a repeating event — Keep the connection and disconnect it when its owner goes away, or connect once outside the handler and loop over the current owners.
- **server/Trade.server.luau:6:8** RA306 warning (high) Server waits for a client reply — Send a RemoteEvent and let the client answer with its own RemoteEvent. Track a deadline on the server and validate the answer.
- **server/Trade.server.luau:7:43** RA501 warning (medium) Unchecked value from a client — Check the type, range and ownership on the server before using the value. For amounts, also reject NaN, or look the amount up on the server instead.
- **server/Trade.server.luau:8:9** RA501 warning (medium) Unchecked value from a client — Check the type, range and ownership on the server before using the value. For amounts, also reject NaN, or look the amount up on the server instead.
- **shared/Berths.luau:1:18** RA401 warning (medium) Circular module dependency → shared/Schedule.luau — Extract shared definitions into an independent module or inject a dependency after initialization.
- **shared/Palette.luau:4:5** RA303 warning (high) Repeated literal table key — Check which value was intended. Remove the duplicate or give distinct fields different keys. Preserve any necessary side effects.
- **shared/Schedule.luau:1:16** RA401 warning (medium) Circular module dependency → shared/Berths.luau — Extract shared definitions into an independent module or inject a dependency after initialization.
- **client/Beacon.client.luau:13:18** RA102 info (medium) Instance creation in a frame callback — Measure instance counts first. For one persistent visual, create it once, update it and destroy it when its owner stops.
- **server/Queue.server.luau:3:21** RA103 info (medium) Front removal inside a loop — For a fixed batch, process entries in order and clear the table once. For a live queue, track head and tail indices and release consumed references.
