"""``scripts/mutation/run_mutants.py``: what it calls a kill, a green baseline and a good run.

A kill is the word a rule's test is trusted on, so each case here that must not be a kill stands
beside a near one that must be. The runs are real ones, on a tiny repository of the test's own.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "mutation"))

import run_mutants  # noqa: E402
from mutant_repo import SCRIPTS, baseline, drive, mutant, tiny  # noqa: E402


def _verdict(said: str, name: str) -> str:
    lines = [x for x in said.splitlines() if x.startswith(f"[mut] {name}: ")]
    assert len(lines) == 1, said
    return lines[0].removeprefix(f"[mut] {name}: ").split(" | ")[0]


def test_a_mutant_named_as_a_baseline_is_refused_and_never_called_green(tmp_path: Path) -> None:
    repo = tiny(tmp_path)
    rows = "test_sum.py"
    entries = [baseline("baseline_first", rows), mutant("baseline_sum", rows), mutant("sum", rows)]
    done = drive(repo, "run_mutants.py", entries)
    assert _verdict(done.stdout, "baseline_first") == "green"
    assert _verdict(done.stdout, "baseline_sum").startswith("REFUSED, named as a baseline")
    assert _verdict(done.stdout, "sum") == "killed"
    assert done.returncode == 1, done.stdout
    # Named after the list, only what was asked for runs beside the true baselines.
    done = drive(repo, "run_mutants.py", entries, "sum")
    assert "baseline_sum" not in done.stdout
    assert done.returncode == 0, done.stdout


def test_a_row_that_is_red_without_the_mutant_kills_nothing(tmp_path: Path) -> None:
    repo = tiny(tmp_path)
    entries = [
        baseline("baseline_first", "test_sum.py"),
        mutant("held_to_a_red_row", "test_red.py"),
        mutant("held_to_a_red_and_a_green_row", "test_half.py"),
    ]
    done = drive(repo, "run_mutants.py", entries)
    said = done.stdout
    assert _verdict(said, "held_to_a_red_row") == "not a kill (not green without the mutant)"
    assert _verdict(said, "held_to_a_red_and_a_green_row") == "killed"
    assert "error (not counted) at test_red (not green without the mutant)" in said
    assert "red at test_sum" in said and "red at test_red" not in said
    assert done.returncode == 1


def test_a_row_only_the_mutant_makes_is_held_to_its_test_s_other_rows(tmp_path: Path) -> None:
    entry = mutant("one_more_case", "test_cases.py", "CASES = [1, 7]\n", "CASES = [1]\n")
    done = drive(tiny(tmp_path), "run_mutants.py", [entry])
    assert _verdict(done.stdout, "one_more_case") == "killed"
    assert done.returncode == 0, done.stdout


@pytest.mark.parametrize("rows", ["test_cases_one_red.py", "test_cases_none.py"])
def test_a_row_only_the_mutant_makes_kills_nothing_without_a_green_row_beside_it(
    tmp_path: Path, rows: str
) -> None:
    entry = mutant("one_more_case", rows, "CASES = [1, 7]\n", "CASES = [1]\n")
    done = drive(tiny(tmp_path), "run_mutants.py", [entry])
    said = _verdict(done.stdout, "one_more_case")
    assert said == "not a kill (not green without the mutant)", done.stdout
    assert "error (not counted) at test_case[7] (not green without the mutant)" in done.stdout
    assert done.returncode == 1


@pytest.mark.parametrize(
    "more",
    [
        {"args": ["--maxfail=4"]},
        {"data": ["tests/unit/more.txt"]},
        {"paths": ["tests/unit/more.txt"]},
    ],
    ids=["args", "data", "paths"],
)
def test_a_green_run_is_shared_only_by_entries_whose_rows_run_alike(
    tmp_path: Path, more: dict[str, list[str]]
) -> None:
    rows = "test_beside.py"
    entries = [
        baseline("baseline_first", rows),
        mutant("alike", rows),
        mutant("otherwise", rows) | more,
    ]
    said = drive(tiny(tmp_path), "run_mutants.py", entries).stdout
    assert _verdict(said, "alike") == "killed"
    assert _verdict(said, "otherwise") == "not a kill (not green without the mutant)"


def test_a_run_in_a_tool_environment_shares_no_green_run_with_one_without() -> None:
    entry = mutant("sum", "test_sum.py")
    assert run_mutants._set_of(entry) == run_mutants._set_of(entry | {"name": "other"})
    assert run_mutants._set_of(entry) != run_mutants._set_of(entry | {"tool_environment": True})


@pytest.mark.parametrize(
    ("stopped", "said"),
    [
        ("refused", "not judged (the run without the mutant was refused)"),
        ("timeout", "not judged (the run without the mutant timed out)"),
    ],
)
def test_a_run_without_the_mutant_that_never_came_to_rows_says_so(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], stopped: str, said: str
) -> None:
    red = run_mutants.Outcome(code=1, rows=run_mutants.Rows(failing=("test_sum::test_sum",)))

    def ran(m: object, python: Path, helpers: list[str], *, mutate: bool) -> run_mutants.Outcome:
        return red if mutate else run_mutants.Outcome(stopped)

    monkeypatch.setattr(run_mutants, "_run", ran)
    unmutated: dict[str, run_mutants.Outcome] = {}
    # The second entry of the set reads the same stopped run.
    for name in ("one", "two"):
        entry = mutant(name, "test_sum.py")
        assert run_mutants._judge(entry, Path("python"), [], unmutated) == said
        printed = capsys.readouterr().out
        assert _verdict(printed, name) == said
        assert "error (not counted) at test_sum (not judged)" in printed
        assert "not green without" not in printed and "red at" not in printed


def test_a_list_that_holds_nothing_is_no_good_run(tmp_path: Path) -> None:
    done = drive(tiny(tmp_path), "run_mutants.py", [])
    assert done.returncode == 2, done.stdout
    assert "nothing was run" in done.stdout


def test_a_crash_is_no_kill_though_the_row_s_source_holds_the_word(tmp_path: Path) -> None:
    rows = "test_word.py"
    entries = [
        baseline("baseline_first", rows),
        mutant("crashes", rows, "    return a + c\n"),
        mutant("wrong_sum", rows),
    ]
    done = drive(tiny(tmp_path), "run_mutants.py", entries)
    assert _verdict(done.stdout, "crashes") == "not a kill (errors only)"
    assert _verdict(done.stdout, "wrong_sum") == "killed"


def test_a_crashed_program_is_no_kill_and_its_wrong_answer_is_one(tmp_path: Path) -> None:
    rows = "test_program.py"
    entries = [
        baseline("baseline_first", rows),
        mutant("crashes", rows, "    return a + c\n"),
        mutant("wrong_sum", rows),
    ]
    done = drive(tiny(tmp_path), "run_mutants.py", entries)
    assert _verdict(done.stdout, "crashes") == "not a kill (errors only)"
    assert _verdict(done.stdout, "wrong_sum") == "killed"


def test_rows_that_were_all_skipped_judge_nothing(tmp_path: Path) -> None:
    repo = tiny(tmp_path)
    done = drive(repo, "run_mutants.py", [baseline("baseline_first", "test_skipped.py")])
    assert _verdict(done.stdout, "baseline_first") == "NOT GREEN"
    assert done.returncode == 1
    entries = [baseline("baseline_first", "test_sum.py"), mutant("unseen", "test_skipped.py")]
    done = drive(repo, "run_mutants.py", entries)
    assert _verdict(done.stdout, "unseen") == "not judged (no row ran)"
    assert done.returncode == 1


@pytest.mark.parametrize(
    ("last", "status"),
    [
        (mutant("killed", "test_sum.py"), 0),
        (mutant("survives", "test_sum.py", "    return b + a\n"), 1),
        (mutant("stale", "test_sum.py", old="    return a * b\n"), 1),
        (mutant("no_such_file", "test_sum.py") | {"file": "src/physgate/gone.py"}, 1),
        (mutant("crashes", "test_sum.py", "    return a + c\n"), 1),
        (baseline("baseline_last", "test_red.py"), 1),
    ],
    ids=["killed", "survived", "stale", "file-gone", "crash", "red-last-baseline"],
)
def test_the_exit_status_says_whether_every_mutant_was_killed(
    tmp_path: Path, last: dict[str, object], status: int
) -> None:
    done = drive(
        tiny(tmp_path), "run_mutants.py", [baseline("baseline_first", "test_sum.py"), last]
    )
    assert "tally" in done.stdout, done.stderr
    assert done.returncode == status, done.stdout


# --- Which failure is a program's crash --------------------------------------------------------

#: Each row's body, by the row's name; ``go(code, out)`` runs a program that prints ``out`` and
#: exits with ``code``.
CRASHES = {
    "plain": "done = go(1)\n    assert done.returncode == 0, done.stderr",
    "tuple": 'done = go(1)\n    assert (done.returncode, done.stderr) == (0, "")',
    "a_call": "assert go(1).returncode == 0",
    "an_attribute": "run.done = go(1)\n    assert run.done.returncode == 0",
    "zero_first": "done = go(1)\n    assert 0 == done.returncode",
    "not_the_code": "done = go(1)\n    assert not done.returncode",
    "over_lines": (
        'done = go(1, "x")\n    assert (\n        done.stdout,\n        done.returncode,\n'
        '    ) == (\n        "y",\n        0,\n    ), done.stderr'
    ),
    "code_last": 'done = go(1)\n    assert "q" not in done.stdout and done.returncode == 0',
    "in_a_helper": "exits_well(go(1))",
    "a_long_message": 'done = go(1)\n    assert (done.returncode, 1) == (0, 2), "long " * 400',
    "two_programs": "assert [go(0).returncode, go(1).returncode] == [0, 0]",
}
KILLS = {
    "wrong_answer": 'done = go(0, "x")\n    assert (done.returncode, done.stdout) == (0, "y")',
    "wrong_answer_first": (
        'done = go(0, "x" * 500)\n    assert (done.stdout, done.returncode) == ("y", 0)'
    ),
    "wrong_answer_beside": 'done = go(0)\n    assert "a" in done.stdout and done.returncode == 0',
    "ten_is_not_0": (
        "done = go(0)\n    assert len(done.args) - 3 + 10 == 0 or done.args == 0, done.args"
    ),
    "another_code_expected": "done = go(0)\n    assert done.returncode == 2",
    "not_even_a_program": "assert 1 == 0",
    "did_not_raise": "with pytest.raises(ValueError):\n        go(0)",
    "raised_bare": "raise AssertionError",
}


def test_a_failure_at_an_exit_code_of_0_is_read_in_every_spelling(tmp_path: Path) -> None:
    head = (
        "import subprocess\nimport sys\n\nimport pytest\n\n\nclass run:\n    done = None\n\n\n"
        'def go(code, out=""):\n'
        "    program = f\"print({out!r}, end=''); raise SystemExit({code})\"\n"
        "    return subprocess.run([sys.executable, '-c', program], capture_output=True, text=True)"
        '\n\n\ndef exits_well(done):\n    assert (done.returncode, done.stderr) == (0, "")\n'
    )
    rows = "".join(f"\n\ndef test_{n}():\n    {b}\n" for n, b in {**CRASHES, **KILLS}.items())
    (tmp_path / "test_rows.py").write_text(head + rows)
    junit = tmp_path / "junit.xml"
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-n", "0", "-p", "no:cacheprovider"]
        + [f"--junitxml={junit}", f"--basetemp={tmp_path / 'bt'}", "test_rows.py"],
        cwd=tmp_path,
        capture_output=True,
        check=False,
    )
    read = run_mutants.read_rows(junit)
    assert read.passed == ()
    assert set(read.failing) == {f"test_rows::test_{n}" for n in KILLS}
    assert set(read.errors) == {f"test_rows::test_{n} (the program crashed)" for n in CRASHES}


# --- The shipped lists -------------------------------------------------------------------------


def test_no_shipped_entry_named_as_a_baseline_holds_a_change() -> None:
    lists = sorted((SCRIPTS / "mutation").glob("*.json"))
    assert lists
    for listed in lists:
        for entry in json.loads(listed.read_text()):
            if entry["name"].startswith("baseline"):
                assert run_mutants.is_baseline(entry), (listed.name, entry["name"])
