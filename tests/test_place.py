"""Place and model files: reading, hierarchy, damage and analysis. All content is synthetic."""

import contextlib
import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

from roaudit import place, zstd
from roaudit.cli import main
from roaudit.engine import scan, scan_files
from roaudit.exports import render

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import placefile as pf  # noqa: E402

TREE = [
    ("Workspace", "Workspace", {}, [
        ("Model", "My Door", {}, [pf.script("Open", "wait()\n-- é ]]> <tag> &amp;")]),
        ("Folder", "a/b:c", {}, [pf.script("..", "return 1", "ModuleScript")]),
    ]),
    ("ServerScriptService", "Renamed service", {}, [
        pf.script("Main", "require(script.Shared)\nrequire(game.ReplicatedStorage.Data)", children=[
            pf.script("Shared", "return {}", "ModuleScript"),
        ]),
        pf.script("Main", "print(2)"),
        pf.script("Page", "game.ServerStorage.Items:Destroy()", RunContext=2),
        pf.script("odd.client", "return 1", "ModuleScript"),
    ]),
    ("ReplicatedStorage", "ReplicatedStorage", {}, [pf.script("Data", "return 1", "ModuleScript")]),
    ("StarterPlayer", "StarterPlayer", {}, [
        ("StarterPlayerScripts", "StarterPlayerScripts", {}, [
            pf.script("Menu", "local s = game:GetService('ServerStorage')\nprint(s.Items)", "LocalScript"),
        ]),
    ]),
]  # fmt: skip
PATHS = {
    "Workspace/My Door/Open.server.luau",
    "Workspace/a%2Fb%3Ac/%2E%2E.luau",
    "ServerScriptService/Main.server.luau",
    "ServerScriptService/Main/Shared.luau",
    "ServerScriptService/Main~2.server.luau",
    "ServerScriptService/Page.client.luau",
    "ServerScriptService/odd%2Eclient.luau",
    "ReplicatedStorage/Data.luau",
    "StarterPlayer/StarterPlayerScripts/Menu.client.luau",
}


class PlaceFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def put(self, name, data):
        path = self.root / name
        path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
        return path

    def variants(self, tree):
        yield "rbxlx", pf.to_xml(tree).encode("utf-8")
        for compression in ("none", "lz4", "zstd"):
            yield "rbxl", pf.to_binary(tree, compression)

    def test_every_format_gives_the_same_scripts(self):
        for suffix, data in self.variants(TREE):
            with self.subTest(suffix=suffix, size=len(data)):
                scripts = place.read(self.put("game." + suffix, data))
                self.assertEqual({s.path for s in scripts}, PATHS)
                by_path = {s.path: s for s in scripts}
                door = by_path["Workspace/My Door/Open.server.luau"]
                self.assertEqual(door.source, "wait()\n-- é ]]> <tag> &amp;")
                self.assertEqual(door.names, ("Workspace", "My Door", "Open"))
                self.assertEqual(
                    by_path["ServerScriptService/Main/Shared.luau"].names[0], "ServerScriptService"
                )

    def test_analysis_uses_the_instance_tree(self):
        reports = []
        for suffix, data in self.variants(TREE):
            path = self.put("game." + suffix, data)
            before = path.read_bytes()
            result = scan(path)
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["container"], path.name)
            self.assertEqual(path.read_bytes(), before)
            links = {(e["source"], e["target"]) for e in result["edges"]}
            main_script = "ServerScriptService/Main.server.luau"
            # Two scripts are called Main, so script.Shared could mean either. The absolute path is certain.
            self.assertEqual(links, {(main_script, "ReplicatedStorage/Data.luau")})
            self.assertEqual(result["unresolved"], 1)
            found = {(f["rule"], f["path"]) for f in result["findings"]}
            self.assertEqual(found, {
                ("RA301", "Workspace/My Door/Open.server.luau"),
                ("RA402", "ServerScriptService/Page.client.luau"),
                ("RA402", "StarterPlayer/StarterPlayerScripts/Menu.client.luau"),
            })  # fmt: skip
            instances = {f["path"]: f["instance"] for f in result["files"]}
            self.assertEqual(instances["Workspace/My Door/Open.server.luau"], 'Workspace["My Door"].Open')
            reports.append({**result, "container": ""})
        self.assertTrue(all(report == reports[0] for report in reports))

    def test_model_file_has_no_services(self):
        tree = [("Folder", "Kit", {}, [
            pf.script("Main", "require(script.Parent.Util)\nrequire(game.ReplicatedStorage.Data)"),
            pf.script("Util", "return 1", "ModuleScript"),
        ])]  # fmt: skip
        for name, data in (("kit.rbxmx", pf.to_xml(tree)), ("kit.rbxm", pf.to_binary(tree))):
            result = scan(self.put(name, data))
            self.assertEqual([e["target"] for e in result["edges"]], ["Kit/Util.luau"])
            self.assertEqual(result["unresolved"], 1)

    def test_copies_are_reviewed_once(self):
        def coins(count):
            source = "script.Parent.Touched:Connect(print)\nwait()"
            return [("Workspace", "Workspace", {}, [
                ("Part", "Coin", {}, [pf.script("Collect", source)]) for _ in range(count)
            ])]  # fmt: skip

        result = scan(self.put("a.rbxlx", pf.to_xml(coins(5))))
        self.assertEqual([(f["rule"], f.get("subject")) for f in result["findings"]],
                         [("RA404", "5 copies"), ("RA301", None)])  # fmt: skip
        self.assertEqual(len(result["files"]), 5)
        result = scan(self.put("a.rbxlx", pf.to_xml(coins(2))))
        self.assertEqual([f["rule"] for f in result["findings"]], ["RA301"])

    def test_settings_apply_to_instance_paths(self):
        config = self.put("roaudit.toml", 'ignore = ["Workspace/*"]')
        path = self.put("game.rbxlx", pf.to_xml(TREE))
        paths = [f["path"] for f in scan(path, config=config)["files"]]
        self.assertFalse([p for p in paths if p.startswith("Workspace")])
        self.assertEqual(len(paths), 7)

    def test_baseline_between_formats(self):
        first = self.put("game.rbxlx", pf.to_xml(TREE))
        saved = self.put("before.json", render(scan(first), "json"))
        second = self.put("game.rbxl", pf.to_binary(TREE))
        statuses = {f["status"] for f in scan(second, baseline=saved)["findings"]}
        self.assertEqual(statuses, {"unchanged"})

    def test_damaged_files_give_a_clear_error(self):
        xml = pf.to_xml(TREE).encode("utf-8")
        binary = pf.to_binary(TREE, "lz4")
        cases = {
            "empty.rbxlx": b"",
            "text.rbxl": b"just some text",
            "cut.rbxlx": xml[: len(xml) // 2],
            "other.rbxlx": b"<html></html>",
            "bomb.rbxlx": b'<!DOCTYPE x [<!ENTITY a "aaaa">]><roblox>&a;</roblox>',
            "cut.rbxl": binary[: len(binary) // 2],
            "header.rbxl": b"<roblox!" + b"\0" * 40,
            "future.rbxl": binary[:14] + b"\x05\0" + binary[16:],
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(main(["scan", str(self.put(name, data))]), 2)
                self.assertRegex(err.getvalue(), r"^roaudit: (the|this|damaged) ")

    def test_random_damage_never_escapes(self):
        rng = random.Random(7)
        for original in (
            pf.to_xml(TREE).encode("utf-8"),
            pf.to_binary(TREE, "lz4"),
            pf.to_binary(TREE, "zstd"),
        ):
            for _ in range(150):
                data = bytearray(original)
                for _ in range(rng.randint(1, 6)):
                    data[rng.randrange(8, len(data))] = rng.randrange(256)
                with contextlib.suppress(place.PlaceError):
                    place.parse(bytes(data), ".rbxl")

    def test_loop_in_the_hierarchy(self):
        nodes = [place._Node("Script"), place._Node("Folder")]
        nodes[0].parent, nodes[1].parent = nodes[1], nodes[0]
        with self.assertRaises(place.PlaceError):
            place._finish(nodes[:1], False)

    def test_folder_without_sources_points_to_the_place_file(self):
        self.put("game.rbxlx", pf.to_xml(TREE))
        self.assertIn("game.rbxlx", scan(self.root)["errors"][0]["message"])

    def test_in_memory_files(self):
        result = scan_files({"game.rbxl": pf.to_binary(TREE)})
        self.assertEqual({f["path"] for f in result["files"]}, PATHS)
        tree = {"tree": {"StarterGui": {"$path": "app"}}}
        files = {
            "app/Page.luau": b"wait()\nreturn game.ServerStorage.Items",
            "default.project.json": json.dumps(tree).encode(),
            "roaudit.toml": b'[rules]\nRA301 = "off"',
            "node_modules/x.luau": b"wait()",
        }
        notes = []
        result = scan_files(files, notes)
        self.assertEqual([(f["rule"], f["path"]) for f in result["findings"]], [("RA402", "app/Page.luau")])
        self.assertEqual(len(notes), 2)

    def test_example_place_matches_the_example_folder(self):
        folder = ROOT / "examples/Harbor"
        self.assertEqual(
            (ROOT / "examples/Harbor.rbxlx").read_text("utf-8"), pf.to_xml(pf.from_rojo(folder))
        )
        self.assertEqual(
            (ROOT / "src/roaudit/assets/example.rbxlx").read_bytes(),
            (ROOT / "examples/Harbor.rbxlx").read_bytes(),
        )
        from_folder = scan(folder, project=folder / "default.project.json")
        from_place = scan(ROOT / "examples/Harbor.rbxlx")
        rules = [sorted((f["rule"], f["line"]) for f in r["findings"]) for r in (from_folder, from_place)]
        self.assertEqual(rules[0], rules[1])


class ZstdTests(unittest.TestCase):
    # Made with CPython's zstd at level 19 from ZstdTests.text().
    @staticmethod
    def text():
        rng = random.Random(3)
        words = ["local", "function", "Players", "end", "\n", "return", "connection", "=", "\t"]
        return " ".join(rng.choice(words) for _ in range(4000)).encode()

    def test_compressed_block(self):
        data = (Path(__file__).parent / "data/words.zst").read_bytes()
        self.assertEqual(zstd.decompress(data, 1 << 30), self.text())
        self.assertTrue(self.text().startswith(zstd.decompress(data, 10)[:10]))

    def test_damage_raises_value_error(self):
        data = (Path(__file__).parent / "data/words.zst").read_bytes()
        rng = random.Random(5)
        for _ in range(60):
            broken = bytearray(data)
            broken[rng.randrange(len(data))] ^= 1 << rng.randrange(8)
            with contextlib.suppress(ValueError):
                zstd.decompress(bytes(broken[: rng.randrange(5, len(data))]), 1 << 20)


if __name__ == "__main__":
    unittest.main()
