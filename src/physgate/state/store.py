"""The design-state graph store: JSON files per node over an append-only journal.

Promoted from the store that won the pre-registered comparison in
``experiments/R-OP-01/``. The design is unchanged and the reasons for it are
worth restating, because both are load-bearing:

**The journal is the authority.** A mutation is durable once its journal line is
synced; the per-node JSON file is a materialisation that recovery rebuilds from
the journal. That ordering is what makes a kill between the two harmless, and it
is why recovery reads the journal and repairs the files rather than the reverse.

**Reads come off the durable record.** The node payloads, the change list and the
traversal all answer from files. What this class keeps in memory is location
information — byte offsets into the journal, the revisions each node has, the
current head — every bit of it rebuilt at open from the journal alone. The
architecture runs agents as separate processes in separate worktrees and the
orchestrator diffs what they committed, so a handle that answered from a cache of
its own writes would be a false green in exactly the case that matters.

Four things here differ from the code that was measured, each decided and each
inert against the frozen workload:

- a handle refuses to answer when the journal has moved underneath it, instead of
  answering from indexes that predate the move;
- a malformed node id raises rather than becoming a rejection reason;
- a rollback to a revision of another node raises a domain exception rather than
  a bare one;
- payloads are validated against the node schema on the way in and on the way
  out.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
from collections import deque
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import IO, Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from physgate.state.exceptions import (
    CorruptRecordError,
    DesignStateError,
    JournalChangedError,
    MalformedNodeIdError,
    MissingUnitError,
    StoreStaleError,
)
from physgate.state.protocol import (
    REJECT_CROSS_ROLE,
    REJECT_INTERFACE_IMMUTABLE,
    REJECT_MISSING_UNIT,
    NodeChange,
    NodeNotFoundError,
    Revision,
    WriteResult,
    canonical_json,
)
from physgate.state.schema import (
    REJECT_DECLARED_FORGED,
    declared_node_refusal,
    forged_sources,
    quantities_are_valid,
    validate_node,
    validate_node_id,
)
from physgate.unit_spelling import as_product, canonical_unit

# A node payload is a plain JSON object on the way in and on the way out. The
# frozen interface types it that way and the schema is what gives it structure;
# typing it as a model here would change the surface the comparison measured.
Payload = dict[str, Any]

#: What to do about a complete journal line that is not a valid record.
OnCorrupt = Literal["raise", "truncate"]

#: The one reason :meth:`Store.follow_interface` refuses for. Not one of the frozen workload's
#: reasons (``protocol``): the method is not on the frozen interface, and ``write_node``, which
#: is, never gives it.
REJECT_INTERFACE_NOT_FOLLOWED = "interface_not_followed"
#: The one reason :meth:`Store.declare` refuses for; not one of the frozen workload's either.
REJECT_DECLARE_REFUSED = "declare_refused"
#: What :meth:`Store.write_node` refuses a quantity a person declared for: one it adds or turns
#: into a declared one (forged), and one the node holds as declared that it changes or drops
#: (fixed). Not the frozen workload's reasons: that workload holds no declared quantity.
#: The source a followed interface quantity carries: the node and attempt it was taken from.
FOLLOWED_SOURCE = "followed from {node} at attempt {attempt}"
_FOLLOWED = re.compile(r"^followed from (?P<node>\S+) at attempt (?P<attempt>[1-9][0-9]{0,8})$")


def written_quantity(quantity: Mapping[str, Any]) -> str:
    """A quantity's value as written and its unit in its canonical form.

    2 and 2.0 are two writings, while ``1/(rad*s)`` and ``s**-1/rad`` are one unit
    (:func:`physgate.unit_spelling.canonical_unit`).
    """
    unit = quantity.get("unit")
    return json.dumps(
        [quantity.get("value"), canonical_unit(unit) if isinstance(unit, str) else unit]
    )


def _followed_unit(stored: str, written: str) -> str:
    """The unit a followed quantity takes: the stored one where only its spelling would change."""
    return stored if canonical_unit(stored) == canonical_unit(written) else as_product(written)


def followed_payload(
    interface: Payload, joined: Sequence[Payload], role: str, attempt: int
) -> Payload:
    """The interface's next revision, each quantity copied from the first node of ``joined``.

    The value is the first joined node's as written; the unit is the interface's own where the two
    are one unit spelt differently, and otherwise the joined node's as the product the unit grammar
    reads it as (:func:`physgate.unit_spelling.as_product`); the source names that node and
    ``attempt``, the writer is ``role``, and no series reference is carried; every other field of
    the interface is kept. A copy and no judgement: whether the joined nodes agree and the units
    are the interface's is the change check's (``orchestrator.follow``), which calls this.

    Raises:
        KeyError: the first joined node lacks one of the interface's quantities.
        IndexError: ``joined`` is empty.
    """
    first = joined[0]
    source = FOLLOWED_SOURCE.format(node=first["id"], attempt=attempt)
    held = first["quantities"]
    quantities = {
        name: {
            "value": held[name]["value"],
            # The stored spelling where the unit is one; a bracketed denominator written as the
            # product the unit grammar reads it as.
            "unit": _followed_unit(interface["quantities"][name]["unit"], held[name]["unit"]),
            "source": source,
            "written_by": role,
        }
        for name in interface["quantities"]
    }
    return {**interface, "quantities": quantities}


def _followed_attempt(payload: Payload) -> int | None:
    """The one attempt a followed revision names; the copy it is held to names the node."""
    found: set[int] = set()
    for quantity in payload.get("quantities", {}).values():
        matched = _FOLLOWED.fullmatch(str(quantity.get("source", "")))
        if matched is None:
            return None
        found.add(int(matched["attempt"]))
    return found.pop() if len(found) == 1 else None


JOURNAL_NAME = "journal.jsonl"
NODES_DIRNAME = "nodes"


def _op_agrees_with_what_came_before(
    line: JournalLine,
    version_of: dict[str, int],
    payloads_of: dict[str, set[str]],
) -> str | None:
    """Why ``line`` could not have been written, given the lines before it.

    The writing path creates a node it has not seen, at version one, and writes
    or rolls back a node it has seen, at one version more. A record that does
    otherwise is a record this package did not write.

    This is the per-node half of the rule the consecutive-revision check is the
    global half of, and it closes the same shape of defect one level down: an
    injected record rewinding a counter that the store then carries on from, so
    that the store manufactures the damage itself on its next legitimate write.
    A version chain of ``[1, 2, 3, 4, 5, 1, 2]`` is what that looked like.

    A rollback carries one more constraint than a write, because the writing path
    imposes one: :meth:`Store.rollback` only ever appends a payload it has just
    read out of an earlier revision of that same node. A rollback record carrying
    a payload that was never any revision of that node is therefore a record this
    package could not have written, however well-formed it looks.

    Args:
        line: the record being replayed.
        version_of: the version each node was last seen at.
        payloads_of: the canonical payloads each node has held, for the rollback
            rule. Held as digests, so this grows with revisions rather than with
            their size, and it is discarded when recovery returns.

    Returns:
        ``None`` when the record is coherent, otherwise the reason it is not.
    """
    previous = version_of.get(line.node_id)
    if line.op == "create":
        if previous is not None:
            return f"a create for {line.node_id!r}, which the journal has already created"
        if line.version != 1:
            return f"a create at version {line.version}; a created node is at version 1"
        return None
    if previous is None:
        return f"a {line.op} for {line.node_id!r}, which the journal has never created"
    if line.version != previous + 1:
        return (
            f"version {line.version} does not follow {previous} for {line.node_id!r}; "
            "this package only ever mints consecutive versions"
        )
    if line.op == "rollback" and payload_digest(line.payload) not in payloads_of.get(
        line.node_id, set()
    ):
        return (
            f"a rollback of {line.node_id!r} to a payload that was never any of its "
            "revisions; a rollback only ever replays a payload this node has held"
        )
    return None


def _first_free_name(path: Path) -> Path:
    """The first unused ``<name>.json.orphan.<n>`` beside ``path``.

    Quarantining used a single fixed name, so planting a file, being let past it,
    and planting a file of the same name again left only the second one: the
    first was overwritten by the move that was supposed to preserve it. The
    number makes each one keep its own bytes.

    Refusing on a collision was the other option and is the wrong one — it would
    leave a caller who asked to be let past damage unable to open the store at
    all, which is the opposite of what asking for that means.
    """
    n = 1
    while True:
        candidate = path.with_suffix(f".json.orphan.{n}")
        if not candidate.exists():
            return candidate
        n += 1


def payload_digest(payload: Payload) -> str:
    """A short, stable identity for a payload, over its canonical serialisation."""
    return hashlib.sha256(canonical_json(payload).encode()).hexdigest()


def node_file_body(rev: int, version: int, payload: Payload) -> str:
    """Exactly what a node file holds for a revision, canonically serialised.

    One definition, used to write the file and to check it, so that recovery
    compares against what writing actually produces rather than against a
    second opinion about it.

    Public because a second reader needs the same answer without opening a
    store: the hook layer re-derives every node file from the journal after each
    agent tool call, to catch a file changed behind the store's back, and
    constructing a store to ask would run recovery, which rewrites files. A pure
    function of the journal record is the one way to ask without writing.
    """
    return json.dumps(
        {"rev": rev, "version": version, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
    )


def node_file_path(nodes_dir: Path, node_id: str) -> Path:
    """The file holding ``node_id`` under ``nodes_dir``; the only place a node path is built.

    The containment check is a **string test on the file name**, and the
    spelling is measured rather than chosen. Resolving the path and comparing
    it to the resolved directory — the obvious version, and the one written
    first — touches the filesystem once per path component, and a traversal
    builds a path once per hop. Collapsing the path as text instead was cheaper
    and still cost nine microseconds a call to re-prove what the identifier
    pattern already guarantees, since that pattern admits no separator and no
    parent reference. What is left is the part the pattern does not cover: a
    name holding a separator, or beginning with a parent reference, cannot
    stay in this directory whatever a future pattern allows. Fifteen
    microseconds a call became one and a half.

    Raises:
        MalformedNodeIdError: the id is illegal, or the name it produces
            would not stay in the graph directory.
    """
    validate_node_id(node_id)
    name = f"{node_id}.json"
    if os.sep in name or (os.altsep and os.altsep in name) or name.startswith(".."):
        msg = "the node path would fall outside the graph directory"
        raise MalformedNodeIdError(msg, node_id=node_id, file_name=name)
    return nodes_dir / name


def write_node_file(
    nodes_dir: Path, node_id: str, rev: int, version: int, payload: Payload
) -> None:
    """Replace a node file with what the journal says it holds: temp, sync, rename.

    The one implementation of the write. The store materialises through it, and
    so does the hook layer when it puts back a node file a session changed: a
    hook may not open a store, because opening runs recovery, and a second copy
    of this write would be a second opinion about what the file should be.

    **It follows no link.** The directory is opened refusing a link in its
    place, and every name below is resolved against that descriptor. The
    temporary file is created fresh under a name of its own, never opened if it
    exists, so a link planted at a temporary name is not written through, and
    two writers of one node never share one. The rename replaces whatever is at
    the node's name, a link included, and does not follow it. The temporary
    name does not end in ``.json``, so nothing that lists node files sees it.

    Raises:
        MalformedNodeIdError: the id is illegal.
        OSError: the directory is a link, or the write failed; the node file is
            then as it was.
    """
    name = node_file_path(nodes_dir, node_id).name
    body = node_file_body(rev, version, payload).encode()
    directory = os.open(nodes_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    tmp = f"{name}.{os.getpid()}.{os.urandom(6).hex()}.tmp"
    try:
        fd = os.open(
            tmp,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o666,
            dir_fd=directory,
        )
        try:
            view = memoryview(body)
            while view:
                view = view[os.write(fd, view) :]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, name, src_dir_fd=directory, dst_dir_fd=directory)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp, dir_fd=directory)
        raise
    finally:
        os.close(directory)


def journal_records_after(root: Path, revision: Revision) -> list[JournalLine]:
    """Every journal record after ``revision``, read without opening a store.

    Opening a store runs recovery, which rewrites node files and moves unknown
    files aside, so it is a write. The orchestrator needs to read the journal's
    newest lines exactly when it must not write: when its handle refuses because
    the journal moved underneath it, and when it resumes. It compares those lines
    against the writes it recorded intending to make, and any line it did not
    intend is a foreign write. Reopening instead would replay that line as
    genuine.

    Read-only, from the journal alone: the file is opened for reading and nothing
    else, no node file is read or trusted, and every complete line is held to the
    same rules recovery applies (a valid record, consecutive revisions, versions
    that follow). A line that breaks them is reported, not skipped, since a
    foreign write must not pass by also being malformed. An unterminated final
    line is a write in progress and is not returned.

    Raises:
        CorruptRecordError: a complete line is not one this package could have
            written, given the lines before it.
    """
    return journal_lines_in(read_graph_journal(root), revision, str(Path(root) / JOURNAL_NAME))


def read_graph_journal(root: Path) -> bytes:
    """The journal's bytes as they stand, in one read; empty where there is no journal.

    Opened for reading and nothing else, as :func:`journal_records_after` reads it. A caller that
    judges the lines and takes a fingerprint does both from one call's bytes.

    Raises:
        OSError: the journal is there and could not be read.
    """
    try:
        fd = os.open(Path(root) / JOURNAL_NAME, os.O_RDONLY)
    except FileNotFoundError:
        return b""
    with os.fdopen(fd, "rb") as handle:
        return handle.read()


def journal_fingerprint(data: bytes, revision: Revision) -> str | None:
    """The sha256 of the journal bytes ``data`` up to and including the line of ``revision``.

    A journal's line n is its revision n, so the revision alone says where the bytes end.
    ``None`` where ``data`` holds fewer complete lines. The one place the fingerprint is computed.
    """
    end = 0
    for _ in range(revision):
        end = data.find(b"\n", end) + 1
        if end == 0:
            return None
    return hashlib.sha256(memoryview(data)[:end]).hexdigest()


def require_fingerprint(data: bytes, revision: Revision, fingerprint: str) -> None:
    """Hold the journal bytes ``data`` to the fingerprint taken at ``revision``.

    The one place a fingerprint is compared. It says nothing of any line after ``revision``.

    Raises:
        JournalChangedError: the bytes differ, or end before that revision.
    """
    now = journal_fingerprint(data, revision)
    if now == fingerprint:
        return
    if now is None:
        msg = f"the graph journal is missing or ends before revision {revision}"
    else:
        msg = f"the graph journal no longer holds the bytes it held up to revision {revision}"
    raise JournalChangedError(msg, revision=str(revision))


def journal_lines_in(data: bytes, revision: Revision, journal: str) -> list[JournalLine]:
    """The records after ``revision`` in the journal bytes ``data``, under recovery's rules.

    What :func:`journal_records_after` returns, for a caller that has read the bytes already;
    ``journal`` names their file in a refusal.

    Raises:
        CorruptRecordError: as :func:`journal_records_after`.
    """
    raw_lines = data.split(b"\n")[:-1]
    found: list[JournalLine] = []
    version_of: dict[str, int] = {}
    payloads_of: dict[str, set[str]] = {}
    offset = 0
    for index, raw in enumerate(raw_lines, start=1):
        reason: str | None = None
        try:
            line = JournalLine.model_validate_json(raw)
        except ValidationError as exc:
            reason = _first_validation_problem(exc)
        else:
            if line.rev != index:
                reason = f"revision {line.rev} does not follow {index - 1}"
            else:
                reason = _op_agrees_with_what_came_before(line, version_of, payloads_of)
        if reason is not None:
            msg = "the journal holds a record this package could not have written"
            raise CorruptRecordError(msg, journal=journal, offset=str(offset), reason=reason)
        version_of[line.node_id] = line.version
        payloads_of.setdefault(line.node_id, set()).add(payload_digest(line.payload))
        if line.rev > revision:
            found.append(line)
        offset += len(raw) + 1
    return found


def _changes_after(
    entries: Iterable[Mapping[str, Any]], since: Revision, until: Revision | None = None
) -> list[NodeChange]:
    """The change list: every entry above ``since`` and at most ``until``, in journal order.

    The one definition of what a diff is, used by ``Store.diff`` and by the
    read-only ``journal_diff``, so the change list a reader is shown and the one
    the orchestrator diffs with cannot drift into two answers.
    """
    return [
        NodeChange(entry["rev"], entry["node_id"], entry["version"], entry["op"])
        for entry in entries
        if entry["rev"] > since and (until is None or entry["rev"] <= until)
    ]


def _complete_entries(handle: IO[bytes]) -> Iterator[dict[str, Any]]:
    """Each complete line from the handle's position on, parsed; a torn last line ends it."""
    for raw in handle:
        if not raw.endswith(b"\n"):
            return
        yield json.loads(raw)


