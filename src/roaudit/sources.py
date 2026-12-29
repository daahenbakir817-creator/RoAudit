"""Where Luau text comes from: folders, single files, place files or files held in memory."""

from __future__ import annotations

import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from . import place

DEFAULT_EXCLUDES = {".git", ".hg", ".svn", ".venv", "node_modules", "__pycache__"}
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
LUAU = (".lua", ".luau")


@dataclass
class Source:
    #: Key in the report: a relative file path, or a file-like instance path.
    path: str
    load: Callable[[], bytes | str]
    #: Instance names for scripts from a place or model file.
    names: tuple[str, ...] | None = None


def problem(path, message, line=1, column=1):
    return dict(path=path, message=message, line=line, column=column)


def linked(path):
    meta = path.lstat()
    return stat.S_ISLNK(meta.st_mode) or bool(getattr(meta, "st_file_attributes", 0) & 0x400)


def skipped(rel: str, ignore: Iterable[str], packages: bool) -> bool:
    """Apply the exclusion rules to one file or folder, given its relative path."""
    name = rel.rpartition("/")[2]
    if name in DEFAULT_EXCLUDES or (name in PACKAGE_FOLDERS and not packages):
        return True
    return any(fnmatchcase(rel, pattern) or fnmatchcase(rel + "/", pattern) for pattern in ignore)


def _in_package(rel: str) -> bool:
    return any(part in PACKAGE_FOLDERS for part in rel.split("/"))


def _package_note(notes: list[str] | None, what: str) -> None:
    if notes is not None:
        notes.append(f"Skipped {what}. Set include_packages = true in roaudit.toml to review them")


def _skipped_anywhere(rel: str, ignore: Iterable[str], packages: bool) -> bool:
    parts = rel.split("/")
    return any(skipped("/".join(parts[: i + 1]), ignore, packages) for i in range(len(parts)))


def folder(
    root: Path, single: Path | None, ignore, packages, errors, limit: int, notes: list[str] | None = None
) -> list[Source]:
    """List eligible files without following links."""

    def loader(path: Path) -> Callable[[], bytes]:
        def load() -> bytes:
            with path.open("rb") as stream:
                return stream.read(limit + 1)

        return load

    result, places, package_folders = [], [], []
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
                if (not single and skipped(rel, ignore, packages)) or linked(path):
                    if path.name in PACKAGE_FOLDERS and not packages and path.is_dir():
                        package_folders.append(rel)
                    continue
                if path.is_dir():
                    pending.append(path)
                elif path.suffix.lower() in LUAU and path.is_file():
                    result.append(Source(rel, loader(path)))
                elif place.is_place(path):
                    places.append(rel)
            except OSError:
                errors.append(problem(rel, "Cannot inspect file"))
    if package_folders:
        _package_note(
            notes, "package folders: " + ", ".join(ascii(name)[1:-1] for name in package_folders[:5])
        )
    if not result and not errors:
        hint = f". Scan a place file directly, for example {min(places)}" if places else ""
        errors.append(problem(".", "No Lua or Luau sources found" + hint))
    return sorted(result, key=lambda source: source.path)


def from_scripts(
    scripts: list[place.Script], ignore, packages, errors, notes: list[str] | None = None
) -> list[Source]:
    """Turn scripts read from a place or model file into sources."""
    result, in_packages = [], 0
    for script in scripts:
        if _skipped_anywhere(script.path, ignore, packages):
            in_packages += not packages and _in_package(script.path)
            continue
        if script.source is None:
            errors.append(problem(script.path, "The file does not contain the source of this script"))
            continue
        result.append(Source(script.path, lambda text=script.source: text, script.names))
    if not result and not errors:
        reason = "Every script is excluded by the settings" if scripts else "This file contains no scripts"
        errors.append(problem(".", "Every script is inside a package folder" if in_packages else reason))
    if in_packages:
        _package_note(notes, f"{in_packages} script{'' if in_packages == 1 else 's'} in package folders")
    return sorted(result, key=lambda source: source.path)


def in_memory(files: dict[str, bytes], ignore, packages, errors) -> list[Source]:
    result = [
        Source(path, lambda data=data: data)
        for path, data in files.items()
        if PurePosixPath(path).suffix.lower() in LUAU and not _skipped_anywhere(path, ignore, packages)
    ]
    if not result:
        errors.append(problem(".", "No Lua or Luau sources found"))
    return sorted(result, key=lambda source: source.path)


def instance_path(names: tuple[str, ...]) -> str:
    """Write a path the way a developer would type it: ``Workspace["My Door"].Script``."""
    text = ""
    for name in names:
        if name.isascii() and name.isidentifier():
            text += f".{name}" if text else name
        else:
            shown = name if name.isprintable() else ascii(name)[1:-1]
            text += '["' + shown.replace('"', "'") + '"]'
    return text
