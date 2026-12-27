"""Which brief a set may be made for: never one that belongs to a tier store or a held-out set.

A set's folder holds no run configuration, so the exposure register, which finds a run by that
record and marks the tier version its brief came from, never finds a set. A brief of a tier
would therefore be shown to a model with nothing recording that it was. So such a brief is
refused before a byte of it is read, by its path and by what its ancestors hold on disk, as
spelt and as resolved:

- it reaches a root the parameters name as held out or withheld whole, by the test the file-tool
  hook and the operator UI refuse by (:func:`physgate.hooks.paths.reaches`, ARCH-141);
- a part of it is named as an evaluation corpus is, as the operator UI refuses one;
- a part of it is named as only a tier store names its folders: a version (a sha256 in
  lowercase hex), a version being written, a protected tier, the root a store withholds from
  every run, or a record of a session's work out of a role's root;
- it lies in a role's root of a tier store, by the store's own rule (:func:`in_a_role_root`): a
  part named as a role whose next part is one only a role's root holds, or whose directory lists
  one on disk. That is every version's tiers, the withheld root with its pool, its sessions'
  streams and a round's protected trials, and the work root, where a blind check works on its
  copy of the held-out tasks and a baseline trial's session has its place;
- a part named as a role is followed by a part named as a role's work root is, whatever the
  disk holds: a work root is made with its role's root, so one met alone is taken for one;
- an ancestor of it holds a file the exposure register reads as a record: the brief lies
  inside a run's folder, a raw trial's or a decomposition's;
- its own folder holds such a folder, so it lies where runs are made.

The rules by name refuse too much on purpose: a brief that merely lies under a folder so named
is refused, and is copied elsewhere to be used. Nothing of the tier store is imported: its
names, its roles and its rule are restated here and held equal to its own by tests, and the
rule is compared with the store's answer path by path.

**Where it cannot tell, it refuses.** A directory named as a role that cannot be listed is taken
for a role's root. An ancestor that cannot be asked for a record, the brief's folder when it
cannot be listed, and a folder beside the brief that cannot be looked into, each refuse the
brief: a brief is put in a folder of its own that this user can read.

**What it still cannot see**, each of them a brief whose path and ancestors say nothing:

- a tier's task copied out of its store to a place none of the rules above names. The store
  itself says a session's work may lie out of its role's root while a record of work stands in
  it; that work's own place has no name known here;
- a role's root whose folder is not named as a role, or a store laid out another way;
- a run root that holds no run yet, and one whose runs lie only in folders the brief is not in
  or beside: the list of a role's run roots is kept in its store, which nothing here reads;
- a file with a second name on disk (a hard link), which is judged by the name it is given.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path

from physgate.hooks.paths import reaches
from physgate.orchestrator.decompose import REGISTER_RECORDS
from physgate.ui.paths import CORPUS_DIR

#: How a tier store names a version's folder: a sha256 in lowercase hex.
VERSION_NAME = re.compile(r"^[0-9a-f]{64}$")
#: The folders only a tier store has: its two protected tiers, and the root it withholds from
#: every run (its pool and its sessions' streams). Compared in any case, with ``-`` read as ``_``.
STORE_NAMES = frozenset({"validation", "held_out", "withheld"})
#: The root a store withholds from every run, as a role's root names it.
WITHHELD = "withheld"
#: How a store names a version it is still writing, and a record of work out of a role's root.
TEMPORARY = ".version-"
WORKING_SUFFIX = ".working"
#: The same start of a name, as the parts compared with a hyphen read as an underscore show it.
TEMPORARY_PREFIX = TEMPORARY.replace("-", "_")
#: The roles a tier store keeps a root for, each named by its folder.
ROLES = ("control", "firmware", "whole_run")
#: A role's work root, made with the role's root: the blind check's and the baseline trials'.
WORK = "work"


def _parts(path: str) -> list[str]:
    return [part.casefold().replace("-", "_") for part in Path(path).parts]


def _named_refusal(path: str) -> str | None:
    for part in _parts(path):
        if part == CORPUS_DIR:
            return "the brief lies inside an evaluation corpus"
        if part in STORE_NAMES or VERSION_NAME.fullmatch(part) is not None:
            return "the brief lies in a folder named as a tier store's or a held-out set's is"
        if part.startswith(TEMPORARY_PREFIX) or part.endswith(WORKING_SUFFIX):
            return "the brief lies in a folder named as a tier store's work in progress is"
    return None


def _is_a_role(name: str) -> bool:
    return name.casefold() in ROLES


def _of_a_role_root(name: str) -> bool:
    """Whether an entry called ``name`` lies only in a role's root: by its name alone."""
    folded = name.casefold()
    return (
        VERSION_NAME.fullmatch(folded) is not None
        or folded == WITHHELD
        or folded.startswith(TEMPORARY)
        or folded.endswith(WORKING_SUFFIX)
    )


def _holds_a_role_root_s(path: Path) -> bool:
    """Whether the directory ``path`` holds what only a role's root holds, by names on disk.

    A directory that cannot be listed is taken to hold it: what it holds cannot be ruled out.
    """
    if not os.path.isdir(path):
        return False
    try:
        return any(_of_a_role_root(name) for name in os.listdir(path))
    except OSError:
        return True


