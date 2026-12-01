"""Which files the operator UI may read: an allowlist of roots, and what it never reads.

The server reaches a file only through :meth:`Allowlist.resolve`, and nothing a
request carries is ever a filesystem path: runs are addressed by the position of
their root and the name of their directory, sessions by their id. The paths that
do arrive here come from the server itself or from a run's own records, and a
record can be forged, so each is held to three tests in a fixed order:

1. **Resolve first.** The path is made real (``os.path.realpath``) before
   anything is checked, so a symlink inside an allowed root that points out of
   it, or a ``..`` that climbs out, is judged by where it lands and not by how it
   is spelt. Checking first and resolving afterwards would pass exactly those.
2. **The allowlist.** The real path must lie beneath a root named on the command
   line, by device and inode: the root's own (device, inode), recorded at start,
   must be one of the directories above the path. That follows a case variant
   on a volume that folds case and refuses one on a volume that does not, and it
   cannot be satisfied by a string that merely starts with the root's name. A
   permit must never be wider than the filesystem says, so no case folding here.
3. **The refused set.** The held-out tier, the evaluation corpora that carry
   their answers, and the harness checkout's own ``corpora`` directory are
   refused by the very test the file-tool hook refuses by (case folded, every
   spelling, and by inode), which errs toward refusing. Any path with a
   ``corpora`` component is refused as well, and so is any file named like a
   credential (a session's login file or its key files while it runs) or like
   the environment file, and any file with a second name on disk, since a hard
   link can give a refused file a name inside an allowed root.

At start, a root that contains a refused path or lies inside one refuses to
start, so the two sets can never overlap.

**The library.** Besides the run roots, the allowlist may name one more folder: the
curated library, the checkout's ``knowledge`` folder. It is a slot of its own and never a
run root, so nothing scans it for runs and no request addresses it by position. It sits in
the checkout beside the evaluation corpora, the private document tier, the source tree and
the environment file, so it is held to start checks of its own: a real folder named
``knowledge``, outside any corpus, overlapping no refused path and no run root. Inside it,
every refusal above holds as it does beneath a run root. One folder inside it is
**withheld**: ``reviewers``, the tree only reviewers read. Any local process can reach the
server, a builder's shell among them, and a builder that fetched its reviewer's rubric over
loopback would no longer be judged blind. The withheld folder is refused like the held-out
tier, by the resolver and therefore by the guard's read rule; it is not part of the start
overlap check, since it lies inside the library by construction. The descriptor walk that
writes go through reaches the run roots only, so no write can be aimed inside the library.

**The window between a check and an open.** :meth:`Allowlist.resolve` judges a path
and returns it; a reader then opens it by name. A same-user process that swaps a
checked file, or a directory above it, for a link in that moment would have the
reader open the link's target. For the read routes this stays a known window: they
reuse the package's readers, which open by name, and the guard holds each open to
the same rule. For anything that writes it is closed: :meth:`Allowlist.open_directory`
opens a directory by walking down to it from the root, one component at a time,
never through a link, and checks that what it reached is the directory that was
judged. Whatever happens to the names afterwards, the descriptor it returns is that
directory, and every file the caller then opens relative to it is beneath it.
"""

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import physgate
from physgate.hooks.paths import reaches
from physgate.orchestrator.credentials import KEY_FILE, KEY_HELPER, LOGIN_FILE
from physgate.ui.exceptions import PathRefusedError, StartupRefusedError

#: File names never read, wherever they sit: a running session's credential files
#: (inside the run directory while it runs) and the environment file.
SECRET_NAMES = frozenset(name.casefold() for name in (LOGIN_FILE, KEY_FILE, KEY_HELPER, ".env"))

#: A directory of this name holds evaluation corpora, which carry their answers.
CORPUS_DIR = "corpora"

#: The name the library folder has, as a checkout's own does.
LIBRARY_NAME = "knowledge"

#: The folder inside the library that only reviewers read, withheld from every request.
REVIEWERS_DIR = "reviewers"


