"""Build a portable, reproducible Python archive from the runtime allowlist."""

import argparse
import zipfile
from pathlib import Path


def build(path):
    package = Path("src/roaudit")
    entries = {
        "__main__.py": b"from roaudit.cli import main\nraise SystemExit(main())\n",
        "LICENSE": Path("LICENSE").read_bytes(),
    }
    for item in sorted(package.rglob("*")):
        if item.is_file() and (
            item.suffix == ".py"
            or (
                item.parent == package / "assets"
                and item.suffix in {".html", ".css", ".js", ".svg", ".rbxlx"}
            )
        ):
            entries[item.relative_to("src").as_posix()] = item.read_bytes()
    with zipfile.ZipFile(path, "x") as archive:
        for name, content in entries.items():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content.replace(b"\r\n", b"\n"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("destination", type=Path)
    build(cli.parse_args().destination)
