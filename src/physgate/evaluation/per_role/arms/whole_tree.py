"""Ending a raw session with every process it started, and signalling nothing else.

A session leads a process group and a POSIX session of its own. Killing its group alone misses
what left the group: the Bash tool runs each command in a group of its own, and once the
session is dead such a command is handed to init and goes on, free to write by a full path
into a place a round has since read and moved. So a session is ended with its whole tree:
what descends from it by parent pid while it lives, what is in its group, and what is in its
POSIX session.

A pid names the session only for as long as something holds it: this process's unreaped
child, or a running process with exactly the session's recorded start time that names the
session's id among its own arguments. Once the leader is gone and its group is empty, the pid,
and the group and the session it names, may be another process's. Nothing here is signalled by
a group's or a session's id, and nothing is looked for through one, unless the caller's proof
that the id is still the session's holds at that moment; without it only the processes seen
while it held are signalled, each while it is still the process that was seen, by its own
start time.

A start time near the recorded one, or the session's id alone, is the store's test of whether
a session may still run, which refuses a round (:func:`.tiers.store._session_runs`); it is
never the proof a signal is sent on. A process's arguments and its environment are read apart
(:func:`arguments_and_environment`): an id or a marker among the one is never taken for the
other.
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from physgate.orchestrator.dispatch import _seconds
from physgate.orchestrator.processes import (
    SESSION_ID_FLAGS,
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


#: How much of a process's arguments and environment is read at most: more than any it has.
_ARGS_LIMIT = 4 * 1024 * 1024


def _linux_strings(path: str) -> list[str] | None:
    """The NUL-separated strings of a ``/proc`` file, as the kernel holds them; ``None`` unread."""
    try:
        with open(path, "rb") as file:
            data = file.read(_ARGS_LIMIT)
    except OSError:
        return None
    if not data:
        return []
    # Each string ends with a NUL; the last one's ends the file.
    return [os.fsdecode(part) for part in data.removesuffix(b"\0").split(b"\0")]


def _darwin_procargs(pid: int) -> bytes | None:
    """``KERN_PROCARGS2`` for ``pid`` (macOS): its argument count, path, arguments, environment."""
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    libc.sysctl.argtypes = [
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.c_void_p,
        ctypes.c_size_t,
    ]
    libc.sysctl.restype = ctypes.c_int
    ctl_kern, kern_argmax, kern_procargs2 = 1, 8, 49
    argmax = ctypes.c_int(0)
    size = ctypes.c_size_t(ctypes.sizeof(argmax))
    mib = (ctypes.c_int * 2)(ctl_kern, kern_argmax)
    if libc.sysctl(mib, 2, ctypes.byref(argmax), ctypes.byref(size), None, 0) != 0:
        return None
    buffer = ctypes.create_string_buffer(max(argmax.value, 0))
    size = ctypes.c_size_t(argmax.value)
    mib3 = (ctypes.c_int * 3)(ctl_kern, kern_procargs2, pid)
    if libc.sysctl(mib3, 3, buffer, ctypes.byref(size), None, 0) != 0:
        return None
    return buffer.raw[: size.value]


#: The executable's path in ``KERN_PROCARGS2`` is padded, with its NUL, to a multiple of this.
_PATH_ALIGN = 8


def _split_procargs(data: bytes) -> tuple[list[str], list[str]] | None:
    """The arguments and the environment ``KERN_PROCARGS2`` holds, told apart by their count.

    The layout: the argument count (a native int), the executable's path padded with NULs (to
    a multiple of :data:`_PATH_ALIGN` with its own NUL), exactly that many NUL-ended arguments,
    then the environment up to its first empty string (what follows is the loader's own
    strings, no environment). Where the arguments begin is worked out from the path's padded
    length, never by skipping NULs: an empty first argument is one NUL, which a skip would take
    for padding, and the first environment string would then be read as the last argument. So
    anything that does not fit the layout, an empty first argument included, is not read.
    """
    width = ctypes.sizeof(ctypes.c_int)
    if len(data) < width:
        return None
    argc = int.from_bytes(data[:width], sys.byteorder, signed=True)
    end = data.find(b"\0", width)
    if argc < 1 or end < 0:
        return None
    at = width + -(-(end - width + 1) // _PATH_ALIGN) * _PATH_ALIGN
    if at >= len(data) or any(data[end:at]) or data[at] == 0:
        return None
    argv: list[str] = []
    for _ in range(argc):
        end = data.find(b"\0", at)
        if end < 0:
            return None
        argv.append(os.fsdecode(data[at:end]))
        at = end + 1
    env: list[str] = []
    while at < len(data):
        end = data.find(b"\0", at)
        if end < 0 or end == at:
            break
        env.append(os.fsdecode(data[at:end]))
        at = end + 1
    return argv, env


def arguments_and_environment(pid: int) -> tuple[list[str], list[str]] | None:
    """The process's arguments and its environment, each as the kernel holds it; ``None`` unread.

    Read apart, never from one line where the two run together (``ps eww``): on Linux from
    ``/proc/<pid>/cmdline`` and ``/proc/<pid>/environ``, on macOS from ``KERN_PROCARGS2``
    split by its argument count. Elsewhere, or for a process this user may not read, nothing is
    read, and nothing is proven by it.
    """
    if sys.platform.startswith("linux"):
        argv = _linux_strings(f"/proc/{pid}/cmdline")
        env = _linux_strings(f"/proc/{pid}/environ")
        return None if argv is None or env is None else (argv, env)
    if sys.platform == "darwin":
        try:
            data = _darwin_procargs(pid)
        except (OSError, AttributeError, TypeError):
            return None
        return None if data is None else _split_procargs(data)
    return None


def _names_the_session(argv: Sequence[str], session_id: str) -> bool:
    """Whether ``session_id`` is an argument of its own right after one of the session's flags."""
    return any(
        flag in SESSION_ID_FLAGS and value == session_id
        for flag, value in zip(argv, argv[1:], strict=False)
    )


