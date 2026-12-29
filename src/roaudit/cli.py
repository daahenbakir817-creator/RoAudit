"""RoAudit command line. Only explicit report destinations can be written."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from . import __version__
from .engine import CATALOG, LEVELS, linked, scan
from .exports import render, summary

EXTENSIONS = {
    "html": (".html", ".htm"),
    "json": (".json",),
    "markdown": (".md",),
    "sarif": (".sarif", ".sarif.json"),
    "text": (".txt",),
}


def parser():
    cli = argparse.ArgumentParser(prog="roaudit", description="Offline project review for Roblox and Luau.")
    cli.add_argument("-V", "--version", action="version", version=f"RoAudit {__version__}")
    commands = cli.add_subparsers(dest="command", required=True)
    rules = commands.add_parser("rules", help="list checks or explain a single rule")
    rules.add_argument("id", nargs="?", choices=sorted(CATALOG))
    window = commands.add_parser("app", help="open RoAudit in your browser and drop files on it")
    window.add_argument("path", nargs="?", type=Path, help="scan this file or folder right away")
    window.add_argument("--no-browser", action="store_true", help="only print the address")
    check = commands.add_parser(
        "scan", help="inspect a project folder, a Luau file, or a place or model file"
    )
    check.add_argument("path", nargs="?", default=".", type=Path)
    check.add_argument(
        "--config", type=Path, help="TOML settings file (default: roaudit.toml in the scan root)"
    )
    check.add_argument(
        "--project",
        type=Path,
        help="Rojo project in the scan root (default: default.project.json, or the only *.project.json)",
    )
    check.add_argument("--no-config", action="store_true", help="do not look for roaudit.toml")
    check.add_argument("--no-project", action="store_true", help="do not look for a Rojo project")
    check.add_argument("--baseline", type=Path, help="compare against a previous complete JSON report")
    check.add_argument(
        "--new-only", action="store_true", help="limit text, Markdown and SARIF to new findings"
    )
    check.add_argument(
        "--fail-on",
        choices=(*LEVELS, "never"),
        default="never",
        help="exit 1 at or above this severity (new findings only with --baseline)",
    )
    check.add_argument(
        "--format", choices=(*EXTENSIONS, "github"), default="text", help="standard output format"
    )
    for fmt in EXTENSIONS:
        check.add_argument(
            "--" + fmt, type=Path, metavar="FILE", help=f"save {fmt} alongside other reports"
        )
    check.add_argument(
        "--force", action="store_true", help="replace existing report files at explicit destinations"
    )
    check.add_argument(
        "--suggestions", action="store_true", help="also list suggestions in text and GitHub output"
    )
    check.add_argument(
        "--include-code", action="store_true", help="put the lines around each finding in the HTML report"
    )
    check.add_argument("--quiet", action="store_true", help="only print problems to stderr")
    return cli


def previous_report(path, fmt):
    if fmt in ("json", "sarif"):
        if path.stat().st_size > 64 * 1024 * 1024:
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if fmt == "json":
                return data["schema"] == 1 and all(
                    k in data for k in ("files", "rules", "findings", "version")
                )
            return data["runs"][0]["tool"]["driver"]["name"] == "RoAudit"
        except (ValueError, KeyError, TypeError, IndexError):
            return False
    with path.open("rb") as stream:
        header = stream.read(1024).replace(b"\r\n", b"\n")
    if fmt == "html":
        return b"<title>Project report \xc2\xb7 RoAudit</title>" in header
    return re.match(
        rb"(# )?RoAudit\n\n\d+/\d+ files \xc2\xb7 \d+ lines? \xc2\xb7 \d+ problems?", header
    ) is not None and header.startswith(b"# ") == (fmt == "markdown")


def destinations(args):
    targets = {}
    reserved = {p.resolve() for p in (args.baseline, args.config, args.project) if p}
    reserved |= {p.resolve() for p in (args.path / "roaudit.toml", args.path / "default.project.json")}
    for fmt, extensions in EXTENSIONS.items():
        path = getattr(args, fmt)
        if path is None:
            continue
        if not path.name.lower().endswith(extensions) or path.name.lower().endswith(".project.json"):
            raise ValueError(f"use {extensions[0]} for {fmt} output and avoid project files")
        if not path.parent.is_dir() or path.is_symlink() or path.resolve() in reserved:
            raise ValueError("use distinct outputs in existing folders, separate from inputs")
        if path.exists() and (not args.force or not path.is_file() or linked(path)):
            raise ValueError(
                f"{fmt} destination exists or is unsafe (use --force only for replaceable reports)"
            )
        if path.exists() and not previous_report(path, fmt):
            raise ValueError(f"{fmt} destination is not a recognized RoAudit report")
        targets[fmt] = path
        reserved.add(path.resolve())
    return targets


def write_report(path, text, force):
    """Publish a complete file. Never truncate a destination in place."""
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".roaudit-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        if os.name != "nt":
            mask = os.umask(0)
            os.umask(mask)
            os.chmod(temp, 0o666 & ~mask)  # mkstemp makes private files.
        if force:
            os.replace(temp, path)
        elif os.name == "nt":
            os.rename(temp, path)
        else:
            try:
                os.link(temp, path)  # Fails if another process created the file meanwhile.
            except FileExistsError:
                raise
            except OSError:  # Not every file system supports hard links.
                if path.exists():
                    raise
                os.rename(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def root_prefix(path):
    """Path from the working directory to the scan root, so CI can find the files."""
    base = path.parent if path.is_file() else path
    try:
        relative = base.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return ""
    return "" if relative == "." else relative + "/"


def explain(code):
    if not code:
        for key, rule in CATALOG.items():
            print(f"{key}  {rule['severity']:7} {rule['confidence']:6}  {rule['name']}")
        return
    rule = CATALOG[code]
    print(f"{code}  {rule['name']}  ({rule['severity']}, {rule['confidence']} confidence)")
    for field in ("description", "explanation", "fix", "limitation"):
        print(rule[field])
    print(f"\nBefore\n{rule['before']}\n\nExample revision\n{rule['after']}")


def open_app(args):
    from .app import launch

    app = launch(args.path, not args.no_browser)
    if sys.stdout is not None:  # There is no console under pythonw.
        print(f"RoAudit is open at {app.url}\nClose the page or press Ctrl+C to stop.", flush=True)
    try:
        app.run()
    except KeyboardInterrupt:
        app.stop()
    return 0


def main(argv=None):
    if os.name == "nt" and argv is None:
        # Windows pipes can default to a legacy code page, including in frozen builds.
        for stream in (sys.stdout, sys.stderr):
            if stream is not None and hasattr(stream, "reconfigure") and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    cli = parser()
    args = cli.parse_args(argv)
    if args.command == "rules":
        explain(args.id)
        return 0
    if args.command == "app":
        return open_app(args)
    if args.new_only and not args.baseline:
        cli.error("--new-only needs --baseline")
    if (args.no_config and args.config) or (args.no_project and args.project):
        cli.error("a --no option cannot be combined with an explicit file")
    try:
        outputs = destinations(args)
        notes, excerpts = [], {} if args.include_code else None
        # False means "none", None means "look for one".
        result = scan(
            args.path,
            config=False if args.no_config else args.config,
            project=False if args.no_project else args.project,
            baseline=args.baseline,
            discover_files=True,
            notes=notes,
            excerpts=excerpts,
        )
        prefix = root_prefix(args.path)
        if not args.quiet:
            for note in notes:
                print(f"roaudit: {note}", file=sys.stderr)
        for fmt, dest in outputs.items():
            write_report(
                dest,
                render(result, fmt, args.new_only, prefix, fmt != "text" or args.suggestions, excerpts),
                args.force,
            )
        if not args.quiet:
            if outputs and args.format == "text":
                print(summary(result))
            else:
                print(
                    render(
                        result,
                        args.format,
                        args.new_only,
                        prefix,
                        args.suggestions or args.format == "markdown",
                    ),
                    end="",
                )
        if result["errors"]:
            for error in result["errors"]:
                print(
                    f"{error['path']!r}:{error['line']}:{error['column']} {error['message']}",
                    file=sys.stderr,
                )
            return 2
        if args.fail_on != "never":
            for entry in result["findings"]:
                if (
                    entry["status"] != "unchanged"
                    and LEVELS[result["rules"][entry["rule"]]["severity"]] >= LEVELS[args.fail_on]
                ):
                    return 1
        return 0
    except (OSError, UnicodeError, RecursionError):
        print("roaudit: check file permissions, paths, encoding and nesting depth", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"roaudit: {exc}", file=sys.stderr)
        return 2
