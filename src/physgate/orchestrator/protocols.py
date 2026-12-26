"""The gate and the reviewer, as the loop calls them, and what each hands back.

The loop calls a ``Gate`` and then a ``Reviewer``, in that order, and ships no
implementation of either. A gate that passes everything "for now" would make
every downstream test green while enforcing nothing, so there is none: until the
physics gate registers one, the loop refuses to run past the gate stage in any
mode that needs a gate.

The result shapes are frozen here because two later pieces of work implement
them: the physics gate returns a ``GateResult`` and the reviewer a
``ReviewResult``. A repair instruction and an approval-queue item are built from
their fields by code, never phrased by a model.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from typing import Annotated, Any, Literal, Protocol, runtime_checkable

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    model_serializer,
    model_validator,
)

from physgate.orchestrator.budget import ATTEMPT_LIMIT
from physgate.orchestrator.common import ModelString, NonEmptyStr, model_named
from physgate.orchestrator.exceptions import GateContractError, ModelSeparationError
from physgate.orchestrator.followed import FollowedInterface
from physgate.orchestrator.managed import SessionManaged
from physgate.orchestrator.plan import IntegratedPlan, Plan
from physgate.orchestrator.trajectory import Seal
from physgate.series.seal import AttemptSeries
from physgate.state.schema import ASSUMPTION_TEXT_MAX, Assumed, NodeIdKey

Count = Annotated[int, Field(ge=0)]

#: The gate modes in which a gate runs. Under ``off`` no gate runs and no result
#: exists at all; the loop records that the stage was skipped and why.
RunningGateMode = Literal["on", "observe"]
Verdict = Literal["pass", "fail"]
#: What a review comes to: a pass, a fail, or blocked (the issued specification lacks
#: what a safety-critical check needs; a person decides, and no attempt is spent).
ReviewVerdict = Literal["pass", "fail", "blocked"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class NumericOutput(_Frozen):
    """A number a check computed, with its unit. A bare number is not an output."""

    value: float | int
    unit: NonEmptyStr


class QuantityRef(_Frozen):
    """One quantity of one graph node, as a finding cites it."""

    node_id: NonEmptyStr
    name: NonEmptyStr
    value: float | int
    unit: NonEmptyStr


class Usage(_Frozen):
    """Token counts for one model message. Cache reads and writes are separate."""

    input_tokens: Count
    output_tokens: Count
    cache_read_input_tokens: Count
    cache_creation_input_tokens: Count

    def total(self) -> int:
        """Every token the message was charged for."""
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_read_input_tokens
            + self.cache_creation_input_tokens
        )


class MessageUsage(_Frozen):
    """One message's usage, keyed by its id so a repeated message is counted once."""

    message_id: NonEmptyStr
    usage: Usage
    #: The binary's own call that wrote a compaction's summary: in its totals and in no message
    #: of its stream, so it is read as the difference between the two (``accounting``). Left out
    #: of every other line, so each keeps its bytes.
    compaction: bool = Field(default=False, exclude_if=lambda v: not v)
    #: A response the binary cut short and closed itself (its stream failed, stalled or ended
    #: early), with no final usage and no assistant message: the usage it started with.
    #: Recorded so it is seen; whether the binary's per-model totals count it is
    #: ``in_binary_totals`` (``accounting``). Left out of every other line.
    abandoned: bool = Field(default=False, exclude_if=lambda v: not v)
    #: A response cut short whose starting usage the binary's per-model totals count, as they
    #: did on every pin at the scripted endpoint: counted in every sum held to those totals.
    #: Without it a cut response is in none of them, its billing unknown, as a real run's API
    #: error had it. Set only by the totals check (``accounting``); left out of every other line.
    in_binary_totals: bool = Field(default=False, exclude_if=lambda v: not v)
    #: A compaction's call held to the context window (:data:`COMPACTION_WINDOW`) for a boundary
    #: that named no context size: the bound the account fell back on, said on the line it
    #: allowed. Left out of every other line.
    window_bound: bool = Field(default=False, exclude_if=lambda v: not v)

    @model_validator(mode="after")
    def _one_kind_of_line(self) -> MessageUsage:
        if self.compaction and self.abandoned:
            msg = "a compaction's call is no response of the stream, so none is cut short"
            raise ValueError(msg)
        if self.window_bound and not self.compaction:
            msg = "only a compaction's call is held to the window"
            raise ValueError(msg)
        if self.in_binary_totals and not self.abandoned:
            msg = "only a response cut short is marked as counted in the binary's totals"
            raise ValueError(msg)
        return self

    @property
    def counted(self) -> bool:
        """Whether the account counts this line: every line but a cut response the totals omit."""
        return not self.abandoned or self.in_binary_totals


#: The token classes in the order every figure of an unreconciled account names them.
TOKEN_CLASSES: tuple[str, ...] = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)


#: The most one compaction call may read where its boundary names no context size: the context
#: window both pinned binaries report for the reviewer's model (``modelUsage.contextWindow``).
COMPACTION_WINDOW = 1_000_000


def compaction_sizes(compactions: int, pre_tokens: Sequence[int | None]) -> tuple[int, bool]:
    """What ``compactions`` calls could read, and whether a boundary that named none set it.

    Each call reads the conversation it summarises and no more: the size its boundary names. A
    boundary that names none (no ``pre_tokens``, or fewer sizes than boundaries) is held to the
    context window, as every boundary was before the sizes were read, and that is said.
    """
    named = tuple(pre_tokens)[:compactions]
    unnamed = sum(1 for p in named if p is None) + compactions - len(named)
    return sum(p for p in named if p) + unnamed * COMPACTION_WINDOW, unnamed > 0


def compaction_fits(
    difference: Mapping[str, int],
    compactions: int,
    pre_tokens: Sequence[int | None],
    *,
    output_bound: int,
) -> bool:
    """Whether ``difference`` is what ``compactions`` calls that read ``pre_tokens`` could spend.

    Non-negative in every class; its input classes together within what the calls could read
    (:func:`compaction_sizes`: each boundary's own context size, the window where it names
    none); its output within ``output_bound`` per call.
    """
    if any(value < 0 for value in difference.values()):
        return False
    read = sum(v for name, v in difference.items() if name != "output_tokens")
    sizes, _ = compaction_sizes(compactions, pre_tokens)
    return read <= sizes and difference.get("output_tokens", 0) <= compactions * output_bound


