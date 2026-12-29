"""Portable text, Markdown and SARIF renderers."""

import json
from urllib.parse import quote


def summary(data):
    files = data["files"]
    total = sum(f["lines"] for f in files)
    metrics = [
        f"{sum(f['parsed'] for f in files)}/{len(files)} files",
        f"{total} lines",
        f"{len(data['findings'])} findings",
        f"{data['suppressed']} suppressed",
        f"{len(data['errors'])} errors",
        f"{data['unresolved']} unresolved imports",
    ]
    if data["compared"]:
        metrics.extend(
            [
                f"{sum(f['status'] == 'new' for f in data['findings'])} new",
                f"{len(data['resolved'])} resolved",
                f"{len(data['unverified'])} unverified",
            ]
        )
    return " · ".join(metrics)


def display_path(value, markdown=False):
    path = ascii(value)[1:-1] if not value.isprintable() else value
    if markdown:
        return "".join(c if c.isalnum() or c in "./-_" else f"&#{ord(c)};" for c in path)
    # A CI runner would read a line starting with "::" as a command.
    return "./" + path if path.startswith("::") else path


def labels(data):
    """Instance paths by report path, for scripts from place and model files."""
    return {item["path"]: item["instance"] for item in data["files"] if "instance" in item}


def detail(entry, data, markdown=False):
    if "score" in entry:
        return f" (score {entry['score']}, limit {data['max_complexity']})"
    if "target" in entry:
        line = f":{entry['target_line']}" if "target_line" in entry else ""
        target = labels(data).get(entry["target"], entry["target"])
        return " → " + display_path(target, markdown) + line
    if "subject" in entry:
        return f" ({entry['subject']})"
    return ""


def grouped(entries):
    """Join repeated findings of one rule in one file, so a habit reads as one point."""
    groups = {}
    for number, entry in enumerate(entries):
        key = (entry.get("rule", number), entry["path"], entry.get("status"), entry.get("target"))
        groups.setdefault(key, []).append(entry)
    return [(members[0], members[1:]) for members in groups.values()]


def _more_lines(others):
    if not others:
        return ""
    lines = [str(entry["line"]) for entry in others]
    shown = ", ".join(lines[:8]) + (f" and {len(lines) - 8} more" if len(lines) > 8 else "")
    return f" (also line {shown})"


def readable(data, markdown=False, only_new=False):
    lines = ["# RoAudit" if markdown else "RoAudit", "", summary(data), ""]
    names = labels(data)
    entries = data["errors"] + data["findings"] + data["resolved"] + data["unverified"]
    if only_new:
        entries = [e for e in entries if "rule" not in e or e["status"] == "new"]
    for entry, others in grouped(entries):
        rule = data["rules"].get(entry.get("rule"))
        path = display_path(names.get(entry["path"], entry["path"]), markdown)
        loc = f"{path}:{entry['line']}:{entry['column']}"
        if rule:
            label = f"{entry['rule']} {rule['severity']} ({rule['confidence']})"
            if data["compared"]:
                label = f"{entry['status']} {label}"
            more = _more_lines(others)
            body = f"{label} {rule['name']}{detail(entry, data, markdown)}{more} — {rule['fix']}"
        else:
            body = f"Incomplete scan — {entry['message']}"
        lines.append(f"- **{loc}** {body}" if markdown else f"{loc}  {body}")
    return "\n".join(lines).rstrip() + "\n"


def github(data, only_new, prefix):
    """GitHub Actions workflow commands, shown as annotations on the changed lines."""
    levels = {"error": "error", "warning": "warning", "info": "notice"}

    def clean(text, prop=False):
        text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        return text.replace(":", "%3A").replace(",", "%2C") if prop else text

    names = labels(data)

    def line(level, entry, title, message):
        if data.get("container"):
            # The script exists only inside this file, so name it in the message.
            shown = display_path(names.get(entry["path"], entry["path"]))
            place = f"file={clean(display_path(prefix + data['container']), True)}"
            message = f"{shown}:{entry['line']} {message}"
            return f"::{level} {place},title={clean(title, True)}::{clean(message)}"
        place = f"file={clean(display_path(prefix + entry['path']), True)},line={entry['line']},col={entry['column']}"
        return f"::{level} {place},title={clean(title, True)}::{clean(message)}"

    lines = [line("error", e, "RoAudit could not read this file", e["message"]) for e in data["errors"]]
    for entry in data["findings"]:
        if only_new and entry["status"] != "new":
            continue
        rule = data["rules"][entry["rule"]]
        message = rule["description"] + detail(entry, data) + " " + rule["fix"]
        lines.append(line(levels[rule["severity"]], entry, f"{entry['rule']} {rule['name']}", message))
    lines.append(summary(data))
    return "\n".join(lines) + "\n"


def sarif(data, only_new, prefix=""):
    catalog = data["rules"]
    levels = {"warning": "warning", "info": "note", "error": "error"}

    names = labels(data)

    def location(f):
        if data.get("container"):
            uri = quote(prefix + data["container"], errors="surrogatepass")
            shown = f"{display_path(names.get(f['path'], f['path']))}:{f['line']}:{f['column']}"
            return [
                {
                    "physicalLocation": {"artifactLocation": {"uri": uri}},
                    "logicalLocations": [{"fullyQualifiedName": shown}],
                }
            ]
        return [
            {
                "physicalLocation": {
                    "artifactLocation": {"uri": quote(prefix + f["path"], errors="surrogatepass")},
                    "region": {"startLine": f["line"], "startColumn": f["column"]},
                }
            }
        ]

    rules = [
        dict(
            id=code,
            shortDescription={"text": rule["name"]},
            fullDescription={"text": rule["description"]},
            help={"text": rule["explanation"] + " " + rule["fix"]},
            defaultConfiguration={"level": levels[rule["severity"]]},
        )
        for code, rule in catalog.items()
    ]
    results = []
    for f in data["findings"]:
        if only_new and f["status"] != "new":
            continue
        rule = catalog[f["rule"]]
        result = dict(
            ruleId=f["rule"],
            level=levels[rule["severity"]],
            locations=location(f),
            partialFingerprints={"roaudit/v1": f["fingerprint"]},
            message={"text": rule["description"] + detail(f, data) + " " + rule["fix"]},
        )
        if data["compared"]:
            result["baselineState"] = f["status"]
        results.append(result)
    errors = [
        dict(level="error", message={"text": f["message"]}, locations=location(f)) for f in data["errors"]
    ]
    return {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [
            dict(
                tool={"driver": dict(name="RoAudit", version=data["version"], rules=rules)},
                columnKind="unicodeCodePoints",
                results=results,
                invocations=[dict(executionSuccessful=not errors, toolExecutionNotifications=errors)],
            )
        ],
    }


def render(data, fmt, only_new=False, prefix=""):
    """Render a report. The prefix leads from the repository root to the scan root."""
    if fmt in ("markdown", "text"):
        return readable(data, fmt == "markdown", only_new)
    if fmt == "html":
        from .report import render_html

        return render_html(data)
    if fmt == "sarif":
        data = sarif(data, only_new, prefix)
    if fmt == "github":
        return github(data, only_new, prefix)
    return json.dumps(data, indent=2, ensure_ascii=True, sort_keys=True) + "\n"