def _entry(line: JournalLine) -> dict[str, Any]:
    return {"rev": line.rev, "node_id": line.node_id, "version": line.version, "op": line.op}


def _require_minted(revision: Revision, head: Revision) -> None:
    if not 0 <= revision <= head:
        msg = "no such revision"
        raise RevisionNotFoundError(msg, revision=str(revision), head=str(head))


def journal_diff(root: Path, since: Revision, until: Revision | None = None) -> list[NodeChange]:
    """The store's change list between two revisions, read without opening a store.

    Exactly what ``Store.diff(since)`` returns, cut at ``until`` (the head when
    ``None``), and through the same selection. Opening a store runs recovery,
    which writes; a reader showing a run's graph must not, so this reads the
    journal alone, every line held to recovery's rules first.

    The edges are ``Store.diff``'s: a ``since`` at or past the head gives an empty
    list, and a negative one names no revision. ``until`` must be a revision the
    journal holds, or zero.

    Raises:
        CorruptRecordError: a journal line is not one the store could have written.
        RevisionNotFoundError: ``since`` is negative, or ``until`` is not in the journal.
    """
    lines = journal_records_after(Path(root), 0)
    if since < 0:
        msg = "no such revision to diff from"
        raise RevisionNotFoundError(msg, revision=str(since))
    if until is not None:
        _require_minted(until, len(lines))
    return _changes_after((_entry(line) for line in lines), since, until)


