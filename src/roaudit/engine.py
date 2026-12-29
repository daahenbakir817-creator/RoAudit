"""Read-only project scanning, deterministic diagnostics and baseline accounting."""

from __future__ import annotations

import hashlib
import json
import re
import stat
import tomllib
from collections import Counter
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from . import __version__, graph, roblox, rules
from .syntax import LuauSyntaxError, parse
from .syntax import nodes as n

CATALOG = dict(sorted({**rules.RULES, **roblox.RULES, "RA401": graph.CYCLE}.items()))
DEFAULT_EXCLUDES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "node_modules",
    "__pycache__",
}
#: Folders filled by Wally and pesde. Scanned only with include_packages.
PACKAGE_FOLDERS = {
    "Packages",
    "DevPackages",
    "ServerPackages",
    "luau_packages",
    "lune_packages",
    "roblox_packages",
    "roblox_server_packages",
}
LEVELS = {"info": 1, "warning": 2, "error": 3}
MAX_BYTES = 2 * 1024 * 1024
SUPPRESS = re.compile(r"--\s*roaudit-ignore-next-line\s+(RA\d{3})\s+--\s*(\S.*)")


def settings(path=None):
    data = {}
    if path:
        if not path.is_file() or path.stat().st_size > 65536 or linked(path):
            raise ValueError("configuration must be a regular file up to 64 KiB")
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    if data.keys() - {"ignore", "max_complexity", "rules", "include_packages"}:
        raise ValueError("unknown configuration key")
    ignore = data.get("ignore", [])
    limit = data.get("max_complexity", 15)
    packages = data.get("include_packages", False)
    overrides = data.get("rules", {})
    if not isinstance(ignore, list) or not all(isinstance(s, str) and s for s in ignore):
        raise ValueError("ignore must be a list of non-empty patterns")
    if type(limit) is not int or limit < 1 or type(packages) is not bool:
        raise ValueError("expected a positive max_complexity and boolean include_packages")
    if not isinstance(overrides, dict) or any(
        key not in CATALOG or not isinstance(val, str) or val not in (*LEVELS, "off")
        for key, val in overrides.items()
    ):
        raise ValueError("invalid rule ID or severity in [rules]")
    return ignore, limit, packages, overrides


def discover_inputs(root):
    """Find the conventional settings and Rojo files in a scan root."""
    config = root / "roaudit.toml"
    project = root / "default.project.json"
    if not project.is_file():
        others = sorted(root.glob("*.project.json"))
        project = others[0] if len(others) == 1 else None
    return (config if config.is_file() else None), project


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()


def linked(path):
    meta = path.lstat()
    return stat.S_ISLNK(meta.st_mode) or bool(getattr(meta, "st_file_attributes", 0) & 0x400)


def discover(root, single, ignore, packages, errors):
    result = []
    excluded = DEFAULT_EXCLUDES if packages else DEFAULT_EXCLUDES | PACKAGE_FOLDERS
    pending = [root]
    while pending:
        parent = pending.pop()
        try:
            entries = [single] if single else sorted(parent.iterdir())
        except OSError:
            errors.append(problem(parent.relative_to(root).as_posix(), "Cannot list directory"))
            continue
        for path in entries:
            rel = path.relative_to(root).as_posix()
            try:
                if not single and (
                    path.name in excluded
                    or any(fnmatchcase(rel, pat) or fnmatchcase(rel + "/", pat) for pat in ignore)
                ):
                    continue
                if linked(path):
                    continue
                if path.is_dir():
                    pending.append(path)
                elif path.suffix in (".lua", ".luau") and path.is_file():
                    result.append(rel)
            except OSError:
                errors.append(problem(rel, "Cannot inspect file"))
    return sorted(result)


def problem(path, message, line=1, column=1):
    return dict(path=path, message=message, line=line, column=column)


def suppressions(chunk, path, errors):
    ignored = set()
    for offset, text in chunk.comments:
        if not re.match(r"--\s*roaudit-ignore", text):
            continue
        line, column = chunk.lines.locate(offset)
        match = SUPPRESS.fullmatch(text)
        if match and match[1] in CATALOG:
            ignored.add((path, line + 1, match[1]))
        else:
            errors.append(
                problem(path, "Expected -- roaudit-ignore-next-line RULE -- reason", line, column)
            )
    return ignored


