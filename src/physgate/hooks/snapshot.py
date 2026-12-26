"""What the sentinel records about a protected tree, and how it puts one back.

**Detection is by stat signature, not by content.** Measured against eleven
attacks on a protected file, a signature of (type, mode, device, inode, size,
modification time, change time, link count), taken with ``lstat`` over a walk
that never follows a link, caught all eleven: a write followed by restoring the
modification time (the change time moves, and a user cannot set it), a hard
link made elsewhere (the link count and change time move), a file or a
directory swapped for a symlink, a mode change. A content hash that followed
links missed four of them. Content is hashed only when a signature has moved,
to tell a real change from a touch.

**A file is put back by replacing it, never by writing into it.** Measured:
writing the old bytes back into a file keeps a hard link to it alive, so the
alias that was used to change it can change it again; replacing the file gives
it a new inode and breaks the alias.

**Nothing is deleted.** Something new inside a protected tree, or something of
the wrong type where a file was, is moved into the session's quarantine under a
counter that is never reused, so what an agent planted is kept as evidence.

**A root may name its own exclusions.** A root's caller may pass paths beneath
it that this walk does not enter and does not record — the same carve-out
``paths.py``'s ``protection()`` already honours for a root's own
``exceptions`` (``knowledge/staging/`` inside the otherwise wholly protected
``knowledge/``). An excluded path is skipped whole, directory or file: nothing
beneath it is walked, signed, recorded, or restored, so a legitimate write
there is invisible to this module, not merely untouched by it. It is the root's
own: another root that lies there is walked all the same.

**No byte is kept of a file the session may not read.** The kept bytes lie in the
session's hook state directory, and a copy is one more place to read a file from. So
a file the caller names as sealed (the held-out tier, a run record withheld from the
session) has its digest taken and nothing else: a change to it is found, and it is
never put back from here.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import stat
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence
    from typing import Any

Signature = tuple[str, int, int, int, int, int, int, int]


class Entry:
    """One path in a protected tree as it stood."""

    __slots__ = ("digest", "link", "signature")

    def __init__(self, signature: Signature, digest: str | None, link: str | None) -> None:
        """The signature, a regular file's sha256, and a symlink's target."""
        self.signature = signature
        self.digest = digest
        self.link = link


def signature(st: os.stat_result) -> Signature:
    """The stat signature of an ``lstat`` result."""
    kind = (
        "link"
        if stat.S_ISLNK(st.st_mode)
        else "dir"
        if stat.S_ISDIR(st.st_mode)
        else "file"
        if stat.S_ISREG(st.st_mode)
        else "other"
    )
    return (
        kind,
        stat.S_IMODE(st.st_mode),
        st.st_dev,
        st.st_ino,
        st.st_size,
        st.st_mtime_ns,
        st.st_ctime_ns,
        st.st_nlink,
    )


#: ``exclude`` prepared once per walk: the paths as given, matched exactly, and each
#: without a trailing separator, matched as an ancestor.
Exclusions = tuple[frozenset[str], frozenset[str]]


def _exclusions(exclude: Sequence[str] | Exclusions) -> Exclusions:
    """``exclude`` as two sets, built once per walk rather than once per entry."""
    if isinstance(exclude, tuple) and len(exclude) == 2 and isinstance(exclude[0], frozenset):
        return exclude
    paths = [str(e) for e in exclude]
    return frozenset(paths), frozenset(e.rstrip("/") for e in paths)


def _excluded(path: str, exclude: Exclusions) -> bool:
    """Whether ``path`` is one of ``exclude`` or lies beneath one.

    The same test as ``path == e or path.startswith(e.rstrip("/") + "/")`` over
    every ``e``, by set lookups on ``path`` and each of its proper ancestors, so the
    cost follows the path's depth, not the number of exclusions. A root may exclude
    hundreds of entries (every non-executing entry at the top of an environment's
    ``site-packages``), and this runs for every entry of every protected tree at
    every hook.
    """
    exact, bases = exclude
    if not exact:
        return False
    if path in exact:
        return True
    current = path
    while "/" in current:
        parent = current.rpartition("/")[0]
        if not parent:
            # The root, which an absolute path has and a relative one does not.
            return "" in bases and path.startswith("/")
        if parent in bases:
            return True
        current = parent
    return False


def walk(
    root: str, exclude: Sequence[str] | Exclusions = ()
) -> Iterator[tuple[str, os.stat_result]]:
    """``root`` and everything beneath it, by ``lstat``, never following a link.

    A path equal to, or beneath, one of ``exclude`` is skipped whole: not
    yielded, and not descended into.
    """
    excluded = _exclusions(exclude)
    if _excluded(root, excluded):
        return
    try:
        st = os.lstat(root)
    except FileNotFoundError:
        return
    yield root, st
    if stat.S_ISDIR(st.st_mode):
        yield from _below(root, excluded)


_NOTHING: Exclusions = (frozenset(), frozenset())


def _below(directory: str, exclude: Exclusions = _NOTHING) -> Iterator[tuple[str, os.stat_result]]:
    # One listing that hands back each entry's joined path, then the same
    # ``lstat`` per entry as ever: the sentinel walks every protected tree at
    # every hook, so the path building happens in C rather than here.
    try:
        with os.scandir(directory) as listing:
            entries = sorted(listing, key=lambda entry: entry.name)
    except OSError:
        return
    for entry in entries:
        if _excluded(entry.path, exclude):
            continue
        try:
            st = entry.stat(follow_symlinks=False)
        except FileNotFoundError:
            continue
        yield entry.path, st
        if stat.S_ISDIR(st.st_mode):
            yield from _below(entry.path, exclude)


def signatures(roots: list[str], exclude: Sequence[str] = ()) -> dict[str, Signature]:
    """The signature of every path under ``roots``, except anything under ``exclude``."""
    excluded = _exclusions(exclude)
    return {path: signature(st) for root in roots for path, st in walk(root, excluded)}


def file_digest(path: str) -> str:
    """The sha256 of a file's bytes, read without following a final symlink."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        h = hashlib.sha256()
        while chunk := os.read(fd, 1 << 20):
            h.update(chunk)
        return h.hexdigest()
    finally:
        os.close(fd)


