"""A session whose recorded start is the same instant in another time zone is not another process.

``ps`` prints a start time in the machine's own zone, and the record holds what it printed. If the
zone changes while a session runs, the same start reads hours apart. The stop used to take that
for a pid now held by another process: it signalled nothing, the wall clock waited without limit,
and a resume went on beside a session that could still write. Which of the two it is cannot be
told from the strings alone, so nothing is concluded: the stop and the resume say so and refuse.
"""

from __future__ import annotations

import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_a_stop_leaves_nothing_running import family

from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.processes import (
    ProcessTableError,
    is_session,
    kill_own,
    started_at,
    stop_tree,
)
from physgate.reviewers.ending import await_session

FORM = "%a %b %d %H:%M:%S %Y"


def _moved(started: str | None, by: timedelta) -> str:
    assert started is not None
    return (datetime.strptime(started, FORM) + by).strftime(FORM)


@pytest.mark.parametrize(
    "by",
    [timedelta(hours=8), timedelta(hours=-26), timedelta(minutes=345), timedelta(minutes=-15)],
)
def test_the_stop_and_the_resume_refuse_a_start_a_zone_apart(tmp_path: Path, by: timedelta) -> None:
    parent, pid, child = family(tmp_path, session="live")
    try:
        recorded = _moved(started_at(pid), by)
        with pytest.raises(ProcessTableError, match="time zone"):
            stop_tree(pid, recorded)
        with pytest.raises(ProcessTableError, match="time zone") as caught:
            is_session(pid, recorded, "live")
        # A refusal the commands print in words, not a fault of the program.
        assert isinstance(caught.value, OrchestratorError)
        assert started_at(pid) is not None and started_at(child) is not None
    finally:
        stop_tree(pid)
        parent.wait()


@pytest.mark.parametrize(
    "by",
    [
        timedelta(seconds=1),
        timedelta(hours=8, seconds=1),
        timedelta(minutes=10),
        timedelta(hours=26, minutes=15),
    ],
)
def test_a_start_no_zone_explains_is_another_process_as_before(
    tmp_path: Path, by: timedelta
) -> None:
    parent, pid, _child = family(tmp_path, session="live")
    try:
        recorded = _moved(started_at(pid), by)
        assert stop_tree(pid, recorded) == 0
        assert is_session(pid, recorded, "live") is False
        assert started_at(pid) is not None
    finally:
        stop_tree(pid)
        parent.wait()


def test_a_process_that_does_not_name_the_session_is_not_it_whatever_its_start(
    tmp_path: Path,
) -> None:
    parent, pid, _child = family(tmp_path, session="another")
    try:
        assert is_session(pid, _moved(started_at(pid), timedelta(hours=8)), "live") is False
        assert is_session(pid, started_at(pid), "another") is True
        assert is_session(pid, None, "another") is False
    finally:
        stop_tree(pid)
        parent.wait()


def test_the_wall_clock_does_not_wait_for_a_session_it_cannot_stop() -> None:
    process = subprocess.Popen(["/bin/sleep", "20"], start_new_session=True)
    try:
        recorded = _moved(started_at(process.pid), timedelta(hours=8))
        began = time.monotonic()
        # Raised to the caller, which kills the session as its own child.
        with pytest.raises(OSError, match="time zone"):
            await_session(process, recorded, 0.2)
        assert time.monotonic() - began < 15
    finally:
        kill_own(process)
    assert process.returncode is not None
