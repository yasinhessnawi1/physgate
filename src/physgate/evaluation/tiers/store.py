"""The tier-set store: every version of every role's tiers, outside the repository.

::

    <store>/
      <role>/                    the role's protected root, withheld from its authoring sessions
        withheld/                withheld from every run that names a tier of the store
          pool/                  the round's tasks that hold, and its sessions' provenance
          author/, check/        the authoring and blind-check sessions' streams
        work/                    the blind check's work while it runs, its copy of the
                                 held-out tasks included; withheld from every run
        <version>/               one round's three tiers, named by its manifest's id
          tierset.json           the manifest: counts and digests only
          provenance.json        the round's sessions: ids, ends, spend and stream digests
          visible/<task>/…       read by implementers
          validation/<task>/…    protected, as held out is; SHA256SUMS and canaries.json
          held_out/<task>/…      protected; SHA256SUMS and canaries.json
        <version>.check.json     the version's blind check: counts and digests, written once,
                                 beside the version since a version is never written again

**A run that names anything under a role's root withholds all of it that is protected.** The
authoring sessions' streams hold every task they wrote, the blind check's hold the held-out
tasks it was given, and the pool holds tasks that become held-out ones; none carries a canary.
So they lie under one root per role, ``withheld/``. A run that names anything under
``<store>/<role>``, the role's root itself or the store, must name among the roots its sessions
withhold (the run's ``held_out``), where every layer of the protection refuses them: that
withheld root (:func:`withheld_refusal`), and the validation and held-out tiers of every
version under the role's root, older ones too (:func:`protected_tier_refusal`). A tier the run
does not withhold is read by its sessions with no canary of the run's to show it. Each such
entry is spelt as the filesystem spells it (:func:`spelling_refusal`), so the spelling every
layer is given is the one on disk, whatever case the volume ignores.

**The blind check works inside the store.** Its session reads a copy of the held-out tasks,
with no canary, so it works in a directory of its own under ``<store>/<role>/work/``
(:func:`work_root`): its session withholds all of the role's root but that directory, where
its worktree is, and every other role's root (:func:`check_roots`); its tools write nowhere
in the store but that directory. Every run that names anything under the role's root
withholds the work root
(:func:`work_refusal`). A run whose entry lies above the store withholds all of it, the
check's work included.

**Both are made with the role's root** (:func:`make_role_root`), so a run withholds places
that are there before any check works in one.

**Anything out of place is a leftover.** An entry directly in a role's root that is not a
version, the withheld root, the work root, a version being written or a record of work, and
an entry in a version beside its manifest, provenance record and tiers, is withheld by no
run: a session's copy of a task dropped there would be read. It refuses a run as work left
(an authoring or blind-check session withholds it with the rest of the store).

**Work out of the role's root is a leftover too.** An author's tasks before they are pooled,
and the blind check's copy of the held-out tasks, lie outside every protected root while their
session runs; a record ``<name>.working`` in the role's root says so until the work is kept
inside it and removed. While such a record stands, nothing starts on the store
(:func:`leftovers`).

**A version is written once.** The split writes it into a fresh temporary directory beside
it (``.version-<random>``) and renames that into place last, once its tiers, its provenance
record and its manifest are whole: a look at the role's root finds a version whole, or not
at all. A version already there is never written again (:func:`write_version`).

**The pool never outlives the split.** It holds tasks that will be held out and validation
ones, without their canaries, which are given at the split, so a session that read it would
see future held-out work and nothing would detect it. The split marks it spent
(``pool.spent``) before the version's rename and removes it after; the tasks the draw did
not take go with it. While a pool or a temporary version is in a store, no run that names
the store starts, and no authoring or blind-check session either, except an author adding to
its own role's pool, which its session withholds (:func:`leftovers`).
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import secrets
import shutil
import stat
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.tiers.authoring import (
    PER_TIER,
    TIERS,
    AuthoringError,
    _open_chain,
    _write_whole,
    split,
)
from physgate.evaluation.tiers.manifest import (
    MANIFEST_NAME,
    PROVENANCE_NAME,
    VERSION_HOLDS,
    VERSION_NAME,
    TierSet,
    brief_digest,
    make_tierset,
    manifest_bytes,
    read_version,
    record_refusal,
    requirements_digest,
    tier_record,
)
from physgate.evaluation.tiers.task import Role
from physgate.orchestrator.dispatch import _seconds, process_rows
from physgate.orchestrator.processes import ProcessTableError, command_of
from physgate.orchestrator.session_files import FileRefused, read_beneath

#: The one root per role that holds what sessions wrote: the pool and the sessions' streams.
WITHHELD = "withheld"
POOL = "pool"
#: What the pool is called once the split has drawn from it, until it is removed.
SPENT_POOL = "pool.spent"
#: What a version is called while it is written, before it is whole and has its name.
TEMPORARY = ".version-"
AUTHOR_EVIDENCE = "author"
CHECK_EVIDENCE = "check"
#: The root under a role's root where the blind check works while it runs.
WORK = "work"
#: The file the macOS Finder leaves in a folder it was shown.
FINDER_FILE = ".DS_Store"
#: What a record of a session's work out of the role's root ends with: ``author.working``,
#: ``check.working``.
WORKING = ".working"
#: The folders directly under a role's root that hold what sessions wrote. No canary list
#: the harness writes lies in one.
SESSION_FOLDERS = frozenset({WITHHELD})
#: Why a store refuses a run or a session, counted: what only a split in progress holds, and
#: work a session has out of the role's root.
LEFT = ("pool_left", "temporary_version_left", "work_left")
#: The tiers of every version a run withholds once it names anything under the role's root.
PROTECTED = ("validation", "held_out")


def role_root(store: Path, role: Role) -> Path:
    """A role's protected root: its pool, its sessions' streams and its versions."""
    return store / role


def withheld_root(store: Path, role: Role) -> Path:
    """The root under which a role's pool and sessions' streams lie, withheld from every run."""
    return role_root(store, role) / WITHHELD


def pool_dir(store: Path, role: Role) -> Path:
    """Where a role's tasks that hold wait until the tiers are cut."""
    return withheld_root(store, role) / POOL


