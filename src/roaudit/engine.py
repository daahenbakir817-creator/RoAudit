"""Read-only project scanning, deterministic diagnostics and baseline accounting."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import __version__, graph, hazards, place, roblox, rules, sources
from .sources import linked, problem
from .syntax import LuauSyntaxError, parse
from .syntax import nodes as n

CATALOG = dict(sorted({**rules.RULES, **roblox.RULES, **hazards.RULES, "RA401": graph.CYCLE}.items()))
LEVELS = {"info": 1, "warning": 2, "error": 3}
MAX_BYTES = 2 * 1024 * 1024
DEFAULT_COMPLEXITY = 40
#: A script copied at least this often in a place file is reported.
MIN_COPIES = 3
SUPPRESS = re.compile(r"--\s*roaudit-ignore-next-line\s+(RA\d{3})\s+--\s*(\S.*)", re.ASCII)


@dataclass
class Settings:
    ignore: list = field(default_factory=list)
    limit: int = DEFAULT_COMPLEXITY
    packages: bool = False
    overrides: dict = field(default_factory=dict)


def settings(text=None):
    """Validate the contents of a settings file."""
    data = tomllib.loads(text) if text else {}
    if data.keys() - {"ignore", "max_complexity", "rules", "include_packages"}:
        raise ValueError("unknown configuration key")
    ignore = data.get("ignore", [])
    limit = data.get("max_complexity", DEFAULT_COMPLEXITY)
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
    return Settings(ignore, limit, packages, overrides)


def _settings_text(path):
    if not path.is_file() or path.stat().st_size > 65536 or linked(path):
        raise ValueError("configuration must be a regular file up to 64 KiB")
    return path.read_text(encoding="utf-8-sig")


def _project_name(names):
    """Choose the conventional Rojo project, or the only one."""
    projects = sorted(name for name in names if name.endswith(".project.json"))
    if "default.project.json" in projects:
        return "default.project.json"
    return projects[0] if len(projects) == 1 else None


def _optional_mapping(name, load, notes):
    """Use a project nobody asked for only when it works, so it never blocks a scan."""
    shown = ascii(name)[1:-1]
    try:
        mapping = load()
        notes.append(f"Using Rojo project {shown}")
        return mapping
    except (ValueError, OSError) as exc:
        reason = "invalid JSON" if isinstance(exc, json.JSONDecodeError) else exc
        notes.append(f"Ignoring {shown}: {reason}")
        return None


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()


def suppressions(chunk, path, errors):
    ignored = set()
    for offset, text in chunk.comments:
        if not re.match(r"--\s*roaudit-ignore", text, re.ASCII):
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


def _details(subject):
    """Rules add a catalogued name, or the line of the handler a finding belongs to."""
    if isinstance(subject, int):
        return {"scope": subject}
    return {"subject": subject} if subject else {}


def _parse_problem(exc):
    """Say what the parser expected, without repeating text from the script."""
    if exc.message.startswith("expected "):
        return "Not valid Luau: " + exc.message.split(" but found ")[0]
    known = ("unterminated", "incomplete", "code is nested", "cannot assign", "malformed interpolated")
    return "Not valid Luau: " + (exc.message if exc.message.startswith(known) else "unexpected symbol")


def _scan_file(source, item, report, ignored, index, limit, emit, shared):
    path = item["path"]
    try:
        raw = source.load()
        if len(raw) > MAX_BYTES:
            report["errors"].append(problem(path, "File exceeds 2 MiB limit"))
            return
        text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        item["lines"] = text.count("\n") + int(bool(text) and not text.endswith("\n"))
        if source.names is not None:
            # Studio places often hold many copies of one script. Review the first only.
            kind = re.search(r"(\.client|\.server|\.plugin)?\.luau$", path)[0]
            key = text, kind, roblox.is_client(path, source.names)
            first = shared["texts"].setdefault(hashlib.sha256(repr(key).encode()).digest(), item)
            if first is not item:
                item["parsed"] = first["parsed"]
                first["copies"] = first.get("copies", 1) + 1
                # A copied purchase handler still competes with the original.
                shared["receipts"] += [
                    (path, line, column) for own, line, column in shared["receipts"] if own == first["path"]
                ]
                if shared["lines"] is not None:
                    shared["lines"][path] = text.split("\n")
                return
        chunk = parse(text)
    except LuauSyntaxError as exc:
        # The parser's raw error may contain a private token.
        report["errors"].append(problem(path, _parse_problem(exc), exc.line, exc.column))
        return
    except (UnicodeError, RecursionError, ValueError, OverflowError):
        report["errors"].append(problem(path, "Invalid UTF-8, literal or nesting depth"))
        return
    except OSError:
        report["errors"].append(problem(path, "Cannot read file"))
        return
    if shared["lines"] is not None:
        shared["lines"][path] = text.split("\n")
    changed = rules.changed_globals(chunk)
    client = roblox.is_client(path, index.by_path.get(path))
    try:
        scores = {func: rules.complexity(func) for func in chunk.all(n.Function)}
        hits = [
            (code, node, {"score": scores[node]} if code == "RA302" else {})
            for code, node in rules.analyze(chunk, limit, scores=scores, changed=changed)
        ]
        hits += [
            (code, node, _details(subject))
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


def scan(
    location, *, config=None, project=None, baseline=None, discover_files=False, notes=None, excerpts=None
):
    """Scan a folder, a Luau file, or a Roblox place or model file.

    With discover_files, conventional inputs are used when they are not passed explicitly.
    A dict passed as excerpts receives the lines around each finding.
    """
    location = Path(location)
    if not location.exists() or linked(location):
        raise ValueError("scan target must exist and cannot be a link or junction")
    location = location.resolve()
    single = location if location.is_file() else None
    root = single.parent if single else location
    is_place = single is not None and place.is_place(single)
    if single and not is_place and single.suffix.lower() not in sources.LUAU:
        raise ValueError("pass a folder, a .lua or .luau file, or a .rbxlx, .rbxl, .rbxmx or .rbxm file")
    if is_place and project:
        raise ValueError("a place or model file already contains its structure and needs no Rojo project")
    notes = [] if notes is None else notes
    if config is None and discover_files and (root / "roaudit.toml").is_file():
        config = root / "roaudit.toml"
        notes.append(f"Using settings from {config.name}")
    options = settings(_settings_text(config) if config else None)
    mapping = graph.mounts(project, root) if project else None
    if project is None and discover_files and not is_place:
        name = _project_name(path.name for path in root.iterdir() if path.is_file())
        if name:
            mapping = _optional_mapping(name, lambda: graph.mounts(root / name, root), notes)
    errors = []
    if is_place:
        scripts = place.read(single)
        found = sources.from_scripts(scripts, options.ignore, options.packages, errors, notes)
    else:
        found = sources.folder(root, single, options.ignore, options.packages, errors, MAX_BYTES, notes)
    container = single.name if is_place else None
    report, ignored = _review(found, options, mapping, errors, container, excerpts)
    if baseline:
        compare(report, baseline, ignored)
    return report


def scan_files(files, notes=None, excerpts=None):
    """Scan files held in memory: one place or model file, or a set of relative paths."""
    notes = [] if notes is None else notes
    errors, container = [], None
    config = files.get("roaudit.toml")
    options = settings(config.decode("utf-8-sig") if config else None)
    if config:
        notes.append("Using settings from roaudit.toml")
    places = [name for name in files if place.is_place(PurePosixPath(name))]
    mapping = None
    if len(places) == 1 and not any(name.lower().endswith(sources.LUAU) for name in files):
        container = PurePosixPath(places[0]).name
        scripts = place.parse(files[places[0]], PurePosixPath(container).suffix.lower())
        found = sources.from_scripts(scripts, options.ignore, options.packages, errors, notes)
    else:
        name = _project_name(name for name in files if "/" not in name)
        if name:
            mapping = _optional_mapping(name, lambda: graph.parse_mounts(files[name]), notes)
        found = sources.in_memory(files, options.ignore, options.packages, errors)
    return _review(found, options, mapping, errors, container, excerpts)[0]


def _review(found, options, mapping, errors, container, excerpts=None):
    limit, overrides = options.limit, options.overrides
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
        errors=errors,
        edges=[],
        suppressed=0,
        unresolved=0,
        disabled=disabled,
        max_complexity=limit,
        project=digest(mapping),
    )
    if container:
        report["container"] = container
    known = {source.path: source.names for source in found} if container else None
    is_model = container is not None and container.lower().endswith((".rbxm", ".rbxmx"))
    index = graph.Index([source.path for source in found], mapping, known, rooted=not is_model)
    ignored, occurrences = set(), Counter()
    shared = {"receipts": [], "bodies": [], "texts": {}, "lines": None if excerpts is None else {}}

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

    for source in found:
        item = dict(path=source.path, lines=0, complexities=[], parsed=False)
        if source.names is not None:
            item["instance"] = sources.instance_path(source.names)
        report["files"].append(item)
        _scan_file(source, item, report, ignored, index, limit, emit, shared)
    for item in report["files"]:
        if item.get("copies", 1) >= MIN_COPIES and item["lines"] > 1:
            emit("RA404", item["path"], 1, 1, "copies", subject=f"{item['copies']} copies")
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
    if excerpts is not None:
        for finding in report["findings"]:
            excerpts.setdefault(finding["path"], {})[finding["line"]] = _excerpt(
                shared["lines"][finding["path"]], finding["line"]
            )
    return report, ignored


def _excerpt(lines, line):
    """The line and its neighbours. Long gaps are shortened, because hidden code hides in them."""
    result = []
    for number in range(max(1, line - 2), min(len(lines), line + 2) + 1):
        text = re.sub(r"[ \t]{60,}(?=\S)", " [many spaces] ", lines[number - 1]).expandtabs(4)
        result.append([number, text[:240] + (" ..." if len(text) > 240 else "")])
    return result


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
