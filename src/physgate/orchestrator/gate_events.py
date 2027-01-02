"""The catch-accounting events: one per gate check, derived from the run-event log.

The architecture asks every gate event to log the check, the value, the node, the
module, and whether the paired reviewer had passed the work (ARCH-083). The gate
writes all of one call's checks inside one line, so a killed process can never
leave half of them on the record; this module derives one event per check from
those lines, the way the task ledger is derived from the same log. Nothing here
writes, so a later reader changes what it derives, never what was recorded.

**Whether a reviewer had passed the work** is filled here, never by the gate,
which runs before any reviewer and cannot know. It comes from a review line of
the same run, and every event says which one (``review_seq``) and on what basis:

- ``same_attempt``: the review of the same subtask's same attempt, on the same
  artefact. The loop reviews after the gate, so it is the first review that
  follows the gate line before the attempt is gated again, resumed or given a new
  session. The injected-error instrument reviews first and blind, so where no
  review follows, it is the last one that precedes the gate line under the same
  bound. Under ``on`` the loop never reviews work the gate refused (ARCH-031),
  so a blocked attempt is honestly ``None``: the field says something about a
  refusal only in ``observe`` runs and in the instrument.
- ``last_writer_of_node``: for the integration call, which no reviewer reviews,
  the review of the merged attempt that last wrote the record's node. A
  propagation failure names the node that changed, so it is stamped from the
  review that approved the change.

A record that names no node, a node only the given design wrote, an attempt no
reviewer ran on, or one whose review was ``blocked`` (a verdict that is neither a
pass nor a fail), is ``None``, with no basis.

**Every event also carries the run's manifest id.** A log's lines carry their
own ``run_id``, but not the digest of the configuration the run started under;
that digest is ``RunConfig.sha256()``, the same one ``physgate run``/``resume``
print and the evaluation layer's ``manifest_id_of`` holds every number to. The
caller passes it in rather than this module recomputing it a second way, so a
line printed here ties back to the run it came from exactly as every other
number in this codebase already does.

**Which call judged a node as a design holds it** is read from the same log
(:func:`node_gates`). A pass names no node, so the last record that names one may be of a value
that was repaired since. The call that judged a node is the one its accepted attempt was merged
on, and only where the log leaves no doubt which that is. A part whose values a person stated is
written by no attempt, and the gate's call at the parts' release judged it. That call is no gate
event and is counted nowhere (:func:`release_checks`). Where that call left a stated part in
doubt, no call is named for the part, and :func:`left_open` says that the call ran.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from physgate.orchestrator.change_sets import stated_writes
from physgate.orchestrator.common import NonEmptyStr, Timestamp
from physgate.orchestrator.events import (
    AttemptReturned,
    Event,
    GateRan,
    IntegrationGateRan,
    Merged,
    PartsGateRan,
    PartsWriteDone,
    Resumed,
    ReviewRan,
    RunStarted,
    SessionEnded,
    WriteDone,
    read_events,
)
from physgate.orchestrator.protocols import (
    LAST_CHECK,
    CheckDetails,
    CheckName,
    CheckRecord,
    ConservationDetails,
    Count,
    EquilibriumDetails,
    GateResult,
    LawDetails,
    NumericOutput,
    Outcome,
    PassDetails,
    PowerDetails,
    PropagationDetails,
    RunningGateMode,
    Scope,
    TimingDetails,
    UnitDetails,
)
from physgate.orchestrator.queue import INTEGRATION, PARTS
from physgate.orchestrator.run_config import load_run_config

#: How a gate event found the review it was stamped from.
ReviewerBasis = Literal["same_attempt", "last_writer_of_node"]


class GateEvent(BaseModel):
    """One check of one gate call, with the fields catch accounting counts."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    run_id: NonEmptyStr
    #: The run's manifest id (``RunConfig.sha256()``): ties this line back to the
    #: run it came from, the same digest every other command's printed number does.
    manifest_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    #: The sequence number of the gate line this event came from.
    seq: Annotated[int, Field(ge=0)]
    ts: Timestamp
    gate_mode: RunningGateMode
    #: The subtask, or ``integration`` for the integration call.
    subtask_id: NonEmptyStr
    attempt: Annotated[int, Field(ge=1)] | None
    check: Annotated[int, Field(ge=1, le=LAST_CHECK)]
    name: CheckName
    scope: Scope
    outcome: Outcome
    blocking: bool
    value: NumericOutput | None
    node: NonEmptyStr | None
    module: NonEmptyStr | None
    #: For a pass, how many things the check looked at: a pass over nothing and a
    #: pass over fifty are different evidence. ``None`` for any other outcome.
    evaluated: Count | None
    catalogue_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    #: Whether the paired reviewer passed the artefact this check judged: ``True``,
    #: ``False``, or ``None`` where no review of it exists.
    reviewer_had_passed: bool | None
    #: Which review the verdict comes from, and why that one.
    reviewer_basis: ReviewerBasis | None
    review_seq: Annotated[int, Field(ge=0)] | None
    #: The attempt that review reviewed.
    reviewed_subtask: NonEmptyStr | None
    reviewed_attempt: Annotated[int, Field(ge=1)] | None
    #: The run's ablation arms, as its opening line names them, so a count never reads an arm's
    #: runs as the full harness's. Each is left out where the run kept that component, so a
    #: full harness run's line keeps its bytes.
    reviewers: Literal["generalist", "off"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    skills: Literal["off"] | None = Field(default=None, exclude_if=lambda v: v is None)
    hooks: Literal["off"] | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def _a_verdict_names_its_review(self) -> GateEvent:
        named = (self.reviewer_basis, self.review_seq, self.reviewed_subtask, self.reviewed_attempt)
        present = [x is not None for x in named]
        if all(present) if self.reviewer_had_passed is not None else not any(present):
            return self
        msg = "a reviewer verdict names its review, its basis and its attempt, and only then"
        raise ValueError(msg)


class GateCheck(BaseModel):
    """One gate event with what its check said beyond the accounting fields.

    The bound the check held the value to, its message (for an unchecked record, why
    nothing could judge it) and its details, exactly as the gate wrote them in its
    line. Kept beside :class:`GateEvent` rather than inside it, so the catch-accounting
    record and what ``physgate gate-events`` prints stay as they are.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    event: GateEvent
    expected: NonEmptyStr | None
    message: NonEmptyStr
    details: CheckDetails


def gate_events(events: Iterable[Event], manifest_id: str) -> list[GateEvent]:
    """One event per check record in every gate line of ``events``, in log order.

    ``manifest_id`` is the run's manifest id (``RunConfig.sha256()``), stamped
    onto every event returned so a reader can tie a line back to its run.
    """
    return [event for event, _ in _derived(events, manifest_id)]


def gate_checks(events: Iterable[Event], manifest_id: str) -> list[GateCheck]:
    """Every gate event of ``events`` with its record's bound, message and details.

    The same events as :func:`gate_events`, from the same derivation, in the same order.
    """
    return [
        GateCheck(
            event=event, expected=record.expected, message=record.message, details=record.details
        )
        for event, record in _derived(events, manifest_id)
    ]


def release_checks(events: Iterable[Event], manifest_id: str) -> list[GateCheck]:
    """Every check of the gate's calls at the parts' release, in log order.

    That call judges the values a person stated before any session, so it belongs to no try and
    no review. It is no gate event: :func:`gate_events` and :func:`gate_checks` leave it out, so
    nothing printed and no count reads it. The operator UI shows it, apart from the gate events.
    """
    log = list(events)
    opening = _opening(log)
    return [
        GateCheck(
            event=_event(
                event, event.result, record, manifest_id=manifest_id, opening=opening, subtask=PARTS
            ),
            expected=record.expected,
            message=record.message,
            details=record.details,
        )
        for event in log
        if isinstance(event, PartsGateRan) and event.result is not None
        for record in event.result.checks
    ]


def _opening(log: Sequence[Event]) -> RunStarted | None:
    return next((e for e in log if isinstance(e, RunStarted)), None)


def _event(
    line: Event,
    result: GateResult,
    record: CheckRecord,
    *,
    manifest_id: str,
    opening: RunStarted | None,
    subtask: str,
    attempt: int | None = None,
    reviewed: tuple[ReviewRan, ReviewerBasis] | None = None,
) -> GateEvent:
    """The event of one check record of the gate line ``line``, stamped from ``reviewed``."""
    review, basis = (None, None) if reviewed is None else reviewed
    return GateEvent(
        run_id=line.run_id,
        manifest_id=manifest_id,
        seq=line.seq,
        ts=line.ts,
        gate_mode=result.mode,
        subtask_id=subtask,
        attempt=attempt,
        check=record.check,
        name=record.name,
        scope=record.scope,
        outcome=record.outcome,
        blocking=record.blocking,
        value=record.value,
        node=record.node,
        module=record.module,
        evaluated=record.details.evaluated if isinstance(record.details, PassDetails) else None,
        catalogue_sha256=result.catalogue_sha256,
        reviewer_had_passed=None if review is None else review.result.verdict == "pass",
        reviewer_basis=basis,
        review_seq=None if review is None else review.seq,
        reviewed_subtask=None if review is None else review.subtask_id,
        reviewed_attempt=None if review is None else review.attempt,
        reviewers=opening.reviewers if opening is not None else None,
        skills=opening.skills if opening is not None else None,
        hooks=opening.hooks if opening is not None else None,
    )


def _derived(events: Iterable[Event], manifest_id: str) -> Iterator[tuple[GateEvent, CheckRecord]]:
    """Each gate event, derived from the log, with the check record it came from.

    The one derivation behind both readers, so a gate event and its details can never
    come from two different walks of the log.
    """
    log = list(events)
    opening = _opening(log)
    for index, event in enumerate(log):
        if isinstance(event, GateRan):
            subtask, attempt = event.subtask_id, event.attempt
            same = _same_attempt_review(log, index, subtask, attempt)
        elif isinstance(event, IntegrationGateRan):
            subtask, attempt, same = INTEGRATION, None, None
        else:
            continue
        for record in event.result.checks:
            basis: ReviewerBasis
            if isinstance(event, IntegrationGateRan):
                review, basis = _last_writer_review(log, record.node), "last_writer_of_node"
            else:
                review, basis = same, "same_attempt"
            if review is not None and review.result.verdict == "blocked":
                # Blocked is neither a pass nor a fail: catch accounting records none.
                review = None
            yield (
                _event(
                    event,
                    event.result,
                    record,
                    manifest_id=manifest_id,
                    opening=opening,
                    subtask=subtask,
                    attempt=attempt,
                    reviewed=None if review is None else (review, basis),
                ),
                record,
            )


def recorded_gate_events(events: Path, config: Path) -> list[GateEvent]:
    """The run's gate events from its event log and its recorded configuration's digest.

    What ``physgate gate-events`` prints and the operator UI serves, from one call,
    so the two are the same events by construction rather than by comparison.

    Raises:
        CorruptEventLogError: the log holds a line this package could not have written.
        RunConfigError: there is no recorded configuration, or it is not valid.
    """
    log = read_events(events)
    return gate_events(log, load_run_config(config).sha256())


def recorded_gate_checks(events: Path, config: Path) -> list[GateCheck]:
    """The run's gate events with each record's bound, message and details.

    What the operator UI's gate-check view reads: the events ``recorded_gate_events``
    gives, from the same derivation, each beside what its check said.

    Raises:
        CorruptEventLogError: the log holds a line this package could not have written.
        RunConfigError: there is no recorded configuration, or it is not valid.
    """
    log = read_events(events)
    return gate_checks(log, load_run_config(config).sha256())


def recorded_release_checks(events: Path, config: Path) -> list[GateCheck]:
    """The run's checks at the parts' release, from its event log and its recorded configuration.

    Raises:
        CorruptEventLogError: the log holds a line this package could not have written.
        RunConfigError: there is no recorded configuration, or it is not valid.
    """
    log = read_events(events)
    return release_checks(log, load_run_config(config).sha256())


def _bounds(event: Event, subtask: str, attempt: int) -> bool:
    """Whether ``event`` ends one judging of the attempt: a new gate, a resume, a session."""
    return (
        isinstance(event, GateRan | Resumed | SessionEnded)
        and event.subtask_id == subtask
        and event.attempt == attempt
    )


def _same_attempt_review(
    log: Sequence[Event], index: int, subtask: str, attempt: int
) -> ReviewRan | None:
    """The review of the artefact the gate line at ``index`` judged, if there is one."""
    for event in log[index + 1 :]:
        if _bounds(event, subtask, attempt):
            break
        if isinstance(event, ReviewRan) and (event.subtask_id, event.attempt) == (subtask, attempt):
            return event
    for event in reversed(log[:index]):
        if _bounds(event, subtask, attempt):
            break
        if isinstance(event, ReviewRan) and (event.subtask_id, event.attempt) == (subtask, attempt):
            return event
    return None


def _last_writer_review(log: Sequence[Event], node: str | None) -> ReviewRan | None:
    """The review that approved the attempt which last wrote ``node`` into the store."""
    if node is None:
        return None
    writes = [e for e in log if isinstance(e, WriteDone) and e.node_id == node]
    if not writes:
        return None
    last = max(writes, key=lambda e: e.revision)
    reviews = [
        e
        for e in log
        if isinstance(e, ReviewRan)
        and (e.subtask_id, e.attempt) == (last.subtask_id, last.attempt)
        and e.seq < last.seq
    ]
    return reviews[-1] if reviews else None


class NodeGate(BaseModel):
    """The gate call that judged a node as a design holds it, and whether a record names it."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    #: The sequence number of the call's line.
    seq: Annotated[int, Field(ge=0)]
    #: Whether a record of the call names the node. If none does, the call passed, and found
    #: nothing on the node while it checked it together with others. That is no pass of the node.
    named: bool


#: How grave a record that names a node is. A pass names none.
_GRAVITY: Mapping[Outcome, int] = {"pass": 0, "unchecked": 1, "warn": 2, "fail": 3}

#: The outcomes that say something is wrong, or may be.
_FINDINGS: frozenset[Outcome] = frozenset({"fail", "warn"})

#: A quantity of a node as a unit finding's expression spells it: ``voltage(electrical.battery)``.
_SPELLED_NODE = re.compile(r"\(([^()\s]+)\)")


@dataclass(frozen=True)
class _Write:
    """One recorded write of a node, and the call that stood for its attempt when it was made."""

    seq: int
    node: str
    #: The attempt that made it; ``None`` for a part whose values a person stated.
    by: tuple[str, int] | None
    call: GateRan | None = None


@dataclass(frozen=True)
class _Release:
    """One call of the gate at the parts' release, which judges every stated value again."""

    seq: int
    result: GateResult


@dataclass
class _Accepted:
    """What a log says of its writes, its merges and its gate calls, read in one walk."""

    #: Each revision's write; ``None`` where two lines claim the revision.
    writes: dict[int, _Write | None] = field(default_factory=dict)
    #: The call each merged attempt was merged on; ``None`` where the log does not single it out.
    merged: dict[tuple[str, int], GateRan | None] = field(default_factory=dict)
    #: Each merged attempt's merge line, by its sequence number.
    merged_at: dict[tuple[str, int], int] = field(default_factory=dict)
    #: Every attempt's call, merged or not, in log order.
    calls: list[GateRan] = field(default_factory=list)
    integrations: list[IntegrationGateRan] = field(default_factory=list)
    #: Each revision's write of a person's stated values; ``None`` where two lines claim it.
    stated: dict[int, _Write | None] = field(default_factory=dict)
    releases: list[_Release] = field(default_factory=list)

    @classmethod
    def of(cls, events: Iterable[Event]) -> _Accepted:
        read = cls()
        # Each attempt's calls since it was last taken up again: whatever takes an attempt back
        # before its gate leaves the calls before it judging nothing.
        standing: dict[tuple[str, int], list[GateRan]] = {}

        def one(by: tuple[str, int]) -> GateRan | None:
            calls = standing.get(by, [])
            return calls[0] if len(calls) == 1 else None

        for event in events:
            if isinstance(event, IntegrationGateRan):
                read.integrations.append(event)
            elif isinstance(event, GateRan):
                read.calls.append(event)
                standing.setdefault((event.subtask_id, event.attempt), []).append(event)
            elif isinstance(event, PartsWriteDone):
                read.stated[event.revision] = (
                    None
                    if event.revision in read.stated
                    else _Write(seq=event.seq, node=event.node_id, by=None)
                )
            elif isinstance(event, PartsGateRan):
                if event.result is not None:
                    read.releases.append(_Release(seq=event.seq, result=event.result))
            elif isinstance(event, SessionEnded | AttemptReturned) or (
                isinstance(event, Resumed) and event.point != "diff"
            ):
                standing.pop((event.subtask_id, event.attempt), None)
            elif isinstance(event, WriteDone):
                by = (event.subtask_id, event.attempt)
                read.writes[event.revision] = (
                    None
                    if event.revision in read.writes
                    else _Write(seq=event.seq, node=event.node_id, by=by, call=one(by))
                )
            elif isinstance(event, Merged):
                by = (event.subtask_id, event.attempt)
                read.merged[by] = one(by)
                read.merged_at[by] = event.seq
        return read

    def own_call(self, node: str, revision: int) -> tuple[_Write, GateRan] | None:
        """The write that put ``node`` at ``revision`` and the call its attempt was merged on.

        ``None`` where the log names no such write, the attempt is not merged, or the call that
        stood when the node was written is not the one that stood at the merge.
        """
        write = self.writes.get(revision)
        if write is None or write.node != node:
            return None
        call = None if write.by is None else self.merged.get(write.by)
        return (write, call) if call is not None and call is write.call else None

    def release(self, head: int) -> _Release | None:
        """The last call at the parts' release that judged nothing above ``head``."""
        fits = [call for call in self.releases if self._before_any_above(call.seq, head)]
        return fits[-1] if fits else None

    def _before_any_above(self, seq: int, head: int) -> bool:
        """Whether the line ``seq`` came before every write above ``head``."""
        return all(
            write is None or revision <= head or seq < write.seq
            for revision, write in (*self.writes.items(), *self.stated.items())
        )

    def release_call(self, node: str, revision: int, head: int) -> tuple[_Write, _Release] | None:
        """The write that stated ``node`` at ``revision`` and the release's call that judged it.

        ``None`` where a try wrote that revision, or no line says who did, or no call followed.
        """
        write = None if revision in self.writes else self.stated.get(revision)
        call = self.release(head)
        if write is None or write.node != node or call is None or call.seq < write.seq:
            return None
        return write, call

    def release_finding(self, node: str, revision: int, head: int) -> int | None:
        """The release's call where its finding on ``node``, which no try wrote, still stands.

        For a stated part that some doubt keeps from being given its call, and for a part of the
        given design. A part given no call is read from the last record in the log that names it.
        So the release gives way only to that record, and only where it is of the design up to
        ``head`` and at least as grave. A milder one would hide what the release found.
        """
        call = self.release(head)
        grave = 0 if call is None else _gravest(call.result, node)
        if call is None or grave == 0:
            return None
        if self.release_call(node, revision, head) is None and any(
            at <= head and (write is None or write.node == node)
            for at, write in (*self.writes.items(), *self.stated.items())
        ):
            return None
        others: list[GateRan | IntegrationGateRan] = [*self.calls, *self.integrations]
        last = max(
            (c for c in others if c.seq > call.seq and _gravest(c.result, node) > 0),
            key=lambda c: c.seq,
            default=None,
        )
        if last is None or _gravest(last.result, node) < grave:
            return call.seq
        return None if self._of_the_design(last, head) else call.seq

    def _of_the_design(self, call: GateRan | IntegrationGateRan, head: int) -> bool:
        """Whether ``call`` judged no write above ``head``, and its own attempt made none."""
        made = isinstance(call, GateRan) and any(
            write is not None and write.by == (call.subtask_id, call.attempt) and revision > head
            for revision, write in self.writes.items()
        )
        return not made and self._before_any_above(call.seq, head)

    def later_calls(self, write: _Write, head: int) -> list[GateRan | IntegrationGateRan] | None:
        """The accepted calls after ``write`` on the design up to ``head``, which holds the write.

        Every other merged attempt's call, and the last call on the whole design. A module's later
        attempt judges what it writes and says nothing of what its earlier one found elsewhere, so
        the earlier call still counts; a call on the whole design judges all of it again.

        A call that judged a write above ``head``, or whose own attempt made one, is of another
        design than the one shown. ``None`` where an attempt merged after ``write`` has no call the
        log singles out: it may have had a finding on the node.
        """
        merged: list[GateRan] = []
        for by, call in self.merged.items():
            made = [r for r, w in self.writes.items() if w is not None and w.by == by]
            if by == write.by or max(made, default=0) > head:
                continue
            if call is None:
                if self.merged_at[by] > write.seq:
                    return None
            elif self._judged_up_to(call) <= head:
                merged.append(call)
        whole = [c for c in self.integrations if self._judged_up_to(c) <= head]
        calls: list[GateRan | IntegrationGateRan] = [*merged, *whole[-1:]]
        return [call for call in calls if call.seq > write.seq]

    def open_finding(self, write: _Write, head: int) -> int:
        """How grave the worst finding is that names the node and that no merge has settled.

        An attempt that was never merged may have been refused over a value already accepted, and
        the log does not say. So a failure or a warning of one made after ``write``, on the design
        up to ``head``, is open until a later attempt of its subtask is merged. A subtask that
        wrote the node itself is taken to have proposed the value it was refused for.
        """
        writers = {
            w.by[0]
            for w in self.writes.values()
            if w is not None and w.by is not None and w.node == write.node
        }
        settled = {
            call.subtask_id: call.seq
            for call in sorted((c for c in self.merged.values() if c), key=lambda c: c.seq)
        }
        return max(
            (
                _GRAVITY[record.outcome]
                for call in self.calls
                if (call.subtask_id, call.attempt) not in self.merged
                and call.seq > max(write.seq, settled.get(call.subtask_id, -1))
                and call.subtask_id not in writers
                and self._judged_up_to(call) <= head
                for record in call.result.checks
                if record.node == write.node and record.outcome in _FINDINGS
            ),
            default=0,
        )

    def _judged_up_to(self, call: GateRan | IntegrationGateRan) -> int:
        """The newest revision written before ``call``."""
        before = (r for r, w in self.writes.items() if w is not None and w.seq < call.seq)
        return max(before, default=0)


def node_gates(
    events: Iterable[Event], design: Mapping[str, int], head: int
) -> dict[str, NodeGate]:
    """The call that judged each node of a design as the design holds it, where the log says so.

    ``design`` is each node's revision in the design shown, and ``head`` the design's own
    revision. A node is judged by the call its accepted attempt was merged on: the attempt whose
    recorded write put it at that revision. An attempt that was refused or is still open judges
    nothing, and nothing that came after ``head`` does. A part whose values a person stated, and
    that no attempt has written since, is judged by the last call at the parts' release, which
    judges every stated value again.

    A finding is never lost by that. Where an accepted call after it judged the node at that
    same revision and names it (another module's, or the call on the whole design), the gravest
    record counts, and of equally grave ones the latest.

    A node is left out where there is doubt, and a reader then has nothing new to say of it: its
    writer or its call is not known, nor that of an attempt merged after it; a call that counts
    has a failure or a warning that names no node; an attempt that was never merged has a graver
    finding on it than any that counts (:meth:`_Accepted.open_finding`); or no record names the
    node, and its call failed or checked nothing, or a finding that names another node lists it.
    Even then a node no attempt wrote is given the release's call where that names it, unless the
    last call to name it is at least as grave (:meth:`_Accepted.release_finding`).
    """
    read = _Accepted.of(events)
    found: dict[str, NodeGate] = {}
    for node, revision in design.items():
        own = read.own_call(node, revision) or read.release_call(node, revision, head)
        gate = None if own is None else _gate_of(read, node, own, head)
        if gate is None and (seq := read.release_finding(node, revision, head)) is not None:
            gate = NodeGate(seq=seq, named=True)
        if gate is not None:
            found[node] = gate
    return found


def left_open(events: Iterable[Event], design: Mapping[str, int], head: int) -> tuple[str, ...]:
    """The stated parts of a design that the gate's call at the release judged and left in doubt.

    ``design`` and ``head`` are :func:`node_gates`'s. A part is named where a decision stated its
    values as the design holds them, the release's call judged them, :func:`node_gates` names no
    call for it, and the doubt is that call's own: it failed, it has a failure or a warning that
    names no node, or one that lists the part beside another. The part was then neither shown to
    be right nor found at fault. A call that checked nothing leaves nothing open: no check was
    made. A doubt only a later call raised is not the release's, so that part is not named.
    """
    log = list(events)
    read = _Accepted.of(log)
    stated = stated_writes(log)
    judged = node_gates(log, design, head)
    found: list[str] = []
    for node, revision in sorted(design.items()):
        if node in judged or stated.get(revision) != node:
            continue
        own = read.release_call(node, revision, head)
        if own is None:
            continue
        result = own[1].result
        if result.verdict != "pass" or _finds_on_no_node(result) or node in _listed(result):
            found.append(node)
    return tuple(found)


def _gate_of(
    read: _Accepted, node: str, own: tuple[_Write, GateRan | _Release], head: int
) -> NodeGate | None:
    """The call that counts for ``node``, given its write and that write's call, or ``None``."""
    write, call = own
    later = read.later_calls(write, head)
    if later is None or any(_finds_on_no_node(c.result) for c in (call, *later)):
        return None
    calls = [call, *later]
    naming = [
        (_GRAVITY[r.outcome], c.seq) for c in calls for r in c.result.checks if r.node == node
    ]
    if read.open_finding(write, head) > max(naming, default=(0, 0))[0]:
        return None
    if naming:
        return NodeGate(seq=max(naming)[1], named=True)
    if (
        call.result.verdict == "pass"
        and _checked_something(call.result)
        and not any(node in _listed(c.result) for c in calls)
    ):
        return NodeGate(seq=call.seq, named=False)
    return None


def _gravest(result: GateResult, node: str) -> int:
    """How grave the call's worst record that names ``node`` is; 0 where none names it."""
    return max((_GRAVITY[r.outcome] for r in result.checks if r.node == node), default=0)


def _finds_on_no_node(result: GateResult) -> bool:
    """Whether the call has a failure or a warning that names no node: it may be any node's."""
    return any(r.node is None and r.outcome in _FINDINGS for r in result.checks)


def _checked_something(result: GateResult) -> bool:
    """Whether a pass of the call is a pass over at least one thing."""
    return any(isinstance(r.details, PassDetails) and r.details.evaluated for r in result.checks)


def _listed(result: GateResult) -> set[str]:
    """The nodes the call's failures and warnings are about beside the one each of them names."""
    return {
        node
        for record in result.checks
        if record.outcome in _FINDINGS
        for node in _nodes_in(record.details)
    }


def _nodes_in(details: CheckDetails) -> Iterable[str]:
    """The nodes a finding's details list, in whichever form it has."""
    if isinstance(details, PowerDetails):
        return details.contributing
    if isinstance(details, ConservationDetails):
        return [term.node_id for term in details.terms]
    if isinstance(details, LawDetails | TimingDetails):
        return [given.node_id for given in details.inputs]
    if isinstance(details, PropagationDetails):
        return [node for edge in details.unwritten for node in edge.split("->")]
    if isinstance(details, EquilibriumDetails):
        return [value.support for value in (*details.solved, *details.declared)]
    if isinstance(details, UnitDetails):
        return _SPELLED_NODE.findall(details.expression)
    return ()
