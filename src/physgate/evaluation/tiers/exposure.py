"""Which versions of a role's tiers have been seen, and whether a measured run may use one.

**The register.** Each role's withheld root (``<store>/<role>/withheld/``) holds the role's one
register, ``register.jsonl``, and the roots its runs are made under, ``run-roots.jsonl``. Every run
that names anything under the role's root withholds that root from its sessions, so no session of
such a run reads either file or writes it, by any tool. A top-level file of the store would be
withheld by no run: a session's file tool could truncate it.

Both are logs that are only ever appended to, and nothing removes a line: no command unmarks a
version. Each line carries its place (``n``) and the digest of the line before it (``prev``), and a
head file beside the log (``<name>.head``) records how many lines the log held after the last
append and the digest of the last of them. A reader holds the log to both: a line out of its place,
a broken chain, fewer or more lines than the head records (more: a write cut off between the two),
or a head with no log (or a log with no head) refuses, so a shortened register never reads as one
with nothing exposed. Both logs are made empty, with their heads, as a version is written
(:func:`start_logs`), so once a role holds a version, a log, a head or the withheld root that is
gone refuses too (``register_missing``): it was removed. The next version is not cut over it either
(:func:`require_logs`), since the empty logs made for that one would read as a role with nothing
exposed. Readers take the writers' lock shared. **A stated limit:** whoever can write the withheld
root can shorten a log and write its head again to match; the place is the hold against that. The
same holds for the kept scans beside the register (``scans/``, below): a result written there under
a stream's key makes that stream read as the result says, to the register, until a command on its
directory scans the bytes itself (which never reads a kept result). They are not chained or
digested as the logs are; the place alone holds them, the same place, which no session of a run on
the role reads or writes.

The register's lines name a version by its id and its protected tiers' digests, and a key that
is a digest (of the incident's run and offset, or of the record's place): never a task id, a
brief, a canary or an outcome. A hand mark, and a settle, carries the person who made it, why
and when; a settle also says, for a person, the path of the directory it settles.

- **exposure:** a ``held_out_read`` incident in the event log of a run under one of the role's run
  roots, or that finding in the log's line of a session's findings, where the run stopped before
  the incident; a stream such a run set aside unscanned (``stream_quarantined``), which marks the
  versions the run names and no other: nobody looked, so its extent is unknown, and it is shown as
  ``raw_record_unchecked`` is; a raw-arm record, under the run roots or beneath the withheld root's
  baseline records, whose ``held_out_seen`` is not false (``null``, nobody looked, on a validation
  or held-out task found by its brief: an exposure of unknown extent, ``raw_record_unchecked``,
  shown apart); a reviewed decomposition killed before its opening's incident was written, whose
  plan review showed held-out material (:func:`_decomposition_findings`); or a mark made by a
  person at a terminal. A run that holds session directories and no line of an event log refuses:
  what those sessions showed is not known, until a person settles the run. A run root with a run's
  record at its own top refuses (``run_root_is_a_run``), since every run beneath it would be
  missed. Nothing inside a run directory is entered or parsed (the harness holds no run inside a
  run); a directory there that looks like a run, and a link to a directory anywhere, leave the root
  reported as not read whole. Nor is a protected raw trial's session place, beneath the withheld
  root's baseline records, entered (beside the harness's directory, where the trial's record lies,
  which is read): the session shaped it, and its stream was scanned into that record. An incident
  names no root, so the run's held-out digests name the versions it marks: every version of the
  role whose validation or held-out tier the run recorded. A run or record that names none marks
  every version of the role.
- **a killed decomposition:** a directory beneath a run root (not the root itself) with no run
  configuration that holds a decomposition's parameters record, read and valid: the first thing
  a ``decompose`` writes, which names the target it was given. A parameters record that does not
  read refuses. The walk passes over only what the decomposition put there
  (:data:`DECOMPOSITION_PLACES`, its target's clone and its review root where they lie in it,
  named by its records) and walks every other entry, so a run beneath it is found; a raw record
  in it is read. Its review's exposure is found without a command on it: in the file the next
  command writes once it has scanned the review's streams; in the review's record no command
  has scanned yet, whose streams are scanned now by the next command's own scan of their
  unredacted bytes, read only, or whose record says the live review's own scan showed one (said
  before that review redacted its stream); or in the round journal's end line of an exposed
  review, which is
  all a kill after that line and before the opening's incident leaves (read for a run too, where
  its log holds no incident). The versions it marks are named by the held-out tiers' digests the
  decomposition recorded before its review, exactly: none where it recorded that it named no
  held-out tier, or none of this role's. One that recorded none (made before the record existed)
  marks every version of the role, and only on evidence that something showed. A review stream
  that is gone is an exposure where tiers were recorded, whatever another stream of the same
  review was refused for; a record, a journal or a stream that is there and cannot be read
  refuses, by its kind (every kind its streams were refused for) and naming no path, as do a
  stream gone where no tiers were recorded and a process table that cannot say whether the
  review still runs. A person who has looked at such a directory settles it by hand
  (:func:`settle_directory`, a line of its own that marks no version): from then on what of it
  cannot be read is passed over.
- **settle:** a directory under the run roots that the register refused, settled by a person
  who looked at it, named by its identity (:func:`settle_directory`). It marks no version. Its
  path, as given and as resolved then, is beside the key for a person to read; only the key
  settles.
- **authoring:** a read of the tiers by their author or their blind check. Never an exposure.
- **measurement:** one scoring of a protected tier whose result anyone sees.

**Every check reads the register as freshly scanned** (:func:`exposed_versions`): the lines
recorded, and every incident and record the run roots hold now, recorded or not. A check
writes no line. It keeps only what its scan of a finished review's stream came to, beneath the
withheld root beside the register (``scans/``, one small file per stream's bytes, written apart
and renamed), so that a finished directory's streams are scanned once; a kept result that does
not read is scanned again. The four writers (:func:`record_scan`, :func:`mark_exposed`,
:func:`settle_directory`, :func:`add_run_root`) append, each under a lock.

**A measured run's version** is the one whose tasks hold the run's brief, found by its digest
as a baseline round finds a harness run's task. A run withholds every version's protected
tiers, older ones too, so a version it withholds is not one it is on: an exposed version
refuses only a run on it (:func:`version_refusal`). A version it withholds that has no blind check
yet, and could still get one, refuses every new measured run beside it: the run would end that
check for good (:func:`waiting_refusal`).
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import stat
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import Field, StringConstraints, TypeAdapter, ValidationError, model_validator

from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.tiers.base import _Frozen
from physgate.evaluation.tiers.canaries import root_canaries
from physgate.evaluation.tiers.heldout import scan, tier_digest
from physgate.evaluation.tiers.issued import brief_sha256, issued_sha256
from physgate.evaluation.tiers.manifest import VERSION_NAME, TierSet, read_version
from physgate.evaluation.tiers.store import (
    PLACE,
    PROTECTED,
    role_root,
    role_roots,
    spelt_as_on_disk,
    withheld_root,
)
from physgate.evaluation.tiers.task import Role, Sha256, Task, canonical_json, parse_task
from physgate.orchestrator.events import FindingsRecorded, Incident, read_events
from physgate.orchestrator.run_config import RunConfig, load_run_config
from physgate.oslayer.harness_temp import harness_temp_dir

REGISTER = "register"
RUN_ROOTS = "run-roots"
LOG_SUFFIX = ".jsonl"
HEAD_SUFFIX = ".head"
LOCK_SUFFIX = ".lock"
#: Where a baseline round keeps its protected trials' records, beneath the withheld root.
BASELINE_RECORDS = "baseline"
RAW_RECORD = "raw.json"
RUN_RECORD = "run.json"
EVENT_LOG = "events.jsonl"
#: Where a run keeps one directory for each of its sessions, made after its log's first lines.
SESSIONS = "sessions"
#: Where a reviewed decomposition keeps its records beneath its run directory.
DECOMPOSITION = "decomposition"
#: The parameters record a ``decompose`` writes first in a run directory, before anything runs.
PARAMS_RECORD = "params_source.json"
#: The record of the review root a run's reviews run under, in its run directory.
REVIEW_ROOT_RECORD = "review_root.json"
#: What a decomposition itself makes in its run directory, by the code that makes each: its own
#: folder, where its calls run and its rounds and review records lie (``decompose``); and, as its
#: run is started, the run branch's checkout (``RunGit.integration``, beneath ``worktrees``) and
#: the run's store (``start_run``). The review root and the target it is given are its own too
#: where they lie in it, named by its records.
DECOMPOSITION_PLACES: frozenset[str] = frozenset({DECOMPOSITION, "worktrees", "store"})
#: Beneath the withheld root: what a read's scan of a finished review's stream came to, kept.
KEPT_SCANS = "scans"
#: Whether a read keeps what its scan of a finished review's stream came to. The read-only count
#: check turns it off in its own process, so that it writes nothing.
KEEP_SCANS = True
_ZERO = "0" * 64
_MISSING = object()
MOST_LOG_BYTES = 64 * 1024 * 1024
MOST_RECORD_BYTES = 1024 * 1024
#: How deep, and how many entries, a walk of the run roots takes before it refuses.
MOST_DEPTH = 8
MOST_ENTRIES = 200_000
#: How many of the runs a refused settle found it names, the first by path.
MOST_NAMED_RUNS = 10
#: What a hand mark's reason must at least hold: more than one bare word.
FEWEST_REASON_WORDS = 2
#: The most characters a hand mark's name or reason holds, each.
MOST_TEXT = 500
#: The places inside a run directory where the harness holds runs of its own: a walk enters
#: these alone there. The harness makes no run inside another run, so there are none, and a
#: walk enters nothing inside a run directory: a session writes in its worktree and its
#: scratch, so nothing there is parsed.
NESTED_RUN_PLACES: frozenset[str] = frozenset()
#: Inside a raw trial's directory, beside the session's own place (``PLACE``): the harness's,
#: where the trial's raw record lies. Beneath the withheld root's baseline records, a directory
#: holding one is a raw trial's, and the walk does not enter the place beside it: the session
#: made what is there, as deep as it liked, and its stream was scanned for the held-out canaries
#: into that record before the trial was moved.
TRIAL_HARNESS = "harness"
_PREFIX = 8

Key = Sha256
Date = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=500)]
#: A path said for a person who reads the register, never one anything is matched by.
SaidPath = Annotated[str, StringConstraints(min_length=1, max_length=4096)]


class ExposureError(PerRoleError):
    """The register, the run roots or a run they hold cannot be read whole, or a write refused."""


class _Line(_Frozen):
    n: int = Field(ge=0)
    prev: Sha256


class Exposure(_Line):
    """A version was seen: by a session of a run, by a raw session, or by a person."""

    kind: Literal["exposure"]
    version: Sha256
    held_out: Sha256
    validation: Sha256
    #: ``raw_record_unchecked``: a raw session on a validation or held-out task looked for no
    #: canary, or a run's stream was gone and set aside unscanned, so whether it showed one cannot
    #: be told: an exposure of unknown extent.
    source: Literal["incident", "raw_record", "raw_record_unchecked", "hand"]
    key: Key
    by: Text | None = None
    reason: Text | None = None
    date: Date | None = None

    @model_validator(mode="after")
    def _a_hand_mark_says_who_and_why(self) -> Exposure:
        hand = self.source == "hand"
        if hand != (self.by is not None and self.reason is not None and self.date is not None):
            msg = "a hand mark, and only a hand mark, names who made it, why and when"
            raise ValueError(msg)
        return self


class Authoring(_Line):
    """The tiers were read by their author or their blind check: never an exposure."""

    kind: Literal["authoring"]
    version: Sha256
    held_out: Sha256
    validation: Sha256
    key: Key


class Measurement(_Line):
    """One scoring of a protected tier whose result anyone sees."""

    kind: Literal["measurement"]
    version: Sha256
    held_out: Sha256
    validation: Sha256
    measured: Literal["gaps", "experiment", "probe"]
    key: Key
    date: Date


class RunRoot(_Line):
    """A directory beneath which the role's runs are made, and the register scans."""

    kind: Literal["run_root"]
    path: Annotated[str, StringConstraints(min_length=2, max_length=4096, pattern=r"^/")]


