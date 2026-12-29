"""Regenerate release examples, including a real two-revision comparison."""

import argparse
import shutil
import tempfile
from pathlib import Path

from roaudit.engine import scan
from roaudit.exports import render


def examples():
    source = Path("examples/Harbor")
    current = scan(source, project=source / "default.project.json")
    assert not current["errors"] and len(current["findings"]) == 18
    for fmt, ext in (("html", "html"), ("json", "json"), ("sarif", "sarif"), ("markdown", "md")):
        yield "report." + ext, render(current, fmt)
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        before = temp / "before.json"
        before.write_text(render(current, "json"), "utf-8")
        revised = temp / "Harbor"
        shutil.copytree(source, revised)
        board = revised / "client/Board.client.lua"
        board.write_text(board.read_text("utf-8").replace("wait(0.5)", "task.wait(0.5)"), "utf-8")
        (revised / "server/Welcome.server.lua").write_text(
            'delay(2, function() print("Welcome") end)\n', "utf-8"
        )
        result = scan(revised, project=revised / "default.project.json", baseline=before)
        assert not result["errors"] and len(result["resolved"]) == 1
        assert sum(f["status"] == "new" for f in result["findings"]) == 1
        yield "comparison.html", render(result, "html")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    folder = Path("docs/example")
    if not args.check:
        folder.mkdir(parents=True, exist_ok=True)
    for name, content in examples():
        target = folder / name
        if args.check:
            if target.read_text("utf-8") != content:
                raise SystemExit(f"Out of date: {name}")
        else:
            target.write_text(content, encoding="utf-8", newline="\n")
        print(name)