class BlobStore:
    """Bytes of protected files, content-addressed, so a revert has them to hand.

    **One pack file per batch, not one file per blob.** The session's first hook
    keeps the bytes of every protected file, a few hundred of them, and a file
    each cost a create and a rename apiece: 587 ms median for that hook on the
    server, where the state directory sat on a network filesystem and a rename
    took 1.6 ms. Now a batch is one pack file, created exclusively under a name
    never used before and never rewritten, plus one index naming each digest's
    pack, offset and length, replaced whole. A pack the index does not name yet
    (a hook killed between the two writes) is never read.
    """

    INDEX = "index.json"

    def __init__(self, directory: str) -> None:
        """Keep blobs under ``directory``."""
        self.directory = directory
        os.makedirs(directory, exist_ok=True)
        self._index: dict[str, list[Any]] | None = None

    def _load(self) -> dict[str, list[Any]]:
        if self._index is None:
            path = os.path.join(self.directory, self.INDEX)
            if os.path.exists(path):
                with open(path) as handle:
                    self._index = json.loads(handle.read())
            else:
                self._index = {}
        return self._index

    def keep(self, path: str) -> str:
        """Store the bytes of ``path``; return their digest."""
        return self.keep_all([path])[path]

    def keep_all(self, paths: list[str]) -> dict[str, str]:
        """Store the bytes of every path in one pack; return each path's digest."""
        index = self._load()
        pack = f"pack-{os.urandom(12).hex()}"
        chunks: list[bytes] = []
        added: dict[str, list[Any]] = {}
        digests: dict[str, str] = {}
        offset = 0
        for path in paths:
            with open(path, "rb") as handle:
                data = handle.read()
            digest = hashlib.sha256(data).hexdigest()
            digests[path] = digest
            if digest in index or digest in added:
                continue
            added[digest] = [pack, offset, len(data)]
            chunks.append(data)
            offset += len(data)
        if added:
            fd = os.open(
                os.path.join(self.directory, pack), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
            try:
                os.write(fd, b"".join(chunks))
            finally:
                os.close(fd)
            index.update(added)
            tmp = os.path.join(self.directory, f".{self.INDEX}.tmp")
            with open(tmp, "w") as handle:
                handle.write(json.dumps(index, sort_keys=True))
            os.replace(tmp, os.path.join(self.directory, self.INDEX))
        return digests

    def read(self, digest: str) -> bytes:
        """The bytes kept under ``digest``, checked against it."""
        pack, offset, length = self._load()[digest]
        with open(os.path.join(self.directory, pack), "rb") as source:
            source.seek(offset)
            data = source.read(length)
        if hashlib.sha256(data).hexdigest() != digest:
            msg = f"the kept bytes for {digest} do not match it"
            raise OSError(msg)
        return data

    def restore(self, path: str, digest: str, mode: int) -> None:
        """Replace ``path`` with the stored bytes, as a new file with ``mode``.

        The copy is made beside it under a name nobody can know before, and only where nothing
        is at that name: a session can write in the folder of a protected file (its home), and a
        link it left at a name it knew would be written through by a hook outside the sandbox.
        """
        parent = os.path.dirname(path)
        os.makedirs(parent, exist_ok=True)
        data = self.read(digest)
        # Not named after the file, whose own name may be as long as a name can be.
        name = f".{os.urandom(8).hex()}.sentinel-restore"
        tmp = os.path.join(parent, name)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                os.fchmod(handle.fileno(), mode)
            os.replace(tmp, path)
        except OSError:
            # Left there, the next check would take it for something the session planted.
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise


def record(
    roots: list[str],
    blobs: BlobStore,
    exclude: Mapping[str, Sequence[str]],
    sealed: Callable[[str], bool] | None = None,
) -> dict[str, Entry]:
    """Everything under ``roots``, every file's bytes kept in one pack.

    ``exclude`` names, for a root, what the walk of that root alone leaves out.

    A file ``sealed`` names has its digest taken and no byte kept: it can be told to have
    changed, and never put back from here.
    """
    found: dict[str, tuple[Signature, str | None]] = {}
    for root in roots:
        for path, st in walk(root, exclude.get(root, ())):
            sig = signature(st)
            found[path] = (sig, os.readlink(path) if sig[0] == "link" else None)
    files = [p for p, (sig, _) in found.items() if sig[0] == "file"]
    shut = {p for p in files if sealed is not None and sealed(p)}
    digests = blobs.keep_all([p for p in files if p not in shut])
    digests |= {p: file_digest(p) for p in shut}
    return {path: Entry(sig, digests.get(path), link) for path, (sig, link) in found.items()}


def quarantine(path: str, directory: str) -> str:
    """Move ``path`` into ``directory`` under a name never used before; return it.

    The name is a counter alone, never the entry's own: a held-out task's directory is named
    by its task's id, and the quarantine lies in the session's own state.
    """
    # Imported here: a quarantine is rare, and the module is not free to load on
    # every hook's hot path.
    import shutil

    os.makedirs(directory, exist_ok=True)
    n = 1
    while True:
        target = os.path.join(directory, f"{n:04d}")
        if not os.path.lexists(target):
            # A move, which copies and then removes when the quarantine is on
            # another volume from the protected tree.
            shutil.move(path, target)
            return target
        n += 1
