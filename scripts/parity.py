"""Check that the Studio plugin finds exactly what the command line finds.

python scripts/parity.py --luau PATH_TO_LUAU [FOLDER ...]

Runs the plugin's engine in the official Luau command line on the example project, every snippet
parsed by the unit tests and any extra folders. Compares rule, script, line and target.
"""

import argparse
import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from roaudit import graph, roblox, syntax
from roaudit.engine import scan

RUNNER = """
local Engine = require("./Engine")
local Catalog = require("./Catalog")
local items = require("./items")
local report = Engine.scan(items, Catalog.rules, { mergeCopies = false })
for _, f in report.findings do
	print("F", f.rule, f.item.key, f.line, if f.target then f.target.key else "", f.targetLine or "", f.score or "", f.subject or "")
end
for _, e in report.errors do
	print("E", e.item.key, e.line)
end
local lines = 0
for _, f in report.files do lines += f.lines end
print("S", #report.files, lines, report.links, report.unresolved, report.suppressed)
"""


def literal(text):
    data = text.encode("utf-8", "surrogatepass")
    return (
        '"' + "".join(chr(c) if 32 <= c < 127 and c not in (34, 92) else f"\\{c:03d}" for c in data) + '"'
    )


def expected(root):
    report = scan(root)
    rows = Counter()
    for f in report["findings"]:
        rows["F", f["rule"], f["path"], str(f["line"]), f.get("target", ""), str(f.get("target_line", "")),
             str(f.get("score", "")), f.get("subject", "")] += 1  # fmt: skip
    for error in report["errors"]:
        rows["E", error["path"], str(error["line"])] += 1
    lines = sum(file["lines"] for file in report["files"] if file["parsed"])
    totals = len(report["files"]), lines, len(report["edges"]), report["unresolved"], report["suppressed"]
    rows[("S", *map(str, totals))] += 1
    return report, rows


def actual(luau, root, report):
    items = []
    for file in report["files"]:
        path = file["path"]
        source = (root / path).read_bytes().decode("utf-8-sig", "replace")
        side = "client" if roblox.is_client(path, graph.logical(path)) else ""
        stem = Path(path).stem
        is_module = not stem.endswith((".client", ".server", ".plugin"))
        if not side and not is_module:
            side = "server"
        names = ", ".join(literal(part) for part in graph.logical(path))
        items.append(
            f"{{key={literal(path)},names={{{names}}},side={literal(side)},isModule={str(is_module).lower()},source={literal(source)}}},"
        )
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        for module in Path("plugin/src").glob("*.luau"):
            shutil.copy(module, temp)
        (temp / "items.luau").write_text("return {\n" + "\n".join(items) + "\n}\n", "utf-8")
        (temp / "run.luau").write_text(RUNNER, "utf-8")
        done = subprocess.run(
            [luau, "-O2", "run.luau"], cwd=temp, capture_output=True, text=True, encoding="utf-8"
        )
    if done.returncode or done.stderr:
        sys.exit(f"{root}: {done.stderr or done.stdout}"[:3000])
    return Counter(tuple(line.split("\t")) for line in done.stdout.splitlines())


def test_snippets(folder):
    """Run the unit tests once and keep every piece of Luau they parse."""
    found = {}
    original = syntax.parse

    def recording(source):
        if len(source) < 20_000:
            found[source] = None
        return original(source)

    syntax.parse = recording
    sys.path.insert(0, "tests")
    suite = unittest.defaultTestLoader.loadTestsFromNames(["test_rules", "test_roblox", "test_regressions", "test_hazards"])
    with contextlib.redirect_stdout(io.StringIO()):
        unittest.TextTestRunner(stream=io.StringIO()).run(suite)
    syntax.parse = original
    for number, source in enumerate(found):
        # Client scripts also cover the rule for server-only containers.
        name = f"case{number}.client.luau" if number % 2 else f"case{number}.server.luau"
        (folder / name).write_bytes(source.encode("utf-8", "replace"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--luau", required=True)
    cli.add_argument("folders", nargs="*", type=Path)
    args = cli.parse_args()
    luau, failed = str(Path(args.luau).resolve()), False
    snippets = tempfile.TemporaryDirectory(prefix="snippets-")
    test_snippets(Path(snippets.name))
    for folder in [Path("examples/Harbor"), Path(snippets.name), *args.folders]:
        report, wanted = expected(folder)
        got = actual(luau, folder, report)
        missing, extra = wanted - got, got - wanted
        print(
            f"{folder.name}: {len(report['findings'])} findings, {len(missing)} missing, {len(extra)} extra"
        )
        for sign, rows in (("-", missing), ("+", extra)):
            for row in list(rows)[:12]:
                print("  ", sign, *row)
        failed |= bool(missing or extra)
    sys.exit(failed)
