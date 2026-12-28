"""The mutant scripts that change the checkout itself: ``scripts/mutate_*.py``.

Each runs here in a tiny repository of the test's own, with a mutant and a row of the test's in
place of the script's. No mutant of the harness is applied and none of its rows is run.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import mutate_in_place
import mutate_stop_signals
import mutate_unjudged_scan_hits
import pytest
from mutant_repo import CORE, SCRIPTS, SUM, git, tiny

NAMES = ("mutate_stop_signals", "mutate_usage_limit", "mutate_unjudged_scan_hits")

#: Runs a script's ``main`` on one mutant of the sum and the rows of one file.
STAND_IN = """import signal
import sys
signal.signal(signal.SIGHUP, signal.SIG_DFL)  # whatever the suite itself was started under
import {script} as script
script.MUTANTS = (("sum", "1", {core!r}, {sum!r}, "    return a - b\\n"),)
script.run_rows.__defaults__ and setattr(script.run_rows, "__defaults__", (({rows!r},),))
script.ROWS = ({rows!r},)
sys.argv = ["script", *{args!r}]
raise SystemExit(script.main())
"""

#: Green on the true sum. On a wrong one it says that it runs and waits, as a long row does.
WAITS = """import time
from pathlib import Path

from physgate.core import add


def test_sum():
    if add(1, 2) != 3:
        Path("../running").touch()
        time.sleep(120)
"""


def _repo(tmp_path: Path) -> Path:
    repo = tiny(tmp_path)
    (repo / "tests/unit/test_waits.py").write_text(WAITS)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "waits")
    return repo


def _start(repo: Path, script: str, rows: str, *args: str) -> subprocess.Popen[str]:
    program = STAND_IN.format(script=script, core=CORE, sum=SUM, args=args, rows=rows)
    env = {k: v for k, v in os.environ.items() if k not in ("COLUMNS", "CI", "GITHUB_ACTIONS")}
    env |= {"PYTHONPATH": f"{SCRIPTS}:{repo / 'src'}", "TMPDIR": str(repo.parent)}
    return subprocess.Popen(
        [sys.executable, "-c", program],
        cwd=repo,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


@pytest.mark.parametrize("script", NAMES)
@pytest.mark.parametrize("stop", [signal.SIGTERM, signal.SIGHUP], ids=["term", "hup"])
def test_a_script_told_to_stop_leaves_no_mutant_in_the_source(
    tmp_path: Path, script: str, stop: signal.Signals
) -> None:
    repo = _repo(tmp_path)
    source = (repo / CORE).read_bytes()
    running = _start(repo, script, "tests/unit/test_waits.py")
    try:
        end = time.monotonic() + 60
        while not (tmp_path / "running").exists() and time.monotonic() < end:
            assert running.poll() is None, running.communicate()[0]
            time.sleep(0.05)
        assert (repo / CORE).read_bytes() != source, "the mutant was never applied"
        running.send_signal(stop)
        said, _ = running.communicate(timeout=30)
    finally:
        running.kill()
    assert (repo / CORE).read_bytes() == source
    assert running.returncode == 128 + stop, said


@pytest.mark.parametrize("script", NAMES)
def test_a_script_says_a_kill_and_puts_the_source_back(tmp_path: Path, script: str) -> None:
    repo = _repo(tmp_path)
    # Long enough that a summary line of 80 columns has no room for the reason.
    rows = f"tests/unit/test_{'a_long_name_' * 8}.py"
    (repo / "tests/unit/test_sum.py").rename(repo / rows)
    done = _start(repo, script, rows)
    said, _ = done.communicate(timeout=60)
    assert "1 sum: killed (1 of 1 failing on an assertion)" in said
    assert done.returncode == 0, said
    assert SUM in (repo / CORE).read_text()


@pytest.mark.parametrize("script", NAMES)
@pytest.mark.parametrize("staged", [False, True], ids=["unstaged", "staged"])
def test_a_script_does_not_start_on_a_source_that_differs_from_the_commit(
    tmp_path: Path, script: str, staged: bool
) -> None:
    repo = _repo(tmp_path)
    left = (repo / CORE).read_text() + "# left by a script that was killed\n"
    (repo / CORE).write_text(left)
    if staged:
        git(repo, "add", ".")
    done = _start(repo, script, "tests/unit/test_sum.py")
    said, _ = done.communicate(timeout=60)
    assert done.returncode == 2, said
    assert f"these files differ from HEAD: ['{CORE}']" in said
    assert "baseline" not in said
    assert (repo / CORE).read_text() == left


def test_a_stop_while_the_source_is_put_back_still_puts_it_back(tmp_path: Path) -> None:
    source = tmp_path / "source.py"
    source.write_text("true\n")
    before = signal.getsignal(signal.SIGTERM)
    with (
        pytest.raises(SystemExit),
        mutate_in_place.restored_on_a_stop(),
        mutate_in_place.mutated(source, "wrong\n"),
    ):
        # As where the signal comes between the emptying of the file and its writing.
        source.write_text("")
        try:
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(5)
        finally:
            assert source.read_text() == "true\n"
    assert signal.getsignal(signal.SIGTERM) == before


def test_a_hang_up_the_caller_set_aside_stays_set_aside() -> None:
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        with mutate_in_place.restored_on_a_stop():
            assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
            assert signal.getsignal(signal.SIGTERM) != signal.SIG_IGN
    finally:
        signal.signal(signal.SIGHUP, before)


# --- Only what was asked for -------------------------------------------------------------------


def _never(*_: object) -> tuple[str, str]:
    pytest.fail("rows were run")


@pytest.mark.parametrize("names", [["no-sigtem"], ["{known}", "no-sigtem"]], ids=["alone", "two"])
def test_a_mutant_name_that_is_not_in_the_list_is_refused(
    names: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    known = mutate_stop_signals.MUTANTS[0][0]
    monkeypatch.setattr(mutate_stop_signals, "run_rows", _never)
    monkeypatch.setattr(sys, "argv", ["x", *(n.format(known=known) for n in names)])
    assert mutate_stop_signals.main() == 2
    assert capsys.readouterr().out == "no mutant is named ['no-sigtem']; nothing was run\n"


@pytest.mark.parametrize("words", [["prompts"], ["ui", "prompt"], ["UI"]])
def test_a_word_that_names_no_rules_is_refused(
    words: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(mutate_unjudged_scan_hits, "run_rows", _never)
    monkeypatch.setattr(mutate_unjudged_scan_hits, "run_ui_rows", _never)
    monkeypatch.setattr(sys, "argv", ["x", *words])
    assert mutate_unjudged_scan_hits.main() == 2
    assert "nothing was run" in capsys.readouterr().out


@pytest.mark.parametrize("words", [[], ["python"], ["prompt"], ["ui"]])
def test_each_word_that_names_rules_runs_their_rows_first_unmutated(
    words: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[str] = []

    def rows(label: str, *_: object) -> tuple[str, str]:
        asked.append(label)
        return "error (exit 1)", ""

    monkeypatch.setattr(mutate_unjudged_scan_hits, "run_rows", rows)
    monkeypatch.setattr(mutate_unjudged_scan_hits, "run_ui_rows", rows)
    # The checkout's own sources may hold a change while a branch is worked on.
    monkeypatch.setattr(mutate_in_place, "changed_from_head", lambda *_: [])
    monkeypatch.setattr(sys, "argv", ["x", *words])
    assert mutate_unjudged_scan_hits.main() == 1
    assert asked == ["baseline-first"], capsys.readouterr().out
