"""The second layer: compare every protected path after every call, and put back what moved.

The layers before this one refuse a write they can see coming. A shell cannot be
modelled completely — a path built from a variable, a substitution, a string
assembled inside a script, an archive, a patch — so this layer does not try to
see the write coming. It compares what the protected paths are now with what
they were, at every hook of every tool: before each call, after each call
whether it succeeded or failed (a failing command fires only the failure
event), and when the session stops and ends. A change that lands between
hooks is therefore caught at the next one, not only a change made during a
shell call.

What it does with a change depends on the root, as the session configuration
says:

- ``revert``: put it back. A modified or deleted file is restored from the
  bytes kept when the session started, by replacing it; anything new, or of the
  wrong type, is moved aside into the session's quarantine, never deleted. The
  call is reported as refused, with the paths. No byte is kept of a file the
  session may not read (the held-out tier, a withheld run record), because the
  kept bytes would be one more place to read it from: such a file is written by
  no session on any layer, so a change to it is found by its digest, nothing is
  put back, and every later call is refused. Inside the OS layer on Linux, the sandbox's own
  empty, read-only placeholder at a denied path that did not exist is left where it is while a
  command may hold it, and moved aside at the session's end (:func:`sandbox_names`). A place
  inside a root where writing is allowed counts for that root alone: another root that lies in
  it is watched like any other. A folder above a root that was moved, with a link to it left in
  its place, holds the very same files, so the link is looked for by itself
  (:func:`_new_links`), and every later call is refused; a link that was there at the session's
  first hook is not one.
- ``journal``: the graph store's journal. The orchestrator appends to it while
  sessions run, so an append cannot be told from an agent's; the check is that
  the bytes already there are unchanged, and an append is left to the store's
  own guard, which refuses on the orchestrator's next call when the journal
  moved under its handle. That is sound only if the orchestrator treats that
  refusal as an incident and never reopens and continues, because a reopen
  would replay an agent's line as genuine. A journal whose bytes changed, or
  that is another file now, is never put back: the store holds it open, and a
  put-back by replacing would leave the store appending to a file no path
  names. The journal is read without following a link, and a link in its place, or a second
  name for its file, is a change too. The change is recorded and every later call is refused;
  the orchestrator reads that record and halts the run on it as an incident. A session halted
  for another cause has its journal compared at every later check all the same, since "not
  compared" says nothing of the journal: the refusal stays, and the change is recorded once.
  The node files beside it are
  derived from the journal: one that no longer holds what the journal says, or
  that is missing while the journal names it, is rebuilt from the journal's
  newest line for it, with the store's own write, and every call after it is
  refused. A node's name becomes a path only through the store's own name rule;
  a node directory replaced by a link, or a journal line naming a node no store
  could serve, halts the session with nothing rebuilt.
- ``halt``: the code the hooks run from. It cannot be put back by the code it
  runs, and a hook running on changed code cannot be trusted to say so, so this
  is detection at best: when it is seen, every later call is refused. What
  protects the installation is that no agent tool can write it, and in the end
  an installation the session's user cannot write at all.
- ``log``: files other processes change legitimately; a change is recorded.
- ``record``: the run's append-only records the orchestrator holds open and
  appends to (its event log, task ledger and approval queue). Never written
  here: a put-back by replacing would leave the orchestrator writing to a file
  no path names, and after a resume it would undo the new orchestrator's own
  lines. Each is compared with what it held when the session started (its
  identity, its size and the digest of its bytes, and its stat signature: any
  change of that is one, the same bytes put back and a second name for the file
  included); a change is recorded with
  what it is, the call is refused, and the record stays as it is, so the next
  check finds it again. What the change was is the orchestrator's to judge: it
  knows what it wrote, and refuses whatever it did not.

The records live in the hook state directory, which the hooks themselves write
and which is protected only by the layers that refuse writes before they
happen. That is the same-user limit: anything a hook can write, a command run
as the same user can write too.

The record says in one field how it was made (:data:`MADE`). A record without the field is an
older one and is read as it was made: every exception counts for every root, and no link is
looked for. A record whose field is unknown or damaged refuses every call.

The record names every protected entry by its path, and those beneath the roots no session
reads (a held-out task's directory is its id) with their digests. Where the session's
configuration names a place apart from its own directory (the run's, refused to every read and
write of every layer), the part that names those entries is kept there under the session's id,
and the record in the hook state holds none of them; every check reads both parts, and a part
that is missing, or a record that holds it whole where a place apart is named, refuses.

What the sentinel writes where the session or a later reader sees it (a refusal, the hook log,
the halt it keeps and returns) names no path of the protected material (beneath a held-out or
answer-key root, a withheld run record, a root withheld whole, the place apart, the reviewers'
material; :func:`_kind`): a label stands in its place (:func:`label_of`), the kind of
protection and a digest of the path keyed by a key the session does not read, kept in the place
apart (made there the first time a label is needed; refused to reviewers, to the role sessions of
the run whose place apart it is, and, under a review root, to every session given that root as
review material: a role session its own run's, a raw baseline session the harness run's, and
either the standing one where its run names a held-out tier), or, where none is named, in the
session's own record, beside the paths it holds already. One path has one label,
so two are told apart; the operator finds the path from the key and the record kept apart.
A label made with a key for one call alone says so. A halt kept by a record made before the
labels is returned as it was kept. An exception that escapes the check is written by its kind alone
(:func:`physgate.hooks.runtime.failure`).
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import hashlib
import json
import os
import stat
import sys
import time
from typing import TYPE_CHECKING

from physgate.hooks import paths, withheld
from physgate.hooks.exceptions import LabelKeyError, PlaceApartError, RecordFormError
from physgate.hooks.journal_view import Head, heads
from physgate.hooks.reasons import (
    ANSWER_KEY_REASON,
    HELD_OUT_REASON,
    REVIEW_MATERIAL_REASON,
    SENTINEL_APART_REASON,
    WITHHELD_REASON,
    WITHHELD_WHOLE_REASON,
)
from physgate.hooks.runtime import ALLOW, Decision, HookSpec, refuse
from physgate.hooks.snapshot import (
    BlobStore,
    Entry,
    Exclusions,
    _excluded,
    _exclusions,
    file_digest,
    quarantine,
    record,
    signature,
)
from physgate.hooks.snapshot import signatures as take_signatures
from physgate.hooks.state import LOG_NAME, append_log, session_dir

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

    from physgate.hooks.views import ConfigView, InputView
    from physgate.hooks.withheld import Problem

PUT_BACK = (
    "Protected paths changed during this session and were put back: {paths}. Protected "
    "paths are not written by agent sessions; anything new was moved aside, not deleted."
)
HALTED = (
    "The code the hooks run from changed during this session ({paths}), so nothing the hooks "
    "decide can be trusted, and every call is refused."
)
NODE_MISMATCH = (
    "A graph node file does not hold what the journal says it holds ({paths}). Node files are "
    "written by the orchestrator alone: a file the journal names is rebuilt from the journal, "
    "and every call is refused."
)
RECORD_CHANGED = (
    "The run's own records changed during this session ({paths}). They are written by the "
    "orchestrator alone; nothing is put back, and the orchestrator refuses what it did not write."
)
JOURNAL_CHANGED = (
    "The graph store's journal was rewritten or replaced during this session ({paths}). The "
    "store holds it open, so it is not put back; every call is refused."
)
UNRESTORABLE = (
    "A protected path changed and could not be put back ({paths}); every call is refused."
)
MOVED_BEHIND_A_LINK = (
    "The way to a protected path changed during this session: a link now stands above it that was "
    "not there at the start, or led elsewhere then ({paths}). Every call is refused."
)
LINKS_UNREAD = (
    "The links above the protected paths of this session could not be read, so the way to a "
    "protected path may have changed. Every call is refused."
)
LINKED = (
    "A held-out or answer-key file has a second name, changed, or cannot be checked ({paths}); "
    "a second name can be read where the first is withheld, so every call is refused."
)

#: The hook log's decisions for a change after which every later call of the session is refused:
#: each is written where ``halted`` is set in the session's record.
HALTING = frozenset(
    {
        "halt",
        "unrestorable",
        "journal changed",
        "node mismatch",
        "withheld",
        "worktree not held",
        "anchor not held",
    }
)

#: The hook log's decision for a sandbox placeholder the put-back left where it is.
SANDBOX_PLACEHOLDER = "sandbox placeholder left"

#: Where the held-out and answer-key tripwire runs: the session's start and its end.
#: (The orchestrator checks again before it commits the attempt.)
WITHHELD_EVENTS = frozenset({"SessionStart", "SessionEnd"})


def _withheld_roots(config: ConfigView) -> tuple[str, ...]:
    return withheld.roots_of(config)


def _roots(config: ConfigView, watch: str) -> list[str]:
    return [root.path for root in config.protected_roots if root.watch == watch]


def _exceptions(config: ConfigView, watch: str) -> dict[str, list[str]]:
    """What each root of this ``watch`` kind excludes from its own protection, by the root.

    Matches ``paths.py``'s ``protection()``, which already treats a root's own
    ``exceptions`` as not protected by that root: this is the same carve-out,
    applied to what the sentinel snapshots and reverts rather than to what it
    refuses before a write. Without it, a legitimate write inside the
    exception (``knowledge/staging/`` inside ``knowledge/``) would succeed at
    the first layer and then be silently put back by this one, the very next
    hook event. It is the root's own there and here: another root that lies in
    the exception is watched all the same.
    """
    own: dict[str, list[str]] = {}
    for root in config.protected_roots:
        if root.watch == watch and root.exceptions:
            own.setdefault(root.path, []).extend(root.exceptions)
    return own


def _frozen_experiment_paths(config: ConfigView) -> list[str]:
    """Every frozen experiment directory and every criteria file, as revert roots."""
    out: list[str] = []
    for rule in config.experiments:
        if not os.path.isdir(rule.root):
            continue
        for name in sorted(os.listdir(rule.root)):
            experiment = os.path.join(rule.root, name)
            if not os.path.isdir(experiment) or os.path.islink(experiment):
                continue
            files = [(d, f) for d, _, fs in os.walk(experiment) for f in fs]
            if any(f.casefold() == rule.frozen_marker.casefold() for _, f in files):
                out.append(experiment)
                continue
            out.extend(
                os.path.join(d, f)
                for d, f in files
                if f.casefold() == rule.always_frozen_name.casefold()
            )
    return out


#: What the rare paths (a store change, a node proposal, the completion declaration and a
#: dispute) import beyond an ordinary hook: the validation library, the state package, the
#: modules a declaration and a dispute are read with, the role register an owner is looked up
#: in (with the reading loader and the exceptions it brings), and the standard library they
#: bring with them. An ordinary hook no longer loads any of it, so the halt record would never
#: see it; the first hook finds these files without importing them instead (finding a module
#: inside a package imports that package, whose initialiser imports nothing). A test runs every
#: rare path and fails if one loads a file under the installation that this list leaves out,
#: so a new import upstream cannot slip past it.
LAZY_MODULES = (
    "pydantic", "pydantic_core", "annotated_types", "typing_extensions", "typing_inspection",
    "physgate.state", "physgate.unit_spelling", "physgate.roles", "physgate.knowledge",
    "physgate.orchestrator.exceptions", "physgate.flags", "physgate.reviewers", "physgate.series",
    "physgate.orchestrator.budget", "physgate.orchestrator.common",
    "physgate.orchestrator.declaration", "physgate.orchestrator.dispute",
    "physgate.orchestrator.followed", "physgate.orchestrator.managed",
    "physgate.orchestrator.plan", "physgate.orchestrator.protocols",
    "physgate.orchestrator.trajectory",
    "_bisect", "_bz2", "_compression", "_contextvars", "_csv", "_datetime", "_decimal",
    "_lzma", "_opcode", "_osx_support", "_random", "_sha2", "_socket", "_struct", "_uuid",
    "_weakrefset", "_zoneinfo", "array", "ast", "base64", "binascii", "bisect", "bz2", "calendar",
    "contextvars", "copy", "csv", "dataclasses", "datetime", "decimal", "dis", "email",
    "fractions", "getpass", "importlib", "inspect", "ipaddress", "linecache", "locale", "lzma",
    "math", "ntpath", "numbers", "opcode", "pathlib", "platform", "quopri", "random", "secrets",
    "select", "selectors", "shutil", "socket", "string", "struct", "sysconfig", "tempfile",
    "textwrap", "threading", "token", "tokenize", "urllib", "uuid", "weakref", "zipfile", "zlib",
    "zoneinfo",
)  # fmt: skip
_CODE_SUFFIXES = (".py", ".so", ".pyd")


def _lazy_code() -> list[str]:
    """The files of :data:`LAZY_MODULES`, found without importing any of them."""
    # Imported here: only the first hook of a session needs it.
    import importlib.util

    files: list[str] = []
    for name in LAZY_MODULES:
        try:
            spec = importlib.util.find_spec(name)
        except (ImportError, ValueError):
            continue
        if spec is None:
            continue
        if spec.submodule_search_locations:
            for location in spec.submodule_search_locations:
                for directory, _, names in os.walk(location):
                    files.extend(
                        os.path.join(directory, n) for n in names if n.endswith(_CODE_SUFFIXES)
                    )
        elif spec.origin and os.path.isfile(spec.origin):
            files.append(spec.origin)
        elif spec.origin == "frozen":
            # A frozen standard-library module still names its source file, and
            # that is the file a loaded module's record points at.
            source = getattr(spec.loader_state, "filename", None)
            if isinstance(source, str) and os.path.isfile(source):
                files.append(source)
    stdlib = os.path.dirname(os.__file__)
    files.extend(
        os.path.join(stdlib, n)
        for n in os.listdir(stdlib)
        if n.startswith("_sysconfigdata_") and n.endswith(".py")
    )
    return files


def _loaded_code(config: ConfigView, also: list[str] | None = None) -> list[str]:
    """The files of the code this hook process has loaded, and ``also``, under the halt roots."""
    halt_roots = [os.path.realpath(r) for r in _roots(config, "halt")]
    files = {os.path.realpath(sys.executable)}
    # The same answer as resolving every file, found by resolving each directory
    # once: a hundred modules live in a dozen directories, and this runs at
    # every hook. A file that is itself a link is still resolved whole.
    directories: dict[str, str] = {}
    paths = [getattr(module, "__file__", None) for module in list(sys.modules.values())]
    for path in [*paths, *(also or [])]:
        if not path:
            continue
        if os.path.islink(path):
            files.add(os.path.realpath(path))
            continue
        head, tail = os.path.split(os.path.abspath(path))
        if head not in directories:
            directories[head] = os.path.realpath(head)
        files.add(os.path.join(directories[head], tail))
    for directory in {os.path.dirname(p) for p in files if p.endswith("site.py")} | set(sys.path):
        if os.path.isdir(directory):
            files.update(
                os.path.join(directory, n) for n in os.listdir(directory) if n.endswith(".pth")
            )
    return sorted(
        f for f in files if any(f == r or f.startswith(r.rstrip("/") + "/") for r in halt_roots)
    )


def _apart_place(config: ConfigView) -> str | None:
    """Where the configuration keeps the record's part that names protected entries, or ``None``.

    Raises:
        ValueError: it names more than one place.
    """
    places = [r.path for r in config.protected_roots if r.reason == SENTINEL_APART_REASON]
    if len(places) > 1:
        msg = "the session's configuration names more than one place apart for the record"
        raise PlaceApartError(msg)
    return places[0] if places else None


#: The record's fields kept apart, beside the ``revert`` entries the ``hidden`` field names: every
#: entry beneath a root no session reads, every file of them kept as a digest alone, and every
#: file the withheld-file tripwire holds.
APART_FIELDS = ("hidden", "sealed", "withheld")
#: Set in a record whose part apart is kept in the place apart.
KEPT_APART = "kept_apart"


_APART_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def opened_apart(place: str) -> int:
    """A descriptor on the place apart, once it is shown to be the run's own; the caller closes it.

    Opened with no link followed and judged on the descriptor itself (a directory, this user's,
    permission bits 0700), so what is judged is what every read, write and replace of a part
    then goes through (``dir_fd``): nothing swapped in at the path afterwards is reached. The
    dispatcher makes the place so before the install; it is never made here.

    Its errors name the place by what it is, never by its path (they reach the session's
    refusal): the dispatcher that made it has the path.

    Raises:
        PlaceApartError: it is not there, is a link or not a directory, is another user's, or
            its mode is not 0700.
    """
    try:
        fd = os.open(place, _APART_DIRECTORY)
    except OSError as exc:
        msg = (
            "the place apart for the sentinel's records is not a directory of its own, "
            f"not a link ({exc.strerror})"
        )
        raise PlaceApartError(msg) from None
    st = os.fstat(fd)
    # Its permission bits: read, write and search for this user alone. A set-group-id bit, which
    # a directory takes from its parent on some hosts, opens nothing to anyone else.
    mode = st.st_mode & 0o777
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or mode != 0o700:
        os.close(fd)
        msg = (
            "the place apart for the sentinel's records is not private to this user "
            f"(mode {mode:o})"
        )
        raise PlaceApartError(msg)
    return fd


def held_apart(place: str) -> None:
    """Refuse a place apart that is not the run's own (:func:`opened_apart`).

    Raises:
        PlaceApartError: as :func:`opened_apart`.
    """
    os.close(opened_apart(place))


#: The key labels are made with, in the place apart: one for every session that names the place.
LABEL_KEY_NAME = "labels.key"
#: The field of a record that keeps its own key, where no place apart is named.
LABEL_KEY_FIELD = "label_key"
_KEY_BYTES = 32
#: The kind of protection a label names, by the rule that refuses the session's reads there.
_KINDS = {
    HELD_OUT_REASON: "held-out",
    ANSWER_KEY_REASON: "answer-key",
    WITHHELD_REASON: "withheld-record",
    WITHHELD_WHOLE_REASON: "withheld-root",
    SENTINEL_APART_REASON: "sentinel-record",
    REVIEW_MATERIAL_REASON: "review-material",
}


def label_of(path: str, kind: str, key: bytes) -> str:
    """What is written in place of ``path``: its kind, and a digest of it keyed by ``key``.

    Twelve hex digits of keyed BLAKE2b (a keyed hash, so no module beyond ``hashlib`` is loaded)
    over the path as the sentinel recorded it. Without the key a reader holding a guess at the
    path cannot confirm it; with it, the operator finds the path among the record's entries.
    A key is one place's: the review root's for reviewers, the run's for its role sessions, a
    raw session's own record for it. One path has one label within one place, and another in
    another place.
    """
    digest = hashlib.blake2b(path.encode(), digest_size=6, key=key).hexdigest()
    return f"{kind} entry {digest}"


def label_key(place: str) -> bytes:
    """The key in the place apart ``place``, made there the first time it is asked for.

    Reached through the place's own descriptor (:func:`opened_apart`), with no link followed.
    Made whole or not at all: written to a temporary name in the place, synced, and moved to the
    key's name, while the place is locked against every other maker, so a hook killed while it
    makes the key leaves at most the temporary name, which the next maker removes. Two sessions
    asking at once take the same key.

    Raises:
        PlaceApartError: the place is not the run's own.
        LabelKeyError: what is at the key's name is no key this user's alone (:func:`_read_key`).
        OSError: the key cannot be read or made.
    """
    fd = opened_apart(place)
    try:
        try:
            return _read_key(fd)
        except FileNotFoundError:
            pass
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            try:
                # Made by another maker while this one waited for the lock.
                return _read_key(fd)
            except FileNotFoundError:
                pass
            tmp = f".{LABEL_KEY_NAME}.tmp"
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=fd)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
            made = os.open(tmp, flags, 0o600, dir_fd=fd)
            try:
                text = os.urandom(_KEY_BYTES).hex().encode("ascii")
                while text:
                    text = text[os.write(made, text) :]
                os.fsync(made)
            finally:
                os.close(made)
            os.rename(tmp, LABEL_KEY_NAME, src_dir_fd=fd, dst_dir_fd=fd)
            os.fsync(fd)
            return _read_key(fd)
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _read_key(place_fd: int) -> bytes:
    """The key at its name in the place apart, read with no link followed.

    Raises:
        FileNotFoundError: there is none.
        LabelKeyError: it is a link, no regular file, not this user's alone (mode 0600, one name),
            or not 64 hex digits.
        OSError: it cannot be read.
    """
    try:
        fd = os.open(LABEL_KEY_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=place_fd)
    except OSError as exc:
        if exc.errno != errno.ELOOP:
            raise
        msg = "it is a link"
        raise LabelKeyError(msg) from None
    with os.fdopen(fd, "rb") as handle:
        held = os.fstat(handle.fileno())
        if not stat.S_ISREG(held.st_mode):
            msg = "it is not a regular file"
            raise LabelKeyError(msg)
        if held.st_uid != os.geteuid() or held.st_mode & 0o777 != 0o600 or held.st_nlink != 1:
            msg = "it is not this user's alone, with mode 600 and one name"
            raise LabelKeyError(msg)
        text = handle.read(4 * _KEY_BYTES)
    if not text:
        msg = "it is empty"
        raise LabelKeyError(msg)
    if len(text) != 2 * _KEY_BYTES or any(c not in b"0123456789abcdef" for c in text):
        msg = f"it holds {len(text)} bytes, not the {2 * _KEY_BYTES} hex digits of a key"
        raise LabelKeyError(msg)
    return bytes.fromhex(text.decode("ascii"))


def _kind(path: str, config: ConfigView) -> str | None:
    """The protection a label names for ``path``, or ``None`` where the path is named as it is.

    Beneath a held-out or answer-key root, for every profile; elsewhere, where the rule that
    refuses every tool of the session a read (:func:`paths.read_refusal`) is one that keeps the
    protected material or a record of it: a withheld run record, a root withheld whole, the
    place apart, the reviewers' material. A path refused for another reason (the session's own
    scratch home, another session's temporary directory) names no protected material, and is
    named as before, so an operator reads it as it is.
    """
    for held in config.held_out:
        if paths.reaches(path, held):
            return "held-out"
    for key in config.answer_keys:
        if paths.reaches(path, key):
            return "answer-key"
    reason = paths.read_refusal(path, config)
    return _KINDS.get(reason) if reason is not None else None


#: What a label made with a key for one record or one message alone says after it: nobody can
#: map it back, the key being gone with the call that made it.
ONE_OFF = " (one-off key)"


class Namer:
    """What names a path in what is written of a session: the path, or its label.

    The key is taken the first time a label is made: the place apart's, or, where none is named,
    the record ``base``'s own (made there, kept when it is saved); with neither, one for this
    call alone, and every label made with it says so (:data:`ONE_OFF`).

    The sentinel's (``total`` false) raises where a path cannot be judged or the place apart is
    not the run's own, as every check does; where the place's key is no key, it labels with a
    key of its own and keeps why (``unusable``), so that what was done is recorded before the
    call is refused. The orchestrator's (``total``) never raises: a path it cannot judge is
    labelled, never named, and a key it cannot have is replaced by one of its own.
    """

    def __init__(
        self,
        config: ConfigView,
        apart: str | None,
        base: dict[str, Any] | None,
        *,
        total: bool = False,
    ) -> None:
        """Name paths as ``config`` protects them, with the key of ``apart`` or of ``base``."""
        self.config = config
        self.apart = apart
        self.base = base
        self.total = total
        self.key: bytes | None = None
        #: Whether the key is one for this call alone.
        self.one_off = False
        #: Why the place apart's key could not be used, where it could not.
        self.unusable: str | None = None

    def __call__(self, path: str) -> str:
        """``path`` as it is, or its label where it is a path of the protected material."""
        try:
            kind = _kind(path, self.config)
        except (OSError, ValueError):
            if not self.total:
                raise
            kind = "protected"
        if kind is None:
            return path
        if self.key is None:
            self.key = self._take()
        label = label_of(path, kind, self.key)
        return label + ONE_OFF if self.one_off else label

    def _take(self) -> bytes:
        if self.apart is not None:
            try:
                return label_key(self.apart)
            except LabelKeyError as exc:
                self.unusable = str(exc)
            except OSError as exc:
                self.unusable = (
                    f"it cannot be read ({errno.errorcode.get(exc.errno or 0, 'error')})"
                )
            except ValueError:
                if not self.total:
                    raise
        elif self.base is not None:
            kept = self.base.setdefault(LABEL_KEY_FIELD, os.urandom(_KEY_BYTES).hex())
            return bytes.fromhex(kept)
        self.one_off = True
        return os.urandom(_KEY_BYTES)


def _namer(config: ConfigView, apart: str | None, base: dict[str, Any] | None) -> Namer:
    """The sentinel's namer for one check (:class:`Namer`)."""
    return Namer(config, apart, base)


