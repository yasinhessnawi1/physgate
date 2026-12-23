"""The committed files of a run's branch, read from git by commit, never from a working folder.

A file is read as the bytes its commit holds, once, and named by its digest from then on. A link
is not a file here, and a file over :data:`MAX_FILE_BYTES` is refused rather than read in part.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from pathlib import Path

from physgate.build.guide.writer.facts import Line, Place
from physgate.orchestrator.exceptions import GitError
from physgate.orchestrator.git import git, git_blob

MAX_FILE_BYTES = 8 * 1024 * 1024
_COMMIT = re.compile(r"[0-9a-f]{40}")
#: One entry of ``git ls-tree -r -l -z``: mode, type, object, size, then the path.
_ENTRY = re.compile(r"(100644|100755) blob ([0-9a-f]{40,64}) +([0-9]+)\t(.+)", re.DOTALL)


class WorkError(ValueError):
    """The run's committed work, or one file of it, cannot be read: why, in words."""


class WorkGoneError(OSError):
    """git, which listed a file, cannot read it now: the computer's fault, and no gap of the run.

    Not a :class:`WorkError`, so nothing that takes a file for absent goes on without it: a guide
    would then be written, and said to be whole, from the files that happened to be readable.
    """


class Work:
    """The files of one commit: their names, and the bytes of each when they are asked for."""

    def __init__(self, commit: str, sizes: Mapping[str, int], read: Callable[[str], bytes]) -> None:
        """The files ``sizes`` names at ``commit``, each read by ``read``."""
        self.commit = commit
        self.names = tuple(sorted(sizes))
        self._sizes = dict(sizes)
        self._read = read
        self._held: dict[str, bytes] = {}
        #: What a reader worked out from all the files, by its own name, so that it does so once.
        self.worked_out: dict[str, object] = {}

    def read(self, name: str) -> bytes:
        """The bytes of the file ``name``.

        Raises:
            WorkError: the commit has no such file, or it is too large.
            WorkGoneError: git cannot read a file it listed.
        """
        if name in self._held:
            return self._held[name]
        if name not in self._sizes:
            msg = f"the run's work has no file {name}"
            raise WorkError(msg)
        if self._sizes[name] > MAX_FILE_BYTES:
            msg = f"the file {name} is over {MAX_FILE_BYTES} bytes"
            raise WorkError(msg)
        self._held[name] = data = self._read(name)
        return data

    def place(self, name: str, line: int | None = None) -> Place:
        """Where a fact was read: the file ``name``, its digest, and the line where it has one."""
        return Place(
            file=name,
            line=None if line is None else Line(value=line, unit="line"),
            sha256=hashlib.sha256(self.read(name)).hexdigest(),
        )

    def places(self, name: str) -> tuple[Place, ...]:
        """Where ``name`` is, for a gap about it: none for a file too large to take a digest of."""
        try:
            return (self.place(name),)
        except WorkError:
            return ()


def committed(repo: Path, commit: str) -> Work:
    """The files of ``commit`` in the repository at ``repo``.

    Raises:
        WorkError: ``commit`` is no full commit id, or git cannot read it there.
    """
    if _COMMIT.fullmatch(commit) is None:
        msg = "a run's work is named by the full id of its commit"
        raise WorkError(msg)
    try:
        listed = git(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", commit, objects_only=True)
    except (GitError, OSError, UnicodeDecodeError) as exc:
        msg = "git cannot read the run's commit"
        raise WorkError(msg) from exc
    sizes: dict[str, int] = {}
    for entry in listed.split("\0"):
        found = _ENTRY.fullmatch(entry)
        if found is not None:
            sizes[found[4]] = int(found[3])

    def read(name: str) -> bytes:
        try:
            return git_blob(repo, f"{commit}:{name}")
        except (GitError, OSError) as exc:
            msg = f"git cannot read the file {name} of the run's commit"
            raise WorkGoneError(msg) from exc

    return Work(commit, sizes, read)


def held(commit: str, files: Mapping[str, bytes]) -> Work:
    """The same over files already in memory."""
    return Work(commit, {name: len(data) for name, data in files.items()}, files.__getitem__)


class Sources:
    """The run's text files, by line."""

    def __init__(self, work: Work) -> None:
        """Read the files of ``work`` when they are asked for."""
        self.work = work
        self._lines: dict[str, list[str]] = {}

    def lines(self, name: str) -> list[str]:
        """The lines of a text file of the run; none where it is no such file."""
        if name not in self._lines:
            try:
                self._lines[name] = self.work.read(name).decode("utf-8").splitlines()
            except (WorkError, UnicodeDecodeError):
                self._lines[name] = []
        return self._lines[name]
