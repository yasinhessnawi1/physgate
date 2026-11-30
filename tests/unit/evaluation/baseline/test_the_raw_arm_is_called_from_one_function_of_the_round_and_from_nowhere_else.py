"""The raw arm is called from one function of the round, and from nowhere else.

Every session of a baseline round's entry starts in ``session_of``: a fresh entry's first, the
one a round runs again after a kill, a wait or the machine's end, and the one session of a once
more. That function asks, before it writes the session's line or makes its place, whether the
entry has had no session at all or the one before it is proved to have shown nothing; so a path
that reached the arm any other way would start a session nobody asked that of.

These rows read the source as it is written, so they fail on a second way to the arm whether or
not any row happens to drive it:

- in the round's module the arm is called once, in ``session_of``, and is handed on only by the
  two functions on the way there; the round's own state holds no arm;
- ``session_of`` asks for the proof before its first write, and is itself called from one place;
- the raw arm's own entry points are imported by the round's module (and, for a single session
  that is no round's, by the authoring session) and by nothing else under ``src``.
"""

from __future__ import annotations

import ast
from pathlib import Path

import physgate
from physgate.evaluation.baseline import runner

SRC = Path(physgate.__file__).resolve().parent
RUNNER = Path(runner.__file__)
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
        "keep": "the session's line",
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


def _importers(name: str) -> list[str]:
    """Every module under ``src`` that imports ``name`` from the raw arm's module, or names it."""
    found = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text())
        imported = any(
            isinstance(node, ast.ImportFrom)
            and (node.module or "").endswith("arms.raw")
            and any(alias.name == name for alias in node.names)
            for node in ast.walk(tree)
        )
        through = any(
            isinstance(node, ast.Attribute) and node.attr == name for node in ast.walk(tree)
        )
        if imported or through:
            found.append(str(path.relative_to(SRC)))
    return found


def test_the_raw_arm_s_entry_points_are_imported_by_the_round_and_by_no_other_caller() -> None:
    assert _importers("run_raw") == ["evaluation/baseline/runner.py"]
    # One session that is no round's entry: a task's authoring, which measures nothing.
    assert _importers("run_session") == ["evaluation/per_role/author_session.py"]
    # In the round's module it is the default of the round's own parameter and nothing else.
    tree = _tree()
    named = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "run_raw"]
    defaults = _functions(tree)["run_baseline"].args.kw_defaults
    assert len(named) == 1 and any(named[0] is default for default in defaults)