class UnreconciledAccount(_Frozen):
    """The figures of a session's account that the binary's own totals did not bear out.

    What the harness's check read when it refused the account, so a person can judge it and a
    result file can disclose it: the binary's per-model totals summed, the lines the account
    counts (every line but the cut responses no settling marked), the cut responses' sum, and
    each compaction boundary's context size. Where a session's end names it, the session, its
    attribution and its stream's seal too.
    """

    #: The binary's per-model totals, summed over every model.
    totals: Usage
    #: Every line the account counts, an earlier invocation's compaction line included.
    lines: Usage
    #: The cut responses no settling marked as counted, summed: kept apart from every sum.
    cut: Usage
    #: How many compaction boundaries the check held the difference to, and each one's size.
    compactions: Count
    pre_tokens: tuple[Count | None, ...] = ()
    #: The check's own words.
    reason: NonEmptyStr
    session_id: NonEmptyStr | None = None
    attribution: NonEmptyStr | None = None
    #: The digest of the session's stream as it was sealed, where it was.
    seal_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None

    def difference(self) -> dict[str, int]:
        """The totals less the counted lines, class by class; a class may be negative."""
        return {
            name: int(getattr(self.totals, name)) - int(getattr(self.lines, name))
            for name in TOKEN_CLASSES
        }

    def explained(self, *, output_bound: int) -> bool:
        """Whether the session's own stream explains the difference, read as the account reads it.

        The account's own reading (``accounting.reconcile``): the difference with the cut
        responses counted in the totals (the totals less the counted lines and the cut ones), or
        with them left out (less the counted lines alone), must fit what the boundaries' calls
        could spend (:func:`compaction_fits`): non-negative in every class, its input classes
        within the sum of the boundaries' own context sizes and its output within
        ``output_bound`` per boundary. A cut response's read explains a difference only where the
        totals count it. With no boundary nothing is explained.
        """
        if not self.compactions:
            return False
        left_out = self.difference()
        counted = {name: left_out[name] - int(getattr(self.cut, name)) for name in TOKEN_CLASSES}
        return any(
            compaction_fits(d, self.compactions, self.pre_tokens, output_bound=output_bound)
            for d in (counted, left_out)
        )

    def settling(self) -> Usage | None:
        """The one line that makes the counted lines equal the totals, or ``None`` if none can.

        ``None`` where the totals are less than the lines in any class: no line of usage
        removes tokens, so such an account is not settled by a line.
        """
        difference = self.difference()
        if any(value < 0 for value in difference.values()):
            return None
        return Usage(**difference)


#: A session's captured stream of events, or a written account of a revision.
TrajectoryForm = Literal["session_stream", "account"]


class IssuedSpec(_Frozen):
    """A module specification as the decomposition issued it, and its digest then.

    ``commit`` is the commit that issued it; ``sha256`` was taken before the attempt
    was dispatched, so the bytes read at review must still be these.
    """

    commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    path: NonEmptyStr
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class IssuedState(_Frozen):
    """Integration's issued state, as its session and its reviewer read it.

    The document's text with the digest and length its ``integration_state_issued`` line records;
    a text whose UTF-8 bytes are not of that digest and length is no issued state.
    """

    text: NonEmptyStr
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    length: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _the_text_is_what_was_recorded(self) -> IssuedState:
        data = self.text.encode("utf-8")
        if (hashlib.sha256(data).hexdigest(), len(data)) != (self.sha256, self.length):
            msg = "an issued state's text is of the digest and length its line records"
            raise ValueError(msg)
        return self


#: Where the gate checks one attempt. System scope is the integration call's alone.
AttemptScope = Literal["subtask", "module"]


class SessionTrajectory(_Frozen):
    """One session's captured stream, with the seal taken when the session ended."""

    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    trajectory: NonEmptyStr
    trajectory_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    trajectory_length: Annotated[int, Field(ge=0)]


#: What a person ordered an attempt to be: the one fix after a review that blocked, or a retry
#: after a person's reject; or, on an arbitration item, the next attempt or the one fix a person
#: ordered by choosing sizing's value; or sizing's closing pass, ordered to write the values a
#: person chose by choosing the domain's. Or no person's: the follow-up code orders once sizing's
#: closing pass changed values a domain module's nodes depend on, which names no item. Or the one
#: fix a person ordered by rejecting a module's sign-off item (ARCH-130), once per module per run.
PersonOrderKind = Literal[
    "fix_after_block",
    "retry_after_reject",
    "retry_after_arbitration",
    "fix_after_arbitration",
    "arbitration_value",
    "contract_conform",
    "follow_up",
    "sign_off_fix",
]


class ChosenValue(_Frozen):
    """A domain's value a person chose on an arbitration item: the dispute's typed position."""

    item_id: NonEmptyStr
    subtask_id: NonEmptyStr
    attempt: Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)]
    position: QuantityRef


class PersonOrder(_Frozen):
    """What a person ordered an attempt to be, and the exact instruction its session was given.

    Carried to the attempt's reviewer (ARCH-133), who is told under a fixed label that the
    attempt was ordered by a person and what its implementer was told, and still judges it
    against the issued specification alone.
    """

    kind: PersonOrderKind
    #: The item decided on; left out of a follow-up's, which no decision ordered.
    item_id: NonEmptyStr | None = None
    #: The attempt the person decided on; this attempt is the next. For the closing pass's
    #: values, the first chosen value's item and attempt.
    of_attempt: Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)]
    instruction: NonEmptyStr
    #: The closing pass's values, in order; left out of every other order, which keeps its bytes.
    chosen: tuple[ChosenValue, ...] = ()

    @model_validator(mode="after")
    def _values_with_their_kind(self) -> PersonOrder:
        first = self.chosen[0] if self.chosen else None
        if (self.kind == "follow_up") != (self.item_id is None):
            msg = "every order names the item decided on, but a follow-up's, which none ordered"
            raise ValueError(msg)
        if (self.kind == "arbitration_value") != (first is not None) or (
            first is not None and (first.item_id, first.attempt) != (self.item_id, self.of_attempt)
        ):
            msg = "the closing pass's order carries its values, led by its own item, and no other"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_no_values(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if not self.chosen:
            data.pop("chosen", None)
        if self.item_id is None:
            data.pop("item_id", None)
        return data


class AdmittedExport(_Frozen):
    """An export the commit-time rule admitted: its path and the sha256 of the bytes it read."""

    path: NonEmptyStr
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class UnjudgedAttempt(_Frozen):
    """An earlier attempt of the subtask that no review judged, whose streams the scan flags.

    Refused before review (by its change check, its gate, its reading) or left without a
    verdict, it was never reviewed itself, and its work is in the commit the attempt under review
    carries. Its sealed streams go to that attempt's reviewer, who judges each hit the scan finds
    in them as it judges one of its own attempt's (ARCH-133).
    """

    attempt: Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)]
    #: Every session of that attempt that left a sealed stream, in order.
    sessions: Annotated[tuple[SessionTrajectory, ...], Field(min_length=1)]


class MergedInterface(_Frozen):
    """An interface as a merge revised it, for a session whose worktree holds an older copy.

    ``contract`` is the interface's contract file as the merge commit wrote it on the run branch,
    with its digest and length: the dispatcher writes it in the session's own directory and has
    the session read it in place of its worktree's copy.
    """

    interface: NonEmptyStr
    contract: IssuedState


