"""The raw arm is called from one function of the round, and from nowhere else.

Every session of a baseline round's entry starts in ``session_of``: a fresh entry's first, the
one a round runs again after a kill, a wait or the machine's end, and the one session of a once
more. That function asks, before it writes the session's line or makes its place, whether the
entry has had no session at all or the one before it is proved to have shown nothing; so a path
that reached the arm any other way would start a session nobody asked that of.

These rows read the source as it is written, so they fail on a second way to the arm whether or
not any row happens to drive it. The first five read the round's module alone:

- the arm is called once, in ``session_of``, and is handed on only by the two functions on the
  way there; the round's own state holds no arm;
- ``session_of`` asks for the proof before its first write, and is itself called from one place.

The rest hold the rule over every module of the package (:func:`violations`), from each module's
syntax tree and from what it imports. A second caller needs one of the arm's entries in its
hands (``run_raw``, ``run_session``, or ``_run`` and ``_session`` beneath them) or the door
itself, and there are only so many ways to come by one; each is closed where it would be written:

- **by importing it.** Outside the arm's own module, the names imported from it are the ones in
  a table, module by module, each under its own name: ``run_raw`` by the round's module,
  ``run_session`` by the authoring session (one session that is no round's entry and measures
  nothing), and no entry by any other. Imports are resolved first, so a relative one is the
  same import. No entry is imported from a module that got it from the arm's, and nothing in
  the package is imported by a star, which would bring an entry along unnamed.
- **through the module that holds it.** Nobody binds the arm's module, the package it lies in,
  or the round's module as an object, by either form of import; no attribute named for an entry
  or for the door is read anywhere (``_run`` and ``_session`` are common names for an object's
  own field, so those two are read off ``self`` and nothing else); and no chain of attributes
  walks from a package to either module.
- **under another name.** The round's module names ``run_raw`` once, as the default of the
  round's parameter, so it is never bound again there; the authoring session names
  ``run_session`` only to call it. ``session_of`` is named once, where ``_one_trial`` calls it,
  and ``_one_trial`` once, where ``run_baseline`` calls it; neither is named in any other module.
- **by a name put together at run time.** This cannot be found by looking for the name, since
  the name is nowhere in the source, and no row here scans strings for it. What is refused is
  the computing: no module of the package calls or names ``globals``, ``locals``, ``eval``,
  ``exec``, ``__import__`` or ``import_module``, reads a function's ``__globals__``,
  ``__kwdefaults__`` or ``__builtins__``, or names ``vars`` other than to call it on one object
  (the package had none of these when the rule was written, and two calls of ``vars`` on a
  record). ``importlib`` and its loading parts, ``runpy``, ``builtins`` and ``sys.modules`` are
  used by the modules listed, which ask where a module's file lies, and by no other. ``getattr``
  with a computed name is left alone, as it is used some forty times on records: it needs an
  object that holds an entry, and only the two modules' objects do, which nobody has.

What these rows cannot see: a caller outside the package (a script, a test, a hook); a module
loaded by hand in the modules allowed ``importlib``; an object's ``__dict__`` or a
``getattr`` by a computed name on something that came to hold an entry by a way not listed
here; and a second ``arm`` handed in by whoever calls ``run_baseline``, which is the parameter
doing what it is for.
"""

from __future__ import annotations

import ast
import textwrap
from collections.abc import Iterator, Mapping
from functools import cache
from pathlib import Path, PurePosixPath

import pytest

SRC = Path(__file__).resolve().parents[4] / "src" / "physgate"
RAW_FILE = "evaluation/per_role/arms/raw.py"
ROUND_FILE = "evaluation/baseline/runner.py"
AUTHORING_FILE = "evaluation/per_role/author_session.py"
RUNNER = SRC / ROUND_FILE
DOOR = "session_of"
#: The functions the arm passes through on its way to the door, outermost first.
WAY = ("run_baseline", "_one_trial", DOOR)


