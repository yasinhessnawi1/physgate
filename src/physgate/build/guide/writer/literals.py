"""Values a run's Python states outright, read from its text: the file is parsed and never run.

Only a value written out is taken: a number, a string, true, false or none, and lists, tuples and
dicts of these. A name stands for its value where the file gives it one such value, once, at its
top level. Anything else (a call, a sum, an attribute) is :data:`NOT_STATED`, so a reader sees
that the file does not state it, and never a value worked out for it.

A list or a dict the file may change after it wrote it out is not stated either: one an entry of
which is set, one a method that changes it is called on, itself or by another name it goes by,
and one handed to code that is not in the file. So is every name a later ``import *`` may set.
"""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass
from typing import Final, Literal

from physgate.build.guide.writer.work import WorkError

#: The deepest a value may nest, and the most of a file that is parsed.
MAX_DEPTH = 20
MAX_BYTES = 1_000_000
#: The most values read for one name: lists that name each other can be small and stand for many.
MAX_VALUES = 100_000


#: The methods that change a list, a dict or a set in place.
_CHANGES = frozenset(
    [
        "add",
        "append",
        "clear",
        "difference_update",
        "discard",
        "extend",
        "insert",
        "intersection_update",
        "pop",
        "popitem",
        "remove",
        "reverse",
        "setdefault",
        "sort",
        "symmetric_difference_update",
        "update",
        "__setitem__",
        "__delitem__",
        "__iadd__",
        "__ior__",
    ]
)
#: What only reads what it is given, and what gives the same entries back.
_READS = frozenset(
    [
        "abs",
        "all",
        "any",
        "bool",
        "dict",
        "float",
        "frozenset",
        "int",
        "isinstance",
        "len",
        "list",
        "max",
        "min",
        "print",
        "range",
        "repr",
        "round",
        "set",
        "str",
        "sum",
        "tuple",
        "type",
    ]
)
_GIVES = frozenset(["enumerate", "filter", "iter", "map", "next", "reversed", "sorted", "zip"])
_GIVEN_BY = frozenset({"get", "items", "values"})
#: What can set any name of the file.
_ANY = frozenset({"exec", "eval", "globals", "locals", "vars", "setattr", "delattr"})


class _NotStated:
    def __repr__(self) -> str:
        return "NOT_STATED"


NOT_STATED: Final = _NotStated()


@dataclass(frozen=True)
class Stated:
    """One value of a file, and the line it is written on."""

    value: object
    line: int


#: How a name's value is met in another: it is that value, one of the entries of it, or an entry
#: of the other.
_Met = Literal["itself", "its entry", "in the other"]
_Held = set[tuple[str, _Met]]


def _entry_of(held: _Held) -> _Held:
    return {(name, met if met == "in the other" else "its entry") for name, met in held}


def _put_in(held: _Held) -> _Held:
    return {(name, met if met == "its entry" else "in the other") for name, met in held}


def _same(node: ast.AST | None) -> _Held:  # noqa: PLR0911 - one line for each kind of expression
    """The names whose value ``node`` may be or share something with, and how."""
    if isinstance(node, ast.Name):
        return {(node.id, "itself")}
    if isinstance(node, ast.Starred | ast.NamedExpr):
        return _same(node.value)
    if isinstance(node, ast.Subscript | ast.Attribute):
        return _entry_of(_same(node.value))
    if isinstance(node, ast.IfExp):
        return _same(node.body) | _same(node.orelse)
    if isinstance(node, ast.BoolOp):
        return set().union(*map(_same, node.values))
    if isinstance(node, ast.List | ast.Tuple | ast.Set):
        return _put_in(set().union(*map(_same, node.elts)))
    if isinstance(node, ast.Dict):
        return _put_in(set().union(*map(_same, node.values)))
    if isinstance(node, ast.ListComp | ast.SetComp | ast.GeneratorExp):
        return _put_in(_same(node.elt))
    if isinstance(node, ast.DictComp):
        return _put_in(_same(node.value))
    given: list[ast.expr] = []
    if isinstance(node, ast.BinOp):
        given = [node.left, node.right]
    elif isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in _GIVES | _READS:
            given = node.args
        elif isinstance(node.func, ast.Attribute) and node.func.attr in _GIVEN_BY:
            given = [node.func.value]
    return _entry_of(set().union(*map(_same, given)))


