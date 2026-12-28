"""Mutation driver: each mutant's change applied to a fresh copy of HEAD, its named rows run.

Run with ``python -u scripts/mutation/run_mutants.py <list.json> [name ...]`` from a clean
checkout's root; names after the list run only those mutants, between the list's baselines.
The list is a JSON array of ``{name, file, old, new, tests: [paths]}``, with an optional
``data: [paths]`` of fixture files the rows read, copied but not run. A baseline is an entry
whose name starts with ``baseline`` (``baseline_first``, ``baseline_last``) and that holds no
change (no ``old`` and ``new``, or the two the same); the list starts and ends with one, each
named once. An entry named so that does hold a change is refused: it would never be applied.
``MUT_VENV`` names the environment whose Python runs the rows (default ``.venv``;
``.venv-evaluation`` for ``tests/scoring``).

Optional keys: ``paths``, more of HEAD to copy that is not a row (a rig's sources, a helper
module beside the rows); ``args``, more pytest arguments (``-m`` to select integration rows);
``tool_environment: true``, the rows run against a fresh tool environment
made from the one ``MUT_TOOL_ENVIRONMENT`` names, every part of it linked except its
simulator rig, which is copied and given the copy's ``toolenv/avrsim`` sources and launcher,
mutated or not; ``PHYSGATE_TOOL_ENVIRONMENT`` names it.

Each run gets a fresh ``git archive`` copy of HEAD holding what the named rows need (``src``,
``scripts``, ``pyproject.toml``, the files directly under ``tests/`` and the rows), under a work
directory spelt as the filesystem spells it; the copy's ``src`` first on ``PYTHONPATH``, proved by
where ``physgate`` imports from; a fresh ``PYTHONPYCACHEPREFIX`` and ``--basetemp``; no cache
provider; serial; a 1200 s timeout. A kill is at least one row failing on an assertion (a JUnit
failure whose message is ``AssertionError``'s, a plain ``assert``'s or ``pytest.raises``'
``Failed``; the printed source is not read for the word) that was green without the mutant: the
first time rows of one set of files and arguments fail so, that set is run once on an unmutated
copy. Where that run is refused or times out, the entry is not judged. An error, a collection
failure, a refusal or a timeout is never a kill, and neither is a row failing only where it
asserts that a program it ran exited 0 (the mutant crashed the program). That is read where the
assert itself holds the ``returncode``: ``==`` with 0 on either side, ``not``, or one place of a
tuple or list compared with another. Any other spelling, such as ``in (0,)`` or a variable the
code was put into, is not read as a crash. Where the assert holds more than the code, an output
that itself prints a comparison with 0 can make a wrong answer read as a crash, which counts one
kill too few. A change whose ``old`` text does not occur exactly once is refused (an invalid
mutant, to be replaced). A skipped row looked at nothing and is not counted: a baseline with no
row run is not green, and a mutant with none run is not judged.

The exit status is 0 when every baseline is green and every mutant killed, 1 when any is not,
and 2 when nothing was run: an empty list, a name that is not in it, or a worktree with changes.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TIMEOUT_S = 1200
#: The failing line of a row that asserts a program it ran exited 0: a crash, never a kill.
CRASHED = re.compile(r"^>\s+assert \w+\.returncode == 0\b", re.MULTILINE)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def _tool_environment(tree: Path, work: Path) -> Path:
    """A fresh tool environment: the named one's parts linked, its rig copied from ``tree``."""
    source = Path(os.environ["MUT_TOOL_ENVIRONMENT"])
    env = work / "env"
    env.mkdir()
    for part in source.iterdir():
        if part.name != "avrsim":
            (env / part.name).symlink_to(part)
    rig = env / "avrsim"
    shutil.copytree(source / "avrsim", rig, symlinks=True)
    shutil.rmtree(rig / "src")
    shutil.copytree(tree / "toolenv" / "avrsim" / "src", rig / "src")
    shutil.copy2(tree / "toolenv" / "avrsim" / "bin" / "avrsim", rig / "bin" / "avrsim")
    return env


def is_baseline(m: dict[str, Any]) -> bool:
    """Whether the entry is a baseline: named as one, and holding no change."""
    return str(m["name"]).startswith("baseline") and m.get("old") == m.get("new")