#: The interpreter's own folders and this package's, as written.
_OWN_FOLDERS = (
    sys.prefix,
    sys.base_prefix,
    sys.exec_prefix,
    sys.base_exec_prefix,
    os.path.dirname(physgate.__file__),
)

#: Files a request may open besides the roots: the interpreter's own (a module imported late)
#: and this package's (its recorded price sheets). Nothing in a run directory is among them.
INTERPRETER_PATHS = tuple(sorted({os.path.realpath(p) for p in _OWN_FOLDERS}))


def _cache_mirrors(cache_prefix: str | None) -> tuple[str, ...]:
    """Where the compiled caches of the interpreter's and this package's own folders lie.

    Where Python is told to keep compiled caches beneath one folder of their own
    (``PYTHONPYCACHEPREFIX``, ``sys.pycache_prefix``), a module imported late is read back from
    a mirror of its own folder beneath that one, not from a ``__pycache__`` beside its source.
    Each mirror is named as Python makes it, real directories beneath the resolved cache folder,
    and is never resolved itself: a link planted where a mirror would be, before the server
    starts, leads elsewhere and what it leads to is judged as any other path. The cache folder
    itself is never one; with no cache folder there are none.
    """
    if not cache_prefix:
        return ()
    cache = os.path.realpath(cache_prefix)
    found: set[str] = set()
    for p in _OWN_FOLDERS:
        # The mirror follows the folder as the import spelt it, and as it resolves.
        for spelt in {os.path.abspath(p), os.path.realpath(p)}:
            found.add(os.path.join(cache, spelt.lstrip(os.sep)))
    return tuple(sorted(found))


#: The compiled caches of the interpreter's own folders, where Python keeps them apart.
CACHE_MIRRORS = _cache_mirrors(sys.pycache_prefix)


def _beneath(real: str, bases: Sequence[str]) -> bool:
    return any(real == base or real.startswith(base + os.sep) for base in bases)


def _second_name(real: str) -> bool:
    """Whether ``real`` is a file with more than one name on disk."""
    try:
        st = os.stat(real)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_nlink > 1


def _has_nul(text: str) -> bool:
    return "\x00" in text


def _ancestor_ids(real: str) -> Iterator[tuple[int, int]]:
    """(device, inode) of the nearest existing directory at or above ``real``, and upwards."""
    current = real
    while not os.path.exists(current) and current != os.path.dirname(current):
        current = os.path.dirname(current)
    while True:
        try:
            st = os.stat(current)
        except OSError:
            return
        yield st.st_dev, st.st_ino
        parent = os.path.dirname(current)
        if parent == current:
            return
        current = parent


def _has_corpus_component(path: str) -> bool:
    return any(part.casefold() == CORPUS_DIR for part in Path(path).parts)


#: How the walk opens each directory below the root: read-only, a directory, and never
#: through a link. A component swapped for a link after the path was judged fails here.
WALK_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC

#: How the walk opens the root itself. A root is taken as the operator gave it and made
#: real at start, so its own name is followed; the descriptor is then held to the
#: (device, inode) the root had at start instead.
ROOT_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC


def _open_root(path: Path) -> int:
    """Open a root's directory. Its own function so a test can act just before it."""
    return os.open(path, ROOT_FLAGS)


def _open_child(parent: int, name: str) -> int:
    """Open the directory ``name`` beneath ``parent``, refusing a link. A test seam as well."""
    return os.open(name, WALK_FLAGS, dir_fd=parent)


def _identity(fd: int) -> tuple[int, int]:
    st = os.fstat(fd)
    return st.st_dev, st.st_ino


@dataclass(frozen=True)
class Root:
    """One allowed root: its real path and the (device, inode) it had at start."""

    path: Path
    ids: tuple[int, int]


