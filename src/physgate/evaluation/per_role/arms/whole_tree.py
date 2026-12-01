"""Ending a raw session with every process it started, and signalling nothing else.

A session leads a process group and a POSIX session of its own. Killing its group alone misses
what left the group: the Bash tool runs each command in a group of its own, and once the
session is dead such a command is handed to init and goes on, free to write by a full path
into a place a round has since read and moved. So a session is ended with its whole tree:
what descends from it by parent pid while it lives, what is in its group, and what is in its
POSIX session.

A pid names the session only for as long as something holds it: this process's unreaped
child, or a running process with the session's recorded start time. Once the leader is gone
and its group is empty, the pid, and the group and the session it names, may be another
process's. Nothing here is signalled by a group's or a session's id, and nothing is looked
for through one, unless the caller's proof that the id is still the session's holds at that
moment; without it only the processes seen while it held are signalled, each while it is
still the process that was seen, by its own start time.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time
from collections.abc import Callable, Sequence

from physgate.orchestrator.processes import (
    Proc,
    kill_own,
    signal_if_same,
    started_at,
    stop_tree,
    table,
    tree,
)
from physgate.reviewers.ending import SWEEPS

#: How long the processes a session left have to be gone once they were killed.
TREE_GONE_S = 2.0


def session_members(leader: int) -> list[Proc]:
    """Every running process in the session's process group or its POSIX session, but its leader.

    A session is spawned leading a group and a POSIX session of its own, each with its pid as
    id. What it starts stays in the POSIX session unless it leaves it by its own call, also
    where it leaves the group (the Bash tool runs each command in a group of its own) and
    also once its parent has ended and it was handed to init, where no walk by parent pid
    finds it any more.

    **Only for a caller that knows the id is still the session's**: once the leader is gone
    and its group empty, its pid may be another process's, and so may the group and the
    session that pid names.

    Raises:
        ProcessTableError: the process table could not be read.
    """
    found = []
    for proc in table().values():
        if proc.pid == leader:
            continue
        with contextlib.suppress(OSError):
            if leader in (os.getpgid(proc.pid), os.getsid(proc.pid)):
                found.append(proc)
    return found


def leads_still(leader: int, started: str) -> bool:
    """Whether the process at ``leader`` is running and is the one that started at ``started``.

    The proof a caller that holds no unreaped child has that a pid, and the group and the
    session it names, are still the session's own. A table that cannot be read proves nothing.
    """
    try:
        return started_at(leader) == started
    except OSError:
        return False


def whole_tree(leader: int, confirmed: Callable[[], bool]) -> list[Proc]:
    """Everything a session started that can be found now: by parent pid, group and session.

    Looked for only while ``confirmed`` says the pid is the session's own (its unreaped
    child's, or a running process with its recorded start time), asked before and after the
    look: what a look found is dropped where the id may have become another's meanwhile. The
    walk by parent pid reaches a descendant that left both the group and the POSIX session,
    for as long as its parents live. The leader itself is left out. A process table that
    cannot be read gives nothing.
    """
    found: dict[tuple[int, str], Proc] = {}

    def by_parent() -> list[Proc]:
        return tree(leader)[1:]

    def by_group_and_session() -> list[Proc]:
        return session_members(leader)

    looks: tuple[Callable[[], list[Proc]], ...] = (by_parent, by_group_and_session)
    for look in looks:
        if not confirmed():
            break
        try:
            seen = look()
        except OSError:
            continue
        if confirmed():
            found.update({(proc.pid, proc.started): proc for proc in seen})
    return list(found.values())


def _still_running(procs: Sequence[Proc]) -> list[Proc]:
    """Those of ``procs`` that still run as the process that was seen; all, if that is unread."""
    try:
        return [proc for proc in procs if started_at(proc.pid) == proc.started]
    except OSError:
        return list(procs)


def kill_whole_tree(leader: int, seen: Sequence[Proc], confirmed: Callable[[], bool]) -> list[Proc]:
    """SIGKILL what a session started and wait for it to be gone; what still runs after that.

    ``seen``: what was found of its tree while the pid was known to be the session's
    (:func:`whole_tree`). Each of those is signalled only while it is still the process that
    was seen, by its start time, checked just before the signal. The group and the POSIX
    session are looked through again at each sweep, since a process being stopped may start
    another, and the group is killed by its id: both only while ``confirmed`` says the pid
    is still the session's own. Once it is not (the leader is gone and its pid may be
    another's), nothing is signalled by an id: only what was seen before.
    """
    known = {(proc.pid, proc.started): proc for proc in seen}
    left: list[Proc] = []
    for _ in range(SWEEPS):
        if confirmed():
            with contextlib.suppress(OSError):
                os.killpg(leader, signal.SIGKILL)
            known.update({(proc.pid, proc.started): proc for proc in whole_tree(leader, confirmed)})
        left = _still_running(list(known.values()))
        if not left:
            break
        for proc in left:
            with contextlib.suppress(OSError):
                signal_if_same(proc, signal.SIGKILL)
        deadline = time.monotonic() + TREE_GONE_S
        while time.monotonic() < deadline and _still_running(left):
            time.sleep(0.05)
    return left


def end_with_its_tree(process: subprocess.Popen[bytes], started: str) -> None:
    """End a session this process spawned, with every process it started, and reap it.

    Killing the session's process group alone misses what left the group: the Bash tool runs
    each command in a group of its own, and once the session is dead such a command is
    handed to init and goes on, free to write by a full path into a place the round has
    since read and moved. So the tree is collected first, while the session lives and its
    children are still its children (:func:`whole_tree`); the session is asked to stop, which
    lets it end its own tools and lets each tool's reaper end what only it can reach
    (:func:`.orchestrator.processes.stop_tree`: SIGTERM, a grace, then SIGKILL of what was
    collected); its group is killed; and whatever was seen, or is still in its group or its
    POSIX session, is killed until a sweep finds nothing. Only then is the session reaped:
    until then its pid is held by this process's unreaped child, so its group and its
    session are no other's, and that is what lets them be signalled by their id.

    What this cannot reach: a process that left the POSIX session by its own call and whose
    parent had ended before the tree was collected. Inside a sandboxed command the command's
    reaper ends such a process when the command ends or is stopped; elsewhere it is found
    by nothing here.
    """

    def unreaped() -> bool:
        return process.returncode is None

    if unreaped():
        seen = whole_tree(process.pid, unreaped)
        with contextlib.suppress(Exception):
            stop_tree(process.pid, started)
        kill_whole_tree(process.pid, seen, unreaped)
    kill_own(process)


def end_left_tree(leader: int, started: str, grace_s: float) -> list[Proc]:
    """End what is left of a session an earlier runner spawned; what of it still runs after.

    For a resume, which holds no child to reap, so nothing holds the session's pid for it:
    once the leader has ended and its group is empty, that pid, and the group and session
    it names, may be another process's. So a group is signalled and the group and session
    looked through **only while the leader runs with its recorded start time**
    (:func:`leads_still`), asked just before each such step. With the leader gone, or never
    confirmed, only the processes seen while it was confirmed are signalled, each while it
    is still the process that was seen, by its own start time; and where nothing was seen
    nothing is signalled at all. What of the session then still runs is left for the round
    to refuse on (it says a session lives), never signalled on a guess.

    The tree is collected first, then the group and everything collected are sent SIGTERM (a
    tool's reaper then ends what only it can reach), and after ``grace_s`` whatever is left
    is killed (:func:`kill_whole_tree`).
    """

    def confirmed() -> bool:
        return leads_still(leader, started)

    seen = whole_tree(leader, confirmed)
    if confirmed():
        with contextlib.suppress(OSError):
            os.killpg(leader, signal.SIGTERM)
    for proc in seen:
        with contextlib.suppress(OSError):
            signal_if_same(proc, signal.SIGTERM)
    deadline = time.monotonic() + grace_s
    while time.monotonic() < deadline and (confirmed() or _still_running(seen)):
        time.sleep(0.05)
    return kill_whole_tree(leader, seen, confirmed)