@dataclass(frozen=True)
class Rows:
    """What one run's rows came to, each row by its class name and its own name."""

    #: Rows that ran and neither failed nor errored.
    passed: tuple[str, ...] = ()
    #: Rows that failed on an assertion.
    failing: tuple[str, ...] = ()
    #: Rows that failed in another way, each with a word on why where one is known.
    errors: tuple[str, ...] = ()


def _names_exit_code(node: ast.expr) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "returncode"


def _is_zero(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value == 0


def _equal_sides(node: ast.AST) -> tuple[ast.expr, ast.expr] | None:
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq):
        return node.left, node.comparators[0]
    return None


def _statement(text: str) -> tuple[ast.Assert | None, list[str]]:
    """The assert a failure stopped at, and the lines pytest explains it with.

    pytest marks the failing statement's first line with ``>`` and prints the statement whole,
    then its explanation, each line led by ``E``. The last mark is where the failure was raised;
    the ones above it are the calls that led there.
    """
    lines = text.splitlines()
    marks = [i for i, line in enumerate(lines) if re.match(r">\s", line)]
    if not marks:
        return None, []
    source: list[str] = []
    said: list[str] = []
    for line in [" " + lines[marks[-1]][1:], *lines[marks[-1] + 1 :]]:
        if re.match(r"E(\s|\Z)", line):
            said.append(line[1:].strip())
        elif said:
            break
        elif line.strip().strip("^"):
            source.append(line)
    try:
        tree = ast.parse(textwrap.dedent("\n".join(source)))
    except SyntaxError:
        return None, said
    asserts = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)]
    return (asserts[-1] if asserts else None), said


def _printed_code(said: list[str], place: int) -> object:
    """The value at ``place`` of the left side of the printed comparison, or None if unread."""
    for line in reversed(said):
        try:
            tree = ast.parse(line.removeprefix("AssertionError: "))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            sides = _equal_sides(node)
            if sides and isinstance(sides[0], ast.Tuple | ast.List) and place < len(sides[0].elts):
                value = sides[0].elts[place]
                return value.value if isinstance(value, ast.Constant) else None
    return None


def crashed(text: str) -> bool:
    """Whether a failure's text says only that a program the row ran did not exit 0.

    The code is read where it is compared with 0: ``X.returncode == 0`` or ``0 == ...`` with any
    ``X``, ``not X.returncode``, or one place of a tuple or list compared with another. Where
    the same assert holds more than the code, it is a crash only if the code printed is not 0 or
    cannot be read.
    """
    if CRASHED.search(text):
        return True
    failed, said = _statement(text)
    if failed is None:
        return False
    test = failed.test
    parts = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) else [test]
    for part in parts:
        if isinstance(part, ast.UnaryOp) and isinstance(part.op, ast.Not):
            direct = _names_exit_code(part.operand)
            shown = r"\bnot -?[1-9]"
        else:
            sides = _equal_sides(part)
            if sides is None:
                continue
            left, right = sides
            direct = (_names_exit_code(left) and _is_zero(right)) or (
                _is_zero(left) and _names_exit_code(right)
            )
            shown = r"(?<![\w.'\"])-?[1-9][0-9]* == 0\b|(?<![\w.'\"])0 == -?[1-9]"
            if isinstance(left, ast.Tuple | ast.List) and isinstance(right, ast.Tuple | ast.List):
                places = [
                    i
                    for i, (one, other) in enumerate(zip(left.elts, right.elts, strict=False))
                    if _names_exit_code(one) and _is_zero(other)
                ]
                if any(_printed_code(said, i) != 0 for i in places):
                    return True
        if direct and (len(parts) == 1 or re.search(shown, "\n".join(said))):
            return True
    return False


def _on_an_assertion(message: str) -> bool:
    """Whether a JUnit failure's message is an assertion's own; the message opens with its type."""
    return message in {"AssertionError", "Failed"} or message.startswith(
        ("AssertionError:", "Failed:", "assert ")
    )