@dataclass(frozen=True)
class Allowlist:
    """The roots the server may read beneath, and the paths it never reads.

    ``library`` is the curated library's slot, or ``None``; ``withheld`` holds the folders
    inside it no request may read. ``concepts`` is the slot of the one folder of concept
    alternatives, or ``None``: readable like the library's, and like it never a run root, so
    nothing scans it for runs, no request addresses it by position and no write walks into it.
    """

    roots: tuple[Root, ...]
    refused: tuple[str, ...]
    library: Root | None = None
    withheld: tuple[str, ...] = ()
    concepts: Root | None = None

    @classmethod
    def build(
        cls,
        roots: Sequence[str],
        *,
        held_out: Sequence[str],
        answer_keys: Sequence[str],
        harness: Path | None,
        library: str | None = None,
    ) -> Allowlist:
        """Check the command line's paths and build the allowlist, or refuse to start.

        Held-out paths and answer keys are taken the way the hooks take them:
        explicit and absolute. The harness checkout's ``corpora`` is always refused.
        ``library``, when named, is the curated library's folder, held to its own checks
        (:func:`_library_slot`); its ``reviewers`` folder is withheld.

        Raises:
            StartupRefusedError: no root; a root missing, not a directory, or holding a
                NUL; a refused path not absolute; a root that contains a refused
                path or lies inside one; or a library that fails a check.
        """
        if not roots:
            msg = "name at least one root to read"
            raise StartupRefusedError(msg)
        refused: list[str] = []
        for given in (*held_out, *answer_keys):
            if _has_nul(given) or not os.path.isabs(given):
                msg = "a held-out path or answer key is taken as an explicit absolute path"
                raise StartupRefusedError(msg, path=given)
            refused.append(os.path.normpath(given))
        if harness is not None:
            refused.append(str(harness / CORPUS_DIR))
        built: list[Root] = []
        for given in roots:
            if _has_nul(given):
                msg = "a root holding a NUL byte names no directory"
                raise StartupRefusedError(msg, root=repr(given))
            real = os.path.realpath(os.path.abspath(given))
            if not os.path.isdir(real):
                msg = "a root must be an existing directory"
                raise StartupRefusedError(msg, root=given)
            if _has_corpus_component(real):
                msg = "a root may not lie inside an evaluation corpus"
                raise StartupRefusedError(msg, root=given)
            for path in refused:
                if reaches(real, path) or reaches(path, real):
                    msg = (
                        "a root overlaps a path nothing may read: it contains it or lies inside it"
                    )
                    raise StartupRefusedError(msg, root=given, refused=path)
            st = os.stat(real)
            built.append(Root(path=Path(real), ids=(st.st_dev, st.st_ino)))
        if library is None:
            return cls(roots=tuple(built), refused=tuple(refused))
        slot = _library_slot(library, refused, built)
        return cls(
            roots=tuple(built),
            refused=tuple(refused),
            library=slot,
            withheld=(str(slot.path / REVIEWERS_DIR),),
        )

    def readable(self, path: str) -> bool:
        """Whether a request may open or list ``path``: the guard's rule for every such call.

        The refusals come first and hold everywhere: a path that reaches the held-out tier or
        an answer key, lies in a corpus, or names a credential is refused even beneath the
        interpreter's own files, so the exception below can never be wider than the refusals.
        A relative path is refused: the call that names it may resolve it against a directory
        handle the audit event does not carry, so the working directory would be the wrong
        thing to judge it by. Then the interpreter's and this package's own files are readable
        (a late import, the recorded price sheets), and anything else only if the allowlist
        resolves it (beneath a root, links followed). This holds a handler that forgot to call
        :meth:`resolve` to the same rule at the call itself.
        """
        if _has_nul(path) or not os.path.isabs(path):
            return False
        try:
            real = os.path.realpath(path)
            refused = self._refusal(path, real) is not None
        except OSError:
            # The path changed while it was being judged (a component removed between two
            # steps of resolving it). Judged as refused, never passed on as an error.
            return False
        if refused:
            return False
        if _beneath(real, INTERPRETER_PATHS):
            return True
        if _beneath(real, CACHE_MIRRORS):
            # A compiled cache is written by the interpreter as a file of one name. One with a
            # second name may be another file's, so it is refused as the allowlist refuses one.
            # (The interpreter's own folders are not held to this: an installer may link its
            # packages' files into a shared store, as uv does on Linux.)
            return not _second_name(real)
        try:
            self.resolve(path)
        except PathRefusedError:
            return False
        return True

    def _refusal(self, text: str, real: str) -> str | None:
        """Why ``text`` (really ``real``) may never be read, wherever it lies, or ``None``."""
        for refused in self.refused:
            if reaches(real, refused) or reaches(text, refused):
                return "the path reaches a path nothing may read"
        for withheld in self.withheld:
            if reaches(real, withheld) or reaches(text, withheld):
                return "the path lies in the reviewers' folder, which builders may not read"
        if _has_corpus_component(real) or _has_corpus_component(text):
            return "the path lies inside an evaluation corpus"
        if os.path.basename(real).casefold() in SECRET_NAMES:
            return "the path names a credential or environment file"
        return None

    def resolve(self, path: Path | str) -> Path:
        """The real path of ``path`` if the server may read it; otherwise refuse.

        Resolves first, then checks the allowlist, then the refused set. A path
        that does not exist yet is judged by its nearest existing ancestor and
        returned; whether it is there is the reader's question.

        Raises:
            PathRefusedError: the path holds a NUL byte, is relative, lies outside
                every root, reaches a refused path, names a credential, is a file
                with more than one name on disk, or changed while it was judged.
        """
        text = os.fspath(path)
        if _has_nul(text):
            msg = "a path holding a NUL byte names no file"
            raise PathRefusedError(msg, path=repr(text))
        if not os.path.isabs(text):
            msg = "a relative path is refused: nothing here resolves it against a directory"
            raise PathRefusedError(msg, path=text)
        try:
            return self._judge(text)
        except OSError as exc:
            # Resolving a path whose components are being removed or swapped can raise from
            # inside the standard library's own resolution. That is a judgement that could not
            # finish, so it is a refusal, never a raw error past this boundary.
            msg = "the path changed while it was being judged, so it is refused"
            raise PathRefusedError(msg, path=text, reason=os.strerror(exc.errno or 0)) from None

    def _judge(self, text: str) -> Path:
        """:meth:`resolve`'s checks on an absolute path free of NUL bytes."""
        real = os.path.realpath(text)
        ids = set(_ancestor_ids(real))
        if not any(root.ids in ids for root in self._slots()):
            msg = "the path is outside every root the server was given"
            raise PathRefusedError(msg, path=text)
        refusal = self._refusal(text, real)
        if refusal is not None:
            raise PathRefusedError(refusal, path=text)
        try:
            st = os.stat(real)
        except OSError:
            return Path(real)
        if os.path.isfile(real) and st.st_nlink > 1:
            msg = "the file has more than one name on disk, so its other name may be refused"
            raise PathRefusedError(msg, path=text)
        return Path(real)

    def _slots(self) -> tuple[Root, ...]:
        """Every folder a request may read beneath: the run roots, then the other slots."""
        others = (self.library, self.concepts)
        return (*self.roots, *(slot for slot in others if slot is not None))

    def open_directory(self, path: Path | str) -> int:
        """A descriptor of the directory at ``path``, reached so that no swap can redirect it.

        In order: the path is judged by :meth:`resolve`; the real path it returns must then be
        a directory and not a link (``lstat``), and its (device, inode) is what was approved.
        The walk opens the root the path lies beneath and holds it to the (device, inode) the
        root had at start, then opens each component below it relative to the last, never
        through a link. The directory it reaches must be the one approved. So a component
        swapped for a link after the judgement fails at its own step, the root replaced by
        another directory fails at the root, and the directory itself replaced by another real
        directory fails at the end. The caller owns the descriptor and closes it.

        Raises:
            PathRefusedError: the path is refused by :meth:`resolve`, is not a real directory,
                or the walk does not reach the directory that was approved.
        """
        real = self.resolve(path)
        try:
            st: os.stat_result | None = os.lstat(real)
        except OSError:
            st = None
        if st is None or not stat.S_ISDIR(st.st_mode):
            msg = "the path is not a real directory, so nothing is opened beneath it"
            raise PathRefusedError(msg, path=str(real))
        approved = (st.st_dev, st.st_ino)
        root, below = self._beneath(real)
        fd = _open_root(root.path)
        try:
            if _identity(fd) != root.ids:
                msg = "the root is no longer the directory the server started with"
                raise PathRefusedError(msg, path=str(real), root=str(root.path))
            for name in below:
                try:
                    child = _open_child(fd, name)
                except OSError as exc:
                    msg = "a directory on the way is now a link, or is gone"
                    raise PathRefusedError(
                        msg, path=str(real), component=name, reason=os.strerror(exc.errno or 0)
                    ) from None
                os.close(fd)
                fd = child
            if _identity(fd) != approved:
                msg = "the walk reached a different directory from the one that was approved"
                raise PathRefusedError(msg, path=str(real))
        except BaseException:
            os.close(fd)
            raise
        return fd

    @contextmanager
    def opened_directory(self, path: Path | str) -> Iterator[int]:
        """:meth:`open_directory`, its descriptor closed when the block ends."""
        fd = self.open_directory(path)
        try:
            yield fd
        finally:
            os.close(fd)

    def _beneath(self, real: Path) -> tuple[Root, tuple[str, ...]]:
        """The nearest run root at or above ``real``, by (device, inode), and the names below it.

        Run roots only, never the library: this is the walk a write goes through, and nothing
        is ever written inside the library.

        Raises:
            PathRefusedError: no directory at or above ``real`` is a root any longer.
        """
        parts = real.parts
        for depth in range(len(parts), 0, -1):
            try:
                st = os.stat(Path(*parts[:depth]))
            except OSError:
                continue
            for root in self.roots:
                if root.ids == (st.st_dev, st.st_ino):
                    return root, tuple(parts[depth:])
        msg = "the path is outside every root the server was given"
        raise PathRefusedError(msg, path=str(real))


