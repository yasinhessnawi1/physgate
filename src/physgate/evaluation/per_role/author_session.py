"""The own tasks' authoring session, and the blind check of the held-out tier, end to end.

Both work on a tier-set store (:mod:`.tiers.store`): the role's root in it, ``<store>/<role>``,
holds every version of the role's tiers and, under its withheld root (``withheld/``), the
round's pool and the sessions' streams; every session started on it withholds the role's root,
and every run that names a tier of it withholds the withheld root.

**Authoring.** A session, on a model that is not the implementers', is given the author
brief and nothing else, and works in a fresh directory outside every held-out root (the
``baseline`` profile it runs under refuses those roots). Before it starts, the store is
looked at for what only a split in progress holds: another role's pool, a spent pool, or a
version still being written holds tasks that become held-out ones with no canary yet, and
nothing starts while one is there. The role's root is surveyed as the session's tripwire will
survey it: a link or an unreadable file anywhere under it would have the session refused
every tool call, so the runner refuses first, at no cost. It refuses too unless the session
looks for every canary that the lists the harness wrote under every role's root in the store
name, at any depth, since it withholds them all (:func:`.tiers.canaries.store_canaries`),
and a list that cannot be taken whole, a directory that cannot be listed, or a tier that holds
tasks but no list, is never read as naming none.
While it runs, a checkpoint on the budget watch holds each task to its references as soon as
it is written (on a copy, never in the worktree), and stops the session when no task holds
after a quarter of the cap, or when more than a task's worth of tokens has gone by since the
last task came to hold. When it ends, the runner closes the checkpoint, so a call of it that
outlived the session changes nothing; a session its watch could not hold to its cap
(``WATCH_FAILURES``), or whose stream showed a held-out canary however it ended (or cannot
say, where the root names canaries), is refused, and only step 5 runs. So is a session under
whose root the canaries grew while it ran, or a list can no longer be taken whole or has gone:
it was not looking for what came, so its record cannot say it saw none of it. Otherwise the
runner:

1. copies each task it left into a staging directory beside its work, refusing a task
   that holds a link, a special file, a canary list's name, more than a task's worth of
   entries or depth, or whose copy fails;
2. holds every staged task to the split's own entry check, its references and its brief
   (:func:`.validate.sound`), and never prints one: what leaves is counts and digests;
3. moves every task that holds into the role's pool (a task whose id, however spelt, is
   already there is refused), so nothing a session wrote well is lost to a short session;
   there is no self-check inside the session in round 1;
4. once the pool holds the three tiers' worth, draws that many by the seed and writes them as
   a new version, split by the same seed (:func:`.tiers.store.write_version`): written whole
   under a temporary name and renamed last, with its manifest and the round's provenance
   record; the pool is then removed, with the tasks the draw did not take. Otherwise it says
   how many are pooled, and a further session adds to them;
5. copies the session's stream and record under the withheld root, since they hold every
   task the session wrote, as regular files only (the session's own links, such as its
   interpreter's, would trip the next session's tripwire), notes the session in the pool for
   the provenance record, and removes the work.

**The blind check.** A second session, on a model that is not the implementers' either,
reads a version's held-out tasks from a file placed in its own work directory (never its
prompt, which any process of the same user can list), keyed by the digest of each id, without
their references or canaries. It answers three questions per task with true or false and
nothing else. Its answer is read strictly: anything but those booleans for exactly those
keys is no answer. It is held to the store and the canaries as the author is: it runs only
looking for every canary under the role's root, and a check whose stream showed one (or
cannot say it did not), or under whose root they grew while it ran, gives no answer. Its
stream is kept under the withheld root as well. What leaves is counts and the digests of the
tasks with a ``false``, and the same, with the checking model and its pins, as the version's
check record beside it (:mod:`.tiers.checks`): written once, so a version is checked once.

Both are tested against the scripted endpoint; a real session is started by a person.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import os
import random
import shutil
import stat
import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from physgate.evaluation.per_role.arms.raw import WATCH_FAILURES, RawSetup, run_session
from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.per_role.firmware.sandbox import open_directory
from physgate.evaluation.per_role.validate import refusal_reasons, sound, validate
from physgate.evaluation.tiers.authoring import (
    PER_TIER,
    TIERS,
    AuthoringError,
    author_brief,
    require_author_model,
)
from physgate.evaluation.tiers.canaries import names_a_list, store_canaries
from physgate.evaluation.tiers.check_tasks import (
    MAX_ANSWERS_BYTES,
    QUESTIONS,
    Answer,
    answers_of,
    bundle,
)
from physgate.evaluation.tiers.checks import (
    CheckError,
    CheckRecord,
    make_check,
    read_check,
    stream_digest,
    write_check,
)
from physgate.evaluation.tiers.exposure import require_logs
from physgate.evaluation.tiers.manifest import VERSION_NAME, TierSet, read_version
from physgate.evaluation.tiers.store import (
    AUTHOR_EVIDENCE,
    CHECK_EVIDENCE,
    WORKING,
    WorkRootHeld,
    WorkRootUnlockable,
    author_evidence,
    check_evidence,
    check_root_refusal,
    holding_work_root,
    leftover_refusal,
    make_role_root,
    pool_dir,
    protected_tier_refusal,
    role_root,
    running_session,
    spelling_refusal,
    version_dir,
    withheld_refusal,
    withheld_root,
    work_root,
    write_version,
)
from physgate.evaluation.tiers.task import Role, canonical_json, fold_id
from physgate.hooks.withheld import survey

_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_NEW = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW

#: The most entries (files and directories) and bytes one staged task may hold: a task, a
#: good reference and a few bad ones, each a small JSON file.
MOST_FILES_PER_TASK = 64
MOST_BYTES_PER_TASK = 2 * 1024 * 1024
#: The deepest a directory in a task lies below it: ``references/<reference>/`` and an
#: answer's own few levels. Nothing deeper is opened.
MOST_DEPTH_PER_TASK = 8

#: The most tokens one authoring session may be capped at, every class counted. Tasks are
#: pooled as they are written, so a session is short and a further one adds to it; the
#: one session that ran unbounded spent 80 M tokens on a loop that wrote nothing.
MOST_CAP = 8_000_000
#: The share of the cap a session may spend before its first task must hold.
FIRST_TASK_SHARE = 4


@dataclass(frozen=True)
class AuthoringPlan:
    """Where one authoring session works, and the tier-set store its version goes into."""

    role: Role
    implementer_model: str
    #: A directory that does not exist yet, outside every held-out root.
    work: Path
    #: The tier-set store. The role's root in it (:attr:`root`) holds the pool, the sessions'
    #: streams and every version, and the session withholds it.
    store: Path
    seed: int
    #: The session's token cap, at most :data:`MOST_CAP`.
    cap: int
    #: How many tasks the session is asked for; the pool decides when the tiers are cut.
    count: int = len(TIERS) * PER_TIER
    #: The most tokens the session may spend between one task coming to hold and the next
    #: (and before the first, within the first quarter of the cap); an eighth of the cap
    #: when not given.
    per_task_cap: int | None = None
    #: What every id the session writes begins with, so two sessions' ids do not collide
    #: in the pool; the author is told it and nothing else about other sessions.
    id_prefix: str = ""

    @property
    def task_cap(self) -> int:
        """The per-task cap in force."""
        return self.cap // 8 if self.per_task_cap is None else self.per_task_cap

    @property
    def root(self) -> Path:
        """The role's protected root in the store."""
        return role_root(self.store, self.role)