def read_rows(junit: Path) -> Rows:
    """Every row of a JUnit file that ran, by what it came to; a skipped row did not run."""
    passed: list[str] = []
    failing: list[str] = []
    errors: list[str] = []
    if not junit.exists():
        return Rows()
    for case in ET.parse(junit).iter("testcase"):
        row = f"{case.get('classname') or ''}::{case.get('name') or '?'}"
        failure = case.find("failure")
        skipped = case.find("skipped")
        if failure is not None and crashed(failure.text or ""):
            errors.append(f"{row} (the program crashed)")
        elif failure is not None and _on_an_assertion((failure.get("message") or "").strip()):
            failing.append(row)
        elif failure is not None or case.find("error") is not None:
            errors.append(row)
        # A row expected to fail is reported as skipped, and it did run.
        elif skipped is None or skipped.get("type") == "pytest.xfail":
            passed.append(row)
    return Rows(tuple(passed), tuple(failing), tuple(errors))


@dataclass(frozen=True)
class Outcome:
    """One run of an entry's rows: why it did not come to rows, or its exit code and rows."""

    #: ``refused`` or ``timeout``, with the reason printed; empty when the rows ran.
    stopped: str = ""
    code: int = 0
    tail: str = ""
    rows: Rows = Rows()

    @property
    def green(self) -> bool:
        """Whether at least one row ran and every row that ran passed."""
        clean = not self.stopped and self.code == 0 and bool(self.rows.passed)
        return clean and not self.rows.failing and not self.rows.errors


