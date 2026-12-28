"""Putting a mutant into the checkout's own source for as long as its rows run, and back.

The older mutant scripts change the checkout itself. A session that ends sends its programs a
signal, and Python then stops without running ``finally``: the mutated source stayed in the
checkout, a broken rule nobody was told of. Here the source is put back on SIGTERM and SIGHUP
too. Nothing can put it back after SIGKILL or a power cut, so a script also refuses to start on
a source that differs from the commit.
"""

from __future__ import annotations

import signal
import subprocess
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from pathlib import Path
from types import FrameType

#: The sources that hold a mutant now, each with the bytes to put back.
_held: dict[Path, bytes] = {}

#: The signals a session or a system ends its programs with.
STOPS = (signal.SIGTERM, signal.SIGHUP)


def _put_back() -> None:
    for path, original in _held.items():
        path.write_bytes(original)


def _stopped(number: int, frame: FrameType | None) -> None:
    del frame
    for stop in STOPS:
        signal.signal(stop, signal.SIG_IGN)
    # Here and not only on the way out: the signal may come while the source is being put back.
    _put_back()
    raise SystemExit(128 + number)


@contextmanager
def restored_on_a_stop() -> Generator[None]:
    """While this holds, SIGTERM and SIGHUP put every mutated source back and then exit.

    A signal that the caller had set to be ignored (``nohup``) stays ignored.
    """
    before = {stop: signal.getsignal(stop) for stop in STOPS}
    for stop, handler in before.items():
        if handler != signal.SIG_IGN:
            signal.signal(stop, _stopped)
    try:
        yield
    finally:
        for stop, handler in before.items():
            signal.signal(stop, handler)


@contextmanager
def mutated(path: Path, text: str) -> Generator[None]:
    """``path`` holds ``text`` while this holds, and its own bytes again after it."""
    _held[path] = path.read_bytes()
    try:
        path.write_text(text)
        yield
    finally:
        path.write_bytes(_held[path])
        del _held[path]


def changed_from_head(root: Path, files: Iterable[str]) -> list[str]:
    """Those of ``files`` that differ from the commit the checkout is at, staged or not."""
    done = subprocess.run(  # noqa: S603 - git, fixed arguments
        ["git", "diff", "--name-only", "--no-renames", "HEAD", "--", *sorted(set(files))],  # noqa: S607
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.splitlines()
