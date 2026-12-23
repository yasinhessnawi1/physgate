"""Values a run's Python states outright, read from its text: the file is parsed and never run.

Only a value written out is taken: a number, a string, true, false or none, and lists, tuples and
dicts of these. A name stands for its value where the file gives it one such value, once, at its
top level. Anything else (a call, a sum, an attribute) is :data:`NOT_STATED`, so a reader sees
that the file does not state it, and never a value worked out for it.
"""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass
from typing import Final

from physgate.build.guide.writer.work import WorkError

#: The deepest a value may nest, and the most of a file that is parsed.
MAX_DEPTH = 20
MAX_BYTES = 1_000_000
#: The most values read for one name: lists that name each other can be small and stand for many.
MAX_VALUES = 100_000


class _NotStated:
    def __repr__(self) -> str:
        return "NOT_STATED"


NOT_STATED: Final = _NotStated()


@dataclass(frozen=True)
class Stated:
    """One value of a file, and the line it is written on."""

    value: object
    line: int


class Literals:
    """The values ``data``, a Python file, states at its top level."""

    def __init__(self, data: bytes, name: str) -> None:
        """Parse the file ``name``.

        Raises:
            WorkError: it is too large, or is not Python this version parses.
        """
        try:
            if len(data) > MAX_BYTES:
                msg = "too large"
                raise ValueError(msg)
            tree = ast.parse(data, filename=name)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            msg = f"the file {name} is not Python that can be read"
            raise WorkError(msg) from None
        self._given: dict[str, ast.expr] = {}
        self._left = MAX_VALUES
        bound: Counter[str] = Counter()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                bound[node.id] += 1
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                bound[node.name] += 1
            elif isinstance(node, ast.alias):
                bound[(node.asname or node.name).partition(".")[0]] += 1
        for line in tree.body:
            if isinstance(line, ast.Assign) and len(line.targets) == 1:
                target, value = line.targets[0], line.value
            elif isinstance(line, ast.AnnAssign) and line.value is not None:
                target, value = line.target, line.value
            else:
                continue
            # A name bound anywhere else as well may hold another value when it is used.
            if isinstance(target, ast.Name) and bound[target.id] == 1:
                self._given[target.id] = value

    def _read(self, node: ast.expr, depth: int = 0) -> object:
        self._left -= 1
        if depth > MAX_DEPTH or self._left < 0:
            return NOT_STATED
        if isinstance(node, ast.Constant):
            return NOT_STATED if isinstance(node.value, bytes | complex) else node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
            held = self._read(node.operand, depth + 1)
            if isinstance(held, bool) or not isinstance(held, int | float):
                return NOT_STATED
            return -held if isinstance(node.op, ast.USub) else held
        if isinstance(node, ast.Tuple | ast.List):
            return tuple(self._read(one, depth + 1) for one in node.elts)
        if isinstance(node, ast.Dict):
            keys = [NOT_STATED if one is None else self._read(one, depth + 1) for one in node.keys]
            if any(not isinstance(key, str | int | float) for key in keys):
                return NOT_STATED
            values = [self._read(one, depth + 1) for one in node.values]
            return dict(zip(keys, values, strict=True))
        if isinstance(node, ast.Name) and node.id in self._given:
            return self._read(self._given[node.id], depth + 1)
        return NOT_STATED

    def value(self, name: str) -> Stated | None:
        """What the file states ``name`` is; ``None`` where it gives it no one value."""
        self._left = MAX_VALUES
        node = self._given.get(name)
        return None if node is None else Stated(self._read(node), node.lineno)

    def rows(self, name: str) -> tuple[Stated, ...]:
        """Each entry of the list or tuple ``name``, on its own line."""
        self._left = MAX_VALUES
        node = self._given.get(name)
        if not isinstance(node, ast.List | ast.Tuple):
            return ()
        return tuple(Stated(self._read(one), one.lineno) for one in node.elts)
