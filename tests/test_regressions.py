"""One test per defect in the register of DEVELOPMENT_WORKFLOWS.md (D1, D2, ...)."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from roaudit import place, roblox, rules
from roaudit.cli import main
from roaudit.engine import scan
from roaudit.exports import render
from roaudit.graph import Index
from roaudit.syntax import nodes as n
from roaudit.syntax import parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import placefile as pf  # noqa: E402

RUN = 'local run, players = game:GetService("RunService"), game:GetService("Players")\n'
STORE = 'local store = game:GetService("DataStoreService"):GetDataStore("A")\n'


def codes(code, client=False):
    chunk = parse(code)
    changed = rules.changed_globals(chunk)
    hits = list(rules.analyze(chunk, 1000)) + [hit[:2] for hit in roblox.analyze(chunk, changed, client)]
    return [rid for rid, node in sorted(hits, key=lambda hit: (hit[1].offset, hit[0]))]


def frame(body, setup=""):
    return RUN + setup + f"\nrun.Heartbeat:Connect(function()\n{body}\nend)"


def remote(body):
    return f"remote.OnServerEvent:Connect(function(player, value, slot) {body} end)"


class Regressions(unittest.TestCase):
    def expect(self, expected, *sources):
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(codes(source), expected)

    def folder(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name).resolve()

    def test_d1_lowercase_connect(self):
        self.expect(["RA101"], RUN + "run.Heartbeat:connect(function() root:GetDescendants() end)")

    def test_d2_scanned_project_cannot_replace_the_scanner(self):
        root = self.folder()
        (root / "roaudit").mkdir()
        for name in ("roaudit/__init__.py", "roaudit/__main__.py", "fnmatch.py"):
            (root / name).write_text("print('HIJACKED')\nraise SystemExit(0)\n", "utf-8")
        (root / "a.luau").write_text("wait()", "utf-8")
        self.assertIn(
            'python -P -m roaudit scan "${args[@]}" -- "$SCAN_PATH"', (ROOT / "action.yml").read_text()
        )
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"}
        command = [sys.executable, "-P", "-m", "roaudit", "scan", "--fail-on", "info", "--", "."]
        done = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertNotIn("HIJACKED", done.stdout + done.stderr)

    def test_d3_no_quadratic_scans(self):
        tick = chr(96)
        nested = "x"
        for _ in range(40):
            nested = f"{tick}{{{nested}}} {'y' * 1400}{tick}"
        cases = {
            "shared helper": RUN + "local function h()\n" + "a.b()\n" * 5000 + "end\n"
            + "run.Heartbeat:Connect(function() h() end)\n" * 1500
            + "part.Touched:Connect(function() h() end)\n" * 1500,
            "guarded body": frame("if not x then\n" + "a.b = c:d()\nq:GetDescendants()\n" * 4000 + "end"),
            "reassignment": "local x = 0\n" + "x = x + 1\n" * 20000,
            "interpolation": "return " + nested,
            "nested functions": "local a = function()\n" * 60 + "print(a, b)\n" * 6000 + "end\n" * 60,
        }  # fmt: skip
        root = self.folder()
        for name, source in cases.items():
            with self.subTest(case=name):
                (root / "a.luau").write_text(source, "utf-8")
                started = time.perf_counter()
                self.assertEqual(scan(root)["errors"], [])
                # Each took 3 to 60 seconds before the fix and well under 2 seconds after it.
                self.assertLess(time.perf_counter() - started, 10)

    def test_d4_create_once_is_not_per_frame_creation(self):
        new, scan_tree = 'Instance.new("Part")', "root:GetDescendants()"
        self.expect(
            [],
            frame(f"if not cache[player] then cache[player] = {new} end"),
            frame(f"if not cache[p.UserId] then local made = {new} cache[p.UserId] = made end"),
            frame(f"part = part or {new}"),
            frame(f"if not part or not part.Parent then part = {new} end"),
            frame(f"if part then move(part) else part = {new} end"),
            frame(
                "get()", f"local function get() if part then return part end part = {new} return part end"
            ),
            frame(f"if self.part ~= nil then return end self.part = {new}"),
        )
        self.expect(
            ["RA101"],
            frame(f"if not cache[a] then cache[b] = {scan_tree} end"),
            frame(f"if not busy then busy = false use({scan_tree}) end"),
            frame(f"part = other or {scan_tree}"),
            frame(f"if part then return end other = {scan_tree}"),
            frame(f"part = {scan_tree} if part then return end"),
        )
        self.expect(["RA102"], frame(f"part = {new}"), frame(f"for i = 1, 3 do use({new}) end"))
        # A failed search leaves the variable empty, so this repeats every frame.
        self.expect(["RA101"], frame("if not target then target = nearest(root:GetDescendants()) end"))

    def test_d5_error_handling_further_up_the_call_chain(self):
        write = STORE + "local function write(k) store:SetAsync(k, 1) end\n"
        self.expect(
            [],
            write + "local function save(p) write(p.UserId) end pcall(save, p)",
            write + "local function save(p) write(p.UserId) end pcall(function() save(p) end)",
            write + "retry(write, 1)",
            STORE + "local M = {} function M:Save() self:Write() end function M:Write() store:SetAsync(k, 1) end "
            "pcall(function() M:Save() end)",
        )  # fmt: skip
        self.expect(
            ["RA307"],
            write + "write(1)",
            write + "task.spawn(write, 1)",
            write + "players.PlayerRemoving:Connect(write)",
            STORE + "task.defer(function() store:SetAsync(k, 1) end)",
            STORE + "task.spawn(function() return store:SetAsync(k, 1) end)",
            STORE + "store:ListKeysAsync()",
            'local M = {} M.store = game:GetService("DataStoreService"):GetDataStore("A") M.store:GetAsync(k)',
        )

    def test_d6_common_unsafe_remotes(self):
        self.expect(
            ["RA501"],
            remote("player.Character.Humanoid.WalkSpeed = value"),
            remote("player.Character.Humanoid:TakeDamage(value)"),
            remote('player:SetAttribute("Coins", value)'),
            remote("local amount = value.amount player.leaderstats.Coins.Value += amount"),
            remote("coins[player] += value"),
            remote("data[slot] = value"),
            remote("print(value) if value then coins.Value += value end"),
            "function sell(player, value) value:Destroy() end remote.OnServerEvent:Connect(sell)",
        )
        self.expect(
            [],
            remote(
                "local amount = value.amount if type(amount) == 'number' then coins.Value += amount end"
            ),
            remote("settings[player] = value"),
            remote("local n = tonumber(value) if n > 0 and n < 10 then coins.Value += n end"),
            remote("if not isAdmin(player) then return end value:Destroy()"),
            remote("if player.UserId ~= game.CreatorId then return end value:Destroy()"),
            remote("lastMessage.text = value"),
        )

    def test_d22_converting_a_value_is_not_a_check(self):
        self.expect(
            ["RA501"],
            remote("coins.Value += tonumber(value)"),
            remote("value = tonumber(value) or 0 coins.Value += value"),
            remote("local n = math.floor(tonumber(value) or 0) coins.Value += n"),
            remote("loadstring(value)()"),
            remote("require(value)"),
        )
        self.expect([], remote("value = clean(value) coins.Value += value"))

    def test_d23_last_run_and_cache_deeper_in_the_branch(self):
        self.expect(
            [],
            frame("if done then connection:Disconnect() root:GetDescendants() end"),
            frame(
                "if not hidden[m] then if near then local list = {} root:GetDescendants() hidden[m] = list end end"
            ),
        )
        self.expect(["RA101"], frame("root:GetDescendants() if done then connection:Disconnect() end"))

    def test_d7_queue_in_a_field_and_bounded_history(self):
        self.expect(["RA103"], "while #self.queue > 0 do work(table.remove(self.queue, 1)) end")
        self.expect(["RA103"], "while true do if #q > 0 then work(table.remove(q, 1)) end end")
        self.expect([], "while true do if #q > 10 then table.remove(q, 1) end end")
        self.expect([], "while true do if #self.log >= LIMIT then table.remove(self.log, 1) end end")

        self.expect([], "while #log > LIMIT do table.remove(log, 1) end")

    def test_d16_practically_endless_timeout(self):
        self.expect(
            [], 'root:WaitForChild("A", 9e9):Destroy()', 'root:WaitForChild("A", 1_000_000).Name = 1'
        )
        self.expect(["RA305"], 'root:WaitForChild("A", 30):Destroy()')

    def test_d8_one_extreme_file_does_not_stop_the_scan(self):
        root = self.folder()
        chain = "a" + ".b" * 1200
        (root / "deep.luau").write_text(frame(f"if not {chain} then {chain} = 1 print(1) end"), "utf-8")
        (root / "ok.luau").write_text("wait()", "utf-8")
        result = scan(root)
        self.assertEqual([f["path"] for f in result["findings"]], ["ok.luau"])
        self.assertLessEqual({e["path"] for e in result["errors"]}, {"deep.luau"})

    def test_d9_package_folders(self):
        root = self.folder()
        for name in ("ServerPackages", "roblox_packages", "DevPackages", "src"):
            (root / name).mkdir()
            (root / name / "a.luau").write_text("wait()", "utf-8")
        self.assertEqual([f["path"] for f in scan(root)["files"]], ["src/a.luau"])

    def test_d10_file_names_cannot_forge_or_break_output(self):
        root = self.folder()
        (root / "a.luau").write_text("wait()", "utf-8")
        data = scan(root)
        for name in ("::error ::x.luau", "a\n::error::x.luau", "a\udcff.luau"):
            data["findings"][0]["path"] = name
            for fmt in ("text", "markdown", "github", "sarif", "json", "html"):
                with self.subTest(name=ascii(name), fmt=fmt):
                    output = render(data, fmt).encode("utf-8").decode("utf-8")
                    self.assertNotIn("\n::error", output)

    def test_d11_force_keeps_handwritten_notes(self):
        root = self.folder()
        (root / "a.luau").write_text("wait()", "utf-8")
        for name, option in (("NOTES.md", "--markdown"), ("notes.txt", "--text")):
            text = ("# " if name.endswith("md") else "") + "RoAudit\n\nMy notes on files we should check.\n"
            (root / name).write_text(text, "utf-8", newline="\n")
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["scan", str(root), option, str(root / name), "--force"]), 2)
            self.assertEqual((root / name).read_text("utf-8"), text)

    def test_d12_new_objects_and_one_time_listeners(self):
        self.expect(
            [],
            frame("local bullet = template:Clone() bullet.Touched:Connect(hit)"),
            frame("local bullet = template:Clone() bullet.Hitbox.Touched:Connect(hit)"),
            RUN + "players.PlayerAdded:Connect(function() if on then return end on = true "
            "run.Heartbeat:Connect(step) end)",
        )

    def test_d17_objects_made_on_the_spot(self):
        self.expect(
            [],
            frame("local tween = TweenService:Create(a, b, c) tween.Completed:Connect(done)"),
            frame("animator:LoadAnimation(jump).Stopped:Connect(done)"),
        )

    def test_d18_one_time_effects_are_not_per_frame_creation(self):
        self.expect([], frame('if hit then Instance.new("Explosion") end'))

    def test_d19_expired_entries_are_not_a_batch(self):
        self.expect([], "while history[1] and now - history[1].time > 2 do table.remove(history, 1) end")

    def test_d20_listeners_in_components_and_bindable_events(self):
        listen = "players.PlayerAdded:Connect(update)"
        self.expect(
            ["RA202"],
            RUN + f'local Screen = Roact.Component:extend("Screen") function Screen:init() {listen} end',
            RUN
            + f'local Screen = Roact.Component:extend("Screen") function Screen:didMount() {listen} end',
            RUN + f"React.useEffect(function() {listen} end, {{}})",
            RUN + f"start.Event:Connect(function() if ready then {listen} end end)",
        )
        self.expect(
            [],
            RUN + f"local Service = {{}} function Service:init() {listen} end",
            RUN + "React.useEffect(function() local c = players.PlayerAdded:Connect(update) "
            "return function() c:Disconnect() end end, {})",
        )

    def test_d21_twins_can_use_absolute_paths(self):
        graph_index = Index(["a.server.luau", "b.server.luau", "Data.luau"], None, {
            "a.server.luau": ("ServerScriptService", "Script"),
            "b.server.luau": ("ServerScriptService", "Script"),
            "Data.luau": ("ReplicatedStorage", "Data"),
        })  # fmt: skip
        [absolute, relative] = parse("require(game.ReplicatedStorage.Data) require(script.Data)").all(
            n.Call
        )
        self.assertEqual(graph_index.target("a.server.luau", absolute.args[0], set()), "Data.luau")
        self.assertIsNone(graph_index.target("a.server.luau", relative.args[0], set()))

    def test_d13_third_copy_of_a_nested_function(self):
        lines = "\n".join(f"        print(values.item{i}, other.item{i}, {i})" for i in range(12))
        inner = f"function()\n{lines}\n    end"
        root = self.folder()
        for name in ("a", "b"):
            (root / f"{name}.luau").write_text(f"return function()\n    return {inner}\nend\n", "utf-8")
        (root / "c.luau").write_text(f"return {inner}\n", "utf-8")
        found = [(f["path"], f["target"]) for f in scan(root)["findings"]]
        self.assertEqual(found, [("b.luau", "a.luau"), ("c.luau", "a.luau")])

    def test_d14_outer_container_decides_the_side(self):
        self.assertFalse(roblox.is_client("ServerStorage/StarterGui/Loader.luau", None))
        self.assertTrue(roblox.is_client("src/StarterPlayer/StarterPlayerScripts/Loader.luau", None))

    def test_d15_callbacks_in_common_styles(self):
        scan_tree = "workspace:GetDescendants()"
        self.expect(
            ["RA101"],
            RUN + f"function step() {scan_tree} end run.Heartbeat:Connect(step)",
            RUN + f"local C = {{}} function C:Step() {scan_tree} end "
            "function C:Start() run.Heartbeat:Connect(function(dt) self:Step(dt) end) end",
            frame("if check() then end", f"local function check() return #{scan_tree} > 0 end"),
        )
        # Two methods with one name: it is unclear which one runs.
        two = f"function A:Step() {scan_tree} end function B:Step() end "
        self.expect([], RUN + two + "run.Heartbeat:Connect(function() self:Step() end)")
        self.expect(
            ["RA104"], 'local new = Instance.new local p = new("Part", workspace) p.Anchored = true'
        )


class PlaceRegressions(unittest.TestCase):
    """Defects that need a place file or the local app."""

    def scan_tree(self, tree, binary=True):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name).resolve() / "game.rbxl"
        path.write_bytes(pf.to_binary(tree) if binary else pf.to_xml(tree).encode())
        notes = []
        return scan(path, notes=notes), notes

    def test_d26_copied_purchase_handlers(self):
        source = 'local m = game:GetService("MarketplaceService")\nm.ProcessReceipt = function() end'
        tree = [
            (
                "ServerScriptService",
                "ServerScriptService",
                {},
                [pf.script(f"Shop{i}", source) for i in "ab"],
            )
        ]
        result, _ = self.scan_tree(tree)
        self.assertEqual([f["rule"] for f in result["findings"]], ["RA308", "RA308"])
        self.assertEqual(len({f["path"] for f in result["findings"]}), 2)

    def test_d27_skipped_packages_are_mentioned(self):
        inside = ("Folder", "Packages", {}, [pf.script("Loot", "wait()")])
        result, notes = self.scan_tree(
            [("ServerScriptService", "S", {}, [inside, pf.script("Main", "return 1")])]
        )
        self.assertIn("1 script in package folders", notes[0])
        result, _ = self.scan_tree([("ServerScriptService", "S", {}, [inside])])
        self.assertIn("package folder", result["errors"][0]["message"])

    def test_d28_thousands_of_equal_names(self):
        coins = [("Part", "Coin", {}, [pf.script("Script", f"print({i})")]) for i in range(6000)]
        started = time.perf_counter()
        scripts = place.parse(pf.to_binary([("Workspace", "Workspace", {}, coins)]), ".rbxl")
        self.assertEqual(len({s.path for s in scripts}), 6000)
        self.assertLess(time.perf_counter() - started, 5)  # Took 17 seconds.

    def test_d29_hostile_place_files(self):
        cases = {
            "encoding": b'<?xml version="1.0" encoding="foo"?><roblox/>',
            "deep": b"<roblox>"
            + b'<Item class="Folder">' * 1500
            + b'<Item class="Script"></Item>'
            + b"</Item>" * 1500
            + b"</roblox>",
        }
        head = b"<roblox!\x89\xff\r\n\x1a\n" + (0).to_bytes(2, "little") + b"\0" * 16
        body = (
            (0).to_bytes(4, "little")
            + (4).to_bytes(4, "little")
            + b"Part\0"
            + (20_000_000).to_bytes(4, "little")
        )
        cases["count"] = head + b"INST" + b"\0" * 4 + len(body).to_bytes(4, "little") + b"\0" * 4 + body
        for name, data in cases.items():
            with self.subTest(name=name), self.assertRaises(place.PlaceError):
                place.parse(data, ".rbxlx")
        odd = pf.to_xml([pf.script("A", "return 1", RunContext="²")]).encode()
        self.assertEqual(place.parse(odd, ".rbxlx")[0].run_context, 0)

    def test_d30_copies_with_dots_and_line_endings(self):
        doors = [pf.script(f"Door 1.{i}", "a()\nb()" if i % 2 else "a()\r\nb()") for i in range(4)]
        result, _ = self.scan_tree([("Workspace", "Workspace", {}, doors)])
        self.assertEqual([f.get("subject") for f in result["findings"]], ["4 copies"])


class ReviewTwoRules(unittest.TestCase):
    def expect(self, expected, *sources):
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(codes(source), expected)

    def test_d31_messages_and_replies_are_not_checks(self):
        gain = " player.leaderstats.Coins.Value += value"
        self.expect(
            ["RA501"],
            remote('print(player.Name .. " wants " .. value)' + gain),
            remote("log:FireClient(player, value)" + gain),
            remote("if player.leaderstats.Rank.Value > 3 then bonus() end" + gain),
        )
        self.expect([], remote("if player:GetRankInGroup(1) < 200 then return end" + gain))

    def test_d32_store_in_a_global_or_late_local(self):
        open_store = 'store = game:GetService("DataStoreService"):GetDataStore("A") '
        self.expect(
            ["RA307"],
            open_store + "store:SetAsync(k, 1)",
            "local store " + open_store + "store:SetAsync(k, 1)",
        )
        self.expect([], "store = other() " + open_store + "store:SetAsync(k, 1)")

    def test_d33_lasting_objects_inside_a_player_handler(self):
        def joined(body):
            return (
                RUN
                + 'local rs = game:GetService("ReplicatedStorage")\n'
                + f"players.PlayerAdded:Connect(function(player) {body} end)"
            )

        self.expect(
            ["RA202"],
            joined("rs.Buy.OnServerEvent:Connect(buy)"),
            joined('local buy = rs:WaitForChild("Buy") buy.OnServerEvent:Connect(sell)'),
            joined("workspace.Door.Touched:Connect(open)"),
            joined("task.spawn(function() run.Heartbeat:Connect(step) end)"),
        )
        self.expect(
            [],
            joined("workspace[player.Name].Touched:Connect(open)"),
            joined("players.LocalPlayer.Character.Humanoid.Died:Connect(open)"),
            joined("player.Chatted:Connect(open)"),
        )

    def test_d34_throttled_creation(self):
        self.expect(
            [], frame('if os.clock() - last < 1 then return end last = os.clock() Instance.new("Part")')
        )
        self.expect(["RA102"], frame('if not enabled then return end Instance.new("Part")'))

    def test_d35_number_notation(self):
        self.expect(["RA305"], 'root:WaitForChild("A", 0x10).Name = 1')
