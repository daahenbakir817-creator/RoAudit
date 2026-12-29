"""Write small original place files for examples and tests. Not used by the scanner itself.

A tree is a list of (class name, instance name, properties, children) tuples.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr


def script(name, source, kind="Script", children=(), **properties):
    return kind, name, {"Source": source, **properties}, list(children)


def to_xml(tree) -> str:
    lines = ['<roblox version="4">']
    number = 0

    def write(node, depth):
        nonlocal number
        kind, name, properties, children = node
        pad = "  " * depth
        lines.append(f'{pad}<Item class={quoteattr(kind)} referent="RBX{number}">')
        number += 1
        lines.append(f"{pad}  <Properties>")
        lines.append(f'{pad}    <string name="Name">{escape(name)}</string>')
        for key, value in properties.items():
            if key == "Source":
                text = value.replace("]]>", "]]]]><![CDATA[>")
                lines.append(
                    f'{pad}    <ProtectedString name="Source"><![CDATA[{text}]]></ProtectedString>'
                )
            else:
                lines.append(f'{pad}    <token name="{key}">{value}</token>')
        lines.append(f"{pad}  </Properties>")
        for child in children:
            write(child, depth + 1)
        lines.append(f"{pad}</Item>")

    for node in tree:
        write(node, 1)
    return "\n".join([*lines, "</roblox>", ""])


def _interleave(values):
    raw = struct.pack(f">{len(values)}I", *(value & 0xFFFFFFFF for value in values))
    return b"".join(raw[column::4] for column in range(4))


def _referents(values):
    deltas = [value - before for value, before in zip(values, [0, *values], strict=False)]
    return _interleave([(delta << 1) ^ (delta >> 31) for delta in deltas])


def _string(value):
    raw = value.encode("utf-8")
    return struct.pack("<I", len(raw)) + raw


def _lz4(data):
    """Valid LZ4 that stores everything as literals."""
    length = len(data)
    if length < 15:
        return bytes([length << 4]) + data
    rest = length - 15
    return b"\xf0" + b"\xff" * (rest // 255) + bytes([rest % 255]) + data


def _zstd(data):
    """A valid zstd frame made of raw blocks."""
    out = b"\x28\xb5\x2f\xfd" + bytes([0xA0]) + struct.pack("<I", len(data))
    parts = [data[i : i + 100_000] for i in range(0, len(data), 100_000)] or [b""]
    for index, part in enumerate(parts):
        out += ((len(part) << 3) | (index == len(parts) - 1)).to_bytes(3, "little") + part
    return out


def to_binary(tree, compression="lz4") -> bytes:
    flat, parents = [], []

    def add(node, parent):
        flat.append(node)
        parents.append(parent)
        own = len(flat) - 1
        for child in node[3]:
            add(child, own)

    for node in tree:
        add(node, -1)
    kinds = sorted({node[0] for node in flat})
    pack = {"none": None, "lz4": _lz4, "zstd": _zstd}[compression]

    def chunk(name, data):
        packed = pack(data) if pack else b""
        return name + struct.pack("<III", len(packed), len(data), 0) + (packed or data)

    out = b"<roblox!\x89\xff\r\n\x1a\n" + struct.pack("<HiiQ", 0, len(kinds), len(flat), 0)
    members = {kind: [i for i, node in enumerate(flat) if node[0] == kind] for kind in kinds}
    for number, kind in enumerate(kinds):
        own = members[kind]
        body = (
            struct.pack("<I", number)
            + _string(kind)
            + b"\0"
            + struct.pack("<I", len(own))
            + _referents(own)
        )
        out += chunk(b"INST", body)
    for number, kind in enumerate(kinds):
        own = [flat[i] for i in members[kind]]
        head = struct.pack("<I", number)
        out += chunk(b"PROP", head + _string("Archivable") + b"\x02" + b"\1" * len(own))
        out += chunk(b"PROP", head + _string("Name") + b"\x01" + b"".join(_string(node[1]) for node in own))
        if any("Source" in node[2] for node in own):
            values = b"".join(_string(node[2].get("Source", "")) for node in own)
            out += chunk(b"PROP", head + _string("Source") + b"\x01" + values)
            contexts = _interleave([node[2].get("RunContext", 0) for node in own])
            out += chunk(b"PROP", head + _string("RunContext") + b"\x12" + contexts)
    order = list(range(len(flat)))
    links = struct.pack("<BI", 0, len(flat)) + _referents(order) + _referents(parents)
    out += chunk(b"PRNT", links)
    return out + b"END\0" + struct.pack("<III", 0, 9, 0) + b"</roblox>"


def from_rojo(root: Path) -> list:
    """Build a tree from a simple Rojo example with folders of scripts."""

    def folder(path):
        nodes = []
        for item in sorted(path.iterdir()):
            stem, _, ext = item.name.rpartition(".")
            if item.is_dir():
                nodes.append(("Folder", item.name, {}, folder(item)))
            elif ext in ("lua", "luau"):
                name, _, side = stem.rpartition(".")
                kind = {"client": "LocalScript", "server": "Script"}.get(side, "ModuleScript")
                nodes.append(
                    script(name if kind != "ModuleScript" else stem, item.read_text("utf-8"), kind)
                )
        return nodes

    def build(name, node):
        children = folder(root / node["$path"]) if "$path" in node else []
        children += [build(key, value) for key, value in node.items() if not key.startswith("$")]
        return node.get("$className", "Folder" if "$path" in node else name), name, {}, children

    tree = json.loads((root / "default.project.json").read_text("utf-8"))["tree"]
    services = [build(key, value) for key, value in tree.items() if not key.startswith("$")]
    return [(name, name, properties, children) for _, name, properties, children in services]


if __name__ == "__main__":
    source = Path("examples/Harbor")
    for target in ("examples/Harbor.rbxlx", "src/roaudit/assets/example.rbxlx"):
        Path(target).write_text(to_xml(from_rojo(source)), "utf-8", newline="\n")
