"""What a change can reach: the files changed since the merge base, and what they touch.

Two scripts ask it a question each. ``check.sh`` asks whether the operator UI's gate can be
affected, and runs it unless the answer is no. ``check-fast.sh`` asks which tests to run, for
the quick loop between full runs.

Both read the import graph from the source, statically, with nothing imported. Every doubt
answers towards running more: a file this script cannot place, a deleted module, a change to
the suite's shared fixtures or to the environment selects everything there is.

Usage::

    affected.py changed        the changed files, one per line
    affected.py ui             exit 0 when the UI gate can be affected, 3 when it cannot;
                               any other code is a failure, which the caller treats as a yes
    affected.py tests          the test files to run, or ``tests`` for the whole suite
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from functools import cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

#: The Python trees the import graph covers. The experiments are frozen and import nothing
#: from here; their own fence test is selected by name below.
TREES = ("src", "tests", "scripts")

#: Changes that reach every test without an import: the suite's shared fixtures and the
#: environment the suite runs in.
EVERYTHING = frozenset(
    {"tests/conftest.py", "pyproject.toml", "uv.lock", ".python-version", "scripts/affected.py"}
)

#: Paths whose change cannot affect the operator UI's gate. That gate builds and checks the
#: app under ``ui/``, and its browser tests serve real runs that the real loop builds through
#: the test rigs. Python tests under these directories are run by the tests gate, not by it;
#: the experiments and the desktop app are not part of it. Under ``tests/`` that holds for
#: Python files alone: the rigs copy fixture files into the runs the browser tests read. Anything
#: not listed here, such as a new top-level file, runs the gate.
NOT_UI = ("tests/unit/", "tests/integration/", "tests/injected/", "experiments/", "desktop/")

#: What the UI gate runs, from the Python side: the server's package, and the scripts its
#: browser tests start: the one that builds the runs they read, the one that adds a part to one,
#: and the one that builds the concept sets. A change in their import closure can change what
#: the gate sees.
UI_ROOTS = (
    "src/physgate/ui/",
    "tests/ui_e2e_runs.py",
    "tests/ui_parts_rig.py",
    "tests/ui_concepts_rig.py",
)

#: The command line the browser tests start the server through. It imports every other
#: command's module only to offer that command, so it is part of what the gate runs, and the
#: other commands' modules are not: an import error in one of them turns the tests gate red
#: before this gate would have run.
#: Test directories that run in an environment of their own, never in the default one: the
#: evaluation's scorers need numerical libraries the harness's environment must not hold
#: (pyproject.toml, the evaluation group). Pytest leaves them out when it collects a directory,
#: but a file named on its command line is collected whatever the exclusions say, so the fast
#: loop never names them; the full check runs them in their own environment.
OWN_ENVIRONMENT = ("tests/scoring/",)
UI_ENTRY = frozenset({"src/physgate/cli.py", "src/physgate/__init__.py"})


#: Documents. One that no test names does not run the whole suite.
DOCUMENTS = (".md", "LICENSE")

#: The exit code that means the UI gate cannot be affected. Not 1, which is also what an
#: uncaught error exits with: a crash here must never read as "skip the gate".
NOT_AFFECTED = 3


class AffectedError(Exception):
    """The changed files could not be worked out; the callers then run everything."""


def _git(*args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(REPO), *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        msg = f"git {' '.join(args)} failed: {done.stderr.strip()}"
        raise AffectedError(msg)
    return done.stdout


def base_ref() -> str:
    """The ref the change is measured from: ``PHYSGATE_CHECK_BASE``, else the remote master."""
    named = os.environ.get("PHYSGATE_CHECK_BASE")
    if named:
        return named
    for ref in ("origin/master", "master"):
        if _git("rev-parse", "--verify", "--quiet", ref + "^{commit}", "--").strip():
            return ref
    msg = "no base to compare with: neither origin/master nor master exists"
    raise AffectedError(msg)


def changed_files() -> list[str]:
    """Every file that differs from the merge base: committed, uncommitted and untracked.

    Raises:
        AffectedError: git could not say.
    """
    base = _git("merge-base", "HEAD", base_ref()).strip()
    tracked = _git("diff", "--name-only", "--no-renames", "-z", base, "--").split("\0")
    untracked = _git("ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return sorted({name for name in [*tracked, *untracked] if name})


def _python_files() -> list[Path]:
    return sorted(
        path
        for tree in TREES
        for path in (REPO / tree).rglob("*.py")
        if not any(part in {".venv", "node_modules", "__pycache__"} for part in path.parts)
    )


@cache
def _graph() -> dict[str, frozenset[str]]:
    """Each Python file's direct imports among this repository's files, by relative path."""
    files = _python_files()
    by_module: dict[str, str] = {}
    by_stem: dict[str, list[str]] = {}
    for path in files:
        rel = path.relative_to(REPO).as_posix()
        if rel.startswith("src/"):
            dotted = ".".join(path.relative_to(REPO / "src").with_suffix("").parts)
            by_module[dotted.removesuffix(".__init__")] = rel
        else:
            by_stem.setdefault(path.stem, []).append(rel)
    graph: dict[str, frozenset[str]] = {}
    for path in files:
        rel = path.relative_to(REPO).as_posix()
        graph[rel] = frozenset(_imports(path, rel, by_module, by_stem))
    return graph


def _imports(
    path: Path, rel: str, by_module: dict[str, str], by_stem: dict[str, list[str]]
) -> set[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    found: set[str] = set()
    here = str(Path(rel).parent)
    for name in names:
        parts = name.split(".")
        # A module and every package above it: importing a.b.c runs a/__init__ and a/b/__init__.
        for end in range(1, len(parts) + 1):
            target = by_module.get(".".join(parts[:end]))
            if target is not None:
                found.add(target)
        # The test tree has no packages: a helper is imported by its bare name, from the
        # importing file's own directory or from the directory the shared fixtures live in.
        candidates = by_stem.get(parts[0], [])
        same_dir = [c for c in candidates if str(Path(c).parent) == here]
        found.update(same_dir or candidates)
    found.discard(rel)
    return found


@cache
def _closure(rel: str) -> frozenset[str]:
    graph = _graph()
    seen: set[str] = set()
    stack = [rel]
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        stack.extend(graph.get(current, ()))
    return frozenset(seen)


def _test_files() -> list[str]:
    return [
        rel for rel in _graph() if rel.startswith("tests/") and Path(rel).name.startswith("test_")
    ]


def _reached(rel: str, tests: list[str]) -> set[str]:
    """The tests one changed file can reach."""
    graph = _graph()
    if rel in graph:
        return {test for test in tests if rel in _closure(test)}
    picked: set[str] = set()
    top = rel.split("/")[0]
    if "/" in rel:
        picked.update(test for test in tests if _mentions(test, top))
    # Whatever names the file may read it: a test, a helper of the test tree, a module of the
    # package or a script. A test that imports one of them is reached too. A document is
    # held to the tests that name it themselves: half the suite imports something that names a
    # README.
    if rel.endswith(DOCUMENTS):
        return picked | {test for test in tests if Path(rel).name in _text(test)}
    naming = {py for py in graph if Path(rel).name in _text(py)}
    picked.update(test for test in tests if not naming.isdisjoint(_closure(test)))
    return picked


def _select(changed: list[str], tests: list[str]) -> list[str]:
    return sorted({test for rel in changed for test in _reached(rel, tests)})


def _placed(rel: str) -> bool:
    """Whether some test is known to reach the file, or it is a document no test names."""
    return rel in _graph() or rel.endswith(DOCUMENTS) or bool(_reached(rel, _test_files()))


def _reaches_everything(changed: Iterable[str]) -> bool:
    graph = _graph()
    # The shared fixtures run around every test, so the test-tree helpers they import do too.
    shared = {rel for rel in _closure("tests/conftest.py") if rel.startswith("tests/")}
    for rel in changed:
        if rel in EVERYTHING or rel in shared:
            return True
        # A Python file that no longer exists cannot be placed in the graph by its imports.
        if rel.endswith(".py") and rel.split("/")[0] in TREES and rel not in graph:
            return True
    return False


@cache
def _text(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8", errors="replace")


def _mentions(test: str, top: str) -> bool:
    return re.search(rf"[\"'/]{re.escape(top)}[\"'/]", _text(test)) is not None


def tests_for(changed: list[str]) -> list[str] | None:
    """The test files a change can reach, or ``None`` for the whole suite.

    A test is selected when it is changed itself, when its import closure holds a changed
    Python file, or when a changed file is not Python (a fixture file, the knowledge library,
    the frozen experiments) and the test names its top-level directory, or it or something it
    imports, in any of the covered trees, holds the file's name. A file whose name is put
    together as the program runs is not seen that way. A changed file that no test at all is
    found for selects the whole suite, unless it is a document. A test that runs in an
    environment of its own (:data:`OWN_ENVIRONMENT`) is never selected: see
    :func:`left_to_the_full_check`.
    """
    if _reaches_everything(changed) or not all(_placed(rel) for rel in changed):
        return None
    return _select(changed, [t for t in _test_files() if not t.startswith(OWN_ENVIRONMENT)])


def left_to_the_full_check(changed: list[str]) -> list[str]:
    """The tests a change reaches that run in an environment of their own.

    The fast loop leaves them to the full check, which runs them where they import.
    """
    return _select(changed, [t for t in _test_files() if t.startswith(OWN_ENVIRONMENT)])


def ui_affected(changed: list[str]) -> str | None:
    """Why the UI gate can be affected by this change, or ``None`` when it cannot."""
    graph = _graph()
    roots = [rel for rel in graph if rel.startswith(UI_ROOTS)]
    reach = set(UI_ENTRY).union(*(_closure(root) for root in roots))
    for rel in changed:
        if rel in EVERYTHING:
            return f"{rel} changes what every gate runs under"
        if rel in reach:
            return f"{rel} is imported by the UI server or by the runs its browser tests read"
        if rel in graph or (
            rel.startswith(NOT_UI) and (rel.endswith(".py") or not rel.startswith("tests/"))
        ):
            continue
        return f"{rel} is not a file this script knows cannot reach the UI gate"
    return None


def main(argv: list[str]) -> int:
    """Answer one question; see the module docstring."""
    if len(argv) != 1 or argv[0] not in {"changed", "ui", "tests"}:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        changed = changed_files()
    except AffectedError as exc:
        print(f"affected: {exc}; treating everything as changed", file=sys.stderr)
        if argv[0] == "ui":
            return 0
        print({"changed": "", "tests": "tests"}[argv[0]])
        return 0
    if argv[0] == "changed":
        print("\n".join(changed))
        return 0
    if argv[0] == "ui":
        reason = ui_affected(changed)
        print(reason or "nothing changed since the merge base can reach the UI gate")
        return 0 if reason else NOT_AFFECTED
    tests = tests_for(changed)
    left = left_to_the_full_check(changed) if tests is not None else []
    if left:
        print(
            f"affected: {len(left)} reached test files run in an environment of their own "
            "and are left to the full check",
            file=sys.stderr,
        )
    print("tests" if tests is None else "\n".join(tests))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
