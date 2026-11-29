"""A trial's directory made what the withheld-file tripwire accepts, before it is moved.

A raw trial's whole directory is moved once its session has ended: a protected trial's beneath
the role's withheld root, which every later session of the store holds as held out, a visible
one's beneath the baseline round's own directory, which every later raw session of the round
holds as held out. Each session's sentinel's tripwire (:mod:`physgate.hooks.withheld`) takes
anything beneath them that is not a directory it can open and list, or a regular file with
exactly one name, as a file it cannot be sure of, and refuses every call of that session. The
session's place holds what the session and the harness wired for it made there: the links to the
tool environment's programs in its own ``bin``, and whatever the session itself made, as deep as
it made it (a link, a pipe, a socket, a second name of a file, a directory it closed to its
owner). So before the move, every such entry in the trial's directory is made into one the
tripwire accepts, and what was done is written first, in the harness's own directory of the
trial (:data:`CLEARED`), which the session never had:

- an entry that is neither a directory nor a regular file (a link, to a file or to a directory,
  a pipe, a socket, a device) is removed, never followed; a link's target is recorded as text;
- a regular file with another name, every name of it inside the trial's directory, has each of
  them removed, with how many names it had: never copied, so no file a session shaped (a
  sparse one, say) costs the harness more than its removal; the walk has found them all
  before anything is removed, whatever their order;
- a directory its owner cannot list or search is opened to its owner (``u+rwx``), its mode as
  found recorded: the directory itself, held by a descriptor opened without following a link
  and held to the device and inode the walk found, never a path that may lead elsewhere since.

Every name is reached through directory descriptors, no link followed at any step, as the
tripwire reaches them. The record is written, and synced, before anything is changed, and a
second pass (a round resumed after a kill between the two) adds to it, never replaces what it
holds; a pass that finds nothing writes nothing.

A regular file that has a name outside the trial's directory (the walk, whole, found fewer
names of it inside than the file has) is never removed: the other name may be a file the
session was withheld, which it could read by the name in its place, and removing that name
would leave nothing for the tripwire or a person to find. It is recorded as found
(:data:`OUTSIDE`), nothing more is changed, and :class:`NameOutsideThePlace` is raised: the
trial is left where it ran for a person to look at. Whether a name lies outside is judged only
once no directory is left closed, since a closed one may hold the other names.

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
#: A regular file with a name outside the trial's directory: recorded as found, never removed.
OUTSIDE = "name_outside_the_place"
#: How many times a walk may find a directory closed to its owner, open it and walk again.
MOST_PASSES = 64
#: The bits a directory's owner needs for the tripwire to list it and look at what it holds.
_OWNER_ALL = stat.S_IRWXU
#: A descriptor naming a directory without reading it (Linux): opened with no permission on it.
_PATH_ONLY = getattr(os, "O_PATH", 0)


class PlaceNotCleared(Exception):  # noqa: N818 - named for what is left, as the runner says it
    """The trial's directory could not be walked or made acceptable whole; nothing names a path."""


class NameOutsideThePlace(PlaceNotCleared):
    """Files in the trial's directory have a name outside it; none was removed.

    ``files`` is how many such files were found, ``names`` how many names of them lie in the
    trial's directory.
    """

    def __init__(self, files: int, names: int) -> None:
        """``files`` such files, under ``names`` names in the trial's directory."""
        self.files, self.names = files, names
        said = f"{files} file{'' if files == 1 else 's'} in the trial's directory"
        super().__init__(f"{said} {'has' if files == 1 else 'have'} a name outside it")


@dataclass(frozen=True)
class _Entry:
    """One entry the tripwire would refuse: where it is, and what it is."""

    parent: tuple[str, ...]
    name: str
    kind: str
    target: str | None = None
    names: int | None = None
    mode: str | None = None
    #: How many of the file's names the walk found inside the trial's directory.
    inside: int | None = None
    #: A closed directory's device and inode as the walk found it, or those of a file with
    #: another name; never recorded.
    identity: tuple[int, int] | None = None

    @property
    def path(self) -> str:
        return "/".join((*self.parent, self.name))

    def recorded(self) -> dict[str, Any]:
        line: dict[str, Any] = {"path": self.path, "kind": self.kind}
        for key in ("target", "names", "inside", "mode"):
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
                    held = (info.st_dev, info.st_ino)
                    found.append(_Entry(parts, name, CLOSED, mode=mode, identity=held))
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
                held = (info.st_dev, info.st_ino)
                found.append(_Entry(parts, name, OTHER_NAMES, names=info.st_nlink, identity=held))
    finally:
        for fd, _, _ in stack:
            os.close(fd)
    return found


def _write_record(record: Path, found: list[_Entry]) -> None:
    """Add ``found`` to the record at ``record``, through a twin synced and renamed over it."""
    entries = _earlier(record)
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


