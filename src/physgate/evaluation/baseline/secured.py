"""A trial's directory made what the withheld-file tripwire accepts, before it is withheld.

A protected trial's whole directory is moved beneath the role's withheld root once its session
has ended, and that root is one every later session of the store holds as held out: its
sentinel's tripwire (:mod:`physgate.hooks.withheld`) takes anything beneath it that is not a
directory it can open and list, or a regular file with exactly one name, as a file it cannot be
sure of, and refuses every call of that session. The session's place holds what the session and
the harness wired for it made there: the links to the tool environment's programs in its own
``bin``, and whatever the session itself made, as deep as it made it (a link, a pipe, a socket, a
second name of a file, a directory it closed to its owner). So before the move, every such entry
in the trial's directory is made into one the tripwire accepts, and what was done is written
first, in the harness's own directory of the trial (:data:`CLEARED`), which the session never
had:

- an entry that is neither a directory nor a regular file (a link, to a file or to a directory,
  a pipe, a socket, a device) is removed, never followed; a link's target is recorded as text;
- a regular file with another name, here or anywhere else, is replaced by a copy of itself with
  one name, so what it held stays; one that cannot be read is removed;
- a directory its owner cannot list or search is opened to its owner (``u+rwx``), its mode as
  found recorded.

Every name is reached through directory descriptors, no link followed at any step, as the
tripwire reaches them. The record is written, and synced, before anything is changed, and a
second pass (a round resumed after a kill between the two) adds to it, never replaces what it
holds; a pass that finds nothing writes nothing.

What this does not make acceptable is said, never mended: a tree deeper than the descriptors a
process may hold, or one the walk cannot list for any other reason, raises
:class:`PlaceNotCleared`, and the trial is then left where it ran.
"""

from __future__ import annotations

import json
import os
import secrets
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: In the harness's directory of a trial: what was removed or changed in it before it was
#: withheld, one entry each, by its path relative to the trial's directory.
CLEARED = "cleared.json"
CLEARED_FORMAT = 1

_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_READ = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
#: The kinds of entry the record names besides a removed one's own kind (``link``, ``fifo``,
#: ``socket``, ``character_device``, ``block_device``, ``other``).
CLOSED = "directory_closed"
OTHER_NAMES = "other_names"
#: How many times a walk may find a directory closed to its owner, open it and walk again.
MOST_PASSES = 64
#: The bits a directory's owner needs for the tripwire to list it and look at what it holds.
_OWNER_ALL = stat.S_IRWXU
_COPY_CHUNK = 1 << 20


class PlaceNotCleared(Exception):  # noqa: N818 - named for what is left, as the runner says it
    """The trial's directory could not be walked or made acceptable whole; nothing names a path."""


@dataclass(frozen=True)
class _Entry:
    """One entry the tripwire would refuse: where it is, and what it is."""

    parent: tuple[str, ...]
    name: str
    kind: str
    target: str | None = None
    names: int | None = None
    mode: str | None = None
    #: For a file with other names: whether a copy of it is kept (it can be read) or not.
    kept: bool | None = None

    @property
    def path(self) -> str:
        return "/".join((*self.parent, self.name))

    def recorded(self) -> dict[str, Any]:
        line: dict[str, Any] = {"path": self.path, "kind": self.kind}
        for key in ("target", "names", "mode", "kept"):
            value = getattr(self, key)
            if value is not None:
                line[key] = value
        return line


def _kind(mode: int) -> str:
    if stat.S_ISLNK(mode):
        return "link"
    if stat.S_ISFIFO(mode):
        return "fifo"
    if stat.S_ISSOCK(mode):
        return "socket"
    if stat.S_ISCHR(mode):
        return "character_device"
    if stat.S_ISBLK(mode):
        return "block_device"
    return "other"


