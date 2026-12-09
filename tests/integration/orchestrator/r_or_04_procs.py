"""Process facts the R-OR-04 harness reads that ``ps`` on macOS does not give.

Carried from R-OR-03's runner; ``kernel_start`` is new for R-OR-04's 16-F poller.

- **Session id.** ``ps -o sess`` prints 0 for every process on macOS, so a check
  built on it can never fail there. The session id is read with ``getsid``; where
  that cannot be read for other processes, the process group stands in, and the
  output says so (``CRITERIA.md`` §6, "How point 7 is read on macOS").
- **Ignored signals.** macOS ``ps`` has no column for them (``sigignore`` and
  ``ignored`` are not keywords there). The kernel's own record of a process,
  ``kinfo_proc`` from ``sysctl``, holds the mask (``p_sigignore``); it is read from
  there, so arm F's landing check holds the fixture's own report to the process
  table rather than to itself.
- **Start time, fast.** ``ps`` lists the whole machine, far slower than the 10 ms the 16-F
  poller must keep (``CRITERIA.md`` §6). The same kernel record gives one process's start
  time and state with one ``sysctl``.

Nothing here signals anything except the positive control's own child.
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import functools
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

#: How point 7 reads a process's session: the session id itself, or the process group
#: standing in for it where ``getsid`` cannot be read for other processes.
GETSID = "getsid"
PGID = "pgid"


def process_groups() -> dict[int, int]:
    """Every live, non-zombie process's group, by pid, from one ``ps`` call."""
    out = subprocess.run(
        ["ps", "-axo", "pid=,pgid=,stat="],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
    ).stdout
    found: dict[int, int] = {}
    for row in out.splitlines():
        parts = row.split()
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit() and "Z" not in parts[2]:
            found[int(parts[0])] = int(parts[1])
    return found


def session_of(pid: int) -> int | None:
    """``pid``'s session id, or ``None`` if it is gone or cannot be read."""
    try:
        return os.getsid(pid)
    except OSError:
        return None


def group_of(pid: int) -> int | None:
    """``pid``'s process group, or ``None`` if it is gone or cannot be read."""
    try:
        return os.getpgid(pid)
    except OSError:
        return None


def getsid_readable() -> bool:
    """Whether ``getsid`` reads the session of a process in another session than this one.

    Tried on a child started in a session of its own, so the answer does not depend on
    which other processes happen to run.
    """
    child = subprocess.Popen(["sleep", "30"], start_new_session=True)
    try:
        return session_of(child.pid) == child.pid != os.getsid(0)
    finally:
        child.kill()
        child.wait()


def members(mode: str, pids: list[int]) -> dict[int, list[int]]:
    """Each live pid of ``pids`` under its session id (``getsid``) or process group (``pgid``)."""
    found: dict[int, list[int]] = {}
    if mode == PGID:
        for pid, pgid in process_groups().items():
            if pid in pids:
                found.setdefault(pgid, []).append(pid)
        return found
    for pid in pids:
        sid = session_of(pid)
        if sid is not None:
            found.setdefault(sid, []).append(pid)
    return found


# -- ignored signals, from the kernel's process record --------------------------------------

#: ``struct kinfo_proc`` on 64-bit macOS, and where ``extern_proc.p_sigignore`` lies in it.
#: Checked by the positive test against a process that ignores TERM, HUP and INT and one
#: that ignores none, and against ``ps``'s own ``sigmask`` column at the word before it.
_KINFO_PROC_SIZE = 648
_P_SIGMASK = 228
_P_SIGIGNORE = 232
#: ``extern_proc.p_un.__p_starttime`` (a ``timeval``: seconds, then microseconds), ``p_stat``
#: and ``p_pid``, and the state a zombie is in (``SZOMB``).
_P_STARTTIME = 0
_P_STAT = 36
_P_PID = 40
_SZOMB = 5
_CTL_KERN, _KERN_PROC, _KERN_PROC_PID = 1, 14, 1


@functools.cache
def _libc() -> ctypes.CDLL:
    return ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)


def _kinfo(pid: int) -> bytes | None:
    if sys.platform != "darwin":
        return None
    libc = _libc()
    mib = (ctypes.c_int * 4)(_CTL_KERN, _KERN_PROC, _KERN_PROC_PID, pid)
    buf = ctypes.create_string_buffer(_KINFO_PROC_SIZE)
    size = ctypes.c_size_t(_KINFO_PROC_SIZE)
    if libc.sysctl(mib, 4, buf, ctypes.byref(size), None, ctypes.c_size_t(0)) != 0:
        return None
    if size.value != _KINFO_PROC_SIZE:
        return None
    return buf.raw


