"""Putting a guide into its run: the whole folder in one move, and nothing else of the run touched.

The new folder is made beside the calls, in the writer's work folder, with everything in it: the
guide, its files, the makers' models a person added to the guide that is there, and the record
that it is ready. Then the old folder is moved out and the new one in. Both moves are renames on
one disk, so nobody reads half a guide, and a failure between them puts the old folder back. The
one other thing written into a run is ``status.json``, which says how the writing stands.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from physgate.build.guide.folder import COMPONENTS, GUIDE_DIR
from physgate.build.guide.progress import (
    MAX_STATUS_BYTES,
    STATUS_FILE,
    Progress,
    over,
    read_progress,
    rendered,
)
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


def place(run_dir: Path, work: Path, files: Mapping[str, bytes], ready: Progress) -> None:
    """Put the guide ``files`` make into the run, in place of the one that is there.

    Raises:
        PlacingError: a file's name leaves the folder, or the folder cannot be moved. The run's
            guide is then the one it was.
    """
    target = guide_dir(run_dir)
    new, old = work / NEW, work / OLD
    new.mkdir()
    for name, data in {**files, STATUS_FILE: rendered(ready)}.items():
        path = new / name
        if os.path.normpath(path) != str(path) or not path.is_relative_to(new):
            msg = f"the guide names a file outside its folder: {name}"
            raise PlacingError(msg)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if (target / COMPONENTS).is_dir() and not (target / COMPONENTS).is_symlink():
        # What a person added stays: the makers' own files, which no guide may carry.
        shutil.copytree(target / COMPONENTS, new / COMPONENTS, symlinks=True)
    try:
        if target.exists():
            target.rename(old)
        try:
            new.rename(target)
        except OSError:
            if old.exists():
                old.rename(target)
            raise
    except OSError as exc:
        msg = f"the guide's folder could not be moved into the run: {exc.strerror}"
        raise PlacingError(msg) from None


def now_utc() -> datetime:
    """The time now, in UTC."""
    return datetime.now(UTC)