def _earlier(record: Path) -> list[dict[str, Any]]:
    """What earlier clearings of the trial recorded at ``record``; nothing where there is none.

    Raises:
        PlaceNotCleared: the record is there and cannot be read as one.
    """
    if not os.path.lexists(record):
        return []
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
    return list(earlier["cleared"])


def _open_to_owner(fd: int, entry: _Entry) -> None:
    """Give a closed directory's owner every bit it lacks, through the directory itself.

    The entry is opened beneath ``fd`` without following a link, its device and inode held to
    what the walk found, and changed through that descriptor: never by a name a link put in its
    place since. A directory its owner can read is changed by its own descriptor (``fchmod``).
    One it cannot read is opened without reading (Linux's ``O_PATH``) and changed through the
    descriptor's own name in ``/proc/self/fd``, which is that very directory; where there is no
    such open (macOS), by its name in ``fd`` with the last step not followed
    (``fchmodat(AT_SYMLINK_NOFOLLOW)``), and held to the walk's identity again after. Where
    neither is there, nothing is changed and the clearing fails.
    """
    assert entry.identity is not None and entry.mode is not None  # set on every closed entry
    mode = int(entry.mode, 8) | _OWNER_ALL
    try:
        held = os.open(entry.name, _DIRECTORY, dir_fd=fd)
    except PermissionError:
        held = -1
    if held < 0 and _PATH_ONLY:
        held = os.open(entry.name, _PATH_ONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        _held_to(os.fstat(held), entry)
        try:
            os.chmod(f"/proc/self/fd/{held}", mode)
        finally:
            os.close(held)
    elif held >= 0:
        try:
            _held_to(os.fstat(held), entry)
            os.fchmod(held, mode)
        finally:
            os.close(held)
    elif os.chmod in os.supports_follow_symlinks and os.chmod in os.supports_dir_fd:
        _held_to(os.stat(entry.name, dir_fd=fd, follow_symlinks=False), entry)
        os.chmod(entry.name, mode, dir_fd=fd, follow_symlinks=False)
    else:
        msg = "a directory closed to its owner cannot be opened here without following a link"
        raise PlaceNotCleared(msg)
    _held_to(os.stat(entry.name, dir_fd=fd, follow_symlinks=False), entry)


def _held_to(info: os.stat_result, entry: _Entry) -> None:
    if not stat.S_ISDIR(info.st_mode) or (info.st_dev, info.st_ino) != entry.identity:
        msg = "a directory in the trial's place changed while it was opened"
        raise PlaceNotCleared(msg)


def _act(top: int, entry: _Entry) -> None:
    fd = _open_beneath(top, entry.parent)
    try:
        if entry.kind == CLOSED:
            _open_to_owner(fd, entry)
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
        NameOutsideThePlace: a file in it has a name outside it. Recorded; neither it nor
            anything else the same walk found is changed. Raised again by every later clearing
            of the trial, from the record alone: the other name may be gone by then, and what
            the session could read by it is no less read.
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
        before = [e for e in _earlier(record) if isinstance(e, dict) and e.get("kind") == OUTSIDE]
        if before:
            # One line per name found inside, each saying how many of its file's were: so many
            # lines of a file as it had names inside.
            files = sum(1 / max(int(e.get("inside") or 1), 1) for e in before)
            raise NameOutsideThePlace(max(round(files), 1), len(before))
        for _ in range(MOST_PASSES):
            found = _walked(top)
            whole = not any(entry.kind == CLOSED for entry in found)
            if not whole:
                # A closed directory may hold the other names of a file: which of them lie
                # outside is judged, and any of them removed, only once every one is open.
                found = [entry for entry in found if entry.kind != OTHER_NAMES]
            outside = _outside(found)
            if outside:
                _recorded(record, outside)
                raise NameOutsideThePlace(len({e.identity for e in outside}), len(outside))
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
            if whole:
                return changed  # nothing was left unwalked
        msg = f"the trial's directory holds directories closed to their owner past {MOST_PASSES}"
        raise PlaceNotCleared(msg + " levels")
    finally:
        os.close(top)


def _outside(found: list[_Entry]) -> list[_Entry]:
    """The names, of those a whole walk found, of each file that has a name outside the walk.

    A file has as many names as its link count says; one found under fewer inside the trial's
    directory has the rest elsewhere. Each is given as it is recorded: by its kind
    (:data:`OUTSIDE`), with how many names the file has and how many were found inside.
    """
    inside: dict[tuple[int, int] | None, int] = {}
    for entry in found:
        if entry.kind == OTHER_NAMES:
            inside[entry.identity] = inside.get(entry.identity, 0) + 1
    return [
        _Entry(
            e.parent, e.name, OUTSIDE, names=e.names, inside=inside[e.identity], identity=e.identity
        )
        for e in found
        if e.kind == OTHER_NAMES and e.names is not None and inside[e.identity] < e.names
    ]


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