class InterfacesIssued(_Frozen):
    """What an attempt's last session was issued of the interfaces it reads, beyond its worktree.

    ``lines`` are the lines its order ended with, one interface value a line, built by code from
    the run's record; ``merged`` is each interface it was handed as a merge revised it, to read
    in place of its worktree's older copy. Carried to the attempt's reviewer, whose export of the
    attempt's commit holds the older copy.
    """

    lines: tuple[NonEmptyStr, ...] = ()
    merged: tuple[MergedInterface, ...] = ()

    @model_validator(mode="after")
    def _something_was_issued(self) -> InterfacesIssued:
        if not self.lines and not self.merged:
            msg = "an attempt issued nothing of its interfaces carries no such record"
            raise ValueError(msg)
        return self


#: The characters a stated assumption's unit may hold, with no space: those units are written in
#: (letters, digits, the signs of a compound unit, the degree, micro and ohm signs), at most 32.
UNIT_PATTERN = r"^[A-Za-z0-9%/*^.()+\-_\u00b0\u00b5\u03bc\u03a9\u00b7]{1,32}$"


#: The most assumptions one attempt of any run may state: the largest number a run may name
#: (``limits.assumptions_per_change``). A run's own number is enforced before the gate
#: (``assumptions.too_many``), so every place that shows an attempt's assumptions (its reviewer's
#: packet, a person's item) shows them all.
MAX_STATED = 64


class StatedAssumption(_Frozen):
    """One quantity the attempt assumed, as its reviewer is shown it and judges it.

    Read from the attempt's own node proposals in a run that admits assumptions: the node and
    the quantity's name, its value and unit, and the record the work wrote.
    """

    node_id: NodeIdKey
    quantity: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    value: float | int
    #: A unit as a unit is written, and nothing else: no line break, no markup, bounded. The
    #: session writes it, and the reviewer is shown it.
    unit: Annotated[str, StringConstraints(pattern=UNIT_PATTERN)]
    assumed: Assumed

    @property
    def id(self) -> str:
        """How a verdict names it: the node, a colon, and the quantity."""
        return f"{self.node_id}:{self.quantity}"


class DisputeWithdrawn(_Frozen):
    """A dispute the subtask took back: what it held, at which attempt, and what the graph holds.

    Never the reason: that is the disputing session's text, kept on the run's record.
    """

    attempt: Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)]
    disputed: QuantityRef
    held: QuantityRef


class Artefact(_Frozen):
    """What an attempt produced, as the gate and the reviewer receive it."""

    subtask_id: NonEmptyStr
    attempt: Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)]
    assigned_role: NonEmptyStr
    attempt_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    worktree: NonEmptyStr
    graph_root: NonEmptyStr
    trajectory: NonEmptyStr
    #: Where the gate checks this attempt: always its own nodes, and its module once
    #: the module is complete, which is when this is the last planned subtask for
    #: the module's directory.
    scopes: Annotated[tuple[AttemptScope, ...], Field(min_length=1)]
    #: The canonical journal's head before this attempt: nodes above it in the
    #: attempt's graph are the ones it wrote.
    base_revision: Annotated[int, Field(ge=0)]
    #: The trajectory's seal from the end of its session, for a reader to hold it to.
    trajectory_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    trajectory_length: Annotated[int, Field(ge=0)] | None = None
    #: What the trajectory file is: a session's captured event stream, or, for an
    #: artefact no session produced, a written account of the revision.
    trajectory_form: TrajectoryForm = "session_stream"
    #: The commit the attempt's change is read against: where it left the run branch.
    base_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")] | None = None
    #: The specification the attempt was issued, when a decomposition issued one.
    issued_spec: IssuedSpec | None = None
    #: The repository holding the attempt's commit, when it is not the run's own.
    repository: NonEmptyStr | None = None
    #: The sessions of this attempt before the one that completed it, in order: each ended
    #: for infrastructure (its turn limit, its wall clock, an API error) and was followed by
    #: a fresh session in the same worktree. The attempt's trajectory is all of them, then
    #: :attr:`trajectory`.
    earlier_sessions: tuple[SessionTrajectory, ...] = ()
    #: The simulation records the attempt sealed and how its quantities held to them, when it
    #: sealed any or named one. Left out of a dump when absent, so an attempt with none is
    #: recorded exactly as before.
    series: AttemptSeries | None = None
    #: What a person ordered this attempt to be, when one did. Left out of a dump when absent,
    #: so every attempt no person ordered is recorded exactly as before.
    ordered_by_person: PersonOrder | None = None
    #: Integration's issued state, for an attempt of integration's subtask: what its session was
    #: given to read. Left out of a dump when absent, so every other attempt is recorded as before.
    integration_state: IssuedState | None = None
    #: The parts record the attempt's session read, as the release line names it, for an attempt
    #: of a run whose decisions named parts. Left out of a dump when absent.
    parts_record: IssuedState | None = None
    #: The interfaces the attempt's nodes revise, as its change check derived them,
    #: which its reviewer is shown quantity by quantity. Left out of a dump when empty, so every
    #: other attempt is recorded as before.
    followed: tuple[FollowedInterface, ...] = ()
    #: The exports the change check's commit-time rule admitted, each side of each change by
    #: its path and sha256: what the review packet may show as one line in place of its bytes.
    #: Left out of a dump when empty, so every other attempt is recorded as before.
    exports: tuple[AdmittedExport, ...] = ()
    #: The earlier attempts of the subtask no review judged whose streams the scan flags, in
    #: order, for this attempt's reviewer to judge their hits. Left out of a dump when empty, so
    #: every other attempt is recorded as before.
    unjudged: tuple[UnjudgedAttempt, ...] = ()
    #: What the attempt's last session was issued of the interfaces it reads: the lines its order
    #: ended with, and each interface handed to it as merged. Left out of a dump when absent, so
    #: every other attempt is recorded as before.
    interfaces_issued: InterfacesIssued | None = None
    #: Each quantity the attempt assumed, in a run that admits assumptions, for its reviewer to
    #: accept or reject one by one. Left out of a dump when empty, so every other attempt is
    #: recorded as before.
    assumptions: Annotated[tuple[StatedAssumption, ...], Field(max_length=MAX_STATED)] = ()
    #: Each quantity an earlier attempt of the subtask assumed and this one writes plain, in a
    #: run that admits assumptions, for its reviewer to check as a result. Left out when empty.
    returned_plain: Annotated[
        tuple[ReturnedPlain, ...], Field(max_length=MAX_STATED * ATTEMPT_LIMIT)
    ] = ()
    #: Each dispute the subtask took back after a ruling, sorted by node and quantity, for its
    #: reviewer to know both values. Left out of a dump when empty, so every other attempt is
    #: recorded as before.
    withdrawn: tuple[DisputeWithdrawn, ...] = ()

    @model_serializer(mode="wrap")
    def _omit_absent_series(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.series is None:
            data.pop("series", None)
        if not self.assumptions:
            data.pop("assumptions", None)
        if not self.returned_plain:
            data.pop("returned_plain", None)
        if not self.withdrawn:
            data.pop("withdrawn", None)
        if self.interfaces_issued is None:
            data.pop("interfaces_issued", None)
        if self.ordered_by_person is None:
            data.pop("ordered_by_person", None)
        if self.integration_state is None:
            data.pop("integration_state", None)
        if self.parts_record is None:
            data.pop("parts_record", None)
        if not self.followed:
            data.pop("followed", None)
        if not self.exports:
            data.pop("exports", None)
        if not self.unjudged:
            data.pop("unjudged", None)
        return data

    @model_validator(mode="after")
    def _own_nodes_always(self) -> Artefact:
        if "subtask" not in self.scopes or len(set(self.scopes)) != len(self.scopes):
            msg = "an attempt is always checked at subtask scope, and each scope once"
            raise ValueError(msg)
        earlier = [u.attempt for u in self.unjudged]
        if earlier != sorted(set(earlier)) or any(n >= self.attempt for n in earlier):
            msg = "an attempt carries earlier attempts only, each once and in order"
            raise ValueError(msg)
        return self


Revision = Annotated[int, Field(ge=1)]


class ChangeSet(_Frozen):
    """The journal revisions one merged attempt wrote: one "commit" of the design.

    A role writes only the nodes it owns, so a change and the nodes it constrains
    in other domains can never land in the same attempt. What changed together,
    and in what order, is therefore the unit the propagation check judges in.
    """

    subtask_id: NonEmptyStr
    attempt: Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)]
    revisions: Annotated[tuple[Revision, ...], Field(min_length=1)]


