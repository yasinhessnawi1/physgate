"""One call of the binary that is waited for here: its process, and how it ends with ours.

A call that only waits for its child leaves it running when a stop signal ends the harness: the
model goes on, its answer is read by nobody, and its login file may be written again. So the child
leads a group of its own and is held for the stop, as every session of a run is.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
from collections.abc import Callable
from pathlib import Path

from physgate.orchestrator.stop_signals import track


def run_to_end(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    prompt: str,
    timeout: float,
    login_dir: Path,
    hear: Callable[[str], None] | None = None,
) -> tuple[str, int | None, bool]:
    """Run the call to its end: its stdout, its exit status, and whether its clock stopped it.

    The binary leads a process group of its own and is held for a stop signal of the run's
    (:func:`~physgate.orchestrator.stop_signals.track`), its login file in ``login_dir`` with
    it, as every role session is: a stop that lands while it runs ends it and its group and
    removes the file, and the process then ends by that signal, the call's directory left as a
    killed call leaves it. The prompt goes on stdin. Stopped at its
    clock, or by anything raised while it is waited on, its whole group is killed and reaped
    before this returns or raises: nothing of it is left running. ``hear`` is given what the
    binary wrote on its stderr, where it ended by itself: a call it refuses to begin says so
    there and nowhere else.
    """
    process = subprocess.Popen(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        start_new_session=True,
    )
    track(process, login_dir)
    try:
        stdout, stderr = process.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        _end(process)
        stdout, _ = process.communicate()
        return stdout or "", None, True
    except BaseException:
        _end(process)
        process.wait()
        raise
    if hear is not None:
        hear(stderr)
    return stdout, process.returncode, False


def _end(process: subprocess.Popen[str]) -> None:
    """Kill ``process``'s whole group: it leads one of its own."""
    with contextlib.suppress(OSError):
        os.killpg(process.pid, signal.SIGKILL)