def _scan_file(root, item, report, ignored, index, limit, emit, shared):
    path = item["path"]
    try:
        with (root / path).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            report["errors"].append(problem(path, "File exceeds 2 MiB limit"))
            return
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        item["lines"] = text.count("\n") + int(bool(text) and not text.endswith("\n"))
        chunk = parse(text)
    except LuauSyntaxError as exc:
        # The parser's raw error may contain a private token.
        report["errors"].append(problem(path, "Unsupported or malformed Luau", exc.line, exc.column))
        return
    except (UnicodeError, RecursionError, ValueError, OverflowError):
        report["errors"].append(problem(path, "Invalid UTF-8, literal or nesting depth"))
        return
    except OSError:
        report["errors"].append(problem(path, "Cannot read file"))
        return
    changed = rules.changed_globals(chunk)
    client = roblox.is_client(path, index.by_path.get(path))
    try:
        scores = {func: rules.complexity(func) for func in chunk.all(n.Function)}
        hits = [
            (code, node, {"score": scores[node]} if code == "RA302" else {})
            for code, node in rules.analyze(chunk, limit, scores=scores, changed=changed)
        ]
        hits += [
            (code, node, {"subject": subject} if subject else {})
            for code, node, subject in roblox.analyze(chunk, changed, client)
        ]
        receipts = roblox.receipts(chunk, changed)
    except RecursionError:
        # One extreme file must not stop the scan or hide its own coverage gap.
        report["errors"].append(problem(path, "Code is nested too deeply to analyze"))
        return
    item["parsed"] = True
    item["complexities"] = list(scores.values())
    ignored.update(suppressions(chunk, path, report["errors"]))
    for code, node, detail in hits:
        # Keep a bounded, one-way anchor independent of line numbers.
        anchor = text[node.offset : min(node.end, node.offset + 256)]
        emit(code, path, node.line, node.column, anchor, **detail)
    if not index.mapped or path in index.by_path:
        shared["receipts"].extend((path, node.line, node.column) for node in receipts)
    digests = dict(roblox.bodies(chunk))
    for func, key in digests.items():
        outer = {digests[p] for p in func.ancestors() if p in digests}
        shared["bodies"].append((key, path, func.line, func.column, outer))
    if "require" not in changed:
        for call in chunk.all(n.Call):
            fn = n.strip_parens(call.func)
            if not isinstance(fn, n.Name) or fn.binding or fn.name != "require":
                continue
            target = index.target(path, call.args[0], changed) if len(call.args) == 1 else None
            if target:
                report["edges"].append(
                    dict(
                        source=path,
                        target=target,
                        line=call.line,
                        column=call.column,
                        eager=graph.eager(call),
                    )
                )
            else:
                report["unresolved"] += 1


def _duplicates(entries, emit):
    copies = Counter(key for key, *_ in entries)
    first = {}
    for key, path, line, column, outer in entries:
        if copies[key] < 2:
            continue
        if any(copies[parent] > 1 for parent in outer):
            first.setdefault(key, (path, line))  # The enclosing copy is reported instead.
        elif key in first:
            target, target_line = first[key]
            emit("RA403", path, line, column, key, target=target, target_line=target_line)
        else:
            first[key] = path, line


