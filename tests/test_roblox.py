"""Original regression fixtures for lifecycle, networking, data and project rules."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from roaudit import roblox, rules
from roaudit.cli import main
from roaudit.engine import scan
from roaudit.exports import render
from roaudit.syntax import parse

SETUP = """
local run = game:GetService("RunService")
local players = game:GetService("Players")
local marketplace = game:GetService("MarketplaceService")
local askChoice, buy, key, prices, handlers = ...
"""


def found(code, client=False):
    chunk = parse(code)
    hits = roblox.analyze(chunk, rules.changed_globals(chunk), client)
    return [rid for rid, node, _ in sorted(hits, key=lambda hit: hit[1].offset)]


def local_rules(code):
    return [rid for rid, node in sorted(rules.analyze(parse(code)), key=lambda hit: hit[1].offset)]


class CatalogTests(unittest.TestCase):
    def test_metadata_and_examples(self):
        for rid, rule in roblox.RULES.items():
            with self.subTest(rule=rid):
                self.assertTrue(all(isinstance(value, str) and value.strip() for value in rule.values()))
                self.assertIn(rule["severity"], {"info", "warning", "error"})
                self.assertIn(rule["confidence"], {"medium", "high"})
                if rid in {"RA308", "RA403", "RA404"}:
                    continue  # These need several files and are covered below.
                client = rid == "RA402"
                self.assertEqual(set(found(SETUP + rule["before"], client)), {rid})
                self.assertEqual(found(SETUP + rule["after"], client), [])


class CallbackTests(unittest.TestCase):
    def test_lowercase_connect_alias(self):
        code = SETUP + "run.Heartbeat:connect(function() root:GetDescendants() end)"
        self.assertEqual(local_rules(code), ["RA101"])

    def test_helpers_called_every_frame(self):
        helper = SETUP + "local function draw() root:GetDescendants() end\n"
        self.assertEqual(local_rules(helper + "run.Heartbeat:Connect(function() draw() end)"), ["RA101"])
        both = "run.Heartbeat:Connect(function() draw() end) run.Stepped:Connect(function() draw() end)"
        self.assertEqual(local_rules(helper + both), ["RA101"])
        for body in (
            "if dirty then draw() end",
            "local x = dirty and draw()",
            "later(function() draw() end)",
        ):
            with self.subTest(body=body):
                self.assertEqual(local_rules(helper + f"run.Heartbeat:Connect(function() {body} end)"), [])

    def test_recursive_helpers_terminate(self):
        code = SETUP + "local function a() a() root:GetDescendants() end run.Heartbeat:Connect(a)"
        self.assertEqual(local_rules(code), ["RA101"])

    def test_values_cached_on_first_frame(self):
        for guard, fill in (
            ("parts == nil", "parts = root:GetDescendants()"),
            ("not self.parts", "self.parts = root:GetDescendants()"),
            ("nil == parts", "parts = {} for _, p in root:GetDescendants() do parts[p] = true end"),
        ):
            with self.subTest(guard=guard):
                frame = f"run.Heartbeat:Connect(function() if {guard} then {fill} end end)"
                self.assertEqual(local_rules(SETUP + "local parts " + frame), [])
        for body in (
            "if parts == nil then other = root:GetDescendants() end",
            "if parts ~= nil then parts = root:GetDescendants() end",
            "if parts == nil then a() else parts = root:GetDescendants() end",
        ):
            with self.subTest(body=body):
                frame = f"run.Heartbeat:Connect(function() {body} end)"
                self.assertEqual(local_rules(SETUP + "local parts " + frame), ["RA101"])


class ServiceListenerTests(unittest.TestCase):
    def check(self, body, expected, outer="players.PlayerAdded"):
        self.assertEqual(found(SETUP + f"{outer}:Connect(function(player) {body} end)"), expected, body)

    def test_reported(self):
        for body in (
            "run.Heartbeat:Connect(step)",
            "local unused = run.Heartbeat:Connect(step)",
            "players.PlayerRemoving:Connect(step)",
            "workspace.ChildAdded:Connect(step)",
            "workspace:GetPropertyChangedSignal('Gravity'):Connect(step)",
        ):
            self.check(body, ["RA202"])
        self.check("run.Heartbeat:Connect(step)", ["RA202"], "button.Activated")
        self.check("run.Heartbeat:Connect(step)", ["RA202"], "part:GetAttributeChangedSignal('On')")

    def test_named_handler_and_helper(self):
        code = """
            local function watch(player) run.Heartbeat:Connect(step) end
            local function added(player) watch(player) end
            players.PlayerAdded:Connect(added)
        """
        self.assertEqual(found(SETUP + code), ["RA202"])

    def test_managed_or_owned_by_the_instance(self):
        for body in (
            "player.CharacterAdded:Connect(step)",
            "connections[player] = run.Heartbeat:Connect(step)",
            "local c = run.Heartbeat:Connect(step) player.Destroying:Once(function() c:Disconnect() end)",
            "maid:GiveTask(run.Heartbeat:Connect(step))",
            "run.Heartbeat:Once(step)",
            "signal:Connect(step)",
        ):
            self.check(body, [])
        self.check("run.Heartbeat:Connect(step)", [], "thing.Destroying")
        self.assertEqual(found(SETUP + "run.Heartbeat:Connect(step)"), [])


class DataTests(unittest.TestCase):
    STORE = 'local dss = game:GetService("DataStoreService") local store = dss:GetDataStore("A")\n'

    def test_reported(self):
        for code in (
            "store:SetAsync(k, v)",
            "local function save() store:SetAsync(k, v) end save()",
            "function Module.save() store:SetAsync(k, v) end",
            "players.PlayerRemoving:Connect(function() store:SetAsync(k, v) end)",
            "task.spawn(function() store:UpdateAsync(k, f) end)",
            "dss:GetOrderedDataStore('B'):GetSortedAsync(false, 10)",
        ):
            with self.subTest(code=code):
                self.assertEqual(found(self.STORE + code), ["RA307"])

    def test_protected_or_unknown(self):
        for code in (
            "pcall(function() store:SetAsync(k, v) end)",
            "xpcall(function() store:SetAsync(k, v) end, warn)",
            "pcall(store.SetAsync, store, k, v)",
            "local function save() store:SetAsync(k, v) end pcall(save)",
            "local function save() store:SetAsync(k, v) end pcall(function() save() end)",
            "function Module.save() store:SetAsync(k, v) end pcall(function() Module.save() end)",
            "function Module:save() store:SetAsync(k, v) end pcall(function() Module:save() end)",
            "local function load() return store:GetAsync(k) end",
            "retry(function() store:SetAsync(k, v) end)",
            "http:GetAsync(url)",
            "store:Other(k)",
        ):
            with self.subTest(code=code):
                self.assertEqual(found(self.STORE + code), [])


class RemoteTests(unittest.TestCase):
    def check(self, body, expected):
        code = f"remote.OnServerEvent:Connect(function(player, value) {body} end)"
        self.assertEqual(found(code), expected, body)

    def test_reported(self):
        for body in (
            "value:Destroy()",
            "value.Parent = nil",
            "value.Humanoid.Health = 0",
            "player.leaderstats.Coins.Value += value",
            "player.leaderstats.Coins.Value = value",
            "coins.Value = coins.Value + value * 2",
            "coins.Value -= -value",
        ):
            self.check(body, ["RA501"])

    def test_checked_or_harmless(self):
        for body in (
            "if typeof(value) ~= 'number' then return end coins.Value += value",
            "if value.Parent == player.Character then value:Destroy() end",
            "if not isValid(value) then return end value:Destroy()",
            "local item = items[value] if item then item:Destroy() end",
            "assert(value) coins.Value += value",
            "value = clean(value) coins.Value += value",
            "print(player.Name)",
            "settings[player] = value",
            "player:Destroy()",
        ):
            self.check(body, [])

    def test_functions_and_named_handlers(self):
        self.assertEqual(found("remote.OnServerInvoke = function(p, v) v:Destroy() end"), ["RA501"])
        self.assertEqual(found("function remote.OnServerInvoke(p, v) v:Destroy() end"), ["RA501"])
        named = "local function on(p, v) v:Destroy() end remote.OnServerEvent:Connect(on)"
        self.assertEqual(found(named), ["RA501"])
        self.assertEqual(found("remote.OnClientEvent:Connect(function(p, v) v:Destroy() end)"), [])

    def test_invoke_client(self):
        self.assertEqual(found("remote:InvokeClient(player, 1)"), ["RA306"])
        self.assertEqual(found("remote:FireClient(player) remote:InvokeServer()"), [])


class ApiTests(unittest.TestCase):
    def test_instance_parent_and_deprecated_classes(self):
        self.assertEqual(found('local p = Instance.new("Part", workspace) p.Anchored = true'), ["RA104"])
        self.assertEqual(found('Instance.new("Folder", workspace).Name = "Coins"'), ["RA104"])
        self.assertEqual(found('Instance.new("Part", workspace)'), [])
        self.assertEqual(found('local c = Instance.new("UICorner", frame) c.CornerRadius = radius'), [])
        self.assertEqual(found('Instance.new("Part", nil) Instance.new("Part")'), [])
        self.assertEqual(found('Instance.new("BodyGyro")'), ["RA309"])
        self.assertEqual(found('local kind = "BodyGyro" Instance.new(kind)'), ["RA309"])
        self.assertEqual(found('Instance.new(kind) Other.new("BodyGyro")'), [])
        self.assertEqual(found('local Instance = fake Instance.new("BodyGyro", parent)'), [])

    def test_deprecated_workspace_queries(self):
        for code in (
            "workspace:FindPartOnRay(ray)",
            "local Workspace = game.Workspace Workspace:FindPartOnRay(ray)",
            'game:GetService("Workspace"):FindPartsInRegion3(region)',
        ):
            with self.subTest(code=code):
                self.assertEqual(found("local ray, region = ... local hit = nil " + code), ["RA309"])
        self.assertEqual(found("helper:FindPartOnRay(ray) workspace:Raycast(a, b)"), [])


class ProjectRuleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def put(self, path, text):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def rules(self, **options):
        return [(f["rule"], f["path"]) for f in scan(self.root, **options)["findings"]]

    def cli(self, *args):
        self.out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return main(["scan", str(self.root), *map(str, args)])

    def test_server_storage_from_client(self):
        code = 'local s = game:GetService("ServerStorage")\nlocal a, b = s.Items, s.Other'
        self.put("Menu.client.luau", code)
        self.put("StarterGui/Menu/Page.luau", code)
        self.put("Main.server.luau", code)
        self.put("StarterGui/Hidden.server.luau", code)
        self.put("Shared.luau", code)
        self.put("ReplicatedStorage/Tool.luau", code)
        self.assertEqual(
            self.rules(), [("RA402", "Menu.client.luau"), ("RA402", "StarterGui/Menu/Page.luau")]
        )

    def test_server_storage_guards(self):
        self.put("a.client.luau", "if run:IsStudio() then print(game.ServerStorage.Test) end")
        self.put("b.client.luau", "print(game.ServerStorage.Name)")
        self.put("c.client.luau", 'local s = game:GetService("ServerStorage")')
        self.assertEqual(self.rules(), [])

    def test_rojo_mapping_decides_the_side(self):
        self.put("app/Page.luau", "return game.ServerStorage.Items")
        self.assertEqual(self.rules(), [])
        tree = {"tree": {"StarterPlayer": {"StarterPlayerScripts": {"$path": "app"}}}}
        project = self.put("default.project.json", json.dumps(tree))
        self.assertEqual(self.rules(project=project), [("RA402", "app/Page.luau")])

    def test_process_receipt(self):
        code = "local m = game:GetService('MarketplaceService')\nm.ProcessReceipt = grant"
        self.put("a.server.luau", code + "\nm.ProcessReceipt = other")
        self.put("b.server.luau", "other.ProcessReceipt = grant")
        self.assertEqual(self.rules(), [])
        self.put("b.server.luau", code)
        self.assertEqual([rule for rule, _ in self.rules()], ["RA308"] * 3)
        project = self.put("default.project.json", json.dumps({"tree": {"A": {"$path": "a.server.luau"}}}))
        self.assertEqual(self.rules(project=project), [])

    def test_duplicate_functions(self):
        body = "\n".join(f"    total += values.item{i} * weights.item{i}" for i in range(12))
        func = f"(values, weights)\n    local total = 0\n{body}\n    return total\nend\n"
        self.put("a.luau", "local function one" + func)
        self.put("b.luau", "-- moved\nlocal function two" + func.replace("    total", "\ttotal"))
        self.put("c.luau", "local function three" + func.replace("item3", "item4"))
        self.put("d.luau", "local function four" + func.replace("(values, weights)", "(weights, values)"))
        result = scan(self.root)
        [entry] = result["findings"]
        self.assertEqual((entry["rule"], entry["path"], entry["target"]), ("RA403", "b.luau", "a.luau"))
        self.assertIn("a.luau:1", render(result, "text"))

    def test_duplicate_parent_reported_once(self):
        lines = "\n".join(f"        print(values.item{i}, other.item{i}, {i})" for i in range(12))
        code = f"return function()\n    return function()\n{lines}\n    end\nend\n"
        self.put("a.luau", code)
        self.put("b.luau", code)
        self.assertEqual(len(self.rules()), 1)

    def test_automatic_inputs(self):
        self.put("app/Page.luau", "wait()\nreturn game.ServerStorage.Items")
        self.put("game.project.json", json.dumps({"tree": {"StarterGui": {"$path": "app"}}}))
        self.put("roaudit.toml", '[rules]\nRA301 = "off"')
        self.assertEqual(self.cli("--fail-on", "error", "--suggestions"), 1)
        self.assertIn("RA402", self.out.getvalue())
        self.assertNotIn("RA301", self.out.getvalue())
        self.assertIn("roaudit.toml", self.err.getvalue())
        self.assertIn("game.project.json", self.err.getvalue())
        self.assertEqual(self.cli("--no-config", "--no-project", "--fail-on", "error", "--suggestions"), 0)
        self.assertIn("RA301", self.out.getvalue())
        self.assertEqual(self.err.getvalue(), "")
        self.put("other.project.json", "{}")
        self.assertEqual(self.cli("--fail-on", "error"), 0)  # Two candidates: do not guess.
        with self.assertRaises(SystemExit):
            self.cli("--no-config", "--config", self.root / "roaudit.toml")

    def test_unusable_automatic_project_does_not_block(self):
        self.put("a.luau", "return 1")
        for text in ("{broken", '{"tree": {"$path": "../other"}}', "[]"):
            project = self.put("default.project.json", text)
            self.assertEqual(self.cli(), 0)
            self.assertIn("Ignoring default.project.json", self.err.getvalue())
            self.assertEqual(self.cli("--project", project), 2)
        self.put("roaudit.toml", "typo = 1")
        self.assertEqual(self.cli(), 2)

    def test_github_annotations(self):
        self.put("game/50%,a.luau", "wait()")
        self.put("game/bad.luau", "local =")
        data = scan(self.root)
        output = render(data, "github", prefix="sub/")
        self.assertIn("::notice file=sub/game/50%25%2Ca.luau,line=1,col=1,title=RA301 ", output)
        self.assertIn("::error file=sub/game/bad.luau,line=1", output)
        self.assertEqual(json.loads(render(data, "sarif", prefix="sub/"))["runs"][0]["results"][0]
                         ["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                         "sub/game/50%25%2Ca.luau")  # fmt: skip
        previous = Path.cwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.root)
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["scan", "game", "--format", "github"]), 2)
        self.assertIn("file=game/bad.luau", out.getvalue())
        os.chdir(previous)

    def test_project_rules_stay_unverified_when_files_are_missing(self):
        code = "local m = game:GetService('MarketplaceService')\nm.ProcessReceipt = grant"
        self.put("a.server.luau", code)
        other = self.put("b.server.luau", code)
        baseline = self.put("before.json", render(scan(self.root), "json"))
        other.unlink()
        result = scan(self.root, baseline=baseline)
        self.assertEqual((len(result["resolved"]), len(result["unverified"])), (0, 2))
