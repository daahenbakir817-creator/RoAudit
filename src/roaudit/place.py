"""Read scripts from Roblox place and model files without executing or changing anything.

Supports the XML formats (.rbxlx, .rbxmx) and the binary formats (.rbxl, .rbxm). Only script
sources, names and the hierarchy are kept. Other properties are skipped as early as possible.
"""

from __future__ import annotations

import base64
import binascii
import mmap
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from xml.parsers import expat

from . import zstd

try:
    from compression import zstd as native_zstd  # Python 3.14+
except ImportError:
    native_zstd = None

EXTENSIONS = (".rbxlx", ".rbxmx", ".rbxl", ".rbxm")
SCRIPT_CLASSES = {"Script", "LocalScript", "ModuleScript"}
MAX_FILE = 2 * 1024**3
MAX_CHUNK = 512 * 1024**2
MAX_INSTANCES = 4_000_000
MAX_DEPTH = 1000
#: Enum.RunContext
_CLIENT_CONTEXT, _SERVER_CONTEXT, _PLUGIN_CONTEXT = 2, 1, 3


class PlaceError(ValueError):
    """The file cannot be read. The message is safe to show."""


@dataclass
class Script:
    #: Instance names from the root to the script itself.
    names: tuple[str, ...]
    kind: str
    source: str | None
    run_context: int = 0
    #: Unique, file-like path used as key in reports.
    path: str = ""

    @property
    def suffix(self) -> str:
        if self.kind == "ModuleScript":
            return ""
        if self.kind == "LocalScript" or self.run_context == _CLIENT_CONTEXT:
            return ".client"
        return ".plugin" if self.run_context == _PLUGIN_CONTEXT else ".server"


class _Node:
    __slots__ = ("kind", "name", "parent", "source", "context")

    def __init__(self, kind: str, parent: _Node | None = None) -> None:
        self.kind = kind
        self.name = kind
        self.parent = parent
        self.source: str | None = None
        self.context = 0


def is_place(path: Path) -> bool:
    return path.suffix.lower() in EXTENSIONS


def read(path: Path) -> list[Script]:
    """Return the scripts of a place or model file in a stable order."""
    size = path.stat().st_size
    if size > MAX_FILE:
        raise PlaceError("the file is larger than 2 GiB")
    if not size:
        raise PlaceError("the file is empty")
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        return parse(data, path.suffix.lower())


def parse(data: bytes | mmap.mmap, suffix: str) -> list[Script]:
    if data[:8] == b"<roblox!":
        nodes = _Binary(data).nodes()
    elif data[:3] == b"\xef\xbb\xbf" or data[:1] in b"< \t\r\n":
        nodes = _xml(data)
    else:
        raise PlaceError("this is not a Roblox place or model file")
    return _finish(nodes, is_model=suffix in (".rbxm", ".rbxmx"))


# -- shared -------------------------------------------------------------------------


def _finish(nodes: list[_Node], is_model: bool) -> list[Script]:
    known: dict[int, tuple[tuple[str, ...], str]] = {}

    def locate(node: _Node) -> tuple[tuple[str, ...], str]:
        """Names and path of an instance, built on those of its parent."""
        waiting, current = [], node
        while current is not None and id(current) not in known:
            waiting.append(current)
            if len(waiting) > MAX_DEPTH:
                raise PlaceError("the instance hierarchy is damaged or nested too deeply")
            current = current.parent
        for item in reversed(waiting):
            # A service can be renamed, but scripts find it by class.
            name = item.kind if item.parent is None and not is_model else item.name
            names, path = known[id(item.parent)] if item.parent is not None else ((), "")
            known[id(item)] = (*names, name), f"{path}/{_segment(name)}" if path else _segment(name)
        return known[id(node)]

    scripts, taken, following = [], set(), {}
    for node in nodes:
        names, base = locate(node)
        script = Script(names, node.kind, node.source, node.context)
        key = base + script.suffix
        number = following.get(key, 1)
        path = f"{key}.luau" if number == 1 else f"{base}~{number}{script.suffix}.luau"
        while path in taken:
            number += 1
            path = f"{base}~{number}{script.suffix}.luau"
        following[key] = number + 1
        taken.add(path)
        script.path = path
        scripts.append(script)
    return scripts


def _segment(name: str) -> str:
    """Make an instance name safe as one part of a relative path."""
    text = "".join(c if c.isprintable() and c not in '%/\\:*?"<>|' else f"%{ord(c):02X}" for c in name)
    if not text.strip(". "):
        text = "".join(f"%{ord(c):02X}" for c in name) or "%"
    return re.sub(r"\.(client|server|plugin)$", r"%2E\1", text)


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", "replace")


# -- XML ----------------------------------------------------------------------------


