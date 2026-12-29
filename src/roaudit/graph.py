"""Resolve static Luau imports without loading modules or following project paths."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path, PurePosixPath

from .syntax import nodes as n

CYCLE = dict(
    name="Circular module dependency",
    category="Structure",
    effort="medium",
    severity="warning",
    confidence="medium",
    description="An initialization-time require participates in a static cycle.",
    explanation="If both modules initialize through these imports, one may try to load a module still initializing. Inspect the module links.",
    fix="Extract shared definitions into an independent module or inject a dependency after initialization.",
    before="-- Inventory imports Prices\n-- Prices imports Inventory",
    after="-- Inventory and Prices both import Catalog\n-- Catalog imports neither",
    limitation="Static paths approximate the instance tree. Conditional and deferred loads are excluded. Execution is not proven.",
)


def logical(path: str) -> tuple[str, ...]:
    file = PurePosixPath(path)
    name = file.stem.removesuffix(".client").removesuffix(".server")
    return file.parent.parts + (() if name == "init" else (name,))


def mounts(project: Path, root: Path) -> list:
    """Read metadata only. Never open a file specified by $path."""
    if (
        project.parent.resolve() != root
        or project.is_symlink()
        or not project.is_file()
        or project.stat().st_size > 2_000_000
    ):
        raise ValueError("use a regular Rojo project file in the scan root (up to 2 MB)")
    return parse_mounts(project.read_bytes())


def parse_mounts(text: bytes) -> list:
    data = json.loads(text.decode("utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("tree"), dict):
        raise ValueError("expected a Rojo tree object")
    result = []
    stack = [(data["tree"], ())]
    while stack:
        node, prefix = stack.pop()
        if not isinstance(node, dict):
            raise ValueError("invalid instance in Rojo tree")
        if "$path" in node:
            raw = node["$path"]
            if isinstance(raw, dict):
                raw = raw.get("optional")
            if not isinstance(raw, str) or not raw or ":" in raw:
                raise ValueError("expected a relative Rojo $path")
            path = PurePosixPath(raw.replace("\\", "/"))
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("Rojo $path must stay inside the scan root")
            result.append((path.parts, prefix))
        stack.extend((child, prefix + (key,)) for key, child in node.items() if not key.startswith("$"))
    return result


class Index:
    def __init__(self, inputs: list[str], mappings: list | None, known: dict | None = None, rooted=True):
        """Place files pass their real instance names as known. A model file has no game root."""
        self.by_path = {}
        self.modules = defaultdict(list)
        self.mapped = mappings is not None or (known is not None and rooted)
        for path, names in (known or {}).items():
            self.by_path[path] = names
            self.modules[names].append(path)
        if known is not None:
            return
        for path in inputs:
            parts = PurePosixPath(path).parts
            if mappings is None:
                options = {logical(path)}
            else:
                options = {
                    dest + (logical("/".join(parts[len(src) :])) if len(src) < len(parts) else ())
                    for src, dest in mappings
                    if parts[: len(src)] == src
                }
            if len(options) == 1:
                self.by_path[path] = next(iter(options))
            for option in options:
                self.modules[option].append(path)

    def target(self, path, expr, changed):
        origin = self.by_path.get(path)
        if origin is None:
            return None
        if len(self.modules[origin]) != 1:
            origin = None  # Twins share a name, so only absolute paths are certain.
        key = self._key(origin, expr, changed, 0)
        choices = self.modules.get(key, [])
        if len(choices) != 1:
            return None
        name = choices[0]
        if name not in self.by_path or PurePosixPath(name).stem.endswith((".server", ".client", ".plugin")):
            return None
        return name

    def _key(self, origin, expr, changed, depth):
        if depth >= 48:
            return None
        expr = n.strip_parens(expr)
        if isinstance(expr, n.Name):
            local = expr.binding
            if local:
                if local.constant and local.init:
                    return self._key(origin, local.init, changed, depth + 1)
            elif expr.name not in changed:
                if expr.name == "script":
                    return origin
                if expr.name == "game" and self.mapped:
                    return ()
                if expr.name in ("workspace", "Workspace") and self.mapped:
                    return ("Workspace",)
        if isinstance(expr, n.String):
            raw = expr.value
            if raw.startswith("@self/") and origin is not None:
                key, raw = origin, raw[6:]
            elif raw.startswith("@game/") and self.mapped:
                key, raw = (), raw[6:]
            elif raw.startswith(("./", "../")) and origin:
                key = origin[:-1]
            else:
                return None
            for part in raw.split("/"):
                if part == "..":
                    if not key:
                        return None
                    key = key[:-1]
                elif part not in ("", "."):
                    key += (part,)
            return key
        if not isinstance(expr, (n.Member, n.Index, n.MethodCall)):
            return None
        base = self._key(origin, expr.object, changed, depth + 1)
        if base is None:
            return None
        if isinstance(expr, n.MethodCall):
            if expr.name == "GetService":
                if base or not self.mapped or len(expr.args) != 1:
                    return None
            elif expr.name != "WaitForChild" or len(expr.args) not in (1, 2):
                return None
            return base + (expr.args[0].value,) if isinstance(expr.args[0], n.String) else None
        if isinstance(expr, n.Index) and not isinstance(expr.key, n.String):
            return None
        part = expr.name if isinstance(expr, n.Member) else expr.key.value
        if part == "Parent":
            return base[:-1] if base else None
        return base + (part,)


def eager(call):
    child = call
    for parent in call.ancestors():
        if isinstance(parent, (n.If, n.IfExpr, n.Function, *n.LOOPS)):
            return False
        if isinstance(parent, n.Binary) and parent.op in ("or", "and") and child is parent.right:
            return False
        child = parent
    return True


def cyclic_edges(edges):
    """Iterative Kosaraju traversal. Long dependency chains need no recursion."""
    forward, reverse = defaultdict(list), defaultdict(list)
    for edge in edges:
        if edge["eager"]:
            a, b = edge["source"], edge["target"]
            forward[a].append(b)
            reverse[b].append(a)
    seen, order = set(), []
    for key in list(forward):
        if key in seen:
            continue
        stack = [(key, False)]
        while stack:
            node, done = stack.pop()
            if done:
                order.append(node)
            elif node not in seen:
                seen.add(node)
                stack.append((node, True))
                stack.extend((target, False) for target in forward[node] if target not in seen)
    component = {}
    for key in reversed(order):
        if key not in component:
            stack = [key]
            while stack:
                node = stack.pop()
                if node not in component:
                    component[node] = key
                    stack.extend(reverse[node])
    for edge in edges:
        if edge["eager"] and component[edge["source"]] == component[edge["target"]]:
            yield edge