def author_evidence(store: Path, role: Role) -> Path:
    """Where the role's authoring sessions' streams are kept."""
    return withheld_root(store, role) / AUTHOR_EVIDENCE


def check_evidence(store: Path, role: Role) -> Path:
    """Where the role's blind-check sessions' streams are kept."""
    return withheld_root(store, role) / CHECK_EVIDENCE


def work_root(store: Path, role: Role) -> Path:
    """Where the role's blind check works while it runs: inside the store, withheld by runs."""
    return role_root(store, role) / WORK


def make_role_root(root: Path) -> Path:
    """Make a role's root ``root``, with its withheld root and its work root; ``root``.

    Both are made with the role's root, before any session or run can name it, so a run that
    withholds them withholds directories that are there, never a path that is not there yet:
    a check started while a run is live works in a place the run's sandbox already denies.
    What is there already is left as it is.
    """
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in (WITHHELD, WORK):
        (root / name).mkdir(mode=0o700, exist_ok=True)
    return root


class WorkRootHeld(Exception):  # noqa: N818 - a state, not a fault
    """Another session's place in the role's work root is held: nothing may be made beside it.

    Its words, when it has any, say which session still runs there.
    """


class WorkRootUnlockable(Exception):  # noqa: N818 - a state of the volume, not a fault here
    """The work root's volume refuses the lock that holds it: nothing may be made there."""


_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
#: Where a round's protected trials lie beneath the role's withheld root, and the start of each
#: trial's directory's name in the work root (``baseline-<round>-<name>``).
BASELINE_DIR = "baseline"
#: Inside a trial's directory: the session's own place (the harness's directory lies beside it).
PLACE = "place"
#: The directory of a session's own files inside its place (a blind check's place is its work).
SESSION_DIR = "session"
#: The file the raw arm writes there when it spawns the session: its pid, start time and id.
PROCESS_FACTS = "process.json"
#: More than any process facts the raw arm writes; a larger file is not its.
FACTS_LIMIT = 4096


def _place_of(entry: str) -> tuple[str, ...]:
    """The names from the work root down to the session's place in its ``entry``."""
    return (entry, PLACE) if entry.startswith(f"{BASELINE_DIR}-") else (entry,)


def _facts(root: Path, place: tuple[str, ...]) -> dict[str, Any] | str:
    """The process facts the raw arm wrote in ``place``'s session directory, or why none are read.

    Exactly the file the raw arm writes, opened as every harness file in a session's place is
    (:func:`.orchestrator.session_files.open_beneath`): no link followed on the way, no wait on a
    named pipe, a regular file with one link only, read once and bounded.
    """
    names = (*place, SESSION_DIR, PROCESS_FACTS)
    try:
        found = json.loads(read_beneath(root, names, limit=FACTS_LIMIT))
    except FileRefused as exc:
        return f"its process facts cannot be read ({exc})"
    except ValueError:
        return "its process facts are not a record"
    if not isinstance(found, dict):
        return "its process facts are not a record"
    pid, started, sid = found.get("pid"), found.get("started"), found.get("session_id")
    if not (isinstance(pid, int) and pid > 1 and isinstance(started, str) and isinstance(sid, str)):
        return "its process facts do not name a process"
    return {"pid": pid, "started": started, "session_id": sid}


#: How far apart, in seconds, two readings of one process's start time may lie and still be one
#: start: ``ps`` derives it from the boot time on Linux, which moves when the clock is adjusted.
START_TOLERANCE_S = 5.0


def _near(lstart: str, started: str) -> bool:
    """Whether two start times ``ps`` printed are one start, within :data:`START_TOLERANCE_S`."""
    at, since = _seconds(lstart), _seconds(started)
    if at is None or since is None:
        return lstart == started
    return abs(at - since) <= START_TOLERANCE_S


