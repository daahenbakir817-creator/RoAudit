"""Build the Windows download: a portable ZIP that needs no installation.

python scripts/windows.py --runtime python-3.14.11-embed-amd64.zip

The runtime is the official CPython embeddable package from python.org, checked by hash. Its
programs are signed. RoAudit adds no program of its own, because Windows application control
blocks unsigned ones. The same input gives the same ZIP.
"""

import argparse
import hashlib
import zipfile
from pathlib import Path

from roaudit import __version__

SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
START = r"""@echo off
rem Opens RoAudit in your browser. You can also drop a place file or project folder on this file.
if not exist "%~dp0runtime\pythonw.exe" (
  echo Extract the whole ZIP file first, then start RoAudit from the extracted folder.
  pause
  exit /b 1
)
if "%~1"=="" (
  start "" "%~dp0runtime\pythonw.exe" -B -m roaudit app
) else (
  start "" "%~dp0runtime\pythonw.exe" -B -m roaudit app -- "%~f1"
)
"""
COMMAND = '@"%~dp0..\\runtime\\python.exe" -B -m roaudit %*\n'
README = f"""RoAudit {__version__} for Windows

1. Extract the whole ZIP file.
2. Double-click "Start RoAudit". It opens in your browser.
3. Drop your place file (.rbxl or .rbxlx) on the page. In Roblox Studio you can save your game
   as a file through the File menu.

You can also drop a place file or a Rojo project folder on "Start RoAudit" itself.
Everything stays on this computer. RoAudit reads files and never changes them. To remove
RoAudit, delete this folder.

For the command line, use cli\\roaudit.cmd, for example:
    cli\\roaudit.cmd scan "path\\to\\game.rbxl"

RoAudit is open source under the MIT license, see LICENSE.txt. It includes the official
CPython runtime, see runtime\\LICENSE.txt.
"""


def contents(runtime):
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("Expected the official CPython 3.14.11 embeddable package for x64")

    def windows(text):
        return text.replace("\n", "\r\n").encode("utf-8")

    with zipfile.ZipFile(runtime) as archive:
        for name in archive.namelist():
            yield "runtime/" + name, archive.read(name)
    package = Path("src/roaudit")
    for path in package.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            yield "runtime/roaudit/" + path.relative_to(package).as_posix(), path.read_bytes()
    yield "Start RoAudit.cmd", windows(START)
    yield "cli/roaudit.cmd", windows(COMMAND)
    yield "README.txt", windows(README)
    yield "LICENSE.txt", windows(Path("LICENSE").read_text("utf-8"))
    yield "Example game.rbxlx", Path("examples/Harbor.rbxlx").read_bytes()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--runtime", type=Path, required=True)
    cli.add_argument("--out", type=Path, default=Path("dist/RoAudit-windows-x64.zip"))
    args = cli.parse_args()
    args.out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(args.out, "w") as archive:
        for name, data in sorted(contents(args.runtime)):
            info = zipfile.ZipInfo("RoAudit/" + name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 0
            archive.writestr(info, data, zipfile.ZIP_DEFLATED, 9)
    print(hashlib.sha256(args.out.read_bytes()).hexdigest(), args.out)
