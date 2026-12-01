"""A raw session is ended with every process it started, and nothing else is ever signalled.

A session leads a process group and a POSIX session of its own. A tool's command runs in a
group of its own, so a kill of the session's group leaves it running, handed to init once the
session is dead, and free to make a place again by its full path after the round has read and
moved the trial. These rows spawn a stand-in session whose children do exactly that (one in a
group of its own, one in the session's group, each writing a file by its full path, making
its directory again when it is gone) and end it both ways the arm does: as the process's own
unreaped child, and as a session an earlier runner left.

The other half: a resume holds no child, so the session's pid may be another process's by
then. Nothing is signalled by a group's or a session's id unless the leader still runs with
its recorded start time; with the leader gone only the processes seen while it lived are
signalled, each by its own start time.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from physgate.evaluation.per_role.arms import raw
from physgate.orchestrator.processes import Proc, started_at

WRITER = (
    "import os, sys, time\n"
    "while True:\n"
    "    os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)\n"
    "    open(sys.argv[1], 'w').write('x')\n"
    "    time.sleep(0.02)\n"
)
LEADER = (
    "import subprocess, sys, time\n"
    "out, writer = sys.argv[1], sys.argv[2]\n"
    "own = subprocess.Popen([sys.executable, '-c', writer, out + '/made/own-group'],"
    " process_group=0)\n"
    "same = subprocess.Popen([sys.executable, '-c', writer, out + '/made/same-group'])\n"
    "open(out + '/pids.tmp', 'w').write(f'{own.pid} {same.pid}')\n"
    "import os; os.rename(out + '/pids.tmp', out + '/pids')\n"
    "time.sleep(300)\n"
)
NEVER = "Thu Jan  1 00:00:00 1970"


def _runs(pid: int) -> bool:
    try:
        return started_at(pid) is not None
    except OSError:
        return True


def _wait_gone(pids: list[int], within: float = 5.0) -> list[int]:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline and any(_runs(pid) for pid in pids):
        time.sleep(0.05)
    return [pid for pid in pids if _runs(pid)]


def _kill(pids: list[int]) -> None:
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            continue


@pytest.fixture
def session(tmp_path: Path) -> Iterator[tuple[subprocess.Popen[bytes], str, list[int], Path]]:
    """A stand-in session and its two children: the process, its start, their pids, the place."""
    process = subprocess.Popen(
        [sys.executable, "-c", LEADER, str(tmp_path), WRITER], start_new_session=True
    )
    children: list[int] = []
    try:
        deadline = time.monotonic() + 20
        while not (tmp_path / "pids").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        children = [int(pid) for pid in (tmp_path / "pids").read_text().split()]
        while time.monotonic() < deadline and not all(
            (tmp_path / "made" / name).exists() for name in ("own-group", "same-group")
        ):
            time.sleep(0.02)
        started = started_at(process.pid)
        assert started is not None
        yield process, started, children, tmp_path / "made"
    finally:
        _kill([*children, process.pid])
        process.wait()


def _never_made_again(made: Path) -> bool:
    shutil.rmtree(made, ignore_errors=True)
    time.sleep(0.4)
    return not made.exists()


def test_the_session_s_own_end_leaves_no_child_that_left_its_group_to_write_again(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    process, started, children, made = session
    assert os.getpgid(children[0]) != process.pid and os.getsid(children[0]) == process.pid
    raw.end_with_its_tree(process, started)
    assert process.returncode is not None
    assert _wait_gone(children) == []
    assert _never_made_again(made)


def test_a_session_an_earlier_runner_left_is_ended_with_its_whole_tree(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    process, started, children, made = session
    left = raw.end_left_tree(process.pid, started, 2.0)
    assert left == []
    process.wait()
    assert _wait_gone(children) == []
    assert _never_made_again(made)


def test_a_child_seen_while_the_session_lived_is_ended_by_its_own_start_once_the_leader_is_gone(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process, started, children, made = session
    seen = raw.whole_tree(process.pid, lambda: raw.leads_still(process.pid, started))
    assert {proc.pid for proc in seen} >= set(children)
    process.kill()
    process.wait()
    # The leader is gone: nothing may now be signalled by its id, or looked for through it.
    by_id: list[object] = []

    def killpg(*args: object) -> None:
        by_id.append(args)

    def members(leader: int) -> list[Proc]:
        by_id.append(leader)
        return []

    monkeypatch.setattr(os, "killpg", killpg)
    monkeypatch.setattr(raw, "session_members", members)
    left = raw.kill_whole_tree(process.pid, seen, lambda: raw.leads_still(process.pid, started))
    assert left == [] and by_id == []
    assert _wait_gone(children) == []
    assert _never_made_again(made)


def test_a_pid_that_is_another_process_s_by_now_is_never_signalled_nor_its_group(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    # The stand-in is here the unrelated process that got the dead session's pid: it runs,
    # it leads a group and a session, and its start time is not the recorded one.
    process, _started, children, _made = session
    assert raw.end_left_tree(process.pid, NEVER, 0.2) == []
    assert raw.whole_tree(process.pid, lambda: raw.leads_still(process.pid, NEVER)) == []
    time.sleep(0.3)
    assert process.poll() is None and all(_runs(pid) for pid in children)


def test_a_process_at_a_seen_pid_with_another_start_time_is_not_the_one_seen(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    process, _started, children, _made = session
    reused = [Proc(pid, 1, NEVER) for pid in (process.pid, *children)]
    assert raw.kill_whole_tree(process.pid, reused, lambda: False) == []
    time.sleep(0.3)
    assert process.poll() is None and all(_runs(pid) for pid in children)


def test_a_leader_that_ends_between_two_looks_takes_what_the_second_found_with_it(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    process, _started, _children, _made = session
    # Confirmed before the look and no longer after it: what the look found is dropped,
    # since the id it was found through may have been another's by then.
    answers = iter([True, False])
    assert raw.whole_tree(process.pid, lambda: next(answers, False)) == []