def scan(location, *, config=None, project=None, baseline=None, discover_files=False, notes=None):
    """Scan a folder or file. With discover_files, use conventional inputs not passed explicitly."""
    location = Path(location)
    if not location.exists() or linked(location):
        raise ValueError("scan target must exist and cannot be a link or junction")
    location = location.resolve()
    single = location if location.is_file() else None
    root = single.parent if single else location
    if single and single.suffix not in (".lua", ".luau"):
        raise ValueError("pass a folder or a .lua or .luau file")
    notes = [] if notes is None else notes
    found_config, found_project = discover_inputs(root) if discover_files else (None, None)
    if config is None and found_config:
        config = found_config
        notes.append(f"Using settings from {config.name}")
    ignore, limit, packages, overrides = settings(config or None)
    mapping = graph.mounts(project, root) if project else None
    if project is None and found_project:
        # An unsupported project was not asked for, so it must not block the scan.
        try:
            mapping = graph.mounts(found_project, root)
            notes.append(f"Using Rojo project {ascii(found_project.name)[1:-1]}")
        except (ValueError, OSError) as exc:
            reason = "invalid JSON" if isinstance(exc, json.JSONDecodeError) else exc
            notes.append(f"Ignoring {ascii(found_project.name)[1:-1]}: {reason}")
    catalog = {
        code: {**rule, "severity": overrides.get(code, rule["severity"])} for code, rule in CATALOG.items()
    }
    disabled = sorted(key for key, val in overrides.items() if val == "off")
    for key in disabled:
        catalog[key] = CATALOG[key]
    report = dict(
        schema=1,
        version=__version__,
        compared=False,
        files=[],
        findings=[],
        resolved=[],
        unverified=[],
        rules=catalog,
        errors=[],
        edges=[],
        suppressed=0,
        unresolved=0,
        disabled=disabled,
        max_complexity=limit,
        project=digest(mapping),
    )
    paths = discover(root, single, ignore, packages, report["errors"])
    if not paths and not report["errors"]:
        report["errors"].append(problem(".", "No Lua or Luau sources found"))
    index = graph.Index(paths, mapping)
    ignored, occurrences = set(), Counter()
    shared = {"receipts": [], "bodies": []}

    def emit(code, path, line, column, anchor, **detail):
        if code in disabled:
            return
        if (path, line, code) in ignored:
            report["suppressed"] += 1
            return
        key = digest(path, code, anchor)
        occurrences[key] += 1
        report["findings"].append(
            dict(
                rule=code,
                path=path,
                line=line,
                column=column,
                fingerprint=digest(key, occurrences[key]),
                status="current",
                **detail,
            )
        )

    for path in paths:
        item = dict(path=path, lines=0, complexities=[], parsed=False)
        report["files"].append(item)
        _scan_file(root, item, report, ignored, index, limit, emit, shared)
    if len({path for path, _, _ in shared["receipts"]}) > 1:
        for path, line, column in shared["receipts"]:
            emit("RA308", path, line, column, "ProcessReceipt")
    _duplicates(shared["bodies"], emit)
    for edge in graph.cyclic_edges(report["edges"]):
        emit("RA401", edge["source"], edge["line"], edge["column"], edge["target"], target=edge["target"])
    report["findings"].sort(
        key=lambda f: (
            -LEVELS[catalog[f["rule"]]["severity"]],
            f["path"],
            f["line"],
            f["column"],
            f["rule"],
        )
    )
    if baseline:
        compare(report, baseline, ignored)
    return report


def valid_path(s):
    return (
        isinstance(s, str)
        and s
        and not PurePosixPath(s).is_absolute()
        and ".." not in PurePosixPath(s).parts
        and "\\" not in s
        and ":" not in s
        and s.endswith((".lua", ".luau"))
        and all(c.isprintable() for c in s)
    )


def compare(report, baseline, ignored):
    if not baseline.is_file() or linked(baseline) or baseline.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("expected a regular baseline up to 64 MiB")
    old = json.loads(baseline.read_text(encoding="utf-8-sig"))
    if not isinstance(old, dict) or old.get("schema") != 1 or not isinstance(old.get("findings"), list):
        raise ValueError("expected a RoAudit JSON baseline (schema 1)")
    if old.get("errors") != []:
        raise ValueError("cannot use an incomplete scan as a baseline")
    if not isinstance(old.get("files"), list) or not all(
        isinstance(f, dict) and valid_path(f.get("path")) and f.get("parsed") is True for f in old["files"]
    ):
        raise ValueError("expected parsed files in baseline")
    old_paths = {f["path"] for f in old["files"]}
    prior = {}
    for entry in old["findings"]:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("rule"), str)
            or entry.get("rule") not in CATALOG
            or not valid_path(entry.get("path"))
            or entry["path"] not in old_paths
            or any(type(entry.get(key)) is not int or entry[key] < 1 for key in ("line", "column"))
            or not isinstance(entry.get("fingerprint"), str)
            or not re.fullmatch("[0-9a-f]{64}", entry["fingerprint"])
            or entry["fingerprint"] in prior
        ):
            raise ValueError("invalid finding in baseline")
        prior[entry["fingerprint"]] = {
            k: entry[k] for k in ("path", "line", "column", "rule", "fingerprint")
        }
    report["compared"] = True
    for current in report["findings"]:
        match = prior.pop(current["fingerprint"], None)
        if match and (match["rule"], match["path"]) != (current["rule"], current["path"]):
            raise ValueError("inconsistent baseline fingerprint")
        current["status"] = "unchanged" if match else "new"
    parsed = {f["path"] for f in report["files"] if f["parsed"]}
    muted = {(path, code) for path, _, code in ignored}
    missing = old_paths - parsed
    for entry in prior.values():
        code, path = entry["rule"], entry["path"]
        uncertain = (
            path not in parsed
            or code in report["disabled"]
            or (path, code) in muted
            or (code == "RA302" and old.get("max_complexity") != report["max_complexity"])
            or (
                (code == "RA401" or code in roblox.PROJECT_WIDE)
                and (
                    report["errors"]
                    or old.get("project") != report["project"]
                    or (code == "RA401" and report["unresolved"])
                    or missing
                )
            )
        )
        status = "unverified" if uncertain else "resolved"
        report[status].append(dict(entry, status=status))