def _session_runs(pid: int, started: str, session_id: str) -> bool | None:
    """Whether anything of the session the facts name runs: ``None`` if that cannot be told.

    The session was spawned leading a process group and a session (in the POSIX sense) of its
    own, each with its pid as id. It runs while its leader does, or while any other process is in
    its group or its session: the Bash tool's commands leave the group but not the session, and
    no process older than the session can be in either. The process at the leader's pid is the
    leader when its start time is the recorded one (within :data:`START_TOLERANCE_S`), or, when
    the clock was stepped or the time zone changed since, when its command line carries the
    session's id; otherwise that pid was reused and the process there is not counted, but the
    group and the session are still looked through for anything of the session's left there.
    A known limit: a descendant that called ``setsid`` (a session and a group of its own) is
    found by neither.
    """
    rows = process_rows()
    if rows is None:
        return None
    for p, _pgid, state, lstart in rows:
        if p != pid or state.startswith("Z"):
            continue
        if _near(lstart, started):
            return True
        try:
            line = command_of(pid)
        except ProcessTableError:
            return None
        if line is not None and session_id in line.split():
            return True
    for p, pgid, state, _lstart in rows:
        if p == pid or state.startswith("Z"):
            continue
        if pgid == pid:
            return True
        with contextlib.suppress(OSError):
            if os.getsid(p) == pid:
                return True
    return False


def _left_sessions(store: Path, role: Role) -> Iterator[tuple[bool | None, str]]:
    """Each session's place in the role's work root: whether it runs (``None``: unknown), in words.

    Every place there that has a session directory is looked at: the raw arm wrote there, when it
    spawned the session, its pid, the start time ``ps`` gave it and its session id. The session
    runs while its leader or any process of its group or session does (:func:`_session_runs`),
    never merely a reused pid. Facts that are missing or cannot be read, and a process table that
    cannot be read, are no answer: unknown, never "it has ended".
    """
    root = work_root(store, role)
    try:
        entries = sorted(os.listdir(root))
    except FileNotFoundError:
        return
    for entry in entries:
        place = _place_of(entry)
        where = "/".join(place)
        if not os.path.lexists(os.path.join(root, *place, SESSION_DIR)):
            continue
        facts = _facts(root, place)
        if isinstance(facts, str):
            yield (
                None,
                (
                    f"whether the session at {where} in the role's work root still runs cannot be "
                    f"told: {facts}"
                ),
            )
            continue
        runs = _session_runs(facts["pid"], facts["started"], facts["session_id"])
        if runs is None:
            yield (
                None,
                (
                    f"whether the session at {where} in the role's work root (pid {facts['pid']}) "
                    "still runs cannot be told: the process table could not be read"
                ),
            )
        elif runs:
            yield (
                True,
                f"the session at {where} in the role's work root (pid {facts['pid']}) still runs",
            )


def living_session(store: Path, role: Role) -> str | None:
    """Words naming a session in the role's work root that runs or may run, or ``None``.

    For the holder of the work root, before it makes anything there: a session an earlier runner
    left running (that runner killed outright, its lock gone with it), or one whose facts or the
    process table cannot be read (:func:`_left_sessions`), refuses. ``None``: none there runs.

    The facts lie in the session's own directory, which neither layer lets the session write;
    the runner keeps no copy of them elsewhere.
    """
    return next((words for runs, words in _left_sessions(store, role) if runs is not False), None)


def running_session(store: Path, role: Role) -> str | None:
    """Words naming a session in the role's work root that is known to run still, or ``None``.

    For a round's or a check's start, where any entry left in the work root is refused already
    as work left (:func:`leftover_refusal`): a session known to run there is said first, as such.
    """
    return next((words for runs, words in _left_sessions(store, role) if runs), None)