def leads_still(leader: int, started: str, session_id: str) -> bool:
    """Whether the process at ``leader`` is running and is the session's own: the strict proof.

    The proof a caller that holds no unreaped child has that a pid, and the group and the
    session it names, are still the session's own, asked before anything is signalled by them:
    the start time ``ps`` gives is exactly the recorded one, **and** the process names
    ``session_id`` right after ``--session-id`` or ``--resume`` among its own arguments (read
    apart from its environment), as a session spawned or resumed does
    (:func:`.orchestrator.processes.is_session`). A start near the recorded one, or the id
    alone, proves nothing here: any process may carry an id, and a clock set since moves a
    start; such a session is left running for the round to refuse on. A table or arguments that
    cannot be read prove nothing, and neither does an empty id (an empty argument after a flag
    is no session's).
    """
    if not session_id:
        return False
    found = arguments_and_environment(leader)
    if found is None:
        return False
    # The start is asked after the arguments are read, once: a pid is not handed out again while
    # its process runs, so where the start is still the recorded one the arguments read were
    # the session's; asked before them as well, it would add nothing.
    try:
        if started_at(leader) != started:
            return False
    except OSError:
        return False
    return _names_the_session(found[0], session_id)


#: The variable the harness sets to the session's own configuration directory, in its place:
#: every process the session starts inherits it unless it clears its own environment.
OWN_CONFIG = "CLAUDE_CONFIG_DIR"


def carries_own_config(pid: int, own_config: Path) -> bool:
    """Whether the process's environment names ``own_config`` as its configuration directory.

    Read from its environment alone (:func:`arguments_and_environment`): a process that carries
    the marker only among its arguments does not carry it.
    """
    found = arguments_and_environment(pid)
    if found is None:
        return False
    want = os.path.realpath(own_config)
    for entry in found[1]:
        name, sep, value = entry.partition("=")
        if sep and name == OWN_CONFIG and os.path.realpath(value) == want:
            return True
    return False


