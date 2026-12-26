"""A session whose recorded start is the same instant in another time zone is not another process.

``ps`` prints a start time in the machine's own zone, and the record holds what it printed. If the
zone changes while a session runs, the same start reads hours apart. The stop used to take that
for a pid now held by another process: it signalled nothing, the wall clock waited without limit,
and a resume went on beside a session that could still write. Which of the two it is cannot be
told from the strings alone, so nothing is concluded: the stop and the resume say so and refuse.
"""

from __future__ import annotations

import contextlib
import os
import signal
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_a_stop_leaves_nothing_running import family

from physgate.evaluation.per_role.arms.raw import BudgetWatch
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


def _end(pid: int) -> None:
    """Kill the child a failed test left, so that none outlives it."""
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)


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


@pytest.mark.parametrize("by", ["its wall clock", "its watch"])
def test_a_session_ended_a_zone_apart_takes_what_left_its_group_with_it(
    tmp_path: Path, by: str
) -> None:
    # The runtime starts each command in a process group of its own, which a kill of the
    # session's group does not reach.
    process, pid, child = family(tmp_path, session="live")
    try:
        recorded = _moved(started_at(pid), timedelta(hours=8))
        clock, cause = (0.2, None) if by == "its wall clock" else (60.0, "stalled")
        began = time.monotonic()
        # Raised to the caller all the same: what else the session left cannot be told by its
        # record, so its end is not confirmed.
        with pytest.raises(ProcessTableError, match="time zone"):
            await_session(process, recorded, clock, stop_when=lambda: cause)
        assert time.monotonic() - began < 15
        assert started_at(child) is None and started_at(pid) is None
        # Not reaped: its group is still its own, for the caller to kill.
        assert process.returncode is None
    finally:
        kill_own(process)
        _end(child)
    assert process.returncode is not None


def test_the_raw_arm_s_watch_ends_a_session_a_zone_apart_with_what_left_its_group(
    tmp_path: Path,
) -> None:
    process, pid, child = family(tmp_path, session="live")
    try:
        recorded = _moved(started_at(pid), timedelta(hours=8))
        watch = BudgetWatch(tmp_path / "stream", 1, process, recorded)
        watch._stop("budget_exhausted")
        assert started_at(child) is None and process.returncode is not None
        # The stop is still recorded as one that failed: the result is refused.
        assert watch.stop_error is not None and "time zone" in watch.stop_error
    finally:
        kill_own(process)
        _end(child)
