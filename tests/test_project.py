"""Read-only scans, resolver, comparisons and privacy regressions."""

import contextlib
import io
import json
import random
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from roaudit.cli import main
from roaudit.engine import MAX_BYTES, scan
from roaudit.exports import render
from roaudit.graph import cyclic_edges
from roaudit.syntax import LuauSyntaxError, parse


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def put(self, path, text):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def cli(self, *args):
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
            return main(["scan", str(self.root), *map(str, args)])

    def test_graph_cycle_and_repair(self):
        self.put("A.lua", "local lib = script.Parent\nreturn require(lib.B)")
        self.put("B.luau", "return require('./A')")
        self.put("C.lua", "require(script.Parent.B)")
        result = scan(self.root)
        self.assertEqual(len(result["edges"]), 3)
        self.assertEqual([(v["rule"], v["line"]) for v in result["findings"]], [("RA401", 2), ("RA401", 1)])
        self.put("B.luau", "return {}")
        self.assertEqual(scan(self.root)["findings"], [])

    def test_self_and_nested_children(self):
        self.put("main/init.luau", "return require('@self/Sub')")
        self.put("main/Sub.lua", "return require(script.Parent)")
        self.put("alone.lua", "return require(script)")
        self.assertEqual(len(scan(self.root)["findings"]), 3)

    def test_exclude_lazy_control_flow_and_type_only(self):
        self.put(
            "A.lua",
            "type T = typeof(require(script))\n"
            "if ok then require(script) end\n"
            "return function() return require(script) end",
        )
        self.put("B.lua", "local b = ok and require(script)\nwhile ok do require(script) end")
        result = scan(self.root)
        self.assertEqual(len(result["edges"]), 4)
        self.assertFalse(any(edge["eager"] for edge in result["edges"]))
        self.assertFalse(result["findings"])

    def test_ambiguous_dynamic_and_shadowed(self):
        self.put("a.lua", "return {}")
        self.put("a.luau", "return {}")
        self.put("b.server.lua", "return {}")
        self.put("c.lua", "require('./a') require('./b') require(user) local require = f require(script)")
        self.put("d.lua", "local lib = script.Parent lib = {} require(lib.c)")
        result = scan(self.root)
        self.assertFalse(result["edges"])
        self.assertEqual(result["unresolved"], 4)

    def test_project_mappings(self):
        self.put(
            "src/a.lua",
            'local rs = game:GetService("ReplicatedStorage")\nreturn require(rs:WaitForChild("Helper"))',
        )
        self.put("lib/b.lua", 'return require("@game/ReplicatedStorage/a")')
        self.assertEqual(scan(self.root)["unresolved"], 2)
        project = self.put(
            "default.project.json",
            json.dumps({"tree": {"ReplicatedStorage": {"$path": "src", "Helper": {"$path": "lib/b.lua"}}}}),
        )
        result = scan(self.root, project=project)
        self.assertEqual(len(result["findings"]), 2)
        self.assertEqual(result["unresolved"], 0)

    def test_project_rejects_escape(self):
        for value in ("../outside", "/absolute", "C:\\outside", [], None):
            project = self.put("p.json", json.dumps({"tree": {"$path": value}}))
            self.assertEqual(self.cli("--project", project), 2)

    def test_iterative_graph(self):
        edges = [dict(source=i, target=i + 1, eager=True) for i in range(3000)]
        self.assertFalse(list(cyclic_edges(edges)))
        edges.append(dict(source=2999, target=0, eager=True))
        self.assertEqual(len(list(cyclic_edges(edges))), 3000)

    def test_components_agree_with_reachability(self):
        rng = random.Random(42)
        for size in range(1, 17):
            edges = [
                dict(source=i, target=j, eager=rng.random() > 0.3)
                for i in range(size)
                for j in range(size)
                if rng.random() < 0.3
            ]
            pairs = {(e["source"], e["target"]) for e in edges if e["eager"]}
            reach = set(pairs)
            for k in range(size):
                reach |= {(i, j) for i, m in reach for n, j in reach if m == n == k}
            expected = {(i, j) for i, j in pairs if (j, i) in reach}
            self.assertEqual(expected, {(e["source"], e["target"]) for e in cyclic_edges(edges)})

    def test_custom_environment(self):
        self.put("a.lua", "setfenv(1, env) wait() spawn(f) delay(1, f)")
        self.assertFalse(scan(self.root)["findings"])

    def test_protected_timeout_and_shadowing(self):
        self.put("a.lua", 'pcall(function() obj:WaitForChild("X", 1):Destroy() end)')
        self.put("b.lua", 'local pcall=f pcall(function() obj:WaitForChild("X", 1):Destroy() end)')
        result = scan(self.root)
        self.assertEqual([f["path"] for f in result["findings"]], ["b.lua"])

    def test_comparison_duplicates_and_line_movement(self):
        self.put("x.lua", "wait()\nwait()\nspawn(f)")
        baseline = self.put("before.json", render(scan(self.root), "json"))
        self.put("x.lua", "-- comment\n\nwait()\nwait()\nwait()\n")
        result = scan(self.root, baseline=baseline)
        self.assertEqual([f["status"] for f in result["findings"]], ["unchanged", "unchanged", "new"])
        self.assertEqual(len(result["resolved"]), 1)
        self.assertEqual(len(json.loads(render(result, "sarif", True))["runs"][0]["results"]), 1)
        self.assertEqual(self.cli("--baseline", baseline, "--fail-on", "warning"), 1)
        self.put("x.lua", "wait()")
        self.assertEqual(self.cli("--baseline", baseline, "--fail-on", "info"), 0)

    def test_incomplete_files_not_resolved(self):
        self.put("x.lua", "wait()")
        self.put("z.lua", "spawn(f)")
        baseline = self.put("before.json", render(scan(self.root), "json"))
        self.put("x.lua", "local =")
        config = self.put("audit.toml", 'ignore=["z.lua"]')
        result = scan(self.root, config=config, baseline=baseline)
        self.assertEqual(len(result["unverified"]), 2)
        self.assertEqual(result["resolved"], [])
        self.assertEqual(self.cli("--baseline", baseline, "--fail-on", "info"), 2)

    def test_malformed_baseline_rejected(self):
        self.put("x.lua", "require(script)")
        good = scan(self.root)
        for value in (
            None,
            {},
            {"files": [None]},
            {"files": [{}]},
            {"findings": [None]},
            {"errors": [{}]},
            {"findings": [{"rule": []}]},
            {"files": "broken"},
        ):
            baseline = self.put("bad.json", json.dumps({**good, **value} if value else value))
            self.assertEqual(self.cli("--baseline", baseline), 2)

    def test_rule_settings_and_exclusions(self):
        self.put("Packages/a.luau", "wait()")
        self.put("vendor/b.luau", "delay(0, f)")
        self.put("src/main.lua", "local function f() if x then return 1 end end\nwait()")
        cfg = self.put(
            "settings.toml", 'ignore=["vendor/*"]\nmax_complexity=1\n[rules]\nRA301="off"\nRA302="error"'
        )
        result = scan(self.root, config=cfg)
        self.assertEqual(len(result["files"]), 1)
        self.assertEqual(result["findings"][0]["rule"], "RA302")
        self.assertEqual(self.cli("--config", cfg, "--fail-on", "error"), 1)
        self.assertEqual(
            len(scan(self.root, config=self.put("s.toml", "include_packages=true"))["files"]), 3
        )

    def test_reject_invalid_configuration(self):
        for text in ('[rules]\nX="off"', 'ignore="foo"', "max_complexity=true", "ignroe=[]", "rules=[]"):
            self.assertEqual(self.cli("--config", self.put("x.toml", text)), 2)

    def test_suppression_enforced_and_redacted(self):
        self.put("x.lua", "-- roaudit-ignore-next-line RA301 -- private-reason\nwait()\nwait()")
        report = scan(self.root)
        self.assertEqual(report["suppressed"], 1)
        self.assertEqual(len(report["findings"]), 1)
        self.assertNotIn("private-reason", render(report, "json"))
        self.put("x.lua", "-- roaudit-ignore-next-line RA301\nwait()")
        self.assertEqual(self.cli(), 2)

    def test_no_source_or_absolute_path_in_exports(self):
        self.put("valid.luau", 'wait("SECRET_MARKER")')
        self.put("broken.lua", 'local "SECRET_MARKER"')
        data = scan(self.root)
        self.assertEqual(len(data["errors"]), 1)
        for fmt in ("json", "html", "markdown", "text", "sarif"):
            output = render(data, fmt)
            self.assertNotIn("SECRET_MARKER", output)
            self.assertNotIn(self.root.name, output)
            self.assertNotIn("{{payload}}", output)
            self.assertEqual(output, render(scan(self.root), fmt))

    def test_html_safe_data_block_and_markdown(self):
        self.put("input.lua", "wait()")
        data = scan(self.root)
        data["findings"][0]["path"] = "</script><img src=x>"
        self.assertNotIn("<img", render(data, "html"))
        self.assertNotIn("<img", render(data, "markdown"))
        self.assertIn("script-src 'sha256-", render(data, "html"))

    def test_no_scan_side_effects(self):
        source = self.put("input.lua", 'error("never executed")\nwait()')
        before = source.read_bytes(), source.stat().st_mtime_ns
        with patch.object(socket, "socket", side_effect=AssertionError):
            self.assertEqual(self.cli("--fail-on", "warning"), 1)
        self.assertEqual(list(self.root.iterdir()), [source])
        self.assertEqual(before, (source.read_bytes(), source.stat().st_mtime_ns))

    def test_output_guard_and_atomic_replace(self):
        source = self.put("input.lua", "wait()")
        dest = self.root / "output.json"
        self.assertEqual(self.cli("--json", source, "--force"), 2)
        self.assertEqual(source.read_text(), "wait()")
        self.assertEqual(self.cli("--json", dest), 0)
        self.assertEqual(self.cli("--json", dest), 2)
        self.assertEqual(self.cli("--json", dest, "--force"), 0)
        self.assertEqual(self.cli("--json", dest, "--force", "--baseline", dest), 2)
        self.assertEqual(self.cli("--json", self.root / "game.project.json", "--force"), 2)
        self.assertEqual(
            self.cli("--sarif", self.root / "out.sarif.json", "--json", self.root / "out.sarif.json"), 2
        )
        self.assertEqual(self.cli("--fail-on", "error"), 0)

    def test_write_failure_preserves_existing_file(self):
        self.put("input.lua", "wait()")
        dest = self.root / "output.json"
        self.assertEqual(self.cli("--json", dest), 0)
        original = dest.read_bytes()
        with patch("roaudit.cli.os.replace", side_effect=OSError):
            self.assertEqual(self.cli("--json", dest, "--force"), 2)
        self.assertEqual(original, dest.read_bytes())
        self.assertFalse(list(self.root.glob(".roaudit-*")))

    def test_invalid_unicode_oversize_and_deep_nesting(self):
        self.put("x.lua", "").write_bytes(b"\\xff".decode("unicode_escape").encode("latin1"))
        self.put("y.lua", " " * (MAX_BYTES + 1))
        self.put("z.lua", "return " + "(" * 3000 + "true" + ")" * 3000)
        self.put("ok.lua", "\ufeffwait()")
        self.assertEqual(len(scan(self.root)["errors"]), 3)
        self.assertEqual(self.cli(), 2)

    def test_empty_target(self):
        self.assertEqual(self.cli(), 2)

    def test_force_refuses_unrelated_files(self):
        for fmt, name in (("json", "package.json"), ("markdown", "README.md"), ("html", "index.html")):
            target = self.put(name, "{}")
            self.assertEqual(self.cli("--" + fmt, target, "--force"), 2)
            self.assertEqual(target.read_text(), "{}")

    def test_context_for_cycles_and_complexity(self):
        self.put("a.lua", "require(script) local function f() if ready then return true end end")
        data = scan(self.root, config=self.put("config.toml", "max_complexity = 1"))
        self.assertEqual(data["findings"][0]["target"], "a.lua")
        self.assertEqual(data["findings"][1]["score"], 2)
        self.assertIn("score 2, limit 1", render(data, "text"))

    def test_all_export_destinations_can_be_refreshed(self):
        self.put("a.lua", "wait()")
        for fmt, ext in (
            ("json", "json"),
            ("markdown", "md"),
            ("html", "html"),
            ("text", "txt"),
            ("sarif", "sarif"),
        ):
            target = self.root / ("report." + ext)
            self.assertEqual(self.cli("--" + fmt, target), 0)
            self.assertEqual(self.cli("--" + fmt, target, "--force"), 0)

    def test_long_unterminated_string(self):
        with self.assertRaises(LuauSyntaxError):
            parse('local a = "' + "\\z " * 30000)

    def test_interpolated_decisions(self):
        text = "return function() return " + chr(96) + "{x or y} {if a then b else c}" + chr(96) + " end"
        self.put("a.lua", text)
        self.assertEqual(scan(self.root)["files"][0]["complexities"], [3])

    def test_original_fixture(self):
        root = Path(__file__).resolve().parents[1] / "examples/Harbor"
        result = scan(root, project=root / "default.project.json")
        self.assertEqual((len(result["files"]), len(result["findings"]), len(result["edges"])), (10, 16, 3))
        self.assertFalse(result["errors"])
        self.assertEqual(result["unresolved"], 0)