def _tree() -> ast.Module:
    return ast.parse(RUNNER.read_text())


def _functions(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    return {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}


def _owner(tree: ast.Module, target: ast.AST) -> str:
    """The outermost function of the module that holds ``target``."""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.ClassDef) and any(
            inner is target for inner in ast.walk(node)
        ):
            return node.name
    return "<module>"


def _calls_of(tree: ast.Module, name: str) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == name)
            or (isinstance(node.func, ast.Attribute) and node.func.attr == name)
        )
    ]


def test_the_arm_is_called_once_in_the_round_s_module_and_that_is_in_the_door() -> None:
    tree = _tree()
    calls = _calls_of(tree, "arm")
    assert [_owner(tree, call) for call in calls] == [DOOR]


def test_the_arm_is_named_only_on_the_way_to_the_door() -> None:
    tree = _tree()
    functions = _functions(tree)
    # A parameter of the three functions on the way, and of no other.
    takes = sorted(
        name
        for name, node in functions.items()
        if any(arg.arg == "arm" for arg in (*node.args.args, *node.args.kwonlyargs))
    )
    assert takes == sorted(WAY)
    # Read only to be called (in the door) or handed to the next function on the way.
    (called,) = _calls_of(tree, "arm")
    handed = {
        id(arg): call.func.id
        for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
        for arg in (*call.args, *(keyword.value for keyword in call.keywords))
    }
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Name) and node.id == "arm"):
            continue
        assert isinstance(node.ctx, ast.Load), "the arm is never bound again"
        if node is called.func:
            continue
        assert handed.get(id(node)) in WAY[1:], f"line {node.lineno}"
        assert _owner(tree, node) in WAY[:2], f"line {node.lineno}"
    # Never kept on anything: no attribute named for it is read, set or called.
    kept = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "arm"]
    assert kept == []
    round_state = next(
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "_Round"
    )
    fields = [
        node.target.id
        for node in round_state.body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    ]
    assert "arm" not in fields and "ledger" in fields


def test_the_door_asks_for_the_proof_before_it_writes_or_makes_anything() -> None:
    tree = _tree()
    door = _functions(tree)[DOOR]
    asked = [
        call.lineno for call in _calls_of(tree, "_proved_before") if _owner(tree, call) == DOOR
    ]
    assert len(asked) == 1
    # Everything the door writes, makes or calls a session with comes after the question.
    later = {
        "add": "the session's line",
        "trial_place": "the trial's place",
        "write_new": "the cap",
        "arm": "the session",
        "mkdir": "the harness directory",
    }
    for name, what in later.items():
        lines = [call.lineno for call in _calls_of(tree, name) if _owner(tree, call) == DOOR]
        assert lines, what
        assert min(lines) > asked[0], what
    # And it is the door's own statement, not one inside a branch that may be passed over.
    own = [
        node
        for node in door.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "_proved_before"
    ]
    assert len(own) == 1


def test_the_proof_is_asked_of_the_one_predicate_whichever_ledger_it_is_read_from() -> None:
    tree = _tree()
    asked = sorted({_owner(tree, call) for call in _calls_of(tree, "nothing_shown")})
    # The round's own ledger, and the earlier round's for a once more.
    assert asked == ["_linked_proof", "_proved_before"]
    linked = sorted({_owner(tree, call) for call in _calls_of(tree, "_linked_proof")})
    # Before a once more's round is made, and again where its session starts.
    assert linked == ["_proved_before", "rerun_link"]


def test_the_door_is_reached_from_one_place_and_that_from_the_round_alone() -> None:
    tree = _tree()
    assert [_owner(tree, call) for call in _calls_of(tree, DOOR)] == ["_one_trial"]
    assert [_owner(tree, call) for call in _calls_of(tree, "_one_trial")] == ["run_baseline"]


# ------------------------------------------------ the rule over every module of the package