def a_child_of(started: str, own_config: Path) -> Callable[[Proc], bool]:
    """Whether a process the walk by parent pid found from a left session's leader is its child.

    Asked of a resume's leader, whose proof is a record, and only inside :func:`whole_tree`'s
    walk, which is looked through only while the leader is the session's by the strict proof
    (:func:`leads_still`), asked before and after the walk: what the walk found is dropped where
    it failed after. So the proof is not asked again here. A child is taken where it started at
    or after the leader (a process older than the leader is at a reused pid, whatever its
    parent link says) and carries the session's own configuration directory in its environment
    (:data:`OWN_CONFIG`), which the harness set at the session's spawn, in the session's own
    place.
    """

    def child(proc: Proc) -> bool:
        at, since = _seconds(started), _seconds(proc.started)
        if at is None or since is None or since < at:
            return False
        return carries_own_config(proc.pid, own_config)

    return child


def whole_tree(
    leader: int,
    confirmed: Callable[[], bool],
    *,
    child: Callable[[Proc], bool] | None = None,
) -> list[Proc]:
    """Everything a session started that can be found now: by parent pid, group and session.

    Looked for only while ``confirmed`` says the pid is the session's own (its unreaped
    child's, or the strict proof of :func:`leads_still`), asked before and after the
    look: what a look found is dropped where the id may have become another's meanwhile. The
    walk by parent pid reaches a descendant that left both the group and the POSIX session,
    for as long as its parents live. The leader itself is left out. A process table that
    cannot be read gives nothing.

    ``child``: for a caller whose proof is a record a file holds, not a child of its own:
    of what the walk by parent pid finds, only what ``child`` takes (:func:`a_child_of`) is
    kept; the group and the POSIX session are looked through as ever. A child that left both
    (a session of its own) is found so while its parent chain to the leader stands; one
    already handed to init is not.
    """
    found: dict[tuple[int, str], Proc] = {}

    def by_parent() -> list[Proc]:
        found = tree(leader)[1:]
        return found if child is None else [proc for proc in found if child(proc)]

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
    child: Callable[[Proc], bool] | None = None,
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
            again = whole_tree(leader, confirmed, child=child)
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
    leader: int,
    started: str,
    grace_s: float,
    session_id: str,
    own_config: Path | None = None,
) -> list[Proc]:
    """End what is left of a session an earlier runner spawned; what of it still runs after.

    For a resume, which holds no child to reap, so nothing holds the session's pid for it:
    once the leader has ended and its group is empty, that pid, and the group and session
    it names, may be another process's. So a group is signalled and the group and session
    looked through **only while the leader is the session's** by the strict proof
    (:func:`leads_still`: exactly its recorded start time **and** ``session_id`` after its
    flag among its own arguments), asked just before each such step. A start near the
    recorded one, or the id alone, signals nothing: that session refuses the round instead.
    Its proof is a record, so beyond the group and the session only a child
    :func:`a_child_of` takes is signalled: the leader so confirmed, the child started since
    and carrying ``own_config`` in its environment; with no ``own_config`` none is. A
    process already handed to init that left the group and the POSIX session is found by
    nothing here. With the leader gone, or never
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

    def no_child(_proc: Proc) -> bool:
        return False

    child = no_child if own_config is None else a_child_of(started, own_config)
    seen = whole_tree(leader, confirmed, child=child)
    if confirmed():
        with contextlib.suppress(OSError):
            os.killpg(leader, signal.SIGTERM)
    for proc in seen:
        with contextlib.suppress(OSError):
            signal_if_same(proc, signal.SIGTERM)
    deadline = time.monotonic() + grace_s
    while time.monotonic() < deadline and (confirmed() or _still_running(seen)):
        time.sleep(0.05)
    return kill_whole_tree(leader, seen, confirmed, child=child)