def graph_at(root: Path, revision: Revision) -> dict[str, JournalLine]:
    """Each node's newest journal record at or below ``revision``, by id; read-only.

    The graph as it stood after that revision: a node created later is absent,
    and a node written later appears as it was then. Every record has been held
    to recovery's rules, and its payload validated as a whole node.

    Raises:
        CorruptRecordError: a journal line is not one the store could have written.
        RevisionNotFoundError: ``revision`` is negative or past the journal's head.
    """
    lines = journal_records_after(Path(root), 0)
    _require_minted(revision, len(lines))
    latest = {line.node_id: line for line in lines if line.rev <= revision}
    return dict(sorted(latest.items()))


def node_history(root: Path, node_id: str) -> list[JournalLine]:
    """Every journal record of ``node_id``, oldest first; read-only.

    The revisions are ``Store.history``'s, and each payload is ``Store.payload_at``'s
    for its revision. An id the journal has never held has an empty history, as it
    does in the store.

    Raises:
        MalformedNodeIdError: the id is not a legal identifier.
        CorruptRecordError: a journal line is not one the store could have written.
    """
    validate_node_id(node_id)
    return [line for line in journal_records_after(Path(root), 0) if line.node_id == node_id]


def _first_validation_problem(exc: ValidationError) -> str:
    """The first thing wrong with a record, as a sentence rather than a report.

    Pydantic's string form ends with a documentation link, so taking its last
    line names the library instead of the defect. This names the field and what
    was wrong with it, which is what an operator reading a refusal needs.
    """
    problems = exc.errors()
    if not problems:
        return "the line is not a valid record"
    first = problems[0]
    where = ".".join(str(part) for part in first["loc"]) or "the record"
    return f"{where}: {first['msg']}"