RAW = "physgate.evaluation.per_role.arms.raw"
ARMS = "physgate.evaluation.per_role.arms"
ROUND = "physgate.evaluation.baseline.runner"
#: The modules that hold an entry or the door, and the package a module of them is taken from.
WHOLE = {
    RAW: "the raw arm's module",
    ARMS: "the package the raw arm's module lies in",
    ROUND: "the round's module",
}

#: What each module imports from the raw arm's module, each under its own name. Exact: a name
#: more or a name fewer in any module is a difference, and so is a module not listed.
IMPORTED: Mapping[str, tuple[str, ...]] = {
    ROUND_FILE: (
        "RawArmError",
        "RawSetup",
        "clean_left_session",
        "held_out_but",
        "held_out_seen",
        "hold_tools",
        "run_raw",
        "withheld_halt",
    ),
    AUTHORING_FILE: ("RawSetup", "WATCH_FAILURES", "run_session"),
    "evaluation/per_role/arms/compare.py": ("canaries_sha256", "raw_bound_values"),
    "evaluation/per_role/assemble.py": ("WATCH_FAILURES",),
    "evaluation/per_role/cli.py": ("RawSetup",),
}

#: The arm's entries: the two that are named, and the two beneath them.
ENTRIES = ("run_raw", "run_session", "_run", "_session")
#: The door and the one function that calls it.
DOORS = (DOOR, "_one_trial")
#: Attribute names read nowhere; ``_run`` and ``_session`` are read off ``self`` alone.
NEVER_AN_ATTRIBUTE = ("run_raw", "run_session", *DOORS)
ONLY_OFF_SELF = ("_run", "_session")
#: The names that turn a string made at run time into a name of the program.
COMPUTING = ("globals", "locals", "eval", "exec", "__import__", "import_module")
#: The attributes that hand out a function's module, or the default it was given.
REACHING = ("__globals__", "__kwdefaults__", "__builtins__", "__import__", "import_module")
#: The modules that load by a string, and the modules of the package that use them, each to
#: ask where a module's file lies or whether there is one: none of them is on the evaluation
#: path, and a module that joins them is looked at before it is listed.
LOADERS = ("importlib", "importlib.util", "importlib.machinery", "runpy", "builtins")
ASK_WHERE = ("build/drawings/run.py", "hooks/sentinel.py", "series/writer.py")

# The words each kind of violation is said in; a row for one way in looks for its words.
NOT_IN_THE_TABLE = "from the raw arm's module, and the table lists"
BY_A_STAR = "imports by a star"
WHOLE_MODULE = "as an object"
AT_SECOND_HAND = "from a module that is not the raw arm's"
AS_AN_ATTRIBUTE = "reads an attribute named"
A_CHAIN = "walks by attributes to"
OUTSIDE_ITS_MODULE = "outside the module that may"
NOT_ONCE = "and it is named once"
ONLY_CALLED = "other than to call it"
COMPUTES_A_NAME = "computes a name"


def _module(rel: str) -> tuple[str, list[str]]:
    """A file's dotted name, and the package its relative imports start from."""
    parts = ["physgate", *PurePosixPath(rel).with_suffix("").parts]
    if parts[-1] == "__init__":
        parts.pop()
        return ".".join(parts), parts
    return ".".join(parts), parts[:-1]


def _from(node: ast.ImportFrom, package: list[str]) -> str:
    """The module an import takes its names from, a relative one resolved."""
    if not node.level:
        return node.module or ""
    home = package[: len(package) - (node.level - 1)]
    return ".".join([*home, *([node.module] if node.module else [])])


def _last(node: ast.expr) -> str | None:
    """The last name of an expression that is a name or a chain of attributes."""
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else None


def _top(tree: ast.Module) -> dict[int, str]:
    """For every node inside a top-level function or class, that function's name."""
    return {
        id(inner): node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        for inner in ast.walk(node)
    }


