"""Luau lexer, parser and AST. Has no knowledge of Roblox or of any rule."""

from .lexer import LuauSyntaxError
from .parser import parse

__all__ = ["LuauSyntaxError", "parse"]