def _inside(path: Path, root: Path) -> bool:
    one, other = path.resolve(), root.resolve()
    return one == other or one.is_relative_to(other) or other.is_relative_to(one)


def _withheld(path: Path, roots: Sequence[Path]) -> bool:
    """Whether ``path`` is one of ``roots`` or inside one."""
    return any(path.resolve().is_relative_to(r.resolve()) for r in roots)


def _require_apart(plan: AuthoringPlan, setup: RawSetup) -> None:
    roots = [Path(r) for r in (*setup.held_out, *setup.withheld_reads)]
    # The whole store: its own role's root, where the tiers are cut, and every other role's,
    # whose streams and tiers are no business of this role's author.
    if not _withheld(plan.store, [Path(r) for r in setup.held_out]):
        msg = "the session does not withhold the tier-set store, every role's root in it"
        raise AuthoringError(msg, refused_because="store_not_withheld", store=str(plan.store))
    if any(_inside(plan.work, r) for r in roots):
        msg = "the work is inside a held-out root, or holds one"
        raise AuthoringError(msg, path=str(plan.work))
    for name, path in (("work", plan.work), ("tier-set store", plan.store)):
        if path.resolve() != path.absolute():
            msg = f"the {name} is reached through a link; give its resolved path"
            raise AuthoringError(msg, path=str(path))
    if plan.work.exists():
        msg = "the work directory is made new for each session"
        raise AuthoringError(msg, work=str(plan.work))
    if plan.count < 1:
        msg = "a session is asked for at least one task"
        raise AuthoringError(msg, count=str(plan.count))
    if not 0 < plan.cap <= MOST_CAP:
        msg = f"an authoring session's cap is at most {MOST_CAP} tokens; tasks are pooled"
        raise AuthoringError(msg, cap=str(plan.cap))
    if not 0 < plan.task_cap <= plan.cap:
        msg = "the per-task cap is positive and no more than the session's cap"
        raise AuthoringError(msg, per_task_cap=str(plan.task_cap))


def _require_no_work_left(root: Path) -> None:
    """Refuse while an earlier author's or check's work may still lie outside ``root``.

    Each records, inside the protected root, that its work is out before its session starts,
    and clears the record only once that work is kept inside the root and removed
    (:func:`_working`). A record still there means a runner stopped before that, so the work
    it names (tasks before they are pooled, or the check's copy of the held-out tasks, with no
    canary) may be where any session can read it. It is never guessed away: a person looks at
    the work it names, removes what is left, and removes the record.

    Raises:
        AuthoringError: ``work_left``, naming the record and the work.
    """
    if not root.is_dir():
        return
    for record in sorted(root.iterdir()):
        if not record.name.endswith(WORKING):
            continue
        try:
            work = str(json.loads(record.read_text())["work"])
        except (OSError, ValueError, KeyError, TypeError):
            work = "(the record cannot be read)"
        msg = (
            f"{record} says a session's work was left outside the protected root at {work}; "
            "look at it, remove what is left there and then the record, before anything runs"
        )
        raise AuthoringError(msg, refused_because="work_left", work=work, record=str(record))


def _require_nothing_left(store: Path, continuing: Path | None = None) -> None:
    """Refuse while the store holds what only a split in progress holds, or work left.

    A pool, a version still being written, or a record of a session's work out of a role's
    root holds or points at tasks that are or become held-out and validation ones, with no
    canary: the next session to start must not be one that could read them
    (:func:`.tiers.store.leftovers`). ``continuing`` is the one pool an author may add to, its
    own role's, which its session withholds; no other session is given one.

    Raises:
        AuthoringError: ``pool_left``, ``temporary_version_left``, ``work_left`` or
            ``store_unreadable``.
    """
    # An entry out of place in a role's root is withheld from the session with the rest of
    # the store; it refuses a run, which withholds only the known places.
    refusal = leftover_refusal(store, continuing=continuing, out_of_place=False)
    if refusal is not None:
        raise AuthoringError(refusal[1], refused_because=refusal[0], store=str(store))


def _require_withheld_as_a_run(store: Path, role: Role, setup: RawSetup) -> None:
    """Refuse a check whose session does not withhold what a run on the role's root must.

    The role's withheld root and the validation and held-out tiers of every version under the
    role's root, each spelt as on disk (:func:`.tiers.store.withheld_refusal`,
    :func:`.tiers.store.protected_tier_refusal`, :func:`.tiers.store.spelling_refusal`).

    Raises:
        AuthoringError: ``held_out_not_spelt_as_on_disk``, ``withheld_root_not_named``,
            ``protected_tier_not_named`` or ``store_unreadable``.
    """
    also = [(store, role)]
    for judge in (spelling_refusal, withheld_refusal, protected_tier_refusal):
        refusal = judge(setup.held_out, also=also)
        if refusal is not None:
            raise AuthoringError(refusal[1], refused_because=refusal[0], store=str(store))


def _working(root: Path, name: str, work: Path) -> Path:
    """Record inside ``root`` that ``work`` is out of it; the record, to clear once secured."""
    make_role_root(root)
    record = root / f"{name}{WORKING}"
    fd = os.open(record, _NEW, 0o600)
    try:
        os.write(fd, (json.dumps({"work": str(work)}) + "\n").encode())
    finally:
        os.close(fd)
    return record


def _require_clear(root: Path) -> None:
    """Refuse before any session if the protected root would trip the session's tripwire.

    The session withholds the root, and its tripwire refuses every tool call while any
    file under the root has a second name, is not a regular file, or cannot be checked
    (:func:`physgate.hooks.withheld.survey`). A session refused every call writes nothing
    and spends its whole cap finding that out, so the same survey runs here first.

    Raises:
        AuthoringError: the survey found a problem; it is named, so it can be removed.
    """
    _, problems = survey([str(root)])
    if problems:
        msg = (
            "the protected root would have the session refused every tool call; "
            "remove these first: " + "; ".join(problems)
        )
        raise AuthoringError(
            msg,
            refused_because="root_would_trip_the_session",
            root=str(root),
            problems=" | ".join(problems),
        )


def _require_looking(canaries: Sequence[str], setup: RawSetup) -> None:
    """Refuse a session that would not look for every one of ``canaries``.

    Raises:
        AuthoringError: ``canaries_missing``, with how many.
    """
    missing = set(canaries) - set(setup.held_out_canaries)
    if missing:
        msg = (
            f"the session would not look for {len(missing)} of the canaries the protected "
            "roots it withholds name, so its record could not say whether it saw a held-out task"
        )
        raise AuthoringError(msg, refused_because="canaries_missing", missing=str(len(missing)))


def _require_unseen(record: dict[str, Any], canaries: Sequence[str], taken: str) -> None:
    """Refuse what a session left, unless its record says it saw no canary of its root's.

    The record must say no held-out canary showed in the stream; it may say it cannot tell
    only where there was none to look for. ``taken`` says what is then not taken from it.

    Raises:
        AuthoringError: ``held_out_seen``.
    """
    seen = record.get("held_out_seen", "unrecorded")
    if seen is not False and not (seen is None and not canaries):
        msg = f"the session's stream showed a held-out canary (held_out_seen); {taken}"
        raise AuthoringError(msg, end=str(record.get("end")), refused_because="held_out_seen")