class JournalLine(BaseModel):
    """One accepted mutation, as it is written to and read back from the journal.

    **The journal is a boundary, because every open crosses it.** The store
    replays this file to rebuild itself, so a line in it is untrusted input in
    exactly the way a node payload is — and for a while it was not treated that
    way. Only the identifier was checked and the rest was read raw, which let a
    line carrying a revision of zero rewind the head on the next open: the change
    list then reported nothing, and a foreign write sitting on disk became
    invisible to the check whose whole job is to name it.

    Strict, so a boolean is not an integer and a string is not a number. Frozen
    and closed, so an unknown field is a refusal rather than something ignored.

    **One rule generates the rest of them, here and in recovery:** every replayed
    line must be one the writing code could have produced, given everything
    replayed before it. Within a single record that means the payload is a whole
    node and its identifier is the one the record names — the writing path takes
    the record's identifier *from* the payload, so the two can never disagree
    there, and a record where they do disagree is a record this package did not
    write. Across records it means a create is for a node not yet seen at version
    one, and a write or a rollback is for a node already seen at one version
    more; recovery checks those, because a single line cannot.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    rev: Annotated[int, Field(gt=0)]
    op: Literal["create", "write", "rollback"]
    node_id: str
    version: Annotated[int, Field(gt=0)]
    payload: dict[str, Any]

    @field_validator("rev", "version", mode="before")
    @classmethod
    def _not_a_boolean(cls, value: object) -> object:
        """Refuse a boolean where a count belongs.

        Strict mode already refuses it. This says so in the model rather than
        leaving it to a configuration flag, so that dropping the flag is caught
        by this model's own tests rather than only by whatever else happened to
        depend on strictness.
        """
        if isinstance(value, bool):
            msg = "a boolean is not a revision or a version"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _payload_is_the_node_this_record_names(self) -> JournalLine:
        """The payload is a whole node, and it is the node the record names.

        Typing the payload as an object and stopping there left two holes. A
        payload that is not a node at all reaches every reader of the graph, and
        the divergence check died on one with a bare key error — the failure this
        model exists to convert into a refusal with an offset. And a payload
        whose identifier differs from the record's leaves the file's name and its
        contents disagreeing, with the revision history split across two
        identifiers and nothing to notice.
        """
        try:
            payload = validate_node(self.payload)
        except DesignStateError as exc:
            raise ValueError(f"payload: {exc}") from exc
        except ValidationError as exc:
            # The node model's own complaint, which names the offending field.
            # Prefixed, so a reader of the refusal can tell a malformed payload
            # from a malformed record without knowing which fields belong to
            # which.
            raise ValueError(f"payload: {_first_validation_problem(exc)}") from exc
        if payload.id != self.node_id:
            msg = (
                f"the record names {self.node_id!r} and its payload is "
                f"{payload.id!r}; a record names the node it carries"
            )
            raise ValueError(msg)
        return self

    @field_validator("node_id")
    @classmethod
    def _legal_identifier(cls, value: str) -> str:
        """The identifier rule, applied where the record is read rather than later.

        The domain error is re-raised as the kind of error a validator is allowed
        to raise, so that this failure arrives as a validation failure like every
        other one. That matters for more than tidiness: a failure that escapes
        validation escapes the corruption policy with it, and the caller who
        asked to be allowed through cannot be.
        """
        try:
            return validate_node_id(value)
        except MalformedNodeIdError as exc:
            raise ValueError(str(exc)) from exc


class RevisionNotFoundError(DesignStateError):
    """A revision was named that this store has never minted for that node."""


class Store:
    """One JSON file per node, an append-only journal beside them.

    A handle is a view as of open: it rebuilds its indexes when it opens and not
    afterwards, and refuses to answer if the journal has moved since. One process
    holds the store at a time. See ``README.md`` beside this file.
    """

    def __init__(self, root: Path, *, on_corrupt: OnCorrupt = "raise") -> None:
        """Open the store rooted at ``root``, recovering it first.

        Args:
            root: the directory holding the journal and the node files.
            on_corrupt: what to do about a complete journal line that is not a
                valid record. ``"raise"`` refuses to open and names the offset.
                ``"truncate"`` drops that line and everything after it, and
                reports the byte count. The default is to refuse, because
                dropping silently would discard valid records too.
        """
        self.root = Path(root)
        self._on_corrupt = on_corrupt
        self.nodes_dir = self.root / NODES_DIRNAME
        self.journal_path = self.root / JOURNAL_NAME
        self.nodes_dir.mkdir(parents=True, exist_ok=True)
        self.journal_path.touch(exist_ok=True)

        # Location indexes. Every one is rebuilt at open from the journal alone;
        # none of them holds a payload.
        self._offsets: dict[int, int] = {}
        self._node_revs: dict[str, list[int]] = {}
        self._head: dict[str, tuple[int, int]] = {}
        self._next_rev = 1
        self._torn_tail_bytes = 0
        self._corrupt_tail_bytes = 0
        self._repaired_node_files = 0
        self._quarantined: tuple[str, ...] = ()

        # Bound before recovery, not after. Recovery can refuse to open, and a
        # caller that closes in a finally block should see the error that
        # actually happened rather than an attribute that was never assigned.
        self._journal = self.journal_path.open("ab")
        try:
            self.recover()
        except Exception:
            # Bound first so it is always closeable, so it is always closed: an
            # open that refuses must not leave a descriptor behind.
            self._journal.close()
            raise
        # Recovery may have truncated the file through another handle, which
        # leaves this one's idea of the end stale; the append offsets are read
        # from it, so it is re-seeked rather than trusted.
        self._journal.seek(0, os.SEEK_END)
        self._durable_size = self.journal_path.stat().st_size
        held = os.fstat(self._journal.fileno())
        #: The file this handle appends to: a journal replaced beneath it is another file, even
        #: at the same size, and this handle's appends would land where no path names them.
        self._identity = (held.st_dev, held.st_ino)

    # ----- open and recovery ------------------------------------------------

    def recover(self) -> None:
        """Rebuild the indexes from the journal and repair the node files.

        A torn final line — the process died between the write and the sync — is
        truncated away rather than parsed. Any node file that does not match the
        journal's head for that node is rewritten from the journal payload,
        because the journal is the authority and the file is derived from it.
        """
        self._offsets = {}
        self._node_revs = {}
        self._head = {}
        self._next_rev = 1

        good_end = 0
        corrupt: tuple[int, str] | None = None
        expected_rev = 1
        version_of: dict[str, int] = {}
        payloads_of: dict[str, set[str]] = {}
        with self.journal_path.open("rb") as handle:
            while True:
                offset = handle.tell()
                raw = handle.readline()
                if not raw:
                    break
                if not raw.endswith(b"\n"):
                    break  # torn tail, drop it
                try:
                    line = JournalLine.model_validate_json(raw)
                except ValidationError as exc:
                    corrupt = (offset, _first_validation_problem(exc))
                    break
                if line.rev != expected_rev:
                    corrupt = (
                        offset,
                        f"revision {line.rev} does not follow {expected_rev - 1}; "
                        "this package only ever mints consecutive revisions",
                    )
                    break
                coherent = _op_agrees_with_what_came_before(line, version_of, payloads_of)
                if coherent is not None:
                    corrupt = (offset, coherent)
                    break
                version_of[line.node_id] = line.version
                payloads_of.setdefault(line.node_id, set()).add(payload_digest(line.payload))
                self._offsets[line.rev] = offset
                self._node_revs.setdefault(line.node_id, []).append(line.rev)
                self._head[line.node_id] = (line.rev, line.version)
                self._next_rev = line.rev + 1
                expected_rev = line.rev + 1
                good_end = handle.tell()

        size = self.journal_path.stat().st_size
        if corrupt is not None and self._on_corrupt == "raise":
            offset, reason = corrupt
            msg = "the journal holds a record this package could not have written"
            raise CorruptRecordError(
                msg, journal=str(self.journal_path), offset=str(offset), reason=reason
            )
        # A torn tail and a dropped corrupt line are both bytes removed from the
        # end, and they mean different things: one is a process that died
        # mid-write, the other is a record written by something that is not this
        # package. A report that cannot tell them apart cannot say which
        # happened, so they are counted separately.
        dropped = size - good_end
        if corrupt is not None:
            self._corrupt_tail_bytes = dropped
            self._torn_tail_bytes = 0
        else:
            self._torn_tail_bytes = dropped
            self._corrupt_tail_bytes = 0
        if dropped:
            with self.journal_path.open("r+b") as handle:
                handle.truncate(good_end)

        # The node files are derived from the journal, so recovery compares them
        # against what the journal says they should contain -- all of it, not the
        # revision number written inside them. That number is under the control
        # of whatever edited the file: an in-place change to a quantity that
        # leaves `rev` alone used to survive every open, and the graph then served
        # a value the journal had never recorded, with nothing in any change list
        # and nothing for the divergence check to see.
        self._repaired_node_files = 0
        for node_id, (rev, version) in self._head.items():
            payload = self._entry_at(rev)["payload"]
            # Compared as **bytes**. Reading the file as text meant a node file
            # that is not valid UTF-8 raised a decode error out of recovery
            # itself, which escaped the corruption policy entirely: the caller
            # who had asked to be let past damage was not let past, and the
            # caller who had asked to be told got a decode error instead of a
            # refusal. There is no decode in a byte comparison, so a named file
            # holding any wrong bytes at all is repaired from the journal like
            # every other tamper.
            expected = node_file_body(rev, version, payload).encode()
            try:
                actual: bytes | None = self._node_path(node_id).read_bytes()
            except OSError:
                actual = None
            if actual != expected:
                self._materialise(node_id, rev, version, payload)
                self._repaired_node_files += 1

        self._quarantine_orphan_node_files()

    @property
    def torn_tail_bytes(self) -> int:
        """Bytes dropped because the final line had no terminator. Zero if none.

        A process that died mid-write. Distinct from
        :attr:`corrupt_tail_bytes`, which is a complete record this package
        could not have written.

        Zero also when a corrupt record was found, because recovery stops there
        and does not look past it — so this being zero does not mean the tail
        was intact, only that nothing reached it.
        """
        return self._torn_tail_bytes

    @property
    def repaired_node_files(self) -> int:
        """How many node files the last :meth:`recover` rewrote from the journal.

        Non-zero after a kill between the journal sync and the file replace,
        after a file is lost or damaged, and after one is edited in place.
        """
        return self._repaired_node_files

    @property
    def quarantined_node_files(self) -> tuple[str, ...]:
        """Node files the journal never named, moved aside by the last recovery.

        Non-empty only when the handle was opened asking to be let past damage,
        since refusing is the default.
        """
        return self._quarantined

    def _quarantine_orphan_node_files(self) -> None:
        """Deal with node files for ids the journal has never named.

        The journal is the authority and the files are derived from it, so a file
        the journal never mentions was not put there by this package. It used to
        be neither examined nor mentioned: ``read_node`` served it, ``history``
        was empty for it, and it appeared in no change list — a node in the graph
        that the divergence check could not see.

        It goes through the same policy as a corrupt journal record. Refusing is
        the default. When the caller asks to be let past, the file is **moved
        aside rather than deleted**, because dropping a journal's trailing bytes
        loses bytes this package did not write, while deleting a node file would
        destroy a whole file whose provenance is exactly what is unclear. The
        suffix takes it out of the graph and out of any later scan.

        Raises:
            CorruptRecordError: a node file names an id the journal has not, and
                the handle was opened with the default policy.
        """
        self._quarantined = ()
        orphans = sorted(
            path for path in self.nodes_dir.glob("*.json") if path.stem not in self._head
        )
        if not orphans:
            return
        if self._on_corrupt == "raise":
            msg = "the graph holds a node file the journal has never named"
            raise CorruptRecordError(
                msg,
                nodes_dir=str(self.nodes_dir),
                node_id=orphans[0].stem,
                count=str(len(orphans)),
            )
        moved = []
        for path in orphans:
            os.replace(path, _first_free_name(path))
            moved.append(path.stem)
        self._quarantined = tuple(moved)

    @property
    def corrupt_tail_bytes(self) -> int:
        """Bytes dropped from a corrupt record onwards. Zero if none.

        A **corrupt record hides whatever follows it**, including a torn final
        line: recovery stops at the corrupt record and counts everything from
        there to the end as corruption, rather than scanning past it to find out
        what else is there. That is a choice and not an accident. Scanning past a
        record this package could not have written means parsing bytes whose
        provenance is exactly what is in doubt, to refine a number in a report;
        the count is diagnostic and the refusal is the outcome. So when both
        kinds of damage are present, the count says corruption and says nothing
        about the tail.


        Non-zero only when the handle was opened asking for that, since the
        default is to refuse.
        """
        return self._corrupt_tail_bytes

    # ----- the staleness guard ----------------------------------------------

    def _assert_current(self) -> None:
        """Refuse to answer if the journal has grown or shrunk since the last sync, or was replaced.

        The journal is strictly append-only, so its size is monotonic and moves on
        exactly the event this cares about. Modification time would not do: it is
        coarse on some filesystems and can move backwards. A journal replaced by a copy of
        itself has the same size and is another file: this handle would append where no path
        names it, so its identity is held too, read from the path itself: a link in the journal's
        place, even to the very file, is another file.

        Raises:
            StoreStaleError: another writer has touched the journal.
        """
        now = os.lstat(self.journal_path)
        size = now.st_size
        if size != self._durable_size or (now.st_dev, now.st_ino) != self._identity:
            msg = "the journal moved underneath this handle"
            raise StoreStaleError(
                msg,
                journal=str(self.journal_path),
                size_at_last_sync=str(self._durable_size),
                size_now=str(size),
                replaced=str((now.st_dev, now.st_ino) != self._identity),
            )

    # ----- writes ------------------------------------------------------------

    def write_node(self, node: Payload, actor_role: str, *, admitted: bool = False) -> WriteResult:
        """Create or update ``node`` on behalf of ``actor_role``.

        The guards run in the order the comparison measured them — role
        ownership, then interface immutability, then the quantities — and that
        order is semantics, not an accident: a write carrying two faults is
        rejected for the first of them, and the rejection reasons are what the
        frozen correctness score is counted in.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            MalformedNodeIdError: the node id is not a legal identifier.
            MissingUnitError: the payload is malformed in a way that is not one
                of the three rejections.
        """
        self._assert_current()
        node_id = validate_node_id(node.get("id"))
        known = self._head.get(node_id)

        if known is None:
            if actor_role != node.get("owner_role"):
                return WriteResult(False, None, REJECT_CROSS_ROLE)
        else:
            current = self._read_node(node_id)
            if actor_role != current["owner_role"]:
                return WriteResult(False, None, REJECT_CROSS_ROLE)
            if current["kind"] == "interface":
                return WriteResult(False, None, REJECT_INTERFACE_IMMUTABLE)

        if not quantities_are_valid(node, admitted=admitted):
            # The reserved source without the decision behind it is a forgery, not a bare number.
            if forged_sources(node):
                return WriteResult(False, None, REJECT_DECLARED_FORGED)
            return WriteResult(False, None, REJECT_MISSING_UNIT)

        validate_node(node)

        held = None if known is None else self._read_node(node_id)
        refused_for = declared_node_refusal(held, node)
        if refused_for is not None:
            return WriteResult(False, None, refused_for[0])

        version = 1 if known is None else known[1] + 1
        rev = self._append("create" if known is None else "write", node_id, version, node)
        self._materialise(node_id, rev, version, node)
        return WriteResult(True, rev, None)

    def follow_interface(
        self, node: Payload, actor_role: str, joined: Sequence[str]
    ) -> WriteResult:
        """Write an interface's followed revision: only its owner's derivation from ``joined``.

        Not on the frozen interface, and ``write_node`` is unchanged: it refuses every interface
        write as before. This accepts exactly one kind of revision: ``node`` must be
        the interface as the store holds it with each quantity copied from the first of the
        ``joined`` nodes (:func:`followed_payload`), written by the interface's owner role, where
        ``joined`` is every node of that role the store's heads hold that is not an interface and
        is joined to it by a ``constrains`` edge either way, in id order, each holding every one
        of its names, and where something differs. A revision copied from some of the joined
        nodes is refused even where the rest agree: whether they agree is the change check's
        judgement, which this copy cannot repeat without the units, so the copy is held to the
        whole set that judgement was made over. Anything else is refused with
        ``interface_not_followed`` and writes nothing.
        The line it appends is an ordinary ``write`` one version on, which recovery replays as
        it replays every write.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            MalformedNodeIdError: the node id is not a legal identifier.
        """
        self._assert_current()
        node_id = validate_node_id(node.get("id"))
        refused = WriteResult(False, None, REJECT_INTERFACE_NOT_FOLLOWED)
        known = self._head.get(node_id)
        if known is None:
            return refused
        current = self._read_node(node_id)
        if current["kind"] != "interface" or current["owner_role"] != actor_role:
            return refused
        names = current.get("quantities", {})
        # Every joined node the heads hold, never only the ones named: a revision copied from
        # some of them would stand beside a joined node that disagrees with it.
        every: list[str] = []
        sources: list[Payload] = []
        for other_id in sorted(self._head):
            other = self._read_node(other_id)
            edged = node_id in other.get("constrains", ()) or other_id in current.get(
                "constrains", ()
            )
            if other["owner_role"] == actor_role and other["kind"] != "interface" and edged:
                every.append(other_id)
                sources.append(other)
        if not every or list(joined) != every:
            return refused
        if any(name not in other.get("quantities", {}) for other in sources for name in names):
            return refused
        attempt = _followed_attempt(node)
        if attempt is None or node != followed_payload(current, sources, actor_role, attempt):
            return refused
        # By name, as written: a value of 2 and one of 2.0 are two writings, while two spellings
        # of one unit (``1/(rad*s)``, ``1/rad/s``) are one.
        if all(
            written_quantity(q) == written_quantity(node["quantities"][name])
            for name, q in names.items()
        ):
            return refused
        if not quantities_are_valid(node, admitted=False):
            return refused
        validate_node(node)
        version = known[1] + 1
        rev = self._append("write", node_id, version, node)
        self._materialise(node_id, rev, version, node)
        return WriteResult(True, rev, None)

    def declare(self, node: Payload, item_ids: Sequence[str]) -> WriteResult:
        """Write a node's declared quantities: the one creator of a quantity a person declared.

        Not on the frozen interface, and ``write_node`` is unchanged. ``node`` is the whole
        node as it will stand. Where the store holds it already, nothing but its quantities
        and its ``updated`` stamp differs from the held node; where it does not, the node is
        created, and its owner is the one it names. Every quantity the revision changes or adds
        is declared (it carries the record of a decision) and each such record names one of
        ``item_ids``, each of which some changed quantity names. A quantity the node held is
        kept: none is dropped, and none that is not declared changes. An interface is never
        declared. Anything else is refused with ``declare_refused`` and writes nothing. The line
        it appends is an ordinary ``write`` (``create`` for a new node) that recovery replays as
        it replays every write.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            MalformedNodeIdError: the node id is not a legal identifier.
        """
        self._assert_current()
        node_id = validate_node_id(node.get("id"))
        refused = WriteResult(False, None, REJECT_DECLARE_REFUSED)
        try:
            validate_node(node)
        except (MissingUnitError, ValueError):
            return refused
        if node["kind"] == "interface" or not item_ids:
            return refused
        known = self._head.get(node_id)
        current: Payload | None = None if known is None else self._read_node(node_id)
        held: Mapping[str, Any] = {} if current is None else current["quantities"]
        if current is not None:
            fixed = {k for k in node if k not in ("quantities", "updated")}
            if any(node[k] != current.get(k) for k in fixed) or fixed != (
                set(current) - {"quantities", "updated"}
            ):
                return refused
        if any(name not in node["quantities"] for name in held):
            return refused
        changed = {name: q for name, q in node["quantities"].items() if held.get(name) != q}
        named = {(q.get("declared") or {}).get("item_id") for q in changed.values()}
        if not changed or any(q.get("declared") is None for q in changed.values()):
            return refused
        # A declaration revises only what a declaration wrote: a role's own quantity stays its.
        if any(name in held and held[name].get("declared") is None for name in changed):
            return refused
        if named != set(item_ids):
            return refused
        version = 1 if known is None else known[1] + 1
        rev = self._append("create" if known is None else "write", node_id, version, node)
        self._materialise(node_id, rev, version, node)
        return WriteResult(True, rev, None)

    def withdraw(self, node: Payload) -> WriteResult:
        """Take a part's declared quantities off its node: the one remover of a declared value.

        For a run at level 5 only, where a part a rule had is made and found instead once the
        release blocked its values. Not on the frozen interface, as ``declare`` is not. ``node`` is
        the whole node as it will stand: the store holds it already, nothing but its quantities and
        its ``updated`` stamp differs from the held node, at least one declared quantity is
        dropped, no quantity is added or changed, and every quantity dropped is declared. A role's
        own quantity is never taken. Anything else is refused with ``declare_refused`` and writes
        nothing. The line it appends is an ordinary ``write``.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            MalformedNodeIdError: the node id is not a legal identifier.
        """
        self._assert_current()
        node_id = validate_node_id(node.get("id"))
        refused = WriteResult(False, None, REJECT_DECLARE_REFUSED)
        try:
            validate_node(node)
        except (MissingUnitError, ValueError):
            return refused
        known = self._head.get(node_id)
        if known is None or node["kind"] == "interface":
            return refused
        current = self._read_node(node_id)
        fixed = {k for k in node if k not in ("quantities", "updated")}
        if any(node[k] != current.get(k) for k in fixed) or fixed != (
            set(current) - {"quantities", "updated"}
        ):
            return refused
        held: Mapping[str, Any] = current["quantities"]
        kept: Mapping[str, Any] = node["quantities"]
        if any(held.get(name) != q for name, q in kept.items()):
            return refused
        dropped = [name for name in held if name not in kept]
        if not dropped or any(held[name].get("declared") is None for name in dropped):
            return refused
        version = known[1] + 1
        rev = self._append("write", node_id, version, node)
        self._materialise(node_id, rev, version, node)
        return WriteResult(True, rev, None)

    def rollback(self, node_id: str, to: Revision) -> None:
        """Append a new head whose payload equals the payload at ``to``.

        Nothing is deleted and no revision is rewritten: a rollback is a forward
        move whose payload happens to be an older one.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            RevisionNotFoundError: ``to`` is not a revision of ``node_id``.
        """
        self._assert_current()
        validate_node_id(node_id)
        if to not in self._offsets:
            msg = "no such revision"
            raise RevisionNotFoundError(msg, node_id=node_id, revision=str(to))
        entry = self._entry_at(to)
        if entry["node_id"] != node_id:
            msg = "revision belongs to a different node"
            raise RevisionNotFoundError(
                msg, node_id=node_id, revision=str(to), belongs_to=entry["node_id"]
            )
        # The payload comes out of an earlier revision of this node by
        # construction. Checking it anyway states the rule in the place that
        # makes it true, so that the replay-side check has a counterpart here
        # rather than being the only statement of it.
        payload: Payload = entry["payload"]
        if payload_digest(payload) not in {
            payload_digest(self._entry_at(each)["payload"])
            for each in self._node_revs.get(node_id, [])
        }:  # pragma: no cover - unreachable while `to` is a revision of this node
            msg = "a rollback payload that was never a revision of this node"
            raise RevisionNotFoundError(msg, node_id=node_id, revision=str(to))

        version = self._head[node_id][1] + 1
        rev = self._append("rollback", node_id, version, payload)
        self._materialise(node_id, rev, version, payload)

    # ----- reads --------------------------------------------------------------

    def read_node(self, node_id: str) -> Payload:
        """Return the current payload of ``node_id``, read from its file.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            MalformedNodeIdError: the id is not a legal identifier.
            NodeNotFoundError: the store has never held this id.
        """
        self._assert_current()
        validate_node_id(node_id)
        return self._read_node(node_id)

    def diff(self, since: Revision) -> list[NodeChange]:
        """Return every accepted mutation with a revision greater than ``since``.

        Read by seeking to a known byte offset in the journal and reading the
        tail, which is what made this design worth promoting.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            RevisionNotFoundError: ``since`` is not a revision this store minted.
        """
        self._assert_current()
        head = self._next_rev - 1
        if since >= head:
            return []
        if since + 1 not in self._offsets:
            msg = "no such revision to diff from"
            raise RevisionNotFoundError(msg, revision=str(since))
        with self.journal_path.open("rb") as handle:
            handle.seek(self._offsets[since + 1])
            return _changes_after(_complete_entries(handle), since)

    def traverse_constrains(self, node_id: str) -> list[str]:
        """Return the transitive ``constrains`` closure of ``node_id``, breadth first.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            MalformedNodeIdError: the id is not a legal identifier.
            NodeNotFoundError: the store has never held ``node_id``.
        """
        self._assert_current()
        validate_node_id(node_id)
        order: list[str] = []
        seen: set[str] = {node_id}
        queue = deque(self._read_node(node_id)["constrains"])
        while queue:
            nid = queue.popleft()
            if nid in seen or nid not in self._head:
                continue
            seen.add(nid)
            order.append(nid)
            queue.extend(self._read_node(nid)["constrains"])
        return order

    def history(self, node_id: str) -> list[Revision]:
        """Return every revision of ``node_id``, oldest first.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            MalformedNodeIdError: the id is not a legal identifier.
        """
        self._assert_current()
        validate_node_id(node_id)
        return list(self._node_revs.get(node_id, []))

    def head_revision(self) -> Revision:
        """The highest revision this store has minted. Zero on an empty store.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
        """
        self._assert_current()
        return self._next_rev - 1

    def close(self) -> None:
        """Release the journal handle. Idempotent, and never refuses."""
        if not self._journal.closed:
            self._journal.close()

    # ----- internals ----------------------------------------------------------

    def _node_path(self, node_id: str) -> Path:
        """The file holding ``node_id``: :func:`node_file_path` under this store's directory.

        Every read, write and repair goes through here, so this is where the
        identifier rule is made unconditional rather than being remembered at
        each call site.

        Raises:
            MalformedNodeIdError: the id is illegal, or the name it produces
                would not stay in the graph directory.
        """
        return node_file_path(self.nodes_dir, node_id)

    def _read_node(self, node_id: str) -> Payload:
        """Read a node's payload from its file, without the staleness check."""
        path = self._node_path(node_id)
        if not path.exists():
            raise NodeNotFoundError(node_id)
        payload: Payload = json.loads(path.read_text())["payload"]
        validate_node(payload)
        return payload

    def _append(self, op: str, node_id: str, version: int, payload: Payload) -> int:
        rev = self._next_rev
        line = (
            json.dumps(
                {"rev": rev, "op": op, "node_id": node_id, "version": version, "payload": payload},
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            + b"\n"
        )
        offset = self._journal.tell()
        self._journal.write(line)
        self._journal.flush()
        os.fsync(self._journal.fileno())
        self._offsets[rev] = offset
        self._node_revs.setdefault(node_id, []).append(rev)
        self._head[node_id] = (rev, version)
        self._next_rev = rev + 1
        self._durable_size = self.journal_path.stat().st_size
        return rev

    def payload_at(self, revision: Revision) -> Payload:
        """The payload as it stood at ``revision``, read from the journal.

        The journal holds every revision's payload, so a question about the past
        is answerable without a second record. This is not on the frozen
        interface and is not meant to be: the interface is the one the store
        comparison measured, and this is a read the divergence check needs.

        Raises:
            StoreStaleError: the journal moved underneath this handle.
            RevisionNotFoundError: this store never minted ``revision``.
        """
        self._assert_current()
        if revision not in self._offsets:
            msg = "no such revision"
            raise RevisionNotFoundError(msg, revision=str(revision))
        payload: Payload = self._entry_at(revision)["payload"]
        return payload

    def _entry_at(self, rev: Revision) -> dict[str, Any]:
        with self.journal_path.open("rb") as handle:
            handle.seek(self._offsets[rev])
            entry: dict[str, Any] = json.loads(handle.readline())
            return entry

    def _materialise(self, node_id: str, rev: int, version: int, payload: Payload) -> None:
        """Replace the node file atomically. Derived from the journal, never authoritative."""
        write_node_file(self.nodes_dir, node_id, rev, version, payload)
