"""A small Luau tokenizer.

Tokens are plain tuples ``(kind, text, offset)`` because a project can easily
contain millions of them. Kinds: ``name``, ``keyword``, ``number``, ``string``,
``interp`` (a whole interpolated string), ``op``, ``attr`` and ``eof``.
"""

from __future__ import annotations

import bisect
import re

KEYWORDS = frozenset(
    "and break do else elseif end false for function if in local nil not or "
    "repeat return then true until while".split()
)

Token = tuple[str, str, int]


class LuauSyntaxError(Exception):
    def __init__(self, message: str, line: int, column: int) -> None:
        super().__init__(f"{message} (line {line}, column {column})")
        self.message = message
        self.line = line
        self.column = column


class LineIndex:
    """Maps character offsets to 1-based line and column numbers."""

    def __init__(self, source: str) -> None:
        self._starts = [0]
        self._starts.extend(m.end() for m in re.finditer(r"\n", source))
        #: Matching braces inside interpolated strings, so nesting is scanned once.
        self.braces: dict[int, int] = {}

    def locate(self, offset: int) -> tuple[int, int]:
        line = bisect.bisect_right(self._starts, offset)
        return line, offset - self._starts[line - 1] + 1


_TOKEN = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<comment>--(?!\[=*\[)[^\n]*)
  | (?P<long>(?:--)?\[(?P<eq>=*)\[)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<number>0[xX][0-9A-Fa-f_]+[A-Za-z]*|0[bB][01_]+[A-Za-z]*
      |(?:[0-9][0-9_]*(?:\.(?!\.)[0-9_]*)?|\.[0-9][0-9_]*)(?:[eE][+-]?[0-9_]+)?[A-Za-z]*)
  | (?P<string>"(?:[^"\\\n]++|\\z\s*+|\\\r\n|\\.)*+"|'(?:[^'\\\n]++|\\z\s*+|\\\r\n|\\.)*+')
  | (?P<interp>`)
  | (?P<attr>@(?:[A-Za-z_][A-Za-z0-9_]*|\[))
  | (?P<op>\.\.\.|\.\.=|//=|\.\.|//|::|->|==|~=|<=|>=|\+=|-=|\*=|/=|%=|\^=|[-+*/%^\#=<>()\[\]{};:,.|&?!])
    """,
    re.VERBOSE | re.DOTALL,
)


_INTERP_SPECIAL = re.compile(r"[\\`{]")


def _interp_end(source: str, start: int, braces: dict[int, int]) -> int:
    """Return the offset just past the interpolated string opening at start."""
    i = start + 1
    while match := _INTERP_SPECIAL.search(source, i):
        i = match.start()
        if source[i] == "\\":
            i += 2
        elif source[i] == "`":
            return i + 1
        else:
            i = _brace_end(source, i, braces)
            if i < 0:
                return -1
    return -1


def _brace_end(source: str, start: int, braces: dict[int, int]) -> int:
    if start not in braces:
        braces[start] = _find_brace_end(source, start, braces)
    return braces[start]


def _find_brace_end(source: str, start: int, braces: dict[int, int]) -> int:
    """Return the offset just past the ``}`` matching the ``{`` at start."""
    depth = 0
    i = start
    while i < len(source):
        match = _TOKEN.match(source, i)
        if match is None:
            return -1
        kind = match.lastgroup
        if kind == "interp":
            i = _interp_end(source, i, braces)
            if i < 0:
                return -1
            continue
        if kind in ("long", "eq"):
            close = source.find("]" + match.group("eq") + "]", match.end())
            if close < 0:
                return -1
            i = close + 2 + len(match.group("eq"))
            continue
        text = match.group()
        if text == "{":
            depth += 1
        elif text == "}":
            depth -= 1
            if depth == 0:
                return match.end()
        i = match.end()
    return -1


def tokenize(
    source: str, lines: LineIndex, start: int = 0, stop: int | None = None
) -> tuple[list[Token], list[tuple[int, str]]]:
    """Return ``(tokens, comments)`` for ``source[start:stop]``."""
    tokens: list[Token] = []
    comments: list[tuple[int, str]] = []
    pos = start
    end = len(source) if stop is None else stop
    match_at = _TOKEN.match
    if pos == 0 and source.startswith("\ufeff"):
        pos = 1
    if pos == 0 and source.startswith("#!"):
        newline = source.find("\n")
        pos = end if newline < 0 else newline
    while pos < end:
        match = match_at(source, pos, end)
        if match is None:
            raise LuauSyntaxError(f"unexpected character {source[pos]!r}", *lines.locate(pos))
        kind = match.lastgroup
        if kind == "space":
            pos = match.end()
            continue
        if kind == "comment":
            comments.append((pos, match.group()))
            pos = match.end()
            continue
        # lastgroup reports the last matched group, so a long bracket is "eq"
        # or "long" depending on the regex engine's bookkeeping.
        if kind in ("long", "eq"):
            closer = "]" + match.group("eq") + "]"
            close = source.find(closer, match.end(), end)
            if close < 0:
                raise LuauSyntaxError("unterminated long string or comment", *lines.locate(pos))
            stop_at = close + len(closer)
            text = source[pos:stop_at]
            if text.startswith("--"):
                comments.append((pos, text))
            else:
                tokens.append(("string", text, pos))
            pos = stop_at
            continue
        if kind == "interp":
            stop_at = _interp_end(source, pos, lines.braces)
            if stop_at < 0:
                raise LuauSyntaxError("unterminated interpolated string", *lines.locate(pos))
            tokens.append(("interp", source[pos:stop_at], pos))
            pos = stop_at
            continue
        text = match.group()
        if kind == "name" and text in KEYWORDS:
            kind = "keyword"
        tokens.append((kind, text, pos))
        pos = match.end()
    tokens.append(("eof", "<eof>", end))
    return tokens, comments


_SIMPLE_ESCAPE = {
    "n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v",
    "\\": "\\", '"': '"', "'": "'", "`": "`", "\n": "\n",
}
_ESCAPE = re.compile(r"\\(z\s*|x[0-9A-Fa-f]{2}|u\{[0-9A-Fa-f]+\}|[0-9]{1,3}|\r\n|.|\n)", re.DOTALL)


def string_value(text: str) -> str:
    """Decode a quoted or long-bracket string literal."""
    if text.startswith("["):
        width = text.index("[", 1) + 1
        body = text[width:-width]
        return body[1:] if body.startswith("\n") else body

    def replace(match: re.Match[str]) -> str:
        esc = match.group(1)
        if esc[0] == "z":
            return ""
        if esc[0] == "x" and len(esc) == 3:
            return chr(int(esc[1:], 16))
        if esc[0] == "u" and len(esc) > 1:
            code = int(esc[2:-1], 16)
            return chr(code) if code < 0x110000 else "\ufffd"
        if esc[0].isdigit():
            return chr(int(esc))
        return _SIMPLE_ESCAPE.get(esc, esc)

    return _ESCAPE.sub(replace, text[1:-1])