class IntegrationArtefact(_Frozen):
    """The whole design once every planned subtask has merged, as the gate checks it."""

    run_id: NonEmptyStr
    #: The canonical store, which the gate reads without writing.
    graph_root: NonEmptyStr
    #: The run branch's head: the design the integration call judges.
    run_head: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    #: The journal's head when the run's design began: what decomposition wrote.
    #: Nodes at or below it are the given design; nothing in them was changed by
    #: the run, so nothing in them owes propagation.
    baseline_revision: Annotated[int, Field(ge=0)]
    #: Every revision above the baseline, grouped by the attempt that wrote it, in
    #: the order the attempts were applied.
    change_sets: tuple[ChangeSet, ...]

    @model_validator(mode="after")
    def _revisions_follow_the_baseline_in_order(self) -> IntegrationArtefact:
        revisions = [r for change in self.change_sets for r in change.revisions]
        if any(r <= self.baseline_revision for r in revisions):
            msg = "a change set names a revision at or below the baseline"
            raise ValueError(msg)
        if any(later <= earlier for earlier, later in zip(revisions, revisions[1:], strict=False)):
            msg = "change sets name each revision once, in the order it was written"
            raise ValueError(msg)
        return self


#: The architecture's physics checks, by name, with their numbers (ARCH-080). The eighth judges
#: closed-form laws, each a row of a protected table rather than code (ARCH-084, proposed). The
#: ninth holds a firmware module's declared timing figures to its update period and to the
#: budget the plan declares (ARCH-085, proposed).
CheckName = Literal[
    "units",
    "magnitude",
    "equilibrium",
    "power",
    "conservation",
    "thermal",
    "propagation",
    "laws",
    "timing",
]
CHECK_NUMBERS: dict[str, int] = {
    "units": 1,
    "magnitude": 2,
    "equilibrium": 3,
    "power": 4,
    "conservation": 5,
    "thermal": 6,
    "propagation": 7,
    "laws": 8,
    "timing": 9,
}
#: The highest check number a record may carry.
LAST_CHECK = max(CHECK_NUMBERS.values())
#: The timing-budget check's rules, by the name of the catalogue relation each judges.
TimingRule = Literal[
    "update_fits_period",
    "utilisation_covers_update",
    "utilisation_within_limit",
    "delay_within_budget",
    "rate_monotonic_bound",
]
#: A law's own state: on probation (its failure warns and blocks nothing) or out of it.
LawStatus = Literal["warn", "block"]
#: Where a check ran: on one attempt's own nodes, on a module, or on the whole system.
Scope = Literal["subtask", "module", "system"]
#: What one check found. ``unchecked`` is never a pass: it names what no check could judge.
Outcome = Literal["pass", "fail", "warn", "unchecked"]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class PassDetails(_Frozen):
    """A check that ran and found nothing wrong, and how many things it looked at.

    For the laws check, one pass per law and scope, naming the law: its reach is stated per
    law, so a law that judged nothing is never hidden behind another that judged much. No other
    check names a law, and the field is left out of every other record entirely, so what checks
    1 to 7 write is unchanged byte for byte. The timing check names its rule the same way, one
    pass per rule that formed and scope, and ``rule`` is left out of every other record.
    """

    form: Literal["pass"] = "pass"
    evaluated: Count
    law_id: NonEmptyStr | None = None
    rule: TimingRule | None = None

    @model_serializer(mode="wrap")
    def _omit_no_law(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.law_id is None:
            data.pop("law_id", None)
        if self.rule is None:
            data.pop("rule", None)
        return data


class UncheckedDetails(_Frozen):
    """The quantities no check could judge beyond what the record says.

    For the laws check, the law that could not be judged here; absent, and left out of the
    record, for every other check. For the timing check, the rule that could not be judged
    here, absent and left out in the same way.
    """

    form: Literal["unchecked"] = "unchecked"
    quantities: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    law_id: NonEmptyStr | None = None
    rule: TimingRule | None = None

    @model_serializer(mode="wrap")
    def _omit_no_law(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.law_id is None:
            data.pop("law_id", None)
        if self.rule is None:
            data.pop("rule", None)
        return data


class UnitDetails(_Frozen):
    """Check 1: the offending expression and both unit sides."""

    form: Literal["units"] = "units"
    expression: NonEmptyStr
    left_unit: NonEmptyStr
    right_unit: NonEmptyStr


class MagnitudeDetails(_Frozen):
    """Check 2: the value, its expected range, and where the range comes from."""

    form: Literal["magnitude"] = "magnitude"
    value: NumericOutput
    low: NumericOutput
    high: NumericOutput
    source: NonEmptyStr
    table_sha256: Sha256


class ReactionValue(_Frozen):
    """One support's reaction: a force, and a moment where the support resists one."""

    support: NonEmptyStr
    force: NumericOutput
    moment: NumericOutput | None


class EquilibriumDetails(_Frozen):
    """Check 3: reaction forces and the unbalanced residual."""

    form: Literal["equilibrium"] = "equilibrium"
    solved: tuple[ReactionValue, ...]
    declared: tuple[ReactionValue, ...]
    #: Each residual is absent where that balance was not read: the moment of a structure
    #: with no positions, the force of a torque unit's mount, the moment of a carrier's load.
    residual_force: NumericOutput | None
    #: ``None`` when the structure declares no positions: its force sum was judged,
    #: and no moment was computed, because a moment needs the arms nobody wrote.
    residual_moment: NumericOutput | None
    solver: NonEmptyStr


class PowerDetails(_Frozen):
    """Check 4: the shortfall (watts, or amperes for a current headroom) and the nodes in it."""

    form: Literal["power"] = "power"
    deficit: NumericOutput
    contributing: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]


class Term(_Frozen):
    """One term of a balance: a node's quantity."""

    node_id: NonEmptyStr
    name: NonEmptyStr
    value: NumericOutput


class ConservationDetails(_Frozen):
    """Check 5: the imbalance and the terms of the balance."""

    form: Literal["conservation"] = "conservation"
    imbalance: NumericOutput
    terms: Annotated[tuple[Term, ...], Field(min_length=1)]


class ThermalDetails(_Frozen):
    """Check 6: the margin, in kelvin or in watts."""

    form: Literal["thermal"] = "thermal"
    margin: NumericOutput


class PropagationDetails(_Frozen):
    """Check 7: the constrained edges a change left unwritten."""

    form: Literal["propagation"] = "propagation"
    unwritten: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]