def in_a_role_root(path: str) -> bool:
    """Whether ``path`` lies in a tier store's role root, is one, or is a store: the store's rule.

    Restated from the tier store, which nothing here imports, and held to the store's own answer
    by a test over paths and what the disk holds. ``path`` lies in a role's root when a part of
    it is named as a role, in any case, and the part after it is one only a role's root holds,
    or that part's directory lists one. It is a store when a directory in it, named as a role,
    lists one. A directory that cannot be listed counts as holding one.
    """
    parts = Path(path).parts
    for at in range(len(parts) - 1, 0, -1):
        if not _is_a_role(parts[at]):
            continue
        below = parts[at + 1] if at + 1 < len(parts) else None
        if below is not None and _of_a_role_root(below):
            return True
        if _holds_a_role_root_s(Path(*parts[: at + 1])):
            return True
    if not os.path.isdir(path):
        return False
    try:
        names = os.listdir(path)
    except OSError:
        return True
    return any(_is_a_role(name) and _holds_a_role_root_s(Path(path) / name) for name in names)


def _in_a_role_s_work(path: str) -> bool:
    """Whether a part of ``path`` named as a role is followed by one named as its work root."""
    parts = Path(path).parts
    return any(
        _is_a_role(role) and below.casefold() == WORK
        for role, below in zip(parts[1:], parts[2:], strict=False)
    )


def _has(folder: Path, name: str) -> bool | None:
    """Whether ``folder`` holds an entry called ``name``; ``None`` where that cannot be told."""
    try:
        os.lstat(folder / name)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return None
    return True


def _holds_a_record(folder: Path) -> bool | None:
    """Whether ``folder`` holds a record the exposure register reads; ``None`` if untold."""
    told = True
    for name in sorted(REGISTER_RECORDS):
        held = _has(folder, name)
        if held:
            return True
        told = told and held is not None
    return False if told else None


def in_a_run(path: str) -> bool | None:
    """Whether an ancestor of ``path`` holds a record the exposure register reads.

    Such an ancestor is a run's folder, a raw trial's or a decomposition's. ``None`` where an
    ancestor cannot be asked and none that can holds one: no answer, and a caller refuses on it.
    """
    told = True
    for ancestor in Path(path).parents:
        held = _holds_a_record(ancestor)
        if held:
            return True
        told = told and held is not None
    return False if told else None


def holds_a_run(folder: str) -> bool | None:
    """Whether a folder directly in ``folder`` holds a record the exposure register reads.

    A folder that does is one runs are made in. No link is followed. ``None`` where ``folder``
    cannot be listed or a folder in it cannot be looked into; one that is not there holds none.
    """
    try:
        with os.scandir(folder) as entries:
            inside = [entry.path for entry in entries if entry.is_dir(follow_symlinks=False)]
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return None
    told = True
    for one in sorted(inside):
        held = _holds_a_record(Path(one))
        if held:
            return True
        told = told and held is not None
    return False if told else None


def _not_looked_into(folder: str) -> str:
    """The first folder directly in ``folder`` that cannot be looked into, or ``folder`` itself."""
    try:
        with os.scandir(folder) as entries:
            inside = sorted(one.path for one in entries if one.is_dir(follow_symlinks=False))
    except OSError:
        return folder
    return next((one for one in inside if _holds_a_record(Path(one)) is None), folder)


def run_refusal(path: str, what: str, *, name_it: bool = False) -> str | None:
    """Why ``path`` lies in or beside a run, as far as the disk tells; ``what`` names it.

    With ``name_it`` a folder that cannot be looked into is named by its path: for a refusal a
    person reads at the terminal, and not for one that is kept in a record.
    """
    inside = in_a_run(path)
    if inside:
        return f"{what} lies inside a run's, a raw trial's or a decomposition's folder"
    if inside is None:
        return (
            f"{what} lies in a folder that cannot be asked whether it is a run's, so that "
            "cannot be ruled out"
        )
    beside = holds_a_run(os.path.dirname(path))
    if beside:
        return f"{what} lies in a folder that runs are made in: a folder beside it is a run's"
    if beside is None:
        named = f" ({_not_looked_into(os.path.dirname(path))})" if name_it else ""
        return (
            f"{what} lies in a folder that cannot be listed, or beside one that cannot be "
            f"looked into{named}, so a run beside it cannot be ruled out: give it a folder of "
            "its own"
        )
    return None


def brief_refusal(brief: Path, roots: Sequence[str]) -> str | None:
    """Why a set may not be made for the brief at ``brief``, or ``None``; nothing of it is read.

    ``roots`` are the roots the parameters name as held out and as withheld whole. The path is
    judged as given (made absolute) and as it resolves, links followed, so a link into a tier
    is the tier, and a link that lies in a tier is the tier's too.
    """
    spelt = os.path.abspath(brief)
    real = os.path.realpath(spelt)
    for path in (spelt, real):
        for root in roots:
            if reaches(path, root):
                return "the brief reaches a root the parameters name as held out or withheld"
        named = _named_refusal(path)
        if named is not None:
            return named
        if in_a_role_root(path) or _in_a_role_s_work(path):
            return (
                "the brief lies in a tier store's role root: beneath a folder named as a role "
                "that holds, or is followed by, what only a role's root holds"
            )
        beside = run_refusal(path, "the brief")
        if beside is not None:
            return beside
    return None