def _imports(rel: str, tree: ast.Module) -> Iterator[str]:
    """What a module's imports bring that the rule refuses, and what it takes from the arm."""
    _, package = _module(rel)
    taken: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in WHOLE:
                    yield f"{rel} line {node.lineno}: binds {WHOLE[alias.name]} {WHOLE_MODULE}"
                if alias.name in LOADERS and rel not in ASK_WHERE:
                    yield (
                        f"{rel} line {node.lineno}: {COMPUTES_A_NAME}, or may: it imports "
                        f"``{alias.name}``, which loads a module by a string"
                    )
        elif isinstance(node, ast.ImportFrom):
            base = _from(node, package)
            inside = base == "physgate" or base.startswith("physgate.")
            for alias in node.names:
                said = alias.name if alias.asname is None else f"{alias.name} as {alias.asname}"
                if base == RAW:
                    taken.append(said)
                elif alias.name in (*ENTRIES, *DOORS) and inside:
                    yield (
                        f"{rel} line {node.lineno}: imports ``{alias.name}`` {AT_SECOND_HAND} "
                        f"(``{base}``)"
                    )
                if alias.name == "*" and inside:
                    yield f"{rel} line {node.lineno}: {BY_A_STAR} from ``{base}``"
                if f"{base}.{alias.name}" in WHOLE:
                    whole = WHOLE[f"{base}.{alias.name}"]
                    yield f"{rel} line {node.lineno}: binds {whole} {WHOLE_MODULE}"
                loader = base in LOADERS
                if (loader and rel not in ASK_WHERE) or (loader and alias.name in COMPUTING):
                    yield (
                        f"{rel} line {node.lineno}: {COMPUTES_A_NAME}, or may: it imports "
                        f"``{alias.name}`` from ``{base}``, which loads a module by a string"
                    )
    if rel != RAW_FILE and sorted(taken) != sorted(IMPORTED.get(rel, ())):
        listed = ", ".join(sorted(IMPORTED.get(rel, ()))) or "nothing"
        yield f"{rel} imports {', '.join(sorted(taken)) or 'nothing'} {NOT_IN_THE_TABLE} {listed}"


