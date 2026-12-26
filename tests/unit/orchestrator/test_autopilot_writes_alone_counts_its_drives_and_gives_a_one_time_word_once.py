"""``physgate autopilot`` writes only while it drives alone, and says what it really did.

A second driver on a run is refused its drive, and used to write its rules' lines all the same:
the first driver's next line was then refused and its session lost. Each line is written under
the run directory's lock now. The line that says why the command stopped gives the drives it
began, however it ended. A person's word that a refused credential was replaced is given to
``resume`` until a drive has resumed the run, and no more: a second drive with it is refused.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import signal
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest
from loop_fakes import Rig
from test_a_person_s_restart_may_re_plan_its_module_once import Endpoint
from test_autopilot_restarts_a_module_at_level5_and_stops_cleanly import (
    _args,
    _level5,
    _main,
    _ports,
    _rules,
)

from physgate.orchestrator import autopilot as autopilot_module
from physgate.orchestrator import replan
from physgate.orchestrator.autopilot import STOPS_FILE, autopilot, recheck_finds
from physgate.orchestrator.cli import add_parsers
from physgate.orchestrator.events import Resumed, read_events
from physgate.orchestrator.exceptions import QueueError

WAITS, REFUSED = 75, 2
WORD = "--credential-replaced"


@contextmanager
def _driven(run_dir: Path) -> Iterator[int]:
    """Another command drives the run: it holds the directory's lock."""
    held = os.open(run_dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield held
    finally:
        os.close(held)


def _stop(rig: Rig) -> dict[str, object]:
    line: dict[str, object] = json.loads((rig.run_dir / STOPS_FILE).read_text().splitlines()[-1])
    return line


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(autopilot_module, "DRIVER_WAIT_S", 0.2)


# -- alone ---------------------------------------------------------------------------------------


@pytest.mark.usefixtures("quick")
def test_every_line_the_command_writes_itself_is_refused_while_another_drives(
    tmp_path: Path,
) -> None:
    rig = _level5(tmp_path / "run")
    log = rig.run_dir / "events.jsonl"
    before = log.read_bytes()
    writers: dict[str, Callable[[], object]] = {
        "a decision by rule": autopilot_module._decide(rig.run_dir),
        "the limit's reset": lambda: autopilot_module._resumed(rig.run_dir),
        "a restart's line": lambda: autopilot_module._write(
            rig.run_dir, {"rule": "restart_replan", "subtask_id": "s2", "detail": "re-planned"}
        ),
        "a reading of the finds": lambda: recheck_finds(rig.run_dir, tmp_path),
    }
    wrote = []
    with _driven(rig.run_dir):
        for name, write in writers.items():
            try:
                write()
            except QueueError:
                continue
            wrote.append(name)
    assert wrote == []
    assert log.read_bytes() == before
    assert not (rig.run_dir / "decisions.jsonl").exists()


@pytest.mark.usefixtures("quick")
def test_a_decision_and_its_line_are_written_under_one_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _level5(tmp_path / "run")
    free: list[bool] = []

    def decided(*_args: object) -> list[object]:
        try:
            with _driven(rig.run_dir):
                free.append(True)
        except BlockingIOError:
            free.append(False)
        return []

    monkeypatch.setattr("physgate.orchestrator.autonomy.decide_open_items", decided)
    autopilot_module._decide(rig.run_dir)()
    assert free == [False]
    # And given back after.
    with _driven(rig.run_dir):
        pass


@pytest.mark.usefixtures("quick")
@pytest.mark.parametrize("ended", ["restarted", "refused"])
def test_a_restart_s_own_line_is_not_written_beside_another_driver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ended: str
) -> None:
    rig = _level5(tmp_path / "run")
    log = rig.run_dir / "events.jsonl"
    before = log.read_bytes()
    monkeypatch.setattr("physgate.orchestrator.autonomy.owed_restarts", lambda *_a: ["s2"])

    def restart_role(*_args: object, **_given: object) -> object:
        if ended == "refused":
            raise QueueError("the restart is refused")
        proposal = type("Proposal", (), {"sha256": "0" * 64})
        return type("Done", (), {"proposal": proposal})

    monkeypatch.setattr("physgate.orchestrator.restart.restart_role", restart_role)
    # The re-plan's folder is there, so no call is made: the module restarts as it was.
    replan.call_dir(rig.run_dir, "s2", 1).mkdir(parents=True)
    endpoint = Endpoint()
    restart = autopilot_module._restart(rig.run_dir, brief=b"", ports=_ports(rig, endpoint))
    said = "written"
    with _driven(rig.run_dir):
        try:
            restart()
        except QueueError as exc:
            said = str(exc)
    assert "autopilot writes nothing to the run's record and stops" in said
    assert log.read_bytes() == before and endpoint.sent == []
    # And written once nothing else drives the run.
    restart()
    wrote = {"restarted": "restart_replan", "refused": "restart_refused"}[ended]
    assert _rules(rig) == [wrote]


