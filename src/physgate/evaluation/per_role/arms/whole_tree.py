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

from physgate.evaluation.tiers.store import _near
from physgate.orchestrator.dispatch import _seconds
from physgate.orchestrator.processes import (
    Proc,
    command_of,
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


def leads_still(leader: int, started: str, session_id: str | None = None) -> bool:
    """Whether the process at ``leader`` is running and is the session's own.

    The proof a caller that holds no unreaped child has that a pid, and the group and the
    session it names, are still the session's own. It is the leader test the store asks
    before a resume stops anything (:func:`.tiers.store._session_runs`): the start time is the
    recorded one within :data:`.tiers.store.START_TOLERANCE_S` (``ps`` works a start out from
    the boot time and the clock, so a clock set since moves it), or, where the clock was
    stepped or the time zone changed, the command line carries ``session_id``. A process at a
    reused pid has neither. A table that cannot be read proves nothing.
    """
    try:
        now = started_at(leader)
        if now is None:
            return False
        if _near(now, started):
            return True
        if session_id is None:
            return False
        line = command_of(leader)
    except OSError:
        return False
    return line is not None and session_id in line.split()


def _started_since(leader: int, procs: Sequence[Proc]) -> list[Proc]:
    """Those of ``procs`` that started at or after the leader did; none where that is unread.

    What descends from a running process by parent pid started after it, so a process whose
    start is before the leader's is not its child, whatever its parent pid says now (a pid
    reused since). ``ps`` gives start times to the second, so a child of the same second is one.
    """
    try:
        at = _seconds(started_at(leader))
    except OSError:
        return []
    if at is None:
        return []
    found = []
    for proc in procs:
        since = _seconds(proc.started)
        if since is not None and since >= at:
            found.append(proc)
    return found


def whole_tree(
    leader: int, confirmed: Callable[[], bool], *, started_since: bool = False
) -> list[Proc]:
    """Everything a session started that can be found now: by parent pid, group and session.

    Looked for only while ``confirmed`` says the pid is the session's own (its unreaped
    child's, or a running process with its recorded start time), asked before and after the
    look: what a look found is dropped where the id may have become another's meanwhile. The
    walk by parent pid reaches a descendant that left both the group and the POSIX session,
    for as long as its parents live. The leader itself is left out. A process table that
    cannot be read gives nothing.

    ``started_since``: for a caller whose proof is a record a file holds, not a child of
    its own: of what the walk by parent pid finds, only a process that started at or after
    the leader did is kept, so a process at a reused pid is never taken for a child. A child
    that left the group and the POSIX session (a session of its own) is still found, while
    its parent chain to the leader stands; one already handed to init is not.
    """
    found: dict[tuple[int, str], Proc] = {}

    def by_parent() -> list[Proc]:
        found = tree(leader)[1:]
        return _started_since(leader, found) if started_since else found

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


def kill_whole_tree(
    leader: int,
    seen: Sequence[Proc],
    confirmed: Callable[[], bool],
    *,
    started_since: bool = False,
) -> list[Proc]:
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
            again = whole_tree(leader, confirmed, started_since=started_since)
            known.update({(proc.pid, proc.started): proc for proc in again})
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


def end_left_tree(
    leader: int, started: str, grace_s: float, session_id: str | None = None
) -> list[Proc]:
    """End what is left of a session an earlier runner spawned; what of it still runs after.

    For a resume, which holds no child to reap, so nothing holds the session's pid for it:
    once the leader has ended and its group is empty, that pid, and the group and session
    it names, may be another process's. So a group is signalled and the group and session
    looked through **only while the leader is the session's** (:func:`leads_still`: its
    recorded start time, or ``session_id`` on its command line), asked just before each
    such step. Its proof is a record a file holds, so what the walk by parent pid finds is
    taken only where it started at or after the leader: a reused pid is never taken for a
    child. A process already handed to init that left the group and the POSIX session is
    found by nothing here. With the leader gone, or never
    confirmed, only the processes seen while it was confirmed are signalled, each while it
    is still the process that was seen, by its own start time; and where nothing was seen
    nothing is signalled at all. What of the session then still runs is left for the round
    to refuse on (it says a session lives), never signalled on a guess.

    The tree is collected first, then the group and everything collected are sent SIGTERM (a
    tool's reaper then ends what only it can reach), and after ``grace_s`` whatever is left
    is killed (:func:`kill_whole_tree`).
    """

    def confirmed() -> bool:
        return leads_still(leader, started, session_id)

    seen = whole_tree(leader, confirmed, started_since=True)
    if confirmed():
        with contextlib.suppress(OSError):
            os.killpg(leader, signal.SIGTERM)
    for proc in seen:
        with contextlib.suppress(OSError):
            signal_if_same(proc, signal.SIGTERM)
    deadline = time.monotonic() + grace_s
    while time.monotonic() < deadline and (confirmed() or _still_running(seen)):
        time.sleep(0.05)
    return kill_whole_tree(leader, seen, confirmed, started_since=True)