def _require_none_came(store: Path, canaries: Sequence[str], taken: str) -> None:
    """Refuse what a session left if the store's canaries changed while it ran.

    Every role's root in the store is walked again, as the session withholds them all: a list
    that came while the session ran names canaries it was not looking for, so its record says
    nothing of them, and a list that can no longer be taken whole, or has gone, refuses as it
    does before the session.

    Raises:
        AuthoringError: ``canaries_missing``, or a list's own reason.
    """
    grown = set(store_canaries(store)) - set(canaries)
    if grown:
        msg = (
            f"the protected root came to name {len(grown)} canaries while the session ran "
            f"that it was not looking for; {taken}"
        )
        raise AuthoringError(msg, refused_because="canaries_missing", missing=str(len(grown)))


class _NotPlainError(Exception):
    """A staged task holds what no task may: not a plain, singly named entry, or a list's name."""


def _classify(name: str, dir_fd: int) -> os.stat_result:
    """What ``name`` is, under ``dir_fd``, without following it: the listing's view only.

    Only the type decides how the entry is opened; whatever it is opened as is checked
    again on the descriptor, since the entry can be replaced between here and the open.
    """
    return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)


def _new_file(name: str, dir_fd: int) -> int:
    """A file made new as ``name`` under ``dir_fd``: never one already there, never a link."""
    return os.open(name, _NEW, 0o600, dir_fd=dir_fd)


def _copy_into(source_fd: int, target_fd: int, budget: list[int]) -> None:
    """Copy the task directory ``source_fd`` into the empty directory ``target_fd``, by content.

    ``budget`` is the entries (files and directories) and bytes the task may still hold, and
    no directory deeper than :data:`MOST_DEPTH_PER_TASK` below the task is opened. The session
    may be writing the task while it is copied: an entry it removed between the listing and
    the look at it is no longer part of the task, and is left out of the copy, as a task is
    from the listing.

    Raises:
        _NotPlainError: an entry is a link of either kind, a special file, past the budget or
            the depth, or named as a canary list, which must not reach the pool or a tier.
    """
    _copy_level(source_fd, target_fd, budget, 1)


def _copy_level(source_fd: int, target_fd: int, budget: list[int], depth: int) -> None:
    """:func:`_copy_into` for the entries ``depth`` levels below the task."""
    for name in sorted(os.listdir(source_fd)):
        if names_a_list(name):
            raise _NotPlainError(name)
        try:
            kind = _classify(name, source_fd).st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(kind):
            # Counted, and judged for its depth, before it is opened.
            budget[0] -= 1
            if budget[0] < 0 or depth > MOST_DEPTH_PER_TASK:
                raise _NotPlainError(name)
            try:
                child = open_directory(name, source_fd)
            except OSError as exc:
                raise _NotPlainError(name) from exc
            try:
                os.mkdir(name, 0o700, dir_fd=target_fd)
                made = open_directory(name, target_fd)
                try:
                    _copy_level(child, made, budget, depth + 1)
                finally:
                    os.close(made)
            finally:
                os.close(child)
            continue
        if not stat.S_ISREG(kind):
            raise _NotPlainError(name)
        try:
            fd = os.open(name, _READ, dir_fd=source_fd)
        except OSError as exc:  # replaced by a link or a FIFO since it was listed
            raise _NotPlainError(name) from exc
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise _NotPlainError(name)
            budget[0] -= 1
            budget[1] -= info.st_size
            if budget[0] < 0 or budget[1] < 0:
                raise _NotPlainError(name)
            with os.fdopen(os.dup(fd), "rb") as handle:
                data = handle.read(MOST_BYTES_PER_TASK + 1)
        finally:
            os.close(fd)
        try:
            out = _new_file(name, target_fd)
        except OSError as exc:  # something stands where the copy goes
            raise _NotPlainError(name) from exc
        try:
            os.write(out, data)
        finally:
            os.close(out)


def _stage_one(name: str, source: int, target: int) -> bool:
    """Copy the task directory ``name`` under ``source`` into ``target``; whether it was taken.

    A task holding a symbolic or a hard link, a special file, a canary list's name or more
    than a task's worth or depth, or named as a list itself, is refused, and what was copied
    of it removed. So is a task whose copy fails on the way (the disk, a recursion): a
    failure while one task is copied refuses that task, and never ends staging (or, in the
    checkpoint, the watch). A task's id is its directory's name, or the task does not hold.

    Raises:
        OSError: what was copied of a refused task cannot be removed, so the staging
            directory cannot be trusted to hold whole tasks only.
    """
    if names_a_list(name):
        return False
    try:
        task = open_directory(name, source)
    except OSError:
        return False
    try:
        os.mkdir(name, 0o700, dir_fd=target)
        made = open_directory(name, target)
        try:
            _copy_into(task, made, [MOST_FILES_PER_TASK, MOST_BYTES_PER_TASK])
        except (_NotPlainError, OSError, RecursionError):
            shutil.rmtree(name, dir_fd=target)
            return False
        finally:
            os.close(made)
    finally:
        os.close(task)
    return True


def _task_names(source: int) -> list[str]:
    """The top-level directories under ``source``, those whose names begin with a dot aside.

    The session writes the directory while it is listed, by the checkpoint as it runs: an
    entry removed between the listing and the look at it is no longer a task, and is left
    out rather than ending the listing (and with it the checkpoint and the watch).
    """
    names = []
    for name in sorted(os.listdir(source)):
        if name.startswith("."):
            continue
        try:
            kind = _classify(name, source).st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(kind):
            names.append(name)
    return names


def stage(worktree: Path, staging: Path, only: Sequence[str] | None = None) -> int:
    """Copy each task directory the session left into ``staging``; how many were refused.

    Everything is reached through descriptors, never by a path checked and then opened:
    the worktree and each directory in it are opened without following a link and checked
    on the descriptor (:func:`.firmware.sandbox.open_directory`); each file is opened the
    same way and checked on its descriptor to be a regular file with one name; each copy
    is a file made new under the staging directory's descriptor. Only top-level
    directories are looked at, those whose names begin with a dot aside, and only those
    named in ``only`` when it is given. A task holding a symbolic or a hard link, a special
    file, a canary list's name or more than a task's worth is refused, and what was copied
    of it removed.

    Raises:
        OSError: the staging directory cannot be made new (something stands there).
    """
    staging.mkdir(mode=0o700)
    target = open_directory(str(staging))
    source = open_directory(str(worktree))
    refused = 0
    try:
        for name in _task_names(source):
            if only is not None and name not in only:
                continue
            if not _stage_one(name, source, target):
                refused += 1
    finally:
        os.close(source)
        os.close(target)
    return refused


# ------------------------------------------------------------------ the checkpoint

#: A task directory's files as last seen: each file's path, size and modification time.
_Signature = tuple[tuple[str, int, int], ...]


#: What a look past a task's bounds ends with: the task is more than a task, so staging
#: will refuse it, and it is not walked further.
_OVER: tuple[str, int, int] = ("…", -1, -1)