def _attributes(rel: str, tree: ast.Module) -> Iterator[str]:
    """Every read of an attribute that would reach an entry, the door, or a module holding one."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            off_self = isinstance(node.value, ast.Name) and node.value.id == "self"
            if node.attr in NEVER_AN_ATTRIBUTE or (node.attr in ONLY_OFF_SELF and not off_self):
                yield f"{rel} line {node.lineno}: {AS_AN_ATTRIBUTE} ``{node.attr}``"
            if (node.attr, _last(node.value)) in (("raw", "arms"), ("runner", "baseline")):
                yield f"{rel} line {node.lineno}: {A_CHAIN} ``{ast.unparse(node)}``"
            if node.attr in REACHING:
                yield f"{rel} line {node.lineno}: {COMPUTES_A_NAME}: it reads ``{node.attr}``"
            if node.attr == "modules" and _last(node.value) == "sys" and rel not in ASK_WHERE:
                yield f"{rel} line {node.lineno}: {COMPUTES_A_NAME}: it reads ``sys.modules``"
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) > 1
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in (*ENTRIES, *DOORS)
        ):
            # An attribute read written as a call; the name is the literal it is given.
            yield f"{rel} line {node.lineno}: {AS_AN_ATTRIBUTE} ``{node.args[1].value}``"


def _names(rel: str, tree: ast.Module) -> Iterator[str]:
    """Every name that is an entry's or the door's where it may not be, or that computes one."""
    called = {id(node.func): node for node in ast.walk(tree) if isinstance(node, ast.Call)}
    homes = {
        "run_raw": ROUND_FILE,
        "run_session": AUTHORING_FILE,
        **dict.fromkeys(DOORS, ROUND_FILE),
    }
    for node in ast.walk(tree):
        if not isinstance(node, ast.Name):
            continue
        if node.id in COMPUTING:
            yield f"{rel} line {node.lineno}: {COMPUTES_A_NAME}: it names ``{node.id}``"
        if node.id == "vars":
            call = called.get(id(node))
            if call is None or len(call.args) != 1 or call.keywords:
                yield (
                    f"{rel} line {node.lineno}: {COMPUTES_A_NAME}: it names ``vars`` "
                    "other than to call it on one object"
                )
        if node.id in homes and rel not in (homes[node.id], RAW_FILE):
            yield f"{rel} line {node.lineno}: names ``{node.id}`` {OUTSIDE_ITS_MODULE} name it"
        if node.id == "run_session" and rel == AUTHORING_FILE and id(node) not in called:
            yield f"{rel} line {node.lineno}: names ``run_session`` {ONLY_CALLED}"


def _in_the_round(rel: str, tree: ast.Module) -> Iterator[str]:
    """In the round's module: the arm named once, as the default; the door called from one place."""
    owner = _top(tree)
    called = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    named: dict[str, list[ast.Name]] = {name: [] for name in ("run_raw", *DOORS)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in named:
            named[node.id].append(node)
    rounds = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == WAY[0]]
    defaults = {id(default) for function in rounds for default in function.args.kw_defaults}
    arm = named["run_raw"]
    if len(arm) != 1 or id(arm[0]) not in defaults:
        lines = ", ".join(str(node.lineno) for node in arm) or "none"
        yield (
            f"{rel} names ``run_raw`` {len(arm)} times (lines {lines}), {NOT_ONCE}, as the "
            f"default of the parameter of ``{WAY[0]}``"
        )
    for name, caller in ((DOOR, WAY[1]), (WAY[1], WAY[0])):
        uses = named[name]
        if len(uses) != 1 or id(uses[0]) not in called or owner.get(id(uses[0])) != caller:
            lines = ", ".join(str(node.lineno) for node in uses) or "none"
            yield (
                f"{rel} names ``{name}`` {len(uses)} times (lines {lines}), {NOT_ONCE}, "
                f"where ``{caller}`` calls it"
            )


@cache
def _findings(rel: str, text: str) -> tuple[str, ...]:
    """One module's violations; kept by its text, since most rows change one module."""
    tree = ast.parse(text)
    found = [*_imports(rel, tree), *_attributes(rel, tree), *_names(rel, tree)]
    if rel == ROUND_FILE:
        found += _in_the_round(rel, tree)
    return tuple(found)


@cache
def _sources() -> Mapping[str, str]:
    return {p.relative_to(SRC).as_posix(): p.read_text() for p in sorted(SRC.rglob("*.py"))}


def violations(overlay: Mapping[str, str] | None = None) -> list[str]:
    """Every way the package's source lets something but the door reach the raw arm.

    The package is read as it lies under ``src``; a file's text is taken from ``overlay``, by
    its path under the package, where one is given. One plain sentence a violation.
    """
    sources = {**_sources(), **(overlay or {})}
    found = [said for rel in sorted(sources) for said in _findings(rel, sources[rel])]
    found += [
        f"{rel} is listed in the table of imports {NOT_IN_THE_TABLE.split(',')[0]} and is not there"
        for rel in sorted(set(IMPORTED) - set(sources))
    ]
    return found


def _added(rel: str, text: str) -> dict[str, str]:
    """The package with ``text`` written at the end of one of its modules."""
    return {rel: _sources()[rel] + "\n\n" + textwrap.dedent(text)}


def test_the_package_as_it_is_has_no_second_way_to_the_raw_arm() -> None:
    assert violations() == []