def labeller(config: ConfigView) -> Namer:
    """What names a path in what the orchestrator writes of a session: the path, or its label.

    The same label the session's sentinel writes for the path, where the configuration names a
    usable place apart. It never raises, so what the orchestrator records is always written: a
    key that cannot be had gives labels that say they were made with a key of their own (an
    operator then knows nobody can map them back), and a path that cannot be judged is
    labelled, never named.
    """
    try:
        apart = _apart_place(config)
    except ValueError:
        apart = None
    return Namer(config, apart, None, total=True)


#: What the sentinel adds to its refusal when the place apart's key cannot be used.
KEY_UNUSABLE = (
    "The key the sentinel labels protected paths with cannot be used: the file labels.key in "
    "the place apart for the sentinel's records (sentinel-apart, in the run's directory, or "
    "beside the reviews under the review root for a reviewer) {why}. What is named here is "
    "labelled with a one-off key, which nobody can map back, and the call is refused. A person "
    "removes that labels.key; the next label made makes a new key, and labels made with the "
    "old one can then no longer be mapped."
)


def _keyed(decision: Decision, named: Namer) -> Decision:
    """``decision``, refused with :data:`KEY_UNUSABLE` added where the place's key was no key."""
    if named.unusable is None:
        return decision
    said = KEY_UNUSABLE.format(why=named.unusable)
    return refuse(said if decision.allow else f"{decision.reason} {said}")