def _signature(directory: Path) -> _Signature:
    """Each file of the task under ``directory``, with its size and time, within its bounds.

    The walk takes the budget and the depth staging takes (:data:`MOST_FILES_PER_TASK`,
    :data:`MOST_DEPTH_PER_TASK`): past either, it ends with :data:`_OVER` instead of going on,
    so a task too large to stage is never walked whole by the watch.
    """
    seen: list[tuple[str, int, int]] = []
    left = MOST_FILES_PER_TASK
    for here, dirs, files in os.walk(directory, followlinks=False):
        relative_here = os.path.relpath(here, directory)
        depth = 0 if relative_here == "." else relative_here.count(os.sep) + 1
        dirs.sort()
        left -= len(dirs)
        if depth + 1 > MOST_DEPTH_PER_TASK and dirs:
            dirs[:] = []
            seen.append(_OVER)
            return tuple(seen)
        for name in sorted(files):
            left -= 1
            if left < 0:
                seen.append(_OVER)
                return tuple(seen)
            try:
                info = os.lstat(Path(here) / name)
            except OSError:
                continue
            relative = os.path.relpath(Path(here) / name, directory)
            seen.append((relative, info.st_size, info.st_mtime_ns))
        if left < 0:
            seen.append(_OVER)
            return tuple(seen)
    return tuple(seen)


class AuthorProgress:
    """The budget watch's checkpoint for an author: tasks held as they are written.

    At each reading, every top-level directory of the worktree whose files are not as last
    seen is staged by content into a scratch directory of its own and held to its
    references and its brief (:func:`.validate.sound`), as the runner will hold it at the
    end; the scorer never runs in the worktree, and the copy is removed. The session is
    stopped for one of two reasons:

    - ``no_task_held``: no task holds and more than a quarter of the cap is spent;
    - ``task_cap``: more than the per-task cap is spent since the last task came to hold.

    What it counts is what the runner keeps: a task written and then broken is no longer
    held. Nothing of a task leaves this object but its directory name's presence in
    ``held``, for the record's count.

    A call runs on the watch's thread, and one that hangs outlives the stop of the session.
    Once the session is over the runner closes it (:meth:`close`), and from then on no call
    writes a copy, removes one or changes ``held``: what the runner reads and removes is
    the session's alone.
    """

    def __init__(self, worktree: Path, scratch: Path, *, cap: int, per_task: int):
        """Watch the tasks under ``worktree``, checking each in ``scratch``."""
        self.worktree, self.scratch = worktree, scratch
        self.cap, self.per_task = cap, per_task
        self.held: set[str] = set()
        self.checked = 0
        self._seen: dict[str, _Signature] = {}
        #: The count when the last task came to hold; none yet while the quarter governs.
        self._held_at: int | None = None
        self._n = 0
        #: Held while a copy is written or removed and while ``held`` changes, never while
        #: the scorer runs: a close waits for a copy, never for a scorer that hangs.
        self._lock = threading.Lock()
        self._closed = False

    @property
    def closed(self) -> bool:
        """Whether the session is over, so that no call changes anything any more."""
        return self._closed

    def close(self) -> int:
        """Take no further reading, once the session is over; how many tasks held then.

        A call still in progress changes nothing after this: it copies no further task,
        leaves the copy it made for the runner's removal of the work, and records nothing.
        """
        with self._lock:
            self._closed = True
            return len(self.held)

    def examine(self) -> None:
        """Hold every task directory that changed since it was last seen."""
        try:
            source = open_directory(str(self.worktree))
        except OSError:
            return
        try:
            names = _task_names(source)
            for name in names:
                signature = _signature(self.worktree / name)
                if self._seen.get(name) == signature:
                    continue
                with self._lock:
                    if self._closed:
                        return
                    self._seen[name] = signature
                    self.checked += 1
                    self._n += 1
                    copy = self.scratch / f"check-{self._n}"
                    self.scratch.mkdir(mode=0o700, exist_ok=True)
                    try:
                        staged = stage(self.worktree, copy, only=[name]) == 0
                    except BaseException:
                        shutil.rmtree(copy, ignore_errors=True)
                        raise
                try:
                    holds = staged and (copy / name).is_dir() and name in sound(copy)
                except BaseException:
                    with self._lock:
                        if not self._closed:
                            shutil.rmtree(copy, ignore_errors=True)
                    raise
                with self._lock:
                    if self._closed:
                        # The session is over: the copy is the runner's to remove with the
                        # work, and what this call found is not counted.
                        return
                    shutil.rmtree(copy, ignore_errors=True)
                    if holds:
                        self.held.add(name)
                    else:
                        self.held.discard(name)
        finally:
            os.close(source)
        with self._lock:
            if not self._closed:
                self.held &= set(names)

    def check(self, total: int) -> str | None:
        """The watch's checkpoint: a reason to stop the session at ``total`` tokens, or none."""
        before = len(self.held)
        self.examine()
        if len(self.held) > before:
            self._held_at = total
        if self._held_at is None:
            return "no_task_held" if total > self.cap // FIRST_TASK_SHARE else None
        return "task_cap" if total - self._held_at > self.per_task else None


def _remove(path: Path) -> str | None:
    """Remove ``path`` if it is there; the reason if it could not be, never silently."""
    if not path.exists() and not path.is_symlink():
        return None
    try:
        shutil.rmtree(path)
    except OSError as exc:
        return f"{path}: {exc}"
    return None if not path.exists() else f"{path}: still there"


def _copy_regular(source: Path, target: Path, dropped: list[str]) -> None:
    """Copy the directories and single-named regular files under ``source`` into ``target``.

    Everything else (a link of either kind, a special file, anything unreadable) is left
    behind and named in ``dropped``: the target goes inside a protected root, where any
    such entry would have every later session refused every tool call.
    """
    target.mkdir(mode=0o700)
    for entry in sorted(os.scandir(source), key=lambda e: e.name):
        if entry.is_dir(follow_symlinks=False):
            _copy_regular(Path(entry.path), target / entry.name, dropped)
            continue
        try:
            fd = os.open(entry.path, _READ)
        except OSError:
            dropped.append(entry.path)
            continue
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                dropped.append(entry.path)
                continue
            with os.fdopen(os.dup(fd), "rb") as handle:
                data = handle.read()
        finally:
            os.close(fd)
        out = os.open(target / entry.name, _NEW, 0o600)
        try:
            os.write(out, data)
        finally:
            os.close(out)


def _keep_evidence(work: Path, record: dict[str, Any] | None, into: Path) -> list[str | None]:
    """Copy the session's stream and record inside the protected root, then drop ``work``.

    Run however the session or what follows it ended: what the session wrote holds tasks
    that may become held-out ones, so it never stays outside the protected root. Only
    regular files with one name are copied: the session directory also holds links (its
    interpreter's, under ``bin``), and a link inside the protected root trips the next
    session's tripwire on every call. What was left behind is named in the record. A
    session that left no record is kept under a name of its own. Every step is tried; what
    could not be done is returned, for the caller to refuse on.
    """
    problems: list[str | None] = []
    name = str(record["session_id"]) if record else f"unrecorded-{uuid.uuid4().hex[:12]}"
    target = into / name
    dropped: list[str] = []
    try:
        into.mkdir(mode=0o700, parents=True, exist_ok=True)
        if (work / "session").is_dir():
            _copy_regular(work / "session", target, dropped)
        else:
            target.mkdir(mode=0o700)
        kept = {**(record or {}), "evidence_dropped": sorted(dropped)}
        (target / "record.json").write_text(json.dumps(kept, sort_keys=True, indent=1))
    except OSError as exc:
        problems.append(f"the session's stream into {target}: {exc}")
    problems.append(_remove(work))
    return problems


