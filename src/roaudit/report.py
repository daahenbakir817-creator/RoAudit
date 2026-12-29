"""Self-contained HTML renderer. Untrusted values only enter an inert data block."""

import base64
import hashlib
import json
from importlib.resources import files


def _asset(name: str) -> str:
    return files("roaudit").joinpath("assets", name).read_text(encoding="utf-8").strip()


def _project(record: dict, keys: str) -> dict:
    return {key: record[key] for key in keys.split()}


def _public_data(report: dict) -> dict:
    """Leave internal fields, fingerprints and potential future source excerpts out."""
    result = _project(report, "version compared suppressed unresolved")
    result["unverified"] = len(report.get("unverified", []))
    result["max_complexity"] = report.get("max_complexity", 15)
    result["disabled"] = report.get("disabled", [])
    for group, keys in (
        ("files", "path lines complexities parsed"),
        ("findings", "rule path line column status"),
        ("resolved", "rule path line column status"),
        ("errors", "path line column message"),
    ):
        result[group] = [_project(row, keys) for row in report[group]]
    result["container"] = report.get("container")
    for row, original in zip(result["files"], report["files"], strict=True):
        for field in ("instance", "copies"):
            if field in original:
                row[field] = original[field]
    for row, original in zip(result["findings"], report["findings"], strict=True):
        for field in ("target", "target_line", "score", "subject", "scope"):
            if field in original:
                row[field] = original[field]
    result["edges"] = [
        {**_project(edge, "source target line"), "eager": edge.get("eager")} for edge in report["edges"]
    ]
    result["rules"] = {
        key: _project(
            rule,
            "name description severity confidence explanation fix before after limitation category effort",
        )
        for key, rule in report["rules"].items()
    }
    return result


def render_html(report: dict, excerpts: dict | None = None, embedded: bool = False) -> str:
    """Build an offline report with a content hash for the exact embedded script."""
    script = _asset("report.js")
    digest = hashlib.sha256(script.encode("utf-8")).digest()
    data = {**_public_data(report), "excerpts": excerpts or {}}
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    payload = payload.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    return (
        _asset("report.html")
        .replace("{{embedded}}", " data-embedded" if embedded else "")
        .replace("{{hash}}", base64.b64encode(digest).decode("ascii"))
        .replace("{{logo}}", _asset("logo.svg"))
        .replace("{{css}}", _asset("report.css"))
        .replace("{{script}}", script)
        .replace("{{payload}}", payload)
    )