def named_problems(problems: list[Problem], named: Callable[[str], str]) -> list[str]:
    """Each problem the withheld-file tripwire found, with its path named by ``named``."""
    return [f"{named(path)}: {what}" for path, what in problems]


def _entry_json(entry: Entry) -> list[Any]:
    return [list(entry.signature), entry.digest, entry.link]


def _entry(raw: list[Any]) -> Entry:
    return Entry(tuple(raw[0]), raw[1], raw[2])


class _State:
    def __init__(self, directory: str, apart: str | None = None, session_id: str = "") -> None:
        self.directory = directory
        self.blobs = BlobStore(os.path.join(directory, "blobs"))
        self.quarantine = os.path.join(directory, "quarantine")
        self.path = os.path.join(directory, "baseline.json")
        self.loaded_text: str | None = None
        #: The place apart, and the session's part there, named by its id.
        self.apart = apart
        self.apart_path = None if apart is None else os.path.join(apart, f"{session_id}.json")
        self.apart_text: str | None = None

    def load(self) -> dict[str, Any] | None:
        """The whole record, its part apart read back in; ``None`` before the first hook.

        Raises:
            OSError: the record says its part is kept apart, and it cannot be read there.
            ValueError: the record and the configuration disagree on whether a part is apart.
        """
        if not os.path.exists(self.path):
            return None
        with open(self.path) as handle:
            self.loaded_text = handle.read()
        loaded: dict[str, Any] = json.loads(self.loaded_text)
        kept_apart = loaded.pop(KEPT_APART, False)
        if self.apart_path is None:
            if kept_apart:
                msg = "the record's protected entries are kept apart, and no place apart is named"
                raise PlaceApartError(msg)
            return loaded
        if not kept_apart:
            msg = "a place apart is named, and the record holds its protected entries whole"
            raise PlaceApartError(msg)
        self.apart_text = self._read_apart()
        part: dict[str, Any] = json.loads(self.apart_text)
        loaded["revert"] = loaded["revert"] | part["revert"]
        for name in APART_FIELDS:
            loaded[name] = part[name]
        return loaded

    def save(self, base: dict[str, Any]) -> None:
        if self.apart_path is None:
            self.loaded_text = self._write(self.path, json.dumps(base, sort_keys=True))
            return
        hidden = set(base["hidden"])
        own = {k: v for k, v in base.items() if k not in APART_FIELDS}
        own["revert"] = {p: e for p, e in base["revert"].items() if p not in hidden}
        own[KEPT_APART] = True
        part = {name: base[name] for name in APART_FIELDS}
        part["revert"] = {p: e for p, e in base["revert"].items() if p in hidden}
        # The part apart first: a record that says its part is kept apart has one to read.
        self.apart_text = self._write(self.apart_path, json.dumps(part, sort_keys=True))
        self.loaded_text = self._write(self.path, json.dumps(own, sort_keys=True))

    def _write(self, path: str, text: str) -> str:
        """Replace ``path`` with ``text`` through a temporary twin, unless it holds it already."""
        if text == (self.loaded_text if path == self.path else self.apart_text):
            # The file is byte for byte what was read under the same lock: rewriting it
            # would change nothing, on the call that is most common.
            return text
        directory, name = os.path.split(path)
        if self.apart is not None and directory == self.apart:
            self._write_apart(self.apart, name, text)
            return text
        os.makedirs(directory, mode=0o700, exist_ok=True)
        tmp = os.path.join(directory, f".{name}.tmp")
        with open(tmp, "w") as handle:
            handle.write(text)
        os.replace(tmp, path)
        return text

    def _read_apart(self) -> str:
        """The session's part, read through the place apart's own descriptor, no link followed.

        Raises:
            ValueError: the place is not the run's own, or the part is a link or no file.
            OSError: the part is not there.
        """
        if self.apart is None or self.apart_path is None:
            msg = "no place apart is named to read the record's part from"
            raise PlaceApartError(msg)
        place = opened_apart(self.apart)
        try:
            try:
                fd = os.open(
                    os.path.basename(self.apart_path),
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
                    dir_fd=place,
                )
            except OSError as exc:
                if exc.errno != errno.ELOOP:
                    raise
                msg = "the session's part in the sentinel's place apart is a link"
                raise PlaceApartError(msg) from None
            with os.fdopen(fd) as handle:
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    msg = "the session's part in the sentinel's place apart is not a file"
                    raise PlaceApartError(msg)
                return handle.read()
        finally:
            os.close(place)

    @staticmethod
    def _write_apart(apart: str, name: str, text: str) -> None:
        """Write the part as ``name`` in the place apart ``apart``, all through its descriptor.

        The temporary twin is made new (a link or file left at its name is removed first, never
        followed) and moved over the part within the same directory: nothing put at the place's
        path after it was judged is written through.

        Raises:
            ValueError: the place is not the run's own (:func:`opened_apart`).
        """
        place = opened_apart(apart)
        tmp = f".{name}.tmp"
        try:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=place)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
            fd = os.open(tmp, flags, 0o600, dir_fd=place)
            with os.fdopen(fd, "w") as handle:
                handle.write(text)
            os.replace(tmp, name, src_dir_fd=place, dst_dir_fd=place)
        finally:
            os.close(place)


def _lock(directory: str) -> int:
    """One sentinel at a time per session: tool calls can run in parallel."""
    os.makedirs(directory, exist_ok=True)
    fd = os.open(os.path.join(directory, "lock"), os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def _unlock(fd: int) -> None:
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)


