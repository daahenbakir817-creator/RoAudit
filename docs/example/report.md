# RoAudit

12/12 files · 102 lines · 16 problems · 3 suggestions

## Players cannot see this server folder

Error · RA402 · high confidence

Players never receive what is inside these folders. The script gets an error, or WaitForChild waits forever.

**What to try:** Move what players need to ReplicatedStorage, or ask the server for it with a remote.

- client/Manifest.client.luau:2:18 (ServerStorage)

## A failed load can wipe saved data

Error · RA310 · medium confidence

Data stores fail now and then. If loading fails here, the player continues with starting values. The next save writes those over the real data, and the player loses everything.

**What to try:** Remember that loading failed and do not save for that player. Try again a few times, or ask the player to rejoin. Test it by making the load fail on purpose.

- server/Profiles.server.luau:9:16

## Hidden code

Error · RA502 · high confidence

It pushes code far off the screen, or disguises a call that loads code from someone else's asset. Free models with a backdoor do this. Such code can give a stranger control of your game.

**What to try:** Do not play or publish the game yet. Look at the marked line, scroll far to the right, and delete the script unless you know exactly what it does. Then check the rest of that model.

- world/Crane/Weld.server.luau:4:184 (code far to the right)  (also line 4)

## Searches all objects every frame

Warning · RA101 · medium confidence

This builds a list of everything inside an object about 60 times a second. The bigger your game gets, the slower this becomes.

**What to try:** If the objects never change, make the list once before connecting. If they do change, update the list with DescendantAdded and DescendantRemoving, or search less often.

- client/Beacon.client.luau:8:20

## A new listener is added every frame

Warning · RA201 · medium confidence

This connects again about 60 times a second. Old listeners keep running, so one click can fire hundreds of times and the game gets slower and slower.

**What to try:** Connect once, outside the code that runs every frame. Keep the connection and disconnect it when you no longer need it.

- client/Beacon.client.luau:15:5

## Waiting inside code that runs every frame

Warning · RA304 · medium confidence

The next frame does not wait for this one, so several copies run at the same time and use old values.

**What to try:** Find the objects before you connect. To do something less often, add up the time that passed instead of waiting.

- client/Beacon.client.luau:18:20

## WaitForChild can return nil here

Warning · RA305 · medium confidence

If the object does not appear in time, the result is nil and the next step stops the script with an error.

**What to try:** Store the result and check it before you use it. Decide what should happen when the object is missing.

- client/Board.client.lua:1:16

## A data store error can stop this script

Warning · RA307 · medium confidence

Data stores fail now and then. Without pcall, the error stops this code, so loading or saving can be skipped for a player.

**What to try:** Wrap the request in pcall and decide what happens when it fails. After a failed load, never save starting values over the real data.

- server/Arrivals.server.luau:8:20

## Listeners pile up and are never removed

Warning · RA202 · medium confidence

Each time this runs, one more listener is added. It keeps running after the player has left or the screen has closed, so a server that runs for a long time gets slower.

**What to try:** Keep the connection and disconnect it when the player leaves or the screen closes. Or connect once and loop over the players inside.

- server/Arrivals.server.luau:10:5

## The server waits for a player's answer

Warning · RA306 · high confidence

A player's game may never answer. Then this server code waits forever. If the player leaves or their script fails, the server gets an error.

**What to try:** Send a RemoteEvent, and let the client answer with another RemoteEvent. Stop waiting after a while and check the answer.

- server/Trade.server.luau:6:8

## A cheater can choose this value

Warning · RA501 · medium confidence

Exploiters can call this remote with any value they like. Here that value is used directly, for example to change coins, deal damage or destroy an object.

**What to try:** Let the server decide. Look up prices and amounts on the server, check that the player owns the item, and check the type and size of every number.

- server/Trade.server.luau:7:43  (also line 8)

## Modules that load each other in a circle

Warning · RA401 · medium confidence

One module starts loading before the other has finished. Studio can then stop with an error about a recursive require.

**What to try:** Move what both modules need into a third module, or load one of them later, inside a function.

- shared/Berths.luau:1:18 → shared/Schedule.luau
- shared/Schedule.luau:1:16 → shared/Berths.luau

## The same key is used twice in a table

Warning · RA303 · high confidence

Lua keeps only one of the values. The other one is lost without an error message.

**What to try:** Decide which value you meant. Remove the other one, or give it its own key.

- shared/Palette.luau:4:5

## Creates new objects every frame

Suggestion · RA102 · medium confidence

New objects appear about 60 times a second. If they are not removed they pile up, and even removing them costs time.

**What to try:** Create the object once, change it every frame, and destroy it when it is no longer needed.

- client/Beacon.client.luau:13:18

## Old wait, spawn or delay

Suggestion · RA301 · high confidence

Roblox replaced these with the task library. The old versions can wait longer than you ask when the game is busy.

**What to try:** Use task.wait, task.delay, and task.spawn or task.defer. task.spawn starts at once, task.defer starts a moment later. Test the timing afterwards.

- client/Board.client.lua:3:5

## Slow way to empty a list

Suggestion · RA103 · medium confidence

Each removal moves every other item one place. With a long list this gets very slow.

**What to try:** If the list does not change meanwhile, loop over it once and clear it afterwards. For a waiting line that keeps growing, remember the position of the first item instead.

- server/Queue.server.luau:3:21