def _xml(data: bytes | mmap.mmap) -> list[_Node]:
    scripts: list[_Node] = []
    stack: list[_Node | None] = []
    shared: dict[str, str] = {}
    pending: list[tuple[_Node, str]] = []
    depth, text, field = 0, None, None
    root_seen = False

    parser = expat.ParserCreate()
    parser.buffer_text = True
    parser.buffer_size = 1 << 20

    def start(tag: str, attributes: dict[str, str]) -> None:
        nonlocal depth, text, field, root_seen
        depth += 1
        if not root_seen:
            if tag != "roblox":
                raise PlaceError("this is not a Roblox place or model file")
            root_seen = True
        elif tag == "Item":
            stack.append(_Node(attributes.get("class", "Instance"), stack[-1] if stack else None))
            if stack[-1].kind in SCRIPT_CLASSES:
                scripts.append(stack[-1])
        elif tag == "SharedString" and "md5" in attributes:
            field, text = ("shared", attributes["md5"]), []
        elif stack and field is None:
            name = attributes.get("name")
            if name == "Name" and tag == "string":
                field, text = ("name", tag), []
            elif stack[-1].kind in SCRIPT_CLASSES and (
                (name == "Source" and tag in ("ProtectedString", "string", "SharedString"))
                or (name == "RunContext" and tag == "token")
            ):
                field, text = (name, tag), []

    def characters(value: str) -> None:
        if text is not None:
            text.append(value)

    def end(tag: str) -> None:
        nonlocal depth, text, field
        depth -= 1
        if tag == "Item":
            stack.pop()
        elif field is not None and text is not None:
            value, (kind, detail) = "".join(text), field
            field = text = None
            if kind == "shared":
                try:
                    shared[detail] = _text(base64.b64decode(value))
                except (binascii.Error, ValueError):
                    pass
            elif not stack:
                return
            elif kind == "name":
                stack[-1].name = value
            elif kind == "Source" and detail == "SharedString":
                pending.append((stack[-1], value.strip()))
            elif kind == "Source":
                stack[-1].source = value
            elif value.strip().isascii() and value.strip().isdecimal():
                stack[-1].context = int(value)

    def doctype(*_: object) -> None:
        raise PlaceError("the file contains a document type, which Roblox never writes")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = characters
    parser.StartDoctypeDeclHandler = doctype
    try:
        step = 1 << 20
        for offset in range(0, len(data), step):
            parser.Parse(data[offset : offset + step], False)
        parser.Parse(b"", True)
    except expat.ExpatError as error:
        raise PlaceError(f"damaged XML at line {error.lineno}") from None
    except (LookupError, UnicodeError):
        raise PlaceError("the XML uses an unknown text encoding") from None
    for node, key in pending:
        node.source = shared.get(key)
    return scripts


# -- binary ---------------------------------------------------------------------------