def _read_journal(journal: str) -> tuple[bytes, os.stat_result] | None:
    """The journal's bytes and its file's stat, read without following a link; ``None`` if absent.

    Raises:
        OSError: the path names a link or something other than a regular file.
    """
    try:
        fd = os.open(journal, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    try:
        held = os.fstat(fd)
        if not stat.S_ISREG(held.st_mode):
            msg = "the journal is not a regular file"
            raise OSError(msg)
        chunks = []
        while chunk := os.read(fd, 1 << 20):
            chunks.append(chunk)
        return b"".join(chunks), held
    finally:
        os.close(fd)


def _journal_state(root: str, blobs: BlobStore) -> dict[str, Any] | None:
    journal = os.path.join(root, "journal.jsonl")
    try:
        read = _read_journal(journal)
    except OSError:
        # A link or no file in the journal's place: no state matches it, so every check halts.
        return _never_held()
    if read is None:
        return None
    data, held = read
    digest = hashlib.sha256(data).hexdigest()
    blobs.keep(journal)
    return {
        "size": len(data),
        "digest": digest,
        "blob": digest,
        "identity": [held.st_dev, held.st_ino],
    }


def _record_state(path: str) -> dict[str, Any] | None:
    """A run record as it is now: its identity, size, digest and stat signature, or ``None``.

    Read without following a link and without waiting on a pipe. Something at the path that is
    not a regular file is recorded with no identity, so any later state differs from it.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        return {"identity": None, "size": -1, "sha256": "", "signature": None}
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return {"identity": None, "size": -1, "sha256": "", "signature": None}
        digest = hashlib.sha256()
        size = 0
        while chunk := os.read(fd, 1 << 20):
            digest.update(chunk)
            size += len(chunk)
        return {
            "identity": [st.st_dev, st.st_ino],
            "size": size,
            "sha256": digest.hexdigest(),
            "signature": list(signature(st)),
        }
    finally:
        os.close(fd)


def _prefix_holds(path: str, was: dict[str, Any]) -> bool:
    """Whether the regular file at ``path`` begins with exactly the bytes it held at the start."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return False
        digest = hashlib.sha256()
        left = int(was["size"])
        while left > 0 and (chunk := os.read(fd, min(left, 1 << 20))):
            digest.update(chunk)
            left -= len(chunk)
        return left == 0 and digest.hexdigest() == was["sha256"]
    finally:
        os.close(fd)


def _record_change(path: str, was: dict[str, Any] | None) -> dict[str, Any] | None:
    """What changed in a run record since the session started, or ``None`` if nothing did.

    The facts are the record's identity and size then and now (``None`` where there was no
    file), whether it still begins with the bytes it held then, and how many names the file has
    now: an append the orchestrator made after a resume, and a line a session rewrote, read
    differently from these, and the orchestrator, which knows what it wrote, tells them apart.
    Any change of its stat signature is reported, the same bytes in the same file included: a
    record changed and then put back held something else in between, and a second name for it is
    a path the session's tools may write it through.
    """
    try:
        st: os.stat_result | None = os.lstat(path)
    except FileNotFoundError:
        st = None
    if was is None:
        if st is None:
            return None
        return {
            "path": path,
            "was": None,
            "now": [st.st_dev, st.st_ino, st.st_size],
            "prefix": True,
            "links": st.st_nlink,
        }
    if st is not None and was["signature"] is not None and list(signature(st)) == was["signature"]:
        return None
    now = [st.st_dev, st.st_ino, st.st_size] if st is not None else None
    prefix = st is not None and was["identity"] is not None and _prefix_holds(path, was)
    held = [*was["identity"], was["size"]] if was["identity"] is not None else None
    links = st.st_nlink if st is not None else None
    return {"path": path, "was": held, "now": now, "prefix": prefix, "links": links}


def _baseline(config: ConfigView, state: _State) -> dict[str, Any]:
    revert_roots = sorted(set(_roots(config, "revert") + _frozen_experiment_paths(config)))
    own_exceptions = _exceptions(config, "revert")
    shut: list[str] = []

    def sealed(path: str) -> bool:
        # A file no tool of the session may read: its digest is taken, and no byte kept.
        if paths.read_refused(path, config):
            shut.append(path)
            return True
        return False

    with paths.resolve_roots_once():
        entries = record(revert_roots, state.blobs, own_exceptions, sealed)
        # Kept apart where a place is named: every entry no tool of the session may read.
        hidden: list[str] | None = None
        if state.apart is not None:
            hidden = [p for p in entries if paths.read_refused(p, config)]
    base: dict[str, Any] = {
        "revert_roots": revert_roots,
        "revert_exceptions": sorted({e for own in own_exceptions.values() for e in own}),
        "revert": {p: _entry_json(e) for p, e in entries.items()},
        "sealed": sorted(shut),
        "journal": {r: _journal_state(r, state.blobs) for r in _roots(config, "journal")},
        "halt": _halt_record(config),
        "nodes": {r: _nodes_record(r, heads(r)) for r in _roots(config, "journal")},
        "node_roots": {r: os.path.realpath(r) for r in _roots(config, "journal")},
        "log": {p: list(sig) for p, sig in take_signatures(_roots(config, "log")).items()},
        "records": {p: _record_state(p) for p in _roots(config, "record")},
        "halted": None,
    }
    if hidden is not None:
        base["hidden"] = sorted(hidden)
    base["anchors"] = _anchors(revert_roots, config.worktree)
    folders = _folders_above(revert_roots)
    base[MADE] = {
        "form": FORM,
        "folders": folders,
        "links": sorted(_link_digest(*link) for link in _links_on_the_way(folders)),
    }
    return base


#: The record's one field that says how it was made. Without it, the record is one made before
#: the field was written. Its parts: ``form``, always :data:`FORM`; ``folders``, for each revert
#: root the nearest folder above it that was there; and ``links``, a digest of each link met on
#: the way to one of those folders, by where it stands and what it names (a digest, since a link
#: may name where the protected material really is).
MADE = "made"
#: The one way this code makes a record: a root's exceptions count for that root alone, and a
#: new link above a root is reported.
FORM = 1


def _made(base: dict[str, Any]) -> dict[str, Any] | None:
    """How the record says it was made; ``None`` for one from before records said it.

    Raises:
        RecordFormError: the field is there and is not one this code writes.
    """
    if MADE not in base:
        return None
    made = base[MADE]
    if (
        not isinstance(made, dict)
        or set(made) != {"form", "folders", "links"}
        or type(made["form"]) is not int
        or made["form"] != FORM
        or not all(
            isinstance(made[part], list) and all(isinstance(one, str) for one in made[part])
            for part in ("folders", "links")
        )
        or not all(_has_one_above(root, set(made["folders"])) for root in base["revert_roots"])
    ):
        msg = (
            "the sentinel's record of this session does not say in a known way how it was made, "
            "so nothing was compared with it or put back"
        )
        raise RecordFormError(msg)
    return made


def _has_one_above(path: str, folders: set[str]) -> bool:
    here = os.path.dirname(path)
    while here not in folders:
        if here == os.path.dirname(here):
            return False
        here = os.path.dirname(here)
    return True


def _folders_above(roots: list[str]) -> list[str]:
    """For each root, the nearest folder above it that is there, reached as the root is."""
    found: set[str] = set()
    for root in roots:
        here = os.path.dirname(root)
        while not os.path.isdir(here) and here != os.path.dirname(here):
            here = os.path.dirname(here)
        found.add(here)
    return sorted(found)


#: The most links one way is followed through: no system follows more (32 on macOS, 40 on
#: Linux), so a folder behind more was not reached at the session's first hook either.
_MOST_LINKS = 40


def _links_on_the_way(folders: list[str]) -> list[tuple[str, str]]:
    """Every link the system follows to reach ``folders``: where it stands, and what it names.

    Each part is looked at once however many folders share it, since this runs at every hook. A
    link's own way is followed too: a folder a link led to from the start can itself be moved.
    What a link names is a session's to write, so its parts are taken one after the other and
    never by a call within a call, which a long name could make fail.
    """
    links: dict[str, str] = {}
    leads: dict[str, str] = {}
    for folder in folders:
        here, followed = "/", 0
        # The parts still to come, the next one last. A link's own path, as a tuple, stands
        # where the way through it ends.
        ahead: list[str | tuple[str]] = [*reversed(folder.split("/"))]
        while ahead:
            part = ahead.pop()
            if isinstance(part, tuple):
                leads[part[0]] = here
                continue
            if part in ("", "."):
                continue
            if part == "..":
                here = os.path.dirname(here)
                continue
            step = os.path.join(here, part)
            if step not in leads:
                # Set before the link is followed: each is followed once, so one that loops ends.
                leads[step] = step
                try:
                    names = os.readlink(step)
                except OSError:
                    pass  # no link, or nothing there, or no way to it for the put-back either
                else:
                    links[step] = names
                    followed += 1
                    if followed > _MOST_LINKS:
                        break
                    ahead.append((step,))
                    ahead.extend(reversed(names.split("/")))
                    here = "/" if names.startswith("/") else here
                    continue
            here = leads[step]
    return list(links.items())


def _link_digest(where: str, names: str) -> str:
    return hashlib.sha256(f"{where}\0{names}".encode(errors="surrogateescape")).hexdigest()


def _new_links(made: dict[str, Any] | None) -> list[str]:
    """The links above a revert root that were not there, or named another place, at the start.

    A folder above a root that is moved, with a link to it left in its place, leaves every file
    of the root as it was, so no comparison of the files sees it.
    """
    if made is None:
        return []
    was = set(made["links"])
    return sorted(
        where
        for where, names in _links_on_the_way(made["folders"])
        if _link_digest(where, names) not in was
    )


def _left_out(
    base: dict[str, Any], made: dict[str, Any] | None, config: ConfigView
) -> dict[str, list[str]]:
    """What the walk of each revert root leaves out: its own exceptions.

    An older record was made with every root's exceptions left out of every walk. It holds no
    entry for a root that lies in one, so it is compared the same way: anything else would take
    what it passed over for new, and move it aside.
    """
    if made is None:
        everyone: list[str] = base.get("revert_exceptions", [])
        return dict.fromkeys(base["revert_roots"], everyone)
    return _exceptions(config, "revert")


def _anchors(roots: list[str], worktree: str) -> dict[str, list[Any]]:
    """For each revert root outside the worktree, the directory its put-back is held to.

    The nearest directory above the root that is there at the session's start and is no link,
    by its path, device and inode. The put-back opens it, holds it to that identity, and reaches
    the root's parent from it one part at a time without following a link (:func:`_held_parent`),
    so a link the session made above the root (a ``.config`` in its home pointing elsewhere) is
    refused in words, never followed by a hook that runs outside the sandbox.
    """
    top = worktree.rstrip("/")
    found: dict[str, list[Any]] = {}
    for root in roots:
        if root == top or root.startswith(top + "/"):
            continue
        here = os.path.dirname(root)
        while True:
            try:
                st = os.lstat(here)
            except OSError:
                st = None
            if st is not None and stat.S_ISDIR(st.st_mode):
                found[root] = [here, st.st_dev, st.st_ino]
                break
            up = os.path.dirname(here)
            if up == here:
                break
            here = up
    return found


#: The answer where a directory a protected root outside the worktree lies beneath is no longer
#: the one recorded, or a part of the way down to it is a link.
ANCHOR_NOT_HELD = (
    "A directory above a protected path outside the worktree ({path}) is no longer the one the "
    "session started with, or is a link, so nothing was put back there and every call is refused."
)


def _held_parent(root: str, anchor: list[Any], *, make: bool) -> int | None:
    """The root's parent, reached from its anchor without following a link, as a descriptor.

    The anchor is opened and held to its recorded identity; each part below it is opened with no
    link followed. A part that is missing is made, as a directory of the session's own, only
    where ``make`` (something recorded beneath the root is to be put back); else ``None``: the
    root is not there, and nothing of it was recorded.

    Raises:
        OSError: the anchor is not the recorded directory, or a part is a link or no directory.
    """
    where, device, inode = anchor
    fd = os.open(where, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_CLOEXEC", 0))
    try:
        st = os.fstat(fd)
        if (st.st_dev, st.st_ino) != (device, inode):
            raise OSError(errno.ESTALE, "the directory is not the one recorded")
        below = os.path.relpath(os.path.dirname(root), where)
        for part in [] if below == "." else below.split("/"):
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
            try:
                nxt = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not make:
                    os.close(fd)
                    return None
                os.mkdir(part, 0o700, dir_fd=fd)
                nxt = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = nxt
    except BaseException:
        os.close(fd)
        raise
    return fd


def _depth(path: str) -> int:
    return path.count("/")


class _Here:
    """How the put-back names a path: beneath the worktree, relative to the directory it holds.

    Where the configuration records the worktree's identity, the put-back opens the worktree once
    (no link followed), holds it to that identity and makes it the process's working directory;
    each path beneath the worktree is then named relative to it. So a write the sentinel makes
    lands in the directory the session was installed in, whatever the worktree's path is renamed
    to or replaced by meanwhile. Every other path is named as it is.
    """

    def __init__(self, worktree: str | None) -> None:
        """``worktree`` is the path named relative to the held directory, or ``None``."""
        self.worktree = worktree.rstrip("/") if worktree is not None else None

    def __call__(self, path: str) -> str:
        """``path`` as the put-back opens it."""
        top = self.worktree
        if top is None:
            return path
        if path == top:
            return "."
        if path.startswith(top + "/"):
            return "." + path[len(top) :]
        return path

    def back(self, named: str) -> str:
        """The recorded path a name :meth:`__call__` gave stands for."""
        if self.worktree is None or not (named == "." or named.startswith("./")):
            return named
        return self.worktree + named[1:]

    def signatures(self, roots: list[str], exclude: dict[str, list[str]]) -> dict[str, Any]:
        """:func:`take_signatures` of ``roots``, named here, keyed by the recorded paths.

        Each root is walked without what ``exclude`` names for it. A root that lies beneath one
        of those is passed over whole, as a walk by its recorded path passes over it: an
        exclusion above the directory held (in an older record, the session's own work in a root
        withheld whole, holding the session's home) is named as it is, and could not otherwise
        match a root named relative to that directory.
        """
        taken: dict[str, Any] = {}
        for root in roots:
            own = exclude.get(root, [])
            if not _beneath_any(root, own):
                taken |= take_signatures([self(root)], [self(e) for e in own])
        return {self.back(p): sig for p, sig in taken.items()}


#: The answer where the worktree, opened for the put-back, is not the directory recorded.
WORKTREE_NOT_HELD = (
    "The session's worktree is no longer the directory it was installed in, so nothing was put "
    "back and every call is refused."
)


def _cwd() -> int:
    """The process's working directory, held open to go back to; the root where it is gone."""
    try:
        return os.open(".", os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return os.open("/", os.O_RDONLY | os.O_DIRECTORY)


def _hold_worktree(config: ConfigView) -> int | None:
    """The worktree, opened with no link followed and held to its identity, as working directory.

    ``None`` where the configuration records no identity.

    Raises:
        OSError: it cannot be opened so, or it is not the recorded directory.
    """
    identity = config.worktree_identity
    if identity is None:
        return None
    fd = os.open(
        config.worktree, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        st = os.fstat(fd)
        if (st.st_dev, st.st_ino) != (identity.device, identity.inode):
            raise OSError(errno.ESTALE, "the worktree is not the directory recorded")
        os.fchdir(fd)
    except BaseException:
        os.close(fd)
        raise
    return fd


#: What this process needs of a directory it lists, enters and replaces files in.
_OPEN_DIRECTORY = 0o700
_LISTED = 0o500


#: The error of a path whose way down holds a link, or something else that is no folder.
THROUGH_A_LINK = "a part of the path above it is a link or no folder, so nothing was done there"


def _set_mode(path: str, mode: int) -> None:
    """``path``'s mode, set on what stands at the path itself: a link there is never followed.

    macOS sets a mode without following the last part. Linux has no such call: the file is held
    by a descriptor that follows no link and needs no permission on it, and its mode is set
    through that descriptor's own name. A link in a part above the last is followed on both, so
    a caller looks at those first (:func:`_reached_by_folders`).

    Raises:
        OSError: the mode could not be set, or a link stands at the path.
    """
    if os.chmod in os.supports_follow_symlinks:
        os.chmod(path, mode, follow_symlinks=False)
        return
    fd = os.open(path, getattr(os, "O_PATH", os.O_RDONLY) | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        if stat.S_ISLNK(os.fstat(fd).st_mode):
            raise OSError(errno.ELOOP, "a link stands where a mode was to be set", path)
        os.chmod(f"/proc/self/fd/{fd}", mode)
    finally:
        os.close(fd)


def _reached_by_folders(named: str, root: str) -> bool:
    """Whether every part above ``named`` is a real folder, as far down as anything is there.

    Looked at from the directory held, for a path named relative to it (:class:`_Here`), and
    from ``root``, itself included, for any other. Below a part that is missing nothing exists.
    """
    held = named.startswith("./")
    current = "." if held else os.path.dirname(root)
    for part in os.path.dirname(named)[len(current) :].split("/"):
        if not part:
            continue
        current = os.path.join(current, part)
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            return True
        if not stat.S_ISDIR(st.st_mode):
            return False
    return True


class _Directories:
    """The directories one put-back opens to reach what lies in them, and closes again after.

    A command can take a directory's permissions away, and a protected directory may have been
    read-only all along. Either stops the put-back of the files in it, so a directory in the way
    is opened for this user, and every recorded directory is given its recorded mode at the end.
    None is opened, closed or put back through a link above it (:meth:`real`).
    """

    def __init__(self, here: _Here, recorded: dict[str, Entry], roots: list[str]) -> None:
        """``here`` names the paths, and ``recorded`` is every entry under ``roots``."""
        self.here = here
        self.recorded = recorded
        self.roots = roots
        #: The mode each directory had when it was opened.
        self.was: dict[str, int] = {}

    def real(self, path: str) -> bool:
        """Whether what is done at ``path`` is done there, and not where a link above it leads."""
        named = self.here(path)
        return all(
            _reached_by_folders(named, self.here(root))
            for root in self.roots
            if _beneath_any(path, [root])
        )

    def open(self, path: str) -> bool:
        """Open the directory at ``path``. False for anything else, or where it was opened."""
        st = os.lstat(self.here(path))
        if not stat.S_ISDIR(st.st_mode) or path in self.was or not self.real(path):
            return False
        self.was[path] = stat.S_IMODE(st.st_mode)
        _set_mode(self.here(path), self.was[path] | _OPEN_DIRECTORY)
        return True

    def reach(self, path: str) -> None:
        """Open the directory ``path`` lies in, if it is a protected one shut to this user."""
        parent = os.path.dirname(path)
        if parent not in self.recorded:
            return
        try:
            mode = os.lstat(self.here(parent)).st_mode
        except FileNotFoundError:
            return
        if mode & _OPEN_DIRECTORY != _OPEN_DIRECTORY:
            self.open(parent)

    def walk(self, roots: list[str], exclude: dict[str, list[str]]) -> dict[str, Any]:
        """:meth:`_Here.signatures`, opening each directory that lists its names and no more."""
        while True:
            try:
                found = self.here.signatures(roots, exclude)
            except PermissionError as exc:
                shut = os.path.dirname(self.here.back(str(exc.filename)))
                if not _beneath_any(shut, roots) or not self.open(shut):
                    raise
                continue
            for path, mode in self.was.items():
                if path in found:
                    found[path] = (found[path][0], mode, *found[path][2:])
            return found

    def walk_all(self, roots: list[str], exclude: dict[str, list[str]]) -> dict[str, Any]:
        """:meth:`walk`, with every directory opened that could be listed when recorded.

        One that could not be listed then is left shut: what lies in it was never recorded, and
        would be taken for new.
        """
        while True:
            found = self.walk(roots, exclude)
            shut = [
                path
                for path, sig in found.items()
                if sig[0] == "dir"
                and path not in self.was
                and sig[1] & _LISTED != _LISTED
                and (was := self.recorded.get(path)) is not None
                and was.signature[0] == "dir"
                and was.signature[1] & _LISTED == _LISTED
            ]
            opened = False
            for path in shut:
                # One that cannot be opened keeps no other path from its put-back: what is wrong
                # in it is told when that path is come to.
                with contextlib.suppress(OSError):
                    opened = self.open(path) or opened
            if not opened:
                return found  # nothing new to see: looking again would never end

    def close(self) -> None:
        """Give every recorded directory its recorded mode, deepest first.

        One that cannot be given it, or is not there, is found by the comparison that follows.
        """
        for path in sorted(self.recorded, key=_depth, reverse=True):
            entry = self.recorded[path]
            if entry.signature[0] != "dir":
                continue
            with contextlib.suppress(OSError):
                mode = os.lstat(self.here(path)).st_mode
                if (
                    stat.S_ISDIR(mode)
                    and stat.S_IMODE(mode) != entry.signature[1]
                    and self.real(path)
                ):
                    _set_mode(self.here(path), entry.signature[1])


def _restore_entry(
    path: str, entry: Entry, state: _State, sealed: frozenset[str], recorded: str | None = None
) -> None:
    """Make ``path`` what ``entry`` was; ``recorded`` is its recorded path, where it is named so."""
    kind = entry.signature[0]
    mode = entry.signature[1]
    if kind == "dir":
        # Open to this process until everything beneath it is back: :func:`_revert` gives it its
        # recorded mode last.
        os.makedirs(path, exist_ok=True)
        _set_mode(path, mode | _OPEN_DIRECTORY)
    elif kind == "file" and entry.digest is not None and (recorded or path) not in sealed:
        # A sealed file has no bytes kept: it stays as it is, and the check after the
        # put-back reports it as not put back.
        state.blobs.restore(path, entry.digest, mode)
    elif kind == "link" and entry.link is not None:
        os.symlink(entry.link, path)


def _revert_held(
    base: dict[str, Any],
    state: _State,
    config: ConfigView,
    held: int | None,
    exclude: dict[str, list[str]],
    spare: frozenset[str] = frozenset(),
    left: set[str] | None = None,
) -> tuple[list[str], list[str], str | None, OSError | None]:
    """Put every revert root back, each relative to the directory its put-back is held to.

    The roots beneath the worktree, relative to the held worktree (:class:`_Here`); each root
    outside it that has an anchor (:func:`_anchors`), relative to its parent reached from that
    anchor (:func:`_held_parent`); a root with none (a session's state from before anchors were
    recorded) by its path, as before. Returns what was put back, what could not be, the first
    root whose way down could not be held (nothing is put back for such a root), and the first
    failure that left a path as it should not be. Neither keeps another root from its put-back.
    """
    anchors: dict[str, list[Any]] = base.get("anchors") or {}
    roots: list[str] = base["revert_roots"]
    top = config.worktree.rstrip("/")
    inside = [r for r in roots if held is not None and (r == top or r.startswith(top + "/"))]
    apart = [r for r in roots if r not in inside and r in anchors]
    rest = [r for r in roots if r not in inside and r not in apart]
    put_back: list[str] = []
    failed: list[str] = []
    refused: str | None = None
    errors: list[OSError] = []
    groups: list[tuple[list[str], _Here, int | None]] = []
    if inside:
        groups.append((inside, _Here(config.worktree if held is not None else None), held))
    for root in apart:
        recorded = bool(_watched(base["revert"], [root], exclude))
        try:
            parent = _held_parent(root, anchors[root], make=recorded)
        except OSError:
            refused = refused or root
            continue
        if parent is None:
            continue  # not there, and nothing of it recorded: nothing to put back
        groups.append(([root], _Here(os.path.dirname(root)), parent))
    if rest:
        groups.append((rest, _Here(None), None))
    for group, here, fd in groups:
        if not group:
            continue
        met: list[OSError] = []
        try:
            if fd is not None:
                os.fchdir(fd)
            done, missed = _revert(base, state, exclude, here, group, spare, left, met)
            put_back += done
            failed += missed
        except OSError as exc:
            met.append(exc)
        finally:
            if fd is not None and fd != held:
                os.close(fd)
        if fd is not None and fd != held:
            # Named by its recorded path, as it was before the put-back was held to the
            # anchor: a failing hook names a protected path only by its label.
            for failure in met:
                for attr in ("filename", "filename2"):
                    named = getattr(failure, attr)
                    if isinstance(named, str):
                        setattr(failure, attr, here.back(named))
        errors += met
    return sorted(set(put_back)), sorted(set(failed)), refused, errors[0] if errors else None


def _revert(
    base: dict[str, Any],
    state: _State,
    exclude: dict[str, list[str]],
    here: _Here | None = None,
    roots: list[str] | None = None,
    spare: frozenset[str] = frozenset(),
    left: set[str] | None = None,
    errors: list[OSError] | None = None,
) -> tuple[list[str], list[str]]:
    """Put the revert roots back. Returns (paths put back, paths that could not be).

    A path that fails stops no other. Its failure is added to ``errors`` if the path is not as
    recorded at the end. ``exclude`` is what the walk of each root leaves out (:func:`_left_out`).

    Every path is opened as ``here`` names it (:class:`_Here`), and recorded by its own. A sandbox
    placeholder at a path of ``spare`` is left where it is, in either walk, and added to ``left``
    (:func:`sandbox_names`).
    """
    here = here or _Here(None)
    roots = base["revert_roots"] if roots is None else roots
    mine = _watched(base["revert"], roots, exclude)
    found: dict[str, Any] | None
    try:
        found = here.signatures(roots, exclude)
    except PermissionError:
        found = None  # a directory that lists its names and no more: opened and walked below
    if found is not None:
        spared = _left_to_the_sandbox(found, mine, spare)
        for path in spared:
            del found[path]
        if left is not None:
            left.update(spared)
    if found == {p: tuple(raw[0]) for p, raw in mine.items()}:
        # Every path is where it was, with the signature it had: nothing moved,
        # so there is nothing to put back and nothing to verify. That is every
        # call but the rare one where something changed, and it spares the two
        # further walks the path below takes.
        return [], []
    recorded = {p: _entry(raw) for p, raw in mine.items()}
    sealed = frozenset(base.get("sealed", ()))
    directories = _Directories(here, recorded, roots)
    try:
        current = directories.walk_all(roots, exclude)
    except OSError as exc:
        # Nothing was changed yet. One root that cannot be walked keeps no other from its
        # put-back: each is taken alone, and the one is told as not put back.
        if len(roots) == 1:
            if errors is not None:
                errors.append(exc)
            return [], list(roots)
        alone = [_revert(base, state, exclude, here, [r], spare, left, errors) for r in roots]
        return (
            sorted({path for done, _ in alone for path in done}),
            sorted({path for _, missed in alone for path in missed}),
        )
    spared = _left_to_the_sandbox(current, mine, spare)
    for path in spared:
        del current[path]
    if left is not None:
        left.update(spared)
    touched: list[str] = []
    moved: list[str] = []
    met: dict[str, OSError] = {}

    def put_back(path: str) -> bool:
        """Put one path back; whether anything was done to it."""
        was, now = recorded.get(path), current.get(path)
        named = here(path)
        if was is not None and was.signature == now:
            return False
        if not directories.real(path):
            raise OSError(errno.ELOOP, THROUGH_A_LINK, named)
        if now is None:
            directories.reach(path)
            _restore_entry(named, recorded[path], state, sealed, path)
            return True
        if was is None or was.signature[0] != now[0]:
            directories.reach(path)
            if now[0] == "dir" and now[1] & _OPEN_DIRECTORY != _OPEN_DIRECTORY:
                directories.open(path)  # one this user cannot write to cannot be moved
            quarantine(named, state.quarantine)
            moved.append(path)
            if was is not None:
                _restore_entry(named, was, state, sealed, path)
            return True
        if now[0] == "file":
            if path in sealed and file_digest(named) == was.digest:
                # Its bytes are what they were; only its mode can have moved.
                if now[1] == was.signature[1]:
                    return False
                _set_mode(named, was.signature[1])
                return True
            if now[1] == was.signature[1] and file_digest(named) == was.digest:
                return False
            directories.reach(path)
            _restore_entry(named, was, state, sealed, path)
            return True
        if now[0] == "link" and os.readlink(named) != was.link:
            directories.reach(path)
            quarantine(named, state.quarantine)
            _restore_entry(named, was, state, sealed, path)
            return True
        # A directory's own mode is given back last, once everything in it is (``close``).
        return bool(now[0] == "dir" and now[1] != was.signature[1])

    def each(changed: list[str]) -> None:
        # One path that cannot be put back stops no other's put-back. The comparison at the end
        # decides: what counts is how it was left, so one that has meanwhile gone is no failure.
        for path in changed:
            if any(path.startswith(m.rstrip("/") + "/") for m in moved):
                continue
            if path not in current and any(path.startswith(m.rstrip("/") + "/") for m in met):
                # What it lies in is not back: whatever stands there is not its own folder.
                continue
            try:
                if put_back(path):
                    touched.append(path)
            except OSError as exc:
                met[path] = exc

    each(sorted(set(current) - set(recorded), key=_depth))
    each(sorted(set(current) & set(recorded), key=_depth))
    # What a moved entry held is looked for again: it is put back with what was never there.
    current = directories.walk(roots, exclude)
    moved.clear()
    each(sorted(set(recorded) - set(current), key=_depth))
    directories.close()
    # Verify, and take the restored files' new signatures as the baseline: a
    # replaced file has a new inode, with the content it had before.
    after = here.signatures(roots, exclude)
    # A placeholder the sandbox laid between the two walks is no path that was not put back.
    spared = _left_to_the_sandbox(after, recorded, spare)
    for path in spared:
        del after[path]
    if left is not None:
        left.update(spared)
    failed = sorted(set(after) ^ set(recorded))
    for path, entry in recorded.items():
        if (
            path in after
            and after[path] != entry.signature
            and not _is_as_recorded(here(path), after[path], entry)
        ):
            failed.append(path)
        elif path in after and after[path] != entry.signature and not directories.real(path):
            # What a link above it leads to is not the path, whatever it holds: it can be changed
            # there later, so it never becomes what the next call compares with.
            failed.append(path)
            continue
        if path in after:
            base["revert"][path] = [list(after[path]), entry.digest, entry.link]
    if errors is not None:
        errors += [exc for path, exc in met.items() if path in failed]
    # A path that was tried and is still wrong was not put back.
    return sorted(set(touched) - set(failed)), sorted(set(failed))


def _is_as_recorded(path: str, now: Any, entry: Entry) -> bool:
    """Whether ``path``, whose signature is ``now``, holds what ``entry`` recorded."""
    kind, mode = entry.signature[:2]
    if now[0] != kind or (kind in ("file", "dir") and now[1] != mode):
        return False
    try:
        if kind == "file":
            return file_digest(path) == entry.digest
        return kind != "link" or os.readlink(path) == entry.link
    except OSError:
        return False


def _beneath_any(path: str, roots: list[str]) -> bool:
    return any(path == r or path.startswith(r.rstrip("/") + "/") for r in roots)


def _watched(
    recorded: dict[str, Any], roots: list[str], exclude: dict[str, list[str]]
) -> dict[str, Any]:
    """The recorded entries the walks of ``roots`` come to: beneath one, and not left out of it.

    An entry in one root's exception belongs to another root. Taken for the first root's, it
    would be missing from that root's walk, and be put back where nothing was wrong.
    """
    named, bases = set(roots), tuple(r.rstrip("/") + "/" for r in roots)
    beneath = {p: raw for p, raw in recorded.items() if p in named or p.startswith(bases)}
    own: dict[str, Exclusions] = {r: _exclusions(exclude[r]) for r in roots if exclude.get(r)}
    if not own:
        return beneath  # most roots have none, and this runs for each at every hook
    return {
        path: raw
        for path, raw in beneath.items()
        if any(
            _beneath_any(path, [root]) and not (root in own and _excluded(path, own[root]))
            for root in roots
        )
    }


def _placeholder_shaped(sig: Any) -> bool:
    """Whether a signature is the Linux sandbox's placeholder: empty, read-only, one name.

    The shape :mod:`physgate.oslayer.placeholders` sweeps (that module is not imported here: a
    hook loads only what its hot path needs). A regular file, no byte, no write permission for
    anyone, a single link: it holds nothing to read and names nothing else.
    """
    kind, mode, _dev, _ino, size, _mtime, _ctime, links = sig
    return kind == "file" and size == 0 and links == 1 and not mode & 0o222


def sandbox_names(config: ConfigView, event: str | None) -> frozenset[str]:
    """The paths where a placeholder of the Linux sandbox is left alone at this hook.

    On Linux, Claude Code holds each write- or read-denied path that does not exist with an empty,
    read-only placeholder file while a sandboxed command runs, binds it into the command's
    bubblewrap, and removes it after (measured on 2.1.301). Every path the OS layer's deny lists
    can name is one of these: a protected root, a held-out or answer-key path, the reviewers'
    material. A hook of another tool call that runs meanwhile (tool calls can run in parallel)
    sees the placeholder as a new entry under a protected root. Moved aside, bubblewrap then
    finds no source to bind and aborts the command; appearing between the put-back's two walks,
    it is a path that could not be put back, and every later call is refused.

    So, only where the session runs inside the OS layer, and at every hook but ``SessionEnd``:
    an entry at exactly one of these paths, absent when the session started, whose signature is
    a placeholder's, is left where it is and is no change. At ``SessionEnd`` no command of the
    session runs, so one left there is moved aside like any new entry. Anything else at such a
    path (a byte, a write bit, a second name, a directory, a link) is a change, as before.
    """
    if not config.os_layer or event == "SessionEnd":
        return frozenset()
    return frozenset(
        {
            *(root.path for root in config.protected_roots),
            *config.held_out,
            *config.answer_keys,
            *config.review_material,
        }
    )


def _left_to_the_sandbox(
    found: dict[str, Any], recorded: dict[str, Any], spare: frozenset[str]
) -> set[str]:
    """The entries of ``found`` that are sandbox placeholders left alone (:func:`sandbox_names`)."""
    if not spare:
        return set()
    return {
        path
        for path, sig in found.items()
        if path in spare and path not in recorded and _placeholder_shaped(sig)
    }


def _journal_holds(journal: str, was: dict[str, Any]) -> int | None:
    """The journal's size now, or ``None`` where it no longer holds what the record ``was`` says.

    It holds where it is the same file, under its one name, and begins with the recorded bytes:
    what follows them was appended. One that cannot be read as a file holds nothing.
    """
    identity: list[int] | None = None
    links = 1
    try:
        read = _read_journal(journal)
    except OSError:
        return None
    if read is None:
        data = b""
    else:
        data, held = read
        identity, links = [held.st_dev, held.st_ino], held.st_nlink
    head = data[: was["size"]]
    same_file = was.get("identity") is None or identity == was["identity"]
    if (
        same_file
        and links == 1
        and was["size"] >= 0
        and len(data) >= was["size"]
        and hashlib.sha256(head).hexdigest() == was["digest"]
    ):
        return len(data)
    return None


def _never_held() -> dict[str, Any]:
    """The recorded state no journal matches (:func:`_journal_holds`): every later check halts."""
    return {"size": -1, "digest": "", "blob": None, "identity": [-1, -1]}


def _check_journals(
    base: dict[str, Any], state: _State
) -> tuple[list[str], list[tuple[str, int, int]]]:
    """Journals changed, and appends seen: (journal, first byte, end), end exclusive.

    A changed journal is never put back: the store holds it open (the module's account). Its
    recorded state becomes one nothing matches, so that it is found again at every later check,
    whatever it holds by then: a check stopped before it logs the finding loses nothing.
    """
    changed = []
    appended: list[tuple[str, int, int]] = []
    for root, was in base["journal"].items():
        journal = os.path.join(root, "journal.jsonl")
        if was is None:
            base["journal"][root] = _journal_state(root, state.blobs)
            continue
        now = _journal_holds(journal, was)
        if now is None:
            changed.append(journal)
            base["journal"][root] = _never_held()
        elif now > was["size"]:
            # Appended to: the orchestrator does that, and so could anything
            # that got past the first layer. The two cannot be told apart
            # here, so the append is recorded with the call it was seen after
            # and its byte range, for the orchestrator to match against its
            # own writes; its stale-handle guard is the second layer.
            appended.append((journal, was["size"], now))
            base["journal"][root] = _journal_state(root, state.blobs)
    return changed, appended


def _journals_not_held(base: dict[str, Any], config: ConfigView) -> list[str]:
    """The journals that changed, where the comparison failed: one not compared is one. No raise."""
    changed = []
    after: dict[str, Any] = {}
    for root in _roots(config, "journal"):
        journal = os.path.join(root, "journal.jsonl")
        try:
            was = after[root] = base["journal"][root]
            held = was is None or _journal_holds(journal, was) is not None
        except Exception:  # noqa: BLE001 - "not compared" is never read as "not changed"
            held = False
        if not held:
            changed.append(journal)
            after[root] = _never_held()
    base["journal"] = after
    return changed


def _journal_change_told(config: ConfigView, session_id: str) -> bool:
    """Whether the hook log holds the session's own finding of a changed journal already."""
    try:
        with open(os.path.join(config.state_dir, LOG_NAME), "rb") as handle:
            lines = handle.read().split(b"\n")
    except OSError:
        return False
    for line in lines:
        try:
            told = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(told, dict)
            and told.get("hook") == "sentinel"
            and told.get("session") == session_id
            and told.get("decision") == "journal changed"
        ):
            return True
    return False


def _check_records(base: dict[str, Any]) -> list[dict[str, Any]]:
    """Every run record that is not what it was when the session started, with what changed.

    The record of the start is never moved on: a change is found again at every later check, so
    every later call is refused while it stands, and the last check reports it as it is then.
    """
    return [
        found
        for path, was in sorted(base.get("records", {}).items())
        if (found := _record_change(path, was)) is not None
    ]


def _code_record(path: str, *, hashed: bool = True) -> list[Any]:
    return [list(signature(os.lstat(path))), file_digest(path) if hashed else None]


def _halt_record(config: ConfigView) -> dict[str, list[Any]]:
    """The halt class's record: loaded code and the rare paths' code, taken at the first hook.

    The code this process loaded is hashed, as before, so a touch that changes no
    byte is not a change. Two kinds of file are recorded by signature alone: the
    interpreter binary (31 MB on the server) and the rare paths' code (about 250
    files, 13 MB), which together cost the first hook more than every check it
    runs. Nothing touches either legitimately, and the signature caught every
    attack measured against it, so with no digest to excuse a touch, any move of
    their signature is a change.
    """
    loaded = set(_loaded_code(config))
    unhashed = {os.path.realpath(sys.executable)}
    record = {p: _code_record(p, hashed=p not in unhashed) for p in loaded}
    for path in _loaded_code(config, _lazy_code()):
        if path not in record:
            record[path] = _code_record(path, hashed=False)
    return record


def _check_halt(base: dict[str, Any], config: ConfigView) -> list[str]:
    """Loaded code whose bytes changed. Hashed only where the signature moved."""
    changed = []
    for path, (sig, digest) in base["halt"].items():
        try:
            if list(signature(os.lstat(path))) == sig:
                continue
            if digest is None or file_digest(path) != digest:
                changed.append(path)
        except OSError:
            changed.append(path)
    for path in _loaded_code(config):
        if path not in base["halt"]:
            base["halt"][path] = _code_record(path)
    return changed


def _expected_body(head: Head) -> bytes:
    # The store's own function for what a node file holds, so the comparison is
    # against what writing actually produces. It is a pure function; calling it
    # opens nothing. Imported here, because importing the state package loads
    # the validation library, and this runs only when the store has changed.
    from physgate.state import node_file_body

    return node_file_body(*head).encode()


def _node_files(root: str) -> dict[str, str]:
    """Node id to path, for every name the store would serve a node from."""
    nodes = os.path.join(root, "nodes")
    if not os.path.isdir(nodes):
        return {}
    return {
        name[: -len(".json")]: os.path.join(nodes, name)
        for name in sorted(os.listdir(nodes))
        if name.endswith(".json")
    }


def _nodes_record(
    root: str, found: dict[str, Head], pending: list[str] | None = None
) -> dict[str, Any]:
    watched = [os.path.join(root, "journal.jsonl"), os.path.join(root, "nodes")]
    return {
        "sigs": {p: list(sig) for p, sig in take_signatures(watched).items()},
        "revs": {node_id: head[0] for node_id, head in found.items()},
        # Nodes excused as a write in progress, checked again at the next hook.
        "pending": sorted(pending or ()),
    }


def _read_as_the_store_does(path: str) -> bytes | None:
    """A node file's bytes, or ``None`` for anything but a regular file read whole.

    A link in a node file's place is not read through, and a FIFO or a device is
    never read from (opened without blocking, then refused): each is a mismatch,
    and the rebuild replaces it. A FIFO read would otherwise hang the hook.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return None
        with os.fdopen(fd, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def _node_path(root: str, node_id: str) -> str | None:
    """The file the store serves ``node_id`` from under ``root``, or ``None``.

    A name read from the journal becomes a path only through the store's own name
    rule, so a separator, a parent reference, an absolute name, a NUL or a final
    newline never reaches the filesystem. Where the root itself really is, links
    above it included, is held to the session's first check (:func:`_check_nodes`).
    """
    from pathlib import Path

    from physgate.state import DesignStateError, node_file_path

    try:
        return str(node_file_path(Path(root, "nodes"), node_id))
    except DesignStateError:
        return None


#: One node finding: the path named on record, the store root, and the node to
#: rebuild, or ``None`` when there is nothing the sentinel may rebuild.
NodeFinding = tuple[str, str, str | None]


def _check_nodes(base: dict[str, Any]) -> list[NodeFinding]:
    """Node files that do not hold what the journal says, read-only; nothing is written.

    A node the journal names whose file is missing is a finding too: the store
    would serve nothing for it until its next open, and a deleted file is as far
    from the journal as a rewritten one. A node directory replaced by a link is a
    finding, and so is a journal line naming a node no store could serve; neither
    is turned into a path to read or write.

    The orchestrator writes a node in two steps, the journal line and then the
    file, and a check can land between them. So the journal is read again
    before deciding, and a file is not a finding if it matches the journal as
    it now stands, or if its node has a newer journal line than the last check
    saw: that is the orchestrator's write in progress, a new node's file not yet
    written included. A file whose node's newest line was already seen, and
    which still does not match or is still missing, is a finding.
    """
    findings: list[NodeFinding] = []
    reals = base.setdefault("node_roots", {})
    for root, was in base.get("nodes", {}).items():
        # Where the root really is, links above it included, as at the first check: a
        # root that now resolves elsewhere serves other files under the same names.
        real = os.path.realpath(root)
        if reals.setdefault(root, real) != real:
            findings.append((root, root, None))
            continue
        journal = os.path.join(root, "journal.jsonl")
        nodes = os.path.join(root, "nodes")
        watched = [journal, nodes]
        now = {p: list(sig) for p, sig in take_signatures(watched).items()}
        # A node excused at the last check as a write in progress is checked again now,
        # whatever the signatures say.
        if now == was["sigs"] and not was.get("pending"):
            continue
        found = heads(root)
        if os.path.islink(nodes):
            findings.append((nodes, root, None))
            base["nodes"][root] = _nodes_record(root, found)
            continue
        files = _node_files(root)
        suspects = [
            (node_id, path)
            for node_id, path in files.items()
            if node_id not in found
            or _read_as_the_store_does(path) != _expected_body(found[node_id])
        ]
        unservable = False
        for node_id in sorted(found):
            path = _node_path(root, node_id)
            if path is None:
                unservable = True
            elif node_id not in files:
                suspects.append((node_id, path))
        if unservable:
            # The orchestrator never writes such a line, so it is no write in
            # progress: the journal itself is named, and nothing is rebuilt for it.
            findings.append((journal, root, None))
        pending: list[str] = []
        if suspects:
            found = heads(root)
            for node_id, path in suspects:
                head = found.get(node_id)
                if head is not None and _read_as_the_store_does(path) == _expected_body(head):
                    continue
                if head is not None and head[0] > was["revs"].get(node_id, 0):
                    pending.append(node_id)
                    continue
                findings.append((path, root, node_id if head is not None else None))
        base["nodes"][root] = _nodes_record(root, found, pending)
    return findings


#: How often a rebuild is retried when the orchestrator writes the same node meanwhile.
_REBUILD_ATTEMPTS = 3


def _restore_nodes(base: dict[str, Any], findings: list[NodeFinding]) -> list[str]:
    """Rebuild each mismatched node file from the journal. Returns the files rebuilt.

    The journal is the authority, so the file is written as the journal's newest
    line for its node says, with the store's own write: atomic, and following no
    link. A file the journal never named has nothing to be rebuilt from and is
    left for the store, whose next open refuses it or moves it aside. Nothing is
    written into a node directory that is a link, and the only directory ever
    made is the store's own node directory, by its fixed name.

    The orchestrator may write the same node meanwhile: its journal line, then
    its file. If its file lands before this one, this one would be older, so the
    journal is read again after the write, and a node whose newest line moved is
    written again from the newer line.
    """
    # Imported here: the state package loads the validation library, and this
    # runs only when a node file has changed.
    from pathlib import Path

    from physgate.state import DesignStateError
    from physgate.state import store as graph

    restored: list[str] = []
    roots: set[str] = set()
    for path, root, node_id in findings:
        roots.add(root)
        if node_id is None:
            continue
        nodes = os.path.join(root, "nodes")
        if not os.path.lexists(nodes):
            # The whole directory was removed: made again as the store makes it, so
            # each file can be rebuilt.
            try:
                os.mkdir(nodes)
            except OSError:
                continue
        # Held again just before the write: the root where the first check found it, and
        # no link in the node directory's place. What changes between these lines and the
        # write is the residual.
        moved = os.path.realpath(root) != base.get("node_roots", {}).get(root)
        if moved or os.path.islink(nodes) or _node_path(root, node_id) != path:
            continue
        for _ in range(_REBUILD_ATTEMPTS):
            head = heads(root).get(node_id)
            if head is None:
                break
            try:
                graph.write_node_file(Path(nodes), node_id, *head)
            except (OSError, DesignStateError):
                break
            now = heads(root).get(node_id)
            if now is not None and now[0] == head[0]:
                restored.append(path)
                break
    for root in roots:
        # The rebuilt files are the record now, so the next check starts from them.
        base["nodes"][root] = _nodes_record(root, heads(root))
    return restored


def _check_logged(base: dict[str, Any], config: ConfigView) -> list[str]:
    roots = _roots(config, "log")
    now = {p: list(s) for p, s in take_signatures(roots).items()}
    changed = sorted(p for p in set(now) | set(base["log"]) if now.get(p) != base["log"].get(p))
    base["log"] = now
    return changed


def _check_withheld(
    base: dict[str, Any], config: ConfigView, named: Callable[[str], str]
) -> list[str]:
    """What is wrong with the files no session reads, as they are and against the record."""
    now, found = withheld.survey_found(_withheld_roots(config))
    recorded = {p: (i[0], i[1]) for p, i in base.get("withheld", {}).items()}
    return [
        *named_problems(found, named),
        *named_problems(withheld.changed_found(recorded, now), named),
    ]


def _event(
    config: ConfigView,
    hook_input: InputView,
    action: str,
    paths: list[str],
    extra: dict[str, Any] | None = None,
) -> None:
    append_log(
        config,
        (extra or {})
        | {
            "t": time.time(),
            "session": hook_input.session_id,
            "agent": hook_input.agent_id,
            "profile": config.profile,
            "role": config.role,
            "event": hook_input.hook_event_name,
            "tool": hook_input.tool_name,
            "tool_input": hook_input.tool_input,
            "hook": "sentinel",
            "decision": action,
            "paths": paths,
        },
    )


def _tell_journals_changed(config: ConfigView, hook_input: InputView, changed: list[str]) -> None:
    """Log a changed journal, once for the session.

    What is once on the log is read from the log, never from the record: the record's halt may
    name another cause, and a check may have been stopped before it wrote the line. A second line
    would be read, in the check after the session's stop, as a finding of that check's own.
    """
    if changed and not _journal_change_told(config, hook_input.session_id):
        _event(config, hook_input, "journal changed", changed)


def _halt_kept(
    base: dict[str, Any], state: _State, config: ConfigView, hook_input: InputView
) -> None:
    """Compare the journals in a session halted for whatever cause, then save its record.

    Nothing else is compared in such a session, and nothing is put back or rebuilt. A journal
    rewritten after the halt would otherwise be on no record, and its session's end be taken, or
    tried again, on it. An append is recorded as in any other check.
    """
    named = Namer(config, state.apart, base, total=True)
    appended: list[tuple[str, int, int]] = []
    try:
        changed, appended = _check_journals(base, state)
    except Exception:  # noqa: BLE001 - what failed may be the copy kept of an append
        changed = _journals_not_held(base, config)
    told = [named(p) for p in changed]
    try:
        state.save(base)
    finally:
        # A record that cannot be saved, on a full disk for example, may not cost the finding.
        _tell_journals_changed(config, hook_input, told)
    for journal, first, end in appended:
        _event(config, hook_input, "journal append", [named(journal)], {"bytes": [first, end]})


def check(hook_input: InputView, config: ConfigView) -> Decision:
    """Compare the protected paths with the session's record, and act on any change.

    Every path in what it writes is named by the session's namer (:func:`_namer`): a path no
    tool of the session may read is given its label. The names are taken while the record is
    held, before it is saved, so a key made for them is kept with it.
    """
    directory = os.path.join(session_dir(config, hook_input.session_id), "sentinel")
    fd = _lock(directory)
    try:
        state = _State(directory, _apart_place(config), hook_input.session_id)
        base = state.load()
        if base is None:
            base = _baseline(config, state)
            files, found = withheld.survey_found(_withheld_roots(config))
            base["withheld"] = {p: list(i) for p, i in files.items()}
            named = _namer(config, state.apart, base)
            problems = named_problems(found, named)
            if problems:
                base["halted"] = LINKED.format(paths=", ".join(problems))
            state.save(base)
            if problems:
                _event(config, hook_input, "withheld", problems)
                return _keyed(refuse(base["halted"]), named)
            return ALLOW
        if base.get("halted"):
            _halt_kept(base, state, config, hook_input)
            return refuse(base["halted"])
        made = _made(base)
        named = _namer(config, state.apart, base)
        #: Sandbox placeholders the put-back left where they are (:func:`sandbox_names`).
        left_alone: set[str] = set()
        halted = [named(p) for p in _check_halt(base, config)]
        if halted:
            base["halted"] = HALTED.format(paths=", ".join(halted))
            _halt_kept(base, state, config, hook_input)
            _event(config, hook_input, "halt", halted)
            return _keyed(refuse(base["halted"]), named)
        back_to = _cwd()
        try:
            try:
                held = _hold_worktree(config)
            except OSError:
                base["halted"] = WORKTREE_NOT_HELD
                _halt_kept(base, state, config, hook_input)
                _event(config, hook_input, "worktree not held", [])
                return refuse(WORKTREE_NOT_HELD)
            spare = sandbox_names(config, hook_input.hook_event_name)
            try:
                put_back, failed, refused, failure = _revert_held(
                    base, state, config, held, _left_out(base, made, config), spare, left_alone
                )
            finally:
                os.fchdir(back_to)
                if held is not None:
                    os.close(held)
        finally:
            os.close(back_to)
        # After the put-back: a link inside another root is moved aside by it, and is gone.
        links: list[str] = []
        unread = False
        try:
            links = [named(p) for p in _new_links(made)]
        except Exception:  # noqa: BLE001 - whatever failed, what was put back is told first
            unread = True
        #: Why the session ends here, whatever the checks below find.
        ended: str | None = None
        ways = links
        if refused is not None:
            ways = sorted({named(refused), *links})
            ended = ANCHOR_NOT_HELD.format(path=named(refused))
        elif links:
            ended = MOVED_BEHIND_A_LINK.format(paths=", ".join(links))
        elif unread:
            ended = LINKS_UNREAD
        if ended is not None:
            # On record before anything else can fail. The refusal then holds to the session's
            # end, so this is also the last time the checks below run, but for the journals'.
            if put_back:
                _event(config, hook_input, "put back", [named(p) for p in put_back])
            if failed or failure is not None:
                # Named or not: a put-back that failed is on record (the check after the
                # session's stop reads the two lines together).
                _event(config, hook_input, "unrestorable", [named(p) for p in failed])
            _event(config, hook_input, "anchor not held", ways)
        elif failure is not None:
            # The record stays as it was, so the next call tries again and is refused as long as
            # the path is not back; what was put back, and what was not, is on record before this
            # call's refusal.
            show = _namer(config, state.apart, base)
            if put_back:
                _event(config, hook_input, "put back", [show(p) for p in put_back])
            if failed:
                _event(config, hook_input, "unrestorable", [show(p) for p in failed])
            raise failure
        #: What a check below raised in a session that ends here.
        broken: list[Exception] = []

        def taken[T](step: Callable[[], T], nothing: T) -> T:
            """What ``step`` finds. In a session that ends here, one that fails stops no other."""
            try:
                return step()
            except Exception as exc:
                if ended is None:
                    raise
                broken.append(exc)
                return nothing

        none: tuple[list[str], list[tuple[str, int, int]]] = ([], [])
        journals_changed, appended = taken(lambda: _check_journals(base, state), none)
        if broken:
            # "Not compared" is never read as "not changed".
            journals_changed = _journals_not_held(base, config)
        # Node files are rebuilt from the journal: never from one that was itself rewritten, or
        # that could not be read.
        sound = not journals_changed and not broken
        records_changed: list[dict[str, Any]] = taken(lambda: _check_records(base), [])
        node_findings: list[NodeFinding] = taken(lambda: _check_nodes(base), [])
        mismatched = [path for path, _root, _node in node_findings]
        restored: list[str] = []
        if node_findings and sound:
            restored = taken(lambda: _restore_nodes(base, node_findings), [])
        logged: list[str] = taken(lambda: _check_logged(base, config), [])
        # The withheld-file tripwire runs after everything above has been put back, so
        # finding something there never costs a put-back; it adds a halt of its own.
        unsure: list[str] = []
        if hook_input.hook_event_name in WITHHELD_EVENTS:
            unsure = taken(lambda: _check_withheld(base, config, named), [])
        put_back, failed = [named(p) for p in put_back], [named(p) for p in failed]
        journals_changed = [named(p) for p in journals_changed]
        appended = [(named(journal), first, end) for journal, first, end in appended]
        records_changed = [one | {"path": named(str(one["path"]))} for one in records_changed]
        mismatched, restored = [named(p) for p in mismatched], [named(p) for p in restored]
        logged = [named(p) for p in logged]
        sandboxed = sorted(named(p) for p in left_alone)
        if ended is not None:
            # The withheld files' words first: a reader of the record knows that halt by how
            # it begins.
            told = [LINKED.format(paths=", ".join(unsure))] if unsure else []
            base["halted"] = " ".join([*told, ended])
        elif failed:
            base["halted"] = UNRESTORABLE.format(paths=", ".join(failed))
        elif journals_changed:
            # Named before the node files: a rewritten journal is why they no longer agree.
            base["halted"] = JOURNAL_CHANGED.format(paths=", ".join(journals_changed))
        elif mismatched:
            base["halted"] = NODE_MISMATCH.format(paths=", ".join(mismatched))
        elif unsure:
            base["halted"] = LINKED.format(paths=", ".join(unsure))
        try:
            state.save(base)
        finally:
            # The halt's words may name another cause, so the change is told by this line, also
            # where the record cannot be saved. A check stopped before it leaves a record no
            # journal matches, and the next check tells it.
            _tell_journals_changed(config, hook_input, journals_changed)
    finally:
        _unlock(fd)
    for journal, first, end in appended:
        _event(config, hook_input, "journal append", [journal], {"bytes": [first, end]})
    if logged:
        _event(config, hook_input, "changed", logged)
    if sandboxed:
        # Neither a refusal nor a put-back: no count of either reads this decision.
        _event(config, hook_input, SANDBOX_PLACEHOLDER, sandboxed)
    if unsure:
        _event(config, hook_input, "withheld", unsure)
    # Every action taken is on record before any refusal is chosen: a halt for one
    # fault may not hide another fault's put-back from the log.
    if put_back and ended is None:
        _event(config, hook_input, "put back", put_back)
    if records_changed:
        changed = [str(found["path"]) for found in records_changed]
        _event(config, hook_input, "record changed", changed, {"records": records_changed})
    if ended is not None:
        if mismatched:
            _event(config, hook_input, "node mismatch", mismatched, {"restored": restored})
        if broken:
            raise broken[0]
        decision = refuse(base["halted"])
    elif failed:
        _event(config, hook_input, "unrestorable", failed)
        decision = refuse(UNRESTORABLE.format(paths=", ".join(failed)))
    elif journals_changed:
        if mismatched:
            _event(config, hook_input, "node mismatch", mismatched, {"restored": restored})
        decision = refuse(JOURNAL_CHANGED.format(paths=", ".join(journals_changed)))
    elif mismatched:
        _event(config, hook_input, "node mismatch", mismatched, {"restored": restored})
        decision = refuse(NODE_MISMATCH.format(paths=", ".join(mismatched)))
    elif unsure:
        decision = refuse(LINKED.format(paths=", ".join(unsure)))
    elif put_back:
        decision = refuse(PUT_BACK.format(paths=", ".join(put_back)))
    elif records_changed:
        listed = ", ".join(str(found["path"]) for found in records_changed)
        decision = refuse(RECORD_CHANGED.format(paths=listed))
    else:
        decision = ALLOW
    # Where the place's key was no key, everything above is on record first, as without labels.
    return _keyed(decision, named)


HOOK = HookSpec(
    "sentinel",
    {
        "SessionStart": check,
        "PreToolUse": check,
        "PostToolUse": check,
        "PostToolUseFailure": check,
        "Stop": check,
        "SessionEnd": check,
    },
)