class _Changes(ast.NodeVisitor):
    """Which names of a file may stand for a value the file changes after it was written out.

    Names are told apart by their spelling alone, whatever function they are in, so a name may be
    called changed that is not.
    """

    def __init__(self, tree: ast.Module) -> None:
        #: The names whose value is changed itself, and those of whose entries one is.
        self.itself: set[str] = set()
        self.entries: set[str] = set()
        self.any = False
        #: The last line an ``import *`` stands on.
        self.starred = 0
        self._functions = {
            one.name: [a.arg for a in (*one.args.posonlyargs, *one.args.args)]
            for one in ast.walk(tree)
            if isinstance(one, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        #: What each name may share something with.
        self._shares: dict[str, _Held] = {}
        self.visit(tree)
        left = [(name, False) for name in self.itself] + [(name, True) for name in self.entries]
        while left:
            name, in_entry = left.pop()
            for other, met in self._shares.get(name, set()):
                if met == "in the other":
                    # What is put into a list is not changed when the list is given another entry.
                    ways = [False, True] if in_entry else []
                else:
                    ways = [in_entry or met == "its entry"]
                for deep in ways:
                    into = self.entries if deep else self.itself
                    if other not in into:
                        into.add(other)
                        left.append((other, deep))

    def _change(self, held: _Held) -> None:
        for name, met in held:
            (self.entries if met == "its entry" else self.itself).add(name)

    def _hand_out(self, held: _Held) -> None:
        """Code that is not in the file may change any of it."""
        self._change(held)
        self.entries |= {name for name, _ in held}

    def _share(self, into: _Held, held: _Held) -> None:
        for name, _ in into:
            self._shares.setdefault(name, set()).update(held)

    def _bind(self, target: ast.AST, held: _Held) -> None:
        for one in ast.walk(target):
            if isinstance(one, ast.Name) and isinstance(one.ctx, ast.Store):
                self._share({(one.id, "itself")}, held)

    def visit_Assign(self, node: ast.Assign) -> None:  # noqa: N802 - the visitor's own name
        for target in node.targets:
            self._bind(target, _same(node.value))
            if isinstance(target, ast.Subscript | ast.Attribute):
                # What is put into another value can be changed through it.
                self._share(_same(target), _put_in(_same(node.value)))
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:  # noqa: N802
        self._bind(node.target, _same(node.value))
        self.generic_visit(node)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:  # noqa: N802
        self._bind(node.target, _same(node.value))
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:  # noqa: N802
        self._bind(node.target, _entry_of(_same(node.iter)))
        self.generic_visit(node)

    def visit_comprehension(self, node: ast.comprehension) -> None:
        self._bind(node.target, _entry_of(_same(node.iter)))
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:  # noqa: N802
        self._change(_same(node.target))
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:  # noqa: N802
        if not isinstance(node.ctx, ast.Load):
            self._change(_same(node.value))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:  # noqa: N802
        if any(one.name == "*" for one in node.names):
            self.starred = max(self.starred, node.lineno)

    def visit_Name(self, node: ast.Name) -> None:  # noqa: N802
        self.any = self.any or node.id in _ANY

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        func = node.func
        named: list[tuple[str | None, ast.expr]] = [(None, one) for one in node.args]
        named += [(one.arg, one.value) for one in node.keywords]
        name = func.id if isinstance(func, ast.Name) else None
        if isinstance(func, ast.Attribute) and func.attr in _CHANGES:
            self._change(_same(func.value))
            for _, given in named:
                self._share(_same(func.value), _put_in(_same(given)))
        elif name is not None and name in self._functions:
            taken = self._functions[name]
            for at, (key, given) in enumerate(named):
                into = key if key is not None else taken[at] if at < len(taken) else None
                if into is None or isinstance(given, ast.Starred):
                    self._hand_out(_same(given))
                else:
                    self._share({(into, "itself")}, _same(given))
        elif name not in _READS | _GIVES:
            for _, given in named:
                self._hand_out(_same(given))
        self.generic_visit(node)


def _fixed(node: ast.AST | None) -> bool:
    """Whether nothing can change the value ``node`` writes out; a name answers for itself."""
    if isinstance(node, ast.Tuple):
        return all(_fixed(one) for one in node.elts)
    return not isinstance(node, ast.List | ast.Dict | ast.Set)


def _may_change(name: str, value: ast.expr, changes: _Changes) -> bool:
    """Whether the file may change the value it writes out for ``name``."""
    if name in changes.itself and not _fixed(value):
        return True
    held: list[ast.expr] = []
    if isinstance(value, ast.List | ast.Tuple):
        held = value.elts
    elif isinstance(value, ast.Dict):
        held = value.values
    return name in changes.entries and not all(map(_fixed, held))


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
            elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
                bound[node.name] += 1
            elif isinstance(node, ast.MatchMapping) and node.rest:
                bound[node.rest] += 1
        changes = _Changes(tree)
        self._changed: set[str] = set()
        for line in tree.body:
            if isinstance(line, ast.Assign) and len(line.targets) == 1:
                target, value = line.targets[0], line.value
            elif isinstance(line, ast.AnnAssign) and line.value is not None:
                target, value = line.target, line.value
            else:
                continue
            if not isinstance(target, ast.Name):
                continue
            # A name bound anywhere else as well may hold another value when it is used.
            if (
                bound[target.id] > 1
                or changes.any
                or line.lineno <= changes.starred
                or _may_change(target.id, value, changes)
            ):
                self._changed.add(target.id)
            else:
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

    def changed(self, name: str) -> bool:
        """Whether the file writes a value out for ``name`` and may give it another one."""
        return name in self._changed

    def rows(self, name: str) -> tuple[Stated, ...]:
        """Each entry of the list or tuple ``name``, on its own line."""
        self._left = MAX_VALUES
        node = self._given.get(name)
        if not isinstance(node, ast.List | ast.Tuple):
            return ()
        return tuple(Stated(self._read(one), one.lineno) for one in node.elts)