@contextlib.contextmanager
def holding_work_root(store: Path, role: Role) -> Iterator[None]:
    """The role's work root, held for one session's place in it while the body runs.

    A baseline trial and a blind check each make a place of their own in the work root, with a
    copy of protected tasks, while a session works there; one made while the other's session
    lives is an entry that session's install never saw. Each makes its place only while it holds
    the root and holds it until its place is out: a lock on the root's directory, released on
    every way out of the body and by the kernel when the process ends, so it never outlives
    the runner that took it. A session that does (its runner killed outright) is found by its
    process facts once the lock is taken (:func:`living_session`), and refuses as a held root.

    Raises:
        WorkRootHeld: the work root is held already, or a session left in it still runs;
            nothing is made.
        WorkRootUnlockable: the volume refuses the lock call itself; nothing is made.
    """
    make_role_root(role_root(store, role))
    fd = os.open(work_root(store, role), _DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise WorkRootHeld from None
        except OSError as exc:
            raise WorkRootUnlockable(exc.strerror or repr(exc)) from None
        living = living_session(store, role)
        if living is not None:
            raise WorkRootHeld(living)
        yield
    finally:
        os.close(fd)


def check_roots(store: Path, role: Role, work: Path) -> list[Path]:
    """What a blind check's session working in ``work`` withholds: the store but ``work``.

    Every entry directly under the store but the role's root (every other role's root), every
    entry directly under the role's root but the work root (every version whole, its
    manifest, provenance record and visible tier included), the role's withheld root whether
    it is there yet or not, and every entry in the work root but ``work``, another check's
    work. A blind check reads no task but the copy it is given, and changes nothing in the
    store.

    Raises:
        OSError: the store, the role's root or its work root cannot be listed.
    """
    root, works = role_root(store, role), work_root(store, role)
    others = sorted(os.listdir(store)) if os.path.lexists(store) else []
    top = sorted(os.listdir(root)) if os.path.lexists(root) else []
    beside = sorted(os.listdir(works)) if os.path.lexists(works) else []
    places = {store / name for name in others if name != role}
    places |= {root / name for name in top if name != WORK} | {withheld_root(store, role)}
    places |= {works / name for name in beside if name != work.name}
    return sorted(places)


def check_root_refusal(
    store: Path, role: Role, work: Path, held_out: tuple[str, ...]
) -> tuple[str, str] | None:
    """Why a blind check's session withholding ``held_out`` may not start; ``None`` if none.

    Every place :func:`check_roots` names is withheld by a root in ``held_out``, resolved
    (``role_root_entry_not_withheld``); a role's root that cannot be listed refuses
    (``store_unreadable``).
    """
    try:
        places = check_roots(_resolved(str(store)), role, work)
    except OSError as exc:
        return "store_unreadable", (
            f"the role's root in {store} cannot be listed ({exc}), so what the check's session "
            "must withhold cannot be ruled out"
        )
    missing = _missing([_resolved(entry) for entry in held_out], places)
    if not missing:
        return None
    return "role_root_entry_not_withheld", (
        f"the check's session does not withhold {len(missing)} place(s) under the role's root "
        f"({', '.join(missing)}); it withholds all of it but its own work"
    )


def version_dir(store: Path, role: Role, version: str) -> Path:
    """Where one version of a role's tiers lies."""
    return role_root(store, role) / version


def is_visible_tier(path: Path) -> bool:
    """Whether ``path`` is a version's visible tier, judged by its place alone."""
    return (
        path.name == "visible"
        and VERSION_NAME.fullmatch(path.parent.name) is not None
        and path.parent.parent.name in get_args(Role)
    )


def _resolved(entry: str) -> Path:
    """A held-out entry as every check here judges it: absolute, normalised, links followed."""
    return Path(entry).resolve(strict=False)


def _role(name: str) -> Role | None:
    """The role a directory's name names, in any case; ``None`` if none."""
    return {role.casefold(): role for role in get_args(Role)}.get(name.casefold())


def _of_a_role_root(name: str) -> bool:
    """Whether an entry called ``name`` lies only in a role's root: by its name alone."""
    folded = name.casefold()
    return (
        VERSION_NAME.fullmatch(folded) is not None
        or folded == WITHHELD
        or folded.startswith(TEMPORARY)
        or folded.endswith(WORKING)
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


def _named_role_roots(path: Path) -> list[tuple[Path, Role]]:
    """The store and role of every role's root ``path`` lies in, is, or (as a store) holds.

    ``path`` is resolved. It lies in a role's root when a part of it is named as a role, in
    any case, and the part after it is one only a role's root holds (a version, the withheld
    root, a version being written, a record of work), or that part holds one on disk; the
    right-most such part is taken, so a store whose own path happens to hold such a pair is
    still found. ``path`` names a store when a directory under it, named as a role, holds one.
    """
    parts = path.parts
    for at in range(len(parts) - 1, 0, -1):
        role = _role(parts[at])
        if role is None:
            continue
        here = Path(*parts[: at + 1])
        below = parts[at + 1] if at + 1 < len(parts) else None
        if (below is not None and _of_a_role_root(below)) or _holds_a_role_root_s(here):
            return [(Path(*parts[:at]), role)]
    found: list[tuple[Path, Role]] = []
    if os.path.isdir(path):
        try:
            names = sorted(os.listdir(path))
        except OSError:
            # What it holds cannot be ruled out, so it is taken as a store of every role:
            # the leftover check then refuses it as unreadable.
            return [(path, role) for role in get_args(Role)]
        for name in names:
            role = _role(name)
            if role is not None and _holds_a_role_root_s(path / name):
                found.append((path, role))
    return found


def role_roots(held_out: tuple[str, ...]) -> list[tuple[Path, Role]]:
    """The store and role of every role's root an entry names: lies in, is, or holds.

    Each entry is resolved once (:func:`_resolved`) and only its resolved form is judged: a
    run naming ``<store>/<role>/<version>``, a tier of it or anything beneath, the withheld
    root, the role's root itself or the store, however spelt (``.``, ``..``, a trailing slash,
    a link, another case of the role's name), names that role's root
    (:func:`_named_role_roots`). Fail closed: such an entry is never read as naming nothing.
    """
    found: dict[tuple[str, str], tuple[Path, Role]] = {}
    for entry in held_out:
        for store, role in _named_role_roots(_resolved(entry)):
            found[(str(store), role)] = (store, role)
    return [found[key] for key in sorted(found)]


def _withholds(named: Path, place: Path) -> bool:
    """Whether a run withholding ``named`` withholds ``place``: the same or beneath it.

    Compared as spelt: an entry spelt otherwise than on disk is refused before this counts
    for anything (:func:`spelling_refusal`), so no case is taken for another.
    """
    one, other = str(place), str(named).rstrip("/")
    return one == other or one.startswith(other + "/")


def _judged(
    held_out: tuple[str, ...], also: Sequence[tuple[Path, Role]]
) -> tuple[list[Path], list[tuple[Path, Role]]]:
    """Every entry resolved, and every role's root to judge: those named, and ``also``."""
    roots = {(str(store), role): (store, role) for store, role in role_roots(held_out)}
    for given, role in also:
        store = _resolved(str(given))
        roots[(str(store), role)] = (store, role)
    return [_resolved(entry) for entry in held_out], [roots[key] for key in sorted(roots)]


def _missing(named: Sequence[Path], places: Sequence[Path]) -> list[str]:
    """Every place in ``places`` that no root in ``named`` withholds, as text, sorted."""
    return sorted(str(p) for p in places if not any(_withholds(root, p) for root in named))


def withheld_refusal(
    held_out: tuple[str, ...], *, also: Sequence[tuple[Path, Role]] = ()
) -> tuple[str, str] | None:
    """Why a run withholding ``held_out`` may not start: a counted reason and its words.

    Every role's root the run names (:func:`role_roots`), and each of ``also``, asks for that
    role's withheld root among the run's roots: one of them, resolved, is that root or holds
    it; ``None`` if each is there.
    """
    named, roots = _judged(held_out, also)
    missing = _missing(named, [withheld_root(store, role) for store, role in roots])
    if not missing:
        return None
    return "withheld_root_not_named", (
        f"the run names a tier of a store but not {len(missing)} withheld root(s) of it "
        f"({', '.join(missing)}), which hold the sessions' streams and the pool: tasks that are "
        "held-out ones, with no canary; a run withholds them with the tier"
    )


def work_refusal(held_out: tuple[str, ...]) -> tuple[str, str] | None:
    """Why a run withholding ``held_out`` may not start: a counted reason and its words.

    Every role's root the run names (:func:`role_roots`) asks for that role's work root
    (:func:`work_root`) among the run's roots: one of them, resolved, is that root or holds
    it; ``None`` if each is there. The blind check's session is not held to this: its
    worktree lies there.
    """
    named, roots = _judged(held_out, ())
    missing = _missing(named, [work_root(store, role) for store, role in roots])
    if not missing:
        return None
    return "work_root_not_named", (
        f"the run names a store's role but not {len(missing)} work root(s) of it "
        f"({', '.join(missing)}), where a blind check works with a copy of the held-out "
        "tasks, with no canary; a run withholds it with the tiers"
    )


def protected_tier_refusal(
    held_out: tuple[str, ...], *, also: Sequence[tuple[Path, Role]] = ()
) -> tuple[str, str] | None:
    """Why a run withholding ``held_out`` may not start: a counted reason and its words.

    Every role's root the run names (:func:`role_roots`), and each of ``also``, asks for the
    validation and held-out tiers of every version under it, as the role's root lists them
    on disk, among the run's roots; ``None`` if each is there. A role's root that cannot be
    listed refuses (``store_unreadable``): a version under it cannot be ruled out.
    """
    named, roots = _judged(held_out, also)
    places: list[Path] = []
    for store, role in roots:
        root = role_root(store, role)
        try:
            names = os.listdir(root) if os.path.lexists(root) else []
        except OSError as exc:
            return "store_unreadable", (
                f"the role's root {root} cannot be listed ({exc}), so a version under it, "
                "whose tiers the run would have to withhold, cannot be ruled out"
            )
        places += [
            root / name / tier
            for name in names
            if VERSION_NAME.fullmatch(name.casefold())
            for tier in PROTECTED
        ]
    missing = _missing(named, places)
    if not missing:
        return None
    return "protected_tier_not_named", (
        f"the run names a store's role but not {len(missing)} protected tier(s) under it "
        f"({', '.join(missing)}): every version's validation and held-out tiers there, older "
        "ones too, are withheld with what the run names, or its sessions read them with no "
        "canary of the run's to show it"
    )


def spelt_as_on_disk(path: Path) -> bool:
    """Whether every part of ``path`` that exists is spelt as its directory lists it.

    The rule every root a run withholds is held to (:func:`spelling_refusal`), and any other
    place withheld by its name: on a volume that ignores case, another case names the same
    place, and a name-matched protection given one spelling may not match the other.

    Raises:
        OSError: a directory on the way cannot be listed, so the spelling cannot be judged.
    """
    here = Path(path.anchor)
    for part in path.parts[1:]:
        if not os.path.lexists(here / part):
            return True
        if part not in os.listdir(here):
            return False
        here = here / part
    return True


def spelling_refusal(
    held_out: tuple[str, ...], *, also: Sequence[tuple[Path, Role]] = ()
) -> tuple[str, str] | None:
    """Why a run withholding ``held_out`` may not start: a counted reason and its words.

    Once the run names a role's root (:func:`role_roots`), or ``also`` gives one, every entry
    is spelt, resolved, as the filesystem spells each part of it that exists; ``None`` if so.
    On a volume that ignores case another case reaches the same files, but whether every
    layer of the protection refuses a root named so is not shown, so it is refused here.
    """
    named, roots = _judged(held_out, also)
    if not roots:
        return None
    wrong: list[str] = []
    for path in named:
        try:
            if not spelt_as_on_disk(path):
                wrong.append(str(path))
        except OSError as exc:
            wrong.append(f"{path} (cannot be judged: {exc})")
    if not wrong:
        return None
    return "held_out_not_spelt_as_on_disk", (
        f"{len(wrong)} root(s) the run withholds are not spelt as the filesystem spells them "
        f"({', '.join(sorted(wrong))}); name each as it is on disk, so every layer of the "
        "protection is given the spelling that is there"
    )


def leftovers(
    store: Path,
    *,
    continuing: Path | None = None,
    out_of_place: bool = True,
    ignoring: frozenset[Path] = frozenset(),
) -> dict[str, int]:
    """What only a split in progress holds, and work out of a role's root, counted by reason.

    ``pool_left`` counts every pool, drawn from or not, but ``continuing``: the one pool an
    author may add to, its own role's, which its session withholds. ``temporary_version_left``
    counts every version still being written. ``work_left`` counts every record of a session's
    work (``<name>.working``), its own role's too, and everything in a role's work root: that
    work (an author's tasks before they are pooled, the check's copy of the held-out tasks,
    with no canary) is there until it is secured. Unless ``out_of_place`` is false, it also
    counts every entry in a role's root outside a known place (:func:`_out_of_place`), which
    no run withholds, and every directory at the store's top that holds what only a role's root
    holds under a name that is no role's (a copy of a role's root: every rule on what a run
    withholds knows the roles' names alone); an authoring or blind-check session withholds the
    whole store but its own work, so it is not refused for one. Only names are looked at, but in
    a version that holds anything a run does not withhold, which is read and held to its manifest.
    ``ignoring``: entries a baseline round being resumed left itself, in a role's root or its
    work root, by path; that round settles them before anything else (:mod:`.baseline.runner`).

    Raises:
        OSError: the store or a role's root cannot be listed, or a role's root or withheld
            root is a link (the harness makes them with ``mkdir``), so nothing can be ruled
            out.
    """
    counts = dict.fromkeys(LEFT, 0)
    if not os.path.lexists(store):
        return counts
    for role in sorted(os.listdir(store)):
        here = store / role
        if here.is_symlink():
            raise OSError(f"{here} is a link; a role's root is a directory the harness made")
        if not here.is_dir():
            continue
        if out_of_place and role not in get_args(Role) and _holds_a_role_root_s(here):
            counts["work_left"] += 1
        for name in os.listdir(here):
            folded = name.casefold()
            if folded.startswith(TEMPORARY):
                counts["temporary_version_left"] += 1
            elif folded.endswith(WORKING):
                counts["work_left"] += here / name not in ignoring
            elif out_of_place and name not in (WITHHELD, WORK):
                counts["work_left"] += _out_of_place(here / name)
        work = here / WORK
        if work.is_symlink():
            raise OSError(f"{work} is a link; a work root is a directory the harness made")
        if work.is_dir():
            counts["work_left"] += sum(work / name not in ignoring for name in os.listdir(work))
        withheld = here / WITHHELD
        if withheld.is_symlink():
            raise OSError(f"{withheld} is a link; a withheld root is a directory the harness made")
        if not withheld.is_dir():
            continue
        for name in os.listdir(withheld):
            folded = name.casefold()
            if folded in (POOL, SPENT_POOL) and withheld / name != continuing:
                counts["pool_left"] += 1
            elif folded.endswith(WORKING):
                counts["work_left"] += 1
    return counts


def _holds_anything(path: Path) -> bool:
    """Whether ``path`` is, or holds at any depth, anything but a directory.

    Raises:
        OSError: a directory in it cannot be listed.
    """
    if not os.path.lexists(path):
        return False
    if path.is_symlink() or not path.is_dir():
        return True
    return any(_holds_anything(path / name) for name in os.listdir(path))


def _out_of_place(path: Path) -> int:
    """How many entries at ``path``, directly in a role's root, lie outside a known place.

    A version (a directory named as one, exactly) holds only its manifest, its provenance
    record and its three tiers; each other entry in it counts. Its protected tiers a run
    withholds; its records and its visible tier a run does not, so where it holds anything
    there, at any depth, the version is read whole and held to its manifest
    (:func:`.manifest.read_version`), and one that is not what its manifest names counts once:
    a file beside a visible task, inside one or in place of a record is named by no digest.
    A version's check record beside it (``<version>.check.json``) is in place when it reads as
    that version's record (:func:`.checks.check_in_place`); a file under that name that does not
    is out of place, as anything else is. Anything else directly in the role's root counts
    whole: a copy of a task a session dropped there is withheld by no run, which withholds the
    tiers, the withheld root and the work root. Names are compared as the harness writes them,
    so another case is out of place too.

    Raises:
        OSError: a version cannot be listed.
    """
    # The check record's reader imports this module; it is reached when a root is judged.
    from physgate.evaluation.tiers.checks import CHECK_NAME, check_in_place

    if CHECK_NAME.fullmatch(path.name) is not None:
        return 0 if check_in_place(path) else 1
    if VERSION_NAME.fullmatch(path.name) is None or path.is_symlink() or not path.is_dir():
        return 1
    count = sum(1 for name in os.listdir(path) if name not in VERSION_HOLDS)
    # An entry beside the tiers is already counted, and is all the reader would refuse it for.
    if count or not any(
        _holds_anything(path / name) for name in (MANIFEST_NAME, PROVENANCE_NAME, TIERS[0])
    ):
        return count
    try:
        read_version(path)
    except (PerRoleError, OSError):
        return 1
    return 0


def _finder_files(store: Path) -> list[str]:
    """Where files under the macOS Finder's own name lie in a place :func:`leftovers` counts them.

    In a role's root, its work root, a version beside the tiers, and the visible tier at any
    depth. The one stray name that may be said: another entry's can be a sealed task's id, so no
    other is, and no sealed place is looked into. For the same reason a file in a folder of the
    visible tier is said by the tier it lies beneath, once, and never by that folder. Only a plain
    file is one: a folder or a link of that name is counted as any other entry, and not said.

    Raises:
        OSError: a role's root cannot be listed.
    """

    def holds_one(place: Path) -> bool:
        try:
            return stat.S_ISREG((place / FINDER_FILE).lstat().st_mode)
        except OSError:
            return False

    places: list[Path] = []
    beneath: list[str] = []
    for role in get_args(Role):
        root = role_root(store, role)
        places += [root, root / WORK]
        names = sorted(os.listdir(root)) if root.is_dir() else []
        for name in names:
            if VERSION_NAME.fullmatch(name):
                visible = root / name / TIERS[0]
                places += [root / name, visible]
                inside = (Path(here) for here, _, _ in os.walk(visible))
                if any(holds_one(here) for here in inside if here != visible):
                    beneath.append(f"beneath {visible}")
    return [str(p / FINDER_FILE) for p in places if holds_one(p)] + beneath


def leftover_refusal(
    store: Path,
    *,
    continuing: Path | None = None,
    out_of_place: bool = True,
    ignoring: frozenset[Path] = frozenset(),
) -> tuple[str, str] | None:
    """Why nothing may start on ``store``: a counted reason and its words; ``None`` if nothing.

    Nothing starts while a split's leftovers, or a record of work out of a role's root, are in
    the store (:func:`leftovers`), or while the store cannot be listed (``store_unreadable``).
    """
    try:
        counts = leftovers(
            store, continuing=continuing, out_of_place=out_of_place, ignoring=ignoring
        )
        finder = _finder_files(store) if out_of_place and counts["work_left"] else []
    except OSError as exc:
        return "store_unreadable", (
            f"the tier-set store {store} cannot be listed ({exc}), so a pool or a version "
            "being written cannot be ruled out"
        )
    left = [reason for reason in LEFT if counts[reason]]
    if not left:
        return None
    return left[0], (
        f"the tier-set store {store} holds {counts['pool_left']} pool(s), "
        f"{counts['temporary_version_left']} version(s) being written and "
        f"{counts['work_left']} other thing(s) out of a known place: a record of a session's "
        "work or what it left in a work root, a copy of a role's root under another name, a "
        "version that is not what its manifest says (counted once, however many of its files "
        "differ), or any other entry the harness did not put there. The tasks in them are or "
        "become held-out and validation ones, or cannot be ruled out to be, and carry no canary; "
        "nothing starts on it until a person has looked at them and removed them. "
        + (
            f"Files under the name the macOS Finder gives its own ({FINDER_FILE}) lie here: "
            f"{', '.join(finder)}. "
            if finder
            else ""
        )
        + "A record of work a baseline round "
        "left is not removed first: the cause is removed and the round resumed, which settles "
        "the trial and removes the record itself where the round was killed or stopped on a "
        "trial's clearing, its move, the check after it, or an error once the trial was scored. "
        "A person removes the trial and its record, once looked at, only where that resume "
        "refuses the entry; or where it stops on the same error again, and then resumes the "
        "round once more, which names the trial not kept and frees the round's later pairs"
    )


def _removed(path: Path) -> str | None:
    """Remove ``path`` if it is there; the reason if it could not be, never silently."""
    if not os.path.lexists(path):
        return None
    try:
        shutil.rmtree(path)
    except OSError as exc:
        return f"{path}: {exc}"
    return f"{path}: still there" if os.path.lexists(path) else None


def _loudly(problems: Sequence[str | None], what: str) -> None:
    left = [p for p in problems if p is not None]
    if left:
        msg = f"{what}; remove these by hand before anything else runs: " + "; ".join(left)
        raise AuthoringError(msg, left=" | ".join(left))


def write_version(
    root: Path,
    chosen: Sequence[Path],
    *,
    role: Role,
    seed: int,
    model: str,
    runtime: str,
    provenance: bytes,
    retire: Path | None = None,
    generated: str | None = None,
    per_tier: int = PER_TIER,
    practice: bool = False,
) -> tuple[TierSet, dict[str, Any]]:
    """Split ``chosen`` into a new version under the role's ``root``; its manifest and the split.

    ``per_tier`` is how many tasks each tier takes, so ``chosen`` holds three times as many:
    every real version takes the authoring rule's number; a practice version, fewer.
    ``practice`` marks the manifest as a practice version's (:attr:`.manifest.TierSet.practice`);
    a real version's manifest holds no such field.

    The tasks are copied into a fresh temporary directory beside the versions, split there by
    ``seed`` (:func:`.authoring.split`), and the provenance record and the manifest written
    whole beside the tiers; then ``retire`` (the pool drawn from) is marked spent, the
    temporary directory is renamed to the version's id, and the spent pool is removed. A
    version that exists is never written again.

    Returns:
        The manifest, and what the split may show (visible ids, protected counts and digests).

    Raises:
        AuthoringError: the split refuses, the version exists (``version_exists``), a spent
            pool is left (``pool_left``), a record is larger than the reader takes
            (``record_too_large``), or what was written cannot be removed or renamed (loudly,
            naming what to remove by hand).
        ExposureError: the role holds a version and its register or run roots are gone
            (``register_missing``), or they cannot be made, or refuse as read.
    """
    # The exposure register reads this module; it is reached when a version is written.
    from physgate.evaluation.tiers.exposure import require_logs, start_logs

    # A version is never written again, so one its own reader would refuse could never be
    # read: refused before anything is written, with the pool left whole.
    _require_readable(PROVENANCE_NAME, provenance)
    # Before anything is made: logs that were removed are not begun again as empty ones.
    require_logs(root / WITHHELD)
    make_role_root(root)
    # Before the version is there: a role never holds a version without its two logs, so a log
    # removed later is told from one never written.
    start_logs(root / WITHHELD)
    temporary = root / f"{TEMPORARY}{secrets.token_hex(8)}"
    os.mkdir(temporary, 0o700)
    try:
        draw = temporary / "draw"
        draw.mkdir(mode=0o700)
        for task in chosen:
            shutil.copytree(task, draw / task.name, symlinks=True)
        placed = split(
            draw,
            temporary / "visible",
            temporary / "held_out",
            validation=temporary / "validation",
            seed=seed,
            per_tier=per_tier,
        )
        fd = _open_chain(temporary, make=False)
        try:
            _write_whole(fd, PROVENANCE_NAME, provenance)
            records = {
                name: tier_record(temporary / name, protected=name != "visible") for name in TIERS
            }
            manifest = make_tierset(
                role=role,
                **{name: record.model_dump(mode="json") for name, record in records.items()},
                model=model,
                seed=seed,
                brief_sha256=brief_digest(role),
                requirements_sha256=requirements_digest(role),
                generated=generated or datetime.now(UTC).date().isoformat(),
                runtime=runtime,
                provenance_sha256=hashlib.sha256(provenance).hexdigest(),
                **({"practice": True} if practice else {}),
            )
            written = manifest_bytes(manifest)
            _require_readable(MANIFEST_NAME, written)
            _write_whole(fd, MANIFEST_NAME, written)
        finally:
            os.close(fd)
    except BaseException:
        _loudly([_removed(temporary)], "a version that did not finish could not be removed")
        raise
    _publish(temporary, root / manifest.version, retire)
    return manifest, placed


def _require_readable(name: str, data: bytes) -> None:
    """Refuse a record of a version that its reader would refuse (``record_too_large``).

    Raises:
        AuthoringError: ``data`` is larger than :func:`.manifest.read_version` reads.
    """
    refusal = record_refusal(name, len(data))
    if refusal is not None:
        msg = f"{refusal}; its reader would refuse the version, so it is not cut"
        raise AuthoringError(msg, refused_because="record_too_large", record=name)


def _publish(temporary: Path, target: Path, retire: Path | None) -> None:
    """Rename the whole version ``temporary`` to ``target``; then remove the pool ``retire``.

    The pool is marked spent before the rename, so a runner stopped between the two leaves
    a spent pool and a temporary version, which refuse everything after it, rather than a
    pool that looks like one still filling (and whose tasks would be drawn again).
    """
    # Beside the pool, under the withheld root: a spent pool is still what sessions wrote.
    spent = (retire or target.parent / WITHHELD / POOL).parent / SPENT_POOL
    refusal: tuple[str, str] | None = None
    if os.path.lexists(target):
        refusal = ("version_exists", f"{target} exists; a version is never written again")
    elif retire is not None and os.path.lexists(spent):
        refusal = ("pool_left", f"{spent} is left from a split that did not finish")
    if refusal is not None:
        _loudly([_removed(temporary)], "a version that was not placed could not be removed")
        raise AuthoringError(refusal[1], refused_because=refusal[0], path=str(target))
    try:
        if retire is not None:
            os.rename(retire, spent)
        os.rename(temporary, target)
    except OSError as exc:
        msg = (
            f"the version could not be put in place ({exc}); {temporary} and any {spent} are "
            "left for a person to look at, and refuse every run and session until then"
        )
        raise AuthoringError(msg, refused_because="version_not_placed") from exc
    if retire is not None:
        _loudly([_removed(spent)], "the pool the version was drawn from could not be removed")
