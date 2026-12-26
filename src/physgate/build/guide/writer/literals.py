"""Values a run's Python states outright, read from its text: the file is parsed and never run.

Only a value written out is taken: a number, a string, true, false or none, and lists, tuples and
dicts of these. A name stands for its value where the file gives it one such value, once, at its
top level. Anything else (a call, a sum, an attribute) is :data:`NOT_STATED`, so a reader sees
that the file does not state it, and never a value worked out for it.

A name bound more than once has no one value. A list, a dict or a set may also be changed where it
stands, in more ways than anybody can list, so nothing here looks for a change. Such a value is
stated only where **every** use of its name in the file is one of a few that can only read it
(:meth:`_Uses.only_read`), whatever function the use is in. A use that is not one of them,
harmless or not, leaves the value not stated. A file that can reach its own names by their text
(``exec``, ``globals``, ``sys.modules``, an ``import *``) states nothing at all.

Another file of the run may import a value and change it, so every Python file of the run is held
to the same rule for the names it takes from others (:class:`Others`).
"""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Final

from physgate.build.guide.writer.work import Work, WorkError

#: The deepest a value may nest, and the most of a file that is parsed.
MAX_DEPTH = 20
MAX_BYTES = 1_000_000
#: The most values read for one name: lists that name each other can be small and stand for many.
MAX_VALUES = 100_000

#: Functions that read what they are given and give back nothing that can change it. They are met
#: only where the entries are fixed, so an entry they hand on is harmless too.
_READERS = frozenset(
    {
        "all",
        "any",
        "bool",
        "dict",
        "enumerate",
        "len",
        "list",
        "max",
        "min",
        "print",
        "set",
        "sorted",
        "str",
        "sum",
        "tuple",
        "zip",
    }
)
#: Methods of a dict or a list that only read it.
_READING_METHODS = frozenset({"count", "get", "index", "items", "keys", "values"})
#: Names that reach the file's own names by their text, or change what a built-in name means.
_REACHES = frozenset(
    {
        "__builtins__",
        "compile",
        "delattr",
        "eval",
        "exec",
        "globals",
        "locals",
        "setattr",
        "vars",
    }
)
_REACHING_ATTRIBUTES = frozenset({"__dict__", "__globals__", "f_globals", "f_locals"})
_REACHING_MODULES = frozenset({"__main__", "builtins", "gc", "inspect", "runpy"})


class _NotStated:
    def __repr__(self) -> str:
        return "NOT_STATED"


NOT_STATED: Final = _NotStated()


@dataclass(frozen=True)
class Stated:
    """One value of a file, and the line it is written on."""

    value: object
    line: int


def _fixed(node: ast.AST | None) -> bool:
    """Whether nothing can change the value ``node`` writes out; a name answers for itself."""
    if isinstance(node, ast.Tuple):
        return all(_fixed(one) for one in node.elts)
    return not isinstance(
        node, ast.List | ast.Dict | ast.Set | ast.ListComp | ast.DictComp | ast.SetComp
    )


def _entries(node: ast.expr) -> list[ast.expr] | None:
    """What a list, a dict or a set holds; ``None`` where an entry is itself one of these."""
    held: list[ast.expr | None] = []
    if isinstance(node, ast.List | ast.Set):
        held = [*node.elts]
    elif isinstance(node, ast.Dict):
        held = [*node.keys, *node.values]
    else:
        return None
    kept = [one for one in held if one is not None and _fixed(one)]
    return kept if len(kept) == len(held) else None