def _open_beneath(top: int, parts: tuple[str, ...]) -> int:
    """A descriptor of the directory ``parts`` beneath ``top``, no link followed."""
    fd = os.dup(top)
    try:
        for part in parts:
            child = os.open(part, _DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def _found(top: int) -> list[_Entry]:
    """Every entry beneath ``top`` the tripwire would refuse, in the order of a sorted walk.

    A directory its owner cannot list or search is one of them, and is not entered: what it
    holds is found once it has been opened. One descriptor is held per level, as the tripwire
    holds them.
    """
    found: list[_Entry] = []
    stack: list[tuple[int, tuple[str, ...], Iterator[str]]] = []

    def enter(fd: int, parts: tuple[str, ...]) -> None:
        names = sorted(os.listdir(fd))
        stack.append((fd, parts, iter(names)))

    enter(os.dup(top), ())
    try:
        while stack:
            fd, parts, names = stack[-1]
            name = next(names, None)
            if name is None:
                os.close(fd)
                stack.pop()
                continue
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                if info.st_mode & _OWNER_ALL != _OWNER_ALL:
                    mode = oct(stat.S_IMODE(info.st_mode))
                    found.append(_Entry(parts, name, CLOSED, mode=mode))
                    continue
                child = os.open(name, _DIRECTORY, dir_fd=fd)
                try:
                    enter(child, (*parts, name))
                except BaseException:
                    os.close(child)
                    raise
            elif not stat.S_ISREG(info.st_mode):
                target = os.readlink(name, dir_fd=fd) if stat.S_ISLNK(info.st_mode) else None
                found.append(_Entry(parts, name, _kind(info.st_mode), target=target))
            elif info.st_nlink != 1:
                kept = bool(info.st_mode & stat.S_IRUSR)
                found.append(_Entry(parts, name, OTHER_NAMES, names=info.st_nlink, kept=kept))
    finally:
        for fd, _, _ in stack:
            os.close(fd)
    return found


def _write_record(record: Path, found: list[_Entry]) -> None:
    """Add ``found`` to the record at ``record``, through a twin synced and renamed over it."""
    entries: list[dict[str, Any]] = []
    if os.path.lexists(record):
        try:
            fd = os.open(record, _READ)
        except OSError as exc:
            raise PlaceNotCleared("the record of an earlier clearing cannot be opened") from exc
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise PlaceNotCleared("the record of an earlier clearing is not a file")
            try:
                earlier = json.loads(handle.read())
            except ValueError as exc:
                raise PlaceNotCleared("the record of an earlier clearing does not read") from exc
        if not isinstance(earlier, dict) or not isinstance(earlier.get("cleared"), list):
            raise PlaceNotCleared("the record of an earlier clearing is not one")
        entries = list(earlier["cleared"])
    # A pass a kill cut short recorded what it found before it changed any of it: what it had
    # not changed yet is found again, and is not written twice.
    entries += [line for line in (entry.recorded() for entry in found) if line not in entries]
    text = json.dumps({"format": CLEARED_FORMAT, "cleared": entries}, sort_keys=True) + "\n"
    record.parent.mkdir(mode=0o700, exist_ok=True)
    twin = record.with_name(f".{record.name}.{secrets.token_hex(6)}")
    fd = os.open(twin, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, text.encode("utf-8", errors="surrogateescape"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(twin, record)
    directory = os.open(record.parent, _DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _one_name(fd: int, name: str) -> None:
    """Replace the file ``name`` in ``fd`` by a copy of itself with one name."""
    source = os.open(name, _READ, dir_fd=fd)
    try:
        info = os.fstat(source)
        if not stat.S_ISREG(info.st_mode):
            msg = "a file in the trial's place changed while it was copied"
            raise PlaceNotCleared(msg)
        twin = f".{name[:200]}.{secrets.token_hex(6)}"
        made = os.open(twin, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            while chunk := os.read(source, _COPY_CHUNK):
                os.write(made, chunk)
            os.fchmod(made, stat.S_IMODE(info.st_mode))
            os.fsync(made)
        finally:
            os.close(made)
    finally:
        os.close(source)
    os.rename(twin, name, src_dir_fd=fd, dst_dir_fd=fd)


def _act(top: int, entry: _Entry) -> None:
    fd = _open_beneath(top, entry.parent)
    try:
        if entry.kind == CLOSED:
            info = os.stat(entry.name, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISDIR(info.st_mode):
                msg = "a directory in the trial's place changed while it was opened"
                raise PlaceNotCleared(msg)
            # Not followed: it was a directory as it was looked at, and nothing runs in the
            # place now. Looked at again once opened: the same directory, never a link.
            os.chmod(entry.name, stat.S_IMODE(info.st_mode) | _OWNER_ALL, dir_fd=fd)
            again = os.stat(entry.name, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISDIR(again.st_mode) or again.st_ino != info.st_ino:
                msg = "a directory in the trial's place changed while it was opened"
                raise PlaceNotCleared(msg)
        elif entry.kind == OTHER_NAMES and entry.kept:
            _one_name(fd, entry.name)
        else:
            info = os.stat(entry.name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                msg = "an entry in the trial's place became a directory while it was cleared"
                raise PlaceNotCleared(msg)
            os.unlink(entry.name, dir_fd=fd)
    finally:
        os.close(fd)


def clear_for_withholding(trial_dir: Path, record: Path) -> int:
    """Make every entry beneath ``trial_dir`` one the tripwire accepts; how many were changed.

    What is changed is added to ``record`` (in the harness's directory of the trial) before any
    of it is changed. A trial directory that is not there holds nothing to clear.

    Raises:
        PlaceNotCleared: the directory cannot be walked whole, the record cannot be written, or
            an entry cannot be made acceptable. What is done by then stays done and recorded;
            the trial is the caller's to leave where it is.
    """
    try:
        top = os.open(trial_dir, _DIRECTORY)
    except FileNotFoundError:
        return 0
    except OSError as exc:
        raise PlaceNotCleared(f"the trial's directory cannot be opened ({exc.strerror})") from None
    changed = 0
    try:
        for _ in range(MOST_PASSES):
            found = _walked(top)
            if not found:
                return changed
            _recorded(record, found)
            for entry in found:
                try:
                    _act(top, entry)
                except PlaceNotCleared:
                    raise
                except FileNotFoundError:
                    continue  # gone already: a pass a kill cut short had removed it
                except OSError as exc:
                    msg = f"an entry of kind {entry.kind} cannot be cleared ({exc.strerror})"
                    raise PlaceNotCleared(msg) from None
            changed += len(found)
            if not any(entry.kind == CLOSED for entry in found):
                return changed  # nothing was left unwalked
        msg = f"the trial's directory holds directories closed to their owner past {MOST_PASSES}"
        raise PlaceNotCleared(msg + " levels")
    finally:
        os.close(top)


def _walked(top: int) -> list[_Entry]:
    try:
        return _found(top)
    except (OSError, RecursionError) as exc:
        why = exc.strerror if isinstance(exc, OSError) else "it is too deep to walk"
        raise PlaceNotCleared(f"the trial's directory cannot be walked whole ({why})") from None


def _recorded(record: Path, found: list[_Entry]) -> None:
    try:
        _write_record(record, found)
    except OSError as exc:
        msg = f"the record of what is cleared cannot be written ({exc.strerror})"
        raise PlaceNotCleared(msg) from None