def _lz4(data: bytes, size: int, limit: int) -> bytes:
    """Decode an LZ4 block, stopping once ``limit`` bytes are known."""
    out, position, end = bytearray(), 0, len(data)
    stop = min(size, limit)
    while position < end and len(out) < stop:
        token = data[position]
        position += 1
        length = token >> 4
        if length == 15:
            while True:
                extra = data[position]
                position += 1
                length += extra
                if extra != 255:
                    break
        out += data[position : position + length]
        position += length
        if position >= end:
            break
        offset = data[position] | data[position + 1] << 8
        position += 2
        length = (token & 15) + 4
        if length == 19:
            while True:
                extra = data[position]
                position += 1
                length += extra
                if extra != 255:
                    break
        start = len(out) - offset
        if start < 0 or not offset:
            raise ValueError("corrupt LZ4 offset")
        if offset >= length:
            out += out[start : start + length]
        else:
            piece = bytes(out[start:])
            out += (piece * (length // offset + 1))[:length]
    return bytes(out)


def _interleaved(data: bytes, start: int, count: int) -> list[int]:
    """Decode big-endian integers whose bytes are stored column by column."""
    block = data[start : start + 4 * count]
    if len(block) != 4 * count:
        raise ValueError("truncated array")
    mixed = bytearray(4 * count)
    for column in range(4):
        mixed[column::4] = block[column * count : (column + 1) * count]
    return list(struct.unpack(f">{count}I", mixed))


def _referents(data: bytes, start: int, count: int) -> list[int]:
    total, result = 0, []
    for value in _interleaved(data, start, count):
        total += (value >> 1) ^ -(value & 1)
        result.append(total)
    return result


class _Reader:
    def __init__(self, data: bytes, position: int = 0) -> None:
        self.data = data
        self.position = position

    def number(self) -> int:
        value = int.from_bytes(self.data[self.position : self.position + 4], "little")
        self.position += 4
        if self.position > len(self.data):
            raise ValueError("truncated chunk")
        return value

    def string(self) -> bytes:
        size = self.number()
        value = self.data[self.position : self.position + size]
        self.position += size
        if len(value) != size:
            raise ValueError("truncated string")
        return value


class _Binary:
    def __init__(self, data: bytes | mmap.mmap) -> None:
        self.data = data

    def nodes(self) -> list[_Node]:
        try:
            return self._nodes()
        except PlaceError:
            raise
        except (ValueError, IndexError, struct.error, OverflowError, MemoryError, KeyError):
            raise PlaceError("the binary file is damaged or uses an unknown format") from None
        except Exception as error:
            if native_zstd is not None and isinstance(error, native_zstd.ZstdError):
                raise PlaceError("the binary file is damaged or uses an unknown format") from None
            raise

    def _nodes(self) -> list[_Node]:
        chunks: dict[bytes, list[Callable[[int], bytes]]] = {}
        for name, load in self._chunks():
            chunks.setdefault(name, []).append(load)
        types: dict[int, tuple[str, list[int]]] = {}
        nodes: dict[int, _Node] = {}
        total = 0
        for load in chunks.get(b"INST", []):
            data = load(MAX_CHUNK)
            reader = _Reader(data)
            type_id = reader.number()
            kind = _text(reader.string())
            count = _Reader(data, reader.position + 1).number()
            total += count
            if total > MAX_INSTANCES or count * 4 > len(data):
                raise PlaceError("the file claims more objects than it can hold")
            referents = _referents(data, reader.position + 5, count)
            types[type_id] = kind, referents
            for referent in referents:
                nodes[referent] = _Node(kind)
        order: list[int] = []
        for load in chunks.get(b"PRNT", []):
            data = load(MAX_CHUNK)
            count = _Reader(data, 1).number()
            children = _referents(data, 5, count)
            for child, parent in zip(children, _referents(data, 5 + 4 * count, count), strict=True):
                nodes[child].parent = nodes[parent] if parent >= 0 else None
                order.append(child)
        scripts = [r for r in order if nodes[r].kind in SCRIPT_CLASSES]
        # Names are needed only for scripts and what contains them.
        named: set[str] = set()
        for referent in scripts:
            current, steps = nodes[referent], 0
            while current is not None:
                named.add(current.kind)
                current, steps = current.parent, steps + 1
                if steps > len(nodes):
                    raise PlaceError("the instance hierarchy is damaged")
        if scripts:
            for load in chunks.get(b"PROP", []):
                self._property(load, types, nodes, named, chunks)
        return [nodes[referent] for referent in scripts]

    def _property(self, load: Callable, types: dict, nodes: dict, named: set, chunks: dict) -> None:
        head = _Reader(load(96))
        type_id = head.number()
        kind, referents = types[type_id]
        if kind not in named:
            return
        size = head.number()
        if size > 64:
            return
        head.position -= 4
        name = head.string()
        is_script = kind in SCRIPT_CLASSES
        if name != b"Name" and not (is_script and name in (b"Source", b"RunContext")):
            return
        data = load(MAX_CHUNK)
        form, start = data[head.position], head.position + 1
        if name == b"RunContext":
            if form == 0x12:
                for referent, value in zip(
                    referents, _interleaved(data, start, len(referents)), strict=True
                ):
                    nodes[referent].context = value
            return
        if form == 0x01:
            reader = _Reader(data, start)
            values = [reader.string() for _ in referents]
        elif form == 0x1C and name == b"Source":
            table = self._shared(chunks)
            values = [table[index] for index in _interleaved(data, start, len(referents))]
        else:
            return
        for referent, value in zip(referents, values, strict=True):
            if name == b"Name":
                nodes[referent].name = _text(value)
            else:
                nodes[referent].source = _text(value)

    def _shared(self, chunks: dict) -> list[bytes]:
        table = []
        for load in chunks.get(b"SSTR", []):
            reader = _Reader(load(MAX_CHUNK), 4)
            for _ in range(reader.number()):
                reader.position += 16
                table.append(reader.string())
        return table

    def _chunks(self):
        if self.data[8:14] != b"\x89\xff\r\n\x1a\n":
            raise PlaceError("the binary file is damaged or uses an unknown format")
        if int.from_bytes(self.data[14:16], "little") != 0:
            raise PlaceError("this version of the binary format is not supported")
        position, total = 32, len(self.data)
        while position + 16 <= total:
            name = self.data[position : position + 4]
            packed, size, _ = struct.unpack("<III", self.data[position + 4 : position + 16])
            position += 16
            length = packed or size
            if position + length > total or size > MAX_CHUNK:
                raise PlaceError("the binary file is incomplete")
            yield name, self._loader(position, packed, size)
            if name == b"END\0":
                return
            position += length
        raise PlaceError("the binary file is incomplete")

    def _loader(self, position: int, packed: int, size: int) -> Callable[[int], bytes]:
        def load(limit: int) -> bytes:
            if not packed:
                return self.data[position : position + min(size, limit)]
            whole = limit >= size
            raw = self.data[position : position + packed]
            if raw[:4] != b"\x28\xb5\x2f\xfd":
                out = _lz4(raw, size, limit)
            elif native_zstd is None:
                out = zstd.decompress(raw, min(size, limit))
            elif whole:
                # One extra byte shows that the data is larger than it claims.
                out = native_zstd.ZstdDecompressor().decompress(raw, max_length=size + 1)
            else:
                out = native_zstd.ZstdDecompressor().decompress(raw, max_length=limit)
            if whole and len(out) != size:
                raise ValueError("unexpected chunk size")
            return out

        return load
