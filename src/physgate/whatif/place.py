"""Where a what-if may be written, and the one write.

A what-if is never written into a run or into the design-state graph: it is not a record of
the run and not design state. So the directory named, by its real path, and every directory
above it are looked at, and the write is refused where any of them is:

- a run directory (it holds the run's event log, ``events.jsonl``);
- a worktree a run's sessions work in (it holds ``.physgate``);
- a design-state store (it holds the store's journal, ``journal.jsonl``, and ``nodes``).

The directory itself may not be a symbolic link, nor anything but a directory. The file is
written under a new temporary name beside its final one, opened exclusively and never through
a link, and renamed over it, so what is at the final name is replaced and never written
through; a final name that is a link or not a regular file is refused first.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from physgate.whatif.exceptions import NOT_A_PLACE_TO_WRITE, WhatIfRefusedError

#: What marks a run directory, a run's worktree and a design-state store.
RUN_LOG = "events.jsonl"
SESSION_DIRECTORY = ".physgate"
STORE_NODES = "nodes"
STORE_JOURNAL = "journal.jsonl"


def _refused(message: str, out: Path) -> WhatIfRefusedError:
    return WhatIfRefusedError(NOT_A_PLACE_TO_WRITE, message, out=out.name)


def _inside(directory: Path) -> str | None:
    """What ``directory`` is that a what-if is never written into, or None."""
    if (directory / RUN_LOG).exists():
        return "a run directory"
    if (directory / SESSION_DIRECTORY).exists():
        return "a worktree of a run"
    if (directory / STORE_NODES).is_dir() and (directory / STORE_JOURNAL).exists():
        return "a design-state store"
    return None


def require_place(out: Path, name: str | None = None) -> Path:
    """The real path of ``out`` if a what-if may be written there, as ``name`` when one is given.

    Raises:
        WhatIfRefusedError: ``out`` is a link or not a directory, lies in a run, a run's
            worktree or a design-state store, or ``name`` there is a link or not a regular file.
    """
    try:
        nameable = b"\0" not in os.fsencode(out)
    except ValueError:
        nameable = False
    if not nameable:
        msg = (
            "--out is not a path a directory can have: it holds a NUL or text that is not encodable"
        )
        raise WhatIfRefusedError(NOT_A_PLACE_TO_WRITE, msg)
    if out.is_symlink():
        raise _refused(f"--out {out} is a symbolic link: name the directory itself", out)
    if out.exists() and not out.is_dir():
        raise _refused(f"--out {out} is not a directory", out)
    real = Path(os.path.realpath(out))
    for directory in (real, *real.parents):
        what = _inside(directory)
        if what is not None:
            where = "is" if directory == real else "lies in"
            msg = (
                f"--out {out} {where} {what}: a what-if is not a record of the run and not "
                "design state, and is never written there"
            )
            raise _refused(msg, out)
    if name is None:
        return real
    target = real / name
    if target.is_symlink():
        raise _refused(f"{name} in --out is a symbolic link: only a file is replaced", out)
    if target.exists() and not target.is_file():
        raise _refused(f"{name} in --out is there and is not a regular file", out)
    return real


def write(directory: Path, name: str, data: bytes) -> Path:
    """Write ``data`` as ``name`` in ``directory`` (made if it is not there); the file's path."""
    directory.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    temporary = directory / f".{name}.{secrets.token_hex(8)}.tmp"
    descriptor = os.open(temporary, flags, 0o666)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.replace(temporary, directory / name)
    finally:
        temporary.unlink(missing_ok=True)
    return directory / name
