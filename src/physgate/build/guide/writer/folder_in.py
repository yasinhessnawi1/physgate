"""Putting a guide into its run: the whole folder in one move, and nothing else of the run touched.

The new folder is made beside the calls, in the writer's work folder, with everything in it: the
guide, its files, the makers' models a person added to the guide that is there, and the record
that it is ready. Then the two folders change places in one step of the file system, so that at
every moment one whole guide stands there, whatever ends the writer. Where a file system has no
such step, the old folder is moved out and the new one in, and anything that ends the writer in
between puts the old one back. A guide with less in it than the one that stands is not put in its
place (:func:`worse`). The one other thing written into a run is ``status.json``, which says how
the writing stands.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import shutil
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from physgate.build.guide.folder import COMPONENTS, GUIDE_DIR, GUIDE_FILE, guide_of
from physgate.build.guide.progress import (
    MAX_STATUS_BYTES,
    STATUS_FILE,
    Progress,
    over,
    read_progress,
    rendered,
)
from physgate.build.guide.schema import MAX_GUIDE_BYTES, Guide, WrittenByCode
from physgate.collaborator.record import write_whole

NEW, OLD = "guide", "guide_before"


class PlacingError(ValueError):
    """The guide's folder cannot be written or moved: why, in words."""


def guide_dir(run_dir: Path) -> Path:
    """The run's guide folder.

    Raises:
        PlacingError: something else stands at its name, or it is a link.
    """
    folder = run_dir / GUIDE_DIR
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        msg = f"the run's {GUIDE_DIR} is no folder of its own"
        raise PlacingError(msg)
    return folder


def progress_of(run_dir: Path) -> Progress | None:
    """How the last writing of the run's guide stands; none where nothing says."""
    path = guide_dir(run_dir) / STATUS_FILE
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_STATUS_BYTES:
        return None
    return read_progress(path.read_bytes())


def being_written(run_dir: Path, now: datetime) -> bool:
    """Whether another writer is at work on the run's guide, as far as its record says."""
    progress = progress_of(run_dir)
    return progress is not None and progress.state == "writing" and not over(progress, now)


def tell(run_dir: Path, progress: Progress) -> None:
    """Write how the writing stands into the run's guide folder."""
    folder = guide_dir(run_dir)
    folder.mkdir(exist_ok=True)
    write_whole(folder / STATUS_FILE, rendered(progress))


def same_disk(run_dir: Path, work: Path) -> bool:
    """Whether a folder can be moved from ``work`` into the run by a rename."""
    return run_dir.stat().st_dev == work.stat().st_dev


def standing(run_dir: Path) -> Guide | None:
    """The guide the run has now; none where it has none that the page could show."""
    path = guide_dir(run_dir) / GUIDE_FILE
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_GUIDE_BYTES:
        return None
    return guide_of(path.read_bytes())[0]


def worse(new: Guide, old: Guide) -> bool:
    """Whether ``new`` lacks something that ``old`` has: a section, a part's place, or words."""

    def plain(guide: Guide) -> int:
        return sum(isinstance(one.source, WrittenByCode) for one in guide.assembly)

    if {one.section for one in new.missing} - {one.section for one in old.missing}:
        return True
    same = new.run is not None and old.run is not None and new.run.commit == old.run.commit
    if not same or not old.assembly:
        return False
    return len(new.instances) < len(old.instances) or plain(new) > plain(old)


def _swap(one: Path, other: Path) -> bool:
    """Let two folders change places in one step; ``False`` where the system cannot."""
    libc = ctypes.CDLL(None, use_errno=True)
    name, here, exchange = (
        ("renameatx_np", -2, 2) if sys.platform == "darwin" else ("renameat2", -100, 2)
    )
    call = getattr(libc, name, None)
    if call is None:
        return False
    call.argtypes = (
        ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint,
    )  # fmt: skip
    return bool(call(here, os.fsencode(one), here, os.fsencode(other), exchange) == 0)


def built(work: Path, files: Mapping[str, bytes], ready: Progress) -> Path:
    """The guide ``files`` make, whole, in a folder of the writer's own.

    Raises:
        PlacingError: a file's name leaves the folder.
    """
    new = work / NEW
    new.mkdir()
    for name, data in {**files, STATUS_FILE: rendered(ready)}.items():
        path = new / name
        if os.path.normpath(path) != str(path) or not path.is_relative_to(new):
            msg = f"the guide names a file outside its folder: {name}"
            raise PlacingError(msg)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return new


def place(run_dir: Path, work: Path, files: Mapping[str, bytes], ready: Progress) -> None:
    """Put the guide ``files`` make into the run, in place of the one that is there.

    Raises:
        PlacingError: a file's name leaves the folder, or the folder cannot be moved. The run's
            guide is then the one it was.
    """
    target = guide_dir(run_dir)
    new, old = built(work, files, ready), work / OLD
    if (target / COMPONENTS).is_dir() and not (target / COMPONENTS).is_symlink():
        # What a person added stays: the makers' own files, which no guide may carry.
        shutil.copytree(target / COMPONENTS, new / COMPONENTS, symlinks=True)
    try:
        if not target.exists():
            new.rename(target)
        elif _swap(new, target):
            # The new guide is in place. The old one only keeps a name that says less, if this
            # cannot be done, and that is no failure to write the guide.
            with contextlib.suppress(OSError):
                new.rename(old)
        else:
            try:
                target.rename(old)
                new.rename(target)
            except BaseException:
                # Also what stops the writer: the run is not left without a guide.
                if old.exists() and not target.exists():
                    old.rename(target)
                raise
    except OSError as exc:
        msg = f"the guide's folder could not be moved into the run: {exc.strerror}"
        raise PlacingError(msg) from None


def now_utc() -> datetime:
    """The time now, in UTC."""
    return datetime.now(UTC)