def test_the_table_gives_each_named_entry_to_one_module_and_no_entry_beneath_to_any() -> None:
    holders = {
        entry: sorted(rel for rel, names in IMPORTED.items() if entry in names) for entry in ENTRIES
    }
    assert holders == {
        "run_raw": [ROUND_FILE],
        # One session that is no round's entry: a task's authoring, which measures nothing.
        "run_session": [AUTHORING_FILE],
        "_run": [],
        "_session": [],
    }
    # And the modules the table names are there, as are the entries and the door it speaks of.
    assert set(IMPORTED) <= set(_sources())
    defined = {
        rel: {n.name for n in ast.parse(_sources()[rel]).body if isinstance(n, ast.FunctionDef)}
        for rel in (RAW_FILE, ROUND_FILE)
    }
    assert set(ENTRIES) <= defined[RAW_FILE] and set(WAY) <= defined[ROUND_FILE]


GATHER = "evaluation/baseline/gather.py"
AUDIT = "evaluation/baseline/audit.py"
COMPARE = "evaluation/per_role/arms/compare.py"

SECOND_CALLERS = {
    "by a relative import under another name": (
        COMPARE,
        """
        from .raw import run_raw as _second
        def second(task, setup, work):
            return _second(task, setup, work, cap=1)
        """,
        (NOT_IN_THE_TABLE,),
    ),
    "by a star": (
        GATHER,
        """
        from physgate.evaluation.per_role.arms.raw import *
        def second(task, setup, work):
            return run_raw(task, setup, work, cap=1)
        """,
        (BY_A_STAR, NOT_IN_THE_TABLE, OUTSIDE_ITS_MODULE),
    ),
    "by a name put together where it is called": (
        AUDIT,
        """
        from physgate.evaluation.per_role import arms as _arms
        import importlib as _il
        def second(task, setup, work):
            module = _il.import_module(_arms.__name__ + ".raw")
            return getattr(module, "run_" + "raw")(task, setup, work, cap=1)
        """,
        (COMPUTES_A_NAME, WHOLE_MODULE),
    ),
    "by an entry beneath the two that are named": (
        GATHER,
        """
        from physgate.evaluation.per_role.arms.raw import _run as _second
        def second(*given):
            return _second(*given)
        """,
        (NOT_IN_THE_TABLE,),
    ),
    "through the module's object, in the round's own module": (
        ROUND_FILE,
        """
        import physgate.evaluation.per_role.arms.raw as _raw_module
        def second(task, setup, work):
            return _raw_module.run_raw(task, setup, work, cap=1)
        """,
        (WHOLE_MODULE, AS_AN_ATTRIBUTE),
    ),
    "out of the round's own globals by a name put together": (
        ROUND_FILE,
        """
        def second(task, setup, work):
            return globals()["run_" + "raw"](task, setup, work, cap=1)
        """,
        (COMPUTES_A_NAME,),
    ),
    "by the session beneath the arm, through the module's object": (
        ROUND_FILE,
        """
        import physgate.evaluation.per_role.arms.raw as _raw_module
        def second(*given):
            return _raw_module.run_session(*given)
        """,
        (WHOLE_MODULE, AS_AN_ATTRIBUTE),
    ),
    "through the module's object, in another module": (
        GATHER,
        """
        import physgate.evaluation.per_role.arms.raw as _raw_module
        def second(task, setup, work):
            return _raw_module.run_raw(task, setup, work, cap=1)
        """,
        (WHOLE_MODULE, AS_AN_ATTRIBUTE),
    ),
    "by calling the door itself from another module": (
        GATHER,
        """
        from physgate.evaluation.baseline import runner as _r
        def second(trial, held, setup, arm):
            return _r.session_of(trial, held, setup, arm, None)
        """,
        (WHOLE_MODULE, AS_AN_ATTRIBUTE),
    ),
    "by another name given to the arm in the round's module": (
        ROUND_FILE,
        """
        second = run_raw
        def again(task, setup, work):
            return second(task, setup, work, cap=1)
        """,
        (NOT_ONCE,),
    ),
    "by a second import of the arm under another name in the round's module": (
        ROUND_FILE,
        """
        from physgate.evaluation.per_role.arms.raw import run_raw as other
        def again(task, setup, work):
            return other(task, setup, work, cap=1)
        """,
        (NOT_IN_THE_TABLE,),
    ),
    "by another name given to the door in the round's module": (
        ROUND_FILE,
        """
        way_in = session_of
        def again(trial, held, setup, arm):
            return way_in(trial, held, setup, arm, None)
        """,
        (NOT_ONCE,),
    ),
    "by the arm taken at second hand from the round's module": (
        GATHER,
        """
        from physgate.evaluation.baseline.runner import run_raw
        def second(task, setup, work):
            return run_raw(task, setup, work, cap=1)
        """,
        (AT_SECOND_HAND, OUTSIDE_ITS_MODULE),
    ),
    "by the default the round's function was given": (
        GATHER,
        """
        from physgate.evaluation.baseline.runner import run_baseline
        def second(task, setup, work):
            return run_baseline.__kwdefaults__["arm"](task, setup, work, cap=1)
        """,
        (COMPUTES_A_NAME,),
    ),
    "by a chain of attributes from the package": (
        GATHER,
        """
        import physgate
        def second(*given):
            module = physgate.evaluation.per_role.arms.raw
            return getattr(module, "_r" + "un")(*given)
        """,
        (A_CHAIN,),
    ),
    "by another name given to the authoring session's entry": (
        AUTHORING_FILE,
        """
        second = run_session
        """,
        (ONLY_CALLED,),
    ),
    "by an entry beneath, read off an object that is handed in": (
        GATHER,
        """
        def second(module, *given):
            return module._run(*given)
        """,
        (AS_AN_ATTRIBUTE,),
    ),
    "by an attribute taken by its written name": (
        GATHER,
        """
        def second(module, *given):
            return getattr(module, "run_raw")(*given)
        """,
        (AS_AN_ATTRIBUTE,),
    ),
    "by a chain of attributes to the round's module": (
        GATHER,
        """
        import physgate
        def second(*given):
            module = physgate.evaluation.baseline.runner
            return getattr(module, "session" + "_of")(*given)
        """,
        (A_CHAIN,),
    ),
    "out of the modules the interpreter has loaded": (
        GATHER,
        """
        import sys
        def second(place, *given):
            return getattr(sys.modules[place], "run_" + "raw")(*given)
        """,
        (COMPUTES_A_NAME,),
    ),
    "out of the round's own names by vars": (
        ROUND_FILE,
        """
        def second(task, setup, work):
            return vars()["run_" + "raw"](task, setup, work, cap=1)
        """,
        (COMPUTES_A_NAME,),
    ),
    "by the loader of modules under another name": (
        GATHER,
        """
        from importlib import import_module as load
        def second(place, *given):
            return getattr(load(place), "run_" + "raw")(*given)
        """,
        (COMPUTES_A_NAME,),
    ),
}


@pytest.mark.parametrize("way", list(SECOND_CALLERS), ids=list(SECOND_CALLERS))
def test_a_second_caller_of_the_raw_arm_is_seen(way: str) -> None:
    rel, text, words = SECOND_CALLERS[way]
    found = violations(_added(rel, text))
    # Seen in the module it was written in, in the words of the way it came by the arm; every
    # other module reads as it did.
    assert found and all(said.startswith(f"{rel} ") for said in found), found
    for word in words:
        assert any(word in said for said in found), (word, found)


def test_a_module_that_takes_what_the_table_gives_it_is_not_a_second_caller() -> None:
    # A name the table gives a module, used as it is; ``vars`` called on one record; and an
    # object's own ``_run`` and ``_session`` read off ``self``: none of them is a way to the arm.
    plain = _added(COMPARE, "def total(bounds):\n    return raw_bound_values(bounds)\n")
    assert violations(plain) == []
    record = _added(GATHER, "def line(record):\n    return vars(record)\n")
    assert violations(record) == []
    own = _added(
        GATHER, "class Kept:\n    def go(self):\n        return self._run, self._session\n"
    )
    assert violations(own) == []