def _mask_at(pid: int, offset: int) -> int | None:
    raw = _kinfo(pid)
    if raw is None:
        return None
    mask = int.from_bytes(raw[offset : offset + 4], "little")
    # A process that is gone reads as all zeros; its pid field says so.
    return mask if int.from_bytes(raw[_P_PID : _P_PID + 4], "little") == pid else None


def kernel_start(pid: int) -> tuple[int, int] | None:
    """``pid``'s start time from the kernel's record, as (seconds, microseconds); ``None`` if gone.

    A zombie is gone: it runs nothing, and ``ps``'s table leaves it out too. A pid whose
    record reads as another's, or as nothing, is gone. Held to the value read at the kill,
    a later process on the same pid reads as a different start, so as gone.
    """
    raw = _kinfo(pid)
    if raw is None or int.from_bytes(raw[_P_PID : _P_PID + 4], "little") != pid:
        return None
    if raw[_P_STAT] == _SZOMB:
        return None
    seconds = int.from_bytes(raw[_P_STARTTIME : _P_STARTTIME + 8], "little")
    micros = int.from_bytes(raw[_P_STARTTIME + 8 : _P_STARTTIME + 12], "little")
    return seconds, micros


def ignored_signals(pid: int) -> list[str] | None:
    """The names of the signals ``pid`` ignores, from the kernel, or ``None`` if unread."""
    mask = _mask_at(pid, _P_SIGIGNORE)
    if mask is None:
        return None
    return sorted(
        signal.Signals(n).name for n in range(1, 32) if mask & (1 << (n - 1)) and _named(n)
    )


def blocked_mask(pid: int) -> int | None:
    """The blocked-signal mask the kernel holds for ``pid`` (``ps``'s ``sigmask``)."""
    return _mask_at(pid, _P_SIGMASK)


def _named(n: int) -> bool:
    try:
        signal.Signals(n)
    except ValueError:
        return False
    return True


# -- the point-7 positive control ------------------------------------------------------------

_LEADER = (
    "my $p = fork(); die 'fork' unless defined $p; "
    # The child lets go of the pipe the leader prints on, so reading it ends with the leader.
    'if ($p == 0) { open(STDOUT, ">", "/dev/null"); open(STDERR, ">", "/dev/null"); '
    'exec "sleep", "60"; } print "$p\\n"; exit 0;'
)


def positive_control(
    left_running: Callable[[Path, str], list[str]], scratch: Path, mode: str
) -> dict[str, object]:
    """Whether point 7 sees a known process left in a known session, and nothing once it is gone.

    A leader is started in a session of its own; it starts a child and exits, so the
    child is alive in the leader's session (and group) with the leader gone. A run
    directory records the leader as an ended session. ``left_running`` must report the
    child as a process of that session, and, once the child is killed, report nothing.
    """
    run_dir = scratch / "run"
    sdir = run_dir / "sessions" / "control"
    sdir.mkdir(parents=True)
    leader = subprocess.Popen(
        ["/usr/bin/perl", "-e", _LEADER],
        start_new_session=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    printed, _ = leader.communicate(timeout=30)
    child = int(printed.strip() or 0)
    found_alive: list[str] = []
    found_after: list[str] = []
    child_session = session_of(child) if child else None
    try:
        # The leader has exited, so only its session's remaining member can be reported.
        record = {"pid": leader.pid, "started": "never", "session_id": "control"}
        (sdir / "process.json").write_text(json.dumps(record))
        (sdir / "ended.json").write_text("{}")
        found_alive = left_running(run_dir, mode)
    finally:
        if child:
            with contextlib.suppress(ProcessLookupError):
                os.kill(child, signal.SIGKILL)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        found_after = left_running(run_dir, mode)
        if not found_after:
            break
        time.sleep(0.05)
    seen = any("process(es) of its session alive" in line for line in found_alive)
    return {
        "mode": mode,
        "leader_pid": leader.pid,
        "leader_exit": leader.returncode,
        "child_pid": child,
        "child_session": child_session,
        "reported_while_alive": found_alive,
        "reported_after_kill": found_after,
        "passed": bool(child) and seen and not found_after,
    }
