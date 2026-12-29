"""Run one isolated measurement. Only pass trusted checkout paths, never project code."""

from __future__ import annotations

import argparse
import ctypes
import json
import sys
import time
from collections import Counter
from pathlib import Path

from roaudit.engine import scan


def peak_mib():
    if sys.platform != "win32":
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return value / (1024**2 if sys.platform == "darwin" else 1024)

    class Counters(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_uint32),
            ("faults", ctypes.c_uint32),
            ("peak", ctypes.c_size_t),
            ("rest", ctypes.c_size_t * 7),
        ]

    counters = Counters()
    counters.size = ctypes.sizeof(counters)
    if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(counters), counters.size):
        return counters.peak / (1024**2)
    return None


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    cli.add_argument("--locations", action="store_true", help="include relative paths for local review")
    args = cli.parse_args()
    start = time.perf_counter()
    report = scan(args.folder)
    elapsed = time.perf_counter() - start
    row = {
        "project": args.folder.name,
        "seconds": round(elapsed, 4),
        "peak_mib": peak_mib(),
        "files": len(report["files"]),
        "lines": sum(item["lines"] for item in report["files"]),
        "errors": len(report["errors"]),
        "links": len(report["edges"]),
        "unresolved": report["unresolved"],
        "counts": dict(sorted(Counter(f["rule"] for f in report["findings"]).items())),
    }
    if args.locations:
        row["locations"] = [[f["rule"], f["path"], f["line"]] for f in report["findings"]]
        row["diagnostics"] = report["errors"]
    print(json.dumps(row))
