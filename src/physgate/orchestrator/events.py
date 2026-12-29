"""The run-event log: one append-only line for everything the loop did.

The loop's position is derived from this file and from nothing held in memory,
so a killed orchestrator loses nothing it had not yet written, and a fresh
process reading the file sees exactly what the loop saw. Every line carries a
sequence number, a UTC timestamp, the run id and the run's gate mode.

The task ledger is a projection of this log, not the other way round: the
ledger's line shape is fixed by the architecture and cannot hold a stage, a
cause or a timestamp, and this log exists to hold them.

Append-only is structural. There is no update and no delete, and every append
is flushed and synced before it returns, because some of these lines are
write-ahead records that a restart has to be able to trust.
"""

from __future__ import annotations

import hashlib
import io
import os
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol, TypedDict, TypeVar, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_serializer,
    model_validator,
)

from physgate.contracts.clause import ContractResult
from physgate.contracts.pairs import ContractPair
from physgate.orchestrator.arbitration import (
    ContractConflict,
    DisputeConflict,
    Held,
    Level,
    Standing,
    Withdrawn,
)
from physgate.orchestrator.budget import (
    ATTEMPT_LIMIT,
    BUDGET_BEFORE_RECORDED,
    MAX_MODULE_RESTARTS,
    InfraCause,
    RecordedBudget,
)
from physgate.orchestrator.common import (
    GateMode,
    NonEmptyStr,
    Timestamp,
    first_problem,
    utc_now,
    utc_stamp,
)
from physgate.orchestrator.design_pairs import DesignPair
from physgate.orchestrator.dispute import plain
from physgate.orchestrator.escalation import BackendName, Decision
from physgate.orchestrator.escalation_state import EscalationState
from physgate.orchestrator.exceptions import (
    CorruptEventLogError,
    DutyUnownedError,
    RoleRegisterError,
    RunConfigError,
)
from physgate.orchestrator.followed import FollowedInterface
from physgate.orchestrator.install import InstallFacts
from physgate.orchestrator.managed import (
    FlagCache,
    LimitsSeen,
    ObservedTraffic,
    PolicyEntry,
    SessionManaged,
    stricter_only,
)
from physgate.orchestrator.packages import InstalledPackage
from physgate.orchestrator.plan import (
    PLAN_MAX_SCALE,
    Components,
    CriterionWords,
    InterfaceConsumers,
    SystemRequirements,
    component_list_problems,
    list_problems,
    plan_scale,
    words_problems,
)
from physgate.orchestrator.protocols import (
    GateResult,
    QuantityRef,
    ReadingSize,
    RecordedUnavailableCause,
    ReviewResult,
    SpecDefect,
    StatedAssumption,
    UnavailableCause,
    UnreconciledAccount,
    Usage,
)
from physgate.orchestrator.repair import Finding
from physgate.orchestrator.trajectory import Seal
from physgate.orchestrator.usage_limit import AccountWindow, UsageLimit
from physgate.oslayer.probe import OsLayerState
from physgate.reviewers.scan import ScanHit
from physgate.roles import owner_of, owners_of
from physgate.series.seal import SeriesCheck, SessionSeries
from physgate.state.held_file import HeldFile
from physgate.state.schema import NodeIdKey
from physgate.state.write_account import WriteAccount

#: The eight stages of the per-subtask loop, in the architecture's order (ARCH-030).
Stage = Literal[
    "resolve", "spawn", "verify_reading", "implement", "gate", "review", "decide", "diff"
]

#: An attempt number: the largest repair budget and its one fix bound it in the record itself,
#: so no attempt past the sixth can even be written down; replay holds each run to the cap its
#: own recorded budget gives.
Attempt = Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)]
Sha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

#: What an incident is about. Each halts the run; none spends from the repair budget.
#: ``cross_role_write`` is a node changed by a role that does not own it, a write the store's
#: own guard refuses; ``duty_breach`` is a write the store accepts and a cross-cutting duty
#: forbids (ARCH-051). A run recorded before ``duty_breach`` existed keeps the cause it was
#: recorded with. ``interface_mismatch`` is an interface node the store holds otherwise than the
#: plan's contract pairs say: missing, not an interface, or owned by another role than the pair's
#: producer, so no contract can be tested against it. ``issued_state_mismatch`` is integration's
#: issued state that the run's record, read again, no longer gives: a line it was built from was
#: rewritten after the state was issued. ``declaration_mismatch`` is integration's declaration line
#: that its merged commit, read again with the change check's parser, no longer gives.
#: ``parts_record_mismatch`` is the parts record that the release line named, built again from
#: the plan and the released decisions at a dispatch or a review, and no longer the one it named.
#: ``decisions_unreadable`` is a line of the decisions file the queue's reader refuses: the run
#: halts on it, named by file and line, until a person mends the file. ``no_progress`` is a hold or
#: release line the loop was about to write again with no line of another kind between: the rule
#: owes it again and nothing changes, so the run halts on it rather than writing it for ever.
#: ``waits_on_nothing`` is a run started under ``release_2`` that reached a wait with no item open
#: to a person: whatever the wait rules did, nothing is left to wait for, so it halts naming what is
#: held on what. ``account_unreconciled`` is a session's account that the binary's own totals do
#: not bear out after every reading the account takes, in a run under ``accounting_mismatch:
#: halt``: an arithmetic disagreement on a stream the runtime alone wrote, which a person may
#: resolve at a terminal. A stream something else wrote is ``trajectory_tampered``, never this.
#: ``start_unrecorded`` is a role session a resume found whose first hook never wrote the record a
#: resume compares with: under the sandbox, with its stop confirmed, its stream empty and its hook
#: log holding nothing, it was stopped in its first seconds, and a person may release the run. A
#: session that removed its own record leaves the same gap, so the harness never goes on by
#: itself. A version from before this cause cannot read a log that holds it.
IncidentCause = Literal[
    "cross_role_write",
    "merge_conflict",
    "merge_refused",
    "foreign_journal_line",
    "store_refusal",
    "node_files_unrecoverable",
    "managed_settings_changed",
    "run_branch_moved",
    "trajectory_tampered",
    "account_unreconciled",
    "review_material_read",
    "held_out_read",
    "placeholder_refused",
    "withheld_file_unsure",
    "os_layer_misplaced",
    "os_layer_aborted",
    "reaper_unverified",
    "stream_quarantined",
    "queue_item_mismatch",
    "decisions_rewritten",
    "duty_breach",
    "interface_mismatch",
    "issued_state_mismatch",
    "declaration_mismatch",
    "parts_record_mismatch",
    "decisions_unreadable",
    "run_records_changed",
    "no_progress",
    "waits_on_nothing",
    "start_unrecorded",
]


def start_unrecorded_words(session_id: str) -> str:
    """What a ``start_unrecorded`` incident says of the one session it is about.

    The loop writes it, and the command and the replay hold the incident to exactly it, so a
    person's release is of that session and of nothing else.
    """
    return (
        f"leftover session {session_id}: the record its first hook writes is missing; it was "
        "spawned under the sandbox, its stop is confirmed, its stream is empty and its hook log "
        "holds nothing"
    )


#: Why a run stopped short of the end of its plan.
HaltReason = Literal[
    "incident",
    "infrastructure_exhausted",
    "credential_refused",
    "decomposition_failed",
    "os_layer_unavailable",
    "disk_full",
    "role_not_built",
    "usage_limit",
]

#: The cause a failed decomposition's halt names, before the colon of its detail, where its call
#: ended on the account's usage limit.
LIMIT_CAUSE = "usage_limit"

#: Halts a resume continues from, the same attempt with a fresh schedule: the
#: infrastructure schedule ran out, the credential was refused and has since been
#: replaced, the OS layer would not start and has since been repaired, or the account's
#: usage limit was reached (a resume goes on only after its reset: the loop's to hold).
#: Of the others, ``incident resolve`` takes the few it names. No command lifts any other, and
#: ``disk_full`` is one of those: a session's own records were lost, so that run is over.
RESUMABLE_HALTS: frozenset[str] = frozenset(
    {"infrastructure_exhausted", "credential_refused", "os_layer_unavailable", "usage_limit"}
)

#: Who spent a token: ``<what>:<invocation id>``. The invocation id is the Claude Code
#: session id of the one call, so decomposition invocations can be counted.
ATTRIBUTION = r"^(decomposition|session|reviewer|routing):[A-Za-z0-9_-]{1,128}$"


class Envelope(TypedDict):
    """What every line carries, filled in by the log: spread into an event at the call site.

    Building each event where it is emitted, with this spread in, lets the type
    checker see every field of every line the loop writes. A field name or a
    type that does not match the event is a type error, not a line the log
    refuses at run time.
    """

    seq: int
    ts: str
    run_id: str
    gate_mode: GateMode


class _Event(BaseModel):
    """What every line carries."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    seq: Annotated[int, Field(ge=0)]
    ts: Timestamp
    run_id: NonEmptyStr
    gate_mode: GateMode


class RunStarted(_Event):
    """The first line of every log: the run and the digest of its recorded config."""

    kind: Literal["run_started"] = "run_started"
    config_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    #: The escalation backend the run is bound to, as its configuration names it; ``None``
    #: on a log written before the escalation interface existed, whose loop asked none.
    escalation_backend: BackendName | None = None
    #: ``act`` in a run that acts on a person's decisions, which replay reads to hold the closing
    #: pass's wait; left out of a run that records only, so its line keeps its bytes.
    queue_decisions: Literal["act"] | None = None
    #: ``observe``, ``on`` or ``repair:N`` in a run that reviews its plan, which replay reads to
    #: hold every dispatch to the review's line, and but under ``observe`` to the person's decision
    #: on a plan it did not pass; left out of a run that does not, so its line keeps its bytes.
    design_review: Literal["observe", "on", "repair:1", "repair:2", "repair:3"] | None = None
    #: ``on`` in a run that asks which parts a person has or can make, which replay reads to
    #: hold every dispatch until each part is decided; left out of a run that does not ask, so
    #: its line keeps its bytes.
    parts_on_hand: Literal["on"] | None = None
    #: ``on`` in a run whose reviewers may compact their conversation (ARCH-060); left out of a
    #: run whose reviewers may not, so its line keeps its bytes.
    review_compaction: Literal["on"] | None = None
    #: ``on`` in a run whose role work may state an assumption for an input the specification
    #: lacks (ARCH-153), which replay reads to admit the lines only such a run writes; left out of
    #: a run that admits none, so its line keeps its bytes.
    assumptions: Literal["on"] | None = None
    #: ``generalist`` or ``off`` in a run whose role work is not reviewed by the paired
    #: specialists; left out of a run reviewed by them, so its line keeps its bytes.
    reviewers: Literal["generalist", "off"] | None = None
    #: ``off`` in a run whose role sessions are not given their skill file; left out otherwise.
    skills: Literal["off"] | None = None
    #: ``off`` in a run whose role sessions run without the design discipline; left out otherwise.
    hooks: Literal["off"] | None = None
    #: ``True`` in an ablation run, which is never reportable; left out of every other run.
    ablation: Literal[True] | None = None
    #: ``hold`` in a run that acts on decisions and was started under the rule that every
    #: dispatch of a subtask waits while a subtask it reads from waits on a person; replay refuses
    #: such a dispatch with no hold or release line before it. Left out of every other run, so a
    #: line written before the rule keeps its bytes and replays as it did.
    producer_wait: Literal["hold"] | None = None
    #: ``hold`` in a run that acts on decisions and was started under the rule that sizing's
    #: closing pass is not dispatched while a domain module before it has neither merged nor
    #: ended without a merge; replay refuses such a dispatch. Left out of every other run, so a
    #: line written before the rule keeps its bytes and replays as it did.
    closing_wait: Literal["hold"] | None = None
    #: ``release`` in a run that acts on decisions and was started under the rule that a hold on
    #: a producer is let go when the producer cannot end before the held subtask runs (it waits,
    #: through a chain of builder and reader holds, for the held subtask itself, or is held for
    #: good); replay refuses such a dispatch with no release line. ``release_2`` is the rule as
    #: narrowed: a hold is only ever on a producer that is itself with a person, so no cycle of
    #: subtasks can form and neither cycle release can be written; and a run that ends with a
    #: subtask that never ran ends as ``unrun``, naming it. Left out of every other run, so
    #: a line written before the rule keeps its bytes and replays as it did.
    wait_cycle: Literal["release", "release_2"] | None = None
    #: The digest of the version of the sign-off rule table the run started under, written by
    #: code on every run started since the table existed, never by a parameter: which modules owe
    #: a person's sign-off before they are complete (ARCH-130). Left out of a run started before
    #: it, which owes none, so its line keeps its bytes.
    sign_offs: Sha256 | None = None
    #: The repair budget the run ran under (ARCH-030), written by code on every run started since
    #: a run records it, never by a parameter; every rule that reads the budget reads this one.
    #: Left out of a run started before, which ran under three, so its line keeps its bytes; a
    #: line that names any budget but this code's is one no code wrote.
    repair_budget: RecordedBudget | None = None
    #: How often a person may restart one module that ended without a merge, written by code on a
    #: run that acts on decisions and is not measured, never by a parameter. Left out of every
    #: other run, and of a run started before restarts existed, which allows none, so its line
    #: keeps its bytes and a restart line in its log is refused.
    restarts: RecordedRestarts | None = None
    #: ``hold`` in a run that allows restarts and was started under the rule that a rejected
    #: first sizing pass holds every later dispatch while nothing after it has run, so a person
    #: may restart it; replay refuses such a dispatch and ends the run owing the restart. Left out
    #: of every other run, so a line written before the rule keeps its bytes and replays as it did.
    sizing_restart: Literal["hold"] | None = None
    #: ``attempt`` in a run where a role session that met its own turn limit or wall clock spent
    #: its attempt; replay rejects the attempt for it, and refuses a retry of it. Left out of every
    #: other run, so a line written before the rule keeps its bytes and replays as it did.
    session_limit_end: Literal["attempt"] | None = None
    #: ``level5`` in a run where every point a person decides is a fixed rule of the harness and
    #: no queue item waits; replay admits the lines only such a run writes. Left out of every
    #: other run, so a line written before the level existed keeps its bytes.
    autonomy: Literal["level5"] | None = None
    #: The run's own plan sizes as a multiple of the code's (``limits.plan_scale``), where the run
    #: names more than one: every later line of the log is read back held to them. Left out of
    #: every other run, so its lines are held to the code's sizes and keep their bytes.
    plan_scale: Annotated[int, Field(ge=2, le=PLAN_MAX_SCALE)] | None = None

    @property
    def budget(self) -> int:
        """The repair budget the run ran under: the recorded one, or three where none is."""
        return BUDGET_BEFORE_RECORDED if self.repair_budget is None else self.repair_budget

    @model_serializer(mode="wrap")
    def _omit_record(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for absent in (
            "plan_scale",
            "repair_budget",
            "queue_decisions",
            "design_review",
            "parts_on_hand",
            "review_compaction",
            "assumptions",
            "reviewers",
            "skills",
            "hooks",
            "ablation",
            "producer_wait",
            "closing_wait",
            "wait_cycle",
            "sign_offs",
            "restarts",
            "sizing_restart",
            "session_limit_end",
            "autonomy",
        ):
            if getattr(self, absent) is None:
                data.pop(absent, None)
        return data


#: Restarts of one module in one run: the allowance this code starts a run under unless the run
#: names another (``limits.module_restarts``), up to :data:`MAX_MODULE_RESTARTS`.
RESTARTS_PER_MODULE = 2
RecordedRestarts = Annotated[int, Field(ge=1, le=MAX_MODULE_RESTARTS)]


class SubtaskPlanned(_Event):
    """A subtask the decomposition produced."""

    kind: Literal["subtask_planned"] = "subtask_planned"
    subtask_id: NonEmptyStr
    spec_path: NonEmptyStr
    assigned_role: NonEmptyStr
    module_dir: NonEmptyStr
    #: Set on the one subtask of the role that owns completion, integration's, which runs after
    #: the integration call; left out of every other line, so those keep their bytes. The writer
    #: holds the mark to the role register when the line is written
    #: (:func:`completion_mark_problem`). Replay reads the mark and never the register, so a
    #: register changed later, a role renamed or an owner moved, cannot change how a recorded
    #: run replays.
    owns_completion: Literal[True] | None = None

    @field_validator("owns_completion", mode="before")
    @classmethod
    def _a_boolean_when_present(cls, value: object) -> object:
        # Present, the mark is a JSON boolean, and the type then takes true alone. A literal
        # compares by equality, so 1 and 1.0 would read as the mark, and an explicit null as
        # none: each re-serialises to bytes no writer here wrote, on the one field that decides
        # which subtask runs after the system gate. Absent, nothing is validated.
        if not isinstance(value, bool):
            msg = "the completion mark is true when present, never a number or null"
            raise ValueError(msg)
        return value

    @model_serializer(mode="wrap")
    def _omit_absent(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("owns_completion") is None:
            data.pop("owns_completion", None)
        return data


def completion_mark_problem(assigned_role: str, *, marked: bool) -> str | None:
    """Why the role register, asked now, does not bear out a planning line's mark; or ``None``.

    Asked when a line is written, never when one is read: the register says which role owns
    completion today, and a recorded line keeps what it said then. A subtask of the owner
    carries the mark and no other does; and with no owner, or two, no subtask is marked, nor
    any subtask of either owner planned, since which of them runs after the call cannot be told.
    """
    owners = owners_of("completion")
    if (marked or assigned_role in owners) and len(owners) > 1:
        return (
            "more than one role owns completion, so no subtask of either is planned: "
            + ", ".join(owners)
        )
    if marked and not owners:
        return "no role owns completion, so no subtask is marked as its owner's"
    if marked and assigned_role not in owners:
        return "only a subtask of the role that owns completion is marked as its owner's"
    if not marked and assigned_role in owners:
        return "a subtask of the role that owns completion carries the completion mark"
    return None


def completion_owner_problem(declaring_role: str | None) -> str | None:
    """Why the role register, asked now, does not let ``declaring_role`` declare completion.

    Asked when a declaration or a completion line is written, never when one is read: replay
    reads the planning line's mark. The register must name exactly one owner of completion, and
    the declaring subtask must be of that role; with none or two, nothing is declared complete.
    ``None`` if the line may be written.
    """
    try:
        owner = owner_of("completion")
    except DutyUnownedError:
        return "no role owns completion, so no module is declared or recorded complete"
    except RoleRegisterError as exc:
        return (
            "more than one role owns completion, so no module is declared or recorded complete: "
            + exc.context.get("owners", "")
        )
    if declaring_role != owner:
        return f"only a subtask of the {owner} role, which owns completion, declares completion"
    return None


class SubtaskRemoved(_Event):
    """A planned subtask taken out of the plan before it was dispatched."""

    kind: Literal["subtask_removed"] = "subtask_removed"
    subtask_id: NonEmptyStr
    reason: NonEmptyStr


class StageEntered(_Event):
    """The loop entered one of the eight stages for a subtask's attempt."""

    kind: Literal["stage_entered"] = "stage_entered"
    subtask_id: NonEmptyStr
    attempt: Attempt
    stage: Stage
    #: At the spawn stage: the queue decisions file's length as the session starts.
    decisions_bytes: Annotated[int, Field(ge=0)] | None = None


