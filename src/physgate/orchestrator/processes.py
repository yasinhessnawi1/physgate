"""Stopping a session so that nothing it started is left running.

Measured on 2.1.272: the Bash tool runs each command in a process group of its
own, so killing the session's process group misses it; a SIGKILL of the session
alone left its tool shell running, reparented to init, writing into the worktree
twenty seconds later; and SIGTERM stopped a session and its tool in under a
fifth of a second, leaving nothing. Killing the orchestrator does not stop its
session either: it finished its whole attempt unobserved.

So a stop collects the session's whole process tree by parent pid first, while
the session is still alive and its children are still its children; sends the
session SIGTERM; waits; and then SIGKILLs every collected process that is still
alive and still the same process, told apart from a reused pid by its start
time. A resume stops any session a previous orchestrator left running, found
from the pid and start time recorded when it was spawned, before anything else
touches the worktree or the store.

A process that detached from its parent before the tree was collected escapes
the walk. The hook layer refuses backgrounding in a session's shell; tagging
processes through an environment marker is not possible on macOS, where ``ps``
shows no environment (checked).
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from physgate.orchestrator.exceptions import OrchestratorError

_GRACE_S = 5.0
_POLL_S = 0.05


@dataclass(frozen=True)
class Proc:
    """One process as ``ps`` lists it: pid, parent pid, and start time."""

    pid: int
    ppid: int
    started: str


#: How long ``ps`` has to list the processes.
PS_TIMEOUT_S = 30.0


class ProcessTableError(OSError):
    """The process table could not be read: an empty answer would be taken for "nothing runs"."""


class StartInAnotherZoneError(OrchestratorError, ProcessTableError):
    """A process's start is the recorded one only if the machine's time zone changed since.

    ``ps`` prints a start in the machine's own zone, and a record holds what it printed. Whether
    this is the recorded process cannot be told from that, so nothing is concluded: neither that
    it is the session's, to be signalled, nor that the session is gone.
    """


#: How ``ps`` prints a start time under the C locale.
_LSTART = "%a %b %d %H:%M:%S %Y"
#: Zones lie a whole number of quarters of an hour apart, and at most this far (-12 to +14).
_ZONE_STEP = timedelta(minutes=15)
_ZONES_APART = timedelta(hours=26)


def _a_zone_apart(now: str, recorded: str) -> bool:
    """Whether two start times that differ could be one instant printed in two time zones."""
    try:
        apart = datetime.strptime(now, _LSTART) - datetime.strptime(recorded, _LSTART)
    except ValueError:
        return False
    return bool(apart) and abs(apart) <= _ZONES_APART and not apart % _ZONE_STEP


def _another_zone(pid: int, now: str, recorded: str) -> StartInAnotherZoneError:
    return StartInAnotherZoneError(
        f"process {pid} started at {now!r} and the session's record says {recorded!r}: the same "
        "start if the machine's time zone changed since, so it is neither stopped nor taken for "
        "gone; end that process, or set the time zone back, then ask again"
    )


def table() -> dict[int, Proc]:
    """Every running process on the machine, by pid; zombies are left out.

    Raises:
        ProcessTableError: ``ps`` could not be run, failed, or listed no process of this one's;
            what it printed is not a listing to conclude from.
    """
    try:
        done = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,stat=,lstart="],
            capture_output=True,
            text=True,
            check=False,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            timeout=PS_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        msg = f"ps could not be run: {exc!r}"
        raise ProcessTableError(msg) from exc
    out = done.stdout
    procs: dict[int, Proc] = {}
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) != 4 or not (parts[0].isdigit() and parts[1].isdigit()):
            continue
        # A zombie has finished; it only waits for its parent to collect it.
        if parts[2].startswith("Z"):
            continue
        procs[int(parts[0])] = Proc(int(parts[0]), int(parts[1]), " ".join(parts[3].split()))
    if done.returncode != 0 or os.getpid() not in procs:
        msg = f"ps exited {done.returncode} and listed {len(procs)} processes, not this one"
        raise ProcessTableError(msg)
    return procs


def started_at(pid: int) -> str | None:
    """The start time ``ps`` reports for ``pid``, or ``None`` if it is not running."""
    proc = table().get(pid)
    return proc.started if proc else None


def command_of(pid: int) -> str | None:
    """The command line ``ps`` reports for ``pid``, or ``None`` if it is not running.

    Raises:
        ProcessTableError: ``ps`` could not be run or did not finish in time; that is no
            answer, and "not running" is never concluded from it.
    """
    try:
        done = subprocess.run(
            ["ps", "-ww", "-o", "command=", "-p", str(pid)],
            capture_output=True,
            text=True,
            check=False,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            timeout=PS_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        msg = f"ps could not be run: {exc!r}"
        raise ProcessTableError(msg) from exc
    return done.stdout.strip() or None


def is_session(pid: int, started: str | None, session_id: str) -> bool:
    """Whether ``pid`` is the session the record names, not merely a process that matches.

    The record is a file the session's own user can write. A pid and start time
    alone would let a rewritten record point a resume's stop at any other process
    of that user; the session's own command line carries its session id, which
    no other process's does: after ``--session-id`` at its first spawn, after ``--resume`` when
    it is resumed (a review's repair is the same session, spawned again).

    Raises:
        StartInAnotherZoneError: it names the session, and its start is the recorded one only
            if the time zone changed since.
        ProcessTableError: ``ps`` could not be run or did not answer.
    """
    now = started_at(pid)
    if started is None or now is None:
        return False
    if now != started and not _a_zone_apart(now, started):
        return False
    command = command_of(pid)
    named = command is not None and any(
        f"{flag} {session_id}" in command for flag in SESSION_ID_FLAGS
    )
    if named and now != started:
        raise _another_zone(pid, now, started)
    return named


def tree(root: int) -> list[Proc]:
    """``root`` and every process descended from it, root first."""
    procs = table()
    if root not in procs:
        return []
    children: dict[int, list[int]] = {}
    for proc in procs.values():
        children.setdefault(proc.ppid, []).append(proc.pid)
    found, queue = [], [root]
    while queue:
        pid = queue.pop(0)
        found.append(procs[pid])
        queue.extend(children.get(pid, []))
    return found


def _alive(proc: Proc) -> bool:
    return started_at(proc.pid) == proc.started


def _signal(proc: Proc, sig: int) -> None:
    if _alive(proc):
        try:
            os.kill(proc.pid, sig)
        except ProcessLookupError:
            return


#: The flags a session's command line names its id after: a first spawn's, and a resumed one's.
SESSION_ID_FLAGS = ("--session-id", "--resume")


def _command_lines() -> list[tuple[str, str]]:
    """Every running process's pid and command line, as ``ps`` lists them.

    Raises:
        ProcessTableError: ``ps`` could not be run, failed, or listed no process of this one's.
    """
    try:
        done = subprocess.run(
            ["ps", "-axww", "-o", "pid=,command="],
            capture_output=True,
            text=True,
            check=False,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            timeout=PS_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        msg = f"ps could not be run: {exc!r}"
        raise ProcessTableError(msg) from exc
    listed: list[tuple[str, str]] = []
    for line in done.stdout.splitlines():
        pid, _, command = line.strip().partition(" ")
        if pid:
            listed.append((pid, command.strip()))
    if done.returncode != 0 or str(os.getpid()) not in {pid for pid, _ in listed}:
        msg = f"ps exited {done.returncode} and did not list this process"
        raise ProcessTableError(msg)
    return listed


def running_session_ids() -> frozenset[str]:
    """The session id every running process names on its command line (:data:`SESSION_ID_FLAGS`).

    A session's own command line carries its id, from its held start on. Any process may name
    an id, so this says only which sessions may be running, never that one is.

    Raises:
        ProcessTableError: ``ps`` could not be run, failed, or listed no process of this one's.
    """
    ids: set[str] = set()
    for _pid, command in _command_lines():
        words = command.split()
        pairs = zip(words, words[1:], strict=False)
        ids.update(after for before, after in pairs if before in SESSION_ID_FLAGS)
    return frozenset(ids)


def processes_naming(word: str) -> list[int]:
    """Every running process whose command line holds ``word`` as one of its words, by pid.

    For a process the harness started with a path only it names (a decomposition's call is
    started with its own settings file): any process may name it too, so a caller holds what it
    finds to more than this.

    Raises:
        ProcessTableError: ``ps`` could not be run, failed, or listed no process of this one's.
    """
    return [int(pid) for pid, command in _command_lines() if word in command.split()]


def signal_if_same(proc: Proc, sig: int) -> None:
    """Send ``sig`` to ``proc`` only while it is still the process that was seen."""
    _signal(proc, sig)


def kill_own(process: subprocess.Popen[bytes]) -> None:
    """SIGKILL a session this process spawned and has not reaped, with its whole group.

    For a stop that could not be completed. The session was spawned leading a process
    group of its own, and while it is this process's unreaped child neither its pid nor
    its group id can be reused, so the group is killed by its id without a process table.
    What left the group (the Bash tool runs each command in a group of its own) is not
    reached here; the resume finds it, and refuses while it runs.

    A session already reaped (its wait returned before the stop failed) is not signalled by
    its id: once reaped, its pid, and the group id that is its pid, may be another's. What
    is left of its group waits for the resume too.
    """
    # A group id is its leader's pid, and a pid in use as a group id is not handed out
    # again, so this names the session's group or none: a session that led no group
    # leaves no group of that id, and the call fails harmlessly. ``returncode`` is set only
    # by the reap, so ``None`` means the pid is still held by the session.
    if process.returncode is None:
        with contextlib.suppress(OSError):
            os.killpg(process.pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        process.kill()
        process.wait()


def stop_tree(root: int, started: str | None = None) -> int:
    """Stop ``root`` and everything it started; return how many needed SIGKILL.

    ``started``, if given, is the start time recorded for ``root``: a process at
    that pid with any other start time is not the session and is not signalled.

    Raises:
        StartInAnotherZoneError: the start differs as one instant does in two time zones: it is
            not signalled, and not taken for stopped either. A caller whose own unreaped child
            ``root`` is asks again without ``started``, since its pid is then no other's; any
            other caller refuses.
        ProcessTableError: the process table could not be read.
    """
    collected = tree(root)
    if not collected:
        return 0
    if started is not None and collected[0].started != started:
        if _a_zone_apart(collected[0].started, started):
            raise _another_zone(root, collected[0].started, started)
        return 0
    _signal(collected[0], signal.SIGTERM)
    deadline = time.monotonic() + _GRACE_S
    while time.monotonic() < deadline and _alive(collected[0]):
        time.sleep(_POLL_S)
    survivors = [p for p in collected if _alive(p)]
    for proc in survivors:
        _signal(proc, signal.SIGKILL)
    return len(survivors)