class _Uses:
    """Every use of every name of a file, each with what it stands in."""

    def __init__(self, tree: ast.Module, own: str) -> None:
        self._within: dict[ast.AST, ast.AST] = {}
        self._of: dict[str, list[ast.Name]] = {}
        #: The same of every attribute, by its own name: another file's value is met as one.
        self._attributes: dict[str, list[ast.Attribute]] = {}
        #: What each name brought in from another file is called there, and the files named.
        self.taken: list[tuple[str, str]] = []
        self.modules: set[str] = set()
        #: The words of every call that changes where modules are looked for: names of folders.
        self.looks_in: set[str] = set()
        #: How often each name is given a value, in whatever scope.
        self.bound: Counter[str] = Counter()
        #: Whether the file can reach its names in a way that is not by their name.
        self.reaches = False
        #: Whether it imports a file by a name it works out: any file may then be meant. That gives
        #: it a module and changes nothing, so what it does with the module is what counts.
        self.imports_any = False
        #: The names asked for by ``getattr``; ``None`` for one that is worked out.
        self.asked: set[str | None] = set()
        self._importers: set[ast.AST] = set()
        for node in ast.walk(tree):
            for inner in ast.iter_child_nodes(node):
                self._within[inner] = node
            self._note(node, own)
        for name in ("__import__", "import_module", "importlib"):
            if any(self._importer(one) not in self._importers for one in self._of.get(name, [])):
                self.reaches = True
        for one in self._of.get("sys", []):
            within = self._within[one]
            if not isinstance(within, ast.Attribute) or within.attr == "modules":
                self.reaches = True

    def _importer(self, use: ast.Name) -> ast.AST:
        """What is called where ``use`` names an import: itself, or its ``import_module``."""
        return self._within[use] if use.id == "importlib" else use

    def _called(self, node: ast.Call, own: str) -> None:
        said = ast.unparse(node.func)
        asked = node.args[0] if node.args else None
        text = asked.value if isinstance(asked, ast.Constant) else None
        if said.startswith("sys.path."):
            self.looks_in |= {
                part
                for one in ast.walk(node)
                if isinstance(one, ast.Constant) and isinstance(one.value, str)
                for part in one.value.split("/")
            }
        elif said in ("__import__", "import_module", "importlib.import_module"):
            self._importers.add(node.func)
            if isinstance(text, str):
                self.modules.update(text.split("."))
                self.reaches = self.reaches or bool(
                    set(text.split(".")) & (_REACHING_MODULES | {own, "sys", "importlib"})
                )
            else:
                self.imports_any = True
        elif said == "getattr":
            named = node.args[1] if len(node.args) > 1 else None
            text = named.value if isinstance(named, ast.Constant) else None
            self.asked.add(text if isinstance(text, str) else None)

    def _note(self, node: ast.AST, own: str) -> None:
        if isinstance(node, ast.Name):
            self.reaches = self.reaches or node.id in _REACHES
            if isinstance(node.ctx, ast.Load):
                self._of.setdefault(node.id, []).append(node)
            else:
                self.bound[node.id] += 1
        elif isinstance(node, ast.Attribute):
            self.reaches = self.reaches or node.attr in _REACHING_ATTRIBUTES
            self._attributes.setdefault(node.attr, []).append(node)
        elif isinstance(node, ast.Call):
            self._called(node, own)
        elif isinstance(node, ast.arg):
            self.bound[node.arg] += 1
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            self.bound[node.name] += 1
        elif isinstance(node, ast.Import | ast.ImportFrom):
            self._import(node, own)
        elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
            self.bound[node.name] += 1
        elif isinstance(node, ast.MatchMapping) and node.rest:
            self.bound[node.rest] += 1

    def _import(self, node: ast.Import | ast.ImportFrom, own: str) -> None:
        of = [one.name for one in node.names]
        if isinstance(node, ast.ImportFrom):
            self.taken += [(one.name, one.asname or one.name) for one in node.names]
        whole = of if isinstance(node, ast.Import) else [node.module or "", *of]
        for one in node.names:
            name = (one.asname or one.name).partition(".")[0]
            self.bound[name] += 1
            if one.name == "sys" and name != "sys":
                self.reaches = True
        self.modules.update(part for one in whole for part in one.split("."))
        # A file that imports itself holds its own lists under a second name.
        if any(part in _REACHING_MODULES | {own, "*"} for one in whole for part in one.split(".")):
            self.reaches = True
        if isinstance(node, ast.ImportFrom) and node.module == "sys" and "modules" in of:
            self.reaches = True
        # Of importlib only ``import_module`` is known here, by its own name.
        if isinstance(node, ast.ImportFrom) and node.module == "importlib":
            self.reaches = self.reaches or of != ["import_module"] or bool(node.names[0].asname)
        elif any("importlib" in one.split(".") for one in whole):
            plain = isinstance(node, ast.Import) and all(
                one.name == "importlib" and one.asname is None
                for one in node.names
                if "importlib" in one.name
            )
            self.reaches = self.reaches or not plain

    def only_read(self, name: str) -> bool:
        """Whether every use of ``name``, a list or a dict of fixed entries, can only read it."""
        return all(self._only_reads(one) for one in self._of.get(name, []))

    def changes(self, name: str, own: str, *, fixed: bool) -> bool:
        """Whether this file may change the value the file ``own`` gives ``name``.

        A value that is ``fixed`` can only be given anew; a list can also change where it stands.
        """
        met = self._attributes.get(name, [])
        may_mean = own in self.modules or self.imports_any
        if may_mean and any(not isinstance(one.ctx, ast.Load) for one in met):
            return True
        met = [one for one in met if isinstance(one.ctx, ast.Load)]
        if fixed:
            return False
        if may_mean and self.asked & {name, None}:
            return True
        called = {here for there, here in self.taken if there == name}
        # What ``import *`` brings in is met by its own name.
        called |= {name} if any(there == "*" for there, _ in self.taken) else set()
        return not (all(map(self._only_reads, met)) and all(map(self.only_read, called)))

    def _only_reads(self, use: ast.expr) -> bool:
        """Whether one use of a list or a dict of fixed entries can only read it.

        An entry that is fixed may go anywhere. The list itself may not: not to a name, a
        function of the file, a default, a class or a return.
        """
        within = self._within[use]
        match within:
            case ast.Subscript(value=value, ctx=ast.Load()):
                return value is use and not isinstance(within.slice, ast.Slice)
            case ast.For(iter=over) | ast.comprehension(iter=over):
                return over is use
            case ast.Compare():
                return True
            case ast.Starred(ctx=ast.Load()):
                return True
            case ast.Call(func=ast.Name(id=reader)):
                return reader in _READERS and not self.bound[reader] and use in within.args
            case ast.Attribute(attr=method, ctx=ast.Load()):
                call = self._within[within]
                return (
                    method in _READING_METHODS
                    and isinstance(call, ast.Call)
                    and call.func is within
                )
        return False