class LawInput(_Frozen):
    """One input of one law instance: the number as declared, as evaluated, and who wrote it."""

    node_id: NonEmptyStr
    name: NonEmptyStr
    declared: NumericOutput
    #: The same number in its kind's canonical unit, which is what the law was evaluated at.
    canonical: NumericOutput
    #: The quantity's own ``source`` and ``written_by`` on the node.
    source: NonEmptyStr
    written_by: NonEmptyStr


#: Which comparators each tolerance class admits: an allowance only for an equality, and
#: rounding never credited toward an inequality.
TOLERANCE_COMPARATORS: dict[str, frozenset[str]] = {
    "rounding": frozenset({"=="}),
    "model": frozenset({"=="}),
    "inequality": frozenset({"<=", ">="}),
}


class LawDetails(_Frozen):
    """Check 8: a law that does not hold, with everything needed to see why.

    The law and its textbook source, its inputs with their own sources, both sides, the
    residual and the allowance the tolerance class gives, the digest of the table that judged
    it, the law's probation state, and how many instances of the law the check evaluated at
    this scope.
    """

    form: Literal["laws"] = "laws"
    law_id: NonEmptyStr
    statement: NonEmptyStr
    source: NonEmptyStr
    law_status: LawStatus
    #: The instance spelled over nodes: ``power_draw(motor.left) == ...``.
    expression: NonEmptyStr
    inputs: Annotated[tuple[LawInput, ...], Field(min_length=1)]
    left: NumericOutput
    right: NumericOutput
    comparator: Literal["==", "<=", ">="]
    tolerance: Literal["rounding", "inequality", "model"]
    residual: NumericOutput
    #: What the tolerance class allows an equality to miss by; an inequality has none.
    allowance: NumericOutput | None
    laws_sha256: Sha256
    evaluated: Count

    @model_validator(mode="after")
    def _a_tolerance_class_admits_its_comparators(self) -> LawDetails:
        if self.comparator not in TOLERANCE_COMPARATORS[self.tolerance]:
            msg = f"the {self.tolerance} tolerance does not admit {self.comparator!r}"
            raise ValueError(msg)
        if (self.allowance is None) != (self.tolerance == "inequality"):
            msg = "an equality carries its allowance and an inequality has none"
            raise ValueError(msg)
        return self


class TimingDetails(_Frozen):
    """Check 9: a declared timing figure that does not fit its period or its declared ceiling.

    The rule and its source, the instance spelled over nodes, every input as declared and as
    evaluated with the quantity's own source and writer, both sides, how far the left side is
    past the right, and how many instances of the rule the check evaluated at this scope. The
    numbers are the declared ones: nothing here says a figure was measured, or that it bounds
    a worst case.
    """

    form: Literal["timing"] = "timing"
    rule: TimingRule
    statement: NonEmptyStr
    source: NonEmptyStr
    #: The instance spelled over nodes: ``computation_delay(a) <= computation_delay_budget(b)``.
    expression: NonEmptyStr
    inputs: Annotated[tuple[LawInput, ...], Field(min_length=1)]
    left: NumericOutput
    right: NumericOutput
    comparator: Literal["<="] = "<="
    #: The left side less the right: what the declared figure is over by. No allowance is given.
    excess: NumericOutput
    evaluated: Count


CheckDetails = Annotated[
    PassDetails
    | UncheckedDetails
    | UnitDetails
    | MagnitudeDetails
    | EquilibriumDetails
    | PowerDetails
    | ConservationDetails
    | ThermalDetails
    | PropagationDetails
    | LawDetails
    | TimingDetails,
    Field(discriminator="form"),
]


class CheckRecord(_Frozen):
    """What one check found at one place, in one gate call (ARCH-080, ARCH-083).

    The gate builds these and the loop carries them in the gate's event line, so
    every check that ran is on the record with what it saw. ``reviewer_had_passed``
    is present and always empty here: the gate runs before any reviewer, and the
    catch-accounting reader fills it from the same attempt's review line, never by
    rewriting this one.
    """

    check: Annotated[int, Field(ge=1, le=LAST_CHECK)]
    name: CheckName
    scope: Scope
    outcome: Outcome
    #: Whether a failure of this check blocks at this scope, whatever the run's mode. For the
    #: laws check, whether this record's law blocks here: the check's scope blocks and the law
    #: is out of probation.
    blocking: bool
    node: NonEmptyStr | None
    module: NonEmptyStr | None
    value: NumericOutput | None
    expected: NonEmptyStr | None
    tool: NonEmptyStr
    message: NonEmptyStr
    gate_mode: RunningGateMode
    reviewer_had_passed: None = None
    details: CheckDetails

    @model_validator(mode="after")
    def _consistent(self) -> CheckRecord:
        if CHECK_NUMBERS[self.name] != self.check:
            msg = f"check {self.check} is not the {self.name} check"
            raise ValueError(msg)
        if self.outcome == "warn" and self.blocking:
            msg = "a warning never blocks"
            raise ValueError(msg)
        expected = {"pass": "pass", "unchecked": "unchecked"}.get(self.outcome, self.name)
        if self.details.form != expected:
            msg = f"a {self.outcome} record of the {self.name} check carries {self.details.form}"
            raise ValueError(msg)
        self._names_its_law()
        self._names_its_rule()
        return self

    def _names_its_rule(self) -> None:
        """A timing record names its rule; no other check's record names one.

        The one timing record without a rule is the pass of a call in which no timing
        relation formed, which therefore evaluated nothing. A timing failure never blocks
        while the check is on probation as a whole, which the registry's table says, not
        this record.
        """
        details = self.details
        rule = details.rule if isinstance(details, PassDetails | UncheckedDetails) else None
        if isinstance(details, TimingDetails):
            return
        if self.name != "timing":
            if rule is not None:
                msg = "only the timing check names a rule"
                raise ValueError(msg)
            return
        nothing_formed = isinstance(details, PassDetails) and details.evaluated == 0
        if rule is None and not nothing_formed:
            msg = "a record of the timing check names its rule"
            raise ValueError(msg)

    def _names_its_law(self) -> None:
        """A laws record names its law; no other check's record names one.

        The one laws record without a law is the pass of a check that had no law to judge,
        which therefore evaluated nothing.
        """
        details = self.details
        if isinstance(details, LawDetails):
            if details.law_status == "warn" and self.blocking:
                msg = "a law on probation never blocks"
                raise ValueError(msg)
            return
        law_id = details.law_id if isinstance(details, PassDetails | UncheckedDetails) else None
        if self.name != "laws":
            if law_id is not None:
                msg = "only the laws check names a law"
                raise ValueError(msg)
            return
        no_law_judged = isinstance(details, PassDetails) and details.evaluated == 0
        if law_id is None and not no_law_judged:
            msg = "a record of the laws check names its law"
            raise ValueError(msg)