def _library_slot(given: str, refused: Sequence[str], roots: Sequence[Root]) -> Root:
    """The library's slot, after its start checks, or refuse to start.

    The library is the checkout's curated folder. It lies beside folders the server must never
    read, so it is held to more than a run root is: it must be a real folder named like a
    checkout's own, outside any corpus, overlapping no refused path, and overlapping no run
    root either way, so that every file is reached through exactly one slot.

    Raises:
        StartupRefusedError: the library holds a NUL, is not an existing directory, lies in a
            corpus, is not named ``knowledge``, or overlaps a refused path or a run root.
    """
    if _has_nul(given):
        msg = "a library holding a NUL byte names no directory"
        raise StartupRefusedError(msg, library=repr(given))
    real = os.path.realpath(os.path.abspath(given))
    if not os.path.isdir(real):
        msg = "the library must be an existing directory"
        raise StartupRefusedError(msg, library=given)
    if _has_corpus_component(real):
        msg = "the library may not lie inside an evaluation corpus"
        raise StartupRefusedError(msg, library=given)
    if os.path.basename(real) != LIBRARY_NAME:
        msg = f"the library is a folder named {LIBRARY_NAME}, as a checkout's own is"
        raise StartupRefusedError(msg, library=given)
    for path in refused:
        if reaches(real, path) or reaches(path, real):
            msg = "the library overlaps a path nothing may read: it contains it or lies inside it"
            raise StartupRefusedError(msg, library=given, refused=path)
    for root in roots:
        if reaches(real, str(root.path)) or reaches(str(root.path), real):
            msg = (
                "the library overlaps a run root: it contains it or lies inside it, so a file "
                "would be reached through two slots"
            )
            raise StartupRefusedError(msg, library=given, root=str(root.path))
    st = os.stat(real)
    return Root(path=Path(real), ids=(st.st_dev, st.st_ino))