class Settle(_Line):
    """A directory under the run roots that a person has looked at: it marks no version.

    It names the directory by its identity (:func:`_settle_key`, a digest: never its path),
    with who settled it, why and when. From then on, while the directory is the one that was
    looked at, what of it cannot be read is passed over, and what it shows is still read
    (:func:`settle_directory`). A version it may have shown is marked by hand apart.

    Beside the key, the directory's path as the person gave it and as it resolved then, for a
    person who reads the register to find which directory it was. Only the key settles: nothing
    is ever matched by a path, so a path changed by hand, or a directory later made at it, is
    settled by neither. A line written before the paths were recorded holds neither.
    """

    kind: Literal["settle"]
    key: Key
    by: Text
    reason: Text
    date: Date
    given_path: SaidPath | None = None
    resolved_path: SaidPath | None = None


AnyLine = Exposure | Authoring | Measurement | Settle
RegisterLine = Annotated[AnyLine, Field(discriminator="kind")]
_REGISTER_LINE: TypeAdapter[AnyLine] = TypeAdapter(RegisterLine)


class _Head(_Frozen):
    format: Literal[1]
    lines: int = Field(ge=0)
    last: Sha256


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _refuse(reason: str, detail: str) -> ExposureError:
    return ExposureError(detail, refused_because=reason)


def _dir_fd(directory: Path) -> int | None:
    """A descriptor for ``directory``, opened without following a link; ``None`` if absent.

    Raises:
        ExposureError: it is a link or not a directory.
    """
    try:
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as exc:
        msg = f"{directory} is a link or not a directory; the harness makes it with mkdir"
        raise _refuse("register_unreadable", msg) from exc
    return fd


def _read_at(dir_fd: int, name: str, most: int) -> bytes | None:
    """The bytes of the regular file ``name`` under ``dir_fd``; ``None`` if it is not there.

    Raises:
        ExposureError: it is a link, not a regular file, too large, or cannot be read.
    """
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _refuse("register_unreadable", f"{name} cannot be opened: {exc}") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > most:
            msg = f"{name} is not a plain file of its own under the size bound"
            raise _refuse("register_unreadable", msg)
        with os.fdopen(os.dup(fd), "rb") as handle:
            return handle.read(most + 1)
    finally:
        os.close(fd)


def _has_version(role_root_dir: Path) -> bool:
    """Whether the role's root holds a version; one that cannot be listed is taken as one."""
    try:
        return any(VERSION_NAME.fullmatch(n) for n in os.listdir(role_root_dir))
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _missing(name: str) -> ExposureError:
    msg = (
        f"the {name} log is gone while the role has a version, and a version is never written "
        "without it: it was removed, and what it recorded cannot be read"
    )
    return _refuse("register_missing", msg)


def _lines_of(dir_fd: int, name: str) -> list[bytes] | None:
    """The lines of the log ``name`` under ``dir_fd``, each with its newline, held to its head.

    ``None`` when neither the log nor its head is there.

    Raises:
        ExposureError: the log or its head is missing beside the other, unreadable, cut, out of
            its chain, or holds fewer or more lines than its head records.
    """
    data = _read_at(dir_fd, name + LOG_SUFFIX, MOST_LOG_BYTES)
    head_bytes = _read_at(dir_fd, name + HEAD_SUFFIX, MOST_RECORD_BYTES)
    if data is None and head_bytes is None:
        return None
    if data is None or head_bytes is None:
        msg = f"the {name} log and its head are not both there, so lines may have been removed"
        raise _refuse("register_unreadable", msg)
    try:
        head = _Head.model_validate_json(head_bytes)
    except ValidationError as exc:
        raise _refuse("register_unreadable", f"the {name} head is not a head") from exc
    if data and not data.endswith(b"\n"):
        raise _refuse("register_unreadable", f"the {name} log ends in a cut line")
    lines = data.splitlines(keepends=True)
    prev = _ZERO
    for at, line in enumerate(lines):
        try:
            fields = json.loads(line)
        except ValueError as exc:
            raise _refuse("register_unreadable", f"line {at} of the {name} log is no line") from exc
        if not isinstance(fields, dict) or fields.get("n") != at or fields.get("prev") != prev:
            msg = f"line {at} of the {name} log is out of its place in the chain"
            raise _refuse("register_unreadable", msg)
        prev = _digest(line)
    if len(lines) < head.lines:
        msg = (
            f"the {name} log holds {len(lines)} line(s) and its head records {head.lines}: "
            "lines have been removed"
        )
        raise _refuse("register_unreadable", msg)
    if len(lines) > head.lines:
        msg = (
            f"the {name} log holds {len(lines) - head.lines} line(s) past its head: a write was "
            "cut off between the log and its head, so whether those lines were meant cannot be "
            "told; a person compares them with what was being recorded and writes the head again"
        )
        raise _refuse("register_unreadable", msg)
    last = _digest(lines[head.lines - 1]) if head.lines else _ZERO
    if last != head.last:
        msg = f"the {name} log's line {head.lines - 1} is not the one its head records"
        raise _refuse("register_unreadable", msg)
    return lines


def _read_log(withheld: Path, name: str) -> list[bytes]:
    """The lines of the log ``name`` in ``withheld``, held to its head, under the shared lock.

    A role with no version yet has no log, which reads as empty. Once the role holds a version
    the log is there (:func:`start_logs`), so a log, a head or a withheld root that is gone
    refuses: it was removed, never empty.

    Raises:
        ExposureError: as :func:`_lines_of`; ``withheld`` is a link; or the log is gone while the
            role holds a version.
    """
    fd = _dir_fd(withheld)
    if fd is None:
        if _has_version(withheld.parent):
            raise _missing(name)
        return []
    try:
        try:
            lock = os.open(
                name + LOCK_SUFFIX, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd
            )
        except OSError as exc:
            raise _refuse("register_unreadable", f"the {name} lock cannot be taken: {exc}") from exc
        try:
            # Shared with every other reader, never with a writer: no log is read half-appended.
            fcntl.flock(lock, fcntl.LOCK_SH)
            lines = _lines_of(fd, name)
        finally:
            os.close(lock)
    finally:
        os.close(fd)
    if lines is None:
        if _has_version(withheld.parent):
            raise _missing(name)
        return []
    return lines


#: What the harness puts in every role and baseline session's environment, as its hook
#: installer writes it (:func:`physgate.hooks.settings.install`): background commands
#: switched off, and the session's own temporary directory; and, where the OS layer runs, the
#: survivor reaper's shell prefix.
SESSION_MARKERS = (
    "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS",
    "CLAUDE_CODE_TMPDIR",
    "CLAUDE_CODE_SHELL_PREFIX",
)


def _refuse_inside_a_session() -> None:
    """Refuse a write to the register or the run roots asked for inside a harness session.

    Defence in depth only: a session controls its own environment and can drop these. What
    stops a session is the place: both logs lie beneath the role's withheld root, which the
    hooks and the OS layer deny every session of a run on the role, to read and to write.

    Raises:
        ExposureError: the environment carries a harness session's marker.
    """
    found = sorted(name for name in SESSION_MARKERS if name in os.environ)
    if found:
        msg = f"the register is written by a person, never from a session ({', '.join(found)})"
        raise _refuse("inside_a_session", msg)