def _closed(problems: Sequence[str | None]) -> None:
    """Refuse, loudly, if anything that could hold a task was left where it could be read.

    Raises:
        AuthoringError: a removal failed: say where, and report no result.
    """
    left = [p for p in problems if p is not None]
    if left:
        msg = (
            "what the session wrote could not be removed, so a held-out task may be readable "
            "outside the protected root; remove these by hand before anything else runs: "
            + "; ".join(left)
        )
        raise AuthoringError(msg, left=" | ".join(left))


#: The raw record's tokens of responses cut short that the binary's totals left out: in no
#: count, their billing unknown, so a spend beside a figure above 0 is a lower bound.
CUT_OFF = "tokens_not_in_binary_totals"


def _cut_off(record: dict[str, Any]) -> dict[str, Any]:
    """The record's cut tokens left out of its count, where there are any; else nothing."""
    figure = record.get(CUT_OFF)
    return {CUT_OFF: figure} if figure else {}


def _spent(record: dict[str, Any]) -> dict[str, Any]:
    return {
        **{key: record.get(key) for key in ("end", "tokens", "cap", "wall_clock_s")},
        **_cut_off(record),
    }


def _pool(staging: Path, held: Sequence[str], pool: Path) -> tuple[int, int]:
    """Move each held task from ``staging`` into ``pool``; how many went in, how many were there.

    A task is there already when its id, folded (:func:`.task.fold_id`), is one the pool
    holds: the split refuses two such ids, so the pool never takes a second.
    """
    pool.mkdir(mode=0o700, parents=True, exist_ok=True)
    taken = {fold_id(p.name) for p in pool.iterdir() if p.is_dir()}
    added = already = 0
    for name in sorted(held):
        if fold_id(name) in taken or os.path.lexists(pool / name):
            already += 1
            continue
        shutil.move(str(staging / name), str(pool / name))
        taken.add(fold_id(name))
        added += 1
    return added, already


#: Where the pool records each session of its round, for the version's provenance record.
SESSIONS = ".sessions.jsonl"
#: What the provenance says of what the session record does not carry.
NOT_RECORDED = "not recorded by the session record"