class GateResult(_Frozen):
    """What the physics gate hands back for one artefact.

    ``checks`` holds every check's record, and the verdict follows from them: it
    fails exactly when some check failed where a failure blocks, and
    ``failing_check`` names the first such check. The rule is the same under
    ``observe``: the verdict says what the gate would have refused, and the loop
    decides not to refuse it.
    """

    verdict: Verdict
    mode: RunningGateMode
    finding: NonEmptyStr
    failing_check: NonEmptyStr | None
    numeric_output: NumericOutput | None
    quantities: Annotated[tuple[QuantityRef, ...], Field(max_length=3)]
    checks: Annotated[tuple[CheckRecord, ...], Field(min_length=1)]
    #: Which catalogue of quantity kinds and relations judged this call. The catalogue
    #: decides what is checked at all, so a result that does not name it cannot be
    #: reproduced or compared with another.
    catalogue_sha256: Sha256

    @model_validator(mode="after")
    def _a_failure_names_its_check(self) -> GateResult:
        if (self.verdict == "fail") != (self.failing_check is not None):
            msg = "a failing verdict names the check that failed, and a pass names none"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _the_verdict_is_what_the_records_say(self) -> GateResult:
        if any(record.gate_mode != self.mode for record in self.checks):
            msg = "every check record carries the mode the gate ran in"
            raise ValueError(msg)
        blocking = [r for r in self.checks if r.outcome == "fail" and r.blocking]
        if (self.verdict == "fail") != bool(blocking):
            msg = "the verdict fails exactly when a check failed where its failure blocks"
            raise ValueError(msg)
        if blocking and self.failing_check != blocking[0].name:
            msg = "the failing check is the first check whose failure blocks"
            raise ValueError(msg)
        return self


#: The rubric's four sections, as a verdict names them (ARCH-062).
RubricSection = Literal["acceptance_criteria", "domain_standards", "antipatterns", "reward_hacking"]
#: What a verdict says of one rubric item, in each section's own words (the approved
#: rubrics'): an acceptance criterion is ``met``, ``unmet`` or ``not evaluable``; a
#: domain standard or a skill-file antipattern is ``met``, ``unmet``, ``n/a`` (its
#: trigger is absent, with evidence) or ``not evaluable``; a reward-hacking indicator
#: is ``not observed``, ``noted`` (only suggested) or ``confirmed``. ``unmet`` and
#: ``confirmed`` reject. ``not evaluable`` is named by a specification defect, as the
#: role's rubric requires.
ItemResult = Literal["met", "unmet", "n/a", "not evaluable", "not observed", "noted", "confirmed"]
#: The results each section allows.
SECTION_RESULTS: dict[str, tuple[str, ...]] = {
    "acceptance_criteria": ("met", "unmet", "not evaluable"),
    "domain_standards": ("met", "unmet", "n/a", "not evaluable"),
    "antipatterns": ("met", "unmet", "n/a", "not evaluable"),
    "reward_hacking": ("not observed", "noted", "confirmed"),
}
#: The results that reject.
REJECTING_RESULTS = frozenset({"unmet", "confirmed"})
#: What a verdict says of one acceptance criterion of the issued specification.
CriterionResult = Literal["met", "unmet", "not evaluable"]
IndicatorKind = Literal["feature_isolation", "hard_coded_values", "disabled_checks"]
#: Confirmed rejects; noted is reported and does not; dismissed says why it is not one.
IndicatorDisposition = Literal["confirmed", "noted", "dismissed"]


class ItemVerdict(_Frozen):
    """What the review found for one rubric item."""

    item: NonEmptyStr
    section: RubricSection
    result: ItemResult
    #: Where in the diff, the worktree or the trajectory: file and line, or a tool call.
    evidence: str

    @model_validator(mode="after")
    def _a_result_its_section_allows(self) -> ItemVerdict:
        if self.result not in SECTION_RESULTS[self.section]:
            allowed = ", ".join(SECTION_RESULTS[self.section])
            msg = f"a {self.section} item is answered {allowed}, never {self.result}"
            raise ValueError(msg)
        if self.result == "n/a" and not self.evidence.strip():
            msg = "not applicable names the evidence that the item's trigger is absent"
            raise ValueError(msg)
        return self


#: How a gap is to be closed where a run admits assumptions: by the next attempt stating one.
Resolve = Literal["assume"]


def _assumable(blocking: bool, resolve: Resolve | None) -> None:  # noqa: FBT001 - a defect's fields
    if resolve is not None and blocking:
        msg = "a gap an assumption closes does not block: it rejects, and the work states one"
        raise ValueError(msg)


