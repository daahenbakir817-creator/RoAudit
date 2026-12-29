"""Package the verified CPython embeddable distribution and our wheel, offline."""

import argparse
import hashlib
import zipfile
from pathlib import Path

SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"


def pack(runtime, wheel, destination):
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Expected the official CPython 3.14.11 embedded x64 archive")
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED) as out:

        def add(name, data):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if name.endswith(".exe") else 0o100644) << 16
            out.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(runtime) as python:
            for name in sorted(python.namelist()):
                add("runtime/" + name, python.read(name))
        with zipfile.ZipFile(wheel) as package:
            for name in sorted(package.namelist()):
                if name.startswith("roaudit/") and ".." not in name.split("/"):
                    add("runtime/" + name, package.read(name))
        add("LICENSE", Path("LICENSE").read_bytes())
        add("START.txt", Path("docs/windows.txt").read_bytes())
        for path in sorted(Path("examples").rglob("*")):
            if path.is_file() and path.suffix in {".lua", ".luau", ".json", ".toml"}:
                add(path.as_posix(), path.read_bytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for key in ("runtime", "wheel", "destination"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    pack(args.runtime, args.wheel, args.destination)