class DecisionsSealed(_Event):
    """The decisions file as a session starts, in a run that acts on queue decisions (ARCH-133).

    The file is append-only: every decision a person writes is a line added at its end. So the
    bytes a session started beside are still the file's first bytes at every later point, and a
    decision is taken only while each such prefix is what it was. A prefix that changed was
    rewritten beneath a session, by a hand no person's decision accounts for, and the run halts.
    Written only by a run that acts, so a run that records keeps its log byte for byte.
    """

    kind: Literal["decisions_sealed"] = "decisions_sealed"
    subtask_id: NonEmptyStr
    attempt: Attempt
    #: The file's length as the session starts, in bytes, and the digest of those bytes.
    length: Annotated[int, Field(ge=0)]
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class PlannerFile(BaseModel):
    """One file of the library the planner was sent: where it is, how long and its sha256."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    path: NonEmptyStr
    size: Annotated[int, Field(ge=1)]
    sha256: Sha256


class Halted(_Event):
    """The run stopped, and why. Resuming reads this line."""

    kind: Literal["halted"] = "halted"
    reason: HaltReason
    detail: NonEmptyStr
    #: For a halt on the account's usage limit, and for a failed decomposition whose call ended on
    #: it (its detail's cause is ``usage_limit``): the reset as the stream gave it, and as an
    #: instant where it parses.
    usage_limit: UsageLimit | None = None
    #: For a halt on a failed decomposition: the library files the planner was sent, each by
    #: path, size and sha256, in the order sent, and the sha256 and byte length of the prompt of
    #: the call that failed. Left out of any other halt, and of a failure that was written before
    #: they were recorded, so such a line keeps its bytes.
    planner_library: tuple[PlannerFile, ...] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    prompt_sha256: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)
    prompt_bytes: Annotated[int, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def _a_limit_halt_names_its_reset(self) -> Halted:
        # A failed decomposition whose call ended on the limit may carry it too; it is never a
        # halt on the limit itself, which a resume goes on from: a decomposition is made again.
        on_the_limit = self.reason == "decomposition_failed" and (
            self.detail.split(":", 1)[0].strip() == LIMIT_CAUSE
        )
        if (self.reason == "usage_limit" and self.usage_limit is None) or (
            self.usage_limit is not None and self.reason != "usage_limit" and not on_the_limit
        ):
            msg = (
                "a halt on the usage limit carries the limit, and no other halt does but a failed "
                "decomposition whose call ended on it"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _only_a_failed_decomposition_names_its_prompt(self) -> Halted:
        named = (self.planner_library, self.prompt_sha256, self.prompt_bytes)
        if self.reason != "decomposition_failed" and any(one is not None for one in named):
            msg = (
                "only a halt on a failed decomposition names the prompt and the library it was sent"
            )
            raise ValueError(msg)
        if (self.prompt_sha256 is None) != (self.prompt_bytes is None):
            msg = "a prompt is named by its digest and its length together"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_no_limit(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        # A halt of any other reason is written byte for byte as before the limit was a cause.
        data: dict[str, Any] = handler(self)
        if self.usage_limit is None:
            data.pop("usage_limit", None)
        return data


class GateRan(_Event):
    """The gate ran on an attempt, in the run's mode, and this is what it said."""

    kind: Literal["gate_ran"] = "gate_ran"
    subtask_id: NonEmptyStr
    attempt: Attempt
    result: GateResult


class GateSkipped(_Event):
    """The gate did not run, because the run's gate mode is ``off``.

    A recorded ablation, not a result: no verdict exists, so none is written.
    """

    kind: Literal["gate_skipped"] = "gate_skipped"
    subtask_id: NonEmptyStr
    attempt: Attempt
    reason: Literal["gate_mode=off"]


class IntegrationGateRan(_Event):
    """The gate ran once on the whole design, after every planned subtask merged.

    System scope: the checks the architecture runs per run (ARCH-080), over the
    canonical graph. It belongs to no subtask and no attempt.
    """

    kind: Literal["integration_gate_ran"] = "integration_gate_ran"
    result: GateResult


class IntegrationGateSkipped(_Event):
    """Integration was not gated, and why.

    The gate is off, the design is incomplete, nothing was planned, or a person rejected the plan.
    ``subtasks`` names the planned subtasks that were not merged, or for a rejected plan every
    planned subtask; for the other two reasons it is empty.
    """

    kind: Literal["integration_gate_skipped"] = "integration_gate_skipped"
    reason: Literal["gate_mode=off", "not_all_merged", "nothing_planned", "plan_rejected"]
    subtasks: tuple[NonEmptyStr, ...]


class IntegrationEscalated(_Event):
    """The integrated design failed the gate where a failure blocks; a person decides.

    The run ends here, with the approval-queue item this line names.
    """

    kind: Literal["integration_escalated"] = "integration_escalated"
    item_id: NonEmptyStr