def _write_head(dir_fd: int, name: str, total: int, last: str) -> None:
    """Replace the head of the log ``name`` whole: ``total`` lines, the last's digest ``last``."""
    head = canonical_json({"format": 1, "lines": total, "last": last})
    # Named without drawing from ``secrets``, which a version's writing draws from in order:
    # the head is written under the log's lock, and the name is made new below.
    partial = f".{name}{HEAD_SUFFIX}.{os.getpid()}.{time.monotonic_ns()}"
    out = os.open(
        partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dir_fd
    )
    try:
        os.write(out, head)
        os.fsync(out)
    finally:
        os.close(out)
    os.replace(partial, name + HEAD_SUFFIX, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    os.fsync(dir_fd)


def require_logs(withheld: Path) -> None:
    """Refuse where the role holds a version and one of its two logs is gone, or does not read.

    Asked before a version is cut, and before the session that writes its tasks: the cut makes
    the logs that are not there (:func:`start_logs`), and new ones in place of removed ones would
    read as a role with nothing exposed and no run roots. A role with no version has lost none.

    Raises:
        ExposureError: ``register_missing``, or a log refuses as read (:func:`_read_log`).
    """
    for name in (REGISTER, RUN_ROOTS):
        _read_log(withheld, name)


def start_logs(withheld: Path) -> None:
    """Make the role's two logs, empty with their heads, where neither file of a pair is there.

    Called as a version is written, before it is there, so a role never holds a version without
    its logs, and a log removed later refuses every reader and writer (:func:`_read_log`). A
    pair that is there is left as it is; one file of a pair alone refuses. Whether a pair that is
    not there was removed is asked before this (:func:`require_logs`).

    Raises:
        ExposureError: ``withheld`` is missing or a link, or a pair refuses as read.
    """
    fd = _dir_fd(withheld)
    if fd is None:
        msg = f"{withheld} is not there; the role's root is made with it"
        raise _refuse("register_unreadable", msg)
    try:
        for name in (REGISTER, RUN_ROOTS):
            lock = os.open(
                name + LOCK_SUFFIX, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd
            )
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                if _lines_of(fd, name) is not None:
                    continue
                log = os.open(
                    name + LOG_SUFFIX,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=fd,
                )
                os.close(log)
                _write_head(fd, name, 0, _ZERO)
            finally:
                os.close(lock)
    except OSError as exc:
        raise _refuse("register_unreadable", f"the logs cannot be made: {exc}") from exc
    finally:
        os.close(fd)


def _append(
    withheld: Path,
    name: str,
    payloads: Sequence[Mapping[str, Any]],
    *,
    check: Callable[[list[bytes]], None] | None = None,
) -> int:
    """Append ``payloads`` to the log ``name`` in ``withheld``, chained, and move its head.

    The log is read and held to its head under the lock first, so nothing is appended to a log
    that has been cut; ``check``, when given, is shown the lines read there, under the lock, and
    refuses by raising. Returns the number of lines the log then holds.

    Raises:
        ExposureError: the write is asked for inside a harness session; the withheld root is
            missing or a link; the log refuses as read; or ``check`` refuses.
    """
    _refuse_inside_a_session()
    fd = _dir_fd(withheld)
    if fd is None:
        msg = f"{withheld} is not there; the role's root is made with it"
        raise _refuse("register_unreadable", msg)
    try:
        lock = os.open(name + LOCK_SUFFIX, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            found = _lines_of(fd, name)
            if found is None and _has_version(withheld.parent):
                # Removed: a new log here would read as one with nothing recorded.
                raise _missing(name)
            lines = found or []
            if check is not None:
                check(lines)
            prev = _digest(lines[-1]) if lines else _ZERO
            written: list[bytes] = []
            for at, payload in enumerate(payloads, start=len(lines)):
                # One line each: the canonical bytes end in their newline.
                line = canonical_json({**payload, "n": at, "prev": prev})
                written.append(line)
                prev = _digest(line)
            # The log is made with its first head, even with nothing in it: a head never stands
            # without its log.
            log = os.open(
                name + LOG_SUFFIX,
                os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW,
                0o600,
                dir_fd=fd,
            )
            try:
                os.write(log, b"".join(written))
                os.fsync(log)
            finally:
                os.close(log)
            total = len(lines) + len(written)
            if written or found is None:
                _write_head(fd, name, total, prev)
            return total
        finally:
            os.close(lock)
    except OSError as exc:
        raise _refuse("register_unreadable", f"the {name} log cannot be written: {exc}") from exc
    finally:
        os.close(fd)


def register_lines(store: Path, role: Role) -> list[AnyLine]:
    """Every line of the role's register, held to its head.

    Raises:
        ExposureError: the register refuses as read (:func:`_lines_of`) or holds a line that
            is none of its kinds.
    """
    found = []
    for at, line in enumerate(_read_log(withheld_root(store, role), REGISTER)):
        try:
            found.append(_REGISTER_LINE.validate_json(line))
        except ValidationError as exc:
            msg = f"line {at} of the register is none of its kinds"
            raise _refuse("register_unreadable", msg) from exc
    return found


@contextlib.contextmanager
def holding_register(store: Path, role: Role) -> Iterator[None]:
    """The role's register held from its writers while the body runs, as every reader holds it.

    A shared hold of the register's lock: readers go on, and no measurement or exposure line is
    appended until the body ends. For a look at the register that must still hold as something
    is put in place beside it. A role with no withheld root yet has no register to hold.

    Raises:
        ExposureError: the withheld root is a link, or the register's lock cannot be taken.
    """
    fd = _dir_fd(withheld_root(store, role))
    if fd is None:
        yield
        return
    try:
        try:
            lock = os.open(
                REGISTER + LOCK_SUFFIX, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd
            )
        except OSError as exc:
            msg = f"the {REGISTER} lock cannot be taken: {exc}"
            raise _refuse("register_unreadable", msg) from exc
        try:
            fcntl.flock(lock, fcntl.LOCK_SH)
            yield
        finally:
            os.close(lock)
    finally:
        os.close(fd)


def run_roots(store: Path, role: Role) -> list[Path]:
    """The directories beneath which the role's runs are made.

    Raises:
        ExposureError: the run-roots log refuses as read, or holds a line that is not a root.
    """
    found = []
    for at, line in enumerate(_read_log(withheld_root(store, role), RUN_ROOTS)):
        try:
            found.append(Path(RunRoot.model_validate_json(line).path))
        except ValidationError as exc:
            msg = f"line {at} of the run roots is not a run root"
            raise _refuse("register_unreadable", msg) from exc
    return found


def versions(store: Path, role: Role) -> dict[str, TierSet]:
    """Every version of the role, each read as every reader reads it.

    Raises:
        ExposureError: the role's root cannot be listed, or a version is not what its manifest
            says, so what a run's digests name cannot be told.
    """
    root = role_root(store, role)
    try:
        names = sorted(n for n in os.listdir(root) if VERSION_NAME.fullmatch(n))
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise _refuse("register_unreadable", f"the role's root cannot be listed: {exc}") from exc
    found: dict[str, TierSet] = {}
    for name in names:
        try:
            found[name] = read_version(root / name)
        except PerRoleError as exc:
            msg = f"the version {name[:_PREFIX]} is not what its manifest says"
            raise _refuse("version_unknown", msg) from exc
    return found


@dataclass(frozen=True)
class Finding:
    """An exposure found in a run root or the withheld root's records, recorded or not."""

    key: str
    source: Literal["incident", "raw_record", "raw_record_unchecked"]
    versions: frozenset[str]


@dataclass
class _Walk:
    """What a walk of the roots found, and what of them it could not read."""

    runs: list[Path]
    records: list[Path]
    seen: int = 0
    #: Roots not read whole: they hold a link to a directory, which is not followed, or a
    #: directory inside a run that looks like a run, which is not read.
    unread: list[Path] = field(default_factory=list)
    #: Where in those roots, by position beneath the root; never what is there.
    places: list[str] = field(default_factory=list)
    #: Roots that are not there.
    missing: list[Path] = field(default_factory=list)
    #: Directories with no run configuration that hold a decomposition's records.
    decompositions: list[Path] = field(default_factory=list)
    #: The keys of the directories a person settled by hand (:func:`mark_exposed`).
    settled: frozenset[str] = frozenset()


def _walk(root: Path, walk: _Walk, *, required: bool, trials: bool = False) -> None:
    """Every run directory and raw record beneath ``root``, no link followed, bounded.

    Inside a run directory the walk enters only :data:`NESTED_RUN_PLACES` and parses nothing
    else. Beneath the withheld root's baseline records (``trials``), where the harness alone
    moves its protected raw trials, inside a raw trial's directory (one holding
    :data:`TRIAL_HARNESS`) it does not enter the session's place (``PLACE``), and reads the
    record in the harness's; a run root is walked into every such directory. A directory with no
    run configuration, beneath the root and not the root itself, whose parameters record (the
    first thing a ``decompose`` writes) reads as one is a decomposition's: read by
    :func:`_decomposition_findings`, and walked but for what it put there (:func:`_own`; a
    settled one whose record does not read is walked only into an entry holding a run's
    configuration at its top). A directory inside a run that holds a run's configuration is
    neither read nor ignored: its root is
    recorded as not read whole, with its position. A link to a directory is not followed, and
    its root is recorded so too. A ``required`` root that is not there is recorded as missing,
    never read as empty. A root that is itself a run's directory refuses: nothing beneath a run is
    entered, so every run beneath that root would be passed over in silence.

    Raises:
        ExposureError: the walk goes past its bounds, a directory cannot be listed, or ``root``
            holds a run's configuration at its top (``run_root_is_a_run``).
    """
    stack = [(root, 0)]
    places: list[str] = []
    while stack:
        here, depth = stack.pop()
        try:
            with os.scandir(here) as entries:
                listed = list(entries)
        except FileNotFoundError:
            if here == root and required:
                walk.missing.append(root)
            continue
        except OSError as exc:
            msg = (
                f"{here}, beneath the run root {root}, cannot be listed, so a run in it cannot be "
                "ruled out: a person makes it readable to this user again"
            )
            raise _refuse("register_unreadable", msg) from exc
        walk.seen += len(listed)
        if walk.seen > MOST_ENTRIES:
            msg = (
                f"the run roots hold more than {MOST_ENTRIES} entries, the bound passed in the "
                f"run root {root}: a walk past it is refused rather than read in part. A person "
                "looks at that root and moves out of it what is no run's (a run is never moved "
                "out of the run roots to let a look pass)"
            )
            raise _refuse("register_unreadable", msg)
        names = {e.name: e for e in listed}
        is_run = _is_run_record(names.get(RUN_RECORD))
        if is_run and here == root:
            msg = (
                f"the run root {root} holds a run's record at its own top ({RUN_RECORD}), so it "
                "reads as one run and no run beneath it would be looked at: a person moves that "
                "run, whole, into a folder of its own beneath the root"
            )
            raise _refuse("run_root_is_a_run", msg)
        if is_run:
            walk.runs.append(here)
        # A decomposition cut before its run's configuration (killed, or its start refused once
        # the run branch's checkout was made) is known by the record it writes first, read: what
        # it put there is passed over, and everything else in it is walked.
        own = None if is_run or here == root or PARAMS_RECORD not in names else _own(here, walk)
        if own is not None:
            walk.decompositions.append(here)
        record = names.get(RAW_RECORD)
        if not is_run and record is not None and not record.is_dir(follow_symlinks=False):
            walk.records.append(here / RAW_RECORD)
        harness = names.get(TRIAL_HARNESS)
        trial = (
            trials and not is_run and harness is not None and harness.is_dir(follow_symlinks=False)
        )
        for entry in listed:
            where = Path(entry.path)
            if entry.is_symlink():
                if entry.is_dir(follow_symlinks=True):
                    places.append(where.relative_to(root).as_posix())
                continue
            if not entry.is_dir(follow_symlinks=False):
                continue
            if (is_run and entry.name not in NESTED_RUN_PLACES) or (trial and entry.name == PLACE):
                # Not entered and nothing in it parsed; one that looks like a run is said.
                if os.path.lexists(where / RUN_RECORD):
                    places.append(where.relative_to(root).as_posix())
                continue
            if own is not None and entry.name in own and not os.path.lexists(where / RUN_RECORD):
                continue
            if depth + 1 > MOST_DEPTH:
                msg = (
                    f"the run root {root} holds directories deeper than {MOST_DEPTH}: a person "
                    "looks at it and moves out of it what is no run's"
                )
                raise _refuse("register_unreadable", msg)
            stack.append((Path(entry.path), depth + 1))
    if places:
        walk.unread.append(root)
        walk.places += sorted(places)


def _settle_key(directory: Path) -> str:
    """The key of a hand mark that settles ``directory``: a digest of what it is, never its path.

    A mark holds for the directory a person looked at, never for whatever later lies where it
    lay. So the key digests the directory's own identity (its device and inode, as it stands,
    never through a link) and the parameters record a decomposition writes first in it
    (:func:`_params_print`): a directory moved away and another made at its path, or a later
    decomposition into it, which writes that record afresh, is not settled, and refuses as before.
    What changes beside the record (a file added, a run made beneath) leaves the mark standing.
    """
    try:
        here = os.lstat(directory)
    except OSError:
        identity = "unreachable"
    else:
        identity = f"{here.st_dev}:{here.st_ino}"
    return _digest(f"settled\0{identity}\0{_params_print(directory)}".encode())


def _params_print(directory: Path) -> str:
    """The parameters record in ``directory`` as it stands, read without following a link.

    Its kind, its file's identity, its size and modification time, and the digest of its bytes
    where it is a plain file under its bound that can be read. One that cannot be read is told by
    the rest (a record that does not read is one a person settles); a run made before the record
    existed holds none (``absent``), and its directory's identity alone is what was settled.
    """
    path = directory / PARAMS_RECORD
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return "absent"
    except OSError:
        return "unreachable"
    read = "unread"
    if stat.S_ISREG(info.st_mode) and info.st_size <= MOST_RECORD_BYTES:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            fd = -1
        if fd >= 0:
            try:
                if os.fstat(fd).st_ino == info.st_ino:
                    with os.fdopen(os.dup(fd), "rb") as handle:
                        read = _digest(handle.read(MOST_RECORD_BYTES + 1))
            except OSError:
                read = "unread"
            finally:
                os.close(fd)
    kind = stat.S_IFMT(info.st_mode)
    return f"{kind}:{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{read}"


class _SettleableError(ExposureError):
    """A refusal of a place beneath the run roots that a person's settle passes over."""


#: The command a refusal a settle passes over names, as a person types it.
SETTLE_COMMAND = (
    "physgate tiers settle --withheld <root> --directory <directory> --by <name> --reason <why>"
)


def _unreadable(what: str, *, also: str = "") -> ExposureError:
    """A refusal of a place beneath the run roots, said by its kind, with what a person does."""
    msg = (
        f"{what}, so what it holds cannot be ruled out. A person finds it beneath the run roots, "
        f"looks at it, and settles it: {SETTLE_COMMAND}. A settle marks no version: each "
        "version it may have shown is marked by hand apart (physgate tiers mark-exposed). From "
        f"then on what of it cannot be read is passed over, and what it shows is still read{also}"
    )
    return _SettleableError(msg, refused_because="register_unreadable")


def _absolute(value: object) -> str | None:
    return value if isinstance(value, str) and value.startswith("/") else None


def _record_at(dir_fd: int, name: str) -> dict[str, Any] | None:
    """The JSON object in the plain file ``name`` under ``dir_fd``; ``None`` if it is not there.

    Raises:
        ExposureError: it is a link, not a plain file, too large, or not a JSON object.
    """
    data = _read_at(dir_fd, name, MOST_RECORD_BYTES)
    if data is None:
        return None
    try:
        found = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise _refuse("register_unreadable", f"{name} is no record") from exc
    if not isinstance(found, dict):
        raise _refuse("register_unreadable", f"{name} is no record")
    return found


def _own(here: Path, walk: _Walk) -> frozenset[str] | None:
    """What a decomposition put in ``here``, by the parameters record it wrote first; or ``None``.

    The record is read as the decomposition writes it: a plain file holding the absolute path of
    the parameters file and, since it was recorded, of the target. The decomposition's own are
    :data:`DECOMPOSITION_PLACES`, its target where that lies in ``here``, and its review root
    where its record names one that lies there. A settled directory is walked as any other, but
    for one whose parameters record does not read: what it put there cannot then be told, and a
    target's deep clone among it would pass the walk's depth bound, so every entry of it is taken
    as its own (only an entry holding a run's configuration at its top is walked, as at every
    decomposition's own place), and its other records are read for what they show.

    Raises:
        ExposureError: the parameters record is there and does not read as one, and the directory
            is not settled; or, settled, it cannot be listed again.
    """
    fd = _dir_fd(here)
    if fd is None:
        return None
    try:
        try:
            params = _record_at(fd, PARAMS_RECORD)
            if params is not None and _absolute(params.get("params")) is None:
                raise _refuse("register_unreadable", "the parameters record names no file")
        except ExposureError as exc:
            if _settle_key(here) in walk.settled:
                try:
                    return frozenset(os.listdir(fd))
                except OSError as listed:
                    msg = (
                        "a settled directory under the run roots cannot be listed again: a person "
                        "makes it readable to this user again"
                    )
                    raise _refuse("register_unreadable", msg) from listed
            msg = "a decomposition's parameters record under the run roots cannot be read"
            also = (
                "; settled, the directory is not walked but for a run at its top, so a run deeper "
                "in it is moved out of it, within the run roots, before it is settled"
            )
            raise _unreadable(msg, also=also) from exc
        if params is None:
            return None
        own = set(DECOMPOSITION_PLACES)
        target = _absolute(params.get("target"))
        if target is not None and Path(target).parent == here:
            own.add(Path(target).name)
        try:
            review = _record_at(fd, REVIEW_ROOT_RECORD)
        except ExposureError:
            review = None  # not known: the review root is walked as anything else
        root = _absolute(review.get("review_root")) if review is not None else None
        if root is not None and Path(root).parent == here:
            own.add(Path(root).name)
        return frozenset(own)
    finally:
        os.close(fd)


def _named_by(digests: Iterable[str], known: Mapping[str, TierSet]) -> frozenset[str]:
    """The versions whose protected tiers ``digests`` name; every version where they name none."""
    named = set(digests)
    found = {
        version
        for version, manifest in known.items()
        if manifest.held_out.sha256 in named or manifest.validation.sha256 in named
    }
    return frozenset(found or known)


def _has_sessions(run: Path) -> bool:
    """Whether ``run`` holds a session's directory; a place that cannot be listed is taken to."""
    try:
        return bool(os.listdir(run / SESSIONS))
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _named_in(event: object, cause: str) -> bool:
    """Whether ``event`` is an incident of ``cause``, or a line of findings that names it."""
    if isinstance(event, Incident):
        return event.cause == cause
    return isinstance(event, FindingsRecorded) and any(f.cause == cause for f in event.findings)


def _run_findings(
    run: Path, known: Mapping[str, TierSet], settled: frozenset[str]
) -> list[Finding]:
    """The exposures a run's own records hold: its log's, or its round journal's where it has none.

    A held-out read is an incident; or, in a run stopped between the line of a session's findings
    and their incidents, that line, read only where neither such an incident nor the journal says
    so. One reading gives one finding for the two; a register that was written in between, before
    the run was resumed, holds a line for each, both on the same versions. The journal is read
    before that line is trusted: one that cannot be read refuses, whatever the line names. A
    stream set aside unscanned shows nothing either way: it is a finding of unknown extent, only
    where no read is known, for the versions the run names.

    Raises:
        ExposureError: a record of the run cannot be read; or it holds session directories and no
            line of an event log, and is not settled.
    """
    # Looked at before the log is read, so that a run starting now is not taken for one that lost
    # its log: its first lines are written before its first session's directory is made.
    began = _has_sessions(run)
    try:
        config = load_run_config(run / RUN_RECORD)
        log = run / EVENT_LOG
        events = read_events(log) if os.path.lexists(log) else []
    except Exception as exc:  # noqa: BLE001 - a run that cannot be read cannot be ruled out
        msg = f"a run under the run roots cannot be read: {type(exc).__name__}"
        raise _refuse("register_unreadable", msg) from exc
    if began and not events and _settle_key(run) not in settled:
        raise _unreadable(
            "a run under the run roots holds session directories and no line of an event log"
        )
    marked = _named_by(config.held_out_sha256, known)

    def incident(seq: int) -> str:
        return _digest(f"incident\0{run}\0{seq}".encode())

    read = [event for event in events if _named_in(event, "held_out_read")]
    found = [event for event in read if isinstance(event, Incident)]
    if found:
        return [Finding(incident(event.seq), "incident", marked) for event in found]
    # Started, and killed before its opening's incident: the journal's end line holds it alone.
    try:
        sessions = _journal_exposures(run)
    except ExposureError:
        if _settle_key(run) not in settled:
            raise
        sessions = ()
    if sessions:
        return [Finding(_review_key(run, session), "incident", marked) for session in sessions]
    # Stopped before its incidents: only the line of the session's findings says so.
    if read:
        return [Finding(incident(event.seq), "incident", marked) for event in read]
    # Nobody looked at a stream that was gone. The versions the run names and no other: one that
    # names no protected tier of this role had none of its tasks to show.
    named = _named_exactly(config.held_out_sha256, known)
    unseen = [event for event in events if _named_in(event, "stream_quarantined")]
    unseen = [event for event in unseen if isinstance(event, Incident)] or unseen
    return [
        Finding(incident(event.seq), "raw_record_unchecked", named) for event in unseen if named
    ]


def _review_key(directory: Path, session: str) -> str:
    """The key of a plan review's exposure: the same whichever record of the review shows it."""
    return _digest(f"review\0{directory}\0{session}".encode())


def _journal_exposures(directory: Path) -> tuple[str, ...]:
    """The review sessions the round journal in ``directory`` ended as exposed.

    Raises:
        ExposureError: the journal cannot be read.
    """
    from physgate.orchestrator.design_rounds import exposed_reviews
    from physgate.orchestrator.exceptions import OrchestratorError

    try:
        return exposed_reviews(directory)
    except OrchestratorError as exc:
        what = f"a round journal under the run roots cannot be read ({type(exc).__name__})"
        raise _unreadable(what) from exc


def _named_exactly(digests: Iterable[str], known: Mapping[str, TierSet]) -> frozenset[str]:
    """The versions whose protected tiers ``digests`` name, and no other."""
    named = set(digests)
    return frozenset(
        version
        for version, manifest in known.items()
        if manifest.held_out.sha256 in named or manifest.validation.sha256 in named
    )


def _decomposition_findings(
    directory: Path, known: Mapping[str, TierSet], settled: frozenset[str], withheld: Path
) -> list[Finding]:
    """The exposure a decomposition cut before its run's configuration holds (:func:`_reading`).

    Raises:
        ExposureError: as :func:`_reading`, or a place in it cannot be searched (said by its
            kind, never by its path, which the filesystem's own error names).
    """
    try:
        return _reading(directory, known, settled, withheld)
    except OSError as exc:
        # Each read step of it catches its own; one left uncaught refuses, settled or not: a
        # settled directory passes over only what cannot be read, never what was found, and what
        # this read found is lost with it. So a settle does not clear it; its words say what does.
        msg = (
            "a decomposition's directory under the run roots cannot be searched (the filesystem "
            f"refused a read no step of it expects: {type(exc).__name__}), so what it holds cannot "
            "be ruled out, settled or not. A person makes it readable to this user again (its "
            "permissions, its disk) and reads again"
        )
        raise _refuse("register_unreadable", msg) from exc


def _reading(
    directory: Path, known: Mapping[str, TierSet], settled: frozenset[str], withheld: Path
) -> list[Finding]:
    """The exposure a decomposition cut before its run's configuration holds, found in place.

    Read only, but for what a scan of a finished review's stream came to, kept beside the
    register (:func:`_scanned`). The exposure is found in what the next command on the directory
    writes once it has scanned the review's streams; in the record of a review no command has
    scanned yet, whose streams are scanned now by that command's own scan; and in the round
    journal's end line of an exposed review.

    Which versions it marks: those its recorded held-out tiers name (none, where it recorded
    that it named no held-out tier: nothing of it could show one). One that recorded nothing,
    made before the record existed, marks every version of the role, and only on evidence that
    something showed. A review stream that is gone is an exposure where tiers were recorded; one
    that is there and cannot be read refuses, by its kind, as does one gone where nothing says
    which versions it may have shown, and a process table that cannot say whether the review
    runs. A directory a person settled by hand is read for what it can show; what of it cannot
    be read is passed over.

    Raises:
        ExposureError: a record or a stream of it cannot be read, and it is not settled.
    """
    from physgate.orchestrator import decomposition_review as review
    from physgate.orchestrator.processes import StartInAnotherZoneError, is_session

    settles = _settle_key(directory) in settled
    try:
        digests = review.recorded_held_out(directory)
    except (review.ReviewRecordError, OSError) as exc:
        if not settles:
            what = (
                "a decomposition's record of its held-out tiers under the run roots cannot be read"
            )
            raise _unreadable(what) from exc
        digests = None
    marked = frozenset(known) if digests is None else _named_exactly(digests, known)
    if not marked:
        # It named no held-out tier, or none of this role's versions: it can mark none.
        return []
    sessions: set[str] = set()
    try:
        sessions |= set(_journal_exposures(directory))
    except ExposureError:
        if not settles:
            raise
    try:
        named = review.exposed_review(directory)
    except OSError as exc:
        if not settles:
            what = "a decomposition's exposure file under the run roots cannot be read"
            raise _unreadable(what) from exc
        named = None
    if named is not None:
        sessions.add(named)
    try:
        record = review.review_record(directory)
    except (review.ReviewRecordError, OSError) as exc:
        if not settles:
            what = "a decomposition's review record under the run roots cannot be read"
            raise _unreadable(what) from exc
        record = None
    if record is not None and record.shown:
        # Its live review's scan showed a canary and said so before the redaction: whatever its
        # streams read now, it is an exposure.
        sessions.add(record.session_id)
    if record is not None and record.session_id not in sessions:
        try:
            running: bool | None = is_session(record.pid, record.started, record.session_id)
        except StartInAnotherZoneError:
            # The process at its pid names this very session, and its start is the recorded one
            # but for the zone it is printed in: it is read as a running review's.
            running = True
        except OSError as exc:
            if not settles:
                what = (
                    "whether a decomposition's review session still runs cannot be told, as the "
                    "process table cannot be read (read again once it can)"
                )
                raise _unreadable(what) from exc
            running = None
        if running is not None:
            shown, refused = _scanned(record, running=running, withheld=withheld)
            if shown or ("absent" in refused and digests is not None):
                # A stream that is gone is never read as one that showed nothing, whatever
                # another stream of the same review was refused for.
                sessions.add(record.session_id)
            elif refused and not settles:
                kinds = [review.STREAM_REFUSALS[kind] for kind in refused]
                said = " and ".join(kinds)
                if "absent" in refused:
                    said += (
                        ", and the decomposition recorded no held-out tiers, so which versions it "
                        "may have shown cannot be told"
                    )
                what = f"a decomposition's review stream under the run roots is {said}"
                raise _unreadable(what)
    return [Finding(_review_key(directory, one), "incident", marked) for one in sorted(sessions)]


def _scanned(record: Any, *, running: bool, withheld: Path) -> tuple[bool, tuple[str, ...]]:  # noqa: ANN401
    """Whether a stream of the review shows a canary; and why each one not read was not.

    Every stream's refusal is kept, each kind once in the order the streams come: one gone
    behind one that is a link is still gone. A finished session's stream is scanned once: what
    its scan came to is kept beside the register (:func:`_keep_scan`), named by a digest of the
    stream's bytes, its size and the canaries looked for, and read back in place of a scan of
    the same bytes.
    """
    from physgate.orchestrator import decomposition_review as review

    refused: list[str] = []
    for read in review.read_review_streams(record):
        if read.data is None:
            kind = read.refused or "file"
            if kind not in refused:
                refused.append(kind)
            continue
        key = None if running else _scan_key(read.data, record.canaries)
        shown = None if key is None else _kept_scan(withheld, key)
        if shown is None:
            shown = bool(review.shown_in(read.data, record.canaries, running=running))
            if key is not None:
                _keep_scan(withheld, key, shown=shown)
        if shown:
            return True, tuple(refused)
    return False, tuple(refused)


def _scan_key(data: bytes, canaries: Iterable[str]) -> str:
    looked = "\0".join(sorted(canaries))
    return _digest(f"scan\0{_digest(data)}\0{len(data)}\0{looked}".encode())


_KEPT = {b"shown\n": True, b"clean\n": False}


def _kept_scan(withheld: Path, key: str) -> bool | None:
    """What a kept scan of these bytes came to; ``None`` where none is kept, or it does not read."""
    try:
        fd = _dir_fd(withheld / KEPT_SCANS)
        if fd is None:
            return None
        try:
            return _KEPT.get(_read_at(fd, key, 16) or b"")
        finally:
            os.close(fd)
    except (OSError, ExposureError):
        return None


def _keep_scan(withheld: Path, key: str, *, shown: bool) -> None:
    """Keep what a scan came to, beside the register, written apart and renamed; never refuses.

    It lies beneath the withheld root, which every run on the role and every raw session
    withholds whole from its sessions, as it does the register: no session writes it.
    """
    if not KEEP_SCANS:
        return
    try:
        fd = _dir_fd(withheld)
        if fd is None:
            return
        try:
            with contextlib.suppress(FileExistsError):
                os.mkdir(KEPT_SCANS, 0o700, dir_fd=fd)
            place = os.open(KEPT_SCANS, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                part = f".{key}.{os.getpid()}.{time.monotonic_ns()}"
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                out = os.open(part, flags, 0o600, dir_fd=place)
                try:
                    os.write(out, b"shown\n" if shown else b"clean\n")
                finally:
                    os.close(out)
                os.replace(part, key, src_dir_fd=place, dst_dir_fd=place)
            finally:
                os.close(place)
        finally:
            os.close(fd)
    except (OSError, ExposureError):
        return


def _protected_briefs(store: Path, role: Role) -> dict[str, frozenset[str]]:
    """Each brief digest of a validation or held-out task of the role, and the versions holding it.

    A task's brief digest is taken both ways a session's record may pin it: the digest of what a
    session is given for it (:func:`.issued.issued_sha256`), and that of its brief alone, which a
    record made before every session was given the task's values pins. A session given either
    read the task, so either finds the versions it may have exposed.

    Raises:
        ExposureError: a task of a version cannot be read; only its tier is said.
    """
    root = role_root(store, role)
    try:
        names = sorted(n for n in os.listdir(root) if VERSION_NAME.fullmatch(n))
    except OSError as exc:
        raise _refuse("version_unknown", f"the role's root cannot be listed: {exc}") from exc
    found: dict[str, set[str]] = {}
    for name in names:
        for tier in PROTECTED:
            here = root / name / tier
            try:
                entries = sorted(p for p in here.iterdir() if p.is_dir() and not p.is_symlink())
                for entry in entries:
                    task = parse_task((entry / "task.json").read_bytes())
                    for digest in _given_digests(task):
                        found.setdefault(digest, set()).add(name)
            except (OSError, PerRoleError) as exc:
                # The error may name the task; only the tier is said.
                msg = f"a task of the {tier} tier of {name[:_PREFIX]} cannot be read"
                raise _refuse("version_unknown", msg) from exc
    return {brief: frozenset(versions) for brief, versions in found.items()}


def _unchecked(
    record: Mapping[str, Any],
    named: Sequence[str],
    known: Mapping[str, TierSet],
    briefs: Callable[[], Mapping[str, frozenset[str]]],
) -> frozenset[str]:
    """The versions a raw record that looked for no canary may have exposed; none if visible.

    Only a validation or held-out task has a canary, so only a session on one can show one. The
    task is found by the brief digest the record pins; a record pinning none could be on any.
    """
    pins = record.get("pins")
    brief = pins.get("brief_sha256") if isinstance(pins, dict) else None
    if not isinstance(brief, str):
        return _named_by(named, known)
    return briefs().get(brief, frozenset())


def _record_finding(
    path: Path,
    known: Mapping[str, TierSet],
    briefs: Callable[[], Mapping[str, frozenset[str]]],
) -> Finding | None:
    fd = _dir_fd(path.parent)
    if fd is None:
        return None
    try:
        data = _read_at(fd, path.name, MOST_RECORD_BYTES)
    finally:
        os.close(fd)
    if data is None:
        return None
    try:
        record = json.loads(data)
    except ValueError as exc:
        raise _refuse("register_unreadable", "a raw record cannot be read") from exc
    if not isinstance(record, dict):
        raise _refuse("register_unreadable", "a raw record is not a record")
    # Only a record that says no canary showed is no exposure. One that looked for none is an
    # exposure of unknown extent where its task is a validation or held-out one; one that says
    # nothing, or anything else, is read as an exposure.
    seen = record.get("held_out_seen", _MISSING)
    if seen is False:
        return None
    digests = record.get("held_out_sha256")
    named = [d for d in digests if isinstance(d, str)] if isinstance(digests, list) else []
    key = _digest(f"raw\0{path}".encode())
    if seen is None:
        marked = _unchecked(record, named, known, briefs)
        return Finding(key, "raw_record_unchecked", marked) if marked else None
    return Finding(key, "raw_record", _named_by(named, known))


@dataclass(frozen=True)
class Survey:
    """What the roots hold now: the exposures, and the roots not there or not read whole."""

    findings: tuple[Finding, ...]
    missing: tuple[Path, ...]
    unread: tuple[Path, ...]
    #: Where in the unread roots, by position; never what is there.
    places: tuple[str, ...] = ()


def _settled(store: Path, role: Role) -> frozenset[str]:
    """The keys of the directories the role's register holds settled.

    A settle line's; and every hand mark's, since a hand mark settled a directory before a
    settle was a line of its own, so a register written then reads as it did.

    Raises:
        ExposureError: the register refuses as read.
    """
    return frozenset(
        line.key
        for line in register_lines(store, role)
        if line.kind == "settle" or (line.kind == "exposure" and line.source == "hand")
    )


def survey(store: Path, role: Role, roots: Sequence[Path]) -> Survey:
    """Every exposure beneath ``roots`` and the role's withheld baseline records, now.

    Raises:
        ExposureError: a version, a run or a record cannot be read whole, or the walk goes past
            its bounds.
    """
    known = versions(store, role)
    settled = _settled(store, role)
    walk = _Walk(runs=[], records=[], settled=settled)
    for root in roots:
        _walk(root, walk, required=True)
    withheld = withheld_root(store, role)
    _walk(withheld / BASELINE_RECORDS, walk, required=False, trials=True)
    cache: list[Mapping[str, frozenset[str]]] = []

    def briefs() -> Mapping[str, frozenset[str]]:
        if not cache:
            cache.append(_protected_briefs(store, role))
        return cache[0]

    found: list[Finding] = []
    for run in sorted(set(walk.runs)):
        found += _run_findings(run, known, settled)
    for directory in sorted(set(walk.decompositions)):
        found += _decomposition_findings(directory, known, settled, withheld)
    for record in sorted(set(walk.records)):
        finding = _record_finding(record, known, briefs)
        if finding is not None:
            found.append(finding)
    return Survey(tuple(found), tuple(walk.missing), tuple(walk.unread), tuple(walk.places))


def _findings(store: Path, role: Role, roots: Sequence[Path]) -> list[Finding]:
    """Every exposure beneath ``roots`` and the role's withheld baseline records, now.

    Raises:
        ExposureError: as :func:`survey`.
    """
    return list(survey(store, role, roots).findings)


def found_exposures(store: Path, role: Role) -> list[Finding]:
    """Every exposure the role's run roots and its withheld baseline records hold now.

    Raises:
        ExposureError: the run roots, a version, a run or a record cannot be read whole.
    """
    return _findings(store, role, run_roots(store, role))


def exposure_sources(store: Path, role: Role) -> dict[str, frozenset[str]]:
    """Each version the register marks exposed, as freshly scanned, and by what; it writes nothing.

    A source of ``raw_record_unchecked`` alone is an exposure of unknown extent: nobody looked,
    at a raw session's stream or at one a run set aside.

    Raises:
        ExposureError: the register, the run roots or what they hold cannot be read whole.
    """
    found: dict[str, set[str]] = {}
    for line in register_lines(store, role):
        if line.kind == "exposure":
            found.setdefault(line.version, set()).add(line.source)
    for finding in found_exposures(store, role):
        for version in finding.versions:
            found.setdefault(version, set()).add(finding.source)
    return {version: frozenset(sources) for version, sources in found.items()}


def exposed_versions(store: Path, role: Role) -> frozenset[str]:
    """Every version of the role the register marks exposed, as freshly scanned; it writes nothing.

    An exposure of unknown extent is one: a version nobody can say was not seen is not measured.

    Raises:
        ExposureError: the register, the run roots or what they hold cannot be read whole.
    """
    return frozenset(exposure_sources(store, role))


def _version_fields(manifest: TierSet) -> dict[str, str]:
    return {
        "version": manifest.version,
        "held_out": manifest.held_out.sha256,
        "validation": manifest.validation.sha256,
    }


@dataclass(frozen=True)
class ScanReport:
    """What a scan recorded, and the roots it could not read whole or found gone."""

    added: int
    already: int
    missing: tuple[Path, ...]
    unread: tuple[Path, ...]
    places: tuple[str, ...] = ()


def scan_exposures(store: Path, role: Role, roots: Sequence[Path] | None = None) -> ScanReport:
    """Append one exposure line per finding and version not yet recorded.

    ``roots``, when given, are scanned in place of the run-roots log, which is not read: so the
    exposures in a role's runs can be recorded before a broken log is replaced. A root that is
    gone, or that holds a link to a directory, is reported, never read as empty or whole.

    Raises:
        ExposureError: the scan or the append refuses.
    """
    known = versions(store, role)
    lines = register_lines(store, role)
    recorded = {(line.key, line.version) for line in lines if line.kind == "exposure"}
    new: list[dict[str, Any]] = []
    already = 0
    surveyed = survey(store, role, run_roots(store, role) if roots is None else roots)
    for finding in surveyed.findings:
        for version in sorted(finding.versions):
            if (finding.key, version) in recorded:
                already += 1
                continue
            recorded.add((finding.key, version))
            new.append(
                {
                    "kind": "exposure",
                    "source": finding.source,
                    "key": finding.key,
                    **_version_fields(known[version]),
                }
            )
    _append(withheld_root(store, role), REGISTER, new)
    return ScanReport(len(new), already, surveyed.missing, surveyed.unread, surveyed.places)


def record_scan(store: Path, role: Role) -> tuple[int, int]:
    """Scan the role's run roots and record what is new (:func:`scan_exposures`); (added, already).

    Raises:
        ExposureError: the scan or the append refuses.
    """
    report = scan_exposures(store, role)
    return report.added, report.already


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _who_and_why(by: str, reason: str) -> None:
    """Refuse a hand line that names no person, or no reason of more than one word.

    Raises:
        ExposureError: as said.
    """
    if not by.strip():
        raise _refuse("hand_mark_names_no_one", "a hand mark names the person who makes it")
    if len(by.strip()) > MOST_TEXT or len(reason.strip()) > MOST_TEXT:
        msg = f"a hand mark's name and its reason are each at most {MOST_TEXT} characters"
        raise _refuse("hand_mark_too_long", msg)
    if len(reason.split()) < FEWEST_REASON_WORDS:
        raise _refuse("hand_mark_without_a_reason", "a hand mark says why, in more than a word")


def mark_exposed(store: Path, role: Role, version: str, *, by: str, reason: str) -> None:
    """Mark ``version`` exposed by hand: a person opened it, which no hook sees.

    A directory the register refuses is settled apart (:func:`settle_directory`), which marks no
    version; a person who judges it may have shown one marks that version here.

    Raises:
        ExposureError: no person or no reason of more than one word is given, or the version
            is not one of the role's.
    """
    _who_and_why(by, reason)
    known = versions(store, role)
    if version not in known:
        msg = f"the role has no version {version[:_PREFIX]}"
        raise _refuse("version_unknown", msg)
    date = _today()
    payload = {
        "kind": "exposure",
        "source": "hand",
        "key": _digest(f"hand\0{version}\0{by}\0{reason}\0{date}".encode()),
        "by": by.strip(),
        "reason": reason.strip(),
        "date": date,
        **_version_fields(known[version]),
    }
    try:
        Exposure.model_validate({**payload, "n": 0, "prev": _ZERO})
    except ValidationError as exc:
        # What was given is not repeated: only that it is not a line the register holds.
        msg = "the hand mark is not a line the register holds"
        raise _refuse("hand_mark_not_a_line", msg) from exc
    _append(withheld_root(store, role), REGISTER, [payload])


def _refusal_of(
    directory: Path, known: Mapping[str, TierSet], settled: frozenset[str], withheld: Path
) -> ExposureError | None:
    """What the register's read of ``directory`` alone refuses, given ``settled``; ``None``.

    Read as the walk reads it where it meets it: a run's directory by its configuration, log and
    journal; one with no run configuration by its parameters record, and then its review.
    """
    walk = _Walk(runs=[], records=[], settled=settled)
    try:
        if _is_run(directory):
            _run_findings(directory, known, settled)
        elif os.path.lexists(directory / PARAMS_RECORD) and _own(directory, walk) is not None:
            _decomposition_findings(directory, known, settled, withheld)
    except ExposureError as exc:
        return exc
    return None


def _for_a_person(path: str) -> str:
    """``path`` as a register line can hold it: a name the disk does not spell in UTF-8 escaped."""
    return path.encode("utf-8", "backslashreplace").decode("utf-8")


def _is_run_record(entry: os.DirEntry[str] | None) -> bool:
    """Whether ``entry`` makes its directory a run's, as the register's walk reads it.

    A plain file named as a run's configuration, no link: the walk reads such a directory as a
    run (its configuration, log and journal), and any other directory by its parameters record.
    """
    return entry is not None and entry.is_file(follow_symlinks=False)


def _is_run(directory: Path) -> bool:
    """Whether ``directory`` is a run's, by :func:`_is_run_record`, the walk's own test."""
    try:
        with os.scandir(directory) as listed:
            return _is_run_record(next((e for e in listed if e.name == RUN_RECORD), None))
    except OSError:
        return False


def _params_torn(directory: Path) -> bool:
    """Whether ``directory``'s parameters record is there and does not read as one."""
    fd = _dir_fd(directory)
    if fd is None:
        return False
    try:
        try:
            params = _record_at(fd, PARAMS_RECORD)
        except ExposureError:
            return True
        return params is not None and _absolute(params.get("params")) is None
    finally:
        os.close(fd)


def _require_no_run_beneath(directory: Path) -> None:
    """Refuse a settle of ``directory`` where a run's or a raw trial's record lies in it, anywhere.

    Walked without following a link, every entry counted against :data:`MOST_ENTRIES`; a folder
    that cannot be listed, or more entries than that, refuses too: what lies there is not known.

    Raises:
        ExposureError: ``settle_passes_over_a_run``, naming each record found by its path beneath
            ``directory``; or ``settle_cannot_look_beneath``.
    """
    found: list[str] = []
    seen = 0
    stack = [directory]
    while stack:
        here = stack.pop()
        try:
            with os.scandir(here) as listed:
                entries = list(listed)
        except OSError as exc:
            msg = (
                f"a folder in the directory cannot be listed ({exc.strerror}), so whether a run "
                "lies beneath it is not known; a person makes it readable to this user first"
            )
            raise _refuse("settle_cannot_look_beneath", msg) from None
        seen += len(entries)
        if seen > MOST_ENTRIES:
            msg = f"the directory holds more than {MOST_ENTRIES} entries; a person looks first"
            raise _refuse("settle_cannot_look_beneath", msg)
        for entry in entries:
            if entry.name in (RUN_RECORD, RAW_RECORD):
                found.append(Path(entry.path).relative_to(directory).as_posix())
            if entry.is_dir(follow_symlinks=False):
                stack.append(Path(entry.path))
    if found:
        named = ", ".join(_for_a_person(f) for f in sorted(found)[:MOST_NAMED_RUNS])
        msg = (
            f"a run lies in the directory ({named}): settled, it would be read by nobody, since "
            "a directory whose parameters record does not read is not walked; a person moves it "
            "out of the directory, within the run roots, and then settles"
        )
        raise _refuse("settle_passes_over_a_run", msg)


def settle_directory(
    store: Path, role: Role, directory: Path, *, by: str, reason: str, given: str | None = None
) -> None:
    """Settle by hand a directory under the run roots that the register refuses: a person looked.

    One line of its own (:class:`Settle`): the directory's identity, who, why and when, and for a
    person who reads the register its path, as given (``given``, the words the person typed;
    ``directory`` where none are) and as it resolved then. It marks no version. From then on,
    while the directory is the one that was looked at (its identity and the parameters record in
    it, :func:`_settle_key`), what of it cannot be read is passed over; what it shows is still
    read. Another directory made at the same path, a copy, or a later decomposition into it is
    not settled: the path recorded is never what settles. A version the person judges it may
    have shown is marked by hand apart (:func:`mark_exposed`).

    Refused for a directory that is not one (a link, or not there), one that lies outside every
    run root of the role (or is a run root itself), and one the register refuses nothing for, or
    for nothing a settle passes over (its read is told by its kind, so a settle that would pass
    over nothing is never recorded). Where its parameters record does not read, refused too
    while a run's or a raw trial's record lies anywhere in it (:func:`_require_no_run_beneath`):
    a settle never passes over a run.

    Raises:
        ExposureError: as said; or the register, the run roots or the version cannot be read.
    """
    _refuse_inside_a_session()
    _who_and_why(by, reason)
    if directory.is_symlink() or not directory.is_dir():
        msg = "what a settle names is a directory of its own beneath the run roots"
        raise _refuse("settle_names_no_directory", msg)
    real = Path(os.path.realpath(directory))
    if not any(real != root and real.is_relative_to(root) for root in run_roots(store, role)):
        msg = (
            "what a settle names lies beneath one of the role's run roots, and is not one: no "
            "other directory is ever read by the register"
        )
        raise _refuse("settle_outside_the_run_roots", msg)
    key = _settle_key(real)
    known = versions(store, role)
    withheld = withheld_root(store, role)
    # As the register reads it now (settled already, it refuses nothing), and with this settle.
    settled = _settled(store, role)
    before = _refusal_of(real, known, settled, withheld)
    after = _refusal_of(real, known, settled | {key}, withheld)
    why = None
    if before is None:
        why = "the register refuses nothing in this directory"
    elif not isinstance(before, _SettleableError):
        why = f"what the register refuses here is no refusal a settle passes over: {before}"
    elif after is not None:
        why = f"settled, the register would still refuse it: {after}"
    if why is not None:
        msg = f"{why}; a settle is recorded only for a directory it makes readable"
        raise _refuse("settle_refuses_nothing", msg)
    if not _is_run(real) and _params_torn(real):
        # Settled, such a directory is not walked but for a run at its top: a run or a raw
        # trial's record deeper in it would be read by nobody afterwards.
        _require_no_run_beneath(real)
    payload = {
        "kind": "settle",
        "key": key,
        "by": by.strip(),
        "reason": reason.strip(),
        "date": _today(),
        # Said for a person; the key alone settles.
        "given_path": _for_a_person(str(directory) if given is None else given),
        "resolved_path": _for_a_person(str(real)),
    }
    try:
        Settle.model_validate({**payload, "n": 0, "prev": _ZERO})
    except ValidationError as exc:
        msg = "the settle is not a line the register holds"
        raise _refuse("hand_mark_not_a_line", msg) from exc
    _append(withheld, REGISTER, [payload])


def record_measurement(store: Path, role: Role, version: str, *, measured: str, key: str) -> int:
    """Count one scoring of ``version``'s protected tiers whose result anyone sees.

    ``key`` names what was measured (a vector's digest). Returns the version's measurement
    count with this one. A version marked exposed is refused, judged under the register's lock
    from the lines read there and the run roots' exposures read just before: an exposure
    recorded after a caller's own check and before this line is not missed.

    Raises:
        ExposureError: the version is not one of the role's or is marked exposed, the line is
            not one the register holds, or the register refuses the write.
    """
    known = versions(store, role)
    if version not in known:
        msg = f"the role has no version {version[:_PREFIX]}"
        raise _refuse("version_unknown", msg)
    payload = {
        "kind": "measurement",
        "measured": measured,
        "key": key,
        "date": _today(),
        **_version_fields(known[version]),
    }
    try:
        Measurement.model_validate({**payload, "n": 0, "prev": _ZERO})
    except ValidationError as exc:
        msg = "the measurement is not a line the register holds"
        raise _refuse("measurement_not_a_line", msg) from exc
    found = frozenset(v for finding in found_exposures(store, role) for v in finding.versions)

    def unexposed(lines: list[bytes]) -> None:
        exposed = set(found)
        for at, raw in enumerate(lines):
            try:
                line = _REGISTER_LINE.validate_json(raw)
            except ValidationError as exc:
                msg = f"line {at} of the register is none of its kinds"
                raise _refuse("register_unreadable", msg) from exc
            if line.kind == "exposure":
                exposed.add(line.version)
        if version in exposed:
            msg = (
                f"the version {version[:_PREFIX]} is marked exposed as the register reads now; "
                "the measurement is not counted"
            )
            raise _refuse("version_exposed", msg)

    _append(withheld_root(store, role), REGISTER, [payload], check=unexposed)
    return sum(1 for line in measurements(store, role) if line.version == version)


def measurements(store: Path, role: Role) -> list[Measurement]:
    """Every measurement line of the role's register, held to its head.

    Raises:
        ExposureError: the register refuses as read.
    """
    return [line for line in register_lines(store, role) if isinstance(line, Measurement)]


def add_run_root(store: Path, role: Role, root: Path) -> bool:
    """Add ``root`` to the role's run roots; whether it was not there already.

    Nothing is appended for a root that would make every later scan refuse: it is checked
    first, with the roots there already, as the scan will read it (walked within the scan's
    entry and depth bounds, every run and record in it read whole).

    Raises:
        ExposureError: the write is asked for inside a harness session; ``root`` is not an
            existing, readable directory of its own; it lies in the store, whose places no
            run's sessions work in, or holds it, so that the scan would walk the store and take
            what a session left there for a run; or the scan would refuse with it.
    """
    _refuse_inside_a_session()
    if root.is_symlink() or not root.is_dir():
        raise _refuse("run_root_not_a_directory", f"{root} is not a directory of its own")
    real, home = root.resolve(), store.resolve()
    if not _spelt_as_its_real_path(root.absolute()):
        msg = (
            f"{root} is not its real path spelt as the disk spells it (another case, or a linked "
            "parent): a run root is registered as it is on disk, so every layer that withholds "
            "it is given the spelling that is there"
        )
        raise _refuse("run_root_not_spelt_as_on_disk", msg)
    if not os.access(real, os.R_OK | os.X_OK):
        raise _refuse("run_root_unreadable", f"{root} cannot be listed")
    if real.is_relative_to(home) or home.is_relative_to(real):
        raise _refuse(
            "run_root_and_store_overlap", "a run root lies outside the tier-set store, and apart"
        )
    roots = run_roots(store, role)
    if real in roots:
        return False
    try:
        surveyed = survey(store, role, [*roots, real])
    except ExposureError as exc:
        why = exc.context.get("refused_because", "register_unreadable")
        msg = f"with {root} among the run roots every scan would refuse ({why}): {exc}"
        raise _refuse("run_root_would_refuse_the_scan", msg) from exc
    if real in surveyed.unread:
        msg = (
            f"{root} holds a link to a directory, which a scan does not follow, or a directory "
            "inside a run that looks like a run, which a scan does not read, so a run there would "
            "never be read"
        )
        raise _refuse("run_root_not_fully_read", msg)
    _append(withheld_root(store, role), RUN_ROOTS, [{"kind": "run_root", "path": str(real)}])
    return True


#: How deep a round's prepared target may go beneath it: its clone lies three beneath the run root
#: (``<round>/<iiii>-<n>/target``), and the walk refuses a directory deeper than
#: :data:`MOST_DEPTH` beneath the root.
PREPARED_TARGET_DEPTH = MOST_DEPTH - 3


def prepared_target_refusal(target: Path) -> tuple[str, str] | None:
    """Why a round's prepared target would make the register refuse, or read what is no record.

    A trial's directory, prepared with its target's clone and not yet opened by its
    decomposition's parameters record, is walked whole, clone and all: a directory nested deeper
    than :data:`PREPARED_TARGET_DEPTH` beneath the target then refuses every reader of the
    register, a measured trial's own ``decompose`` among them; and a file named as a run's, a
    raw trial's or a decomposition's record anywhere in it is read as that record. Nor may the
    target hold, at its top, the place a decomposition copies the planned roles' knowledge into
    (``knowledge``, in any case: :data:`physgate.knowledge.loader.DEFAULT_ROOT`): a library
    folder the target brought would stand in a run's worktree beside the roles' own, and a
    reviewer reads another role's library folder there as the sign of a system to be built
    (``target_holds_role_knowledge``). A launch calls this on the round's target before the round
    starts. ``None`` where none holds; the reason and its words otherwise (the record's place
    beneath the target is said, never its content).
    """
    from physgate.knowledge.loader import DEFAULT_ROOT
    from physgate.orchestrator.decompose import records_in

    library = DEFAULT_ROOT.parts[0]
    try:
        top = [entry.name for entry in target.iterdir()]
    except OSError as exc:
        return "target_unreadable", f"the target cannot be looked into whole: {exc}"
    brought = sorted(name for name in top if name.casefold() == library.casefold())
    if brought:
        return "target_holds_role_knowledge", (
            f"the target holds {brought[0]!r} at its top, where a decomposition copies the planned "
            "roles' knowledge: what the target brought there would stand in every run's worktree "
            "beside the roles' own, and be read as another role's library"
        )

    try:
        deepest, found = records_in(target)
    except OSError as exc:
        return "target_unreadable", f"the target cannot be looked into whole: {exc}"
    if deepest > PREPARED_TARGET_DEPTH:
        return "target_too_deep", (
            f"the target holds directories {deepest} deep beneath it, more than "
            f"{PREPARED_TARGET_DEPTH}: a trial prepared with its clone, read before its "
            "decomposition's first record, is walked whole, and the register refuses every reader"
        )
    if found is not None:
        return "target_holds_a_record", (
            f"the target holds {found}, which the register reads as a run's, a raw trial's or a "
            "decomposition's record wherever it meets one: in a trial prepared and not yet "
            "opened it would be read as one"
        )
    return None


def _resolved(entry: str) -> Path:
    return Path(entry).resolve(strict=False)


def _protected_tier_of(path: Path) -> tuple[Path, Role, str, str] | None:
    """The store, role, version and tier ``path`` (resolved) is a protected tier of; or ``None``."""
    if path.name not in PROTECTED or VERSION_NAME.fullmatch(path.parent.name) is None:
        return None
    for store, role in role_roots((str(path),)):
        if path.parent.parent == role_root(store, role):
            return store, role, path.parent.name, path.name
    return None


def _given_digests(task: Task) -> tuple[str, ...]:
    """The digests a session's record may pin for ``task``: what it is given, and its brief alone.

    A task whose values its scorer cannot read is given to no session, so only its brief's.
    """
    alone = brief_sha256(task)
    try:
        return (issued_sha256(task), alone)
    except PerRoleError:
        return (alone,)


def _versions_with_brief(store: Path, role: Role, brief: str, *, alone: bool = False) -> list[str]:
    """Every version of the role one of whose tasks, in any tier, a run given ``brief`` was given.

    ``brief`` is the digest a run recorded for its brief file, found against the digest of what a
    session is given for each task (:func:`.issued.issued_sha256`); with ``alone``, against each
    task's brief alone instead, which is how a run given a brief without its values is told apart.

    Raises:
        ExposureError: a task of a version cannot be read; only its tier is said.
    """
    root = role_root(store, role)
    try:
        names = sorted(n for n in os.listdir(root) if VERSION_NAME.fullmatch(n))
    except OSError as exc:
        raise _refuse("version_unknown", f"the role's root cannot be listed: {exc}") from exc
    found = []
    for name in names:
        for tier in ("visible", *PROTECTED):
            here = root / name / tier
            try:
                entries = sorted(p for p in here.iterdir() if p.is_dir() and not p.is_symlink())
                tasks = [parse_task((e / "task.json").read_bytes()) for e in entries]
                briefs = {brief_sha256(t) if alone else _issued_or_none(t) for t in tasks}
            except (OSError, PerRoleError) as exc:
                # The error may name the task; only the tier is said.
                msg = f"a task of the {tier} tier of {name[:_PREFIX]} cannot be read"
                raise _refuse("version_unknown", msg) from exc
            if brief in briefs:
                found.append(name)
                break
    return found


def _issued_or_none(task: Task) -> str | None:
    try:
        return issued_sha256(task)
    except PerRoleError:
        return None


def _scan_refusal(
    config: RunConfig, run_dir: Path | None, version: Path, entries: Mapping[str, str]
) -> tuple[str, str] | None:
    """The pre-run scan on each protected tier of the run's version, each held to its own list."""
    digests = dict(zip(config.held_out, config.held_out_sha256, strict=True))
    places = {"run directory": run_dir} if run_dir is not None and run_dir.exists() else {}
    for tier in PROTECTED:
        entry = entries.get(tier)
        if entry is None:
            msg = f"the run does not name its version's {tier} tier among its held-out roots"
            return "tier_not_named", msg
        listed = root_canaries(Path(entry))
        if not set(listed) <= set(config.held_out_canaries):
            return "canary_not_looked_for", (
                f"the run does not look for every canary of its version's {tier} tier"
            )
        with tempfile.TemporaryDirectory(prefix="pg-tier-scan-", dir=harness_temp_dir()) as scratch:
            problems = scan(
                Path(entry),
                run_held_out=tuple(config.held_out),
                run_digests=digests,
                run_canaries=listed,
                places=places,
                scratch=Path(scratch),
                visible_tier=version / "visible",
                label=tier,  # type: ignore[arg-type]
            )
        if problems:
            # Counted only: a problem may name a task.
            return "tier_scan_refused", (
                f"the pre-run scan of the version's {tier} tier finds {len(problems)} problem(s)"
            )
    return None


def _names_version(value: object, digests: frozenset[str]) -> bool:
    return isinstance(value, list) and any(isinstance(d, str) and d in digests for d in value)


def results_refusal(store: Path, role: Role, version: str) -> tuple[str, str] | None:
    """Why the version's blind check may no longer be made or imported; ``None`` if it may.

    What a check flags is left out of every held-out figure of its version, so the check is
    made, or an earlier one imported, before any result of the version exists: never once the
    register holds a measurement of it (``version_measured``) or an exposure
    (``version_exposed``, as freshly scanned), or a run under the role's run roots or a raw
    record beneath them or the withheld root's baseline records names its held-out or validation
    tier (``version_has_runs``: a run withholds every version it was made beside, so one that
    names it was made after it was written). Where none that was found does, a run root that is not
    there or not read whole leaves one unruled out (``run_roots_unread``). Only a digest's prefix
    is said.

    Raises:
        ExposureError: the register, the run roots or a run they hold cannot be read whole.
    """
    known = versions(store, role)
    manifest = known.get(version)
    if manifest is None:
        return "version_unknown", f"the role has no version {version[:_PREFIX]}"
    said = version[:_PREFIX]
    for line in register_lines(store, role):
        if line.kind == "measurement" and line.version == version:
            return "version_measured", (
                f"the register holds a measurement of the version {said}: what its check leaves "
                "out would be chosen after a result of it exists"
            )
    if version in exposed_versions(store, role):
        return "version_exposed", (
            f"the version {said} is marked exposed as the register reads now: it is no "
            "measurement, and its check is not made after it was seen"
        )
    walk = _Walk(runs=[], records=[], settled=_settled(store, role))
    for root in run_roots(store, role):
        _walk(root, walk, required=True)
    _walk(withheld_root(store, role) / BASELINE_RECORDS, walk, required=False, trials=True)
    digests = frozenset({manifest.held_out.sha256, manifest.validation.sha256})
    for run in sorted(set(walk.runs)):
        try:
            named = load_run_config(run / RUN_RECORD).held_out_sha256
        except Exception as exc:  # noqa: BLE001 - a run that cannot be read cannot be ruled out
            msg = f"a run under the run roots cannot be read: {type(exc).__name__}"
            raise _refuse("register_unreadable", msg) from exc
        if _names_version(list(named), digests):
            return "version_has_runs", (
                f"a run under the role's run roots names the version {said}, whichever version it "
                "is on: a run withholds every version it was made beside, so it was made after "
                "this one was written, and a check is made before any such run, never after"
            )
    for path in sorted(set(walk.records)):
        fd = _dir_fd(path.parent)
        data = None
        if fd is not None:
            try:
                data = _read_at(fd, path.name, MOST_RECORD_BYTES)
            finally:
                os.close(fd)
        try:
            record = json.loads(data) if data is not None else {}
        except ValueError as exc:
            raise _refuse("register_unreadable", "a raw record cannot be read") from exc
        if isinstance(record, dict) and _names_version(record.get("held_out_sha256"), digests):
            return "version_has_runs", (
                f"a raw record names the version {said}, whichever version it is on: a trial "
                "withholds every version it was made beside, so it was made after this one was "
                "written, and a check is made before any such trial, never after"
            )
    # Last: a run that was found has ended the check whatever the other roots hold, and no
    # person who puts a root right brings it back.
    if walk.missing or walk.unread:
        return "run_roots_unread", _roots_unread_words(walk, said)
    return None


def no_check_any_more(store: Path, role: Role, version: str) -> str | None:
    """That an unchecked version's check may no longer be made, and why; ``None`` if it may.

    What a refusal of such a version adds, so that it never sends anyone to make a check that is
    refused (:func:`results_refusal`).

    Raises:
        ExposureError: the register, the run roots or a run they hold cannot be read whole.
    """
    late = results_refusal(store, role, version)
    if late is None:
        return None
    return f"as the store reads now none may be made ({late[0]}): {late[1]}"


#: The reasons after which a version's check is never made (:func:`results_refusal`): a
#: measurement, an exposure or a run of it is there, and nothing takes one back. A run root that
#: is missing or was not read whole is none of them: a person puts it right, and the check is
#: then made, unless a run is found there.
NEVER_CHECKED = frozenset({"version_measured", "version_exposed", "version_has_runs"})


@dataclass(frozen=True)
class Waiting:
    """A version with no blind check that could still get one."""

    role: Role
    manifest: TierSet
    #: Why its check would be refused as the store reads now, until a person puts that right;
    #: ``None`` where it may be made now.
    until: str | None


def _waits(store: Path, role: Role, manifest: TierSet) -> Waiting | None:
    """The version, if it has no check that reads as its own and could still get one.

    A record that does not read counts as none: a person who has looked at it may delete it,
    and a check is then made while nothing has run on the version.

    Raises:
        ExposureError: the register, the run roots or a run they hold cannot be read whole.
    """
    from physgate.evaluation.tiers.checks import CheckError, read_check

    unread = None
    try:
        if read_check(store, role, manifest.version, manifest=manifest) is not None:
            return None
    except CheckError as exc:
        unread = str(exc)
    late = results_refusal(store, role, manifest.version)
    if late is not None and late[0] in NEVER_CHECKED:
        return None
    return Waiting(role, manifest, unread if late is None else late[1])


def waiting_beside(store: Path, role: Role, version: str) -> list[Waiting]:
    """The role's versions other than ``version`` that wait for their blind check.

    Raises:
        ExposureError: the register, the run roots, a run they hold or a version cannot be read.
    """
    return [
        waiting
        for name, manifest in sorted(versions(store, role).items())
        if name != version and (waiting := _waits(store, role, manifest)) is not None
    ]


def checks_ended_by(held_out: Iterable[str], place: Path) -> list[Waiting]:
    """The versions waiting for their blind check that a run made at ``place`` would end it for.

    Those ``held_out`` names a protected tier of, where ``place`` lies at or beneath a run root
    of their role: a check looks for runs that name its version there (:func:`results_refusal`).

    Raises:
        ExposureError: a register, the run roots, a run they hold or a version cannot be read.
    """
    named: dict[tuple[Path, Role], set[str]] = {}
    for entry in held_out:
        found = _protected_tier_of(_resolved(entry))
        if found is not None:
            named.setdefault((found[0], found[1]), set()).add(found[2])
    here = place.resolve()
    return [
        waiting
        for (store, role), withheld in sorted(named.items())
        if any(here.is_relative_to(root) for root in run_roots(store, role))
        for name, manifest in sorted(versions(store, role).items())
        if name in withheld and (waiting := _waits(store, role, manifest)) is not None
    ]


def waiting_refusal(waiting: Iterable[Waiting], *, on: str) -> tuple[str, str] | None:
    """Why no new run is measured on the version ``on`` before others' checks; or ``None``.

    A practice version holds nothing up. The version ``on`` itself is not among those waiting: its
    own check is asked for before this.
    """
    held = [w for w in waiting if w.manifest.practice is None]
    if not held:
        return None
    named = ", ".join(w.manifest.version[:_PREFIX] for w in held)
    said = (
        f"no blind check is recorded for {named}, beside the version {on[:_PREFIX]}, and one can "
        "still be made: a run withholds every version of its role, and no check of a version may "
        f"be made once a run names it, so the check of {named} comes first"
    )
    until = "; ".join(dict.fromkeys(w.until for w in held if w.until is not None))
    if until:
        said += f". A person puts this right before it: {until}"
    return "held_out_unchecked", said


def _roots_unread_words(walk: _Walk, said: str) -> str:
    """Which run roots a look could not read, and what a person does about each kind."""
    parts = []
    if walk.missing:
        gone = ", ".join(str(root) for root in walk.missing)
        parts.append(
            f"the run root {gone} is not there: a person puts it back as it was, with the runs it "
            "held (a root that is gone may have held a run on the version, so making an empty "
            "one in its place is a person's deliberate act, after looking)"
        )
    if walk.unread:
        unread = ", ".join(str(root) for root in walk.unread)
        parts.append(
            f"{unread} holds a link to a directory, which a look does not follow, "
            "or a directory inside a run that looks like a run, which a look does not read: a "
            "person replaces the link with the directory it names, or moves the inner run to a "
            "place of its own beneath a run root"
        )
    return (
        "; ".join(parts) + f". Until then a run on the version {said} cannot be ruled out, so "
        "no check or import of it is made; the harness never drops a root from the run roots"
    )


def _check_refusal(
    store: Path, role: Role, version: str, *, new_run: bool
) -> tuple[str, str] | None:
    """Why a measured run on ``version`` may not be made for want of its blind check; or ``None``.

    A version is measured only once its held-out tier's check is recorded: what the check
    flagged is left out of every held-out figure, so a version with no record, or one whose
    record does not read as the version's, has no held-out figure, and no run on it is
    measured (``held_out_unchecked``, or the record's own reason).

    A ``new_run`` is also told whether the check may still be made. A run that goes on is not:
    it is itself what leaves its version no check.
    """
    from physgate.evaluation.tiers.checks import CheckError, read_check

    try:
        record = read_check(store, role, version, manifest=versions(store, role)[version])
    except CheckError as exc:
        reason = str(exc.context.get("refused_because", "check_record_unreadable"))
        return reason, str(exc)
    if record is None:
        said = (
            f"the version {version[:_PREFIX]} the run is on has no record of its blind check: a "
            "held-out tier nobody checked is not scored, so no run on it is measured"
        )
        if not new_run:
            return "held_out_unchecked", said
        try:
            more = no_check_any_more(store, role, version)
        except Exception as exc:  # noqa: BLE001 - the version is unchecked, whatever this look met
            why = type(exc).__name__
            if isinstance(exc, PerRoleError):
                why = str(exc.context.get("refused_because", why))
            more = f"whether one may still be made cannot be told ({why})"
        if more is None:
            more = "no check may be made after a run on it, so the check is made first"
        return "held_out_unchecked", f"{said}; and {more}"
    return None


def _inside_a_run(run_dir: Path, roots: Sequence[Path]) -> bool:
    """Whether a directory between ``run_dir`` and the run root it lies beneath holds a run.

    A run's configuration, or a decomposition's parameters record of any kind: the walk passes
    over what a decomposition put in its directory, so a run is never made inside one.
    """
    for root in roots:
        if not run_dir.is_relative_to(root):
            continue
        for parent in run_dir.parents:
            if parent == root or not parent.is_relative_to(root):
                break
            if (parent / RUN_RECORD).is_file() or os.path.lexists(parent / PARAMS_RECORD):
                return True
    return False


def version_refusal(
    config: RunConfig, run_dir: Path | None, *, new_run: bool = False
) -> tuple[str, str] | None:
    """Why a measured run with held-out roots may not start or go on: a reason and its words.

    In order: a held-out entry in no tier-set store; a protected tier whose bytes are not the
    digest the run recorded (``tier_digest`` recomputed now); a tier whose version is not what
    its manifest says, or whose manifest names another digest; a brief in no version of the
    stores the run names, or in several; that version marked exposed by the register, freshly
    scanned; that version with no record of its blind check, or one that does not read as its
    own; a run directory beneath none of the role's run roots; the pre-run scan of the
    version's two protected tiers; and, for a ``new_run``, another version it withholds that has no
    blind check and could still get one, which the run would end for good (:func:`waiting_refusal`).
    Nothing but a digest's prefix is said, and to a ``new_run`` whether a check may still be made,
    which may name a run root or a check record: never a task id or content. ``None`` if the run
    may go on.
    """
    try:
        return _version_refusal(config, run_dir, new_run=new_run)
    except Exception as exc:  # noqa: BLE001 - anything unchecked is a refusal, never a pass
        reason = exc.context.get("refused_because") if isinstance(exc, PerRoleError) else None
        return reason or "register_unreadable", (
            f"the run's tier version cannot be checked: {type(exc).__name__}"
        )


def _version_refusal(
    config: RunConfig, run_dir: Path | None, *, new_run: bool
) -> tuple[str, str] | None:
    for entry in config.held_out:
        if not role_roots((entry,)):
            return "held_out_outside_a_store", (
                "a measured run's held-out roots lie in a tier-set store, and one of this "
                "run's lies in none"
            )
    if len(config.held_out_sha256) != len(config.held_out):
        return "tier_changed", "the run records no digest for its held-out roots"
    tiers: dict[str, tuple[Path, Role, str, str, str]] = {}
    for entry, recorded in zip(config.held_out, config.held_out_sha256, strict=True):
        found = _protected_tier_of(_resolved(entry))
        if found is None:
            continue
        if tier_digest(_resolved(entry)) != recorded:
            return "tier_changed", (
                f"a protected tier is no longer the bytes the run recorded ({recorded[:_PREFIX]})"
            )
        tiers[entry] = (*found, recorded)
    for store, owner, version, tier, recorded in tiers.values():
        try:
            manifest = read_version(role_root(store, owner) / version)
        except PerRoleError:
            return "version_unknown", (
                f"the tier the run recorded as {recorded[:_PREFIX]} is in no version of the store"
            )
        if manifest.tier(tier).sha256 != recorded:
            return "version_unknown", (
                f"no version's manifest names the tier the run recorded as {recorded[:_PREFIX]}"
            )
    on: list[tuple[Path, Role, str]] = []
    for store, role in role_roots(tuple(config.held_out)):
        on += [(store, role, v) for v in _versions_with_brief(store, role, config.brief_sha256)]
    if not on and any(
        _versions_with_brief(store, role, config.brief_sha256, alone=True)
        for store, role in role_roots(tuple(config.held_out))
    ):
        return "given_the_brief_alone", (
            "a measured run is given what a session is given for a task, its values with its "
            "brief, and this run's brief is a task's brief alone"
        )
    if not on:
        return "brief_in_no_version", (
            "a measured run naming a tier-set store is given a task of one of its versions, and "
            "this run's brief is in none"
        )
    if len(on) > 1:
        return "brief_in_several_versions", (
            f"the run's brief is in {len(on)} versions, so which it is on cannot be told"
        )
    ((store, role, version),) = on
    if version in exposed_versions(store, role):
        return "version_exposed", (
            f"the version {version[:_PREFIX]} the run is on has been seen; it is no measurement "
            "until a new version is generated"
        )
    unchecked = _check_refusal(store, role, version, new_run=new_run)
    if unchecked is not None:
        return unchecked
    roots = run_roots(store, role)
    if run_dir is None or not any(run_dir.resolve().is_relative_to(r) for r in roots):
        return "run_outside_run_roots", (
            "the run's directory lies beneath none of the role's run roots, where the register "
            "finds every run"
        )
    if _inside_a_run(run_dir.resolve(), roots):
        return "run_inside_a_run", (
            "the run's directory lies inside another run's directory, where a scan may not reach "
            "it; a measured run is made beside the others"
        )
    named = {
        tier: entry
        for entry, (s, r, v, tier, _) in tiers.items()
        if (s, r, v) == (store, role, version)
    }
    scanned = _scan_refusal(config, run_dir, role_root(store, role) / version, named)
    if scanned is not None or not new_run:
        return scanned
    return waiting_refusal(checks_ended_by(config.held_out, run_dir), on=version)


def run_roots_refusal(config: RunConfig, run_dir: Path | None) -> tuple[str, str] | None:
    """Why a measured run does not withhold whole the run roots every run on its stores must.

    The earlier runs on a store lie under its roles' run roots, each with every canary of the
    store in its record, the plan and specifications written from its brief, and its answer. A
    measured run withholds whole, in ``withheld_whole``, exactly the run roots of every role's
    root in each store it names, its own role's or another's, spelt as the run-roots logs hold
    them: all of them
    (``run_root_not_withheld``), and nothing else (``withheld_whole_not_a_run_root``). Its
    sessions reach only their own worktree inside them, so its directory lies strictly inside a
    run root, never at one (``run_dir_is_a_run_root``). Only counts are said, never a path.
    ``None`` if the run may go on.
    """
    try:
        return _run_roots_refusal(config, run_dir)
    except Exception as exc:  # noqa: BLE001 - anything unchecked is a refusal, never a pass
        reason = exc.context.get("refused_because") if isinstance(exc, PerRoleError) else None
        return reason or "register_unreadable", (
            f"the run roots the run must withhold cannot be read: {type(exc).__name__}"
        )


def _spelt_as_its_real_path(path: Path) -> bool:
    """Whether ``path`` is its real path (no linked part) and spelt as the disk spells each part.

    Raises:
        OSError: a directory on the way cannot be listed, so the spelling cannot be judged.
    """
    return os.path.realpath(path) == os.path.normpath(path) and spelt_as_on_disk(path)


def _run_roots_refusal(config: RunConfig, run_dir: Path | None) -> tuple[str, str] | None:
    registered: set[str] = set()
    for store in sorted({store for store, _ in role_roots(tuple(config.held_out))}):
        # Every role's root in the store, named or not: its runs lie on the same store.
        for role in get_args(Role):
            if os.path.lexists(role_root(store, role)):
                registered |= {str(root) for root in run_roots(store, role)}
    # As it is on disk, or a session's hooks would match another spelling than the layer's: one
    # registered before the rule, or renamed since, refuses the run until it is registered anew.
    wrong = [root for root in registered if not _spelt_as_its_real_path(Path(root))]
    if wrong:
        return "run_root_not_spelt_as_on_disk", (
            f"{len(wrong)} of the run roots of the stores the run names are not their real path "
            "spelt as the disk spells it (another case, or a linked parent), and no command "
            "retires a run root's line, so measured runs on the store wait for a person to "
            "correct the register"
        )
    given = set(config.withheld_whole)
    missing = registered - given
    if missing:
        return "run_root_not_withheld", (
            f"the run does not withhold whole {len(missing)} of the run roots of the stores it "
            "names, where the earlier runs on them lie: a measured run withholds each of them "
            "whole, spelt as the run roots record it"
        )
    other = given - registered
    if other:
        return "withheld_whole_not_a_run_root", (
            f"{len(other)} of the roots the run withholds whole are no run root of a store it "
            "names: a measured run withholds whole the run roots of its stores, and nothing else"
        )
    if run_dir is not None and str(run_dir.resolve()) in registered:
        return "run_dir_is_a_run_root", (
            "the run's directory is itself a run root, so its sessions would have no place of "
            "their own inside the root they withhold whole; a measured run is made inside one"
        )
    # As the roots are: a directory typed in another case would spell its sessions' worktrees
    # so, and the hooks, which match the spelling, would refuse nearly every command of theirs.
    if run_dir is not None and not spelt_as_on_disk(run_dir.resolve()):
        return "run_dir_not_spelt_as_on_disk", (
            "the run's directory is not spelt as the disk spells it (another case), so its "
            "sessions' places would be spelt otherwise than the run roots that hold them; a "
            "measured run is named as its directory is on disk"
        )
    return None


#: The places in a run's directory its sessions work in: the modules' worktrees (each module's
#: work is committed from its own) and the sessions' own directories. No review root lies there.
RUN_SESSION_PLACES = ("worktrees", "sessions")


def review_root_refusal(
    run_dir: Path | None, review_root: Path | None, *, reviewing: bool
) -> tuple[str, str] | None:
    """Why a run's reviews would lie where a later session on its stores could read them.

    A review leaves under its review root the packet it reads (the brief, the specification, the
    answer), the reviewer's own record, and the place apart with the key that maps every label
    back. A measured run's directory lies strictly inside a run root of its stores, and every
    measured run on them and every raw session withholds those roots whole. So its reviews are
    withheld with it when its review root lies strictly inside that directory, where both really
    are (``review_root_outside_the_run``), and not in its worktrees or session directories
    (``review_root_in_a_session_place``). Then every review root of the stores' measured runs
    lies in their run roots. Nothing but the run roots is withheld whole, and no register of
    review roots is needed. ``reviewing``: the run is about to review (at run and resume), so a
    root not shown refuses it (``review_root_not_shown``); at decompose none is shown where the
    plan is not reviewed. Only what the root is is said, never a path. ``None`` if the run may go
    on.
    """
    if review_root is None:
        if not reviewing:
            return None
        return "review_root_not_shown", (
            "the run is about to review and no review root was shown, so where its reviews leave "
            "the brief and the answer cannot be judged"
        )
    place = os.path.realpath(review_root)
    run = None if run_dir is None else os.path.realpath(run_dir)
    if run is None or not place.startswith(run.rstrip("/") + "/"):
        return "review_root_outside_the_run", (
            "the run's review root lies outside its own run directory, so a later session on its "
            "stores could read what its reviews leave there (each packet with the brief and the "
            "answer, each reviewer's record, the key for labels): a measured run reviews inside "
            "its own run directory, which the run roots withhold whole"
        )
    if any(
        place == inner or place.startswith(inner + "/")
        for inner in (os.path.join(run, name) for name in RUN_SESSION_PLACES)
    ):
        return "review_root_in_a_session_place", (
            "the run's review root lies in its worktrees or its session directories, where a "
            "module's work is committed from and a session's own files lie: a measured run "
            "reviews beside them in its run directory"
        )
    return None
