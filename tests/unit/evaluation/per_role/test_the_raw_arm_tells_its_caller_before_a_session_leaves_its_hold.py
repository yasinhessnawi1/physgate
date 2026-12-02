"""The raw arm tells its caller before a session leaves its hold, and runs none where that fails.

A session's process is spawned held: it runs nothing until the arm lets it go. Before that, and
before the session's process facts are written, the arm calls what its setup was given
(``before_release``): the caller's own record that a session is about to run. A round keeps a
ledger line by it, so whether a session ever ran is said by the ledger, never by what lies in a
trial's place. Where the call raises, the held process is stopped having run nothing, no process
facts are written, and what was raised is raised.

The stand-in session writes a file as its first act: it is there exactly where the session ran.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from task_fixtures import own_task
from test_the_raw_arm_s_credential_is_handled_as_a_role_session_s import _script, _setup

from physgate.evaluation.per_role.arms import raw
from physgate.evaluation.tiers.task import parse_task

TASK = parse_task(json.dumps(own_task()).encode())


class _NotKeptError(RuntimeError):
    """The caller could not keep its record."""


def _session(tmp_path: Path) -> tuple[Path, Path]:
    """A stand-in session that says it ran, and where it says so."""
    ran = tmp_path / "ran"
    return _script(tmp_path / "claude", f"echo ran > {ran}\n"), ran


def test_the_caller_is_told_once_while_the_session_is_held_and_before_its_process_facts(
    tmp_path: Path,
) -> None:
    binary, ran = _session(tmp_path)
    work = tmp_path / "w"
    seen: list[tuple[bool, bool, bool]] = []
    given: list[dict[str, object]] = []

    def told(**facts: object) -> None:
        # Nothing of the session has run, its stream is there to be written, no facts yet.
        sdir = work / "session"
        there = (sdir / "stdout.jsonl").exists()
        seen.append((ran.exists(), (sdir / "process.json").exists(), there))
        given.append(facts)

    raw.run_raw(TASK, replace(_setup(tmp_path, binary), before_release=told), work, cap=10**9)
    assert seen == [(False, False, True)]
    assert ran.exists() and (work / "session" / "process.json").exists()
    # The caller is given the held process's facts itself, to keep where the session cannot
    # write: the same the arm then writes in the session's place.
    written = json.loads((work / "session" / "process.json").read_text())
    assert given == [{key: written[key] for key in ("pid", "started", "session_id")}]


def test_a_session_whose_caller_could_not_keep_its_record_runs_nothing(tmp_path: Path) -> None:
    binary, ran = _session(tmp_path)
    work = tmp_path / "w"

    def told(**_facts: object) -> None:
        raise _NotKeptError

    with pytest.raises(_NotKeptError):
        raw.run_raw(TASK, replace(_setup(tmp_path, binary), before_release=told), work, cap=10**9)
    assert not ran.exists()
    assert not (work / "session" / "process.json").exists()


def test_a_setup_given_nothing_to_tell_runs_its_session_as_before(tmp_path: Path) -> None:
    binary, ran = _session(tmp_path)
    setup = _setup(tmp_path, binary)
    assert setup.before_release is None
    raw.run_raw(TASK, setup, tmp_path / "w", cap=10**9)
    assert ran.exists()


def test_what_a_setup_tells_is_no_pin_and_makes_no_two_setups_differ(tmp_path: Path) -> None:
    binary, _ = _session(tmp_path)
    setup = _setup(tmp_path, binary)
    told = replace(setup, before_release=lambda: None)
    assert told == setup
    assert raw.pins(TASK, told) == raw.pins(TASK, setup)