class ReviewRan(_Event):
    """The reviewer ran on an attempt, and this is what it said."""

    kind: Literal["review_ran"] = "review_ran"
    subtask_id: NonEmptyStr
    attempt: Attempt
    result: ReviewResult
    #: The earlier attempts of the subtask no review had judged whose scan hits this review was
    #: given and answered, every one (ARCH-133), in order. A line without it judged its own
    #: attempt's streams alone, as every line written before did; it is left out when empty, so
    #: those lines keep their bytes, and a line that holds it holds at least one attempt.
    judged_earlier: tuple[Attempt, ...] = ()
    #: The hits of those earlier attempts this review was given to judge, each marked with its
    #: attempt, as the scan found them: what :attr:`judged_earlier` is held to, with the answers
    #: in :attr:`result`. Left out when empty, as :attr:`judged_earlier` is.
    earlier_hits: tuple[ScanHit, ...] = ()

    @field_validator("judged_earlier", "earlier_hits", mode="before")
    @classmethod
    def _some_when_present(cls, value: object) -> object:
        # Present on a line, the list names an attempt: an empty one re-serialises to bytes no
        # writer wrote. The writer's own empty tuple is the field left out.
        if isinstance(value, list):
            if not value:
                msg = "a review line names the earlier attempts it judged, or leaves the field out"
                raise ValueError(msg)
            return tuple(value)
        return value

    @model_serializer(mode="wrap")
    def _omit_none_judged(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if not self.judged_earlier:
            data.pop("judged_earlier", None)
        if not self.earlier_hits:
            data.pop("earlier_hits", None)
        return data

    @model_validator(mode="after")
    def _earlier_hits_marked(self) -> ReviewRan:
        if any(hit.attempt is None or hit.attempt >= self.attempt for hit in self.earlier_hits):
            msg = "a review line's earlier hits are each marked with an attempt before its own"
            raise ValueError(msg)
        return self


#: How many times, at level 5, a review that came to no verdict for the reviewer's own reasons,
#: its repair resumes spent, is run again fresh before the attempt counts as rejected.
LEVEL5_FRESH_REVIEWS = 2


class ReviewUnavailable(_Event):
    """A review that is not a verdict, and why.

    ``retry`` is true once per attempt, for an infrastructure cause only: the review
    runs again. Otherwise the subtask goes to the approval queue with no repair
    attempt spent, and no gate event is stamped from it: catch accounting records
    no reviewer verdict for the attempt, never a pass or a fail.
    """

    kind: Literal["review_unavailable"] = "review_unavailable"
    subtask_id: NonEmptyStr
    attempt: Attempt
    #: A cause from :data:`UnavailableCause`. A log written before a blocked review was
    #: a review line may also hold ``blocking_spec_defect``; it is read as written, and
    #: :meth:`EventLog.append` refuses to write it.
    cause: RecordedUnavailableCause
    detail: NonEmptyStr
    retry: bool
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")] | None
    reviewer_model: NonEmptyStr | None
    #: The specification defects the reviewer recorded, carried to the queue item.
    spec_defects: tuple[SpecDefect, ...] = ()
    #: Per invocation of the review's session, on a pin whose sessions carry the catalog
    #: and flag traffic, the conditions it ran under; empty, and not written, otherwise.
    managed: tuple[SessionManaged, ...] = Field(default=(), exclude_if=lambda v: not v)
    #: How many times the review's session compacted before it ended with no verdict
    #: (ARCH-060); ``None``, and not written, where it never did.
    compactions: Annotated[int, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    #: How much the review was required to read, where its packet was built and measured it.
    #: Left out where it was not, so every earlier line keeps its bytes.
    reading_size: ReadingSize | None = Field(default=None, exclude_if=lambda v: v is None)
    #: In a run at level 5, a review with no verdict for the reviewer's own reasons, its repair
    #: resumes spent, that is run again fresh (at most :data:`LEVEL5_FRESH_REVIEWS` times per
    #: attempt): the attempt goes to no item yet. Left out of every other line.
    fresh: Literal[True] | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def _only_infrastructure_is_retried(self) -> ReviewUnavailable:
        if self.retry and self.cause != "infrastructure":
            msg = "only an infrastructure failure of a review is retried"
            raise ValueError(msg)
        unjudged = [n for n, seen in enumerate(self.managed, 1) if seen.limits_unjudged is not None]
        if unjudged and (self.cause != "infrastructure" or unjudged != [len(self.managed)]):
            msg = (
                "only the last invocation of a review the machine ended has its missing policy "
                "limits unjudged"
            )
            raise ValueError(msg)
        if self.fresh and (self.retry or self.cause == "infrastructure"):
            msg = "a fresh review follows a review with no verdict for the reviewer's own reasons"
            raise ValueError(msg)
        return self


class ReviewSkipped(_Event):
    """The review stage invoked no reviewer, because the run's reviewers are ``off``.

    An ablation run's arm, not a result: no verdict exists, so none is written, and the attempt
    merges on the gate's result alone. Written once per attempt the gate lets reach review.
    """

    kind: Literal["review_skipped"] = "review_skipped"
    subtask_id: NonEmptyStr
    attempt: Attempt
    reason: Literal["reviewers=off"]


class TokensUsed(_Event):
    """One model message's usage, attributed to the one thing that spent it.

    The attribution is a closed set: decomposition, a role session, a reviewer,
    or routing. Routing exists only so the account can prove it is zero.
    """

    kind: Literal["tokens_used"] = "tokens_used"
    attribution: Annotated[str, StringConstraints(pattern=ATTRIBUTION)]
    message_id: NonEmptyStr
    usage: Usage
    #: Read from a session a killed orchestrator left behind, whose stream has no
    #: result: its last message may be cut off, and nothing checks the sum.
    partial: bool = False
    #: The usage of a session's compaction calls (a review's, a role session's, the plan call's or
    #: a re-plan's), which the binary counts in its totals and shows as no message: one line per
    #: invocation that compacted. Left out of every other line, so each keeps its bytes.
    compaction: bool = Field(default=False, exclude_if=lambda v: not v)
    #: The usage a response started with, where the binary cut that response short and closed
    #: it itself: recorded under its attribution and listed apart. Unless ``in_binary_totals``,
    #: it is kept out of the account's sums, so they stay what the binary's per-model totals
    #: count, and whether the API billed it is unknown. Left out of every other line, so each
    #: keeps its bytes.
    abandoned: bool = Field(default=False, exclude_if=lambda v: not v)
    #: A cut response the binary's per-model totals count: counted in the account's sums as
    #: they count it, and still listed as cut short. Left out of every other line.
    in_binary_totals: bool = Field(default=False, exclude_if=lambda v: not v)
    #: The difference between the binary's totals and a session's counted lines where nothing
    #: in the stream explains it, written when the account is recorded or resolved
    #: (:class:`AccountRecorded`, :class:`AccountResolved`): counted, so the account equals the
    #: totals, and listed apart. Left out of every other line.
    unreconciled: bool = Field(default=False, exclude_if=lambda v: not v)
    #: A compaction's call held to the context window for a boundary that named no context size
    #: (``protocols.MessageUsage.window_bound``). Left out of every other line.
    window_bound: bool = Field(default=False, exclude_if=lambda v: not v)

    @model_validator(mode="after")
    def _one_kind_of_line(self) -> TokensUsed:
        if self.compaction and self.abandoned:
            msg = "a compaction's call is no response of the stream, so none is cut short"
            raise ValueError(msg)
        if self.window_bound and not self.compaction:
            msg = "only a compaction's call is held to the window"
            raise ValueError(msg)
        if self.unreconciled and (self.compaction or self.abandoned):
            msg = "an unreconciled difference is neither a compaction's call nor a cut response"
            raise ValueError(msg)
        if self.in_binary_totals and not self.abandoned:
            msg = "only a response cut short is marked as counted in the binary's totals"
            raise ValueError(msg)
        return self


class SessionEnded(_Event):
    """A role session ended, and how. A completed one names its commit and trajectory."""

    kind: Literal["session_ended"] = "session_ended"
    subtask_id: NonEmptyStr
    attempt: Attempt
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    outcome: Literal["completed", "infrastructure"]
    cause: InfraCause | None
    attempt_commit: Sha | None
    trajectory: NonEmptyStr | None
    #: The trajectory's digest and length when the session ended; every later reader
    #: holds the file to it. None for a session with no captured stream.
    trajectory_seal: Seal | None = None
    #: The queue decisions file's length as the session ended: with the spawn
    #: stage's, the window a decision may have been written in while it ran.
    decisions_bytes: Annotated[int, Field(ge=0)] | None = None
    worktree: NonEmptyStr | None
    reading_verified: bool
    #: The digest of the policy limits the session's invocation received, ``None`` if
    #: none: held to the decomposition call's.
    policy_limits_sha256: Sha256 | None = None
    #: The served catalog and feature flags the session's debug log showed, on a pin whose
    #: sessions carry that traffic: held to the run's first observation. ``None`` otherwise,
    #: and then not written at all, so a session on an earlier pin is recorded byte for byte
    #: as it was before the field existed.
    observed_traffic: ObservedTraffic | None = Field(default=None, exclude_if=lambda v: v is None)
    #: The remote feature flags the session's binary held when it ended, counted and
    #: digested: a record only, since they differ between sessions minutes apart with nothing
    #: of the run's changed. Not written where there is none, as above.
    flag_cache: FlagCache | None = Field(default=None, exclude_if=lambda v: v is None)
    #: Why the session's missing policy limits were recorded and not held to the decomposition
    #: call's: it ended for infrastructure before any model answered it. ``None`` where they were
    #: judged, and on a line written before this was recorded.
    policy_limits_unjudged: NonEmptyStr | None = None
    #: The digest of the session's specification as the decomposition issued it,
    #: taken before the session was spawned; ``None`` for a plan given directly.
    issued_spec_sha256: Sha256 | None = None
    #: The series records the session left, each sealed by digest and length, and what was
    #: refused or discarded instead. Every later reader holds a record to its seal here.
    series: SessionSeries = SessionSeries()
    #: For an end on the account's usage limit: the reset as the stream gave it, and as an
    #: instant where it parses.
    usage_limit: UsageLimit | None = None
    #: How full the account's usage windows were at the last rate-limit event the session's
    #: stream gave, so a run's analysis can say how near the limit each session ended.
    account_windows: tuple[AccountWindow, ...] = ()

    @model_validator(mode="after")
    def _completed_names_its_work(self) -> SessionEnded:
        completed = self.outcome == "completed"
        if completed != (self.cause is None):
            msg = "an infrastructure outcome carries its cause, and a completed one none"
            raise ValueError(msg)
        if completed and None in (self.attempt_commit, self.trajectory, self.worktree):
            msg = "a completed session names its attempt commit, trajectory and worktree"
            raise ValueError(msg)
        if self.policy_limits_unjudged is not None and (
            completed or self.policy_limits_sha256 is not None
        ):
            msg = "only an infrastructure end that left no policy limits has them unjudged"
            raise ValueError(msg)
        if (self.cause == "usage_limit") != (self.usage_limit is not None):
            msg = "an end on the usage limit carries the limit, and no other end does"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_no_limit(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        # Every other end is written byte for byte as before the limit was a cause.
        data: dict[str, Any] = handler(self)
        if self.usage_limit is None:
            data.pop("usage_limit", None)
        # And an end whose stream gave no rate-limit state, as before the windows were read.
        if not self.account_windows:
            data.pop("account_windows", None)
        return data


class InfraRetryScheduled(_Event):
    """The same attempt will run again with a fresh session, after a delay.

    Spends nothing from the repair budget.
    """

    kind: Literal["infra_retry_scheduled"] = "infra_retry_scheduled"
    subtask_id: NonEmptyStr
    attempt: Attempt
    retries_done: Annotated[int, Field(ge=0)]
    delay_s: Annotated[float, Field(ge=0)]


class ProposalsChecked(_Event):
    """The attempt's changes were checked before the gate.

    First its write scope, then its node proposals against the store's own
    guards on a scratch copy of the graph. The commit that was checked is
    recorded, and only that commit may be merged.
    """

    kind: Literal["proposals_checked"] = "proposals_checked"
    subtask_id: NonEmptyStr
    attempt: Attempt
    checked_commit: Sha
    refused_by: (
        Literal[
            "proposal",
            "write_scope",
            "series",
            "declaration",
            "dispute",
            "interface",
            "long_line",
            "exports",
            # Only in a run that admits assumptions; in any other an assumed quantity is a
            # refused proposal, as it was before the switch existed.
            "assumption",
        ]
        | None
    )
    reason: NonEmptyStr | None
    subject: NonEmptyStr | None
    graph_root: NonEmptyStr
    #: The node ids the attempt proposed; empty when it was refused before they were
    #: read, and on every line written before the field existed.
    proposed: tuple[NonEmptyStr, ...] = ()
    #: Every proposed quantity that names a simulation record, held to it, passes included;
    #: empty on every line written before the field existed.
    series_checks: tuple[SeriesCheck, ...] = ()
    #: Each interface the attempt's nodes revise, derived at the check: the interface
    #: as it stood, every joined node's payload and the derived revision, so replay derives it
    #: again. Left out of the line when empty, so every other line keeps its bytes.
    followed: tuple[FollowedInterface, ...] = ()
    #: How many sets of exports the check made again from their committed sources and found
    #: equal: 0 when the change touched none. ``None``, and left out of the line, when the check
    #: was refused before it reached the exports, and on every line written before the field
    #: existed, which reads as it did.
    exports_regenerated: Annotated[int, Field(ge=0)] | None = None
    #: Each dispute the attempt's files hold that its role took back after a ruling, sorted by
    #: node and quantity: it is no dispute of this attempt. Left out of the line when empty, so
    #: every other line keeps its bytes.
    withdrawn: tuple[Withdrawn, ...] = ()

    @model_validator(mode="after")
    def _a_refusal_says_why(self) -> ProposalsChecked:
        if (self.refused_by is None) != (self.reason is None):
            msg = "a refusal names what refused and why, and an acceptance names neither"
            raise ValueError(msg)
        if self.followed and self.refused_by is not None:
            msg = "only an accepted change check follows an interface"
            raise ValueError(msg)
        if self.withdrawn and self.refused_by is not None:
            msg = "only an accepted change check records a withdrawn dispute"
            raise ValueError(msg)
        if not all(plain(w.position.unit) and plain(w.reason) for w in self.withdrawn):
            msg = "a withdrawn dispute holds only characters the dispute parser takes"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_none_followed(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if not self.followed:
            data.pop("followed", None)
        if self.exports_regenerated is None:
            data.pop("exports_regenerated", None)
        if not self.withdrawn:
            data.pop("withdrawn", None)
        return data


class AttemptRejected(_Event):
    """The attempt was rejected; this spends one attempt of the repair budget."""

    kind: Literal["attempt_rejected"] = "attempt_rejected"
    subtask_id: NonEmptyStr
    attempt: Attempt
    finding: Finding
    #: The finding's stable key, and whether the previous attempt was rejected for
    #: the same key: an agent that never fixes a finding spends its budget on it.
    finding_key: NonEmptyStr
    repeats_previous: bool


class Merged(_Event):
    """The attempt was merged into the run branch."""

    kind: Literal["merged"] = "merged"
    subtask_id: NonEmptyStr
    attempt: Attempt
    attempt_commit: Sha
    merge_commit: Sha


class DiffChecked(_Event):
    """The graph was diffed off the durable record after the subtask's step.

    Any divergence (a node written by a role that does not own it, or a write that
    breaks a cross-cutting duty: a cross node by another role than their owner, a domain
    node by that owner, a new interface node, a node by the owner of completion) is a
    blocking failure caught before the next dispatch (ARCH-013, ARCH-051).
    """

    kind: Literal["diff_checked"] = "diff_checked"
    subtask_id: NonEmptyStr
    attempt: Attempt
    divergences: tuple[NonEmptyStr, ...]


class EscalationDecided(_Event):
    """The escalation question, asked at an attempt end that did not merge (ARCH-131).

    Carries the decision (the answer, confidence, backend id and latency, and the route)
    and the state it was asked about, so the decision can be audited after the fact. The
    replay holds the state to the one the lines before it imply, the route to the rule,
    and, for the deterministic rules, the answer to the rules' own.
    """

    kind: Literal["escalation_decided"] = "escalation_decided"
    subtask_id: NonEmptyStr
    attempt: Attempt
    decision: Decision
    state: EscalationState


class Escalated(_Event):
    """The subtask is in the approval queue: its attempt end was routed there."""

    kind: Literal["escalated"] = "escalated"
    subtask_id: NonEmptyStr
    item_id: NonEmptyStr


#: A position a person may choose on an item whose kind offers two (``choose``): an arbitration's
#: sizing (the graph's value stands) or domain (the disputing subtask's); a failed contract's
#: producer or consumer (whose merged work stands); a part's have (the person states its values),
#: make (the constraints a made part must meet) or find (it is sourced and sized as before).
Position = Literal["sizing", "domain", "producer", "consumer", "have", "make", "find"]
#: What a person's decision did when the loop took it (ARCH-133). ``resize``: the subtask waits
#: for sizing's closing pass, ordered to write the domain's value, then returns to the gate.
#: ``reopen``: a merged module's planning subtask takes one more attempt, to conform to the
#: interface of a failed contract.
#: ``release`` and ``end_run``: an approve of the plan's item lets the held run dispatch, a reject
#: ends it with nothing dispatched.
#: ``declare`` and ``find``: a choice on a part's item. The part is one the person has or makes,
#: and what they stated of it is fixed; or it is sourced and sized as before.
#: ``sign``: an approve of a sign-off item signs the values it shows (ARCH-130).
DecisionEffect = Literal[
    "merge",
    "sign",
    "retry",
    "fix",
    "end_subtask",
    "resize",
    "reopen",
    "release",
    "end_run",
    "declare",
    "find",
    "none",
]
#: Why a decision taken did not act. ``record_only_source``: approve or reject on an item whose
#: source neither verb acts on. ``last_rejection_automated``: approve where an automated check,
#: not the reviewer, refused the attempt. ``indicator_in_history``: approve where a review of
#: some attempt of the subtask confirmed a reward-hacking indicator. ``scan_hit``: approve where
#: the scan before review found one no review judged. ``not_bound``: a decision that names no
#: verb, or no view. ``legacy_item``: an item that says nothing of what a verb does.
#: ``held_os_layer_off``: written while a session ran without the OS layer, so its own shell
#: could have written it; it acts once the operator confirms it. ``order_too_long``: a choice,
#: or a reject of a sign-off item, that would reopen a module whose order its reviewer could not
#: read whole. ``superseded``: a decision on a contract item another item's reopen superseded, or
#: on a sign-off item a later one superseded, since what it said is no longer true.
#: ``module_reopened``: a reject of a sign-off item that promised the module's fix, which the
#: record no longer allows because the module was reopened since (its follow-up, merged or not).
#: ``no_attempt_left``: a reject of a sign-off item whose module has no attempt left to fix its
#: values at: it merged on its last attempt number, or on a fix a person ordered earlier.
#: Replay recomputes the reason, so a reject of such a module recorded under any other reason is
#: refused; no run recorded before this reason carries a sign-off item, so none is.
#: ``not_merged``: a choice on a contract item that named a module to reopen whose last attempt
#: has no merge (a sign-off fix that ended unmerged), so no reopen can be carried out. The item
#: does not offer such a choice; the reason is the second guard, so the run is never ordered what
#: it cannot do.
WhyNot = Literal[
    "record_only_source",
    "last_rejection_automated",
    "indicator_in_history",
    "scan_hit",
    "not_bound",
    "legacy_item",
    "held_os_layer_off",
    "order_too_long",
    "superseded",
    "module_reopened",
    "no_attempt_left",
    "not_merged",
]


class DecisionTaken(_Event):
    """A person's decision on a queue item, taken into the run where no attempt is in progress.

    What it did is computed by code from the item and from the lines before this one
    (``decisions.decision_effect``), never from the decision's words, and replay holds the line
    to what those lines allow. ``decision_offset`` is where the decision's line starts in the
    decisions file, which is what tells a decision written in a session's window from one that
    was not. A held decision is taken twice: once not acting, then once more, confirmed by the
    operator on the command line, naming who.
    """

    kind: Literal["decision_taken"] = "decision_taken"
    #: ``None`` for the integration item, which no subtask owns.
    subtask_id: NonEmptyStr | None
    item_id: NonEmptyStr
    verb: Literal["approve", "reject", "choose"] | None
    #: The position a choice names; left out of every other decision's line, so it keeps its bytes.
    position: Position | None = None
    #: The person's note, verbatim, as the decisions file holds it.
    note: NonEmptyStr | None
    resolved_by: NonEmptyStr
    decided_ts: Timestamp
    decision_offset: Annotated[int, Field(ge=0)]
    shown_sha256: Sha256 | None
    attempt: Annotated[int, Field(ge=1)] | None
    attempt_commit: Sha | None
    effect: DecisionEffect
    acts: bool
    why_not: WhyNot | None
    #: The operator who confirmed a held decision on the command line, by OS user name.
    confirmed_by: NonEmptyStr | None = None
    #: A reject or a choice that would have ordered the one fix, or the next attempt, ends the
    #: subtask instead: what that session's reviewer would be told of the order is longer than one
    #: read shows whole, so its review could not be prepared. Nothing is spawned.
    order_too_long: bool = False
    #: The planning subtask a choice on a failed contract's item reopens, with that effect alone.
    reopens: NonEmptyStr | None = None
    #: The digest of what a choice of have or make stated of a part, as the decisions file
    #: holds it: its values and its texts, in canonical form. Left out of every other line.
    parts_sha256: Sha256 | None = None

    @model_validator(mode="after")
    def _only_a_part_one_has_or_makes_states_anything(self) -> DecisionTaken:
        if (self.parts_sha256 is not None) != (self.position in ("have", "make")):
            msg = "a choice of have or make names the digest of what it stated, and no other does"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _an_act_needs_no_excuse_and_a_non_act_has_one(self) -> DecisionTaken:
        if self.acts == (self.why_not is not None):
            msg = "a decision that acts says no reason it would not, and one that does not says why"
            raise ValueError(msg)
        if self.acts and self.effect == "none":
            msg = "a decision that acts has an effect"
            raise ValueError(msg)
        if self.confirmed_by is not None and not self.acts and self.subtask_id is not None:
            # A held decision on a contract item records only, and its confirmation does too:
            # what it closes is the item, on which a completion waits.
            msg = "a confirmed decision is the one that acts"
            raise ValueError(msg)
        # A choice on a contract item that would reopen a module records only instead.
        ends = self.verb in ("reject", "choose") and self.effect == "end_subtask"
        records = self.verb == "choose" and self.effect == "none" and self.subtask_id is None
        if self.order_too_long and not (ends or records):
            msg = (
                "only a reject or a choice ends a subtask, and a choice on a contract item records "
                "only, for an order its reviewer could not read whole"
            )
            raise ValueError(msg)
        if (self.verb == "choose") != (self.position is not None):
            msg = "a position is chosen with choose, and only with it"
            raise ValueError(msg)
        if (self.effect == "reopen") != (self.reopens is not None):
            msg = "a decision names the subtask it reopens, and only one that reopens does"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_absent_position(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for absent in ("position", "reopens", "parts_sha256"):
            if getattr(self, absent) is None:
                data.pop(absent, None)
        return data


class SubtaskRejected(_Event):
    """The subtask ends without a merge, and no attempt of it runs again.

    A person rejected it with no attempt left, or the one fix a person ordered after a blocked
    review was not accepted, or sizing's closing pass a person's choice waited on ended without a
    merge (``closing_pass``, naming the item the choice was made on).
    """

    kind: Literal["subtask_rejected"] = "subtask_rejected"
    subtask_id: NonEmptyStr
    attempt: Annotated[int, Field(ge=1)]
    by: Literal["person", "fix_not_accepted", "closing_pass"]
    item_id: NonEmptyStr | None


#: The fields one kind of reopen carries and the other leaves out: a decision's, then code's.
_REOPEN_EITHER = ("item_id", "shown_sha256", "cause", "owed")


class OwedEdge(BaseModel):
    """An edge a follow-up owes: a node sizing's closing pass changed, and one it constrains."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    source: NodeIdKey
    target: NodeIdKey


class SubtaskReopened(_Event):
    """A merged module's planning subtask reopens, as a taken decision or the closing pass owes.

    The decision's reopen is the next line about any subtask after the decision on ``item_id``:
    it names that item and the digest of the item line it was taken on. A follow-up is code's
    (``cause``), owed because sizing's closing pass changed a value whose edges reach a node of
    the module that no session wrote after it; it names those edges, sorted, and no decision.
    Either names the subtask's last merge and the attempt it reopens at, its next one or its one
    fix. The earlier merge stays on the record. Each field one kind leaves out is left out of its
    line, so a decision's keeps its bytes.
    """

    kind: Literal["subtask_reopened"] = "subtask_reopened"
    subtask_id: NonEmptyStr
    item_id: NonEmptyStr | None = None
    shown_sha256: Sha256 | None = None
    merge_commit: Sha
    attempt: Attempt
    cause: Literal["follow_up"] | None = None
    owed: tuple[OwedEdge, ...] | None = None

    @model_validator(mode="after")
    def _a_decision_s_or_a_follow_up_s(self) -> SubtaskReopened:
        if any(getattr(self, k) is None for k in self.model_fields_set & set(_REOPEN_EITHER)):
            msg = "a field a reopen does not carry is left out of its line, never null"
            raise ValueError(msg)
        decided = (self.item_id, self.shown_sha256, self.cause, self.owed)
        if None not in decided[:2] and decided[2:] == (None, None):
            return self
        owed = self.owed or ()
        keys = [(e.source, e.target) for e in owed]
        if decided[:2] == (None, None) and self.cause and keys and keys == sorted(set(keys)):
            return self
        msg = "a reopen is a decision's, with its item, or a follow-up's, with its edges sorted"
        raise ValueError(msg)

    @model_serializer(mode="wrap")
    def _omit_record(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for absent in _REOPEN_EITHER:
            if getattr(self, absent) is None:
                data.pop(absent, None)
        return data


class SupersededPass(BaseModel):
    """A harness-written subtask a restart replaces, because its specification names the old id.

    Sizing's closing pass or integration's subtask: the successor keeps its role, directory and
    place, and is issued a specification that names the restarted module's successor instead.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    subtask_id: NonEmptyStr
    successor: NonEmptyStr
    spec_path: NonEmptyStr
    spec_sha256: Sha256


class ClosedHold(BaseModel):
    """A hold on the record a restart closes: a builder on its designer, or a reader on a producer.

    Every open hold whose held or holding subtask the restart replaces; the rules that wrote it
    then owe whatever hold the successors call for.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    wait: Literal["builder", "reader"]
    subtask_id: NonEmptyStr
    on: NonEmptyStr


class SubtaskRestarted(_Event):
    """A person restarts a module that ended without a merge, with a change of their own.

    The module's subtask is superseded, and keeps every line it has; ``successor`` takes its
    place in the run's order, with a fresh repair budget and the specification at ``spec_path``:
    the old one, byte for byte, then the person's text under a fixed heading. Sizing's closing
    pass and integration's subtask, whose specifications name the old id, are superseded too
    (``superseded``). ``commit`` holds the new specifications on top of ``parent``, the run
    branch's head before; the line is written before the branch is moved to it, so a process
    killed between the two leaves a move the next command finishes. ``proposal_sha256`` is the
    digest the dry run printed, which the person named.
    """

    kind: Literal["subtask_restarted"] = "subtask_restarted"
    subtask_id: NonEmptyStr
    successor: NonEmptyStr
    spec_path: NonEmptyStr
    spec_sha256: Sha256
    #: The restart's place in the module's chain: one for the first.
    number: Annotated[int, Field(ge=1)]
    by: NonEmptyStr
    os_user: NonEmptyStr
    note: NonEmptyStr
    note_sha256: Sha256
    parent: Sha
    commit: Sha
    superseded: tuple[SupersededPass, ...]
    holds_closed: tuple[ClosedHold, ...]
    #: Whether the restart takes back an integration call that was skipped on an incomplete
    #: design, so the call is made again once the design is complete.
    integration_reset: bool
    proposal_sha256: Sha256
    #: The sequence number of the ``restart_replanned`` line whose answer the successor's
    #: specification is written from, in place of the old one; left out of a restart that wrote
    #: the person's change under the old specification, so every such line keeps its bytes.
    replanned: Annotated[int, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def _its_text_and_its_digest(self) -> SubtaskRestarted:
        if hashlib.sha256(self.note.encode("utf-8")).hexdigest() != self.note_sha256:
            msg = "a restart's note digest is the digest of its note"
            raise ValueError(msg)
        return self


#: How a re-plan's cause is spelt: a word of the code's, never a session's.
ReplanCause = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z_]{0,63}$")]


class RestartReplanned(_Event):
    """The one model call a person's restart of a module may make, and what it answered.

    In a run whose first line allows restarts, before the restart line it serves: one call per
    restart of a module, never made again, whatever it answered. ``spec`` is the module's new
    specification as the model answered it and code checked it, recorded before anything uses
    it; or ``cause`` says why there is none (the call failed, or code refused its answer), and
    the call is spent all the same. The call's own tokens stand just before this line, under
    ``decomposition:<session_id>``. ``proposal_sha256`` is the digest the person's dry run
    printed and the call named; ``brief_sha256`` the brief it was sent, the run's own. ``by`` and
    ``note_sha256`` are the person and the change it was made for: the restart that names this
    line is that person's, with that change.
    """

    kind: Literal["restart_replanned"] = "restart_replanned"
    subtask_id: NonEmptyStr
    #: The restart this call serves: its place in the module's chain, one for the first.
    number: Annotated[int, Field(ge=1)]
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    model: NonEmptyStr | None
    num_turns: Annotated[int, Field(ge=0)]
    prompt_sha256: Sha256
    prompt_bytes: Annotated[int, Field(ge=1)]
    stream_seal: Seal
    brief_sha256: Sha256
    proposal_sha256: Sha256
    by: NonEmptyStr
    note_sha256: Sha256
    spec: NonEmptyStr | None = Field(default=None, exclude_if=lambda v: v is None)
    spec_sha256: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)
    cause: ReplanCause | None = Field(default=None, exclude_if=lambda v: v is None)
    detail: NonEmptyStr | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def _an_answer_or_a_cause(self) -> RestartReplanned:
        if (self.spec is None) == (self.cause is None):
            msg = "a re-plan records its answer or the cause it has none, never both"
            raise ValueError(msg)
        if (self.detail is None) != (self.cause is None):
            msg = "a re-plan's cause is said in words, and only a cause is"
            raise ValueError(msg)
        digest = None if self.spec is None else hashlib.sha256(self.spec.encode()).hexdigest()
        if self.spec_sha256 != digest:
            msg = "a re-plan's answer digest is the digest of its answer"
            raise ValueError(msg)
        return self


class AttemptReturned(_Event):
    """A waiting subtask's disputed attempt returns to the gate once sizing's closing pass merged.

    Its reading, change check, rulings and review run again from its completed session: no new
    session, and no attempt spent, as the attempt was never reviewed. ``item_id`` is the item on
    which a person chose the domain's value.
    """

    kind: Literal["attempt_returned"] = "attempt_returned"
    subtask_id: NonEmptyStr
    attempt: Attempt
    item_id: NonEmptyStr


#: What ended a follow-up's one attempt without a merge.
FollowUpWhy = Literal["rejected", "blocked", "no_verdict", "for_a_person"]


class FollowUpEnded(_Event):
    """A follow-up's one attempt ended without a merge: no retry, and no fix or item follows.

    The module's earlier merge stands, so the subtask is done again, and the integration call
    judges the edges it still owes (ARCH-051). ``why`` is what ended the attempt.
    """

    kind: Literal["follow_up_ended"] = "follow_up_ended"
    subtask_id: NonEmptyStr
    attempt: Attempt
    why: FollowUpWhy


class SignOffFixEnded(_Event):
    """The one fix a rejected sign-off ordered ended without a merge: no retry, and no item follows.

    The module's earlier merge stands, so its subtask is done again; its sign-off stays owed, so it
    is not complete, and the run ends escalated naming it (ARCH-130). ``why`` is what ended the
    attempt.
    """

    kind: Literal["sign_off_fix_ended"] = "sign_off_fix_ended"
    subtask_id: NonEmptyStr
    attempt: Attempt
    why: FollowUpWhy


class NoFollowUpOwed(_Event):
    """No follow-up is owed before the integration call, as the journal says where it is read.

    Written by the integration step of a run that acts, where it decides the follow-ups sizing's
    closing pass owes (ARCH-051) and finds none, while a person's sign-off is undecided
    (ARCH-130). Follow-ups can change the values a sign-off binds, so the person is asked once
    they are decided; replay cannot read the journal, and this line is how it knows they are.
    A decision that puts an unmerged module, or the closing pass itself, back to work takes the
    line back: the step decides again once that is over, and may then write a second line.
    Every other run writes none, and keeps its lines.
    """

    kind: Literal["no_follow_up_owed"] = "no_follow_up_owed"


class DispatchHeld(_Event):
    """A subtask's dispatch is held: a subtask it reads from waits on a person, unmerged.

    "Reads from" is the run's recorded contract pairs: ``producer`` is a pair's producing subtask
    whose consumer is ``subtask_id``, over ``interfaces``. The producer is escalated with its item
    ``item_id`` undecided, or is held itself through a chain whose root waits on ``item_id``.
    Written once per held producer, in a run that acts on decisions; the run goes on with what
    does not read from it, and otherwise waits on the queue.
    """

    kind: Literal["dispatch_held"] = "dispatch_held"
    subtask_id: NonEmptyStr
    producer: NonEmptyStr
    item_id: NonEmptyStr
    interfaces: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]


#: How a held dispatch was let go, or why one was never held.
#:
#: ``merged``: the producer merged. ``ended_unmerged``: it ended without a merge (rejected,
#: removed, or a decision that acted on nothing), so the subtask runs without its work.
#: ``waits_for_closing_pass``: a person chose the producer's value in a dispute, and its attempt
#: waits for sizing's closing pass, which comes after the subtask. ``mutual_readers``: the two
#: read from each other, so the subtask is dispatched with the producer waiting, and never held.
#: ``producer_waits_for_reader``: the producer cannot end before the subtask runs, since its own
#: dispatch waits, through a chain of builder and reader holds, for the subtask itself; so the
#: subtask runs without it, and where no hold stood none was written. ``producer_held_for_good``:
#: the producer is a builder no decision of the run can let go any more, so it never ends, and the
#: subtask runs without it. Both only in a run started under the ``wait_cycle`` mark.
ReleasedHow = Literal[
    "merged",
    "ended_unmerged",
    "waits_for_closing_pass",
    "mutual_readers",
    "producer_waits_for_reader",
    "producer_held_for_good",
]


class DispatchReleased(_Event):
    """A held dispatch let go, or a dispatch not held although its producer waits on a person.

    ``item_id`` is the item the hold named, or where none stood (``mutual_readers``, and the two
    outcomes of the ``wait_cycle`` rule when no hold was open) the item the producer waits on.
    Every outcome but ``mutual_readers`` closes the hold of ``subtask_id`` on ``producer`` where
    one stands.
    """

    kind: Literal["dispatch_released"] = "dispatch_released"
    subtask_id: NonEmptyStr
    producer: NonEmptyStr
    item_id: NonEmptyStr
    outcome: ReleasedHow


#: Why a builder is held while the module whose design it implements has not merged.
#:
#: ``escalated``: the designer is with a person, its item undecided, named by the line.
#: ``ended_unmerged``: the designer ended without a merge (rejected, removed, or a decision that
#: acted on nothing): the builder stays held, since there is no design to build, and the run goes
#: on without it. ``designer_held``: the designer is itself a builder held for good, so it will
#: never merge either: the builder is held for good too, and the line names the chain.
#: ``not_merged``: the designer has not merged yet for any other reason (it runs again after a
#: person's decision, waits for sizing's closing pass, or is a builder still held).
BuilderHeldWhy = Literal["escalated", "ended_unmerged", "designer_held", "not_merged"]


class BuilderHeld(_Event):
    """A builder's dispatch is held: the module whose design it implements has not merged.

    "Implements" is the run's recorded design pairs: ``designer`` is a pair's designing subtask
    whose builder is ``subtask_id``, over the design's ``nodes``. Written when the builder's
    dispatch comes and its designer has not merged, and again whenever why changes; never a
    failure, and nothing of the builder runs while it is held. ``item_id`` is the designer's
    undecided item, exactly when ``why`` is ``escalated``. ``chain`` is exactly when ``why`` is
    ``designer_held``: the designers in turn, from ``designer`` to the one that can no longer
    merge (ended without a merge, or with a person in a run that records only), each once.
    """

    kind: Literal["builder_held"] = "builder_held"
    subtask_id: NonEmptyStr
    designer: NonEmptyStr
    nodes: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    why: BuilderHeldWhy
    item_id: NonEmptyStr | None = None
    chain: Annotated[tuple[NonEmptyStr, ...], Field(min_length=2)] | None = None

    @model_validator(mode="after")
    def _item_when_escalated(self) -> BuilderHeld:
        if (self.why == "escalated") != (self.item_id is not None):
            msg = "a builder's hold names the designer's item exactly when the designer escalated"
            raise ValueError(msg)
        if (self.why == "designer_held") != (self.chain is not None):
            msg = "a builder's hold names a chain exactly when its designer is itself held for good"
            raise ValueError(msg)
        chain = self.chain or (self.designer,)
        if chain[0] != self.designer or len(set(chain)) != len(chain) or self.subtask_id in chain:
            msg = "a hold's chain starts at its designer and names each subtask once, not its own"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_no_item(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.item_id is None:
            data.pop("item_id", None)
        if self.chain is None:
            data.pop("chain", None)
        return data


class BuilderReleased(_Event):
    """A builder's hold let go: the module whose design it implements merged.

    Closes the one hold of ``subtask_id`` on ``designer``; the builder is then dispatched as
    planned, against the design as merged.
    """

    kind: Literal["builder_released"] = "builder_released"
    subtask_id: NonEmptyStr
    designer: NonEmptyStr
    nodes: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]


class Incident(_Event):
    """Something the loop cannot answer by itself happened. The run halts after it."""

    kind: Literal["incident"] = "incident"
    #: None when no subtask was active, as for a foreign line found when a run opens.
    subtask_id: NonEmptyStr | None
    cause: IncidentCause
    detail: NonEmptyStr
    #: For a lone ``account_unreconciled`` incident: the figures the check read, which a
    #: person's resolution is bound to. Left out of every other line, so each keeps its bytes.
    account: UnreconciledAccount | None = Field(default=None, exclude_if=lambda v: v is None)
    #: For a lone change of the account's policy limits: the session that saw it first and the
    #: limits it received, which a person's resolution is bound to. Left out of every other line,
    #: so each keeps its bytes. A version from before the field cannot read a log that holds it.
    limits: LimitsSeen | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def _figures_of_an_account(self) -> Incident:
        if self.account is not None and self.cause != "account_unreconciled":
            msg = "only an unreconciled account's incident carries its figures"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _who_saw_the_limits(self) -> Incident:
        if self.limits is None:
            return self
        if self.cause != "managed_settings_changed":
            msg = "only a change of managed settings names the session that saw other limits"
            raise ValueError(msg)
        if (self.limits.kind == "leftover") != (self.subtask_id is None):
            msg = "a left-over session's incident is no subtask's, and every other session's is"
            raise ValueError(msg)
        return self


class AccountRecorded(_Event):
    """A session's account the binary's totals do not bear out, recorded, and the run goes on.

    Written in a run under ``accounting_mismatch: record`` in place of an incident: the figures
    the check read, the session, its attribution and its stream's seal, after the token line of
    the difference (``unreconciled``), so the account still equals the binary's totals. Where the
    totals are less than the lines in a class, no line settles it, and :attr:`settled` is false.
    A review keeps its verdict; a role session's work is taken as any other. A role session's
    account is recorded so only where its own stream explains the difference
    (``UnreconciledAccount.explained``); any other halts as under ``halt``.
    """

    kind: Literal["account_recorded"] = "account_recorded"
    subtask_id: NonEmptyStr | None
    account: UnreconciledAccount
    #: Whether the difference was written as its own token line.
    settled: bool

    @model_validator(mode="after")
    def _named(self) -> AccountRecorded:
        if self.account.session_id is None or self.account.attribution is None:
            msg = "a recorded account names its session and its attribution"
            raise ValueError(msg)
        if self.settled != (self.account.settling() is not None):
            msg = "an account is settled by a line exactly where its totals exceed its lines"
            raise ValueError(msg)
        return self


#: The fixed rules of a run at level 5, one for each point where a person decides at level 4.
RuleName = Literal[
    # A review with no verdict, its ladder spent: the attempt counts as rejected.
    "no_verdict_rejected",
    # A blocked review that still stood: no person to hand it to, so it is rejected.
    "blocked_rejected",
    # A blocked verdict refused for its form: the review was asked again for accept or reject.
    "blocked_refused",
    # The last attempt rejected with a restart left: the module ends, to restart with a re-plan.
    "ended_to_restart",
    # A module restarted by the rule, its specification re-planned where the call answered.
    "restart_replan",
    # A restart the rule owed that the harness refused: said, and never counted as applied.
    "restart_refused",
    # Restarts spent and the review still rejects: the attempt merges, marked unapproved.
    "merge_unapproved",
    # Restarts spent and nothing an approve may merge: the module ends without a merge.
    "ended_unmerged",
    # A subtask a backend routed to a person with attempts left: its next attempt follows.
    "routed_back",
    # A sign-off: signed, no person signed (level 5).
    "sign_off_auto",
    # A part: every part no person has is both made and found.
    "part_make_and_find",
    # A part the run's parts sheet lists as on hand: had, with the values the sheet states.
    "part_have_from_sheet",
    # A had part the release raised again (its gate, or an interface, refused its values): its
    # values are taken off its nodes, and it is made and found.
    "part_blocked_make_and_find",
    # A plan its review did not pass: released, every module's own review judging the work.
    "plan_released",
    # A dispute the precedence left open: the graph's value (sizing's) stands.
    "arbitration_sizing",
    # A failed contract: the producer's merged work stands, the consumer reopens.
    "contract_producer",
    # An integration failure: recorded, as a person's decision on it would be.
    "integration_recorded",
    # The account's usage limit: the run resumed at the reset.
    "limit_resumed",
]


def blocked_refused_words(count: int, judged: str) -> str:
    """The words of a ``blocked_refused`` rule line: how often, and what the review judged."""
    times = "once" if count == 1 else f"{count} times"
    return (
        f"the review of {judged} gave blocked {times}; at level 5 blocked is refused for its form "
        "and the review was asked again for accept or reject"
    )


#: What a find record says it is, on every reading of it: never a supplier's quote.
FIND_BASIS = "the session's own research, its sources named; not a supplier quote"


class FindReading(BaseModel):
    """One part's find record as one reading found it on the run branch, and what changed.

    ``first``: no earlier reading named it. ``same`` or ``changed`` against the last reading's
    facts (``changes`` names each fact by part number). ``gone``: the last reading had it and the
    branch holds none now. ``missing``: a part released to be found has no record, and none was
    read before. ``unreadable``: the file does not hold to the record's form (``problem`` says
    why). ``unavailable`` names each candidate discontinued or of unknown
    availability.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    node: NonEmptyStr
    status: Literal["first", "same", "changed", "gone", "missing", "unreadable"]
    sha256: Sha256 | None = None
    #: Each candidate's facts, by part number: part, maker, ratings, price, availability, lead
    #: time, source and the date they were read on.
    facts: dict[NonEmptyStr, dict[NonEmptyStr, str]] = Field(default_factory=dict)
    changes: tuple[NonEmptyStr, ...] = ()
    unavailable: tuple[NonEmptyStr, ...] = ()
    problem: NonEmptyStr | None = None

    @property
    def surfaced(self) -> bool:
        """Whether the reading is one no result may keep silently."""
        return self.status in ("changed", "gone", "missing", "unreadable") or bool(self.unavailable)


class FindsRechecked(_Event):
    """Every find record on the run branch read again, at level 5, after a drive of the run.

    Each part's reading (:class:`FindReading`) against the last reading of this run, or of the
    earlier run its driver names as the baseline (``since_run``). ``surfaced`` names every part
    whose record changed, went, cannot be read or names a candidate that cannot be had: a
    result reports them, never keeps them silently. A find record is the session's own research
    with its sources named, never a supplier's quote (``basis``).
    """

    kind: Literal["finds_rechecked"] = "finds_rechecked"
    #: The run branch's commit the records were read at.
    commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")]
    since_run: NonEmptyStr | None = Field(default=None, exclude_if=lambda v: v is None)
    basis: Literal["the session's own research, its sources named; not a supplier quote"]
    finds: tuple[FindReading, ...]
    surfaced: tuple[NonEmptyStr, ...] = ()


#: Who decides at level 5: the name every rule's decision is written under, and no person's.
LEVEL5_BY = "no person signed (level 5)"


class RuleApplied(_Event):
    """A fixed rule of a run at level 5 applied where a person decides at level 4.

    Written before what the rule does (a decision on the item it names, written as the rule's,
    or a restart), so a result counts every application. Only a run whose first line names
    ``level5`` writes one; replay refuses it in any other.
    """

    kind: Literal["rule_applied"] = "rule_applied"
    rule: RuleName
    subtask_id: NonEmptyStr | None = None
    item_id: NonEmptyStr | None = None
    #: What the rule decided on the item, where it decided one.
    verb: Literal["approve", "reject", "choose"] | None = None
    position: NonEmptyStr | None = None
    detail: NonEmptyStr


class AccountResolved(_Event):
    """A person's resolution of a lone ``account_unreconciled`` halt, at a terminal.

    Bound to the incident's figures, its session and its stream's seal: the replay refuses one
    whose figures are not the incident's. The difference is written as its own token line
    (``unreconciled``) just before this line, so the account equals the binary's totals again,
    and the resume accepts the run. A run that used it still counts: this line holds everything
    a result file needs to disclose it.
    """

    kind: Literal["account_resolved"] = "account_resolved"
    subtask_id: NonEmptyStr | None
    by: NonEmptyStr
    reason: NonEmptyStr
    account: UnreconciledAccount

    @model_validator(mode="after")
    def _settled(self) -> AccountResolved:
        if self.by == RULE:
            msg = f"a person resolves an unreconciled account; {RULE!r} is the rule's"
            raise ValueError(msg)
        if self.account.session_id is None or self.account.settling() is None:
            msg = "a resolution names the session and a difference one line settles"
            raise ValueError(msg)
        return self


#: Who resolves an incident by the owner's rule rather than by a person: never a person's name.
RULE = "rule"
#: Why the rule resolves a change: what the change is, in the owner's words.
RULE_REASON = (
    "the change only adds restrictions, each set to allowed: false, which the owner's rule "
    "resolves on the record"
)


class IncidentResolved(_Event):
    """An incident resolved on the record: a change of the run's policy limits, or a lost start.

    A person resolves a ``managed_settings_changed`` halt at a terminal, naming who and why, and
    the run's resume then accepts it; or the owner's rule resolves a change that only adds
    restrictions set to ``allowed: false`` as the session ends, and the run goes on. Either way
    the line carries both digests and the change by key and value: every later session is held to
    the new limits, and the baseline moves by this line alone.

    Of a ``start_unrecorded`` halt a person alone releases the run: the line names the session and
    changes nothing, the baseline's digest on both sides, and the attempt starts again. A version
    from before that cause cannot read such a line.
    """

    kind: Literal["incident_resolved"] = "incident_resolved"
    subtask_id: NonEmptyStr | None
    #: The session that saw the change (a role session, a review or a left-over session), or the
    #: left-over session whose start was not recorded.
    session_id: NonEmptyStr
    cause: Literal["managed_settings_changed", "start_unrecorded"] = "managed_settings_changed"
    by: NonEmptyStr
    reason: NonEmptyStr
    #: Whether the owner's rule resolved it, with no person.
    rule: bool
    old_sha256: Sha256 | None
    new_sha256: Sha256 | None
    changes: tuple[PolicyEntry, ...]
    #: How many more keys differ than :attr:`changes` lists.
    omitted: Annotated[int, Field(ge=0)] = 0

    @model_validator(mode="after")
    def _as_resolved(self) -> IncidentResolved:
        if self.rule != (self.by == RULE):
            msg = f"the rule, and only the rule, resolves as {RULE!r}"
            raise ValueError(msg)
        if self.cause == "start_unrecorded":
            nothing = self.old_sha256 == self.new_sha256 and not self.changes and not self.omitted
            if self.rule or self.subtask_id is not None or not nothing:
                msg = "only a person releases a lost start: no subtask's, and no limits change"
                raise ValueError(msg)
            return self
        if self.old_sha256 == self.new_sha256:
            msg = "a resolution moves the policy limits to other ones"
            raise ValueError(msg)
        if self.rule and (
            None in (self.old_sha256, self.new_sha256)
            or not stricter_only(self.changes, self.omitted)
        ):
            msg = "the rule resolves only a change that adds restrictions set to allowed: false"
            raise ValueError(msg)
        return self


class SessionFinding(BaseModel):
    """One thing a session's end showed that a person must look at, as its incident says it."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    cause: IncidentCause
    detail: NonEmptyStr


class FindingsRecorded(_Event):
    """Every finding of one session's end, or of a resume's leftovers, before any incident of them.

    Written where there are two or more, so a process killed between their incidents, or before
    their one halt, leaves the rest on the record: the next process writes the incidents still
    missing, in this order, and then the halt under ``halt``, the cause the site's own rule picks.
    Left out where there is one, so such a log keeps its bytes; a log written before the line
    existed has none and replays as it did.
    """

    kind: Literal["findings_recorded"] = "findings_recorded"
    #: None for the leftovers a resume found, which belong to no subtask.
    subtask_id: NonEmptyStr | None
    findings: Annotated[tuple[SessionFinding, ...], Field(min_length=2, max_length=64)]
    halt: IncidentCause


class Followable(BaseModel):
    """The interfaces the role that owns the cross nodes produces, as the decomposition wrote them.

    Only these follow that role's opening pass, and only that role's change check follows them:
    replay holds each followed line to ``role`` and the interface it revises to the digest of the
    payload the store held for it here. The role is the register's when the line is written,
    never when it is read, as a planning line's completion mark is.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    role: NonEmptyStr
    payload_sha256: Annotated[dict[NodeIdKey, Sha256], Field(min_length=1)]


class Decomposed(_Event):
    """The run's one model call produced a plan, and what it wrote."""

    kind: Literal["decomposed"] = "decomposed"
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    model: NonEmptyStr
    num_turns: Annotated[int, Field(ge=0)]
    subtasks: Annotated[int, Field(ge=1)]
    interface_nodes: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    spec_commit: Sha
    head_revision: Annotated[int, Field(ge=1)]
    #: sha256 of the journal's bytes up to and including the head revision's line, taken of lines
    #: held to the plan's interface nodes. Left out of a line written before it was recorded.
    journal_sha256: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)
    #: The digest of the policy limits the call received, ``None`` if none: the
    #: baseline every session of the run is held to.
    policy_limits_sha256: Sha256 | None = None
    #: The binary's served catalog and remote feature flags as the call's debug log
    #: showed them; ``None`` for a run started with no call.
    observed_traffic: ObservedTraffic | None = None
    #: The flag cache the call left, the run's first reading; not written where none.
    flag_cache: FlagCache | None = Field(default=None, exclude_if=lambda v: v is None)
    #: sha256 of the plan's canonical JSON, every field of its own form in it, taken from
    #: the plan itself. ``None`` on a line written before the digest was recorded.
    plan_sha256: Sha256 | None = None
    #: The consumers of each interface node and the system requirements, as the plan of a
    #: run with the integration role gives them; ``None`` in a run without that role. Typed
    #: with the plan's own models, so a line read back is held to every bound the plan was,
    #: and to the plan's rules across the two lists and the line's own interface nodes.
    interface_consumers: tuple[InterfaceConsumers, ...] | None = None
    system_requirements: SystemRequirements | None = None
    #: The brief's own words for each system requirement the plan gives by the brief's criterion
    #: number, in the list's order; left out when there are none. Taken from the brief the call
    #: was given, which the record holds by its digest alone.
    brief_words: tuple[CriterionWords, ...] | None = None
    #: The interfaces the role that owns the cross nodes produces, each by the digest of its
    #: payload as the store held it; left out where that role produces none, or no one role owns
    #: the cross nodes, and then no interface follows.
    followable: Followable | None = None
    #: The components a person decides before anything is dispatched, as the plan of a run that
    #: asks which parts they have lists them, none included; left out of a run that does not
    #: ask, so its line keeps its bytes. Typed with the plan's own model and bound, and held to
    #: the plan's rules for the list and the line's own interface nodes.
    components: Components | None = None
    #: The files the planner read before it planned, each by path, size and sha256, in the order
    #: they were sent; left out of a line written before they were sent, or by a run with no
    #: library.
    planner_library: tuple[PlannerFile, ...] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    #: The sha256 and byte length of the prompt as the last call was sent it; left out as above.
    prompt_sha256: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)
    prompt_bytes: Annotated[int, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def _the_components_hold_the_plan_s_rules(self) -> Decomposed:
        if self.components is not None:
            problems = component_list_problems(self.interface_nodes, self.components)
            if problems:
                raise ValueError("; ".join(problems))
        return self

    @model_validator(mode="after")
    def _the_followable_interfaces_are_its_own(self) -> Decomposed:
        if self.followable is not None and not set(self.followable.payload_sha256) <= set(
            self.interface_nodes
        ):
            msg = "a followable interface is an interface node of the plan"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _both_lists_or_neither(self) -> Decomposed:
        if (self.interface_consumers is None) != (self.system_requirements is None):
            msg = "a plan gives integration both of its lists, or neither"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _the_lists_hold_the_plan_s_rules(self) -> Decomposed:
        # The rules the plan check held the lists to that need no module and no brief: the
        # line carries neither, but it carries the interface nodes the entries are for.
        if self.interface_consumers is not None and self.system_requirements is not None:
            problems = list_problems(
                self.interface_nodes, self.interface_consumers, self.system_requirements
            )
            if problems:
                raise ValueError("; ".join(problems))
        return self

    @model_validator(mode="after")
    def _the_words_are_the_requirements(self) -> Decomposed:
        if self.brief_words is not None:
            problems = words_problems(self.system_requirements or (), self.brief_words)
            if problems:
                raise ValueError("; ".join(problems))
        return self

    @model_serializer(mode="wrap")
    def _omit_absent(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        # Left out when absent, so a line without them is written exactly as before they existed.
        data: dict[str, Any] = handler(self)
        for name in (
            "plan_sha256",
            "interface_consumers",
            "system_requirements",
            "brief_words",
            "followable",
            "components",
            "flag_cache",
        ):
            if data.get(name) is None:
                data.pop(name, None)
        return data


class PlanProposed(_Event):
    """One round's call, written in the run's opening after the tokens it spent (ARCH-060).

    A run that reviews its plan writes one per round, the last included: the round, the call's own
    session, the model that answered and its turns, and the plan's digest or why the round has no
    plan it could start. ``started`` and ``ended`` are the call's, measured as it ran, because every
    line of the opening is written together when the rounds have ended. Replay ties the round's
    call tokens to its session, and the round's review to its digest.
    """

    kind: Literal["plan_proposed"] = "plan_proposed"
    round: Annotated[int, Field(ge=1)]
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    model: NonEmptyStr | None
    num_turns: Annotated[int, Field(ge=0)]
    plan_sha256: Sha256 | None = None
    #: Why the round has no plan it could start; ``None`` exactly when it has one.
    cause: NonEmptyStr | None = None
    started: Timestamp
    ended: Timestamp
    #: The round's first call, or its second: made once, when the first's output was refused
    #: by its schema. Left out of the line for a first call.
    call: Literal[1, 2] = 1
    #: The sha256 and byte length of the prompt the call was sent; left out of a line written
    #: before they were recorded.
    prompt_sha256: Sha256 | None = None
    prompt_bytes: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def _a_plan_or_why_not(self) -> PlanProposed:
        if (self.plan_sha256 is None) == (self.cause is None):
            msg = "a round proposes a plan by its digest, or says why it has none, and never both"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_absent(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for absent in ("plan_sha256", "cause", "prompt_sha256", "prompt_bytes"):
            if data.get(absent) is None:
                data.pop(absent, None)
        if data.get("call") == 1:
            data.pop("call", None)
        return data


#: The one cause a decomposition call is made again for: its output refused by its schema.
RETRIED_CAUSE: Literal["schema_refused"] = "schema_refused"


class DecompositionRetried(_Event):
    """A run that does not review its plan made its call again, once: the first was refused.

    Written in the opening after the refused call's tokens and before the second call's: the
    refused call's session and why. A second refusal fails the decomposition; nothing else is
    retried, and no call a third time.
    """

    kind: Literal["decomposition_retried"] = "decomposition_retried"
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    cause: Literal["schema_refused"]
    detail: NonEmptyStr
    #: The sha256 and byte length of the prompt the refused call was sent; left out of a line
    #: written before they were recorded.
    prompt_sha256: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)
    prompt_bytes: Annotated[int, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class DesignUnavailable(BaseModel):
    """Why the plan's review is not a verdict: its cause, and the session that spent on it."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    cause: UnavailableCause
    detail: NonEmptyStr
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")] | None
    reviewer_model: NonEmptyStr | None
    #: What the review found the specification lacks, as an attempt's no-verdict line keeps it;
    #: left out when it found nothing, so such a line keeps its bytes.
    spec_defects: tuple[SpecDefect, ...] = ()
    #: The account's usage limit the review's session ended on, as its reviewer read it, beside
    #: the ``infrastructure`` cause as an attempt's review on the limit has it; left out of every
    #: other end, so such a line keeps its bytes.
    usage_limit: UsageLimit | None = None
    #: A refused credential the review's session ended on, as its reviewer classed the session's
    #: end, beside the ``infrastructure`` cause: no attempt and no machine end, but a wait for a
    #: person, as for the plan's call; left out of every other end, so such a line keeps its bytes.
    session_cause: Literal["credential_refused"] | None = None
    #: In a run at level 5, how many ``blocked`` verdicts the review gave and had refused before
    #: it ended with no verdict; left out where it gave none, so such a line keeps its bytes.
    blocked_refused: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def _only_infrastructure_ends_on_the_limit(self) -> DesignUnavailable:
        if self.usage_limit is not None and self.cause != "infrastructure":
            msg = "only a review's infrastructure end is one on the usage limit"
            raise ValueError(msg)
        if self.session_cause is not None and (
            self.cause != "infrastructure" or self.usage_limit is not None
        ):
            msg = (
                "only a review's infrastructure end off the usage limit names a refused credential"
            )
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_none_found(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if not self.spec_defects:
            data.pop("spec_defects", None)
        if self.usage_limit is None:
            data.pop("usage_limit", None)
        if self.session_cause is None:
            data.pop("session_cause", None)
        if self.blocked_refused is None:
            data.pop("blocked_refused", None)
        return data


class DesignReviewRan(_Event):
    """What the design reviewer came to on the plan, written in the run's opening (ARCH-060).

    The review runs after the one call and before anything of the run is written, so its line is
    the opening's last: after the plan it judged, before any dispatch. It names the plan by the
    digest the decomposition's line carries and the call's stream by the seal the review held it
    to, and gives either the verdict or why there is none. What the review spent is attributed to
    its own session on the lines before it.
    """

    kind: Literal["design_review_ran"] = "design_review_ran"
    plan_sha256: Sha256
    stream_seal: Seal
    result: ReviewResult | None = None
    unavailable: DesignUnavailable | None = None
    #: The plan's item every dispatch is held on, under ``on`` where the review did not pass.
    held_item: NonEmptyStr | None = None
    #: The round reviewed, and the review's own start and end, measured as it ran; replay requires
    #: them, and reads the round's proposal by its number.
    round: Annotated[int, Field(ge=1)] | None = None
    started: Timestamp | None = None
    ended: Timestamp | None = None

    @model_validator(mode="after")
    def _a_verdict_or_why_there_is_none(self) -> DesignReviewRan:
        if (self.result is None) == (self.unavailable is None):
            msg = "a plan's review gives a verdict or why there is none, and never both"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_absent(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for absent in ("result", "unavailable", "held_item", "round", "started", "ended"):
            if data.get(absent) is None:
                data.pop(absent, None)
        return data


class PlanRejected(_Event):
    """A person rejected the plan its review held the run on: nothing of it is dispatched."""

    kind: Literal["plan_rejected"] = "plan_rejected"
    item_id: NonEmptyStr


class ContractPairsPlanned(_Event):
    """The module pairs whose interface contract the run tests, read from its plan.

    Written once, in the run's opening after the planning lines, and only in a run whose plan
    names the consumers of its interfaces (one with the integration role), so the set is on the
    record before any module runs and nothing a module writes can shape it. Replay holds it to
    the plan's recorded lines and refuses a dispatch before it.
    """

    kind: Literal["contract_pairs_planned"] = "contract_pairs_planned"
    pairs: Annotated[tuple[ContractPair, ...], Field(min_length=1)]


class DesignPairsPlanned(_Event):
    """The modules that build what another designs, read from the plan's specifications.

    Written once, in the run's opening after the planning lines and the contract pairs, and only
    where the plan has such a pair or a suspected misorder, so the set is on the record before any
    module runs. A builder is not dispatched until its designer merged (:class:`BuilderHeld`).
    """

    kind: Literal["design_pairs_planned"] = "design_pairs_planned"
    pairs: tuple[DesignPair, ...]
    #: Each pair the other way round, where its designer's specification also names a node of its
    #: builder's own: no hold, as the plan's order is the pair's, and written so a reader sees it.
    #: Left out of the line when empty, so every other line keeps its bytes.
    mutual: tuple[DesignPair, ...] = ()
    #: Each builder the plan lists before the designer whose design it may build, the plan having
    #: been refused for it once and accepted when made again: ``builder`` is dispatched first, so
    #: nothing is held for it. Left out of the line when empty, as ``mutual`` is.
    misordered: tuple[DesignPair, ...] = ()

    @model_validator(mode="after")
    def _a_line_says_something(self) -> DesignPairsPlanned:
        if not self.pairs and not self.misordered:
            msg = "a design pairs line records a pair or a suspected misorder"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_what_is_empty(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for name in ("mutual", "misordered"):
            if not getattr(self, name):
                data.pop(name, None)
        return data


class ContractTested(_Event):
    """A pair's interface contract, held to the clause after a merge in one of its modules.

    Owed once both subtasks the pair names have merged with a clean diff, and again after every
    later clean merge in either module's directory, as sizing's closing pass is one; the pair's
    first line is marked ``first`` and no later one is (ARCH-051). A record, never a block: the
    merge that owed it stands whatever the outcome, and a failed contract withholds completion
    alone. ``commit`` is the run branch's head and ``revision`` the canonical journal's, at which
    the graph was read.
    """

    kind: Literal["contract_tested"] = "contract_tested"
    result: ContractResult
    first: bool
    commit: Sha
    revision: Annotated[int, Field(ge=1)]


class IntegrationStateIssued(_Event):
    """Integration's issued state, by digest and length, before its session is spawned.

    The document is built by code from the run's record alone (the gate mode, the system-scope
    result, each planned pair's contract results, the system requirements with the brief's words)
    and handed to the session as required reading and to its reviewer in the packet. One line in
    each window between the attempt's ``resolve`` and its ``spawn``: a restarted window records
    its own. Replay holds the line to its place and its form; the loop holds the bytes, rebuilding
    them from the record before the spawn and before the review.
    """

    kind: Literal["integration_state_issued"] = "integration_state_issued"
    subtask_id: NonEmptyStr
    attempt: Attempt
    sha256: Sha256
    length: Annotated[int, Field(ge=1)]


class CompletionDeclared(_Event):
    """What an attempt of integration's subtask declares complete, read from its checked commit.

    One line per attempt of the subtask marked as the completion owner's, straight after that
    attempt's accepted change check and before its gate: the plan modules the declaration names
    complete, each by the subtask that planned it, in plan order, and the digest of the
    declaration as that commit holds it. A module it leaves out is one integration did not
    declare complete. No module is recorded complete that the merged attempt's line does not
    name (ARCH-051).
    """

    kind: Literal["completion_declared"] = "completion_declared"
    subtask_id: NonEmptyStr
    attempt: Attempt
    modules: tuple[NonEmptyStr, ...]
    declaration_sha256: Sha256


class AssumptionStated(_Event):
    """An assumption an attempt states, read from its checked commit, for its reviewer to judge.

    Only in a run that admits assumptions. One line per assumed quantity, after the attempt's
    accepted change check and its disputes and before its gate, sorted by node and quantity: the
    quantity's node, name, value and unit, and the record the work wrote. A person reads what the
    run kept from these lines and its reviews' (``physgate assumptions``).
    """

    kind: Literal["assumption_stated"] = "assumption_stated"
    subtask_id: NonEmptyStr
    attempt: Attempt
    assumption: StatedAssumption


class DisputeRecorded(_Event):
    """A dispute an attempt holds, read from its checked commit: a position, and its reason.

    One line per dispute, straight after the attempt's accepted change check and before its
    gate, sorted by node and quantity. The position is a quantity of a cross node, in the
    disputing role's own value and unit. The reason is the session's text, kept for a person.
    The run keeps it here: the file stays on its attempt's branch, left out of the merge and of
    the reviewer's packet.
    """

    kind: Literal["dispute_recorded"] = "dispute_recorded"
    subtask_id: NonEmptyStr
    attempt: Attempt
    position: QuantityRef
    reason: NonEmptyStr

    @model_validator(mode="after")
    def _as_the_parser_reads_one(self) -> DisputeRecorded:
        # The parser refuses these characters in a dispute's unit and reason, so no line the
        # loop writes holds one, and a line that does was written by something else.
        if not (plain(self.position.unit) and plain(self.reason)):
            msg = "a dispute's unit and reason hold only characters the dispute parser takes"
            raise ValueError(msg)
        return self


class ArbitrationDecided(_Event):
    """A dispute ruled by the precedence table, after the attempt's gate line (ARCH-040).

    One line per dispute of the attempt, in the order the disputes were recorded. ``standing`` is
    what the record gave when it was ruled, and ``level`` the row of the table that decided; the
    replay builds the standing again from the lines before this one and rules it again. ``held``
    is sizing's position, the quantity as the graph held it, so the record alone states both
    positions; the dispute's reason is on its own line and never on this one.
    """

    kind: Literal["arbitration_decided"] = "arbitration_decided"
    subtask_id: NonEmptyStr
    attempt: Attempt
    conflict: DisputeConflict
    standing: Standing
    level: Level
    held: Held


class ContractValue(BaseModel):
    """A quantity of a node as the canonical journal held it, and the revision of its line."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    position: QuantityRef
    revision: Annotated[int, Field(ge=1)]


class ContractRuled(_Event):
    """A failed clause of a pair's contract, ruled by the precedence table (ARCH-040).

    One line per failed clause of the latest contract result, which failed, in the result's
    order, straight after it. ``wanted`` is the interface's quantity and ``found`` each joined node
    that fails the clause and carries the quantity, as the journal held them at the result's
    revision: the record alone states both positions, and never a node's free-text provenance. A
    clause the gate refused is the gate's; any other goes to a person. Sizing's level never rules
    an interface quantity, which is no sizing quantity.
    """

    kind: Literal["contract_ruled"] = "contract_ruled"
    conflict: ContractConflict
    standing: Standing
    level: Level
    wanted: ContractValue | None
    found: tuple[ContractValue, ...]

    @model_validator(mode="after")
    def _the_values_are_the_clause_s(self) -> ContractRuled:
        quantity = self.conflict.quantity
        if (self.wanted is None) != (quantity is None) or (
            self.wanted is not None
            and (self.wanted.position.node_id, self.wanted.position.name)
            != (self.conflict.interface, quantity)
        ):
            msg = "a ruled clause holds the interface's own quantity, and only a clause holds one"
            raise ValueError(msg)
        if any(value.position.name != quantity for value in self.found):
            msg = "a ruled clause holds its nodes' values of its own quantity"
            raise ValueError(msg)
        return self


class ContractItemRaised(_Event):
    """A failed contract sent to a person: the item listed for the latest result, which failed.

    Written once the result's clauses are ruled and one of them went to a person, after the item
    is in the queue, while the pair has no item a decision has not yet been taken on.
    """

    kind: Literal["contract_item_raised"] = "contract_item_raised"
    item_id: NonEmptyStr


class BoundValue(BaseModel):
    """One node a sign-off binds, at the revision of the journal that holds its values."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    node_id: NodeIdKey
    revision: Annotated[int, Field(ge=1)]


class RaisedItem(BaseModel):
    """One sign-off item a merge raised: its id, its module, the values it shows and their nodes.

    ``module`` is the subtask that planned the module. ``bound`` is every node whose values the
    item shows, sorted by id, each at the journal revision it holds them at; ``values_sha256``
    is the digest of those values, which an approve binds through the item line's digest.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    item_id: NonEmptyStr
    module: NonEmptyStr
    values_sha256: Sha256
    bound: tuple[BoundValue, ...]

    @model_validator(mode="after")
    def _sorted_once(self) -> RaisedItem:
        ids = [value.node_id for value in self.bound]
        if ids != sorted(set(ids)):
            msg = "a sign-off names each node it binds once, sorted by id"
            raise ValueError(msg)
        return self


class SignOffsRaised(_Event):
    """The sign-off items a clean merge raised, in a run whose first line names the rule table.

    Written straight after the diff of a merge that found nothing, once its items are in the
    queue: one item for each module whose role owes a person's sign-off (ARCH-130)
    and that this merge was of, or whose bound values it changed. ``subtask_id`` and ``attempt``
    are the merge's. A merge that raised none writes no line, so a run with no such module keeps
    every line it had. Where the log alone says the merge owes an item (the module's own merge,
    or a write to a node its latest item binds), the line is owed before anything else, and a
    fresh process writes it after a kill.
    """

    kind: Literal["sign_offs_raised"] = "sign_offs_raised"
    subtask_id: NonEmptyStr
    attempt: Attempt
    raised: Annotated[tuple[RaisedItem, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _one_item_a_module(self) -> SignOffsRaised:
        modules = [item.module for item in self.raised]
        if len(set(modules)) != len(modules):
            msg = "a merge raises one sign-off item a module at most"
            raise ValueError(msg)
        return self


class SignOffRaisedAgain(_Event):
    """A module's sign-off raised again on values the graph gives and no sign-off line raised.

    Written where the loop reads what the module's sign-off binds from the graph and finds other
    nodes or revisions than its latest item bound, with no line on the record raising them: a
    raise lost across a halt, which clears what owed it, or one the log alone cannot owe.
    ``found`` says where, and so why: ``merge``, straight after the clean merge of ``subtask_id``
    at ``attempt``, beside that merge's own sign-off line; ``completion``, where the module's
    completion line was owed, after integration's merge ``subtask_id`` at ``attempt``, and
    instead of that line. The module's earlier item stops counting (an undecided one is
    superseded), and the module is complete only once a person signs this one.
    """

    kind: Literal["sign_off_raised_again"] = "sign_off_raised_again"
    found: Literal["merge", "completion"]
    subtask_id: NonEmptyStr
    attempt: Attempt
    raised: RaisedItem


class ModuleCompleted(_Event):
    """A module of the plan recorded complete, which merged alone never says (ARCH-051).

    ``subtask_id`` is the subtask that planned the module; ``declared_by`` and ``attempt`` are
    integration's subtask and its attempt that merged, whose declaration names the module.
    Written only once that attempt merged and its diff found nothing, one line per module in
    plan order, and only while every precondition of completion holds for the module.
    """

    kind: Literal["module_completed"] = "module_completed"
    subtask_id: NonEmptyStr
    declared_by: NonEmptyStr
    attempt: Attempt


def flag_cache_readings(events: Iterable[_Event]) -> tuple[FlagCache, ...]:
    """Every flag cache a run's sessions left, in the order the log holds them.

    The decomposition call's, each role session's, and each invocation of each review's
    session, whether or not the review gave a verdict.
    """
    found: list[FlagCache | None] = []
    for event in events:
        if isinstance(event, (Decomposed, SessionEnded)):
            found.append(event.flag_cache)
        elif isinstance(event, ReviewRan):
            found.extend(m.flag_cache for m in event.result.managed)
        elif isinstance(event, ReviewUnavailable):
            found.extend(m.flag_cache for m in event.managed)
    return tuple(r for r in found if r is not None)


class WriteIntended(_Event):
    """The orchestrator is about to write one node into the canonical store.

    Synced before the write, so a restart can tell its own write that landed
    without being recorded from a line it never intended, which is foreign.
    """

    kind: Literal["write_intended"] = "write_intended"
    subtask_id: NonEmptyStr
    attempt: Attempt
    node_id: NonEmptyStr
    payload_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    actor_role: NonEmptyStr
    expected_revision: Annotated[int, Field(ge=1)]


class WriteDone(_Event):
    """The intended write landed at this revision of the canonical journal."""

    kind: Literal["write_done"] = "write_done"
    subtask_id: NonEmptyStr
    attempt: Attempt
    node_id: NonEmptyStr
    revision: Annotated[int, Field(ge=1)]
    #: sha256 of the journal's bytes up to and including this revision's line, taken of bytes held
    #: to the fingerprint before it. Left out of a line written before it was recorded.
    journal_sha256: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)


class StatedValue(BaseModel):
    """One value a decision stated of a part, as a line holds it (the body's own form)."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    value: Annotated[float, Field(allow_inf_nan=False)] | int
    unit: NonEmptyStr


class StatedPart(BaseModel):
    """What a choice of have or make stated of a part, as a line holds it.

    The form of the queue's body, kept here so a line reads without the queue. Replay reads it
    back as the body and holds it to the digest the decision's own line names.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    declared: dict[str, StatedValue]
    texts: tuple[str, ...]


class PartsWriteIntended(_Event):
    """The orchestrator is about to write one node a part's decision owes, through ``declare``.

    Synced before the write, as :class:`WriteIntended` is, and belonging to no subtask: it names
    the node, the part's item, what the decision stated, the role that owns the node, the payload's
    digest and the revision it expects. Replay derives the payload from the plan and the decision
    and refuses a line that is not that derivation. ``parts`` is absent only for a withdrawal at
    level 5: a part now to be found, its declared values taken off a node an earlier round wrote.
    """

    kind: Literal["parts_write_intended"] = "parts_write_intended"
    node_id: NonEmptyStr
    item_id: NonEmptyStr
    parts: StatedPart | None = Field(default=None, exclude_if=lambda v: v is None)
    actor_role: NonEmptyStr
    payload_sha256: Sha256
    expected_revision: Annotated[int, Field(ge=1)]


class PartsWriteDone(_Event):
    """The intended parts write landed at this revision of the canonical journal."""

    kind: Literal["parts_write_done"] = "parts_write_done"
    node_id: NonEmptyStr
    revision: Annotated[int, Field(ge=1)]
    #: sha256 of the journal's bytes up to and including this revision's line, taken of bytes held
    #: to the fingerprint before it. Left out of a line written before it was recorded.
    journal_sha256: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)


class ReleasedPart(BaseModel):
    """One component as the release records it: its item, node, choice, and what it stated."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    item_id: NonEmptyStr
    node: NodeIdKey
    choice: Literal["have", "make", "find"]
    parts: StatedPart | None

    @model_validator(mode="after")
    def _only_a_part_that_is_found_states_nothing(self) -> ReleasedPart:
        if (self.parts is None) != (self.choice == "find"):
            msg = "a part states what it has or makes, and a part to find states nothing"
            raise ValueError(msg)
        return self


class PartsReleased(_Event):
    """Every part is decided and what the decisions owe is written: the run may dispatch.

    One line per run that asks, naming each component in the plan's order with the choice and
    what it stated, and the digest and length of the record a role reads (an empty list says the
    run asked and found nothing to ask). Replay derives the record from the plan and the
    decisions and refuses a line that is not it.
    """

    kind: Literal["parts_released"] = "parts_released"
    components: tuple[ReleasedPart, ...]
    record_sha256: Sha256
    record_length: Annotated[int, Field(ge=1)]


class PartsGateRan(_Event):
    """The gate judged the parts' declared values at the release, before any session.

    Belongs to no attempt, as :class:`IntegrationGateRan` does. ``base_revision`` is the
    journal's head before the first parts write, so the view's own nodes are exactly the
    declared ones; every round of the release is judged from it. It runs in the run's gate mode,
    the one the line's envelope names; under ``off`` the call is skipped and this line records
    the skip, with no result.
    """

    kind: Literal["parts_gate_ran"] = "parts_gate_ran"
    base_revision: Annotated[int, Field(ge=0)]
    result: GateResult | None

    @model_validator(mode="after")
    def _a_result_exactly_when_the_gate_runs(self) -> PartsGateRan:
        if (self.result is None) != (self.gate_mode == "off"):
            msg = "the release's gate line holds a result exactly when the gate runs"
            raise ValueError(msg)
        if self.result is not None and self.result.mode != self.gate_mode:
            msg = "the release's gate result carries the mode the line names"
            raise ValueError(msg)
        return self


class RaisedPart(BaseModel):
    """One part raised again: its new item, the component's node, and why, in plain words."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    item_id: NonEmptyStr
    node: NodeIdKey
    why: NonEmptyStr


class PartsRaisedAgain(_Event):
    """Parts the release cannot take as decided, each raised again as a new round of its item.

    ``gate``: the release's gate call blocked on the part's declared values. ``interface``: an
    interface a domain produced, joined to a declared node, holds one of its names with another
    value. The hold continues until each new item is decided.
    """

    kind: Literal["parts_raised_again"] = "parts_raised_again"
    cause: Literal["gate", "interface"]
    parts: Annotated[tuple[RaisedPart, ...], Field(min_length=1)]


class NodeFilesRepaired(_Event):
    """Node files changed behind the journal were repaired before anything read the graph.

    The session was halted for it; the store was reopened, and recovery rebuilt
    the files from the journal.
    """

    kind: Literal["node_files_repaired"] = "node_files_repaired"
    subtask_id: NonEmptyStr
    attempt: Attempt
    repaired: Annotated[int, Field(ge=0)]
    quarantined: tuple[NonEmptyStr, ...]


class EnvironmentRecorded(_Event):
    """The machine the process runs on, as the hooks depend on it: recorded, not assumed.

    Recorded by every process that drives the run, since a resume can happen on
    another machine. Where the machine cannot provide an installation the session's
    user cannot write, or a local disk for the hook state, this says so.
    """

    kind: Literal["environment_recorded"] = "environment_recorded"
    facts: InstallFacts


class InstallChecked(_Event):
    """The hooks' installation was checked against its build, or built, and how long it took.

    Checked at every run and resume before anything is spawned; the time is the
    run's, not a session's. ``entries`` is the size of the manifest it was held to.
    """

    kind: Literal["install_checked"] = "install_checked"
    path: NonEmptyStr
    action: Literal["checked", "built"]
    seconds: Annotated[float, Field(ge=0)]
    entries: Annotated[int, Field(ge=0)]
    #: Every package the installation holds, with its version, read from the installation: on the
    #: run's first such line alone, which every later command's installation is held to. Left out
    #: of every later line, and of a line written before the list was recorded, whose run is held
    #: to none, so each keeps its bytes.
    packages: Annotated[tuple[InstalledPackage, ...], Field(min_length=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class OsLayerChecked(_Event):
    """Where this process runs the run's sessions, whether the OS layer runs, and if not why.

    Recorded at every run and resume before anything is spawned. ``as_recorded`` says
    whether the state is the one the run's configuration recorded when it was set up
    (``None`` for a run recorded before that was measured); a run that moves between
    machines says so here rather than silently.
    """

    kind: Literal["os_layer_checked"] = "os_layer_checked"
    state: OsLayerState
    as_recorded: bool | None
    #: For a run that asks for ``network: none``: whether the layer here enforces it.
    #: ``False`` records "network: none requested, not enforceable here", since only the
    #: OS layer refuses a shell remote hosts. ``None`` for ``open``, and on a line written before.
    network_enforced: bool | None = None
    #: For a run that asks for ``network: none``: the TCP ports listening where the
    #: machine's loopback reaches them, at this check. The layer keeps an offline session
    #: from them; this says what was there. ``None`` for ``open``, where it was not read,
    #: and on a line written before.
    loopback_listeners: tuple[int, ...] | None = None
    #: Whether that listing was read: ``False`` when it could not be, which is never
    #: taken for "nothing listens". ``None`` for ``open``, and on a line written before.
    loopback_listeners_read: bool | None = None
    #: Where the layer is absent: ``True`` when the run's parameters allow role sessions
    #: without it, for development (``os_layer_absent: allow``), and the run goes on;
    #: ``False`` when nothing allows it, and the run is refused before any session. ``None``
    #: where the layer runs, and on a line written before.
    absent_allowed: bool | None = None


class LeftoverStopped(_Event):
    """A session a previous orchestrator left running was found and stopped.

    Killing the orchestrator does not stop its session (measured: it finished its
    whole attempt unobserved), so a new process stops it first, before anything
    else touches the worktree or the store.
    """

    kind: Literal["leftover_stopped"] = "leftover_stopped"
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    pid: Annotated[int, Field(ge=1)]
    killed: Annotated[int, Field(ge=0)]


class SessionSpawned(_Event):
    """A role session's process, recorded before it runs anything: its pid and start time.

    Written while the spawned process still waits to start the binary, so no session has run
    before the line is on disk. A resume honours a session's process record only if it
    agrees with this line; the record is a file the session's own user can write.
    """

    kind: Literal["session_spawned"] = "session_spawned"
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    pid: Annotated[int, Field(ge=1)]
    started: NonEmptyStr
    #: For a role session: the sha256 and byte length of its prompt as the dispatcher sent it,
    #: never its text. Left out of a review session's spawn, of one a dispatcher that tells no
    #: prompt spawned, and of a line written before they were recorded, so each keeps its bytes.
    prompt_sha256: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)
    prompt_bytes: Annotated[int, Field(ge=1)] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def _a_prompt_by_both_or_neither(self) -> SessionSpawned:
        if (self.prompt_sha256 is None) != (self.prompt_bytes is None):
            msg = "a spawned session's prompt is recorded by its digest and its length, or not"
            raise ValueError(msg)
        return self


class LeftoverRead(_Event):
    """What a resume read of a session a previous orchestrator left without an end.

    Its stream was sealed as read, and its usage recorded from the same bytes,
    partial if the stream holds no result. The decisions file's length closes the
    session's window.
    """

    kind: Literal["leftover_read"] = "leftover_read"
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    stopped: bool
    complete: bool
    trajectory_seal: Seal | None
    decisions_bytes: Annotated[int, Field(ge=0)] | None = None
    #: A stream that was gone is quarantined only by a person's marker: who and why. Its
    #: scan is then recorded as not made, never as one that found nothing.
    quarantine: NonEmptyStr | None = None
    scan: Literal["scanned", "unscanned (stream gone)"] = "scanned"


class WorktreeRemoved(_Event):
    """A done subtask's worktree was removed, or git refused to, and how long it took.

    Only a done subtask's (merged, its diff clean), or an escalated one's once its
    queue item was resolved. Never its branch, a session directory, the run branch or
    the store, and never forced: a refusal is recorded and the worktree left.
    """

    kind: Literal["worktree_removed"] = "worktree_removed"
    subtask_id: NonEmptyStr
    path: NonEmptyStr
    reason: Literal["done", "queue_resolved"]
    outcome: Literal["removed", "refused", "timed_out", "absent"]
    seconds: Annotated[float, Field(ge=0)]
    detail: NonEmptyStr | None


class CredentialReplaced(BaseModel):
    """A person's word that a run halted on a refused credential goes on on another secret.

    Given on the command line: the fingerprint the run drew on before, the one it draws on now,
    and who said it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    was: Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]
    now: Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]
    by: NonEmptyStr


class Resumed(_Event):
    """A process took the run over from one that stopped, at a checkpoint of the attempt.

    Whatever the previous process had started after that checkpoint is done again:
    a session is always a fresh one, never the binary's own resume.
    """

    kind: Literal["resumed"] = "resumed"
    subtask_id: NonEmptyStr
    attempt: Attempt
    point: Literal["resolve", "verify_reading", "diff"]
    #: The operator who said on the command line that the account's usage limit has reset, for a
    #: resume of a run waiting on a limit whose reset could not be read.
    limit_reset_by: NonEmptyStr | None = None
    #: The person's word that the run, halted on a refused credential, goes on on another secret:
    #: both fingerprints and who said it. From this line on the run draws on the new one.
    credential_replaced: CredentialReplaced | None = None

    @model_serializer(mode="wrap")
    def _omit_no_word(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        # Every other resume is written byte for byte as before.
        data: dict[str, Any] = handler(self)
        if self.limit_reset_by is None:
            data.pop("limit_reset_by", None)
        if self.credential_replaced is None:
            data.pop("credential_replaced", None)
        return data


Event = Annotated[
    RunStarted
    | SubtaskPlanned
    | SubtaskRemoved
    | StageEntered
    | DecisionsSealed
    | GateRan
    | GateSkipped
    | IntegrationGateRan
    | IntegrationGateSkipped
    | IntegrationEscalated
    | ReviewRan
    | ReviewUnavailable
    | ReviewSkipped
    | TokensUsed
    | SessionEnded
    | InfraRetryScheduled
    | ProposalsChecked
    | AttemptRejected
    | Merged
    | DiffChecked
    | EscalationDecided
    | Escalated
    | DecisionTaken
    | SubtaskRejected
    | SubtaskReopened
    | SubtaskRestarted
    | RestartReplanned
    | AttemptReturned
    | FollowUpEnded
    | SignOffFixEnded
    | NoFollowUpOwed
    | DispatchHeld
    | DispatchReleased
    | BuilderHeld
    | BuilderReleased
    | FindingsRecorded
    | Incident
    | IncidentResolved
    | AccountRecorded
    | AccountResolved
    | RuleApplied
    | FindsRechecked
    | Resumed
    | Decomposed
    | DecompositionRetried
    | PlanProposed
    | DesignReviewRan
    | PlanRejected
    | PartsWriteIntended
    | PartsWriteDone
    | PartsReleased
    | PartsGateRan
    | PartsRaisedAgain
    | ContractPairsPlanned
    | DesignPairsPlanned
    | ContractTested
    | IntegrationStateIssued
    | CompletionDeclared
    | DisputeRecorded
    | AssumptionStated
    | ArbitrationDecided
    | ContractRuled
    | ContractItemRaised
    | SignOffsRaised
    | SignOffRaisedAgain
    | ModuleCompleted
    | EnvironmentRecorded
    | InstallChecked
    | OsLayerChecked
    | LeftoverStopped
    | SessionSpawned
    | LeftoverRead
    | WorktreeRemoved
    | WriteIntended
    | WriteDone
    | NodeFilesRepaired
    | Halted,
    Field(discriminator="kind"),
]
_EVENT: TypeAdapter[Event] = TypeAdapter(Event)

E = TypeVar("E", bound=_Event)


def read_jsonl[T](
    path: Path | bytes, parse: Callable[[bytes], T]
) -> tuple[list[T], int, tuple[int, str] | None]:
    """Parse every complete line of ``path``, or of the bytes given in its place.

    Bytes are for a reader that opened the file itself, through a descriptor it checked,
    and must parse exactly what it read rather than reopen the file by name.

    Returns the parsed records, the byte offset where the good records end, and
    the offset and reason of the first complete line that did not parse, if any.
    A final line without its terminator is not parsed and not an error: it is a
    write that was still in progress. Reading stops at the first bad line, since
    whatever follows a record no writer of this package produced is not trusted.
    ``parse`` raises ``ValueError`` (``ValidationError`` is one) to refuse a line.
    """
    records: list[T] = []
    good_end = 0
    with path.open("rb") if isinstance(path, Path) else io.BytesIO(path) as handle:
        for raw in handle:
            if not raw.endswith(b"\n"):
                break
            try:
                records.append(parse(raw))
            except ValidationError as exc:
                return records, good_end, (good_end, first_problem(exc))
            except ValueError as exc:
                return records, good_end, (good_end, str(exc) or "the line is not a record")
            good_end += len(raw)
    return records, good_end, None


class _Context:
    """What the lines so far make legal: the check shared by the writer and replay."""

    def __init__(self) -> None:
        self.count = 0
        self.run: tuple[str, str] | None = None
        #: The run's own plan sizes, as its first line names them: every later line is read so.
        self.scale = 1
        #: Each planned subtask's role, by subtask.
        self.planned: dict[str, str] = {}

    def check(self, event: _Event) -> None:
        """Raise ``ValueError`` unless ``event`` may be the next line."""
        if event.seq != self.count:
            msg = f"sequence number {event.seq} where {self.count} comes next"
            raise ValueError(msg)
        if self.run is None:
            if not isinstance(event, RunStarted):
                msg = "the first line of a run is not its start"
                raise ValueError(msg)
        elif isinstance(event, RunStarted):
            msg = "a second start line in one run"
            raise ValueError(msg)
        elif (event.run_id, event.gate_mode) != self.run:
            msg = "the run id or the gate mode changed within one run"
            raise ValueError(msg)
        subtask = getattr(event, "subtask_id", None)
        if isinstance(event, SubtaskPlanned):
            if event.subtask_id in self.planned:
                msg = f"subtask {event.subtask_id!r} planned twice"
                raise ValueError(msg)
        elif isinstance(event, SubtaskRestarted) and any(
            minted in self.planned for minted in _successors(event)
        ):
            msg = "a restart's successor has the id of a subtask already planned"
            raise ValueError(msg)
        if (
            subtask is not None
            and not isinstance(event, SubtaskPlanned)
            and (subtask not in self.planned)
        ):
            msg = f"subtask {subtask!r} was never planned"
            raise ValueError(msg)
        mode = self.run[1] if self.run is not None else event.gate_mode
        # Under ``off`` no gate result may exist, and a gate that ran must have run in
        # the run's own mode: a pass recorded for a skipped gate is a fabricated one.
        if isinstance(event, GateRan | IntegrationGateRan) and event.result.mode != mode:
            msg = (
                f"a gate result in mode {event.result.mode!r} in a run whose gate mode is {mode!r}"
            )
            raise ValueError(msg)
        if isinstance(event, GateSkipped) and mode != "off":
            msg = f"the gate was skipped in a run whose gate mode is {mode!r}"
            raise ValueError(msg)
        # A rejected plan is skipped in any mode, naming every subtask it planned (the run's rule).
        if isinstance(event, IntegrationGateSkipped) and event.reason != "plan_rejected":
            if (event.reason == "gate_mode=off") != (mode == "off"):
                msg = (
                    f"integration skipped as {event.reason!r} in a run whose gate mode is {mode!r}"
                )
                raise ValueError(msg)
            if (event.reason == "not_all_merged") != bool(event.subtasks):
                msg = "an incomplete design names the subtasks that did not merge, and only then"
                raise ValueError(msg)

    def record(self, event: _Event) -> None:
        """Take ``event`` as the next line. Call only after :meth:`check` passed."""
        if self.run is None:
            self.run = (event.run_id, event.gate_mode)
            if isinstance(event, RunStarted):
                self.scale = event.plan_scale or 1
        if isinstance(event, SubtaskPlanned):
            self.planned[event.subtask_id] = event.assigned_role
        if isinstance(event, SubtaskRestarted):
            # Each successor is planned by the restart line, in its predecessor's role.
            self.planned[event.successor] = self.planned[event.subtask_id]
            for one in event.superseded:
                self.planned[one.successor] = self.planned[one.subtask_id]
        self.count += 1


def _successors(event: SubtaskRestarted) -> list[str]:
    """Every id a restart line plans: the module's successor, then each superseded pass's."""
    return [event.successor, *(one.successor for one in event.superseded)]


def restarted_as(held: Mapping[str, object]) -> list[tuple[str, str]]:
    """Each (old id, successor) a log line read as raw JSON plans, if it is a restart line.

    For the readers that read a log line by line without its models: a successor stands in its
    predecessor's role and directory, as :func:`planned_subtasks` gives it. Empty for any other
    line, and for a restart line whose ids are not text.
    """
    if held.get("kind") != "subtask_restarted":
        return []
    pairs = [(held.get("subtask_id"), held.get("successor"))]
    passes = held.get("superseded")
    for one in passes if isinstance(passes, list) else []:
        if isinstance(one, dict):
            pairs.append((one.get("subtask_id"), one.get("successor")))
    return [(old, new) for old, new in pairs if isinstance(old, str) and isinstance(new, str)]


def planned_subtasks(events: Iterable[Event]) -> list[SubtaskPlanned]:
    """Every subtask a log plans, in the order planned: its plan lines, then each restart's.

    A restart line plans its successors itself, each in its predecessor's role and directory
    (the rule the writer's context holds them to); each is given here as the plan line it stands
    for, numbered and timed as the restart line is, so every reader that maps a subtask to its
    role or its directory reads one list whether or not a person restarted a module.
    """
    found: list[SubtaskPlanned] = []
    by_id: dict[str, SubtaskPlanned] = {}
    for event in events:
        if isinstance(event, SubtaskPlanned):
            found.append(event)
            by_id[event.subtask_id] = event
        elif isinstance(event, SubtaskRestarted):
            pairs = [
                (event.subtask_id, event.successor, event.spec_path),
                *((one.subtask_id, one.successor, one.spec_path) for one in event.superseded),
            ]
            for old, new, spec_path in pairs:
                was = by_id.get(old)
                if was is None:
                    continue  # a log no writer made; its reader refuses it in its own terms
                line = was.model_copy(
                    update={
                        "seq": event.seq,
                        "ts": event.ts,
                        "subtask_id": new,
                        "spec_path": spec_path,
                    }
                )
                found.append(line)
                by_id[new] = line
    return found


class RecordState(Protocol):
    """Something that follows a run's lines and refuses one that cannot come next.

    The writer calls ``check`` before a line is written and ``record`` after it
    is on disk; replay calls both for every line it reads. One object doing both
    is what makes "the writer refuses what the replay refuses" true by
    construction rather than by keeping two copies of a rule in step.
    """

    def check(self, event: Event) -> None:
        """Raise ``ValueError`` unless ``event`` may be the next line."""
        ...

    def record(self, event: Event) -> None:
        """Take ``event`` as the next line."""
        ...


def _admit(context: _Context, state: RecordState | None, event: _Event) -> Event:
    """``event``, if the writer may write it next; raise ``ValueError`` if not.

    What every line is held to before it is written: its place among the lines before it, and in
    a log that follows a run state, a planning line's mark and a completion's declaring subtask
    against the role register, and the line against the state. Nothing is recorded.
    """
    if isinstance(event, ReviewUnavailable) and event.cause == "blocking_spec_defect":
        msg = "a blocked review is written as a review line, never as one with no verdict"
        raise ValueError(msg)
    context.check(event)
    if state is not None and isinstance(event, SubtaskPlanned):
        # A run's plan, held to the register as it is written, and only then: replay reads
        # the mark. An instrument's own log (a generalist review, an injected corpus) follows
        # no run, and plans an artefact of any role; the mark is no part of it.
        why = completion_mark_problem(event.assigned_role, marked=event.owns_completion is not None)
        if why is not None:
            raise ValueError(why)
    if state is not None and isinstance(event, CompletionDeclared | ModuleCompleted):
        # So is a run's completion: the subtask that declares it is of the one role the register
        # names as owning completion now. Replay reads the planning line's mark instead.
        declaring = event.subtask_id if isinstance(event, CompletionDeclared) else event.declared_by
        why = completion_owner_problem(context.planned.get(declaring))
        if why is not None:
            raise ValueError(why)
    admitted = cast("Event", event)
    if state is not None:
        state.check(admitted)
    return admitted


def require_writable(lines: Iterable[Event], state: RecordState) -> None:
    """Raise ``ValueError`` unless ``lines``, in order, may open a log that ``state`` follows.

    Each line is held to every check the writer holds a line to, as if the lines before it had
    been written, so a run whose opening any of those checks would refuse part way is refused
    before its first line. Nothing is written; ``state``, fresh, follows the lines and is the
    caller's to discard.
    """
    context = _Context()
    for line in lines:
        admitted = _admit(context, state, line)
        context.record(line)
        state.record(admitted)


def _parse_in(context: _Context, state: RecordState | None) -> Callable[[bytes], Event]:
    def parse(raw: bytes) -> Event:
        # Held to the run's own plan sizes, as its first line names them.
        with plan_scale(context.scale):
            event = _EVENT.validate_json(raw)
        context.check(event)
        if state is not None:
            state.check(event)
        context.record(event)
        if state is not None:
            state.record(event)
        return event

    return parse


def read_events(path: Path) -> list[Event]:
    """Every event in the log at ``path``, read fresh from disk by any process.

    Raises:
        CorruptEventLogError: a complete line is not a record, or does not follow
            from the lines before it.
    """
    return _events_of(Path(path), str(path))


def parse_events(data: bytes, *, log: str) -> list[Event]:
    """Every event in ``data``, an event log's bytes read by the caller; ``log`` names it.

    Raises:
        CorruptEventLogError: as :func:`read_events`.
    """
    return _events_of(data, log)


def first_install(events: Iterable[Event]) -> InstallChecked | None:
    """The run's first installation line, the one place its packages are listed; ``None`` if none.

    A list on any later line is not the run's: no command writes one there.
    """
    return next((event for event in events if isinstance(event, InstallChecked)), None)


def _events_of(source: Path | bytes, log: str) -> list[Event]:
    events, _, corrupt = read_jsonl(source, _parse_in(_Context(), None))
    if corrupt is not None:
        offset, reason = corrupt
        msg = "the run-event log holds a line this package could not have written"
        raise CorruptEventLogError(msg, log=log, offset=str(offset), reason=reason)
    return events


class EventLog:
    """The one writer of a run's event log.

    Opening reads the log back through the same checks the writer applies, drops
    an unterminated final line, and refuses a log whose complete lines do not
    follow from each other. Like the task ledger, a handle answers from what it
    has read and written: the orchestrator is the only writer.
    """

    def __init__(
        self,
        path: Path,
        *,
        run_id: str,
        gate_mode: GateMode,
        clock: Callable[[], datetime] = utc_now,
        state: RecordState | None = None,
        account: WriteAccount | None = None,
    ) -> None:
        """Open or create the log at ``path`` for ``run_id``.

        ``state``, if given, follows every line read at open and every line
        written after, and can refuse one; the loop passes its run state here.
        ``account`` is the run's write account, which names every line before it is written.

        Raises:
            CorruptEventLogError: as :func:`read_events`.
            RunConfigError: the log belongs to another run or another gate mode.
        """
        self.path = Path(path)
        self._run = (run_id, gate_mode)
        self._clock = clock
        self._context = _Context()
        self._state = state
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=True)
        events, good_end, corrupt = read_jsonl(self.path, _parse_in(self._context, state))
        if corrupt is not None:
            offset, reason = corrupt
            msg = "the run-event log holds a line this package could not have written"
            raise CorruptEventLogError(msg, log=str(self.path), offset=str(offset), reason=reason)
        if self._context.run not in (None, self._run):
            msg = "the run-event log belongs to another run or gate mode"
            raise RunConfigError(msg, log=str(self.path), run_id=run_id, gate_mode=gate_mode)
        self.torn_tail_bytes = self.path.stat().st_size - good_end
        if self.torn_tail_bytes:
            with self.path.open("r+b") as handle:
                handle.truncate(good_end)
        self._events: list[Event] = events
        #: How many lines the log held when this handle opened it: the rest are its own.
        self.read_at_open = len(events)
        self._handle = self.path.open("ab")
        #: What this handle knows of its file, held to the path before every append.
        self.held = HeldFile(self.path, self._handle.fileno(), account)

    @property
    def events(self) -> tuple[Event, ...]:
        """Every event this handle has read or written, oldest first."""
        return tuple(self._events)

    def envelope(self) -> Envelope:
        """The fields the next line carries: its sequence number, timestamp, run and mode."""
        run_id, gate_mode = self._run
        return Envelope(
            seq=len(self._events), ts=utc_stamp(self._clock()), run_id=run_id, gate_mode=gate_mode
        )

    def emit(self, kind: type[E], **fields: Any) -> E:  # noqa: ANN401 - a test's own fields
        """Build and append one event from loose fields. For tests only.

        Tests use it to write lines the log must refuse, which a typed constructor
        would not let them build. The orchestrator's own code builds each event
        with :meth:`envelope` spread in and calls :meth:`append`, so the type
        checker sees every field; the routing fence refuses this method there.
        """
        return self.append(kind(**self.envelope(), **fields))

    def append(self, event: E) -> E:
        """Append ``event``, synced to disk before returning.

        A line the replay would refuse is refused before it is written.

        Raises:
            ValueError: the event does not follow from the log, including a
                sequence number that is not the next one; or it is a review with
                no verdict carrying the legacy blocked cause, which is only read.
            RecordMovedError: the log is no longer the file this handle holds, at the size it
                wrote; nothing is written.
        """
        admitted = _admit(self._context, self._state, event)
        # A log replaced beneath this handle, or written by another, is written no more: a line
        # here would land where no path names it, or after a line this writer never wrote.
        self.held.require_current()
        payload = event.model_dump_json().encode() + b"\n"
        self.held.intend(payload)
        self._handle.write(payload)
        self._handle.flush()
        os.fsync(self._handle.fileno())
        self.held.wrote(payload)
        # Recorded only once the line is on disk, so a failed write leaves the
        # handle agreeing with the file.
        self._context.record(event)
        if self._state is not None:
            self._state.record(admitted)
        self._events.append(admitted)
        return event

    def close(self) -> None:
        """Release the file handle. Idempotent."""
        if not self._handle.closed:
            self._handle.close()