def test_a_look_of_another_command_does_not_end_this_one(tmp_path: Path) -> None:
    rig = _level5(tmp_path / "run")
    held = os.open(rig.run_dir, os.O_RDONLY | os.O_DIRECTORY)
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    look = threading.Timer(0.3, os.close, [held])
    look.start()
    began = time.monotonic()
    said = "written"
    try:
        autopilot_module._resumed(rig.run_dir)
    except QueueError as exc:
        said = str(exc)
    look.join()
    assert said == "written" and _rules(rig) == ["limit_resumed"]
    assert time.monotonic() - began >= 0.2


def test_nothing_is_written_after_a_resume_that_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _level5(tmp_path / "run")
    read: list[Path] = []
    monkeypatch.setattr(autopilot_module, "recheck_finds", lambda run, *_a: read.append(run))
    endpoint = Endpoint()
    ports = _ports(rig, endpoint)
    before = (rig.run_dir / "events.jsonl").read_bytes()
    assert autopilot(_args(rig, tmp_path), lambda _argv: REFUSED, ports=ports) == REFUSED
    assert read == [] and endpoint.sent == []
    assert (rig.run_dir / "events.jsonl").read_bytes() == before
    # After a drive that ran, the finds are read as they were.
    assert autopilot(_args(rig, tmp_path, max_drives=1), lambda _argv: 0, ports=ports) != REFUSED
    assert read == [rig.run_dir]


# -- the drives it says --------------------------------------------------------------------------


@pytest.mark.parametrize("drives", [1, 3])
def test_a_stop_in_a_wait_says_the_drives_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drives: int
) -> None:
    rig = _level5(tmp_path / "run")
    monkeypatch.setattr(autopilot_module, "limit_wait", lambda *a, **k: None)
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == drives:
            os.kill(os.getpid(), signal.SIGTERM)

    autopilot(_args(rig, tmp_path), lambda _argv: WAITS, ports=_ports(rig, Endpoint()), sleep=sleep)
    line = _stop(rig)
    assert (line["autopilot_stopped"], line["drives"]) == ("SIGTERM", drives)


def test_an_error_that_ends_the_command_says_the_drives_made(tmp_path: Path) -> None:
    rig = _level5(tmp_path / "run")

    def main(_argv: Sequence[str]) -> int:
        raise OSError("the disk went away")

    with pytest.raises(OSError, match="disk"):
        autopilot(_args(rig, tmp_path), main, ports=_ports(rig, Endpoint()))
    line = _stop(rig)
    assert (line["autopilot_stopped"], line["drives"]) == ("raised", 1)


# -- the word given once -------------------------------------------------------------------------


@pytest.mark.parametrize("word", [WORD, "--cred", "--cr"])
@pytest.mark.parametrize("resumed", [True, False], ids=["a drive resumed it", "none did yet"])
def test_the_word_of_a_replaced_credential_is_given_until_a_drive_resumed_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, word: str, resumed: bool
) -> None:
    rig = _level5(tmp_path / "run")
    monkeypatch.setattr(autopilot_module, "limit_wait", lambda *a, **k: None)
    given: list[list[str]] = []
    line = Resumed.model_construct()  # type: ignore[call-arg]
    monkeypatch.setattr(
        autopilot_module,
        "read_events",
        # An earlier resume stands in the log from the start: it took no word of this command's.
        lambda path: [*read_events(path), line, *([line] if resumed and given else [])],
    )

    def main(argv: Sequence[str]) -> int:
        given.append(list(argv))
        return WAITS

    args = _args(rig, tmp_path, max_drives=2)
    args.rest = ["--", "--confirm", "q1", word, "--install", "x"]
    monkeypatch.setattr(autopilot_module, "_resumed", lambda _run_dir: None)
    autopilot(args, main, ports=_ports(rig, Endpoint()), sleep=lambda _s: None)
    first, second = given
    assert word in first
    assert (word in second) is not resumed
    assert [one for one in first if one != word] == [one for one in second if one != word]


@pytest.mark.parametrize("word", ["--credential-replaced", "--credential", "--cr"])
def test_what_resume_is_given_after_the_word_is_what_its_own_parser_reads(word: str) -> None:
    parser = argparse.ArgumentParser(prog="physgate")
    add_parsers(parser.add_subparsers())
    given = ["resume", "--run-dir", "r", "--target", "t", word, "--confirm", "q1"]
    given += ["--install", "i", "--review-root", "v"]
    asked = parser.parse_args(given)
    after = parser.parse_args(autopilot_module.without_replaced_word(given))
    assert asked.credential_replaced is True and after.credential_replaced is False
    assert {**vars(asked), "credential_replaced": False, "func": None} == {
        **vars(after),
        "func": None,
    }


def test_a_real_resume_takes_the_word_away(tmp_path: Path) -> None:
    # The counting reads the log a real drive writes: a run stopped mid-attempt and resumed.
    rig = _level5(tmp_path / "run")
    before = autopilot_module._resumes(rig.run_dir)
    _main(rig, [])([])  # type: ignore[operator]
    events = read_events(rig.run_dir / "events.jsonl")
    assert autopilot_module._resumes(rig.run_dir) == sum(isinstance(e, Resumed) for e in events)
    assert before == 0
    assert autopilot_module._resumes(tmp_path) == 0