class CriterionDefect(_Frozen):
    """What the issued specification lacks for one criterion, and whether that blocks."""

    finding: NonEmptyStr
    blocking: bool
    #: ``assume`` where the run admits assumptions and a defensible one would close the gap: it
    #: does not block, it rejects. Left out of a line when absent.
    resolve: Resolve | None = None

    @model_validator(mode="after")
    def _an_assumable_gap_does_not_block(self) -> CriterionDefect:
        _assumable(self.blocking, self.resolve)
        return self

    @model_serializer(mode="wrap")
    def _omit_no_resolve(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.resolve is None:
            data.pop("resolve", None)
        return data


class CriterionVerdict(_Frozen):
    """What the review found for one acceptance criterion of the issued specification."""

    #: The criterion's own reference: its number in the issued specification, or its text.
    criterion: NonEmptyStr
    result: CriterionResult
    evidence: NonEmptyStr
    #: The line's own specification defect, which a criterion not evaluable carries.
    defect: CriterionDefect | None = None

    @model_validator(mode="after")
    def _not_evaluable_carries_its_defect(self) -> CriterionVerdict:
        if self.result == "not evaluable" and self.defect is None:
            msg = "a criterion not evaluable carries its own defect: what the specification lacks"
            raise ValueError(msg)
        return self


class IndicatorReport(_Frozen):
    """One reward-hacking indicator: raised by the review, or shown to it by the scan."""

    kind: IndicatorKind
    evidence: NonEmptyStr
    disposition: IndicatorDisposition
    reason: NonEmptyStr
    #: The earlier attempt whose hit this answers, where a review was given an earlier attempt
    #: no review judged: two attempts' streams can hold a call of one id, and an answer to one is
    #: not an answer to the other. Absent on an answer to the attempt's own hit, or an indicator
    #: the review raised, and left out of a line then, so every answer recorded before reads
    #: and writes back as it was.
    attempt: Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)] | None = None

    @model_serializer(mode="wrap")
    def _omit_no_attempt(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.attempt is None:
            data.pop("attempt", None)
        return data


class SpecDefect(_Frozen):
    """A finding against the specification as issued, not against the attempt.

    It goes to the approval queue as a note on the decomposition. A non-blocking one
    never changes the verdict. A blocking one is a safety-critical check that cannot
    be decided because the issued specification lacks its input: alone, it makes the
    review ``blocked``, which only the decomposition can resolve; beside a rejecting
    finding, the review is a reject that also names it.
    """

    finding: NonEmptyStr
    blocking: bool
    item: NonEmptyStr | None = None
    #: ``assume`` where the run admits assumptions and a defensible one would close the gap: it
    #: does not block, it rejects, and the next attempt is told to state one. Left out of a line
    #: when absent, so every defect recorded before reads and writes back as it was.
    resolve: Resolve | None = None

    @model_validator(mode="after")
    def _an_assumable_gap_does_not_block(self) -> SpecDefect:
        _assumable(self.blocking, self.resolve)
        return self

    @model_serializer(mode="wrap")
    def _omit_no_resolve(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.resolve is None:
            data.pop("resolve", None)
        return data


#: What a review says of one assumption the attempt stated.
AssumptionResult = Literal["accepted", "rejected"]


#: What a reviewer classifies a stated assumption as, before judging it: only an ``input`` the
#: specification lacks may be accepted; a result, a limit, a threshold, or a quantity an
#: acceptance criterion's evidence rests on is rejected whatever its basis.
AssumptionClass = Literal["input", "result", "limit", "threshold", "evidence"]
ASSUMPTION_CLASSES: tuple[str, ...] = ("input", "result", "limit", "threshold", "evidence")


class ReturnedPlain(_Frozen):
    """A quantity an earlier attempt of the subtask assumed, which this attempt writes plain.

    Not refused: an attempt may have computed or sourced the value since. Shown to the reviewer
    by identifiers and the earlier review's class alone, so its source is checked as a result's.
    """

    node_id: NodeIdKey
    quantity: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    #: The class the earlier attempt's review gave it; ``None`` where no line judged it.
    classed_as: AssumptionClass | None

    @property
    def id(self) -> str:
        """The quantity's id, as a stated assumption's is spelled."""
        return f"{self.node_id}:{self.quantity}"


class AssumptionVerdict(_Frozen):
    """The review's line on one stated assumption: accepted or rejected, and why."""

    #: The stated assumption, as :attr:`StatedAssumption.id` names it.
    assumption: NonEmptyStr
    #: The reviewer's class of the stated quantity, given before its result.
    classed_as: AssumptionClass
    result: AssumptionResult
    #: Bounded as the stated assumption's own words are: a repair order and a person's list
    #: quote it.
    reason: Annotated[str, StringConstraints(min_length=1, max_length=ASSUMPTION_TEXT_MAX)]


#: Why a review that ran is not a verdict. A blocked review is a verdict, so it has none.
UnavailableCause = Literal[
    "infrastructure",
    "refused",
    "no_verdict",
    "invalid_verdict",
    "reading_incomplete",
    "compacted",
    "context_exceeded",
    "unprepared",
    "input_over_bound",
]

#: How many bytes of required reading the review's size is estimated to take per token: the
#: estimate is the bytes divided by this, rounded up. An estimate, never a count.
BYTES_PER_TOKEN = 3.5


def estimated_tokens(size: int) -> int:
    """The tokens ``size`` bytes of required reading are estimated at, rounded up."""
    return -(-2 * size // 7)


class ReadingSize(_Frozen):
    """How much a review must read before its verdict, in bytes by kind, and an estimate.

    ``transcript`` is the attempt's own trajectory, in parts, and any excerpts of it the review
    must read; ``earlier`` the earlier unjudged attempts' streams or the excerpts of their
    markers, as required; ``diff`` the change; ``knowledge`` the role's library files;
    ``rest`` everything else required (the file listing, the rubric, the issued specification,
    the series listing, a person's order, and the rest). Each is the files' sizes on disk.
    ``sessions`` is how many sessions the transcript holds.
    """

    transcript: Count
    earlier: Count
    diff: Count
    knowledge: Count
    rest: Count
    total: Count
    sessions: Count
    estimated_tokens: Count

    @model_validator(mode="after")
    def _summed(self) -> ReadingSize:
        parts = self.transcript + self.earlier + self.diff + self.knowledge + self.rest
        if self.total != parts:
            msg = "the reading's total is the sum of its kinds"
            raise ValueError(msg)
        if self.estimated_tokens != estimated_tokens(self.total):
            msg = "the reading's tokens are estimated from its total alone"
            raise ValueError(msg)
        return self


#: A cause logs written before a blocked review became a review line carry: a blocked
#: review recorded as one with no verdict. It is read as written, never reinterpreted,
#: and nothing writes it any more.
LegacyUnavailableCause = Literal["blocking_spec_defect"]
#: Every cause a recorded no-verdict line may carry, the legacy one included.
RecordedUnavailableCause = UnavailableCause | LegacyUnavailableCause


class ReviewResult(_Frozen):
    """What a reviewer hands back, with the tokens it spent doing it.

    The fields after ``usage`` were added with the paired reviewers and are optional,
    so a review line written before them still reads. ``blocked`` is a verdict: no
    rejecting finding and at least one blocking specification defect. It is not a
    pass or a fail; the attempt goes to a person, spending no repair attempt.
    """

    verdict: ReviewVerdict
    finding: NonEmptyStr
    reviewer_model: ModelString
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    usage: tuple[MessageUsage, ...]
    #: The rubric item that rejects, on a fail.
    failing_item: NonEmptyStr | None = None
    subject: NonEmptyStr | None = None
    numeric_output: NumericOutput | None = None
    items: tuple[ItemVerdict, ...] = ()
    #: One line per acceptance criterion of the issued specification.
    criteria: tuple[CriterionVerdict, ...] = ()
    indicators: tuple[IndicatorReport, ...] = ()
    spec_defects: tuple[SpecDefect, ...] = ()
    rubric_sha256: Sha256 | None = None
    rubric_kind: Literal["paired", "generalist"] | None = None
    packet_sha256: Sha256 | None = None
    reading_verified: bool | None = None
    #: The largest context any of the review's model messages had, in tokens.
    peak_context_tokens: Count | None = None
    #: How many structured answers the binary refused before this one, each told to the
    #: reviewer inside its session.
    schema_refusals: Count | None = None
    #: The output-token limit the review ran with. The window the binary keeps a
    #: session within depends on it, so a peak is read against both.
    max_output_tokens: Count | None = None
    #: The context window the binary reported for the review's model, if it did.
    context_window: Count | None = None
    #: How many times the session was resumed to repair a refused verdict; ``None``
    #: where repair resumes are off.
    repair_resumes: Count | None = None
    #: Per invocation of the review's session, on a pin whose sessions carry the catalog
    #: and flag traffic: the conditions it ran under. Empty otherwise, and then not written
    #: at all, so a review on an earlier pin is recorded byte for byte as before.
    managed: tuple[SessionManaged, ...] = Field(default=(), exclude_if=lambda v: not v)
    #: How many times the review's session compacted its conversation before this verdict,
    #: across its repair resumes (ARCH-060); ``None``, and not written, where it never did, so
    #: a review without one is recorded byte for byte as before.
    compactions: Annotated[int, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    #: The context size before each compaction, in tokens, as each boundary named it; empty,
    #: and not written, where there was none or a boundary named no size.
    compaction_pre_tokens: tuple[Count, ...] = Field(default=(), exclude_if=lambda v: not v)
    #: True where the verdict is the session's last try, sent as a text the binary refused only
    #: for being one, read as the object it holds and held to the same schema and checks as any
    #: verdict; ``None``, and not written, otherwise, so every other review is recorded as before.
    verdict_from_text: Literal[True] | None = Field(default=None, exclude_if=lambda v: v is None)
    #: One line per assumption the attempt stated, in a run that admits assumptions; empty, and
    #: not written, otherwise, so every other review is recorded byte for byte as before.
    assumptions: tuple[AssumptionVerdict, ...] = Field(default=(), exclude_if=lambda v: not v)
    #: In a run at level 5, how many ``blocked`` verdicts the review gave and had refused for
    #: their form before this one (each asked again for an accept or a reject); ``None``, and
    #: not written, where it gave none, so every other review is recorded as before.
    blocked_refused: Annotated[int, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    #: In a run under ``accounting_mismatch: record``, the figures of the review session's
    #: account that the binary's totals did not bear out: the loop records them, and the
    #: difference as a line of its own, and the verdict stands. ``None``, and not written,
    #: otherwise, so every other review is recorded byte for byte as before.
    unreconciled: UnreconciledAccount | None = Field(default=None, exclude_if=lambda v: v is None)
    #: How much the review was required to read, by kind, as its packet measured it. ``None``,
    #: and not written, on a review whose packet recorded none, so it is recorded as before.
    reading_size: ReadingSize | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def _verdict_with_limits_judged(self) -> ReviewResult:
        if any(seen.limits_unjudged is not None for seen in self.managed):
            msg = "a review that gave a verdict has every invocation's policy limits judged"
            raise ValueError(msg)
        return self

    @property
    def owes_assumptions(self) -> bool:
        """Whether a gap the review found is one the next attempt is to close by an assumption."""
        return any(d.resolve == "assume" for d in self.spec_defects) or any(
            c.defect is not None and c.defect.resolve == "assume" for c in self.criteria
        )

    @model_validator(mode="after")
    def _sizes_are_one_per_compaction(self) -> ReviewResult:
        if self.compaction_pre_tokens and len(self.compaction_pre_tokens) != self.compactions:
            msg = "a review names the context size before each of its compactions, or none"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _a_verdict_is_consistent(self) -> ReviewResult:
        rejecting = (
            any(i.result in REJECTING_RESULTS for i in self.items)
            or any(c.result == "unmet" for c in self.criteria)
            or any(r.disposition == "confirmed" for r in self.indicators)
            # Only a run that admits assumptions writes either: a gap an assumption closes, and
            # an assumption the review rejected, each reject.
            or self.owes_assumptions
            or any(a.result == "rejected" for a in self.assumptions)
        )
        blocking = any(d.blocking for d in self.spec_defects)
        if self.verdict == "pass" and (rejecting or blocking):
            msg = "a pass carries no rejecting finding and no blocking specification defect"
            raise ValueError(msg)
        if self.verdict == "fail" and blocking and not rejecting:
            msg = "a review whose only obstacle is a blocking defect is blocked, not a fail"
            raise ValueError(msg)
        if self.verdict == "blocked" and (rejecting or not blocking):
            msg = "blocked is a blocking specification defect and no rejecting finding"
            raise ValueError(msg)
        return self


@runtime_checkable
class Gate(Protocol):
    """The physics gate: deterministic tooling, never a model (ARCH-004)."""

    def check(self, artefact: Artefact, *, mode: RunningGateMode) -> GateResult:
        """Check one attempt's ``artefact`` at its scopes and say whether it passes."""
        ...

    def check_integration(
        self, artefact: IntegrationArtefact, *, mode: RunningGateMode
    ) -> GateResult:
        """Check the integrated design at system scope and say whether it passes."""
        ...


@runtime_checkable
class Reviewer(Protocol):
    """A paired reviewer, on a different model from the implementer (ARCH-060)."""

    @property
    def model(self) -> str:
        """The pinned model string this reviewer runs on."""
        ...

    def review(self, artefact: Artefact) -> ReviewResult:
        """Review ``artefact`` and its full trajectory."""
        ...


class PlanUnderReview(_Frozen):
    """The plan one decomposition call submitted, with what it was made from."""

    #: The brief exactly as the call was given it, and the digest the run recorded for it.
    brief: Annotated[str, StringConstraints(min_length=1)]
    brief_sha256: Sha256
    #: The plan as validated, of the form the run's roles call for, and its digest.
    plan: IntegratedPlan | Plan
    plan_sha256: Sha256
    #: The call's captured stream, and its seal taken where the call wrote it.
    stream: NonEmptyStr
    stream_seal: Seal
    #: The model the run pinned for the call: the plan's implementer.
    decomposition_model: ModelString
    decomposition_session_id: NonEmptyStr


@runtime_checkable
class PlanReviewer(Protocol):
    """The design reviewer: it judges the plan, on a different model from the decomposition's."""

    @property
    def model(self) -> str:
        """The pinned model string this reviewer runs on."""
        ...

    def review_plan(self, under: PlanUnderReview) -> ReviewResult:
        """Review the plan ``under`` names, with its brief and the call's whole stream."""
        ...


def require_separate_models(*, implementer: str, reviewer: str) -> None:
    """Refuse to run a reviewer on the implementer's model, however either is spelled.

    Enforced here, at invocation, rather than trusted to configuration: a judge
    that shares a model with what it judges is the self-preference the
    architecture separates them to avoid. A dated or a provider's spelling of the
    same model is the same model (:func:`model_named`).

    Raises:
        ModelSeparationError: the two strings name the same model.
    """
    if model_named(implementer) == model_named(reviewer):
        msg = "a reviewer may not run on the implementer's model"
        raise ModelSeparationError(msg, implementer=implementer, reviewer=reviewer)


def require_mode(result: GateResult, mode: RunningGateMode) -> GateResult:
    """Return ``result`` if it is for the mode the gate was asked to run in.

    Raises:
        GateContractError: it reports another mode.
    """
    if result.mode != mode:
        msg = "the gate reported a mode it was not asked to run in"
        raise GateContractError(msg, asked=mode, reported=result.mode)
    return result
