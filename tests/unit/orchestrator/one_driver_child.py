"""A stand-in driver for the one-driver rows: ``resume`` on a run, held where it would drive.

``python one_driver_child.py <run dir> <ready file> [<go file> | stubborn]``. The process goes
through the command's own door (``cli._drive``), with the drive itself replaced: once it is let
in it writes its pid at ``<ready file>.<pid>`` and sleeps until it is ended, as a driver waits
on a session.
Given a go file, it waits for that file before it asks, so several of them ask at one moment.
With ``stubborn`` in the go file's place it first starts a session that ignores SIGTERM, as the
run spawns one, so its own stop on a signal lasts the stop's whole grace.
A process the door refuses ends with the door's own exit status, its refusal on stderr.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from physgate.orchestrator import cli, stop_signals

DEAF = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(600)"


def main(run_dir: Path, ready: Path, go: Path | None, *, stubborn: bool = False) -> int:
    def held(*_args: object, **_kwargs: object) -> int:
        if stubborn:
            session = subprocess.Popen([sys.executable, "-c", DEAF], start_new_session=True)
            stop_signals.track(session, None)
            time.sleep(1)  # its handler is set before the driver says it is inside
        mine = Path(f"{ready}.{os.getpid()}")
        part = mine.with_name(mine.name + ".part")
        part.write_text(str(os.getpid()))
        part.rename(mine)
        time.sleep(600)
        return 0

    cli._drive_run = held  # type: ignore[assignment]  # noqa: SLF001 - the drive, stood in for
    args = argparse.Namespace(
        run_dir=run_dir,
        target=run_dir.parent / "target",
        install=run_dir.parent / "install",
        review_root=None,
    )
    deadline = time.monotonic() + 120
    while go is not None and not go.exists() and time.monotonic() < deadline:
        time.sleep(0.005)
    return cli._drive(args, resume=True, registrations=None)  # noqa: SLF001


if __name__ == "__main__":
    _stubborn = sys.argv[3:] == ["stubborn"]
    _go = Path(sys.argv[3]) if sys.argv[3:] and not _stubborn else None
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]), _go, stubborn=_stubborn))