def _note_session(pool: Path, kept: Path, record: dict[str, Any]) -> None:
    """Record, in the pool, one session of the round and the digest of every file it left.

    The pool lasts as long as the round, so what it holds when the tiers are cut is every
    session of that round: the version's provenance record (session ids, ends, spend, and
    the digest of each file of its stream, as kept inside the protected root).
    """
    files = {
        p.relative_to(kept).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(kept.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }
    line = {
        **{key: record.get(key) for key in ("session_id", "end", "tokens", "cap", "wall_clock_s")},
        **_cut_off(record),
        "held_out_seen": record.get("held_out_seen"),
        "files": files,
        # The session record carries neither, so the provenance says so rather than leave
        # a reader to take their absence for a count of none or a clean scan.
        "turns": NOT_RECORDED,
        "secret_scan": NOT_RECORDED,
    }
    pool.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(pool / SESSIONS, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, canonical_json(line))
    finally:
        os.close(fd)


def _provenance(pool: Path) -> bytes:
    """The round's provenance record: every session the pool noted, in order."""
    path = pool / SESSIONS
    lines = path.read_text().splitlines() if path.is_file() else []
    return canonical_json({"sessions": [json.loads(line) for line in lines]})


def _draw(pool: Path, seed: int) -> list[str]:
    """The three tiers' worth of the pool's tasks, by ``seed``, or nothing while it holds fewer."""
    names = sorted(p.name for p in pool.iterdir() if p.is_dir()) if pool.is_dir() else []
    if len(names) < len(TIERS) * PER_TIER:
        return []
    random.Random(seed).shuffle(names)
    return names[: len(TIERS) * PER_TIER]


#: What is not taken from a session its record or its root refuses.
NOT_POOLED = "none of the tasks it wrote is pooled"


def author(plan: AuthoringPlan, setup: RawSetup) -> dict[str, Any]:
    """Run one authoring session, pool the tasks that hold, and cut a version once it can.

    Returns what may be shown: counts, what the session spent, how many tasks are pooled,
    and once a version is cut its id, the visible tier's ids and the protected tiers' counts
    and digests.

    Raises:
        AuthoringError: the author's model is the implementers', the work is inside a held-out
            root or already exists, the cap is over :data:`MOST_CAP`, the session does not
            withhold the role's root, the store holds a pool other than this role's or a
            version still being written (``pool_left``, ``temporary_version_left``), work an
            earlier session left is recorded (``work_left``), the root would trip the
            session's tripwire, a canary list under the root cannot be taken whole, a tier
            there holds none, or a list names a canary the session would not look for, or the
            session's watch could not hold it to its cap, its stream showed a held-out
            canary, or the root's canaries grew while it ran or a list can no longer be taken
            whole or has gone (none of its tasks is pooled; ``refused_because`` says which).
        ExposureError: the role holds a version and its register or run roots are gone
            (``register_missing``) or do not read, so no version could be cut from the pool.
    """
    require_author_model(setup.model, plan.implementer_model)
    _require_apart(plan, setup)
    root = plan.root
    _require_no_work_left(root)
    _require_nothing_left(plan.store, continuing=pool_dir(plan.store, plan.role))
    # Every role's root it withholds, never its own alone (:func:`.tiers.canaries.store_canaries`).
    canaries = store_canaries(plan.store)
    _require_looking(canaries, setup)
    _require_clear(plan.store)
    # The cut asks this again; asked here first, before a session is paid for.
    require_logs(withheld_root(plan.store, plan.role))
    evidence = author_evidence(plan.store, plan.role)
    pool = pool_dir(plan.store, plan.role)
    record: dict[str, Any] | None = None
    progress = AuthorProgress(
        plan.work / "worktree", plan.work / "checks", cap=plan.cap, per_task=plan.task_cap
    )
    working = _working(root, AUTHOR_EVIDENCE, plan.work)
    try:
        try:
            record = run_session(
                author_brief(plan.role, count=plan.count, id_prefix=plan.id_prefix),
                setup,
                plan.work,
                cap=plan.cap,
                check=progress.check,
            )
        finally:
            # However the session ended: a checkpoint call that outlived it changes nothing
            # from here on.
            held_while_running = progress.close()
        # A held-out canary showed in the session's stream, or the record cannot say it did
        # not while the root names canaries (it is unknown only where there is none to look
        # for): what the session wrote may hold what it saw, however it ended, so none of its
        # tasks is taken. Its stream is still secured below.
        _require_unseen(record, canaries, NOT_POOLED)
        if record["end"] in WATCH_FAILURES:
            # The watch could not hold the session to its cap: what it did was not counted as
            # meant, so none of its tasks is taken. Its stream is still secured below.
            msg = (
                f"the session's watch could not hold it ({record['end']}); none of the tasks "
                "it wrote is pooled"
            )
            raise AuthoringError(msg, end=str(record["end"]), refused_because=str(record["end"]))
        # Another author's split may have left a list under the root while this session ran.
        # Its canaries were not looked for, so the record above says nothing of them, and a
        # session whose withhold failed could have read that tier. The same walk, so a list
        # that can no longer be taken whole, or has gone, refuses here as before the session.
        _require_none_came(plan.store, canaries, NOT_POOLED)
        staging = plan.work / "staging"
        refused = stage(plan.work / "worktree", staging)
        staged = sum(1 for p in staging.iterdir() if p.is_dir())
        held = sound(staging)
        reasons = refusal_reasons(staging)
        added, already = _pool(staging, held, pool)
        if already:
            reasons["id_already_pooled"] = already
        summary: dict[str, Any] = {
            "asked": plan.count,
            "written": staged + refused,
            "refused_as_files": refused,
            "held": len(held),
            "held_while_running": held_while_running,
            "refused_because": reasons,
            "pooled": added,
            "pool": sum(1 for p in pool.iterdir() if p.is_dir()),
            "session": {**_spent(record), "per_task_cap": plan.task_cap},
        }
    finally:
        _closed(_keep_evidence(plan.work, record, evidence))
        working.unlink()
        if record is not None:
            # Every session of the round, however it ended, is in the version's provenance.
            _note_session(pool, evidence / str(record["session_id"]), record)
    chosen = _draw(pool, plan.seed)
    if not chosen:
        return {**summary, "status": "pooled"}
    manifest, placed = write_version(
        root,
        [pool / name for name in chosen],
        role=plan.role,
        seed=plan.seed,
        model=setup.model,
        runtime=setup.claude_version,
        provenance=_provenance(pool),
        retire=pool,
    )
    version = version_dir(plan.store, plan.role, manifest.version)
    return {
        **summary,
        "status": "split",
        "version": manifest.version,
        "pool": 0,
        "left_with_the_pool": summary["pool"] - len(chosen),
        "visible": placed["visible"],
        **{
            f"{name}_{what}": placed[f"{name}_{what}"]
            for name in TIERS[1:]
            for what in ("count", "sha256", "canaries_sha256")
        },
        "visible_check": validate(version / "visible", show_ids=True),
        "validation_check": validate(version / "validation"),
        "held_out_check": validate(version / "held_out"),
    }


# ----------------------------------------------------------------------- the blind check

CHECK_BRIEF = """\
You are checking engineering design tasks before they are used. The file tasks.json in
the directory you work in holds them, each under a key. For each task read its brief, its
inputs, its answer contract and its specifications, and answer three questions:
  - states_every_requirement: does the brief state every specification, with its bound
    and unit, so that a designer reading only the brief knows what is asked?
  - unambiguous: can the brief be read in only one way where it matters for the answer?
  - answerable_as_asked: could a competent designer meet every specification with an
    answer of the stated form?

Write the file answers.json in the directory you work in, and nothing else:
  {{"<key>": {{"states_every_requirement": true or false, "unambiguous": true or false,
             "answerable_as_asked": true or false}}, ...}}
with every key of tasks.json once. Write no explanation in it or anywhere else. There are
{count} tasks.
"""


def _looked_at(root: Path, own: Path) -> dict[str, str]:
    """Everything under the role's ``root`` but the check's ``own`` work, as it is now.

    Each entry, at any depth and named as on disk, by relative path: a directory, a link and
    where it points, or a file's digest; one that cannot be read says so. No name is passed
    over, in any case or spelling: every version whole, its manifest, provenance record and
    tiers, the withheld root and the work root are all in it. Never raises.
    """
    seen: dict[str, str] = {}

    def unread(exc: OSError) -> None:
        seen[f"(unlisted) {exc.filename}"] = f"cannot be listed: {exc.strerror}"

    for here, dirs, files in os.walk(root, onerror=unread):
        at = Path(here)
        if at == own:
            dirs.clear()
            continue
        for name in [*dirs, *files]:
            path = at / name
            key = path.relative_to(root).as_posix()
            if path == own:
                continue
            try:
                if path.is_symlink():
                    seen[key] = f"link to {os.readlink(path)}"
                elif path.is_dir():
                    seen[key] = "directory"
                elif path.is_file():
                    seen[key] = hashlib.sha256(path.read_bytes()).hexdigest()
                else:
                    seen[key] = "not a regular file"
            except OSError as exc:
                seen[key] = f"cannot be read: {exc.strerror}"
    return seen


def _changed(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Every entry added, removed or changed between two looks, as ``name: before -> after``."""
    return [
        f"{key}: {before.get(key, 'absent')} -> {after.get(key, 'absent')}"
        for key in sorted(set(before) | set(after))
        if before.get(key) != after.get(key)
    ]


def _why(tops: Sequence[str]) -> str:
    """Why a change under the role's root refuses: a version's, or the root's.

    ``version_changed`` if any of ``tops`` is a version's name, folded as ids are, so a version
    spelt in another case is a version all the same; else ``role_root_changed``.
    """
    if any(VERSION_NAME.fullmatch(fold_id(top)) for top in tops):
        return "version_changed"
    return "role_root_changed"


def _ending(raised: BaseException | None) -> str:
    """How the check's session ended, in one word a record and a refusal carry.

    ``ended`` (it returned and nothing refused its answer), ``refused`` (a refusal of the
    check's own), ``stopped`` (a person's stop or the process's exit), or ``failed`` (anything
    else raised).
    """
    if raised is None:
        return "ended"
    if isinstance(raised, AuthoringError):
        return "refused"
    if isinstance(raised, KeyboardInterrupt | SystemExit):
        return "stopped"
    return "failed"


def _held_for_a_person(record: Path, work: Path, changed: Sequence[str], session: str) -> None:
    """Leave the check's record of its work with what changed, for a person to look at.

    The record stays (a ``.working`` record), so no run, author or check starts on the store
    until a person has looked at what changed and removed it (:func:`.tiers.store.leftovers`).
    It says how the session ended (:func:`_ending`): a refusal raised for the change after a
    person's stop reads as a refusal, and the record is where the stop is told apart.
    """
    # The record is there whatever it says: it refuses all the same.
    with contextlib.suppress(OSError):
        record.write_text(
            json.dumps({"work": str(work), "changed": list(changed), "session": session}) + "\n"
        )


def read_answer_file(
    path: Path, keys: Sequence[str]
) -> tuple[dict[str, Answer] | None, str | None]:
    """The check's answers and the digest of the answer file's bytes as they were read.

    The answers are ``None`` unless they are booleans for exactly ``keys``; the digest is
    ``None`` where no plain answer file of a bounded size was there to read.
    """
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_ANSWERS_BYTES:
        return None, None
    data = path.read_bytes()
    found = answers_of(data)
    digest = hashlib.sha256(data).hexdigest()
    if found is None or sorted(found) != sorted(keys):
        return None, digest
    return {key: Answer(**answer) for key, answer in found.items()}, digest


def read_answers(path: Path, keys: Sequence[str]) -> dict[str, Answer] | None:
    """The check's answers, or ``None`` unless they are booleans for exactly ``keys``."""
    return read_answer_file(path, keys)[0]


def _outcome(
    refused: AuthoringError | None,
    raised: BaseException | None,
    changed: Sequence[str],
    answers: object,
) -> bool | str:
    """What the check made of its session's answer: ``True`` only once every gate passed.

    Else why not, in one word: the check's own refusal, the root that changed, how the session
    ended, or ``no_answer``. Kept in the session's record, so its answer is never read later as
    one the check took when it did not.
    """
    if refused is not None:
        return str(refused.context.get("refused_because", "refused"))
    if changed:
        return _why(sorted({c.split(":")[0].split("/")[0] for c in changed}))
    if raised is not None:
        return _ending(raised)
    return True if answers is not None else "no_answer"


def _checked(
    store: Path,
    role: Role,
    setup: RawSetup,
    work: Path,
    tasks: dict[str, dict[str, Any]],
    files: dict[str, bytes],
    canaries: Sequence[str],
    cap: int,
) -> tuple[dict[str, Any], dict[str, Answer] | None, str | None]:
    """The check's session, its record, its answers and the answer file's digest.

    While the work root is held. The session's kept record says what the check made of its
    answer (``answer_taken``: ``True`` once every gate passed, else why not) and the digest of
    the answer file as the check read it (``answer_sha256``), so an answer is never read later
    from the stream alone.
    """
    root = role_root(store, role)
    record: dict[str, Any] | None = None
    answers: dict[str, Answer] | None = None
    answer_sha256: str | None = None
    working = _working(root, CHECK_EVIDENCE, work)
    before = _looked_at(root, work)
    changed: list[str] = []
    refused: AuthoringError | None = None
    raised: BaseException | None = None
    try:
        try:
            ran = record = run_session(
                CHECK_BRIEF.format(count=len(tasks)), setup, work, cap=cap, files=files
            )
            _require_unseen(ran, canaries, "its answer is not taken")
            _require_none_came(store, canaries, "its answer is not taken")
            answers, answer_sha256 = read_answer_file(
                work / "worktree" / "answers.json", list(tasks)
            )
        except AuthoringError as exc:
            refused = raised = exc
            raise
        except BaseException as exc:
            raised = exc
            raise
        finally:
            # However the session ended (an answer, an error, a timeout, a stop): the role's
            # root is looked at again, and anything changed but the check's own work refuses,
            # its record kept for a person. A refusal already raised keeps its own reason.
            changed = _changed(before, _looked_at(root, work))
            session = _ending(raised)
            if changed:
                _held_for_a_person(working, work, changed, session)
            if changed and refused is None:
                tops = sorted({c.split(":")[0].split("/")[0] for c in changed})
                msg = (
                    f"the role's root changed while the check ran ({'; '.join(changed[:8])}); "
                    "its answer is not taken, and its record stays for a person to look at "
                    f"(the session {session})"
                )
                raise AuthoringError(
                    msg,
                    refused_because=_why(tops),
                    changed=" | ".join(tops),
                    session_ended=session,
                )
    finally:
        # The work holds the held-out tasks it was given: it never stays outside the root.
        kept = None
        if record is not None:
            kept = {
                **record,
                "answer_taken": _outcome(refused, raised, changed, answers),
                "answer_sha256": answer_sha256,
            }
        _closed(_keep_evidence(work, kept, check_evidence(store, role)))
        if not changed:
            working.unlink()
    return ran, answers, answer_sha256


def blind_check(
    store: Path,
    role: Role,
    version: str,
    setup: RawSetup,
    work: Path,
    *,
    implementer_model: str,
    cap: int,
    commit: str | None = None,
    clean: bool | None = None,
) -> dict[str, Any]:
    """Run the blind check on a version's held-out tier; counts and the flagged tasks' digests.

    The version is read as every reader reads it, its manifest held to the bytes on disk
    (:func:`.tiers.manifest.read_version`). A version is checked once: one that has a check
    record is refused before the session starts (``check_recorded``). A check that answers
    leaves its answer as the version's check record beside the version (:mod:`.tiers.checks`):
    the counts, the flagged tasks' digests, the checking model and its pins (``commit`` and
    ``clean``, the harness checkout it ran from, when the caller knows them) and when it ran;
    what it returns names the version and the record's digest. A check that gives no answer
    leaves no record. The check is held to the canaries under every
    role's root in the store, as an author is (:func:`.tiers.canaries.store_canaries`): it runs
    only looking for every one of them, and its answer is taken only when its record says none
    showed in its stream and none came under any of them while it ran. Its stream is kept
    inside the role's root.

    Its session withholds what a run on the role's root withholds but the work root: the
    role's withheld root and every version's validation and held-out tiers, spelt as on disk.
    ``work`` is a directory of its own directly under the role's work root
    (:func:`.tiers.store.work_root`), which every run naming the role's root withholds, so its
    copy of the held-out tasks is never where a run's session could read it. It withholds every
    other role's root too, and its tools write nowhere in the store but ``work``. No pool may
    be in the store, its own role's included: the exception for that pool is an author's alone.

    However its session ends, an answer, an error, a timeout or a stop, everything under the
    role's root but ``work`` is looked at again and held to what it was before the session;
    a change anywhere, a version removed, renamed or rewritten, a file added, refuses the
    answer and leaves the check's record for a person to look at. That refusal replaces
    whatever else the session ended with but a refusal of the check's own, a person's stop
    included: a stop during which the root changed is raised as the refusal, never passed on
    as a stop, and the refusal (``session_ended``) and the record (``session``) both say which
    it was: ``ended``, ``stopped`` or ``failed`` (``refused`` in the record of a refusal that
    kept its own reason).

    Raises:
        AuthoringError: the checking model is the implementers', a session an earlier runner
            left in the work root still runs or another holds it (``session_lives``), the
            volume refuses the work root's lock (``work_root_unlockable``), ``work`` is inside a
            held-out root, the session does not withhold the tier, the role's withheld root or
            a protected tier under the role's root, or names one spelt otherwise than on disk,
            the store holds a pool or a version still being written, work an earlier session
            left is recorded, a canary list under the root cannot be taken whole or a tier
            there holds none, the session would not look for every canary the root names, or
            (its answer not taken, ``refused_because`` says why) its stream showed one, the
            root's canaries changed while it ran, or the role's root changed
            (``version_changed``, ``role_root_changed``); the version has a check record, or
            its record cannot be read; the register holds a measurement or an exposure of the
            version, or a run or a raw record names it (what a check leaves out is chosen before
            any result exists); or its answer cannot be recorded.
        TierSetError: the version is not what its manifest says.
        PerRoleError: a task in the tier does not load.
    """
    require_author_model(setup.model, implementer_model)
    # First: a session an earlier runner left running in the work root (killed outright, its
    # hold gone with it) refuses the check in words, before the work it left is judged.
    living = running_session(store, role)
    if living is not None:
        msg = f"{living}: no check is made while a session left in the work root still runs"
        raise AuthoringError(msg, refused_because="session_lives", store=str(store))
    root = role_root(store, role)
    # Its tools write nowhere in the store but its own work: not a task copy in the role's
    # root, not a version, not another role's root.
    # Nor does it read anything there but its own work, whenever it was made: the whole store is
    # withheld from it by rule, but for its work (the lists below are a second measure).
    setup = dataclasses.replace(
        setup,
        write_protected=(*setup.write_protected, str(store.resolve())),
        writable_within=(*setup.writable_within, str(work.resolve())),
        withheld_whole=(*setup.withheld_whole, str(store.resolve())),
    )
    tier = version_dir(store, role, version) / "held_out"
    roots = [Path(r) for r in (*setup.held_out, *setup.withheld_reads)]
    held = [Path(r) for r in setup.held_out]
    if not _withheld(tier, held) or any(_inside(work, r) for r in roots):
        msg = "the check withholds the tier and works outside every held-out root"
        raise AuthoringError(msg, tier=str(tier), work=str(work))
    # Its work holds a copy of the held-out tasks: it lies in the role's work root, which
    # every run naming the role's root withholds, never where a run could read it.
    if work.resolve().parent != work_root(store, role).resolve():
        msg = f"the check works in a directory of its own directly under {work_root(store, role)}"
        raise AuthoringError(msg, refused_because="work_outside_the_work_root", work=str(work))
    _require_withheld_as_a_run(store, role, setup)
    refusal = check_root_refusal(store, role, work, setup.held_out)
    if refusal is not None:
        raise AuthoringError(refusal[1], refused_because=refusal[0], store=str(store))
    _require_no_work_left(root)
    _require_nothing_left(store)
    manifest = read_version(version_dir(store, role, version))
    _require_unchecked(store, role, version, manifest)
    canaries = store_canaries(store)
    _require_looking(canaries, setup)
    tasks = bundle(tier)
    files = {"tasks.json": json.dumps(tasks, sort_keys=True, indent=1).encode()}
    # The work root is held from before its record of work until its work is out of the root, as a
    # baseline trial holds it: neither is made beside the other's living session.
    try:
        with holding_work_root(store, role):
            # Under the hold, so no trial of the role is made beside the look: before any result.
            _require_before_results(store, role, version)
            record, answers, answer_sha256 = _checked(
                store, role, setup, work, tasks, files, canaries, cap
            )
            # Still under the hold: the record is in place before a trial can be made beside it.
            kept = (
                None
                if answers is None
                else _record_answer(
                    store,
                    role,
                    manifest,
                    setup,
                    record,
                    answers,
                    answer_sha256,
                    implementer_model=implementer_model,
                    commit=commit,
                    clean=clean,
                )
            )
    except WorkRootHeld as exc:
        msg = (
            "another session's place in the role's work root is held (a baseline trial's or "
            "another check's): no check is made beside it while that session lives"
        )
        if str(exc):
            msg += f" ({exc})"
        raise AuthoringError(msg, refused_because="session_lives", store=str(store)) from None
    except WorkRootUnlockable as exc:
        msg = (
            "the role's work root cannot be held on its volume (the lock call failed: "
            f"{exc}): no check is made where a trial could be made beside it"
        )
        raise AuthoringError(
            msg, refused_because="work_root_unlockable", store=str(store)
        ) from None
    if answers is None or kept is None:
        return {"tasks": len(tasks), "answered": False, "session": _spent(record)}
    return {
        "tasks": len(tasks),
        "answered": True,
        "all_yes": kept.all_yes,
        "flagged": list(kept.flagged),
        "session": _spent(record),
        "version": version,
        "record": kept.sha256,
    }


def _record_answer(
    store: Path,
    role: Role,
    manifest: TierSet,
    setup: RawSetup,
    record: dict[str, Any],
    answers: dict[str, Answer],
    answer_sha256: str | None,
    *,
    implementer_model: str,
    commit: str | None,
    clean: bool | None,
) -> CheckRecord:
    """The check's answer, recorded once beside its version: the record as written.

    Called while the work root is held; the writer looks for a result of the version again
    under its lock, just before the record is put in place (:func:`.tiers.checks.write_check`).

    Raises:
        AuthoringError: the record cannot be made or written, or a result of the version exists
            now; its own reason. A record whose directory's sync failed is in place, and said so.
    """
    flagged = sorted(key for key, a in answers.items() if not all(getattr(a, q) for q in QUESTIONS))
    session_id = str(record["session_id"])
    try:
        kept = make_check(
            role=role,
            version=manifest.version,
            tier="held_out",
            tier_sha256=manifest.held_out.sha256,
            source="check",
            checked=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            pins={
                "model": setup.model,
                "implementer_model": implementer_model,
                "claude_version": setup.claude_version,
                "effort": setup.effort,
                "max_output_tokens": setup.max_output_tokens,
                "endpoint": "default" if setup.base_url is None else "given",
                "commit": commit,
                "clean": clean,
            },
            answer_sha256=answer_sha256,
            kept={
                "session_id": session_id,
                "stream_sha256": stream_digest(
                    check_evidence(store, role) / session_id / "stdout.jsonl"
                ),
                "bound_by": "ran",
            },
            session=_spent(record),
            tasks=len(answers),
            all_yes=len(answers) - len(flagged),
            flagged=flagged,
        )
        write_check(store, role, kept)
    except PerRoleError as exc:
        reason = exc.context.get("refused_because", "check_record_unwritten")
        if reason == "check_record_unsynced":
            # The record is in place: the words say so, never that it was not recorded.
            raise AuthoringError(str(exc), refused_because=reason) from None
        msg = f"the check's answer could not be recorded beside the version: {exc}"
        raise AuthoringError(msg, refused_because=reason) from None
    return kept


def _require_before_results(store: Path, role: Role, version: str) -> None:
    """Refuse a check of a version once anything has measured, seen or run on it.

    What a check flags is left out of every held-out figure, so it is chosen before any result
    of the version exists, never after (:func:`.tiers.exposure.results_refusal`).

    Raises:
        AuthoringError: the register holds a measurement or an exposure of the version, a run
            or a raw record names it, or the run roots cannot be read whole; its own reason.
    """
    from physgate.evaluation.tiers.exposure import results_refusal

    try:
        refusal = results_refusal(store, role, version)
    except PerRoleError as exc:
        reason = exc.context.get("refused_because", "register_unreadable")
        raise AuthoringError(str(exc), refused_because=reason) from None
    if refusal is not None:
        raise AuthoringError(refusal[1], refused_because=refusal[0])


def _require_unchecked(store: Path, role: Role, version: str, manifest: TierSet) -> None:
    """Refuse a check of a version that has a check record, or one that cannot be read.

    A version is checked once. Running a check again until it passes is what the record is
    there to stop, so a second check is refused before its session starts, at no cost.

    Raises:
        AuthoringError: the version has a record (``check_recorded``), or its record refuses as
            read (its own reason).
    """
    try:
        earlier = read_check(store, role, version, manifest=manifest)
    except CheckError as exc:
        reason = exc.context.get("refused_because", "check_record_unreadable")
        msg = f"the version's check record cannot be read ({exc}); no second check is made"
        raise AuthoringError(msg, refused_because=reason) from None
    if earlier is not None:
        msg = (
            f"the version {version[:8]} has been checked already: a version's held-out tier is "
            "checked once, and a check is never run again to get another answer"
        )
        raise AuthoringError(msg, refused_because="check_recorded")


__all__ = [
    "MOST_CAP",
    "AuthoringPlan",
    "AuthorProgress",
    "author",
    "blind_check",
    "read_answers",
    "stage",
]