class Others:
    """The Python files of a run, by what each may do to the values of another."""

    def __init__(self, work: Work) -> None:
        """Parse every Python file of ``work``; one that is not Python runs nowhere either."""
        self._uses: dict[str, _Uses] = {}
        self._beside: dict[str, list[_Uses]] = {}
        for name in work.names:
            if not name.endswith(".py"):
                continue
            try:
                data = work.read(name)
                if len(data) <= MAX_BYTES:
                    self._uses[name] = _Uses(ast.parse(data), PurePosixPath(name).stem)
            except (WorkError, SyntaxError, ValueError, RecursionError, MemoryError):
                continue

    @classmethod
    def of(cls, work: Work) -> Others:
        """The one reading of ``work``, made when it is first asked for."""
        held = work.worked_out.get("literals")
        if not isinstance(held, cls):
            held = work.worked_out["literals"] = cls(work)
        return held

    def _may_mean(self, file: str, own: str) -> bool:
        """Whether ``file`` may mean ``own`` by its name, where another file has that name too.

        Two folders of a run may each hold a ``params.py``. A file that finds one of the others in
        its own folder, or in one it adds to where it looks, and does not add ``own``'s, means the
        other. So does its whole folder: a file beside it may be what says where to look.
        """
        here, there, stem = (
            PurePosixPath(file).parent, PurePosixPath(own).parent, PurePosixPath(own).stem,
        )  # fmt: skip
        looks_in = {
            one
            for name, uses in self._uses.items()
            if PurePosixPath(name).parent == here
            for one in uses.looks_in
        }

        def found(folder: PurePosixPath) -> bool:
            return folder == here or folder.name in looks_in

        dotted = there.name in self._uses[file].modules
        return (
            dotted
            or found(there)
            or not any(
                found(PurePosixPath(name).parent)
                for name in self._uses
                if name != own and PurePosixPath(name).stem == stem
            )
        )

    def change(self, name: str, own: str, *, fixed: bool) -> bool:
        """Whether a file other than ``own`` may change what ``own`` gives ``name``."""
        others = self._beside.get(own)
        if others is None:
            others = self._beside[own] = [
                uses
                for file, uses in self._uses.items()
                if file != own and self._may_mean(file, own)
            ]
        stem = PurePosixPath(own).stem
        if any(uses.reaches and (stem in uses.modules or uses.imports_any) for uses in others):
            return True
        # A name may be handed on under another one.
        names, more = {name}, {name}
        while more:
            more = {here for uses in others for there, here in uses.taken if there in names} - names
            names |= more
        return any(uses.changes(one, stem, fixed=fixed) for uses in others for one in names)


class Literals:
    """The values ``data``, a Python file, states at its top level."""

    def __init__(self, data: bytes, name: str, work: Work | None = None) -> None:
        """Parse the file ``name``; ``work`` is the run it is one of, whose files may change it.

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
        uses = _Uses(tree, PurePosixPath(name).stem)
        # The file itself may be what it imports by a name it works out.
        reaches = uses.reaches or uses.imports_any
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
            stated = uses.bound[target.id] == 1 and not reaches
            if stated and not _fixed(value):
                stated = _entries(value) is not None and uses.only_read(target.id)
            if stated and work is not None:
                stated = not Others.of(work).change(target.id, name, fixed=_fixed(value))
            if stated:
                self._given[target.id] = value
            else:
                self._changed.add(target.id)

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