def _run(m: dict[str, Any], python: Path, helpers: list[str], *, mutate: bool) -> Outcome:
    """Run the entry's rows in a fresh copy of HEAD, with its change applied or without."""
    label = m["name"] if mutate or is_baseline(m) else f"{m['name']}, without its change"
    work = Path(os.path.realpath(tempfile.mkdtemp(prefix="mut-")))
    try:
        tree = work / "tree"
        tree.mkdir()
        paths = [*helpers, *m.get("paths", []), *m["tests"], *m.get("data", [])]
        archive = subprocess.run(
            ["git", "archive", "HEAD", "src", "scripts", "pyproject.toml", *paths],
            capture_output=True,
            check=True,
        ).stdout
        subprocess.run(["tar", "-x", "-C", str(tree)], input=archive, check=True)
        if mutate:
            target = tree / m["file"]
            text = target.read_text() if target.is_file() else ""
            count = text.count(m["old"])
            if count != 1:
                print(f"[mut] {label}: REFUSED, the text occurs {count} times")
                return Outcome("refused")
            target.write_text(text.replace(m["old"], m["new"]))
        env = {
            **os.environ,
            "PYTHONPATH": str(tree / "src"),
            "PYTHONPYCACHEPREFIX": str(work / "pycache"),
        }
        if m.get("tool_environment"):
            if not os.environ.get("MUT_TOOL_ENVIRONMENT"):
                print(f"[mut] {label}: REFUSED, no MUT_TOOL_ENVIRONMENT named")
                return Outcome("refused")
            env["PHYSGATE_TOOL_ENVIRONMENT"] = str(_tool_environment(tree, work))
        where = subprocess.run(
            [str(python), "-c", "import physgate; print(physgate.__file__)"],
            cwd=tree,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if not where.startswith(str(tree)):
            print(f"[mut] {label}: REFUSED, physgate imports from {where}")
            return Outcome("refused")
        junit = work / "junit.xml"
        cmd = [
            str(python),
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "-n",
            "0",
            f"--basetemp={work / 'basetemp'}",
            f"--junitxml={junit}",
            *m.get("args", []),
            *m["tests"],
        ]
        try:
            run = subprocess.run(
                cmd, cwd=tree, env=env, capture_output=True, text=True, timeout=TIMEOUT_S
            )
        except subprocess.TimeoutExpired:
            print(f"[mut] {label}: TIMEOUT (not a kill)")
            return Outcome("timeout")
        out = run.stdout.strip()
        tail = out.splitlines()[-1] if out else run.stderr[-200:]
        return Outcome(code=run.returncode, tail=tail, rows=read_rows(junit))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _set_of(m: dict[str, Any]) -> str:
    """The files and arguments an entry's rows run with: entries of one set share a green run."""
    keys = ("tests", "args", "data", "paths")
    return json.dumps([[*(m.get(k) or [])] for k in keys] + [bool(m.get("tool_environment"))])


def _green_without(row: str, plain: Rows) -> bool:
    """Whether ``row`` was green in the unmutated run ``plain``.

    A mutant may change what a test is parametrised over, and a row that exists only with the
    mutant has no green run of its own; it is held to its test's other rows.
    """
    if row in plain.passed:
        return True
    test = row.split("[", 1)[0]
    known = {*plain.failing, *(e.removesuffix(" (the program crashed)") for e in plain.errors)}
    of_test = [r for r in plain.passed if r.split("[", 1)[0] == test]
    return bool(of_test) and not any(r.split("[", 1)[0] == test for r in known)


def _judge(
    m: dict[str, Any], python: Path, helpers: list[str], unmutated: dict[str, Outcome]
) -> str:
    """Run one entry, print what it came to and give its verdict.

    ``unmutated`` holds the run without a change of every set of rows seen so far.
    """
    name = m["name"]
    baseline = is_baseline(m)
    if not baseline and str(name).startswith("baseline"):
        print(f"[mut] {name}: REFUSED, named as a baseline but it holds a change; rename it")
        return "refused"
    ran = _run(m, python, helpers, mutate=not baseline)
    if ran.stopped:
        return ran.stopped
    failing, errors = list(ran.rows.failing), list(ran.rows.errors)
    if baseline:
        unmutated.setdefault(_set_of(m), ran)
        verdict = "green" if ran.green else "NOT GREEN"
    elif failing:
        if _set_of(m) not in unmutated:
            unmutated[_set_of(m)] = _run(m, python, helpers, mutate=False)
        plain = unmutated[_set_of(m)]
        if plain.stopped:
            errors += [f"{row} (not judged)" for row in failing]
            failing = []
            why = "timed out" if plain.stopped == "timeout" else "was refused"
            verdict = f"not judged (the run without the mutant {why})"
        else:
            red_anyway = [row for row in failing if not _green_without(row, plain.rows)]
            failing = [row for row in failing if row not in red_anyway]
            errors += [f"{row} (not green without the mutant)" for row in red_anyway]
            verdict = "killed" if failing else "not a kill (not green without the mutant)"
    elif ran.code in (0, 5) and not ran.rows.passed and not errors:
        verdict = "not judged (no row ran)"
    else:
        verdict = "survived" if ran.code == 0 else "not a kill (errors only)"
    print(f"[mut] {name}: {verdict} | rc {ran.code} | {ran.tail}")
    for row in failing[:4]:
        print(f"[mut]     red at {row.split('::', 1)[1]}")
    for row in errors[:4]:
        print(f"[mut]     error (not counted) at {row.split('::', 1)[1]}")
    return verdict


def main(argv: list[str]) -> int:
    """Run every entry of the list named in ``argv[1]``; print each verdict and a tally."""
    if _git("status", "--porcelain").strip():
        print("[mut] the worktree is not clean; mutants run on a commit")
        return 2
    python = Path.cwd() / os.environ.get("MUT_VENV", ".venv") / "bin" / "python"
    mutants: list[dict[str, Any]] = json.loads(Path(argv[1]).read_text())
    if len(argv) > 2:
        unknown = set(argv[2:]) - {m["name"] for m in mutants}
        if unknown:
            print(f"[mut] not in the list: {sorted(unknown)}")
            return 2
        mutants = [m for m in mutants if is_baseline(m) or m["name"] in argv[2:]]
    helpers = [line for line in _git("ls-files", "tests").splitlines() if line.count("/") == 1]
    print(f"[mut] HEAD {_git('rev-parse', 'HEAD').strip()}, {len(mutants)} runs")
    tally: dict[str, int] = {}
    unmutated: dict[str, Outcome] = {}
    for i, m in enumerate(mutants):
        verdict = _judge(m, python, helpers, unmutated)
        tally[verdict] = tally.get(verdict, 0) + 1
        if i == 0 and is_baseline(m) and verdict != "green":
            print("[mut] the first baseline is not green; no mutant is run against it")
            return 1
    if not tally:
        print("[mut] the list holds no entry; nothing was run")
        return 2
    print("[mut] tally:", json.dumps(tally, sort_keys=True))
    return 0 if set(tally) <= {"green", "killed"} else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
