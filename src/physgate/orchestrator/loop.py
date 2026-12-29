"""The eight-stage loop, as code (ARCH-001, ARCH-030, ARCH-031).

For each planned subtask, one at a time: resolve, spawn a fresh session, verify
its reading, check what it implemented, run the gate, run the reviewer only if
the gate result allows it, merge or reject with a templated repair instruction,
then diff the graph. After as many rejections as the run's recorded repair budget
(five, or three for a run that records none) the subtask goes to the approval
queue. An infrastructure failure retries the same attempt on the run's schedule
and never spends from the repair budget.

Nothing here asks a model anything. Every decision is read off ``RunState``,
which is rebuilt from the event log, so a killed loop resumes where its file
says it was. The gate and the reviewer are called through Protocols, and the
loop refuses to start in a gate mode that needs a gate when none is registered.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, cast

from physgate.contracts.clause import check_pair
from physgate.contracts.graph import nodes_at
from physgate.contracts.pairs import ContractError
from physgate.gate.exceptions import GateError
from physgate.orchestrator import assumptions as assumed
from physgate.orchestrator import integration_state as render
from physgate.orchestrator import merged_values
from physgate.orchestrator.accounting import (
    COMPACTION_OUTPUT_BOUND,
    UNRECONCILED_LINE,
    unreconciled_words,
)
from physgate.orchestrator.apply import ProposalRefusedError
from physgate.orchestrator.arbitration import (
    ContractConflict,
    DisputeConflict,
    Held,
    Level,
    Withdrawn,
    arbitrate,
    dispute_standing,
)
from physgate.orchestrator.budget import attempt_limit, infra_retry_delay
from physgate.orchestrator.carried import (
    CLOSING_RECORD_PATH,
    closing_record,
    ids_missing,
    shown_name,
)
from physgate.orchestrator.change_sets import change_history, integration_history
from physgate.orchestrator.common import PLANNED_ID_MAX_LENGTH, SUBTASK_PATTERN, utc_now
from physgate.orchestrator.completion import sign_off_open
from physgate.orchestrator.credentials import SECRET_VARIABLE
from physgate.orchestrator.decisions import (
    SCANNED_SOURCES,
    closing_order,
    conform_order,
    contract_choices,
    contract_consequence,
    decision_effect,
    item_consequence,
    person_order,
    scan_hits_of,
    sign_off_order,
    sign_off_reject,
    source_of,
)
from physgate.orchestrator.declaration import DECLARATION_PATH, DeclarationError
from physgate.orchestrator.decompose import contracts_of
from physgate.orchestrator.design_wait import wait_line
from physgate.orchestrator.dispute import DISPUTES_DIR, UNRECORDABLE, Dispute, disputer_problem
from physgate.orchestrator.escalation import TO_THE_QUEUE, EscalationInterface, bind
from physgate.orchestrator.escalation_state import RUBRIC_ITEM, escalation_state
from physgate.orchestrator.events import (
    LEVEL5_FRESH_REVIEWS,
    RULE,
    RULE_REASON,
    AccountRecorded,
    ArbitrationDecided,
    AssumptionStated,
    AttemptRejected,
    AttemptReturned,
    BoundValue,
    CompletionDeclared,
    ContractItemRaised,
    ContractRuled,
    ContractTested,
    ContractValue,
    CredentialReplaced,
    DecisionsSealed,
    DecisionTaken,
    Decomposed,
    DiffChecked,
    DisputeRecorded,
    Envelope,
    EnvironmentRecorded,
    Escalated,
    EscalationDecided,
    Event,
    FindingsRecorded,
    FollowUpEnded,
    GateRan,
    GateSkipped,
    Halted,
    Incident,
    IncidentCause,
    IncidentResolved,
    InfraRetryScheduled,
    IntegrationEscalated,
    IntegrationGateRan,
    IntegrationGateSkipped,
    IntegrationStateIssued,
    LeftoverRead,
    LeftoverStopped,
    Merged,
    ModuleCompleted,
    NodeFilesRepaired,
    NoFollowUpOwed,
    OsLayerChecked,
    OwedEdge,
    PartsGateRan,
    PartsRaisedAgain,
    PartsReleased,
    PartsWriteDone,
    PartsWriteIntended,
    PlanRejected,
    ProposalsChecked,
    RaisedItem,
    RaisedPart,
    ReleasedPart,
    Resumed,
    ReviewRan,
    ReviewSkipped,
    ReviewUnavailable,
    RuleApplied,
    SessionEnded,
    SessionFinding,
    SessionSpawned,
    SignOffFixEnded,
    SignOffRaisedAgain,
    SignOffsRaised,
    Stage,
    StageEntered,
    StatedPart,
    SubtaskRejected,
    SubtaskReopened,
    SubtaskRestarted,
    TokensUsed,
    WorktreeRemoved,
    WriteDone,
    WriteIntended,
    blocked_refused_words,
    completion_mark_problem,
    completion_owner_problem,
    start_unrecorded_words,
)
from physgate.orchestrator.exceptions import (
    CorruptEventLogError,
    EscalationBackendError,
    GateNotRegisteredError,
    GitError,
    HeldOutExposedError,
    LimitNotResetError,
    MergeConflictError,
    MergeRefusedError,
    OrchestratorError,
    QueueError,
    QueueItemMismatchError,
    ReviewerNotRegisteredError,
    ReviewUnavailableError,
    RunStateError,
    StoreRefusalError,
    TrajectoryTamperedError,
    UnreconciledError,
    WorktreeMisplacedError,
)
from physgate.orchestrator.follow_up import follow_up_order, owed
from physgate.orchestrator.followed import FollowedInterface
from physgate.orchestrator.held_records import record_change, second_names, unaccounted
from physgate.orchestrator.integration_state import issued_state
from physgate.orchestrator.invocation import TRAFFIC_ALLOWED_VERSIONS
from physgate.orchestrator.managed import (
    LimitsSeen,
    ObservedTraffic,
    SessionManaged,
    UnshowableKeyError,
    policy_diff,
    policy_limits_change,
    policy_limits_unjudged,
    read_limits,
    session_limits,
    stricter_only,
    traffic_change,
)
from physgate.orchestrator.merge import MODULE_FILE_BYTES, merge_message
from physgate.orchestrator.parts_write import (
    TakenPart,
    blocked_parts,
    contradictions,
    parts_record,
    parts_writes,
    release_artefact,
    unlanded_declared,
)
from physgate.orchestrator.ports import (
    HOOK_LOG_UNREAD,
    ChangeCheck,
    ChangeChecker,
    Dispatcher,
    GraphPort,
    Leftover,
    MaterialCheck,
    Merger,
    RecordsSpawns,
    RemovesLeftCredentials,
    SessionKind,
    SessionReport,
    SessionRequest,
    TellsPromptsSent,
)
from physgate.orchestrator.protocols import (
    REJECTING_RESULTS,
    Artefact,
    AssumptionClass,
    AttemptScope,
    DisputeWithdrawn,
    Gate,
    GateResult,
    IntegrationArtefact,
    IssuedSpec,
    IssuedState,
    PersonOrder,
    QuantityRef,
    ReturnedPlain,
    Reviewer,
    ReviewResult,
    SessionTrajectory,
    StatedAssumption,
    UnjudgedAttempt,
    UnreconciledAccount,
    require_mode,
    require_separate_models,
)
from physgate.orchestrator.queue import (
    INTEGRATION,
    MAX_ITEM_ASSUMPTIONS,
    EarlierDecision,
    EarlierRound,
    ItemConsequence,
    PartsBody,
    QueueItem,
    QueueResolution,
    QueueSource,
    QueueView,
    arbitration_item,
    contract_item,
    decided_item,
    decisions_file_bytes,
    escalation_item,
    held_windows_of,
    integration_item,
    item_id_for,
    parts_sha256,
    raised_again_id,
    read_queue,
    round_stream,
    sign_off_consequence,
    sign_off_item,
    sign_off_item_id,
    stream_parts,
    unavailable_item,
    whole_lines,
    within,
)
from physgate.orchestrator.record import PlanEntry, RunRecord
from physgate.orchestrator.repair import (
    Finding,
    arbitration_value_instruction,
    limit_instruction,
    repair_instruction,
    with_standing,
)
from physgate.orchestrator.replay import (
    AttemptState,
    Step,
    SubtaskState,
    at_a_boundary,
    following_up,
    recorded_implementer,
    replay,
    require_mergeable,
    why_not_merged,
)
from physgate.orchestrator.restart_rules import chain, order_at, rejected_assumptions
from physgate.orchestrator.restart_rules import shown as quoted_note
from physgate.orchestrator.restart_rules import shown_name as shown_person
from physgate.orchestrator.review_root_record import run_limits
from physgate.orchestrator.run_config import RunConfig, os_layer_refusal
from physgate.orchestrator.sign_off import (
    Bound,
    SignOffReject,
    bound_set,
    quantities_of,
    shown,
    values_sha256,
    values_text,
)
from physgate.orchestrator.trajectory import read_sealed
from physgate.orchestrator.usage_limit import (
    UsageLimit,
    held_at,
    resume_after,
    resume_refusal,
)
from physgate.orchestrator.wait_cycle import held_on, items_open
from physgate.reviewers.packet import fits_one_read, indicator_scan_runs, person_order_text
from physgate.reviewers.scan import (
    REFUSED_NAMES,
    REFUSED_WRITE,
    ScanHit,
    ScanUnreadableError,
    judged_attempts,
)
from physgate.roles import dispatchable, owners_of, require_registered
from physgate.series.reader import attempt_records
from physgate.series.seal import (
    OVERFLOW_NAME,
    AttemptBytecode,
    AttemptDiscard,
    AttemptRecord,
    AttemptScratch,
    AttemptSeries,
    SeriesCheck,
)
from physgate.state.exceptions import DesignStateError, JournalChangedError, StoreStaleError
from physgate.state.held_file import HeldFile
from physgate.state.protocol import REJECT_CROSS_ROLE
from physgate.state.schema import REJECT_DECLARED_FIXED, REJECT_DECLARED_FORGED, Node, validate_node
from physgate.state.store import (
    JournalLine,
    journal_fingerprint,
    payload_digest,
    require_fingerprint,
)

UNREAD = (
    "The session ended without completing its required reading, so nothing it "
    "produced is considered."
)


def attempt_before(sub: SubtaskState, attempt: int) -> AttemptState | None:
    """The attempt of ``sub`` just before ``attempt``, or ``None`` if it was the first."""
    return next((a for a in reversed(sub.attempts) if a.number < attempt), None)


def standing_attempt(sub: SubtaskState, attempt: int, *, past_orders: bool = False) -> int:
    """The attempt whose instruction still stands at ``attempt``: itself, or an earlier one.

    An attempt whose session met its own limit answered nothing it was told, so what it was told
    stands for the next, back over every such attempt in a row. A person's order after one is a
    new instruction, and ends the row; with ``past_orders`` it does not, for what the order's
    own instruction quotes below it.
    """
    while (before := attempt_before(sub, attempt)) is not None:
        spent = before.rejected is not None and before.rejected.finding.source == "session_limit"
        if not spent or (before.person_rejected is not None and not past_orders):
            break
        attempt = before.number
    return attempt


def run_head_of(events: Sequence[Event]) -> str | None:
    """The run branch's head as the log records it: its last merge or restart, or its start."""
    head: str | None = None
    for event in events:
        if isinstance(event, Decomposed):
            head = event.spec_commit
        elif isinstance(event, Merged):
            head = event.merge_commit
        elif isinstance(event, SubtaskRestarted):
            head = event.commit  # the restart's specifications, on top of the head before
    return head


def require_gate(config: RunConfig, gate: Gate | None) -> None:
    """Refuse a run whose gate mode needs a gate, with none registered.

    Raises:
        GateNotRegisteredError: the gate mode is ``on`` or ``observe`` and no gate
            is registered. There is no pass-through gate to fall back on.
    """
    if config.gate_mode != "off" and gate is None:
        msg = (
            f"the gate stage cannot pass: gate mode is {config.gate_mode!r} and no gate is "
            "registered"
        )
        raise GateNotRegisteredError(msg, gate_mode=config.gate_mode)


def escalation_for(config: RunConfig) -> EscalationInterface:
    """The escalation interface over the backend the run names, through the register.

    Raises:
        EscalationBackendError: the run names no backend, or the register will not bind it.
    """
    if config.escalation_backend is None:
        msg = "the run names no escalation backend; a run recorded without one is not driven"
        raise EscalationBackendError(msg, run_id=config.run_id)
    return bind(config.escalation_backend)


def require_binding(config: RunConfig, escalation: EscalationInterface) -> None:
    """Refuse a run asked through any interface but the one over the backend it names.

    One check covers a run that names none (recorded before the interface existed): an
    interface always asks a backend with a name, so it never matches none.

    Raises:
        EscalationBackendError: the interface asks a backend other than the one the run
            names, or the run names none.
    """
    if escalation.backend_id != config.escalation_backend:
        msg = "the escalation interface asks another backend than the one the run names"
        raise EscalationBackendError(
            msg, named=str(config.escalation_backend), asked=escalation.backend_id
        )


def refuse_unregistered(
    config: RunConfig, gate: Gate | None, reviewers: Mapping[str, Reviewer]
) -> None:
    """Refuse a run that could not dispatch, gate or review as configured.

    Raises:
        RoleNotRegisteredError: the run names a role the role register does not hold.
        GateNotRegisteredError: the gate mode is ``on`` or ``observe`` and no gate
            is registered. There is no pass-through gate to fall back on.
        ReviewerNotRegisteredError: a role has no reviewer, or its reviewer is not on
            the model string the run pinned for it.
    """
    require_registered(config.models.roles)
    require_gate(config, gate)
    for role, implementer in config.models.roles.items():
        reviewer = reviewers.get(role)
        pinned = config.models.reviewers.get(role)
        if reviewer is None or pinned is None or reviewer.model != pinned:
            msg = "every role needs a registered reviewer on its pinned model string"
            raise ReviewerNotRegisteredError(msg, role=role, pinned=str(pinned))
        require_separate_models(implementer=implementer, reviewer=reviewer.model)


#: Which of a resume's leftover findings names its one halt, first found first: a stream something
#: else wrote, then an exposure, then reviewer material, then a stream set aside; then, last, what a
#: session taken up after its own end showed beside its stream: a refused placeholder, other policy
#: limits, a possible abort, an unverified reaping. Last, a session stopped before its first hook,
#: which alone a person may release: beside any other finding it never names the halt.
LEFTOVER_HALTS: tuple[IncidentCause, ...] = (
    "trajectory_tampered",
    "account_unreconciled",
    "held_out_read",
    "review_material_read",
    "stream_quarantined",
    "placeholder_refused",
    "managed_settings_changed",
    "os_layer_aborted",
    "reaper_unverified",
    "run_records_changed",
    "start_unrecorded",
    "foreign_journal_line",
)


def _unjudged(report: SessionReport) -> str | None:
    """Why a session's missing policy limits are recorded and not judged, if they are."""
    return policy_limits_unjudged(
        report.end, answered=report.model_answered, now=report.policy_limits_sha256
    )


def _rewritten_journal(who: str) -> str:
    """The detail of a rewritten journal: what the sentinel of ``who`` found, and what to do.

    The sentinel compares the journal with what it held at the check before: its bytes, its file
    and its one name. It cannot tell what changed them, and the words say so.
    """
    return (
        f"{who}: a check of the graph journal (journal.jsonl in the run's store) found that it no "
        "longer holds what it held earlier in the session: its earlier lines were changed or "
        "cut, or its file was replaced, given a second name or could not be read. The check does "
        "not say what made the change. The journal was not put back, and nothing of the session "
        "is taken. No command releases the run from this: compare the journal with a copy from "
        "before the session, if there is one, and start a new run from the plan"
    )


def _changed_journal(found: str) -> str:
    """The detail of a journal the run's own fingerprint does not fit: ``found``, and what to do."""
    return (
        f"{found}. The run holds it (journal.jsonl in the run's store) to what it held "
        "earlier. This does not say when or how that came about. The journal was not put back. "
        "No command releases the run from this: compare the journal with a "
        "copy, if there is one, and start a new run from the plan"
    )


def _possible_abort(session_id: str, tool_uses: tuple[str, ...]) -> str:
    """The detail of a possible abort: the results of a session that carry bubblewrap's line."""
    return (
        f"possible abort: {len(tool_uses)} result(s) of session {session_id} carry bubblewrap's "
        f"own line, which the command may have printed itself: {', '.join(tool_uses)}"
    )


def _unverified_reaping(session_id: str, commands: tuple[str, ...]) -> str:
    """The detail of an unverified reaping: the commands whose reaper's done line was cut off.

    Where the hook layer's log could not be read, that is said on its own: no command of the
    session's is then taken as heard from.
    """
    unread = [why for why in commands if why.startswith(HOOK_LOG_UNREAD)]
    cut = [command for command in commands if not command.startswith(HOOK_LOG_UNREAD)]
    said = (
        [
            f"{len(cut)} shell command(s) of session {session_id} gave output longer than Claude "
            f"Code keeps, so the survivor reaper's done line could not be read: {'; '.join(cut)}"
        ]
        if cut
        else []
    )
    said += (
        [
            f"for session {session_id}, {'; '.join(unread)}, so no shell command's survivor reaper "
            "is taken as heard from"
        ]
        if unread
        else []
    )
    return "; ".join(said)


#: What the integration item names of a review is a reviewer's output, read back from the log: each
#: value is held to the pattern it has where it is written, or a placeholder stands in its place.
_ITEM = re.compile(RUBRIC_ITEM)
_CRITERION = re.compile(r"[0-9]{1,6}")
_CHECK = re.compile(r"[a-z][a-z0-9_]{0,63}")
REFUSED_RUBRIC_ITEM = "(a rubric item id the rubric's id pattern refuses)"
REFUSED_CRITERION = "(a criterion the specification's numbering refuses)"
REFUSED_CHECK = "(a check name the gate's names refuse)"
#: How many of one list the item names before it counts the rest, and its longest account.
LISTED_AT_MOST = 8
TOLD_AT_MOST = 4_000


def _listed(values: list[str]) -> str:
    left = len(values) - LISTED_AT_MOST
    return ", ".join(values[:LISTED_AT_MOST]) + (f", and {left} more left out" if left > 0 else "")


def _as_listed(scan: tuple[ScanHit, ...], item: QueueItem) -> tuple[ScanHit, ...]:
    """The scan's hits in the form the item lists them: unmarked on an item listed before marks.

    An item listed before hits named their attempt was written with every hit unmarked. The hits
    themselves are compared whole all the same; only the mark an item written before could not
    carry is left off, so such an item is taken as it was listed. An item with some hits marked
    and some not is not one any writer wrote, and is rebuilt marked.
    """
    listed = item.consequence.scan_hits if item.consequence is not None else ()
    if listed and all(hit.attempt is None for hit in listed):
        # Written before, too, every refused call was named a write, whatever the call was.
        return tuple(
            hit.model_copy(
                update={
                    "attempt": None,
                    "what": REFUSED_WRITE if hit.what in REFUSED_NAMES else hit.what,
                }
            )
            for hit in scan
        )
    return scan


def _account(told: list[str]) -> str:
    """Each module's account, in order, as long as the whole stays within its cap; then a count."""
    kept = [one for k, one in enumerate(told) if len("; ".join(told[: k + 1])) <= TOLD_AT_MOST]
    left = len(told) - len(kept)
    return (
        "Sizing's closing pass changed values nodes of these modules depend on: "
        f"{'; '.join(kept)}{f'; and {left} more modules left out' if left else ''}."
    )


def _follow_up_end(now: AttemptState | None, sub: SubtaskState, *, budget: int) -> str:
    """How a module's follow-up ended, in the record's structured fields; ``now`` is its attempt.

    With none written, why none was owed, as the closing pass's candidates rule it out: the module
    merged on its fix; its one fix after a rejected sign-off ended unmerged, so its earlier merge
    stands; it is at the last attempt number; or its order no read shows whole.
    """
    if now is None:
        last = sub.attempts[-1] if sub.attempts else None
        if any(attempt.fix for attempt in sub.attempts):
            return "none owed: it merged on its fix"
        if sub.sign_off_fixed is not None and last is not None and last.merged is None:
            return (
                "none owed: its one fix after a rejected sign-off ended without a merge, and its "
                "earlier merge stands"
            )
        if last is not None and last.number >= attempt_limit(budget):
            return (
                "none owed: it is at the last attempt number, with no attempt left to reopen it at"
            )
        return "none owed: its order is longer than its reviewer can read whole"
    if now.merged is not None:
        return f"its follow-up merged at attempt {now.number}"
    said = [f"its follow-up ended {why_not_merged(now)}"]  # one of its enum's words, by code
    held = render.held
    if isinstance(now.gate, GateRan) and now.gate.result.verdict == "fail":
        check = now.gate.result.failing_check or ""
        said.append(f"gate check {held(check, _CHECK, 64, REFUSED_CHECK)}")
    review = now.review.result if now.review is not None else None
    if review is not None:
        failing = [
            f"{held(i.item, _ITEM, 16, REFUSED_RUBRIC_ITEM)} ({i.result})"
            for i in review.items
            if i.result in REJECTING_RESULTS
        ]
        blocking = [
            f"criterion {held(c.criterion, _CRITERION, 6, REFUSED_CRITERION)}"
            for c in review.criteria
            if c.defect and c.defect.blocking
        ]
        blocking += [
            f"item {held(d.item, _ITEM, 16, REFUSED_RUBRIC_ITEM)}"
            for d in review.spec_defects
            if d.blocking and d.item
        ]
        said += [f"failing items {_listed(failing)}"] if failing else []
        said += [f"blocking {_listed(blocking)}"] if blocking else []
    return "; ".join(said)


#: How the follow-ups on a record may have been read when they were written, today's rule first:
#: whether the last closing pass counted alone, and whether an edge dropped earlier was owed.
_OWED_READINGS = ((False, True), (True, True), (True, False))


class Loop:
    """One run's loop, over the run directory's event log, ledger and queue."""

    def __init__(
        self,
        *,
        config: RunConfig,
        run_dir: Path,
        gate: Gate | None,
        reviewers: Mapping[str, Reviewer],
        dispatcher: Dispatcher,
        changes: ChangeChecker,
        merger: Merger,
        graph: GraphPort,
        escalation: EscalationInterface,
        material: MaterialCheck,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        """Open the run in ``run_dir``, replaying whatever its log already holds.

        Raises:
            GateNotRegisteredError, ReviewerNotRegisteredError: see
                :func:`refuse_unregistered`.
            RunConfigError: the run directory holds another configuration, or a log
                with no configuration.
            EscalationBackendError: see :func:`require_binding`.

        ``material`` holds the text a person's decision sends to a role session to the canaries
        of material no session may read, before the session is spawned (ARCH-133).
        """
        refuse_unregistered(config, gate, reviewers)
        require_binding(config, escalation)
        self.config = config
        self.run_dir = Path(run_dir)
        self._gate = gate
        self._reviewers = reviewers
        # A review session's spawn goes on the record as a role session's does: a resume holds
        # a review's process record to it too.
        for reviewer in reviewers.values():
            if isinstance(reviewer, RecordsSpawns):
                reviewer.record_spawns(self._spawned)
        self._dispatcher = dispatcher
        self._changes = changes
        self._merger = merger
        self._graph = graph
        self._escalation = escalation
        self._material = material
        self._sleep = sleep
        #: The figures of each unreconciled account found, by the incident's words for it: the
        #: lone incident carries them, for a person's resolution to be bound to.
        self._figures: dict[str, UnreconciledAccount] = {}
        #: Who saw each lone change of policy limits found, by the incident's words for it.
        self._limits: dict[str, LimitsSeen] = {}
        self._clock = clock
        self._appends: tuple[str, ...] = ()
        #: The journal's fingerprint as this process last accounted for it, with its revision.
        self._settled: tuple[int, str] | None = None
        #: The items the operator confirms on this resume, and who; none on a plain run.
        self._confirm: tuple[frozenset[str], str | None] = (frozenset(), None)
        #: Whether this process has recorded the environment its sessions run in.
        self._environment_recorded = False
        self._follow_ups_checked = False  # held to the journal once in this process
        #: The last line the wait-line guard saw written and the signatures of the hold and
        #: release lines of the streak it ends (:meth:`_wait_line`).
        self._wait_streak: tuple[int, set[str]] = (-1, set())
        self.record = RunRecord(config, self.run_dir, clock=clock)
        self.state = self.record.state
        self.log = self.record.log
        self.ledger = self.record.ledger
        self.queue = self.record.queue

    def close(self) -> None:
        """Release every file handle."""
        self.record.close()

    def _emit(self, event: Event) -> None:
        self.record.emit(event)

    def _env(self) -> Envelope:
        return self.record.log.envelope()

    # -- the run's life -------------------------------------------------------------

    def start(self, plan: Sequence[PlanEntry]) -> None:
        """Record the configuration and the plan, with no decomposition call.

        What the decomposition step does is :meth:`RunRecord.start` with the call;
        this is the same without one, for a plan given directly.
        """
        self.record.start(plan)

    def remove(self, subtask_id: str, reason: str) -> None:
        """Take a subtask not yet dispatched out of the plan; its id stays visible."""
        self.record.remove(subtask_id, reason)

    def run(self) -> Step:
        """Drive the plan until it is done or the run halts.

        Raises:
            RunStateError: a previous process left the run mid-attempt; resume it; or this
                process recorded no OS layer, and the run acts on queue decisions or does not
                allow the layer's absence.
        """
        with self._no_credential_left():
            self._require_os_layer()
        if self._took_an_owed_halt():
            return self._drive()
        if self.state.halted is None and self.state.interrupted() is not None:
            msg = "the run was interrupted mid-attempt; resume it instead"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        if self.state.halted is None and not self._journal_clean():
            return self.state.next_step()
        return self._drive()

    @contextlib.contextmanager
    def _no_credential_left(self) -> Iterator[None]:
        """Remove the credential files of sessions that no longer run, where a check here refuses.

        These checks come before the left-over sessions are stopped, which removes them; a run
        refused here each time would keep them on disk. A session that still runs keeps its own:
        nothing is stopped here, and nothing else is written.
        """
        try:
            yield
        except OrchestratorError as exc:
            if isinstance(self._dispatcher, RemovesLeftCredentials):
                left = self._dispatcher.remove_left_credentials()
                if left:
                    exc.context["credentials_left"] = ", ".join(left)
            raise

    def _require_credential_refused(self) -> None:
        """Refuse a person's word of a replaced credential for a run that is not halted on one.

        Raises:
            RunStateError: as above, or the halt names no attempt to resume.
        """
        halted = self.state.halted
        if halted is None or halted.reason != "credential_refused":
            msg = "a credential is replaced only for a run halted on a refused credential"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        if self.state.interrupted() is None:
            # The word is recorded on the attempt's resume: with none to name, nothing would
            # say from where on the run drew on the new secret.
            msg = "the run halted on a refused credential names no attempt to resume"
            raise RunStateError(msg, run_dir=str(self.run_dir))

    def _took_an_owed_halt(self) -> bool:
        """Take the halt the record owes, then stop the leftovers; whether one was owed.

        First, before the leftovers' lines: replay takes nothing but its incidents and its halt
        while they are owed, and a check of this process's own would find again what the record
        already holds and write a second incident. The leftovers are stopped either way.
        """
        owed = self.state.halt_owed()
        if owed:
            self._owed_halt()
        self._stop_leftovers()
        return owed

    def resume(
        self,
        *,
        confirm: Sequence[str] = (),
        confirmed_by: str | None = None,
        limit_reset_by: str | None = None,
        credential_replaced: CredentialReplaced | None = None,
    ) -> Step:
        """Take over a run a previous process left, then drive it.

        The interrupted attempt restarts at its checkpoint with a fresh session,
        never the binary's own resume, and keeps its attempt number. One whose merge had begun
        writing is merged as decided instead, with no ``Resumed`` line (:meth:`_merge_begun`).
        A run halted
        because its infrastructure retries ran out continues the same attempt with
        a fresh schedule. A run halted on the account's usage limit goes on only after its
        reset (:meth:`_limit_reset`), exactly where it stopped: the same attempt, and the
        review it owed still owed.

        Every leftover session is stopped and its stream read before anything else, so no
        decision is taken before every stream a previous process left has been read. ``confirm``
        names items whose decision is held because it was written while a session ran without
        the OS layer; ``confirmed_by`` is the operator who confirms them on the command line
        (ARCH-133). Only then does such a decision act. ``credential_replaced`` is a person's
        word that a run halted on a refused credential goes on on another secret: recorded on the
        ``Resumed`` that follows, and refused for any other run. ``limit_reset_by`` is the operator
        who says on the command line that the account's usage limit has reset, where its reset could
        not be read. It is recorded on the ``Resumed`` that follows; a resume that stops early
        for another reason resumes nothing, so nothing is recorded, and the word is given again
        on the resume that goes on.

        Raises:
            LimitNotResetError: the run waits for the account's usage limit and may not go on
                yet; nothing is stopped, written or started.
            RunStateError: the run halted for an incident, which a person resolves where a
                command does (none does a ``foreign_journal_line``); or it halted
                with no attempt in progress to take over; or an item
                to confirm has no held decision, or the run acts on no decision at all; or this
                process recorded no OS layer, and the run acts on queue decisions or does not
                allow the layer's absence.
        """
        with self._no_credential_left():
            limit_word = self._limit_reset(limit_reset_by)
            if credential_replaced is not None:
                self._require_credential_refused()
            self._require_os_layer()
        if self._took_an_owed_halt():
            return self._drive()
        halted = self.state.halted
        if halted is not None and not self.state.halt_resumable():
            if halted.reason == "disk_full":
                msg = (
                    "the run halted for disk_full, and that halt is final: no command lifts it; "
                    "free the space and start a new run from the plan"
                )
            elif any(one.cause == "foreign_journal_line" for one in self.state.open_incidents):
                # Alone or beside another: the command that resolves an incident refuses both.
                msg = (
                    f"the run halted for {halted.reason}, and that halt is final: no command lifts "
                    "a foreign_journal_line incident; read what it says of the graph journal and "
                    "start a new run from the plan"
                )
            else:
                msg = (
                    f"the run halted for {halted.reason}; a person resolves that before any resume"
                )
            raise RunStateError(msg, run_dir=str(self.run_dir), detail=halted.detail)
        self._require_confirmable(confirm, confirmed_by)
        self._confirm = (frozenset(confirm), confirmed_by)
        if not self._journal_clean():
            return self.state.next_step()
        sub = self.state.interrupted()
        now_changes = sub.attempts[-1].changes if sub is not None and sub.attempts else None
        pending = (
            now_changes.checked_commit
            if sub is not None and now_changes is not None and sub.attempts[-1].merged is None
            else None
        )
        approving = self._approved_unmerged()
        if sub is None and approving is not None:
            # A person's approve taken and not yet recorded as merged: a merge of exactly its
            # commit may have landed before the process died, and is where the run left the branch.
            sub, pending = approving
        if not self._run_branch_holds(sub.plan.subtask_id if sub else None, pending):
            return self.state.next_step()
        if sub is not None and self.state.interrupted() is None:
            sub = None
        if sub is not None and self._merge_begun(sub):
            now = sub.attempts[-1]
            try:
                if self._merge_attempt(sub.plan.subtask_id, now.number):
                    self._diff(sub.plan.subtask_id, now.number)
            except JournalChangedError as exc:
                self._incident(sub.plan.subtask_id, "foreign_journal_line", str(exc))
                return self.state.next_step()
        elif sub is not None:
            now = sub.attempts[-1]
            self._emit(
                Resumed(
                    **self._env(),
                    subtask_id=sub.plan.subtask_id,
                    attempt=now.number,
                    point=self.state.resume_point(now),
                    limit_reset_by=limit_word,
                    credential_replaced=credential_replaced,
                )
            )
        elif (merge := self.state.halted_at_a_sign_off_line()) is not None:
            # A halt between a clean merge's diff and its sign-off line: no attempt is in
            # progress to take over, so the resume names that merge at its diff, and the line
            # it owes, or the graph's raise, is written next (:meth:`_raise_owed_at_start`).
            self._emit(
                Resumed(
                    **self._env(),
                    subtask_id=merge[0],
                    attempt=merge[1],
                    point="diff",
                    limit_reset_by=limit_word,
                )
            )
        elif self.state.halted is not None:
            # No attempt is in progress and no sign-off line is owed: no line this record holds
            # could lift the halt, so the command says so and never ends as if it had resumed.
            msg = "the run is halted with no attempt in progress, so there is nothing to resume"
            raise RunStateError(msg, run_dir=str(self.run_dir), detail=self.state.halted.detail)
        return self._drive()

    def _limit_reset(self, limit_reset_by: str | None) -> str | None:
        """Refuse a resume of a run waiting for the usage limit before it may go on.

        Before anything is stopped, written or started. Returns the operator's word to record
        on the resume, for a run halted on the limit; ``None`` for any other run.

        Raises:
            LimitNotResetError: the run waits, and its reset has not come (see
                :func:`~physgate.orchestrator.usage_limit.resume_refusal`).
        """
        halted = self.state.halted
        if halted is None or halted.reason != "usage_limit":
            return None
        why = resume_refusal(
            halted.ts, halted.usage_limit, self._clock(), limit_reset=limit_reset_by is not None
        )
        if why is not None:
            raise LimitNotResetError(
                why,
                run_dir=str(self.run_dir),
                resume_after=resume_after(halted.ts, halted.usage_limit),
            )
        return limit_reset_by

    def _require_os_layer(self) -> None:
        """Refuse to drive a run whose role sessions would run without the OS layer here.

        Without the layer a role session's shell is bounded by the text hooks alone, so a run
        runs nothing where it is absent unless its parameters allow that, for development, and a
        run that acts on decisions never does (ARCH-091, ARCH-133); the check is
        :func:`os_layer_refusal`, the one a new run's configuration was held to. Read from the
        layer's record this process wrote before driving; none recorded is refused like one
        absent, so a missing check never reads as a present layer. Checked before anything is
        stopped, read or taken.

        Raises:
            RunStateError: as above.
        """
        checked = [e for e in self.log.events if isinstance(e, OsLayerChecked)]
        why = os_layer_refusal(self.config, checked[-1].state if checked else None)
        if why is not None:
            raise RunStateError(why, run_dir=str(self.run_dir))

    def _approved_unmerged(self) -> tuple[SubtaskState, str] | None:
        """The subtask an approve is merging and the commit it merges, if one is not merged yet."""
        for subtask_id in self.state.order:
            sub = self.state.subtasks[subtask_id]
            now = sub.attempts[-1] if sub.attempts else None
            if now is not None and now.approved is not None and now.merged is None:
                commit = now.approved.attempt_commit
                if commit is not None:
                    return sub, commit
        return None

    def _merge_begun(self, sub: SubtaskState) -> bool:
        """Whether the attempt a process left was decided for a merge that had begun writing.

        Its gate result and its review's pass are on the record and at least one of its nodes is
        in the store, which takes none back. Judged again, a review could reject it and leave its
        nodes in the design, and its change check would follow no interface, since the store
        already holds the values. So its merge is finished from the record, as an approve's is
        (:meth:`_merge_attempt`, with every check a merge is held to). Never in a halted run, and
        an attempt with nothing in the store is judged again.
        """
        now = sub.attempts[-1]
        return self.state.halted is None and bool(now.applied) and self.state.mergeable(now)

    def _require_confirmable(self, confirm: Sequence[str], confirmed_by: str | None) -> None:
        """Refuse a confirmation the run cannot take: of nothing held, or in a run that records.

        Checked before anything is taken, so a refusal leaves the run as it was.

        Raises:
            RunStateError: as above, or a confirmation with no operator named.
        """
        if not confirm:
            return
        if self.config.queue_decisions != "act" and not set(confirm) <= set(
            self.state.contract_items
        ):
            # A run that records only confirms nothing but a contract item's held decision, which
            # a completion waits on there too.
            msg = "the run only records decisions; nothing is confirmed in it"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        if not confirmed_by:
            msg = "a confirmation names the operator who makes it"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        self.queue.refresh()
        # Judged on the file as every take reads it: one read, its seals held first.
        data = decisions_file_bytes(self.run_dir)
        if not self._decisions_as_sealed(data):
            msg = "the decisions file was rewritten beneath a session; the run halts on it"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        view = read_queue(self.run_dir, decisions=data)
        held = self._held_windows()
        offsets = {decision.item_id: offset for offset, decision in view.decisions}
        for item_id in confirm:
            earlier = self.state.taken.get(item_id)
            if earlier is not None:
                ok = earlier.why_not == "held_os_layer_off" and item_id not in self.state.confirmed
            else:
                offset = offsets.get(item_id)
                ok = offset is not None and within(offset, held)
            if not ok:
                msg = "a confirmation is of a held decision, and this item's decision is not held"
                raise RunStateError(msg, item=item_id)

    def _expected_run_head(self) -> str | None:
        """Where the run last left its branch: its last recorded merge, or its start."""
        return run_head_of(self.log.events)

    def _run_branch_holds(self, subtask_id: str | None, pending: str | None) -> bool:
        """The run branch is where the run left it; otherwise an incident.

        Checked before every merge and at every resume. A session's user can move
        the ref as the same user; the hook layer refuses and puts back what it can
        see, and this sees the rest, ``packed-refs`` included.
        """
        expected = self._expected_run_head()
        if expected is None:
            return True
        moved = self._merger.run_branch_moved(expected, pending)
        if moved is None:
            return True
        self._incident(subtask_id, "run_branch_moved", moved)
        return False

    def _decisions_bytes(self) -> int:
        path = self.queue.decisions_path
        return path.stat().st_size if path.exists() else 0

    def _spawned(self, session_id: str, pid: int, started: str) -> None:
        """Record a role session's process before it runs anything: what a resume holds it to.

        A role session's line also holds the digest and length of the prompt it was sent, where
        the dispatcher tells them; a review session's holds neither.
        """
        sent = (
            self._dispatcher.prompt_sent(session_id)
            if isinstance(self._dispatcher, TellsPromptsSent)
            else None
        )
        self._emit(
            SessionSpawned(
                **self._env(),
                session_id=session_id,
                pid=pid,
                started=started,
                prompt_sha256=None if sent is None else sent[0],
                prompt_bytes=None if sent is None else sent[1],
            )
        )

    def _stop_leftovers(self) -> None:
        """Stop what a previous process left running, before anything reads or writes.

        The dispatcher ends the leftovers once what they showed is on the record, before any of
        their own lines, so a process killed before that finds them again. Two
        or more findings are one findings line first, then each leftover's lines, then each
        incident and one halt; a lone finding is its incident first, then the lines and the halt.
        In order: every exposure, reviewer material and set-aside stream, leftover by leftover,
        then every tampered stream, then what each session taken up after its own end showed beside
        its stream. The halt is the first cause :data:`LEFTOVER_HALTS` names.
        """
        if not self.log.events:
            return
        every = self._dispatcher.stop_leftovers()
        # What a session already on the record with its findings showed is not found twice: only
        # what it spent is written, with the rest of the lines below.
        leftovers = [left for left in every if not left.recorded]
        found: list[tuple[IncidentCause, str]] = []
        for left in leftovers:
            sid = left.session_id
            if left.held_out_seen is not None:
                # As at a normal session end: the tier counts as exposed (ARCH-141), and the
                # exposure is recorded whatever else the resume finds. The canary is not.
                found.append(("held_out_read", f"held-out material in the stream of leftover "
                              f"session {sid}"))  # fmt: skip
            if left.review_material_seen is not None:
                # A role session that read what only its reviewer reads, found at the resume as
                # at a normal session end. The canary is not recorded.
                found.append(("review_material_read", f"reviewer material in the stream of "
                              f"leftover session {sid}"))  # fmt: skip
            if left.quarantine is not None:
                # The operator set a gone stream aside: nothing was scanned, so the session's
                # work is never counted as clean. The run halts as an incident, once.
                found.append(("stream_quarantined", f"leftover session {sid}: {left.scan}; "
                              f"set aside by {left.quarantine}"))  # fmt: skip
        found += [
            ("trajectory_tampered", f"leftover session {left.session_id}: {why}")
            for left in leftovers
            if (why := left.tampered) is not None
        ]
        # An account the binary's totals do not bear out, on a stream the runtime alone wrote:
        # an incident a person may resolve, or, in a run that records it, a line beside the
        # leftover's own.
        for left in leftovers:
            if left.unreconciled is not None and self._halts_on(left.kind, left.unreconciled):
                words = unreconciled_words(left.unreconciled)
                self._figures[words] = left.unreconciled
                found.append(("account_unreconciled", words))
        for left in leftovers:
            found += self._taken_up_findings(left)
        for left in leftovers:
            found += self._records_findings(left)
        # Whatever was left, or nothing: every held record is the orchestrators' as the write
        # account names it, after the run's end as before it.
        found += self._account_findings()
        # A process killed after an incident and before it ended the leftover left it to be found
        # again. The run is halted on that incident. Where it is one a person may release, the
        # same words are no second incident, beside which no one could; any other is written again.
        standing = {
            (i.cause, i.detail)
            for i in self.state.open_incidents
            if i.subtask_id is None and (i.limits is not None or i.cause == "start_unrecorded")
        }
        found = [one for one in found if one not in standing]
        causes = {cause for cause, _ in found}
        halt = next((c for c in LEFTOVER_HALTS if c in causes), None)
        if len(found) > 1 and halt is not None:
            listed = tuple(SessionFinding(cause=cause, detail=detail) for cause, detail in found)
            self._emit(FindingsRecorded(**self._env(), subtask_id=None, findings=listed, halt=halt))
        for cause, detail in found[:1] if len(found) == 1 else ():
            self._emit(
                Incident(
                    **self._env(),
                    subtask_id=None,
                    cause=cause,
                    detail=detail,
                    account=self._figures_of(cause, detail),
                    limits=self._limits_of(cause, detail),
                )
            )
        # Only now, with what they showed on the record, are they ended: a process killed before
        # this finds them again.
        self._dispatcher.end_leftovers()
        for left in every:
            if left.stopped:
                self._emit(
                    LeftoverStopped(
                        **self._env(), session_id=left.session_id, pid=left.pid, killed=left.killed
                    )
                )
            # Spent, and never recorded: its orchestrator died first. Up to the
            # runtime's own result only, when something wrote after it.
            for message in left.usage:
                self._emit(
                    TokensUsed(
                        **self._env(),
                        attribution=f"{left.kind}:{left.session_id}",
                        message_id=message.message_id,
                        usage=message.usage,
                        partial=not left.complete,
                        compaction=message.compaction,
                        abandoned=message.abandoned,
                        in_binary_totals=message.in_binary_totals,
                        window_bound=message.window_bound,
                    )
                )
            if (
                left.unreconciled is not None
                and not self._halts_on(left.kind, left.unreconciled)
                and not any(
                    isinstance(e, AccountRecorded) and e.account == left.unreconciled
                    for e in self.log.events
                )
            ):
                self._record_account(None, left.unreconciled)
            # Last, since it ends the session for every reader: a process killed before it finds
            # the leftover again and writes the same token lines, which count once.
            self._emit(
                LeftoverRead(
                    **self._env(),
                    session_id=left.session_id,
                    stopped=left.stopped,
                    complete=left.complete,
                    trajectory_seal=left.seal,
                    decisions_bytes=self._decisions_bytes(),
                    quarantine=left.quarantine,
                    scan=left.scan,
                )
            )
        for cause, detail in found if len(found) > 1 else ():
            self._emit(Incident(**self._env(), subtask_id=None, cause=cause, detail=detail))
        if halt is not None:
            self._halt_for(None, halt)

    def _records_findings(self, left: Leftover) -> list[tuple[IncidentCause, str]]:
        """Each held record the leftover's start, this process and the write account do not explain.

        Judged by :func:`held_records.record_change` against this process's writers, before any
        line of the leftovers is written, for every held record this process writes: one the
        session's start does not name is a change too, and so is a start that names none. Every
        byte of a record before this process opened it must be one the write account names
        (:func:`held_records.unaccounted`): what a line says makes it no orchestrator's. A change
        no orchestrator made is an incident, and the run halts on it. A record this process no
        longer holds refuses the first line written to it, so the incident is never written
        where no one will read it.
        """
        if left.kind != "session" or left.records_at_start == ():
            # No start was read for it: a dispatcher that installs no sentinel, as a test's, or
            # a session stopped before its first hook, which is a finding of its own.
            return []
        sid = left.session_id
        if left.records_at_start is None:
            none = "the sentinel's record of its start names none of the run's held records"
            return [("run_records_changed", f"leftover session {sid}: {none}")]
        writers = self._held_writers()
        starts = {os.path.realpath(s.path): s for s in left.records_at_start}
        found: list[tuple[IncidentCause, str]] = []
        for path, held in sorted(writers.items()):
            start = starts.get(os.path.realpath(path))
            if start is None:
                why: str | None = "the sentinel's record of the session's start does not name it"
            else:
                why = record_change(start, held, unaccounted_why=None)
            if why is not None:
                found.append(("run_records_changed", f"leftover session {sid}: {path}: {why}"))
        return found

    def _held_writers(self) -> dict[Path, HeldFile | None]:
        """This process's writer of each held record, by its path."""
        account = self.record.account
        return {
            self.log.path: self.log.held,
            self.ledger.path: self.ledger.held,
            self.queue.path: self.queue.held,
            account.path: account.held,
        }

    def _named_also(self, why: str, held: HeldFile, path: Path) -> str:
        """``why``, with every other name for the record's file under the run directory."""
        others = [p for p in second_names([held.identity], [self.run_dir]) if p != str(path)]
        return f"{why}: {', '.join(others)}" if others else why

    def _account_findings(self) -> list[tuple[IncidentCause, str]]:
        """Each held record the write account does not name as the orchestrators', or renamed.

        At every resume, whatever was left: :func:`held_records.unaccounted` walks each record
        along the account from its first byte; the account itself is held to its one name and
        its form.
        """
        account = self.record.account
        found: list[tuple[IncidentCause, str]] = []
        for path, held in sorted(self._held_writers().items()):
            if held is None:
                why: str | None = "this process holds no writer of it"
            elif held is account.held:
                why = account.problem
            else:
                why = unaccounted(held, account.earlier, None)
            if why is None and held is not None:
                links = os.lstat(path).st_nlink
                if links != 1:
                    why = self._named_also(f"the file has {links} names", held, path)
            if why is not None:
                found.append(("run_records_changed", f"{path}: {why}"))
        return found

    def _taken_up_findings(self, left: Leftover) -> list[tuple[IncidentCause, str]]:
        """What a session taken up after its own end showed beside its stream, as that end would.

        The dispatcher read them again only for such a session. The policy limits are held to the
        run's first only there: for a session left running nothing was read, and no digest is no
        finding of its own. So are the catalog and flags, as its own end kept them; a change of the
        limits is one a person may accept only where that record is there and was read of a log.
        Three are found for a session its run never ended, too: a placeholder
        the resume's sweep refused, a protected path its run found changed and refused the
        attempt for, which is on no other record, and a graph journal its sentinel found rewritten.
        """
        sid = left.session_id
        found: list[tuple[IncidentCause, str]] = []
        if left.protected_changed is not None:
            found.append(("run_records_changed", f"leftover session {sid}: "
                          f"{left.protected_changed}"))  # fmt: skip
        if left.placeholders_refused is not None:
            found.append(("placeholder_refused", f"leftover session {sid}: "
                          f"{left.placeholders_refused}"))  # fmt: skip
        if left.start_unrecorded:
            found.append(("start_unrecorded", start_unrecorded_words(sid)))
        if left.managed_drift is not None:
            found.append(("managed_settings_changed", f"leftover session {sid}: "
                          f"{left.managed_drift}"))  # fmt: skip
        if left.policy_limits_unsure is not None:
            # Two records of one session disagree on what it received: no change to show anyone.
            found.append(("managed_settings_changed", f"leftover session {sid}: "
                          f"{left.policy_limits_unsure}"))  # fmt: skip
        elif left.taken_up:
            now = LimitsSeen(session_id=sid, kind="leftover", new_sha256=left.policy_limits_sha256)
            # With nothing to say that the rest was the run's, the same words name no one: the
            # halt is final. What did differ is a finding of its own beside them.
            known = left.conditions is not None and (
                left.conditions.observed_traffic is not None
                or self.config.claude_version not in TRAFFIC_ALLOWED_VERSIONS
            )
            changed = self._limits_changed(now) if known else now.words(self._policy_baseline())
            if changed is not None:
                found.append(("managed_settings_changed", changed))
        if left.conditions is not None:
            traffic = traffic_change(self._traffic_baseline(), left.conditions.observed_traffic)
            if traffic is not None:
                found.append(("managed_settings_changed", f"leftover session {sid}: {traffic}"))
        if left.os_layer_aborted:
            found.append(("os_layer_aborted", _possible_abort(sid, left.os_layer_aborted)))
        if left.reaper_unverified:
            found.append(("reaper_unverified", _unverified_reaping(sid, left.reaper_unverified)))
        if left.journal_rewritten:
            found.append(("foreign_journal_line", _rewritten_journal(f"leftover session {sid}")))
        return found

    def _clean_up_worktrees(self) -> None:
        """Remove the worktrees the rules allow, recording each; never stall or fail the run.

        A done subtask's (merged, diff clean), and an escalated subtask's once its
        queue item has a decision. Nothing else, and never forced.
        """
        try:
            self.queue.refresh()  # a person may have decided while a session ran
        except QueueError as exc:
            # Recorded once: a run already halted, or halting, for it has its incident.
            if not self._decisions_unreadable(exc, write=not self.state.halted):
                raise
            return
        resolved = {item.item_id for item in self.queue.items()} - {
            item.item_id for item in self.queue.open_items()
        }
        # A subtask a person's restart replaced has left the order, and its worktree stays its
        # own: it is removed by what it ended as, as it would have been in the order.
        replaced = [s for s, sub in self.state.subtasks.items() if sub.status == "superseded"]
        for subtask_id in (*self.state.order, *replaced):
            sub = self.state.subtasks[subtask_id]
            if subtask_id in self.state.worktrees_handled:
                continue
            status = sub.ended_as if sub.status == "superseded" else sub.status
            if status == "done":
                reason: Literal["done", "queue_resolved"] = "done"
            elif status == "escalated" and sub.queue_item in resolved:
                # In a run that acts, only once the decision is taken: an attempt may still run
                # in this worktree because of it. Taken and still waiting, nothing will; held
                # for the operator's confirmation, it still may.
                taken = self.state.taken.get(sub.queue_item)
                if self._acts() and (
                    taken is None
                    or (
                        taken.why_not == "held_os_layer_off"
                        and sub.queue_item not in self.state.confirmed
                    )
                ):
                    continue
                reason = "queue_resolved"
            elif status == "rejected":
                reason = "queue_resolved"
            else:
                continue
            self._remove_worktree(subtask_id, reason)

    def _remove_worktree(self, subtask_id: str, reason: Literal["done", "queue_resolved"]) -> None:
        """Remove the subtask's present worktree, and record it; never stall or fail the run."""
        sub = self.state.subtasks[subtask_id]
        removal = self._merger.remove_worktree(subtask_id, reopen=sub.reopens)
        self._emit(
            WorktreeRemoved(
                **self._env(),
                subtask_id=subtask_id,
                path=removal.path,
                reason=reason,
                outcome=removal.outcome,
                seconds=removal.seconds,
                detail=removal.detail,
            )
        )

    def _before_a_reopen(self, subtask_id: str) -> None:
        """The merged subtask's worktree, removed before its reopen unless a stop removed it.

        A reopened subtask works in a fresh worktree, and no stop need come between its merge and
        its reopen (a follow-up never has one), so the old one is removed here, once. A process
        killed after the removal and before its line finds it absent and records that.
        """
        if subtask_id not in self.state.worktrees_handled:
            self._remove_worktree(subtask_id, "done")

    def _drive(self) -> Step:
        """Take the run's steps to its end, or to the halt of a journal found changed.

        After that incident the run is halted, and its last step is any halted run's.
        """
        try:
            return self._steps()
        except JournalChangedError as exc:
            self._incident(self._active()[0], "foreign_journal_line", str(exc))
        return self._steps()

    def _steps(self) -> Step:
        # The environment is recorded for a step that spawns a session; the integration
        # call, a contract result, a completion line, an owed halt and a finished run spawn none.
        # A process whose first step is one of those may still spawn one, after a decision it
        # takes or the call it makes: that session's line is recorded before it, once
        # (:meth:`_session`).
        self._raise_owed_at_start()
        first = self.state.next_step().kind
        if first not in (
            "done",
            "unrun",
            "halted",
            "escalated",
            "integrate",
            "contract",
            "complete",
            "halt",
            "wait",
            "parts",
            "reopen",
            "follow_up_ended",
            "sign_off_fix_ended",
            "hold",
            "release",
            "sign_off",
            "restart_owed",
        ):
            self._record_environment()
        while True:
            step = self.state.next_step()
            if step.kind not in ("halted", "halt"):
                self._held_journal()  # whatever the last step waited for, before the next
            if (
                step.kind == "attempt"
                and not self._follow_ups_checked
                and following_up(self.state.subtasks[step.subtask_id or ""], step.attempt)
            ):
                # A process killed between two follow-up lines left a part: written here first.
                self._follow_ups(write=True)
                continue
            if self._at_a_boundary(step) and self._take_decisions():
                continue  # what a decision did changes what comes next
            if step.kind in ("done", "unrun", "halted", "escalated", "wait", "restart_owed"):
                if self._decisions_refused_at_the_end():
                    continue  # the run halts on it: that is the step it ends on
                if step.kind == "wait" and self._waits_on_nothing():
                    continue  # the run halts on it: that is the step it ends on
                self.record.hold_plan()  # a decompose killed before it listed the plan's item
                self.record.hold_parts()  # and before it listed each part, or the plan's hold left
                self._clean_up_worktrees()
                return step
            if step.kind == "halt":
                # A process killed between an incident and its halt: the halt, and nothing else.
                self._owed_halt()
                continue
            if step.kind == "parts":
                self._release_parts()
                continue
            if step.kind == "integrate":
                self._integrate()
                continue
            if step.kind == "contract":
                self._contract()
                continue
            if step.kind == "complete":
                self._complete(step)
                continue
            if step.kind == "reopen":
                self._reopen()
                continue
            if step.kind == "sign_off":
                self._raise_sign_offs()
                continue
            if step.kind in ("hold", "release"):
                self._wait_line(step)
                continue
            if step.subtask_id is None or step.attempt is None:
                msg = "a step with no subtask or attempt"
                raise RunStateError(msg, step=step.kind)
            if step.kind == "end_subtask":
                self._end_subtask(step.subtask_id, step.attempt)
            elif step.kind == "decide":
                self._decide(step.subtask_id, step.attempt)
            elif step.kind == "follow_up_ended":
                why = why_not_merged(self.state.subtasks[step.subtask_id].attempts[-1])
                self._emit(
                    FollowUpEnded(
                        **self._env(), subtask_id=step.subtask_id, attempt=step.attempt, why=why
                    )
                )
            elif step.kind == "sign_off_fix_ended":
                why = why_not_merged(self.state.subtasks[step.subtask_id].attempts[-1])
                self._emit(
                    SignOffFixEnded(
                        **self._env(), subtask_id=step.subtask_id, attempt=step.attempt, why=why
                    )
                )
            elif step.kind == "escalate":
                now = self.state.subtasks[step.subtask_id].attempts[-1]
                if now.unavailable_final is not None or now.blocked is not None or now.queued:
                    self._to_a_person(step.subtask_id)
                else:
                    self._escalate(step.subtask_id)
            elif step.kind == "limit_reached":
                self._limit_reached(step.subtask_id, step.attempt)
            elif step.kind == "infra_failed":
                self._infra_failed(step.subtask_id, step.attempt)
            elif step.kind == "return":
                resized = self.state.subtasks[step.subtask_id].attempts[-1].resized
                item_id = resized.item_id if resized is not None else ""
                self._emit(
                    AttemptReturned(
                        **self._env(),
                        subtask_id=step.subtask_id,
                        attempt=step.attempt,
                        item_id=item_id,
                    )
                )
            elif self._roles_built():
                self._attempt(step.subtask_id, step.attempt, step.point or "resolve")

    def _wait_line(self, step: Step) -> None:
        """Write the hold or release line the record owes, unless it only repeats the streak.

        The wait lines change nothing but the open, let-go and mutual sets, so a sound rule never
        owes the same line twice with no line of another kind between. One that does is a loop
        with no end: the run halts on an incident naming the step, and writes no more of them.
        """
        line = wait_line(self.state, step.subtask_id or "", self._env())
        last = self.log.events[-1].seq if self.log.events else -1
        seen_at, seen = self._wait_streak
        if seen_at != last:
            seen = set()  # a line of another kind came between: a new streak
        signature = line.model_dump_json(exclude={"seq", "ts"})
        if signature in seen:
            what = f"{step.kind} for {step.subtask_id} ({line.kind})"
            detail = (
                f"the {what} is owed again with no line of another kind written between. This "
                "halt is final: the run is not resumed; a person starts a new run from the plan "
                "and reports this record."
            )
            self._wait_streak = (-1, set())
            self._incident(None, "no_progress", detail)  # no attempt is in progress to name
            return
        self._emit(line)
        self._wait_streak = (self.log.events[-1].seq, seen | {signature})

    def _waits_on_nothing(self) -> bool:
        """A run started under ``release_2`` that waits with no item open halts, naming why.

        Whatever the wait rules did, a wait with nothing for a person to decide can end by no one's
        act, so the run does not print ``wait``: an incident names what is held on what, and the
        halt follows. Final: a halt for an incident is never resumed (a person starts a new run
        from the plan and reports this record). Runs recorded under ``release`` or with no mark
        are left as they were. An item decided but held for an operator's confirmation is open.
        """
        state = self.state
        if not (state.acts and state.producer_waits.narrow) or state.halted is not None:
            return False
        self.queue.refresh()
        if self.queue.open_items() or items_open(state):
            return False
        held = "; ".join(held_on(state)) or "nothing is held"
        detail = (
            f"the run waits and no item is open to a person: {held}. This halt is final: the run "
            "is not resumed; a person starts a new run from the plan and reports this record."
        )
        self._incident(None, "waits_on_nothing", detail)
        return True

    def _roles_built(self) -> bool:
        """Whether every role the plan still names can be dispatched; otherwise the run halts.

        Asked before every attempt, so a run whose plan names a role registered for planning only
        halts at its first dispatch, before any session of any role is spent: it could never
        finish. The halt is not resumed; the run is decomposed again once the role is built.
        """
        unbuilt = sorted(
            {
                f"{sub.plan.subtask_id} ({sub.plan.assigned_role})"
                for sub in self.state.subtasks.values()
                if sub.status != "removed" and not dispatchable(sub.plan.assigned_role)
            }
        )
        if unbuilt:
            detail = (
                f"the plan names a role registered for planning only, whose sessions are not "
                f"dispatched until it is built: {', '.join(unbuilt)}"
            )
            self._emit(Halted(**self._env(), reason="role_not_built", detail=detail))
        return not unbuilt

    # -- a person's decisions -------------------------------------------------------------

    def _acts(self) -> bool:
        return self.config.queue_decisions == "act"

    def _at_a_boundary(self, step: Step) -> bool:
        """Where a decision may be taken (ARCH-133), in a run that acts on them.

        In a run that records only, too, while a failed contract's item is undecided: a completion
        waits for a decision on it in either mode, and the decision is taken, recording only.
        """
        open_ = any(self.state.undecided(i) for i in self.state.contract_items)
        return (self._acts() or open_) and at_a_boundary(step)

    def _held_windows(self) -> list[tuple[int, int | None]]:
        """The decisions file's ranges written while a session ran without the OS layer."""
        return held_windows_of(list(self.log.events))

    def _take_decisions(self) -> bool:
        """Take every decision not yet taken, in the decisions file's order; True if any was.

        Each becomes one ``decision_taken`` line computed by code from the item and the log;
        a held one the operator confirmed on the command line is taken again, acting.
        """
        try:
            self.queue.refresh()
            # One read of the file: the seals are checked on these bytes and the decisions parsed
            # from them, so nothing written between the two is taken.
            data = decisions_file_bytes(self.run_dir)
            sealed = self._decisions_as_sealed(data)
            view = read_queue(self.run_dir, decisions=data) if sealed else None
        except QueueError as exc:
            if not self._decisions_unreadable(exc):
                raise
            return True  # halted: the next step says so
        if view is None:
            return True  # halted: the next step says so
        items = {item.item_id: item for item in view.items}
        held = self._held_windows()
        confirm, confirmed_by = self._confirm
        took = False
        for offset, resolution in view.decisions:
            item = items[resolution.item_id]
            if not self._acts() and item.source != "contract":
                continue  # a run that records only takes no other decision into its log
            if resolution.item_id not in self.state.taken:
                if not self._take(item, resolution, offset, view, held=within(offset, held)):
                    return True
                took = True
            earlier = self.state.taken[resolution.item_id]
            if (
                resolution.item_id in confirm
                and earlier.why_not == "held_os_layer_off"
                and resolution.item_id not in self.state.confirmed
            ):
                if not self._take(
                    item, resolution, offset, view, held=False, confirmed_by=confirmed_by
                ):
                    return True
                took = True
            if took and not at_a_boundary(self.state.next_step()):
                # What it did starts an attempt's work (a merge, an end): that is driven first,
                # and the next decision waits for the next boundary.
                return True
        return took

    def _decisions_refused_at_the_end(self) -> bool:
        """Whether the decisions file, read before the drive returns, holds a line it refuses.

        Read before the run is ended, so a run never ends on a step its log does not: a person's
        line that does not read is the incident and the halt (:meth:`_decisions_unreadable`), and
        the drive goes on to that halt. A run already halted has its incident, and is not read here.
        """
        if self.state.halted is not None:
            return False
        try:
            self.queue.refresh()
        except QueueError as exc:
            if not self._decisions_unreadable(exc):
                raise
            return True
        return False

    def _decisions_unreadable(self, exc: QueueError, *, write: bool = True) -> bool:
        """Whether ``exc`` is the decisions file's reader refusing it; then, with ``write``, halt.

        A person's line that does not read is never read past and never mended here: one incident
        names the file and the line, and the run halts until a person mends the file. Any other
        refusal of the queue is not this one.
        """
        path = self.queue.decisions_path
        named = exc.context.get("queue") or exc.context.get("file")
        if named is None or Path(named) != path:
            return False
        if write and not self.state.halt_owed():
            where = "the file"
            offset = exc.context.get("offset")
            if offset is not None and offset.isdigit():
                with contextlib.suppress(OSError):
                    where = f"line {path.read_bytes()[: int(offset)].count(b'\n') + 1}"
            reason = exc.context.get("reason", "")
            self._incident(None, "decisions_unreadable", f"{path}, {where}: {exc} ({reason})")
        return True

    def _decisions_as_sealed(self, data: bytes) -> bool:
        """Every prefix of the decisions file a session started beside is still its first bytes.

        The file only grows: a person's decision is a line appended at its end. A prefix that
        changed was rewritten beneath a session that may have written it, and a decision read from
        it could be one no person made, so the run halts and nothing is taken (ARCH-133).
        """
        for seal in (e for e in self.log.events if isinstance(e, DecisionsSealed)):
            prefix = data[: seal.length]
            if len(prefix) < seal.length or hashlib.sha256(prefix).hexdigest() != seal.sha256:
                detail = (
                    f"the decisions file's first {seal.length} bytes, as subtask "
                    f"{seal.subtask_id} attempt {seal.attempt} started beside them, changed"
                )
                self._incident(None, "decisions_rewritten", detail)
                return False
        return True

    def _take(
        self,
        item: QueueItem,
        resolution: QueueResolution,
        offset: int,
        view: QueueView,
        *,
        held: bool,
        confirmed_by: str | None = None,
    ) -> bool:
        """Take one decision into the log; False if the run halted instead.

        No attempt is in progress here, so an incident names no subtask; its detail does.
        """
        contract = item.source == "contract"
        whole = item.subtask_id == INTEGRATION or item.source in (
            "plan_review",
            "parts",
            "sign_off",
        )
        subtask_id = None if whole or contract else item.subtask_id
        digest = view.digests.get(item.item_id)
        if digest is None:
            self._incident(None, "queue_item_mismatch", f"item {item.item_id} has no line")
            return False
        attempt: int | None = None
        commit: str | None = None
        scan: tuple[ScanHit, ...] = ()
        if subtask_id is not None:
            sub = self.state.subtasks.get(subtask_id)
            if sub is None or not sub.attempts:
                self._incident(None, "queue_item_mismatch", f"item {item.item_id} names no attempt")
                return False
            attempt = sub.attempts[-1].number
            if item.source == "arbitration" and not self._held_holds(subtask_id):
                return False
            if item.source in SCANNED_SOURCES:
                found = self._scan_hits(subtask_id, where=None)
                if found is None:
                    return False
                scan = _as_listed(found, item)
            if sub.status == "escalated" and sub.queue_item == item.item_id:
                commit = item_consequence(
                    self.state, subtask_id, source=source_of(sub), scan_hits=()
                ).attempt_commit
        try:
            taken = decision_effect(
                self.state,
                item,
                resolution,
                line_sha256=digest,
                scan_hits=scan,
                held=held,
                sign_off_fits=lambda note: self._sign_off_fix_fits(item.item_id, note),
            )
        except QueueItemMismatchError as exc:
            self._incident(None, "queue_item_mismatch", f"{exc}: {exc.context}")
            return False
        # A superseded item records only: its consequence is no longer the record's to rebuild.
        superseded = item.item_id in self.state.superseded
        if (
            contract
            and resolution.verb is not None
            and not superseded
            and not self._contract_item_holds(item)
        ):
            return False
        # Held to the record whole, not field by field: the item as listed must be the item the
        # loop builds from the log now, its links, finding, diff and consequence alike. Otherwise
        # the person decided on something the run did not write.
        rebuilt = (
            self._item_for(subtask_id, item_id=item.item_id, ts=item.ts, scan=scan)
            if subtask_id is not None
            else self.record.plan_item()
            if item.source == "plan_review"
            else self.record.parts_item_of(item.item_id)
            if item.source == "parts"
            else self._sign_off_item_of(item)
            if item.source == "sign_off"
            else item
        )
        if resolution.verb is not None and rebuilt != item:
            detail = f"item {item.item_id} is not the item the run's record builds"
            self._incident(None, "queue_item_mismatch", detail)
            return False
        if taken.acts and taken.effect == "merge":
            if subtask_id is None or commit is None:
                detail = f"item {item.item_id}: an approve that merges names no attempt's commit"
                self._incident(None, "queue_item_mismatch", detail)
                return False
            # Every trajectory of every attempt, each held to its seal: a stream named and not
            # sealed is one nothing can vouch for, and refuses the merge.
            sessions = [s for a in self.state.subtasks[subtask_id].attempts for s in a.ended]
            if not self._sealed_hold(sessions):
                return False
        # A signature binds the values its item shows over the streams it links: it is taken only
        # while every one of them still holds its seal, as a merge is.
        if (
            taken.acts
            and taken.effect == "sign"
            and not self._sealed_hold(self._signed_sessions(item))
        ):
            return False
        # A release dispatches the plan the person approved on a view of the decomposition's
        # stream: it is taken only while that stream still holds the seal the review recorded,
        # as a merge is taken only over sealed streams.
        if taken.acts and taken.effect == "release" and not self._decomposition_holds():
            return False
        # A choice of the domain's value carries a session's typed value into the graph: it binds
        # only where every stream its item links still holds its seal.
        if (
            taken.effect == "resize"
            and subtask_id is not None
            and not self._sealed_hold(self._arbitration_sessions(subtask_id))
        ):
            return False
        self._emit(
            DecisionTaken(
                **self._env(),
                subtask_id=subtask_id,
                item_id=item.item_id,
                verb=resolution.verb,
                position=resolution.position,
                note=resolution.note,
                resolved_by=resolution.resolved_by,
                decided_ts=resolution.ts,
                decision_offset=offset,
                shown_sha256=resolution.shown_sha256,
                attempt=attempt,
                attempt_commit=commit,
                effect=taken.effect,
                acts=taken.acts,
                why_not=taken.why_not,
                confirmed_by=confirmed_by,
                order_too_long=taken.order_too_long,
                reopens=taken.reopens,
                parts_sha256=(
                    parts_sha256(resolution.parts) if resolution.parts is not None else None
                ),
            )
        )
        return True

    def _reopen(self) -> None:
        """Write the reopen the taken decision ordered: the subtask's next attempt, or its fix."""
        taken = self.state.pending_reopen
        sub = self.state.subtasks.get(taken.reopens or "") if taken is not None else None
        merged = sub.attempts[-1].merged if sub is not None and sub.attempts else None
        if taken is None or taken.shown_sha256 is None or sub is None or merged is None:
            msg = "a reopen with no decision that orders it, or of a subtask with no merge"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        self._before_a_reopen(sub.plan.subtask_id)
        self._emit(
            SubtaskReopened(
                **self._env(),
                subtask_id=sub.plan.subtask_id,
                item_id=taken.item_id,
                shown_sha256=taken.shown_sha256,
                merge_commit=merged.merge_commit,
                attempt=sub.attempts[-1].number + 1,
            )
        )

    def _scan_hits(self, subtask_id: str, *, where: str | None) -> tuple[ScanHit, ...] | None:
        """What the scan before review finds in the unjudged attempts' streams; None if it halted.

        Each hit is marked with the attempt whose stream shows it. Each stream is held to its seal
        first. A stream that is not what was sealed, or that the scan cannot read, is an incident:
        it is never a stream that showed nothing.
        """
        # Every attempt no review judged, not only the last: an earlier attempt's work is in the
        # commit an approve would merge, and no reviewer weighed what its streams show. One a
        # later review was given and answered whole is judged (``SubtaskState.judged``).
        # A restart's predecessors first: their unjudged hits stay binding on a person's approve
        # of the successor, as its own do (each hit names the predecessor's attempt).
        hits: list[ScanHit] = []
        rounds = chain(self.state, subtask_id)
        for index, sub in enumerate(rounds, start=1):
            judged = sub.judged()
            for attempt in sub.attempts:
                if attempt.number in judged:
                    continue
                found = self._hits_in(sub.plan.subtask_id, attempt.ended, where=where)
                if found is None:
                    return None
                for hit in found:
                    one = hit.of_attempt(attempt.number)
                    # An earlier round's hit says its round: its attempt 1 is not this one's.
                    earlier = index < len(rounds)
                    hits.append(one.model_copy(update={"round": index}) if earlier else one)
        return tuple(hits)

    def _hits_in(
        self, subtask_id: str, sessions: list[SessionEnded], *, where: str | None
    ) -> tuple[ScanHit, ...] | None:
        """What the scan finds in the sessions' streams, each held to its seal; None on a halt."""
        streams: list[bytes] = []
        for session in sessions:
            if session.trajectory is None:
                continue  # nothing was captured: no stream, and none a reviewer was shown
            if session.trajectory_seal is None:
                # A stream named and never sealed: the scan cannot say what it held, and an
                # unscanned stream is never one that showed nothing.
                detail = f"subtask {subtask_id}: session {session.session_id}'s stream has no seal"
                self._incident(where, "trajectory_tampered", detail)
                return None
            try:
                streams.append(read_sealed(Path(session.trajectory), session.trajectory_seal))
            except TrajectoryTamperedError as exc:
                self._incident(where, "trajectory_tampered", f"{exc}: {exc.context}")
                return None
        try:
            return scan_hits_of(streams)
        except ScanUnreadableError as exc:
            detail = f"subtask {subtask_id}: the scan cannot read its stream: {exc}"
            self._incident(where, "trajectory_tampered", detail)
            return None

    def _unjudged_earlier(
        self, subtask_id: str, attempt: int
    ) -> list[tuple[UnjudgedAttempt, tuple[ScanHit, ...]]] | None:
        """The earlier attempts no review judged that the scan flags, with hits; None on a halt.

        They go to ``attempt``'s reviewer, to judge each hit as it judges its own (ARCH-133).
        Their work is in the commit ``attempt`` is reviewed on, and no review has weighed what
        their streams show; one whose streams the scan flags nothing in is left out, as there is
        nothing in it for a review to answer.
        """
        sub = self.state.subtasks[subtask_id]
        judged = sub.judged()
        found: list[tuple[UnjudgedAttempt, tuple[ScanHit, ...]]] = []
        for earlier in sub.attempts:
            if earlier.number >= attempt or earlier.number in judged:
                continue
            hits = self._hits_in(subtask_id, earlier.ended, where=subtask_id)
            if hits is None:
                return None
            if not hits:
                continue
            sessions = tuple(
                SessionTrajectory(
                    session_id=s.session_id,
                    trajectory=s.trajectory,
                    trajectory_sha256=s.trajectory_seal.sha256,
                    trajectory_length=s.trajectory_seal.length,
                )
                for s in earlier.ended
                if s.trajectory is not None and s.trajectory_seal is not None
            )
            marked = tuple(hit.of_attempt(earlier.number) for hit in hits)
            found.append((UnjudgedAttempt(attempt=earlier.number, sessions=sessions), marked))
        return found

    def _consequence(
        self, subtask_id: str, source: QueueSource, scan_hits: tuple[ScanHit, ...] = ()
    ) -> ItemConsequence | None:
        """What each verb will do to the item, in a run that acts; none in one that records."""
        if not self._acts():
            return None
        return item_consequence(self.state, subtask_id, source=source, scan_hits=scan_hits)

    def _end_subtask(self, subtask_id: str, attempt: int) -> None:
        """The subtask ends rejected: a person's reject with no attempt left, or a failed fix."""
        sub = self.state.subtasks[subtask_id]
        now = sub.attempts[-1]
        by = "closing_pass" if sub.status == "waiting" else sub.ending
        if by is None:
            msg = "a subtask ended with no reason to"
            raise RunStateError(msg, subtask=subtask_id)
        spent = now.resized if by == "closing_pass" else now.person_rejected
        self._emit(
            SubtaskRejected(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                by=by,
                item_id=spent.item_id if by != "fix_not_accepted" and spent is not None else None,
            )
        )

    def _decide(self, subtask_id: str, attempt: int) -> None:
        """Ask the escalation question about the attempt that just ended, and record the answer.

        The state is built from the run as its log replays, and recorded with the answer,
        so the line says what the backend was shown as well as what it said.
        """
        state = escalation_state(self.state, subtask_id)
        decision = self._escalation.decide(TO_THE_QUEUE, state)
        self._emit(
            EscalationDecided(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                decision=decision,
                state=state,
            )
        )

    # -- one attempt ------------------------------------------------------------------

    def _stage(self, subtask_id: str, attempt: int, stage: Stage) -> None:
        self._emit(StageEntered(**self._env(), subtask_id=subtask_id, attempt=attempt, stage=stage))

    def _reject(self, subtask_id: str, attempt: int, finding: Finding) -> None:
        if self.state.subtasks[subtask_id].attempts[-1].cursor != "decide":
            # Entered already only where a process was killed before a spent session's rejection.
            self._stage(subtask_id, attempt, "decide")
        attempts = self.state.subtasks[subtask_id].attempts
        before = attempts[-2].rejected if len(attempts) > 1 else None
        self._emit(
            AttemptRejected(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                finding=finding,
                finding_key=finding.key(),
                repeats_previous=before is not None and before.finding_key == finding.key(),
            )
        )

    def _attempt(self, subtask_id: str, attempt: int, point: str) -> None:
        if point == "merge":
            # A person's approve, taken: merge exactly the attempt it names, then diff.
            if self._merge_attempt(subtask_id, attempt):
                self._diff(subtask_id, attempt)
            return
        if point == "resolve" and not self._session(subtask_id, attempt):
            return
        if point in ("resolve", "verify_reading") and not self._judge(subtask_id, attempt):
            return
        self._diff(subtask_id, attempt)

    def _instruction(self, subtask_id: str, attempt: int) -> tuple[str | None, PersonOrder | None]:
        """What ``attempt`` starts from, and the person's order behind it if a person gave one.

        Rebuilt from the log on every call, by code: a session restarted after a kill, and the
        attempt's reviewer, are told exactly what the first session was. Sizing's closing pass,
        while a person's choice of the domain's value waits, is told each value chosen, wrapping
        what it would otherwise be told.

        Raises:
            RunStateError: a fix ordered after a review that did not block, or with no note.
        """
        told, order = self._told(subtask_id, attempt)
        if subtask_id == self.state.closing_pass():
            values = closing_order(self.state, told)
            if values is not None:
                # The person's part is the values, and a person's own order it wraps. An automated
                # repair is no person's order: its reviewer is told the values alone, never the
                # previous finding, which no bound holds to one read.
                ordered = values if order is not None else closing_order(self.state, None)
                return values.instruction, ordered
        return told, order

    def _told(self, subtask_id: str, attempt: int) -> tuple[str | None, PersonOrder | None]:
        """What ``attempt`` would start from with no chosen value waiting, and the order behind.

        After a session that met its own limit: that it did, then what that session was told.
        """
        sub = self.state.subtasks[subtask_id]
        stands = standing_attempt(sub, attempt)
        previous = attempt_before(sub, attempt)
        if stands != attempt and previous is not None and previous.rejected is not None:
            told, order = self._told(subtask_id, stands)
            met, budget = previous.rejected.finding, self.state.repair_budget
            return limit_instruction(previous.number, met, told, budget=budget), order
        if previous is None:
            return None, None
        followed = sub.followed_up
        if previous.merged is not None and followed is not None and followed.attempt == attempt:
            follow = self._follow_up_order(followed)  # the follow-up's one attempt
            return follow.instruction, follow
        fixed = sub.sign_off_fixed
        if previous.merged is not None and fixed is not None and fixed.attempt == attempt:
            # The one fix a rejected sign-off ordered: told the values not signed and the note.
            fix = self._sign_off_fix_order(fixed.item_id or "", previous.number)
            return fix.instruction, fix
        reopened = sub.reopened
        if (
            previous.merged is not None
            and reopened is not None
            and reopened.item_id is not None
            and reopened.attempt == attempt
        ):
            # The reopened attempt alone: a later one follows the repair rules.
            note = self.state.taken[reopened.item_id].note
            conform = conform_order(self.state, reopened.item_id, subtask_id, previous.number, note)
            return conform.instruction, conform
        before = previous.rejected
        ordered = previous.person_rejected
        if ordered is not None and ordered.effect in ("fix", "retry"):
            if ordered.note is None and ordered.verb != "choose":
                msg = "a session a person ordered is ordered with the person's note"
                raise RunStateError(msg, subtask=subtask_id, attempt=str(attempt))
            try:
                order = person_order(
                    self.state,
                    previous,
                    effect=ordered.effect,
                    item_id=ordered.item_id,
                    note=ordered.note,
                )
            except ValueError as exc:
                raise RunStateError(str(exc), subtask=subtask_id, attempt=str(attempt)) from None
            if order is not None:
                spent = before is not None and before.finding.source == "session_limit"
                # Nothing answered what the spent session was told: it stands below the order,
                # which is the person's alone, as its reviewer is shown it.
                told = self._told(subtask_id, previous.number)[0] if spent else None
                return with_standing(order.instruction, told), order
        finding = before.finding if before is not None else None
        # A level-2 finding is rebuilt from its rulings, never taken as written: a session reads it.
        if before is not None and before.finding.source == "arbitration":
            finding = self._sized_finding(previous)
            # A line written before a dispute could be taken back tells the session to delete its
            # file, which no tool of a session can: it is held to those words, and told these.
            if before.finding not in (finding, self._sized_finding(previous, deleting=True)):
                msg = "the run-event log does not replay as a run"
                why = "a rejection whose finding is not the one its rulings give"
                raise CorruptEventLogError(msg, seq=str(before.seq), reason=why)
        declared = self.state.declared_heads()
        instruction = (
            repair_instruction(previous.number, finding, declared, budget=self.state.repair_budget)
            if finding is not None
            else None
        )
        return instruction, None

    def _screened(self, subtask_id: str, order: PersonOrder) -> str:
        """What a person's order is held to the canaries by, before its session is spawned.

        A fix's whole instruction, the quoted verdict with the note; a retry's note, the one text
        in it no check before it saw (ARCH-133). The reviewer's finding a retry also quotes is
        what every automated repair quotes, and is held to nothing more here than there. An order
        given by choosing sizing's value is held whole: the graph's values it quotes and the note.
        """
        if order.kind == "arbitration_value":
            return arbitration_value_instruction(order.chosen, None)
        if order.kind in (
            "fix_after_block",
            "retry_after_arbitration",
            "fix_after_arbitration",
            "contract_conform",
            "follow_up",
            "sign_off_fix",
        ):
            return order.instruction
        attempts = self.state.subtasks[subtask_id].attempts
        spent = next((a.person_rejected for a in attempts if a.number == order.of_attempt), None)
        if spent is None or spent.note is None:
            msg = "a retry a person ordered has no note on the record"
            raise RunStateError(msg, subtask=subtask_id, item=order.item_id or "")
        return spent.note

    def _material_clean(self, subtask_id: str, text: str) -> bool:
        """``text`` shows no material a role session may not read; otherwise the run halts.

        Held-out material counts the tier as exposed (ARCH-141). The canary is never recorded.
        """
        seen = self._material.seen(text)
        if seen is None:
            return True
        cause: IncidentCause = "held_out_read" if seen == "held_out" else "review_material_read"
        what = "held-out" if seen == "held_out" else "reviewer"
        detail = f"{what} material in the instruction a person's decision gives {subtask_id}"
        self._incident(subtask_id, cause, detail)
        return False

    def _record_environment(self) -> None:
        facts = self._dispatcher.environment()
        if facts is not None:
            self._emit(EnvironmentRecorded(**self._env(), facts=facts))
            self._environment_recorded = True

    def _environment_before_a_spawn(self) -> None:
        """Record this process's environment once, before the first session it spawns.

        A role's session and a reviewer's run alike under the installation of the process that
        spawns them, so each follows that process's environment line, whatever led to it.
        """
        if not self._environment_recorded:
            self._record_environment()

    def _mark_borne_out(self, subtask_id: str) -> bool:
        """The subtask's completion mark is what the role register says; otherwise the run halts.

        Replay reads the mark from the planning line and never asks the register, so a recorded
        run replays under any later register. The writer held the line to the register, but a
        line written past it (appended to the file, or through a handle that follows no run
        state) replays as well, and a mark it put on another role's subtask would move that
        subtask past the system gate. So the process that dispatches asks the register again,
        before the subtask's first line of the attempt. The harness checkout, and with it the
        register, is held across a run and its resume, so an honest run always passes.
        """
        role = self.state.subtasks[subtask_id].plan.assigned_role
        why = completion_mark_problem(role, marked=subtask_id == self.state.completion_subtask)
        if why is None:
            return True
        # No attempt is in progress yet, so the incident names no subtask; its detail does.
        self._incident(None, "duty_breach", f"subtask {subtask_id}: {why}")
        return False

    def _session(self, subtask_id: str, attempt: int) -> bool:
        if not self._mark_borne_out(subtask_id):
            return False
        # Integration's state quotes the contract results and the system-scope result on the
        # record: each is taken again first, so one the stores do not give halts the run before
        # its window opens.
        if subtask_id == self.state.completion_subtask and not (
            self._record_holds() and (attempt > 1 or self._no_declaration_at_head(subtask_id))
        ):
            return False
        self._environment_before_a_spawn()
        sub = self.state.subtasks[subtask_id]
        self._stage(subtask_id, attempt, "resolve")
        reopened = sub.reopened
        # The attempt whose instruction this session is given: itself, or an earlier one no
        # session has answered, where the ones between met their session's own limit.
        stands = standing_attempt(sub, attempt, past_orders=True)
        if (
            reopened is not None
            and reopened.item_id is not None
            and reopened.attempt == stands
            and not self._rulings_hold(self.state.contract_items[reopened.item_id])
        ):
            return False  # the rulings its order quotes are the journal's, or the run halts
        before = attempt_before(sub, stands)
        if before is not None and before.rejected is not None:
            # A ruling is used again here, in the finding the session is told: held first.
            sized = before.rejected.finding.source == "arbitration"
            if sized and not self._held_holds(subtask_id, before):
                return False
        if before is not None and before.queued and not self._held_holds(subtask_id, before):
            # So are the rulings a person's choice of sizing's value quotes to this session.
            return False
        instruction, order = self._instruction(subtask_id, attempt)
        inner = self._told(subtask_id, attempt)[1]
        # What has merged of the interfaces this subtask reads, read as this session is spawned:
        # a later attempt's worktree may hold a copy from before the merge.
        reads = merged_values.issue(self.log.events, self.state, subtask_id, attempt)
        for screened in dict.fromkeys(o for o in (order, inner) if o is not None):
            if not self._material_clean(subtask_id, self._screened(subtask_id, screened)):
                return False
        whole, record = self._parts_record_holds(subtask_id)
        if not whole:
            return False
        held: IssuedState | None = None
        if subtask_id == self.state.completion_subtask:
            # Integration's session reads the record's state: built from the log and recorded by
            # its digest before the spawn. The dispatcher holds the file it writes to that digest.
            data = issued_state(self.state)
            held = IssuedState(
                text=data.decode("utf-8"), sha256=hashlib.sha256(data).hexdigest(), length=len(data)
            )
            self._emit(
                IntegrationStateIssued(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    sha256=held.sha256,
                    length=held.length,
                )
            )
        self._held_journal()  # last before the spawn: the checks above may have taken minutes
        # The decisions file's length now and when the session ends: the window a
        # decision written meanwhile falls in, which the queue listing marks.
        self._emit(
            StageEntered(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                stage="spawn",
                decisions_bytes=self._decisions_bytes(),
            )
        )
        if self._acts() or any(self.state.undecided(i) for i in self.state.contract_items):
            # The decisions file as this session starts: no later decision is taken unless
            # these bytes are still the file's first (ARCH-133). Whole lines only: a torn final
            # line is no decision, and the writer may lawfully cut it. A run that records only
            # takes decisions on contract items, which close them: it seals while one is open.
            # A session spawned before the first item, or once every item is decided, runs
            # unsealed. That is safe only because the queue's reader refuses a decision on an item
            # not listed or already decided, at every read: a line such a session plants can then
            # never close an item a person has not, and loosening that rule reopens the gap.
            beside = whole_lines(decisions_file_bytes(self.run_dir))
            self._emit(
                DecisionsSealed(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    length=len(beside),
                    sha256=hashlib.sha256(beside).hexdigest(),
                )
            )
        request = SessionRequest(
            subtask_id=subtask_id,
            attempt=attempt,
            assigned_role=sub.plan.assigned_role,
            spec_path=sub.plan.spec_path,
            module_dir=sub.plan.module_dir,
            model=self.config.models.roles[sub.plan.assigned_role],
            repair_instruction=self._with_rule(merged_values.ordered(instruction, reads.lines)),
            bounds=self.config.bounds,
            spec_commit=self._spec_commit(subtask_id),
            kind="fix"
            if inner is not None
            and (
                inner.kind in ("fix_after_block", "fix_after_arbitration", "sign_off_fix")
                or (inner.kind == "contract_conform" and sub.attempts[-1].fix)
            )
            else "attempt",
            issued_state=held,
            parts_record=record,
            disputes=disputer_problem(sub.plan.assigned_role) is None
            and any(
                s.plan.assigned_role in owners_of("cross_nodes")
                for s in self.state.subtasks.values()
            ),
            reopened=sub.reopens,
            interfaces=self._shared_interfaces(sub.plan.assigned_role),
            merged_interfaces=reads.merged,
        )
        try:
            report = self._dispatcher.run(request, on_spawn=self._spawned)
        except WorktreeMisplacedError as exc:
            # No session was started: the run is where sandboxed sessions abort each
            # other's commands, and a person moves it.
            self._incident(subtask_id, "os_layer_misplaced", str(exc))
            return False
        found = self._session_findings(report)
        ruled = self._by_the_rule(subtask_id, report, found)
        if ruled is not None:
            # The owner's rule: a change that only adds restrictions is no incident. Recorded
            # before the session's end line, and every later session is held to the new limits.
            self._emit(ruled)
            found = None
        if found is not None:
            # Before anything says the session ended: a process killed after this line owes the
            # halt, and one killed before it finds the session again (``stop_leftovers``).
            self._findings(subtask_id, *found, first=True)
        for message in report.usage:
            self._emit(
                TokensUsed(
                    **self._env(),
                    attribution=f"session:{report.session_id}",
                    message_id=message.message_id,
                    usage=message.usage,
                    compaction=message.compaction,
                    abandoned=message.abandoned,
                    in_binary_totals=message.in_binary_totals,
                    window_bound=message.window_bound,
                )
            )
        account = report.account_unreconciled
        # A tampered stream wins: its account is neither recorded nor halted on, as a review's.
        if (
            account is not None
            and report.trajectory_tampered is None
            and not self._halts_on("session", account)
        ):
            self._record_account(subtask_id, account)
        env = self._env()
        self._emit(
            SessionEnded(
                **env,
                subtask_id=subtask_id,
                attempt=attempt,
                session_id=report.session_id,
                outcome=report.end.outcome,
                cause=report.end.cause,
                attempt_commit=report.attempt_commit,
                trajectory=report.trajectory,
                worktree=report.worktree,
                reading_verified=report.reading_verified,
                trajectory_seal=report.trajectory_seal,
                decisions_bytes=self._decisions_bytes(),
                policy_limits_sha256=report.policy_limits_sha256,
                observed_traffic=report.observed_traffic,
                flag_cache=report.flag_cache,
                policy_limits_unjudged=_unjudged(report),
                issued_spec_sha256=report.issued_spec_sha256,
                series=report.series,
                usage_limit=held_at(report.usage_limit, env["ts"]),
                account_windows=report.account_windows,
            )
        )
        if found is not None:
            self._findings(subtask_id, *found, first=False)
            return False
        spent = self.state.limit_reached(self.state.subtasks[subtask_id].attempts[-1])
        if report.end.outcome != "completed" and not spent:
            return False
        # A session that spent its attempt is over as a completed one is: what it may have written
        # in the journal is found now, before its attempt is rejected or another session runs.
        self._appends = report.hook_journal_appends
        if not self._journal_clean() or spent:
            return False
        return not report.node_files_halted or self._repair_node_files(subtask_id, attempt)

    def _other_incident(self, report: SessionReport) -> tuple[IncidentCause, str] | None:
        """The incident a session's end shows besides an exposure or an abort, if any.

        In the order a person reads them; the first found stops the run.
        """
        if report.trajectory_tampered is not None:
            # Something other than the runtime wrote the stream after its result:
            # nothing the session did is taken, and a person looks first.
            return "trajectory_tampered", report.trajectory_tampered
        if report.review_material_seen is not None:
            # The session read what only its reviewer reads, by a path no hook could
            # judge: its work is not taken, and a person looks first.
            # The canary itself is not written into the record a later session can read.
            return (
                "review_material_read",
                f"reviewer material in the stream of session {report.session_id}",
            )
        if report.withheld_problems is not None:
            # A file no session reads had a second name, changed, or could not be checked
            # when the attempt was committed: its work is not taken, and a person looks first.
            return "withheld_file_unsure", report.withheld_problems
        if report.placeholders_refused is not None:
            # Something stood at a path only the sandbox holds that is not its placeholder:
            # its work is not taken, and a person looks first.
            return "placeholder_refused", report.placeholders_refused
        if report.managed_drift is not None:
            # Settings above every source the hooks were installed in changed under the
            # session: nothing it did is taken, and a person looks first.
            return "managed_settings_changed", report.managed_drift
        # The account's policy limits are applied without a trace the hooks see: the session ran
        # under other limits than the run began with.
        limits = (
            self._limits_changed(
                LimitsSeen(
                    session_id=report.session_id,
                    kind="session",
                    new_sha256=report.policy_limits_sha256,
                )
            )
            if _unjudged(report) is None
            else None
        )
        # On a pin whose sessions fetch the flags and may be served a catalog, the run is held to
        # what it first saw: this session ran under other conditions. Beside other limits it is
        # said in the same words, which are then no change of the limits alone.
        traffic = traffic_change(self._traffic_baseline(), report.observed_traffic)
        changed = "; ".join(why for why in (limits, traffic) if why is not None)
        return ("managed_settings_changed", changed) if changed else None

    def _session_findings(
        self, report: SessionReport
    ) -> tuple[list[tuple[IncidentCause, str]], IncidentCause] | None:
        """Every incident a session's end shows, in the order written, and the halt's cause.

        An exposure first, so no other incident can leave it unlogged; then any other incident,
        which names the halt; then the possible abort beside it, the unverified reaping, and the
        graph journal the session's sentinel found rewritten.
        ``bwrap:`` in a result is the session's own output, which any command can print: no
        harness-side signal tells a real abort from a printed one, so it is recorded alongside,
        never in place of, anything else the end shows. ``None`` when it shows none.
        """
        found: list[tuple[IncidentCause, str]] = []
        if report.held_out_seen is not None:
            # The session displayed held-out material: the tier counts as exposed (ARCH-141).
            # The canary is not recorded.
            found.append(("held_out_read", f"held-out material in the stream of session "
                          f"{report.session_id}"))  # fmt: skip
        account = report.account_unreconciled
        if (
            account is not None
            and report.trajectory_tampered is None
            and self._halts_on("session", account)
        ):
            # The binary's totals do not bear out the session's account, on a stream the runtime
            # alone wrote: a person looks first. Alone, it is resolvable at a terminal; beside any
            # other finding the session's end is a findings line, neither lone nor resolvable, so
            # it never hides another incident.
            words = unreconciled_words(account)
            self._figures[words] = account
            found.append(("account_unreconciled", words))
        other = self._other_incident(report)
        if other is not None:
            found.append(other)
        if report.os_layer_aborted:
            found.append(
                ("os_layer_aborted", _possible_abort(report.session_id, report.os_layer_aborted))
            )
        if report.reaper_unverified:
            # A command's output was cut where its survivor reaper's last word stands: what it
            # started may have lived on. Its work is not taken, and a person looks first.
            found.append(
                (
                    "reaper_unverified",
                    _unverified_reaping(report.session_id, report.reaper_unverified),
                )
            )
        if report.journal_rewritten:
            # The store's earlier lines are not known to be the run's any more: no session starts
            # on them, whatever this one's end was, and a person looks first. Last, so it takes
            # no other finding's place as the halt's cause.
            found.append(("foreign_journal_line", _rewritten_journal(
                f"session {report.session_id}")))  # fmt: skip
        if not found:
            return None
        # The halt: the other incident's cause, else the exposure's, else the first found.
        halt = other[0] if other is not None else found[0][0]
        return found, halt

    def _findings(
        self,
        subtask_id: str | None,
        found: list[tuple[IncidentCause, str]],
        halt: IncidentCause,
        *,
        first: bool,
    ) -> None:
        """A site's findings: with ``first`` the line that records them, else the rest and the halt.

        Two or more are recorded in one line first, which a process taking over after a kill
        writes the rest from: each incident, then the one halt. One is its own incident first;
        its halt is its own cause, which the record then owes.
        """
        if first:
            listed = tuple(SessionFinding(cause=cause, detail=detail) for cause, detail in found)
            self._emit(
                FindingsRecorded(**self._env(), subtask_id=subtask_id, findings=listed, halt=halt)
                if len(found) > 1
                else Incident(
                    **self._env(),
                    subtask_id=subtask_id,
                    cause=found[0][0],
                    detail=found[0][1],
                    account=self._figures_of(*found[0]),
                    limits=self._limits_of(*found[0]),
                )
            )
            return
        for cause, detail in found if len(found) > 1 else ():
            self._emit(Incident(**self._env(), subtask_id=subtask_id, cause=cause, detail=detail))
        self._halt_for(subtask_id, halt)

    def _owed_halt(self) -> None:
        """The halt the record owes, after the incidents a findings line names and none follows.

        A process killed between a site's incidents, or between them and the halt.
        """
        listed = self.state.findings
        if listed is not None:
            for found in listed.findings[self.state.findings_written :]:
                self._emit(
                    Incident(
                        **self._env(),
                        subtask_id=listed.subtask_id,
                        cause=found.cause,
                        detail=found.detail,
                    )
                )
            self._halt_for(listed.subtask_id, listed.halt)
            return
        owed = self.state.owed_halt()
        if owed is not None:
            self._halt_for(owed.subtask_id, owed.cause)

    def _find_nodes(self, role: str) -> dict[str, frozenset[str]]:
        """The parts a session of ``role`` was told to write a find record for, as the check's.

        At level 5 with a parts record released, each part of the role no person has (every part
        not ``have``); empty, and not passed, otherwise, so every other check is as before.
        """
        released = self.state.parts_released
        if self.config.autonomy != "level5" or released is None:
            return {}
        roles = {c.node: c.role for c in self.state.components or ()}
        nodes = frozenset(
            part.node
            for part in released.components
            if part.choice != "have" and roles.get(part.node) == role
        )
        return {"find_nodes": nodes} if nodes else {}

    def _parts_record_holds(self, subtask_id: str) -> tuple[bool, IssuedState | None]:
        """The parts record a session reads, built again and held to the line that released it.

        ``(True, None)`` for a run that issues none: it did not ask, or its plan names no part.
        ``(True, record)`` where the record the plan and the released decisions give now is the
        one the release line named, by its digest and length. ``(False, None)`` after an incident
        where it is not: a line the record was built from, or the code that builds it, has
        changed since the run was released, and nothing is handed to a session or a reviewer.
        """
        released = self.state.parts_released
        components = self.state.components or ()
        if released is None or not components:
            return True, None
        taken = []
        for named in released.components:
            decided = self.state.taken[named.item_id]
            body = (
                None if named.parts is None else PartsBody.model_validate(named.parts.model_dump())
            )
            taken.append(
                TakenPart(
                    item_id=named.item_id,
                    choice=named.choice,
                    body=body,
                    operator=decided.resolved_by,
                    decided_ts=decided.decided_ts,
                )
            )
        data = parts_record(components, taken)
        if (hashlib.sha256(data).hexdigest(), len(data)) != (
            released.record_sha256,
            released.record_length,
        ):
            detail = (
                f"the parts record the release at line {released.seq} named is not what the "
                "run's record gives now"
            )
            self._incident(subtask_id, "parts_record_mismatch", detail)
            return False, None
        return True, IssuedState(
            text=data.decode("utf-8"), sha256=released.record_sha256, length=released.record_length
        )

    def _state_holds(self, subtask_id: str) -> IssuedState | None:
        """Integration's issued state, built again from the record and held to its window's line.

        Replay holds the line to its place and form, never to the bytes, so a recorded log stays
        readable whatever the document's wording becomes. Before the review the bytes are held
        here: a record that no longer gives what was issued halts the run, and nothing is handed
        to the reviewer. Within one process this compares the record as this process read it, so
        it catches a rewrite of the log (a line the state was built from, or the state's own line)
        only across a takeover: a process that replayed the file after the state was issued. The
        file the session reads is held by the dispatcher, which reads it back before the session
        is installed and holds it to the line's digest and length.
        """
        line = self.state.subtasks[subtask_id].attempts[-1].issued
        data = issued_state(self.state)
        if line is None or (hashlib.sha256(data).hexdigest(), len(data)) != (
            line.sha256,
            line.length,
        ):
            where = f"at line {line.seq}" if line is not None else "in this window"
            detail = (
                f"integration's issued state recorded {where} is not what the run's record gives "
                "now"
            )
            self._incident(subtask_id, "issued_state_mismatch", detail)
            return None
        return IssuedState(text=data.decode("utf-8"), sha256=line.sha256, length=line.length)

    def _spec_commit(self, subtask_id: str | None = None) -> str | None:
        """The commit that issued ``subtask_id``'s specification: the decomposition's.

        A restart's successor's is the restart's own commit, which holds its specification.
        """
        restarted = self.state.issued_commit(subtask_id) if subtask_id is not None else None
        if restarted is not None:
            return restarted
        return next((e.spec_commit for e in self.log.events if isinstance(e, Decomposed)), None)

    def _shared_interfaces(self, role: str) -> tuple[str, ...]:
        """The interfaces the recorded contract pairs hold ``role`` to, either side, in id order.

        By role, as a clause reads a module's nodes: so a closing pass, which no pair names by
        its subtask, is told the interfaces its role produces, as the opening pass is.
        """
        return tuple(
            sorted(
                {
                    interface
                    for pair in self.state.contract_pairs or ()
                    if role in (pair.producer.role, pair.consumer.role)
                    for interface in pair.interfaces
                }
            )
        )

    def _policy_baseline(self) -> str | None:
        """The policy limits every session is held to: the decomposition call's, as resolved since.

        Moved only by a resolution on the record (:class:`IncidentResolved`), as the replay does.
        """
        return self.state.policy_baseline

    def _by_the_rule(
        self, subtask_id: str, report: SessionReport, found: object
    ) -> IncidentResolved | None:
        """The owner's rule's resolution of the session's change of policy limits, if it applies.

        Only where that change is all the session's end shows (``found`` is its lone finding),
        both limits are files held to their digests, and the change only adds restrictions set to
        ``allowed: false``. Any other change is the incident it was, for a person to resolve.
        """
        baseline, now = self._policy_baseline(), report.policy_limits_sha256
        changed = policy_limits_change(baseline, now) if _unjudged(report) is None else None
        lone = ([("managed_settings_changed", changed)], "managed_settings_changed")
        if changed is None or baseline is None or now is None or found != lone:
            return None
        try:
            before = run_limits(self.run_dir, baseline, self.state.reviews_limits)
            after = read_limits(session_limits(self.run_dir, report.session_id), now)
            if before is None or after is None:
                return None
            changes, omitted = policy_diff(before, after)
        except (UnshowableKeyError, RunStateError):
            return None
        if not stricter_only(changes, omitted):
            return None
        return IncidentResolved(
            **self._env(),
            subtask_id=subtask_id,
            session_id=report.session_id,
            by=RULE,
            reason=RULE_REASON,
            rule=True,
            old_sha256=baseline,
            new_sha256=now,
            changes=changes,
            omitted=omitted,
        )

    def _traffic_baseline(self) -> ObservedTraffic | None:
        """The catalog and flags the run first saw: the decomposition call's, else a session's.

        A run given its plan directly has no decomposition call, so its first session that
        read a log, a role session's or a review's, sets what every later session is held to.
        """
        for event in self.log.events:
            if isinstance(event, Decomposed) and event.observed_traffic is not None:
                return event.observed_traffic
        for event in self.log.events:
            if isinstance(event, SessionEnded):
                seen: tuple[ObservedTraffic | None, ...] = (event.observed_traffic,)
            elif isinstance(event, ReviewRan):
                seen = tuple(m.observed_traffic for m in event.result.managed)
            elif isinstance(event, ReviewUnavailable):
                seen = tuple(m.observed_traffic for m in event.managed)
            else:
                continue
            first = next((s for s in seen if s is not None), None)
            if first is not None:
                return first
        return None

    def _repair_node_files(self, subtask_id: str, attempt: int) -> bool:
        """Reopen the store so recovery rebuilds node files from the journal, before any read."""
        try:
            repaired, quarantined = self._graph.reopen()
        except DesignStateError as exc:
            self._incident(subtask_id, "node_files_unrecoverable", str(exc))
            return False
        self._emit(
            NodeFilesRepaired(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                repaired=repaired,
                quarantined=quarantined,
            )
        )
        return True

    def _recordable(self, subtask_id: str, attempt: int, check: ChangeCheck) -> ChangeCheck:
        """``check``, or the dispute's refusal if a dispute it read cannot be a line of the record.

        Tried before the check's own line: a session's file never stops the loop, and a line that
        could not be built or written would fail the same way on every resume.
        """
        for found in check.disputes:
            try:
                DisputeRecorded(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    position=found.position,
                    reason=found.reason,
                ).model_dump_json()
            except ValueError:
                path = f"{DISPUTES_DIR}/{found.position.node_id}.{found.position.name}.json"
                why = {"reason": f"{path}: {UNRECORDABLE}", "subject": path, "disputes": ()}
                return check.model_copy(update={"refused_by": "dispute", **why})
        return check

    def _incident(self, subtask_id: str | None, cause: IncidentCause, detail: str) -> None:
        self._emit(Incident(**self._env(), subtask_id=subtask_id, cause=cause, detail=detail))
        self._halt_for(subtask_id, cause)

    def _halt_for(self, subtask_id: str | None, cause: IncidentCause) -> None:
        where = f" in {subtask_id}" if subtask_id else ""
        self._emit(Halted(**self._env(), reason="incident", detail=f"{cause}{where}"))

    def _active(self) -> tuple[str | None, AttemptState | None]:
        """The active subtask the journal is accounted for, and its latest attempt.

        The one with a write intended and not yet recorded as done, whatever comes before it in
        the plan; else the one at work; else, where every active one waits for its next attempt,
        the first of them.
        """
        active = [
            sub
            for sub in (self.state.subtasks[s] for s in self.state.order)
            if sub.status == "active" and sub.attempts
        ]
        pending = next((sub for sub in active if sub.attempts[-1].pending is not None), None)
        found = pending or self.state.working() or (active[0] if active else None)
        return (found.plan.subtask_id, found.attempts[-1]) if found is not None else (None, None)

    def _held_journal(self) -> bytes:
        """The journal's bytes, held to the newest fingerprint this process knows.

        Every line the loop itself judges comes from this read. The gate, the contract step and
        the check of the recorded results open the journal again right after a comparison, so what
        they read is held to it only at the next one. The fingerprint is the last on the record,
        the decomposition's or a landed write's, or, where the journal was accounted for past
        that, the one this process took then: a run whose log is older than the field, or was
        given its plan with no decomposition, is so held from this process's start on.

        Raises:
            JournalChangedError: the bytes are others, end before that revision, or cannot be
                read; the message is the incident's detail.
        """
        try:
            data = self._graph.journal_bytes()
            known = [one for one in (self.state.journal_print, self._settled) if one is not None]
            if known:
                require_fingerprint(data, *max(known, key=lambda one: one[0]))
        except OSError as exc:
            msg = f"the graph journal could not be read ({exc.strerror or type(exc).__name__})"
            raise JournalChangedError(_changed_journal(msg)) from exc
        except JournalChangedError as exc:
            raise JournalChangedError(_changed_journal(str(exc))) from exc
        return data

    def _journal_lines(self) -> list[JournalLine]:
        """Every journal record, from bytes held to the fingerprint.

        Raises:
            JournalChangedError: as :meth:`_held_journal`.
            CorruptRecordError: a line is not one the store could have written.
        """
        return self._graph.records_in(self._held_journal(), 0)

    def _landed(
        self, subtask_id: str | None, node_id: str, payload_sha256: str, revision: int
    ) -> str | None:
        """The fingerprint of the journal with the write just made; ``None`` if the run halted.

        From one read: the bytes before the write are held to the fingerprint before it, the line
        at ``revision`` to the write that was intended, and those bytes are what is recorded.
        """
        try:
            data = self._held_journal()
            lines = self._graph.records_in(data, revision - 1)
        except DesignStateError as exc:
            self._incident(subtask_id, "foreign_journal_line", str(exc))
            return None
        taken = journal_fingerprint(data, revision)
        if (
            taken is not None
            and lines
            and (lines[0].rev, lines[0].node_id) == (revision, node_id)
            and payload_digest(lines[0].payload) == payload_sha256
        ):
            return taken
        detail = f"journal revision {revision} is not the write of {node_id} the run just made"
        self._incident(subtask_id, "foreign_journal_line", detail)
        return None

    def _journal_clean(self) -> bool:
        """Account for every canonical journal line after the recorded head.

        First the lines before it are held to the fingerprint. A write recorded here was read in
        the same bytes, so its own fingerprint is of bytes that were held to the one before it.

        A line that is the pending intended write is the orchestrator's own and is
        recorded as done. Any other line is foreign: the run halts as an incident,
        and the store is not reopened, because recovery would replay the line as
        genuine.
        """
        subtask_id, now = self._active()
        try:
            data = self._held_journal()
            tail = self._graph.records_in(data, self.state.journal_head)
        except DesignStateError as exc:
            self._incident(subtask_id, "foreign_journal_line", str(exc))
            return False
        for line in tail:
            owed = self.state.parts_pending
            if now is None and owed is not None and self._own_parts_line(line, owed):
                self._emit(
                    PartsWriteDone(
                        **self._env(),
                        node_id=line.node_id,
                        revision=line.rev,
                        journal_sha256=journal_fingerprint(data, line.rev),
                    )
                )
                continue
            pending = now.pending if now is not None else None
            own = (
                pending is not None
                and line.rev == pending.expected_revision
                and line.node_id == pending.node_id
                and payload_digest(line.payload) == pending.payload_sha256
            )
            if own and pending is not None and subtask_id is not None:
                self._emit(
                    WriteDone(
                        **self._env(),
                        subtask_id=subtask_id,
                        attempt=pending.attempt,
                        node_id=line.node_id,
                        revision=line.rev,
                        journal_sha256=journal_fingerprint(data, line.rev),
                    )
                )
                continue
            detail = (
                f"journal revision {line.rev}, a {line.op} of {line.node_id}, was not written "
                "by the orchestrator"
            )
            if self._appends:
                detail += "; the hook log recorded: " + " | ".join(self._appends)
            self._incident(subtask_id, "foreign_journal_line", detail)
            return False
        head = self.state.journal_head
        settled = journal_fingerprint(data, head)
        if settled is None:
            detail = _changed_journal(
                f"the graph journal is missing or ends before revision {head}, which the run "
                "recorded"
            )
            self._incident(subtask_id, "foreign_journal_line", detail)
            return False
        self._settled = (head, settled)
        self._graph.hold()
        return self._declared_hold(subtask_id)

    def _declared_hold(self, subtask_id: str | None) -> bool:
        """Every declared quantity at the journal's head is one a landed parts write wrote.

        Only the parts writer declares, and the record names each write that landed with the
        digest of its whole payload. A declared quantity the landed writes do not account for,
        or a landed line the journal no longer holds as it landed, reached the journal past the
        store's guard: an integrity fault, an incident and a halt, never a repair. Taken after an
        attempt's journal step, after the parts writes, and whenever the journal is accounted for,
        so a process killed between a landed write and this check makes it when it next starts.
        Nothing is recorded when it holds.
        """
        try:
            lines = self._journal_lines()
        except DesignStateError as exc:
            self._incident(subtask_id, "foreign_journal_line", str(exc))
            return False
        problem = unlanded_declared(lines, self.state.parts_landed)
        if problem is None:
            return True
        self._incident(subtask_id, "foreign_journal_line", problem)
        return False

    @staticmethod
    def _own_parts_line(line: JournalLine, owed: PartsWriteIntended) -> bool:
        """Whether a journal line is the parts write the run intended and did not see land."""
        return (
            line.rev == owed.expected_revision
            and line.node_id == owed.node_id
            and payload_digest(line.payload) == owed.payload_sha256
        )

    def _release_parts(self) -> None:
        """Write what the decisions owe, each node behind an intent, then release the run.

        The values are read from the decisions file, held to the digest each decision's line
        names, and written through the store's ``declare`` only. A process killed between an
        intent and its write finds the pending intent on the record, accounts for the journal
        line if it landed (:meth:`_journal_clean`), and otherwise intends the same write again.
        The release names every component with what it stated, and the record a role reads.
        """
        state = self.state
        components = state.components or ()
        try:
            resolutions = {d.item_id: d for _, d in read_queue(self.run_dir).decisions}
        except QueueError as exc:
            if not self._decisions_unreadable(exc):
                raise
            return
        taken: list[TakenPart] = []
        for item_id in state.parts_ids:
            decided = state.taken[item_id]
            said = resolutions.get(item_id)
            body = None if said is None or decided.position == "find" else said.parts
            digest = None if body is None else parts_sha256(body)
            if digest != decided.parts_sha256:
                detail = f"item {item_id}: the decisions file no longer states what was taken"
                self._incident(None, "queue_item_mismatch", detail)
                return
            taken.append(
                TakenPart(
                    item_id=item_id,
                    choice=decided.position,  # type: ignore[arg-type]  # have, make or find
                    body=body,
                    operator=decided.resolved_by,
                    decided_ts=decided.decided_ts,
                )
            )
        owners = owners_of("cross_nodes")
        owed = parts_writes(
            components,
            state.parts_ids,
            {part.item_id: part for part in taken},
            owners[0] if len(owners) == 1 else None,
            frozenset(node for node, _, _ in state.parts_landed),
        )
        # A write is owed again where the node's last landed payload is not this round's.
        latest = {node: digest for node, digest, _ in state.parts_landed}
        for write in owed:
            if latest.get(write.node_id) == write.payload_sha256:
                continue
            self._held_journal()
            expected = state.journal_head + 1
            self._emit(
                PartsWriteIntended(
                    **self._env(),
                    node_id=write.node_id,
                    item_id=write.item_id,
                    parts=None
                    if write.body is None
                    else StatedPart.model_validate(write.body.model_dump()),
                    actor_role=write.owner_role,
                    payload_sha256=write.payload_sha256,
                    expected_revision=expected,
                )
            )
            try:
                revision = (
                    self._graph.withdraw(write.payload)
                    if write.withdraws
                    else self._graph.declare(write.payload, (write.item_id,))
                )
            except StoreStaleError:
                if self._journal_clean():
                    detail = "the store handle went stale"
                    self._incident(None, "foreign_journal_line", detail)
                return
            except StoreRefusalError as exc:
                self._incident(None, "store_refusal", f"{exc} ({exc.context.get('reason')})")
                return
            if revision != expected:
                self._incident(None, "foreign_journal_line", f"revision {revision}, not {expected}")
                return
            taken_print = self._landed(None, write.node_id, write.payload_sha256, revision)
            if taken_print is None:
                return
            self._emit(
                PartsWriteDone(
                    **self._env(),
                    node_id=write.node_id,
                    revision=revision,
                    journal_sha256=taken_print,
                )
            )
        if not self._declared_hold(None):
            return
        if not self._release_gated():
            return
        if owed:
            self._graph.commit("Parts the person declared\n")
        record = parts_record(components, taken)
        self._emit(
            PartsReleased(
                **self._env(),
                components=tuple(
                    ReleasedPart(
                        item_id=part.item_id,
                        node=component.node,
                        choice=part.choice,
                        parts=None
                        if part.body is None
                        else StatedPart.model_validate(part.body.model_dump()),
                    )
                    for component, part in zip(components, taken, strict=True)
                ),
                record_sha256=hashlib.sha256(record).hexdigest(),
                record_length=len(record),
            )
        )

    def _release_gated(self) -> bool:
        """Whether the declared values may be released: no interface contradicts, the gate passed.

        Taken once the writes of a round have landed. An interface a domain produced that holds
        a declared name with another value raises its part again, and the gate is not called.
        Otherwise one gate call at subtask scope judges the view above the head before the first
        parts write (every round from the same base, so every declared node is judged again), in
        the run's mode; under ``off`` the skip is recorded. A blocking result under ``on`` raises
        every part it names again. A run that wrote no declared value calls no gate. A process
        killed after the gate's line acts on that line and does not call the gate again.
        """
        state = self.state
        base = state.parts_base
        if base is None:
            return True
        ran = state.parts_gate
        if ran is None:
            contradicted = self._contradicted()
            if contradicted is None:
                return False
            if contradicted:
                self._emit(PartsRaisedAgain(**self._env(), cause="interface", parts=contradicted))
                return False
            mode = self.config.gate_mode
            result: GateResult | None = None
            if mode != "off":
                if self._gate is None:
                    msg = f"the release's gate cannot pass: gate mode {mode!r}, no gate registered"
                    raise GateNotRegisteredError(msg, gate_mode=mode)
                decomposed = next(e for e in self.log.events if isinstance(e, Decomposed))
                artefact = release_artefact(
                    graph_root=str(self._graph.root),
                    base_revision=base,
                    run_dir=self.run_dir,
                    commit=decomposed.spec_commit,
                )
                self._held_journal()  # the gate reads the store itself
                result = require_mode(self._gate.check(artefact, mode=mode), mode)
            self._emit(PartsGateRan(**self._env(), base_revision=base, result=result))
            ran = self.state.parts_gate
        if (
            ran is None
            or ran.result is None
            or ran.result.verdict != "fail"
            or ran.gate_mode != "on"
        ):
            return True
        holder = self.state.parts_holder
        blocking = [r for r in ran.result.checks if r.outcome == "fail" and r.blocking]
        raised: list[RaisedPart] = []
        for component in blocked_parts(ran.result, holder):
            said = [r.message for r in blocking if holder.get(r.node or "") == component]
            raised.append(
                self._raised(
                    component,
                    "the gate blocked its declared values: "
                    + ("; ".join(said) or ran.result.finding),
                )
            )
        self._emit(PartsRaisedAgain(**self._env(), cause="gate", parts=tuple(raised)))
        return False

    def _raised(self, component: str, why: str) -> RaisedPart:
        """The next round of ``component``'s item, and why it is raised again."""
        state = self.state
        nodes = [c.node for c in state.components or ()]
        now = state.parts_ids[nodes.index(component)]
        return RaisedPart(item_id=raised_again_id(now) or now, node=component, why=why)

    def _contradicted(self) -> tuple[RaisedPart, ...] | None:
        """Each part an interface a domain produced contradicts, or ``None`` if the run halted."""
        state = self.state
        try:
            lines = self._journal_lines()
        except DesignStateError as exc:
            self._incident(None, "foreign_journal_line", str(exc))
            return None
        head = {line.node_id: line.payload for line in sorted(lines, key=lambda one: one.rev)}
        owners = owners_of("cross_nodes")
        found = contradictions(
            head, list(state.parts_holder), owners[0] if len(owners) == 1 else None
        )
        said: dict[str, list[str]] = {}
        for one in found:
            said.setdefault(state.parts_holder[one.node_id], []).append(
                f"interface {one.interface} holds {one.name} as {one.held}, and the part was "
                f"declared with {one.declared} on {one.node_id}"
            )
        ordered = dict.fromkeys(state.parts_holder.values())
        return tuple(self._raised(c, "; ".join(said[c])) for c in ordered if c in said)

    def _apply(self, subtask_id: str, attempt: int, commit: str, role: str) -> bool:
        """Write the attempt's proposals into the canonical store, each behind an intent."""
        self._held_journal()  # the review or the person before this may have taken long
        now = self.state.subtasks[subtask_id].attempts[-1]
        try:
            proposals = self._graph.proposals(subtask_id, commit, role)
        except ProposalRefusedError as exc:
            self._incident(subtask_id, "store_refusal", f"after a clean pre-check: {exc}")
            return False
        for payload in proposals:
            node_id = str(payload["id"])
            if node_id in now.applied:
                continue
            expected = self._intend(subtask_id, now, node_id, payload_digest(payload), role)
            try:
                revision = self._graph.write(payload, role)
            except StoreStaleError:
                # The journal moved underneath the handle: something appended that
                # the orchestrator did not. Never reopen and continue.
                if self._journal_clean():
                    self._incident(
                        subtask_id, "foreign_journal_line", "the store handle went stale"
                    )
                return False
            except StoreRefusalError as exc:
                self._incident(subtask_id, "store_refusal", f"{exc} ({exc.context.get('reason')})")
                return False
            if revision != expected:
                self._incident(
                    subtask_id, "foreign_journal_line", f"revision {revision}, not {expected}"
                )
                return False
            landed = self._landed(subtask_id, node_id, payload_digest(payload), revision)
            if landed is None:
                return False
            self._emit(
                WriteDone(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    node_id=node_id,
                    revision=revision,
                    journal_sha256=landed,
                )
            )
        followed = now.changes.followed if now.changes is not None else ()
        if not self._apply_followed(subtask_id, attempt, role, followed):
            return False
        if not self._declared_hold(subtask_id):
            return False
        if proposals or followed:
            self._graph.commit(f"Nodes of subtask {subtask_id}, attempt {attempt}\n")
        return True

    def _intend(
        self, subtask_id: str, now: AttemptState, node_id: str, payload_sha256: str, role: str
    ) -> int:
        """Put the intent of a store write on the record; the revision the write must take.

        A process stopped between an intent and its write left the intent on the record, and the
        journal, accounted for before anything is written, showed that the write never landed.
        The same write is then made under that intent, never a second one. An intent of any other
        write is no cover for this one: the writer refuses the new line.
        """
        self._held_journal()
        expected = self.state.journal_head + 1
        left = now.pending
        if left is not None and (
            left.node_id,
            left.payload_sha256,
            left.actor_role,
            left.expected_revision,
        ) == (node_id, payload_sha256, role, expected):
            return expected
        self._emit(
            WriteIntended(
                **self._env(),
                subtask_id=subtask_id,
                attempt=now.number,
                node_id=node_id,
                payload_sha256=payload_sha256,
                actor_role=role,
                expected_revision=expected,
            )
        )
        return expected

    def _apply_followed(
        self,
        subtask_id: str,
        attempt: int,
        role: str,
        followed: tuple[FollowedInterface, ...],
    ) -> bool:
        """Write each interface the change check followed, after the proposals, behind an intent.

        The record holds both ends: the change check's line was taken only as the derivation of
        what it records, and an intent only as that line's revision, after the joined nodes were
        written as the payloads it records (``RunState``'s rules, applied as each line is
        written). The store's own method holds the revision to the interface and the joined
        nodes as the journal has them, and refuses anything else.
        """
        now = self.state.subtasks[subtask_id].attempts[-1]
        for entry in followed:
            if entry.interface in now.applied:
                continue
            expected = self._intend(subtask_id, now, entry.interface, entry.payload_sha256, role)
            try:
                revision = self._graph.follow(entry.after, role, entry.joined)
            except StoreStaleError:
                if self._journal_clean():
                    self._incident(
                        subtask_id, "foreign_journal_line", "the store handle went stale"
                    )
                return False
            except StoreRefusalError as exc:
                self._incident(subtask_id, "store_refusal", f"{exc} ({exc.context.get('reason')})")
                return False
            if revision != expected:
                self._incident(
                    subtask_id, "foreign_journal_line", f"revision {revision}, not {expected}"
                )
                return False
            landed = self._landed(subtask_id, entry.interface, entry.payload_sha256, revision)
            if landed is None:
                return False
            self._emit(
                WriteDone(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    node_id=entry.interface,
                    revision=revision,
                    journal_sha256=landed,
                )
            )
        return True

    def _judge(self, subtask_id: str, attempt: int) -> bool:
        """Reading, changes, gate, review, decision. True if the attempt was merged."""
        sub = self.state.subtasks[subtask_id]
        role = sub.plan.assigned_role
        session = sub.attempts[-1].session
        if session is None or not (
            session.attempt_commit and session.trajectory and session.worktree
        ):
            msg = "an attempt judged without a completed session"
            raise RunStateError(msg, subtask=subtask_id, attempt=str(attempt))
        self._stage(subtask_id, attempt, "verify_reading")
        if not session.reading_verified:
            self._reject(subtask_id, attempt, Finding(source="reading", text=UNREAD))
            return False
        self._stage(subtask_id, attempt, "implement")
        # Only the cross-nodes owner's opening pass follows its interfaces.
        follows = self.state.follows(subtask_id) if role in owners_of("cross_nodes") else None
        check = self._decisions_refusal(
            subtask_id,
            session.attempt_commit,
            self._sign_off_refusal(
                self._recordable(
                    subtask_id,
                    attempt,
                    self._changes.check(
                        subtask_id,
                        session.attempt_commit,
                        role,
                        series=session.series,
                        follows=follows,
                        **self._find_nodes(role),
                    ),
                )
            ),
        )
        stated: tuple[StatedAssumption, ...] = ()
        returned: tuple[ReturnedPlain, ...] = ()
        if self.config.assumptions == "on":
            check, stated = self._assumptions_checked(
                subtask_id, role, session.attempt_commit, check
            )
            if check.refused_by is None:
                returned = self._returned_plain(subtask_id, role, session.attempt_commit)
        settled = self._withdrawn_apart(subtask_id, check)
        if settled is None:
            return False
        check = settled
        self._emit(
            ProposalsChecked(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                checked_commit=session.attempt_commit,
                **check.model_dump(exclude={"declaration", "disputes", "exports"}),
            )
        )
        if check.refused_by is not None and check.reason is not None:
            finding = Finding(source=check.refused_by, text=check.reason, subject=check.subject)
            self._reject(subtask_id, attempt, finding)
            return False
        if check.declaration is not None:
            # The writer refuses the line unless the register names this role as the one owner of
            # completion, and a refusal there records nothing: the register is asked first, as
            # before a completion line, and the run halts with the cause on the record.
            why = completion_owner_problem(role)
            if why is not None:
                self._incident(subtask_id, "duty_breach", f"subtask {subtask_id}: {why}")
                return False
            self._emit(
                CompletionDeclared(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    modules=check.declaration.modules,
                    declaration_sha256=check.declaration.sha256,
                )
            )
        for dispute in check.disputes:
            self._emit(
                DisputeRecorded(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    position=dispute.position,
                    reason=dispute.reason,
                )
            )
        for one in stated:
            # The session's words in each go to its reviewer and may come back in a finding.
            if not self._assumption_clean(subtask_id, one):
                return False
        for one in stated:
            self._emit(
                AssumptionStated(
                    **self._env(), subtask_id=subtask_id, attempt=attempt, assumption=one
                )
            )
        # What the attempt's last session was issued of the interfaces it reads, as the record
        # stood at its spawn: its reviewer is shown the lines its order ended with, in a person's
        # order too, and each interface it read as merged in place of its worktree's copy.
        read = merged_values.told(self.log.events, self.state, subtask_id, attempt)
        order = self._instruction(subtask_id, attempt)[1]
        if order is not None and read.lines:
            order = order.model_copy(
                update={"instruction": merged_values.ordered(order.instruction, read.lines)}
            )
        withdrawn = self._withdrawn_shown(subtask_id)
        if withdrawn is None:
            return False
        artefact = Artefact(
            subtask_id=subtask_id,
            attempt=attempt,
            assigned_role=role,
            attempt_commit=session.attempt_commit,
            worktree=session.worktree,
            graph_root=check.graph_root,
            trajectory=session.trajectory,
            trajectory_sha256=session.trajectory_seal.sha256 if session.trajectory_seal else None,
            trajectory_length=session.trajectory_seal.length if session.trajectory_seal else None,
            scopes=self._scopes(subtask_id),
            base_revision=self.state.journal_head,
            base_commit=self._merger.review_base(session.attempt_commit),
            issued_spec=self._issued_spec(sub.plan.spec_path, session),
            earlier_sessions=self._earlier_sessions(subtask_id, attempt),
            series=self._attempt_series(subtask_id, attempt, check.series_checks),
            ordered_by_person=order,
            followed=check.followed,
            exports=check.exports,
            interfaces_issued=merged_values.shown(read),
            assumptions=tuple(line.assumption for line in sub.attempts[-1].assumptions),
            returned_plain=returned,
            withdrawn=withdrawn,
        )
        self._stage(subtask_id, attempt, "gate")
        mode = self.config.gate_mode
        result: GateResult | None = None
        if mode == "off":
            self._emit(
                GateSkipped(
                    **self._env(), subtask_id=subtask_id, attempt=attempt, reason="gate_mode=off"
                )
            )
        else:
            if self._gate is None:
                msg = f"the gate stage cannot pass: gate mode is {mode!r} and no gate is registered"
                raise GateNotRegisteredError(msg, gate_mode=mode)
            self._held_journal()  # the gate reads the store itself
            result = require_mode(self._gate.check(artefact, mode=mode), mode)
            self._emit(
                GateRan(**self._env(), subtask_id=subtask_id, attempt=attempt, result=result)
            )
        if not self._arbitrate(subtask_id, attempt, result):
            return False
        now = sub.attempts[-1]
        if result is not None and result.verdict == "fail" and mode == "on":
            self._reject(subtask_id, attempt, Finding.from_gate(result))
            return False
        if now.queued:
            return False  # a person rules on the dispute: the escalation decision comes next
        if self.state.sized(now):
            self._reject(subtask_id, attempt, self._sized_finding(now))
            return False
        # The reviewer reads the trajectory: it must still be what was sealed.
        if not self._trajectories_hold(subtask_id, [session]):
            return False
        # And the earlier attempts' no review judged, whose work is in this commit: their scan
        # hits go to this review, each to be confirmed or dismissed as its own are (ARCH-133).
        # Only in a run that acts on decisions, where those hits decide what an approve does, as
        # the scan before review runs only there; a run that records is reviewed as it always was.
        earlier = self._unjudged_earlier(subtask_id, attempt) if self._acts() else []
        if earlier is None:
            return False
        if earlier:
            artefact = artefact.model_copy(update={"unjudged": tuple(u for u, _ in earlier)})
        if subtask_id == self.state.completion_subtask:
            # And the issued state its session read: still what the record gives.
            held = self._state_holds(subtask_id)
            if held is None:
                return False
            artefact = artefact.model_copy(update={"integration_state": held})
        whole, record = self._parts_record_holds(subtask_id)
        if not whole:
            return False
        if record is not None:
            artefact = artefact.model_copy(update={"parts_record": record})
        self._environment_before_a_spawn()
        self._stage(subtask_id, attempt, "review")
        if self.config.reviewers == "off":
            # An ablation run's arm: no reviewer is invoked, and the gate's result alone decides.
            # The gate's order above is every value's, so an attempt it refused under on never
            # reaches this stage, and the merge below is held to the same gate condition.
            self._emit(
                ReviewSkipped(
                    **self._env(), subtask_id=subtask_id, attempt=attempt, reason="reviewers=off"
                )
            )
            self._stage(subtask_id, attempt, "decide")
            return self._merge_attempt(subtask_id, attempt)
        reviewer = self._reviewers[role]
        # The implementer's model is read from the run's record on disk, never from the
        # configuration object this loop was handed: what the check compares must be
        # what the run recorded, whatever a caller holds.
        require_separate_models(
            implementer=recorded_implementer(self.run_dir, subtask_id), reviewer=reviewer.model
        )
        review = self._review(reviewer, artefact)
        if review is None:
            return False  # no verdict: the subtask goes to a person, no attempt spent
        if review.reviewer_model != reviewer.model:
            msg = "a reviewer reported a model other than the one it is pinned to"
            raise ReviewerNotRegisteredError(msg, role=role, reported=review.reviewer_model)
        arm_s = "generalist" if self.config.reviewers == "generalist" else "paired"
        if (review.rubric_kind or "paired") != arm_s:
            # Before any line of the review: a verdict of another arm's rubric is not this run's.
            msg = "a reviewer judged with a rubric other than the one the run's reviewers name"
            raise ReviewerNotRegisteredError(
                msg, role=role, reviewers=self.config.reviewers, rubric=str(review.rubric_kind)
            )
        for message in review.usage:
            self._emit(
                TokensUsed(
                    **self._env(),
                    attribution=f"reviewer:{review.session_id}",
                    message_id=message.message_id,
                    usage=message.usage,
                    compaction=message.compaction,
                    abandoned=message.abandoned,
                    in_binary_totals=message.in_binary_totals,
                    window_bound=message.window_bound,
                )
            )
        if review.unreconciled is not None:
            self._record_account(subtask_id, review.unreconciled)
        # An earlier attempt is judged only where the verdict confirmed or dismissed every one of
        # its hits, by answers naming it: a reviewer that left one unanswered or only noted it
        # judged none of that attempt, which stays unjudged. The line records what it was shown.
        # Only the hits its packet carried: where the attempt is a written account the scan is not
        # run, the packet shows no earlier hit, and a review cannot have judged one.
        shown = (
            tuple(hit for _, hits in earlier for hit in hits)
            if indicator_scan_runs(artefact)
            else ()
        )
        self._blocked_refused(subtask_id, attempt, review.blocked_refused)
        self._emit(
            ReviewRan(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                result=review,
                judged_earlier=judged_attempts(shown, review.indicators),
                earlier_hits=shown,
            )
        )
        if review.verdict == "blocked":
            return False  # a person decides; the issued specification lacks an input
        if review.verdict == "fail":
            self._reject(subtask_id, attempt, Finding.from_review(review))
            return False
        self._stage(subtask_id, attempt, "decide")
        return self._merge_attempt(subtask_id, attempt)

    def _withdrawn_apart(self, subtask_id: str, check: ChangeCheck) -> ChangeCheck | None:
        """``check`` with each dispute its role took back moved out of its disputes.

        Only of an accepted check, and only of a quantity ruled before: a first dispute is
        recorded whatever the journal says. The graph's value is read as a ruling reads it;
        ``None`` where the journal cannot give it: the run has halted, and the check's line is
        not written.
        """
        if check.refused_by is not None:
            return check
        disputes: list[Dispute] = []
        withdrawn: list[Withdrawn] = []
        for dispute in check.disputes:
            position = dispute.position
            if not self.state.ruled_before(subtask_id, position):
                disputes.append(dispute)
                continue
            held = self._held_at(
                subtask_id, position.node_id, position.name, self.state.journal_head
            )
            if held is None:
                return None
            if self.state.withdraws(subtask_id, position, dispute.reason, held):
                withdrawn.append(Withdrawn(position=position, reason=dispute.reason, held=held))
            else:
                disputes.append(dispute)
        return check.model_copy(update={"disputes": tuple(disputes), "withdrawn": tuple(withdrawn)})

    def _withdrawn_shown(self, subtask_id: str) -> tuple[DisputeWithdrawn, ...] | None:
        """What the reviewer is told of the disputes the subtask took back; ``None`` if halted.

        The graph's value is read now: a withdrawal of an earlier attempt whose file is gone read
        it then, and sizing may have written another since. A quantity its node no longer has is
        left out: there is no value to work to. Each withdrawal's own held value is first held to
        the journal at its revision, as a ruling's is: the replay alone cannot read that value.
        """
        for attempt in self.state.subtasks[subtask_id].attempts:
            for back in attempt.changes.withdrawn if attempt.changes is not None else ():
                was = back.held.position
                again = self._held_at(subtask_id, was.node_id, was.name, back.held.revision)
                if again is None:
                    return None
                if again != back.held:
                    detail = (
                        f"journal revision {back.held.revision} does not hold the value its "
                        "withdrawal holds"
                    )
                    self._incident(subtask_id, "foreign_journal_line", detail)
                    return None
        shown = []
        head = self.state.journal_head
        for one in self.state.withdrawn(subtask_id):
            try:
                held = self._read_held(one.held.node_id, one.held.name, head)
            except (DesignStateError, ValueError) as exc:
                detail = f"{one.held.node_id} at journal revision {head}: {exc}"
                self._incident(subtask_id, "foreign_journal_line", detail)
                return None
            if held is not None:
                shown.append(one.model_copy(update={"held": held.position}))
        return tuple(shown)

    def _arbitrate(self, subtask_id: str, attempt: int, gate: GateResult | None) -> bool:
        """Rule each dispute of the attempt by the precedence table, one line each (ARCH-040).

        Sizing's position is the node's last journal line at or before the recorded head, the
        standing is built as the replay builds it, and the table gives the level. A journal that
        holds no such quantity is not the one the record describes: the run halts, and False.
        """
        sub = self.state.subtasks[subtask_id]
        now = sub.attempts[-1]
        earlier = [(ln.conflict, ln.level) for a in sub.attempts[:-1] for ln in a.arbitrations]
        for dispute in list(now.disputes):
            node, name = dispute.position.node_id, dispute.position.name
            held = self._held_at(subtask_id, node, name, self.state.journal_head)
            if held is None:
                return False
            conflict = DisputeConflict(node_id=node, quantity=name)
            standing = dispute_standing(
                conflict,
                gate=gate,
                earlier=earlier,
                attempt=attempt,
                fix=now.fix,
                budget=self.state.repair_budget,
                chosen=self.state.chosen_holds(subtask_id, dispute.position, held),
            )
            self._emit(
                ArbitrationDecided(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    conflict=conflict,
                    standing=standing,
                    level=cast("Level", arbitrate(conflict, standing).level),
                    held=held,
                )
            )
        return True

    def _held_at(self, subtask_id: str | None, node: str, name: str, head: int) -> Held | None:
        """Quantity ``name`` of ``node`` as journal revision ``head`` left it; ``None`` if halted.

        The journal is read as ``nodes_at`` reads it, through the graph port and with the revision
        of the node's line. A journal that cannot be read, that ends before ``head``, or that lacks
        the quantity halts. (``nodes_at`` itself is left as it is: its bytes are part of the
        contract definition every contract result carries.)
        """
        try:
            held = self._read_held(node, name, head)
            if held is not None:
                return held
            detail = f"the journal holds no {name} of {node} at revision {head}"
        except (DesignStateError, ValueError) as exc:
            detail = f"{node} at journal revision {head}: {exc}"
        self._incident(subtask_id, "foreign_journal_line", detail)
        return None

    def _read_held(self, node: str, name: str, head: int) -> Held | None:
        """Quantity ``name`` of ``node`` at journal revision ``head``; ``None`` if it has none.

        Raises:
            DesignStateError: the journal cannot be read, or ends before ``head``.
            ValueError: the node's line is no node.
        """
        lines = [ln for ln in self._journal_lines() if ln.rev <= head]
        if not lines or lines[-1].rev != head:
            msg = "the canonical journal ends before the revision the run records"
            raise StoreStaleError(msg, revision=str(head))
        line = {ln.node_id: ln for ln in lines}.get(node)
        found = validate_node(line.payload).quantities.get(name) if line is not None else None
        if line is None or found is None:
            return None
        position = QuantityRef(node_id=node, name=name, value=found.value, unit=found.unit)
        by = {"source": found.source, "written_by": found.written_by}
        return Held(position=position, revision=line.rev, **by)

    def _held_holds(self, subtask_id: str, now: AttemptState | None = None) -> bool:
        """Each ruling's held value is what the journal gives at its ruling's head; False if halted.

        So a line of its node between the held revision and that head, which the loop could not
        have ruled on, halts too. The rulings are ``now``'s, by default the last attempt's.
        """
        now = now or self.state.subtasks[subtask_id].attempts[-1]
        for ruling, head in zip(now.arbitrations, now.ruled_at, strict=True):
            held = ruling.held
            again = self._held_at(None, held.position.node_id, held.position.name, head)
            if again is None:
                return False
            if again != held:
                detail = (
                    f"subtask {subtask_id}: journal revision {head} does not hold the value its "
                    "ruling holds"
                )
                self._incident(None, "foreign_journal_line", detail)
                return False
        return True

    def _sized_finding(self, now: AttemptState, *, deleting: bool = False) -> Finding:
        """The level-2 finding, built from the attempt's rulings and the writes on the record.

        With ``deleting``, in the words it had before a dispute could be taken back.
        """
        sized = [
            (ln.held, self.state.writer_of(ln.held))
            for ln in now.arbitrations
            if ln.level == "sizing"
        ]
        return Finding.from_arbitration(sized, deleting=deleting)

    def _arbitration_sessions(self, subtask_id: str) -> list[SessionEnded]:
        """The domain's sessions, then each sizing session whose write put a held revision."""
        sub = self.state.subtasks[subtask_id]
        sessions = [a.session for a in sub.attempts if a.session is not None]
        for ruling in sub.attempts[-1].arbitrations:
            done = self.state.write_of(ruling.held)
            if done is None:
                continue
            wrote = self.state.subtasks[done.subtask_id].attempts
            session = next((a.session for a in wrote if a.number == done.attempt), None)
            if session is not None and session not in sessions:
                sessions.append(session)
        return sessions

    def _merge_attempt(self, subtask_id: str, attempt: int) -> bool:
        """Merge the attempt's checked commit; True if it was merged.

        The one merge a review's pass and a person's approve both go through. The ledger line
        read back from disk must permit it (ARCH-001): a passing review, or a person's approve
        bound to this attempt, beside a gate result the mode merges. The proposals are applied
        under the store's own refusals, the run branch checked, exactly the checked commit merged.
        """
        sub = self.state.subtasks[subtask_id]
        now = sub.attempts[-1]
        line = require_mergeable(
            self.ledger.path, subtask_id, self.config.gate_mode, self.config.reviewers
        )
        changes = now.changes
        if changes is None:
            msg = "a merge with no recorded change check"
            raise RunStateError(msg, subtask=subtask_id)
        checked = changes.checked_commit
        approved = now.approved
        merge_text = merge_message(
            subtask_id,
            attempt,
            checked,
            str(line.gate_result),
            str(line.review_result),
            approved_by=(
                (approved.resolved_by, approved.item_id, str(approved.shown_sha256))
                if approved is not None
                else None
            ),
        )
        if not self._apply(subtask_id, attempt, checked, sub.plan.assigned_role):
            return False
        if not self._run_branch_holds(subtask_id, checked):
            return False
        # The merge of integration's attempt writes the closing record of the decisions a person
        # took, built from the log alone: replay rebuilds the same bytes. None, no file.
        closing = (
            closing_record(self.state) if subtask_id == self.state.completion_subtask else None
        )
        extra = {"records": {CLOSING_RECORD_PATH: closing}} if closing is not None else {}
        try:
            if changes.followed:
                # The merge commit rewrites each followed interface's contract file, so every
                # later session reads the revised values.
                contracts = contracts_of([Node.model_validate(e.after) for e in changes.followed])
                merge_commit = self._merger.merge(
                    subtask_id, attempt, checked, merge_text, reopen=sub.reopens,
                    contracts=contracts, **extra,
                )  # fmt: skip
            else:
                merge_commit = self._merger.merge(
                    subtask_id, attempt, checked, merge_text, reopen=sub.reopens, **extra
                )
        except (MergeConflictError, MergeRefusedError) as exc:
            cause: IncidentCause = (
                "merge_conflict" if isinstance(exc, MergeConflictError) else "merge_refused"
            )
            self._incident(subtask_id, cause, str(exc))
            return False
        self._emit(
            Merged(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                attempt_commit=checked,
                merge_commit=merge_commit,
            )
        )
        return True

    def _issued_spec(self, spec_path: str, session: SessionEnded) -> IssuedSpec | None:
        """The attempt's specification as issued, with the digest its dispatch recorded."""
        commit = self._spec_commit(session.subtask_id)
        if commit is None or session.issued_spec_sha256 is None:
            return None
        return IssuedSpec(commit=commit, path=spec_path, sha256=session.issued_spec_sha256)

    def _review(self, reviewer: Reviewer, artefact: Artefact) -> ReviewResult | None:
        """The review's verdict, or ``None``: the attempt escalates, or the run halts.

        A review with no verdict for the reviewer's own reasons (no verdict, an invalid one, a
        refusal) is final, and the attempt goes to a person. A review the machine ended is never
        that, and the run halts with the review still owed (:meth:`_review_halts`): a refused
        credential halts it ``credential_refused`` at once (never retried, nothing spent) and an OS
        layer that would not start ``os_layer_unavailable``, as a role session's end does; any
        other machine end is retried at once, then once after each
        delay of the run's ``infra_retry_delays_s``, and then halts it
        ``infrastructure_exhausted``. That is one try more than a role session gets: a review's
        first retry is immediate, as it always was, and only then is the ladder taken. A resume
        goes on at the attempt's checkpoint. What every try spent is attributed to the reviewer,
        and every try ends on a ``review_unavailable`` line of its own, the one that halts the run
        too (:meth:`_owed_again`).
        """
        subtask_id, attempt = artefact.subtask_id, artefact.attempt
        retried = False
        while True:
            self._held_journal()
            try:
                review = reviewer.review(artefact)
            except HeldOutExposedError as exc:
                # The review session showed held-out material: the tier counts as exposed
                # (ARCH-141). The exposure is recorded first, then what it spent, then one halt;
                # no verdict is taken and nothing is retried. The canary is not recorded. A
                # process killed before the exposure's line finds the review again at the resume
                # (its tokens and the halt written with them are the loop's word that the review
                # is back, so none come first).
                detail = f"held-out material in the stream of review session {exc.session_id}"
                self._emit(
                    Incident(
                        **self._env(), subtask_id=subtask_id, cause="held_out_read", detail=detail
                    )
                )
                for message in exc.usage:
                    self._emit(
                        TokensUsed(
                            **self._env(),
                            attribution=f"reviewer:{exc.session_id}",
                            message_id=message.message_id,
                            usage=message.usage,
                            compaction=message.compaction,
                            abandoned=message.abandoned,
                            in_binary_totals=message.in_binary_totals,
                            window_bound=message.window_bound,
                        )
                    )
                self._halt_for(subtask_id, "held_out_read")
                return None
            except UnreconciledError as exc:
                # The review session's account, which its binary's totals do not bear out, in a
                # run that halts on it: what it spent first, then its try ended as one the
                # machine ended, owed again at the resume, then the incident and the halt.
                self._unreconciled_review(subtask_id, attempt, reviewer, exc)
                return None
            except ReviewUnavailableError as exc:
                for message in exc.usage:
                    self._emit(
                        TokensUsed(
                            **self._env(),
                            attribution=f"reviewer:{exc.session_id or 'none'}",
                            message_id=message.message_id,
                            usage=message.usage,
                            compaction=message.compaction,
                            abandoned=message.abandoned,
                            in_binary_totals=message.in_binary_totals,
                            window_bound=message.window_bound,
                        )
                    )
                if exc.unreconciled is not None:
                    self._record_account(subtask_id, exc.unreconciled)
                if self._review_held(
                    subtask_id,
                    exc,
                    dropped=exc.cause == "infrastructure" and exc.session_cause is not None,
                ):
                    return None  # it ran under other conditions: neither recorded nor retried
                if exc.usage_limit is not None:
                    who = f"review session {exc.session_id or 'none'}"
                    self._owed_again(subtask_id, attempt, exc, "usage_limit")
                    self._wait_for_limit(subtask_id, attempt, exc.usage_limit, who, review=True)
                    return None
                if exc.cause == "infrastructure" and self._review_halts(
                    subtask_id, attempt, exc, retried=retried
                ):
                    return None
                retry = exc.cause == "infrastructure"
                # Level 5's ladder: a review with no verdict for the reviewer's own reasons, its
                # repair resumes spent, is run again fresh before the attempt is decided.
                fresh = not retry and self._fresh_left(subtask_id)
                self._blocked_refused(subtask_id, attempt, exc.blocked_refused)
                self._emit(
                    ReviewUnavailable(
                        **self._env(),
                        subtask_id=subtask_id,
                        attempt=attempt,
                        cause=exc.cause,
                        detail=str(exc) or exc.cause,
                        retry=retry,
                        session_id=exc.session_id,
                        reviewer_model=exc.reviewer_model,
                        spec_defects=exc.spec_defects,
                        managed=exc.managed,
                        compactions=exc.compactions,
                        reading_size=exc.reading_size,
                        fresh=True if fresh else None,
                    )
                )
                if fresh:
                    continue
                if not retry:
                    return None
                if retried:
                    # The ladder's next try, after its delay; the first retry was at once.
                    now = self.state.subtasks[subtask_id].attempts[-1]
                    tries = sum(1 for u in now.unavailable if u.retry)
                    delay = infra_retry_delay(self.config.bounds.infra_retry_delays_s, tries - 2)
                    if delay is not None:
                        self._sleep(delay)
                retried = True
                continue
            if self._review_held(subtask_id, review):
                return None
            return review

    def _fresh_left(self, subtask_id: str) -> bool:
        """Whether, at level 5, the attempt's review may be run again fresh: twice at most."""
        if self.config.autonomy != "level5":
            return False
        return self.state.subtasks[subtask_id].attempts[-1].fresh_reviews < LEVEL5_FRESH_REVIEWS

    def _blocked_refused(self, subtask_id: str, attempt: int, count: int | None) -> None:
        """At level 5, the rule line for each review that had a ``blocked`` verdict refused.

        Written before the review's own line, as every rule's line comes before what it does.
        """
        if count and self.config.autonomy == "level5":
            self._emit(
                RuleApplied(
                    **self._env(),
                    rule="blocked_refused",
                    subtask_id=subtask_id,
                    detail=blocked_refused_words(count, f"{subtask_id} attempt {attempt}"),
                )
            )

    def _review_halts(
        self, subtask_id: str, attempt: int, exc: ReviewUnavailableError, *, retried: bool
    ) -> bool:
        """Halt the run for a review the machine ended, where its cause or its ladder says so.

        Returns whether it halted: a refused credential or an OS layer that would not start at
        once, as a role session's end; any other machine end (a full disk the review's binary
        named among them, which no volume measured) once the review's one immediate retry and the
        run's ladder after it are spent. The review stays owed, and its try is ended on its own
        line before the halt.
        """
        who = f"review session {exc.session_id or 'none'}"
        where = f"subtask {subtask_id} attempt {attempt}"
        cause = exc.session_cause
        if cause == "credential_refused":
            variable = SECRET_VARIABLE[self.config.auth]
            detail = (
                f"{where}: the API refused the {self.config.auth} credential of {who}; replace "
                f"{variable} and resume (its review is still owed)"
            )
            self._owed_again(subtask_id, attempt, exc, "credential_refused")
            self._emit(Halted(**self._env(), reason="credential_refused", detail=detail))
            return True
        if cause == "sandbox_unavailable":
            detail = (
                f"{where}: the OS layer of {who} would not start, so the session refused to run "
                "without it; repair the sandbox's dependencies and resume (its review is still "
                "owed)"
            )
            self._owed_again(subtask_id, attempt, exc, "os_layer_unavailable")
            self._emit(Halted(**self._env(), reason="os_layer_unavailable", detail=detail))
            return True
        if not retried:
            return False  # the one immediate retry a review has always had
        now = self.state.subtasks[subtask_id].attempts[-1]
        tries = sum(1 for u in now.unavailable if u.retry)
        if infra_retry_delay(self.config.bounds.infra_retry_delays_s, tries - 1) is not None:
            return False
        detail = (
            f"{where}: {who} ended with {cause or 'an infrastructure end'} after {tries} "
            "infrastructure retries of its review; resume (its review is still owed)"
        )
        self._owed_again(subtask_id, attempt, exc, "infrastructure_exhausted")
        self._emit(Halted(**self._env(), reason="infrastructure_exhausted", detail=detail))
        return True

    def _unreconciled_review(
        self, subtask_id: str, attempt: int, reviewer: Reviewer, exc: UnreconciledError
    ) -> None:
        """Halt on a review session's account its totals do not bear out, the review owed again.

        What it spent is recorded first, its counted lines and each cut response kept apart, so
        the account holds every line the stream shows; then the try ends on a retried
        ``review_unavailable`` line, as a try the machine ended does, so a resume runs the review
        again; then the incident with the figures a person's resolution is bound to, and the halt.
        """
        account = exc.account
        session_id = account.session_id or "none"
        for message in exc.lines:
            self._emit(
                TokensUsed(
                    **self._env(),
                    attribution=f"reviewer:{session_id}",
                    message_id=message.message_id,
                    usage=message.usage,
                    compaction=message.compaction,
                    abandoned=message.abandoned,
                    in_binary_totals=message.in_binary_totals,
                    window_bound=message.window_bound,
                )
            )
        words = unreconciled_words(account)
        self._emit(
            ReviewUnavailable(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                cause="infrastructure",
                detail=(
                    f"{words}; the run halts account_unreconciled, the review owed again at its "
                    "resume"
                )[:900],
                retry=True,
                session_id=account.session_id,
                reviewer_model=reviewer.model,
            )
        )
        self._emit(
            Incident(
                **self._env(),
                subtask_id=subtask_id,
                cause="account_unreconciled",
                detail=words,
                account=account,
            )
        )
        self._halt_for(subtask_id, "account_unreconciled")

    def _record_account(self, subtask_id: str | None, account: UnreconciledAccount) -> None:
        """Record a session's account its totals do not bear out, in a run that goes on past it.

        The difference first, as a token line of its own (``unreconciled``), so the account
        equals the binary's totals; then the line with the figures. Where the totals are less
        than the lines in a class no line settles it, and the figures alone are recorded.
        """
        settling = account.settling()
        if settling is not None and account.attribution is not None:
            self._emit(
                TokensUsed(
                    **self._env(),
                    attribution=account.attribution,
                    message_id=UNRECONCILED_LINE,
                    usage=settling,
                    unreconciled=True,
                )
            )
        self._emit(
            AccountRecorded(
                **self._env(),
                subtask_id=subtask_id,
                account=account,
                settled=settling is not None,
            )
        )

    def _halts_on(self, kind: SessionKind, account: UnreconciledAccount) -> bool:
        """Whether an account its totals do not bear out halts the run, or is recorded.

        Under ``halt`` every one halts. Under ``record`` a review's is recorded: its session has
        no tool that writes, so it cannot have changed its own stream. A role session's shell
        could, so its account is recorded only where its own stream explains the difference
        (:meth:`~physgate.orchestrator.protocols.UnreconciledAccount.explained`: the boundaries'
        own context sizes and the cut responses); any other still halts, for a person.
        """
        if self.config.accounting_mismatch == "halt":
            return True
        return kind == "session" and not account.explained(output_bound=COMPACTION_OUTPUT_BOUND)

    def _figures_of(self, cause: IncidentCause, detail: str) -> UnreconciledAccount | None:
        """The figures an ``account_unreconciled`` incident in ``detail``'s words carries."""
        return self._figures.get(detail) if cause == "account_unreconciled" else None

    def _limits_of(self, cause: IncidentCause, detail: str) -> LimitsSeen | None:
        """Who saw the change of policy limits a lone incident in ``detail``'s words says, if any.

        Asked only for the one finding of its site: beside another, no incident names it.
        """
        return self._limits.get(detail) if cause == "managed_settings_changed" else None

    def _limits_changed(self, seen: LimitsSeen) -> str | None:
        """The words of ``seen``'s change from the run's limits, kept for its incident, if any."""
        words = seen.words(self._policy_baseline())
        if words is not None:
            self._limits[words] = seen
        return words

    def _owed_again(
        self, subtask_id: str, attempt: int, exc: ReviewUnavailableError, halt: str
    ) -> None:
        """End the review's try on a line of its own, just before the halt it ends the run with.

        Every try a review spawned ends on the log with a line that names it, whatever ended it:
        here the machine did, and the run halts with the review owed again, so the line is the
        ``review_unavailable`` a retried try has (``retry`` true: the review runs again, once the
        run is resumed), its cause the machine's and its words the halt's. The session-end rule,
        the cost reader and the assembler then all read the try as closed, its spend the
        reviewer's and counted once. Written after the ladder's count and before the halt (no
        line but a resume follows a halt); a resume restarts the attempt at its checkpoint, so
        the line is never counted as a try of the next drive's ladder.
        """
        said = str(exc) or exc.cause
        self._emit(
            ReviewUnavailable(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                cause="infrastructure",
                detail=f"{said}; the run halts {halt}, the review owed again at its resume",
                retry=True,
                session_id=exc.session_id,
                reviewer_model=exc.reviewer_model,
                spec_defects=exc.spec_defects,
                managed=exc.managed,
                compactions=exc.compactions,
                reading_size=exc.reading_size,
            )
        )

    def _review_held(
        self,
        subtask_id: str,
        review: ReviewResult | ReviewUnavailableError,
        *,
        dropped: bool = False,
    ) -> bool:
        """Whether a review ran under other conditions than its run began with; then it halts.

        Each invocation of the review's session is held as a role session is: no managed
        settings delivered or changed, the decomposition call's policy limits, and the run's
        first catalog and flags. On a pin whose sessions carry that traffic, an invocation
        whose catalog and flags went unread (its stop was not confirmed) is held too. What a
        held review with a verdict spent is recorded here, as its verdict is not taken.

        Where other policy limits are all that differed, a person may accept them, so the review
        is owed again: its try ends on a line that names it and holds no verdict, with what every
        such line says of the review, and the incident names who saw the limits.

        ``dropped`` is a review the machine ended: the missing limits of its last invocation are
        not judged where the reviewer marked them so (``limits_unjudged``), as a role session's
        are not, and the review is tried again. Everything else of that invocation is judged.
        """
        session_id, managed = review.session_id, review.managed
        judged = self._limits_judged(managed, dropped=dropped)
        changed = self._review_change(managed, judged)
        if changed is None:
            return False
        if isinstance(review, ReviewResult):  # an error's spend is recorded where it is caught
            for message in review.usage:
                self._emit(
                    TokensUsed(
                        **self._env(),
                        attribution=f"reviewer:{review.session_id}",
                        message_id=message.message_id,
                        usage=message.usage,
                        compaction=message.compaction,
                        abandoned=message.abandoned,
                        in_binary_totals=message.in_binary_totals,
                        window_bound=message.window_bound,
                    )
                )
            if review.unreconciled is not None:
                self._record_account(subtask_id, review.unreconciled)
        detail = f"review session {session_id or 'none'} {changed}"
        limits = self._review_limits(session_id, managed, judged)
        if limits is not None:
            detail = self._limits_changed(limits) or detail
            attempt = self.state.subtasks[subtask_id].attempts[-1].number
            self._blocked_refused(subtask_id, attempt, review.blocked_refused)
            self._emit(
                ReviewUnavailable(
                    **self._env(),
                    subtask_id=subtask_id,
                    attempt=attempt,
                    cause="infrastructure",
                    detail=(
                        f"{detail}; the run halts managed_settings_changed and no verdict is "
                        "taken, the review owed again once a person accepts the limits"
                    ),
                    retry=True,
                    session_id=session_id,
                    reviewer_model=review.reviewer_model,
                    spec_defects=review.spec_defects,
                    managed=managed,
                    compactions=review.compactions,
                    reading_size=review.reading_size,
                )
            )
        self._emit(
            Incident(
                **self._env(),
                subtask_id=subtask_id,
                cause="managed_settings_changed",
                detail=detail,
                limits=limits,
            )
        )
        self._halt_for(subtask_id, "managed_settings_changed")
        return True

    @staticmethod
    def _limits_judged(managed: tuple[SessionManaged, ...], *, dropped: bool) -> int:
        """How many of a review's invocations, from the first, have their policy limits judged.

        All of them, but for the last of a review the machine ended, where the reviewer marked its
        missing limits as unjudged. A mark anywhere else is none.
        """
        last = managed[-1] if managed else None
        unjudged = dropped and last is not None and last.limits_unjudged is not None
        return len(managed) - 1 if unjudged else len(managed)

    def _review_change(self, managed: tuple[SessionManaged, ...], judged: int) -> str | None:
        """How a review's first invocation that differs does, from what its run began with.

        Everything that differs in it is said; ``None`` where no invocation differs. The policy
        limits are read of the first ``judged`` invocations.
        """
        for n, seen in enumerate(managed, start=1):
            limits = (
                policy_limits_change(self._policy_baseline(), seen.policy_limits_sha256)
                if n <= judged
                else None
            )
            differs = [why for why in (limits, self._review_conditions(seen)) if why is not None]
            if differs:
                return f"(invocation {n}): {'; '.join(differs)}"
        return None

    def _review_conditions(self, seen: SessionManaged) -> str | None:
        """How one invocation's managed settings, catalog or flags differ from the run's first."""
        if seen.managed_drift is not None:
            return seen.managed_drift
        if seen.observed_traffic is None and self.config.claude_version in TRAFFIC_ALLOWED_VERSIONS:
            return "had its catalog and flags not read: its stop was not confirmed"
        return traffic_change(self._traffic_baseline(), seen.observed_traffic)

    def _review_limits(
        self, session_id: str | None, managed: tuple[SessionManaged, ...], judged: int
    ) -> LimitsSeen | None:
        """The one change of policy limits a review saw, where nothing else differed; or ``None``.

        ``None`` where any invocation's managed settings, catalog or flags differ, where the
        invocations after the first that differs did not all receive the same limits, where one
        of the first ``judged`` is marked as unjudged all the same, and where the review names no
        session.
        """
        received = [seen.policy_limits_sha256 for seen in managed[:judged]]
        baseline = self._policy_baseline()
        first = next((n for n, now in enumerate(received) if now != baseline), None)
        if (
            session_id is None
            or first is None
            or len(set(received[first:])) != 1
            or any(seen.limits_unjudged is not None for seen in managed[:judged])
            or any(self._review_conditions(seen) is not None for seen in managed)
        ):
            return None
        return LimitsSeen(
            session_id=session_id, kind="review", new_sha256=received[first], invocation=first + 1
        )

    def _scopes(self, subtask_id: str) -> tuple[AttemptScope, ...]:
        """Subtask scope always; module scope when this completes its module, or is sizing's.

        A module is complete when the last planned subtask for its directory is
        judged; a subtask taken out of the plan does not count. Every subtask of the
        cross-nodes owner is also judged at module scope (ARCH-080): the domains
        read sizing's nodes as they stand after its opening pass, so the relations those
        nodes form are judged there. A domain's subtask keeps module scope only when it
        completes its module, since a half-written module would fail its mass sum falsely.
        """
        plan = self.state.subtasks[subtask_id].plan
        if plan.assigned_role in owners_of("cross_nodes"):
            return ("subtask", "module")
        module_dir = plan.module_dir
        same = [
            s
            for s in self.state.order
            if self.state.subtasks[s].plan.module_dir == module_dir
            and self.state.subtasks[s].status != "removed"
        ]
        return ("subtask", "module") if same and same[-1] == subtask_id else ("subtask",)

    def _integrate(self) -> None:
        """The integration call, once every planned subtask is merged or queued.

        Every subtask merged: the gate checks the whole design at system scope. In
        ``on`` a failure becomes an approval-queue item and the run ends escalated;
        in ``observe`` it is recorded and nothing blocks. Under ``off``, or with a
        subtask that never merged, the log says integration was not gated, and why.
        A killed process that recorded a blocking failure but not its escalation
        escalates on its next pass, and adds the queue item at most once.

        Integration's own subtask is neither waited for nor judged here: it runs after this
        call, whose result its session reads, wherever the call lets it run.
        """
        if self.state.plan_ends():
            # A person rejected the plan: its rejection, then the call skipped, and nothing else.
            decided = self.state.plan_decision()
            if self.state.plan_rejected is None and decided is not None:
                self._emit(PlanRejected(**self._env(), item_id=decided.item_id))
            planned = self.state.planned()
            self._emit(
                IntegrationGateSkipped(**self._env(), reason="plan_rejected", subtasks=planned)
            )
            return
        if self.state.integration is None:
            mode = self.config.gate_mode
            order = self.state.integrated()
            not_merged = tuple(s for s in order if self.state.subtasks[s].status != "done")
            if (mode == "off" or not_merged or not order) and self._no_follow_up_owed():
                return  # a skipped call is owed none; a sign-off's wait comes before the skip
            if mode == "off" or not_merged or not order:
                reason: Literal["gate_mode=off", "not_all_merged", "nothing_planned"] = (
                    "gate_mode=off"
                    if mode == "off"
                    else "not_all_merged"
                    if not_merged
                    else "nothing_planned"
                )
                self._emit(
                    IntegrationGateSkipped(
                        **self._env(),
                        reason=reason,
                        subtasks=not_merged if reason == "not_all_merged" else (),
                    )
                )
                return
            if self._gate is None:
                msg = f"the integration call cannot pass: gate mode is {mode!r} and no gate"
                raise GateNotRegisteredError(msg, gate_mode=mode)
            if not self._follow_ups(write=True) or self._no_follow_up_owed():
                return
            head = self._expected_run_head()
            if head is None:
                msg = "an integration call with no run branch head recorded"
                raise RunStateError(msg, run_dir=str(self.run_dir))
            baseline, change_sets = integration_history(self.log.events)
            artefact = IntegrationArtefact(
                run_id=self.config.run_id,
                graph_root=str(self._graph.root),
                run_head=head,
                baseline_revision=baseline,
                change_sets=change_sets,
            )
            self._held_journal()  # the gate reads the store itself
            result = require_mode(self._gate.check_integration(artefact, mode=mode), mode)
            self._emit(IntegrationGateRan(**self._env(), result=result))
            if result.verdict == "pass" or result.mode == "observe":
                return
        ran = self.state.integration
        if not isinstance(ran, IntegrationGateRan) or self.state.integration_escalated:
            return
        item_id = f"{self.config.run_id}-{INTEGRATION}"
        if item_id not in {item.item_id for item in self.queue.items()}:
            head = run_head_of(self.log.events) or ""
            # A plan started without a decomposition has no recorded start; its span
            # is then the head alone.
            start = next(
                (e.spec_commit for e in self.log.events if isinstance(e, Decomposed)), head
            )
            sessions = [
                a.session
                for sub in self.state.subtasks.values()
                for a in sub.attempts
                if a.merged is not None and a.session is not None
            ]
            self.queue.add(
                integration_item(
                    item_id=item_id,
                    run_id=self.config.run_id,
                    result=ran.result,
                    run_span=(start, head),
                    trajectories=tuple(s.trajectory for s in sessions if s.trajectory),
                    ts=self.log.events[-1].ts,
                    consequence=self._consequence(INTEGRATION, "gate_escalation"),
                    follow_ups=self._follow_ups_told(),
                )
            )
        self._emit(IntegrationEscalated(**self._env(), item_id=item_id))

    def _contract(self) -> None:
        """Hold the pair the record owes a result to the clause, and record it (ARCH-051).

        The graph is read at the journal revision the log records. The result blocks nothing: the
        merge that owed it stands, and a failed contract withholds completion alone. An interface
        node the pair cannot be held to, or a journal that ends before the recorded revision, halts
        the run, and no result is recorded.
        """
        if self.state.owed_ruling() is not None:
            self._rule_contract()
            return
        if self.state.owed_item() is not None:
            self._raise_contract_item()
            return
        pair, head = self.state.owed_contract(), self.state.run_head
        if pair is None or head is None:
            msg = "a contract step with no pair owed a result, or no run head on the record"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        revision = self.state.journal_head
        what = f"the contract of {pair.producer.module} to {pair.consumer.module}"
        try:
            result = check_pair(pair, nodes_at(self._graph.root, revision))
        except DesignStateError as exc:
            detail = f"{what} reads the graph at journal revision {revision}: {exc}"
            self._incident(None, "foreign_journal_line", detail)
            return
        except ContractError as exc:
            held = ", ".join(f"{key} {value}" for key, value in sorted(exc.context.items()))
            self._incident(None, "interface_mismatch", f"{what}: {exc} ({held})")
            return
        first = self.state.latest_contract(pair) is None
        self._emit(
            ContractTested(
                **self._env(), result=result, first=first, commit=head, revision=revision
            )
        )

    def _rule_contract(self) -> None:
        """Rule the failed clause the record owes next by the precedence table (ARCH-040).

        Both positions are read from the canonical journal at the result's revision: the
        interface's value and each failing node's that carries the quantity, with the revision of
        its line. A journal that does not give them halts the run, and nothing is ruled.
        """
        clause, tested = self.state.owed_ruling(), self.state.failed_result()
        if clause is None or tested is None:
            msg = "a contract ruling with none owed"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        values = self._clause_values(tested, clause.conflict, clause.carrying)
        if values is None:
            return
        wanted, found = values
        standing = self.state.contract_standing_of(tested, clause)
        self._emit(
            ContractRuled(
                **self._env(),
                conflict=clause.conflict,
                standing=standing,
                level=cast("Level", arbitrate(clause.conflict, standing).level),
                wanted=wanted,
                found=found,
            )
        )

    def _clause_values(
        self, tested: ContractTested, conflict: ContractConflict, nodes: tuple[str, ...]
    ) -> tuple[ContractValue | None, tuple[ContractValue, ...]] | None:
        """The clause's quantity on the interface and on ``nodes`` at the result; None if halted."""
        name = conflict.quantity
        if name is None:
            return None, ()
        read: list[ContractValue] = []
        for node in (conflict.interface, *nodes):
            held = self._held_at(None, node, name, tested.revision)
            if held is None:
                return None
            read.append(ContractValue(position=held.position, revision=held.revision))
        return read[0], tuple(read[1:])

    def _rulings_hold(self, tested: ContractTested) -> bool:
        """Each ruling of ``tested`` holds what the journal gives at its revision; else halted.

        Replay holds a ruling's values to the revisions the log gives and to nothing more, so a
        value rewritten on the line would reach the item; it is read again here first.
        """
        for line in self.state.rulings_of(tested):
            nodes = tuple(value.position.node_id for value in line.found)
            again = self._clause_values(tested, line.conflict, nodes)
            if again is None:
                return False
            if again != (line.wanted, line.found):
                detail = (
                    f"the contract ruling recorded at line {line.seq} does not hold what the "
                    f"canonical journal gives at revision {tested.revision}"
                )
                self._incident(None, "foreign_journal_line", detail)
                return False
        return True

    def _raise_contract_item(self) -> None:
        """List the item a failed contract owes a person, once, then record it."""
        tested = self.state.owed_item()
        if tested is None:
            msg = "a contract item with none owed"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        if not self._rulings_hold(tested):
            return
        item_id = self.state.next_contract_item(tested, self.config.run_id)
        if item_id not in {item.item_id for item in self.queue.items()}:
            self.queue.add(self._contract_item_for(tested, item_id, ts=self.log.events[-1].ts))
        self._emit(ContractItemRaised(**self._env(), item_id=item_id))

    # -- a person's standing sign-offs (ARCH-130) -----------------------------------------

    def _latest_nodes(self) -> dict[str, tuple[int, dict[str, Any]]]:
        """Each node's last journal line at the run's recorded head: its revision and payload."""
        head = self.state.journal_head
        latest: dict[str, tuple[int, dict[str, Any]]] = {}
        for line in self._journal_lines():
            if line.rev <= head:
                latest[line.node_id] = (line.rev, dict(line.payload))
        return latest

    def _raise_sign_offs(self) -> None:
        """List each sign-off item the clean merge on the record owes, then write its line.

        For each module, in plan order, whose role owes a person's sign-off and that merged
        anything: an item when the merge was the module's own, or when what the module's sign-off
        binds is not what its latest item bound (another node, another revision, other values).
        Each item is listed before the line, once; a process killed between the two lists none
        twice and writes the line it owed.
        """
        due = self.state.sign_off_due or self.state.sign_off_after
        if due is None or self.state.sign_off_rules is None:
            msg = "a sign-off step with no clean merge owing its line"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        merged, attempt = due
        latest = self._latest_nodes()
        cross = owners_of("cross_nodes")
        wrote = set(self.state.subtasks[merged].attempts[-1].applied)
        raised: list[RaisedItem] = []
        again: list[RaisedItem] = []
        for module in self.state.owing_sign_off():
            bound = bound_set(self.state, module, latest, cross)
            digest = values_sha256(bound)
            line = tuple(BoundValue(node_id=b.node_id, revision=b.revision) for b in bound)
            earlier = self.state.sign_offs_of(module)
            same = bool(earlier) and (earlier[-1].bound, earlier[-1].values_sha256) == (
                line,
                digest,
            )
            own = self.state.sign_off_owed(module, merged)
            if same and not own:
                continue
            # ``own`` holds where this merge wrote a node the latest item binds, a node that left
            # the set through it included; otherwise a write explains it where it is bound now.
            if not own and not wrote & {b.node_id for b in bound}:
                # The values moved, and no write of this merge moved them: a raise lost before
                # this merge, raised again on what the graph gives, or a rewritten journal.
                where = f"at the merge of {merged} attempt {attempt}"
                if not self._raisable_again(module, earlier, line, where):
                    return
                again.append(self._listed_sign_off(module, bound, digest, line, due, again=True))
                continue
            raised.append(self._listed_sign_off(module, bound, digest, line, due))
        if raised:
            self._emit(
                SignOffsRaised(
                    **self._env(), subtask_id=merged, attempt=attempt, raised=tuple(raised)
                )
            )
        for item in again:
            self._emit(
                SignOffRaisedAgain(
                    **self._env(), found="merge", subtask_id=merged, attempt=attempt, raised=item
                )
            )

    def _listed_sign_off(
        self,
        module: str,
        bound: tuple[Bound, ...],
        digest: str,
        line: tuple[BoundValue, ...],
        merged: tuple[str, int],
        *,
        again: bool = False,
    ) -> RaisedItem:
        """The module's next sign-off item, listed once before its line; what its line holds.

        A process killed between the listing and the line lists none twice.
        """
        round_ = len(self.state.sign_offs_of(module)) + 1
        item_id = sign_off_item_id(self.config.run_id, module, round_)
        if item_id not in {item.item_id for item in self.queue.items()}:
            self.queue.add(
                self._sign_off_item_for(
                    module, item_id, bound, digest, round_=round_, merged=merged,
                    ts=self.log.events[-1].ts, again=again,
                )
            )  # fmt: skip
        return RaisedItem(item_id=item_id, module=module, values_sha256=digest, bound=line)

    def _raisable_again(
        self, module: str, earlier: list[RaisedItem], line: tuple[BoundValue, ...], where: str
    ) -> bool:
        """Whether values the graph moved for ``module``'s sign-off can be raised again; or halt.

        They can where the graph binds other nodes or revisions than the module's latest item, each
        at the revision the log gives: a write the record holds, whose raise was lost. The item's
        own nodes at its own revisions with other values were rewritten in the journal, which no
        merge did and no person is asked to sign: the run halts.
        """
        if earlier and earlier[-1].bound == line:
            detail = (
                f"the values module {module}'s sign-off binds changed {where}, with no write on "
                f"the record: its latest item {earlier[-1].item_id}'s nodes, at the revisions it "
                "bound, were rewritten in the journal"
            )
            self._incident(None, "foreign_journal_line", detail)
            return False
        if not self.state.revisions_given(line):
            detail = (
                f"what module {module}'s sign-off binds, as the graph gives it {where}, holds a "
                "node at a revision the record does not give"
            )
            self._incident(None, "foreign_journal_line", detail)
            return False
        return True

    def _raise_owed_at_start(self) -> None:
        """The sign-off line a clean merge may owe, asked of the graph where the log ends at it.

        The log alone owes the line where the merge was the module's own or wrote a node its
        latest item binds (``sign_off_due``, the next step). A merge that bound a new node to a
        module (a cross node it wrote that now constrains the module's) owes one only by the
        graph: a process killed between that merge's clean diff and its line leaves the diff the
        last line, and this process asks the graph before it writes any line of its own. Never
        in a halted run, nor where a halt is owed: the halt comes first, and a resume after it.
        """
        state = self.state
        unhalted = state.halted is None and not state.halt_owed()
        if unhalted and state.sign_off_due is None and state.sign_off_after is not None:
            self._raise_sign_offs()

    def _with_rule(self, instruction: str | None) -> str | None:
        """``instruction`` as a role session is sent it: with the assumption rule where admitted."""
        if self.config.assumptions != "on":
            return instruction
        return assumed.with_rule(instruction)

    def _assumptions_checked(
        self, subtask_id: str, role: str, commit: str, check: ChangeCheck
    ) -> tuple[ChangeCheck, tuple[StatedAssumption, ...]]:
        """``check``, or its refusal for an assumption no attempt may state; and those stated.

        Only in a run that admits assumptions, and only after an accepted check, whose proposals
        are read again as the merge reads them. The graph the rules read is the journal's: what
        the decomposition wrote (its head, the run's base revision), what a person declared and
        what each interface holds, at the run's head.
        """
        if check.refused_by is not None:
            return check, ()
        try:
            proposals = self._graph.proposals(subtask_id, commit, role)
        except ProposalRefusedError:
            return check, ()  # the merge reads them again, and halts on the refusal
        lines = self._journal_lines()
        base = _graph_at(lines, self.state.base_revision)
        head = _graph_at(lines, self.state.journal_head)
        refused = assumed.refusals(
            proposals,
            role=role,
            cross_owners=owners_of("cross_nodes"),
            given=_quantity_keys(base, lambda q: True),
            declared=_quantity_keys(head, lambda q: "declared" in q),
            interfaces={
                node_id: payload
                for node_id, payload in head.items()
                if payload.get("kind") == "interface"
            },
            nodes=head,
            signed=self._signed_names(role),
            # Every quantity the run's journal ever held with a record: from the store, so it
            # holds across a kill, a resume and a replay.
            ever={
                (str(line.node_id), name)
                for line in lines
                for name, _ in assumed.assumed_in(dict(line.payload or {}))
            },
        )
        if not refused:
            refused = assumed.too_many(
                assumed.stated(proposals), limit=self.config.limits.assumptions_per_change
            )
        if not refused:
            refused = assumed.repeats(assumed.stated(proposals), self._rejected_before(subtask_id))
        if not refused:
            return check, assumed.stated(proposals)
        nodes = ",".join(sorted({node_id for node_id, _ in refused}))
        refusal = check.model_copy(
            update={
                "refused_by": "assumption",
                "reason": "; ".join(reason for _, reason in refused),
                "subject": nodes,
                "declaration": None,
                "disputes": (),
                "followed": (),
                "exports": (),
            }
        )
        return refusal, ()

    def _returned_plain(self, subtask_id: str, role: str, commit: str) -> tuple[ReturnedPlain, ...]:
        """Each quantity an earlier attempt of the subtask stated, written plain by this one.

        From the run's own lines: each earlier attempt's stated assumptions and its review's
        class for each, the later attempt's where two judged one. Recomputed at every check, so
        an attempt taken over at a resume shows its reviewer the same list. A restart's successor
        is the same module: its predecessors' attempts are earlier ones, oldest first.
        """
        earlier: dict[str, AssumptionClass | None] = {}
        attempts = [
            attempt
            for sub in chain(self.state, subtask_id)
            for attempt in (
                sub.attempts[:-1] if sub.plan.subtask_id == subtask_id else sub.attempts
            )
        ]
        for before in attempts:
            lines = (
                {line.assumption: line.classed_as for line in before.review.result.assumptions}
                if before.review is not None
                else {}
            )
            for line in before.assumptions:
                earlier[line.assumption.id] = lines.get(line.assumption.id)
        if not earlier:
            return ()
        try:
            proposals = self._graph.proposals(subtask_id, commit, role)
        except ProposalRefusedError:
            return ()
        return assumed.returned_plain(proposals, earlier)

    def _rejected_before(self, subtask_id: str) -> list[StatedAssumption]:
        """Each assumption an earlier attempt of the module stated and its review rejected.

        A restart's successor is the same module: its predecessors' attempts are earlier ones.
        """
        return rejected_assumptions(self.state, subtask_id, but_the_last=True)

    def _signed_names(self, role: str) -> tuple[str, ...]:
        """The quantity names a person's sign-off of ``role`` shows, under the run's own table."""
        rules = self.state.sign_off_rules
        rule = rules.rule_of(role) if rules is not None else None
        return rule.shown if rule is not None else ()

    def _assumption_clean(self, subtask_id: str, one: StatedAssumption) -> bool:
        """A stated assumption's words show no material a role session may not read; else halt."""
        seen = self._material.seen(assumed.text_of(one))
        if seen is None:
            return True
        cause: IncidentCause = "held_out_read" if seen == "held_out" else "review_material_read"
        what = "held-out" if seen == "held_out" else "reviewer"
        self._incident(subtask_id, cause, f"{what} material in an assumption {subtask_id} stated")
        return False

    def _decisions_refusal(self, subtask_id: str, commit: str, check: ChangeCheck) -> ChangeCheck:
        """``check``, or the refusal of an integration attempt that leaves a carried item id out.

        Integration's issued state names each decision a person took with a note as an open point
        of the design, by the item's id. The files of its module directory, as the attempt's commit
        holds them, must hold each id as written, in the limits statement; the ids missing are
        named. A file an earlier pass wrote and this one left alone counts. A sign-off is carried
        and is not asked for. Nothing else of its wording is checked here: its reviewer reads the
        same record. In either mode.
        """
        if check.refused_by is not None or subtask_id != self.state.completion_subtask:
            return check
        module_dir = self.state.subtasks[subtask_id].plan.module_dir
        missing = ids_missing(self.state, self._merger.module_text(commit, module_dir))
        if not missing:
            return check
        named = ", ".join(missing)
        reason = (
            f"the completion check: the attempt leaves out the id of {len(missing)} decision"
            f"{'' if len(missing) == 1 else 's'} a person took, each an open point of the design: "
            f"{named}. Write each id whole in the limits statement under {module_dir}/, with what "
            "the decision means for the design."
        )
        unread = self._merger.module_unread(commit, module_dir)
        if unread:
            reason += (
                f" The check did not read {len(unread)} file{'' if len(unread) == 1 else 's'} "
                f"under {module_dir}/ over the bound of {MODULE_FILE_BYTES} bytes: "
                f"{', '.join(shown_name(name) for name in unread)}; an id written there is not "
                "counted."
            )
        return check.model_copy(
            update={
                "refused_by": "declaration",
                "reason": reason,
                "subject": DECLARATION_PATH,
                "declaration": None,
                "disputes": (),
            }
        )

    def _sign_off_refusal(self, check: ChangeCheck) -> ChangeCheck:
        """``check``, or the declaration's refusal where it names a module whose sign-off is owed.

        In either mode: such a module is not complete in this run, and integration's next attempt
        is told which module to leave out, by name (ARCH-130).
        """
        declared = check.declaration
        if check.refused_by is not None or declared is None:
            return check
        owed = self.state.sign_offs_open()
        named = [module for module in declared.modules if module in owed]
        if not named:
            return check
        why = "; ".join(
            f"it names module {module!r}, whose "
            f"{(sign_off_open(self.state, module) or '').removeprefix('its ')}"
            for module in named
        )
        reason = (
            f"{DECLARATION_PATH}: {why}. A module whose sign-off is owed is not complete in this "
            "run: declare the others, and leave it out."
        )
        return check.model_copy(
            update={
                "refused_by": "declaration",
                "reason": reason,
                "subject": DECLARATION_PATH,
                "declaration": None,
                "disputes": (),
            }
        )

    def _sign_off_holds(self, module: str) -> bool:
        """What a module's sign-off binds, read again from the graph, is what its latest item bound.

        Before its completion line, for a module whose role owes a sign-off: the nodes, their
        revisions and the values' digest, as the graph at the run's recorded head gives them. The
        log alone cannot see a cross node newly constraining the module's, and a halt clears what
        owes a merge's raise, so a raise lost there would leave an approve of older values
        counting. Where they differ, no completion is written: the sign-off is raised again on what
        the graph gives, the line saying it was found here, and the run goes on with the module's
        sign-off owed; or, where the journal was rewritten (:meth:`_raisable_again`), it halts.
        """
        if module not in self.state.owing_sign_off():
            return True
        earlier = self.state.sign_offs_of(module)
        bound = bound_set(self.state, module, self._latest_nodes(), owners_of("cross_nodes"))
        digest = values_sha256(bound)
        line = tuple(BoundValue(node_id=b.node_id, revision=b.revision) for b in bound)
        if earlier and (earlier[-1].bound, earlier[-1].values_sha256) == (line, digest):
            return True
        if not self._raisable_again(module, earlier, line, "before its completion line"):
            return False
        integration = self.state.completion_subtask
        if integration is None:
            msg = "a completion step in a run with no subtask that declares one"
            raise RunStateError(msg, run_dir=str(self.run_dir))
        merged = (integration, self.state.subtasks[integration].attempts[-1].number)
        item = self._listed_sign_off(module, bound, digest, line, merged, again=True)
        self._emit(
            SignOffRaisedAgain(
                **self._env(),
                found="completion",
                subtask_id=merged[0],
                attempt=merged[1],
                raised=item,
            )
        )
        return False

    def _module_sessions(self, module: str, before: int | None = None) -> list[SessionEnded]:
        """The sessions of the attempts merged in ``module``'s directory, before line ``before``.

        Of the subtasks that stood in the plan at that line, or now where none is given.
        """
        directory = self.state.subtasks[module].plan.module_dir
        order = self.state.order if before is None else order_at(self.state, before)
        return [
            attempt.session
            for subtask_id in order
            if self.state.subtasks[subtask_id].plan.module_dir == directory
            for attempt in self.state.subtasks[subtask_id].attempts
            if attempt.merged is not None
            and (before is None or attempt.merged.seq < before)
            and attempt.session is not None
        ]

    def _sign_off_item_for(
        self,
        module: str,
        item_id: str,
        bound: tuple[Bound, ...],
        digest: str,
        *,
        round_: int,
        merged: tuple[str, int],
        ts: str,
        before: int | None = None,
        reject: SignOffReject | None = None,
        again: bool = False,
    ) -> QueueItem:
        """The item a module's sign-off is listed on, from the record and the graph.

        The one builder, so the item a decision is taken on is held to it whole. Its links are the
        streams of every attempt merged in the module's directory before its line. ``reject`` is
        what its reject does as the record gave it at the raise; by default, as it gives it now.
        ``again``: raised again on values no sign-off line raised (:class:`SignOffRaisedAgain`).
        """
        rules = self.state.sign_off_rules
        sub = self.state.subtasks[module]
        rule = rules.rule_of(sub.plan.assigned_role) if rules is not None else None
        if rule is None:
            msg = "a sign-off item for a module whose role owes none"
            raise RunStateError(msg, run_dir=str(self.run_dir), module=module)
        sessions = self._module_sessions(module, before)
        said = reject if reject is not None else sign_off_reject(self.state, module)
        return sign_off_item(
            item_id=item_id,
            run_id=self.config.run_id,
            module=module,
            role=sub.plan.assigned_role,
            signs=rule.signs,
            merged=merged,
            own=self.state.subtasks[merged[0]].plan.module_dir == sub.plan.module_dir,
            values=values_text(bound, digest),
            checks=rule.checks,
            quantities=shown(rule, bound),
            # By the run's own names for each stream, never the path it had on the machine: a
            # record of the run reads the same wherever the run directory is.
            trajectories=tuple(
                "/".join(stream_parts(s.session_id)) for s in sessions if s.trajectory is not None
            ),
            round_=round_,
            ts=ts,
            consequence=sign_off_consequence(said) if self._acts() else None,
            reject=said,
            again=again,
        )

    def _sign_off_bound(self, item_id: str) -> tuple[Bound, ...] | None:
        """What the sign-off item ``item_id`` binds, read again from the journal.

        At the revisions its line names; ``None`` where the run raised no such item or the journal
        lacks a line.
        """
        held = self.state.sign_off_lines.get(item_id)
        if held is None:
            return None
        wanted = {(value.node_id, value.revision) for value in held[1].bound}
        found = {
            (one.node_id, one.rev): dict(one.payload)
            for one in self._journal_lines()
            if (one.node_id, one.rev) in wanted
        }
        if set(found) != wanted:
            return None
        return tuple(
            Bound(node_id=node, revision=rev, quantities=quantities_of(found[(node, rev)]))
            for node, rev in sorted(wanted)
        )

    def _sign_off_fix_order(self, item_id: str, merged_at: int) -> PersonOrder:
        """The order the one fix a reject of ``item_id`` ordered is given: the values it showed.

        Raises:
            RunStateError: the journal no longer holds what the item bound, or the reject has no
                note on the record.
        """
        bound = self._sign_off_bound(item_id)
        taken = self.state.taken.get(item_id)
        if bound is None or taken is None:
            msg = "a sign-off fix whose item's values or reject the record does not give"
            raise RunStateError(msg, run_dir=str(self.run_dir), item=item_id)
        try:
            return sign_off_order(
                item_id, merged_at, values_text(bound, values_sha256(bound)), taken.note
            )
        except ValueError as exc:
            raise RunStateError(str(exc), run_dir=str(self.run_dir), item=item_id) from None

    def _sign_off_fix_fits(self, item_id: str, note: str | None) -> bool:
        """Whether the fix a reject of ``item_id`` with ``note`` orders is read whole by review.

        What the reviewer is told quotes the order, and the order quotes the values.
        """
        bound = self._sign_off_bound(item_id)
        raised = self.state.sign_offs.get(item_id)
        if bound is None or raised is None or note is None:
            return False
        merged_at = self.state.subtasks[raised.module].attempts[-1].number
        values = values_text(bound, values_sha256(bound))
        return fits_one_read(person_order_text(sign_off_order(item_id, merged_at, values, note)))

    def _sign_off_item_of(self, item: QueueItem) -> QueueItem | None:
        """The sign-off item the record and the graph build for ``item``'s id; ``None`` if none.

        The values are read again from the journal at the revisions the item's line names, so a
        line of the journal or the queue rewritten since the raise is no longer the item.
        """
        held = self.state.sign_off_lines.get(item.item_id)
        bound = self._sign_off_bound(item.item_id)
        if held is None or bound is None:
            return None
        line, raised = held
        round_ = [i.item_id for i in self.state.sign_offs_of(raised.module)].index(item.item_id)
        return self._sign_off_item_for(
            raised.module,
            item.item_id,
            bound,
            values_sha256(bound),
            round_=round_ + 1,
            merged=(line.subtask_id, line.attempt),
            ts=item.ts,
            before=line.seq,
            reject=self.state.sign_offs[item.item_id].reject,
            again=isinstance(line, SignOffRaisedAgain),
        )

    def _signed_sessions(self, item: QueueItem) -> list[SessionEnded]:
        """The sessions whose streams a sign-off item links, which a signature binds too."""
        held = self.state.sign_off_lines.get(item.item_id)
        if held is None:
            return []
        line, raised = held
        return self._module_sessions(raised.module, line.seq)

    def _contract_item_for(self, tested: ContractTested, item_id: str, *, ts: str) -> QueueItem:
        """The item a failed contract lists, from the record as it stood when the item was raised.

        The one builder, so the item a decision is taken on is held to it whole. Its links are the
        sessions of every attempt merged in either module's directory before the result, of the
        subtasks that stood in the plan at the item's own line, or that stand now for an item not
        raised yet. A restart of another module replaces sizing's closing pass: an item raised
        before it still links that pass's session, and one raised after it never did, also where
        the result came before the restart.
        """
        line = next(
            (
                e.seq
                for e in self.log.events
                if isinstance(e, ContractItemRaised) and e.item_id == item_id
            ),
            None,
        )
        order = self.state.order if line is None else order_at(self.state, line)
        pair = tested.result.pair
        dirs = {
            self.state.subtasks[s.subtask_id].plan.module_dir
            for s in (pair.producer, pair.consumer)
        }
        trajectories = tuple(
            attempt.session.trajectory
            for subtask_id in order
            if self.state.subtasks[subtask_id].plan.module_dir in dirs
            for attempt in self.state.subtasks[subtask_id].attempts
            if attempt.merged is not None
            and attempt.merged.seq < tested.seq
            and attempt.session is not None
            and attempt.session.trajectory is not None
        )
        start = next((e.spec_commit for e in self.log.events if isinstance(e, Decomposed)), "")
        raised = len(self.state.items_of(pair))
        return contract_item(
            item_id=item_id,
            run_id=self.config.run_id,
            tested=tested,
            rulings=tuple(self.state.rulings_of(tested)),
            round_=raised + 1 if line is None else raised,
            run_span=(start or tested.commit, tested.commit),
            trajectories=trajectories,
            ts=ts,
            consequence=contract_consequence(self.state, tested) if self._acts() else None,
            choices=contract_choices(self.state, tested) if self._acts() else None,
        )

    def _contract_item_holds(self, item: QueueItem) -> bool:
        """The contract item as listed is the one the record builds, its rulings the journal's."""
        tested = self.state.contract_items.get(item.item_id)
        if tested is None:
            self._incident(None, "queue_item_mismatch", f"the run raised no item {item.item_id}")
            return False
        if not self._rulings_hold(tested):
            return False
        if self._contract_item_for(tested, item.item_id, ts=item.ts) != item:
            detail = f"item {item.item_id} is not the item the run's record builds"
            self._incident(None, "queue_item_mismatch", detail)
            return False
        return True

    def _complete(self, step: Step) -> None:
        """Record the completion the record owes next (ARCH-051).

        Integration's attempt merged with its diff clean, its declaration names the module, and
        every precondition holds for it: the run state owes the line only then, in plan order.
        Before the line, the declaration, every recorded contract result and the system-scope result
        are taken again (:meth:`_record_holds`).
        """
        integration = self.state.completion_subtask
        if step.subtask_id is None or integration is None:
            msg = "a completion step with no module, or in a run with no subtask that declares one"
            raise RunStateError(msg, step=step.kind)
        # The writer refuses the line unless the register names the declaring role as the one
        # owner of completion, and a refusal there records nothing, in this process or any after
        # it. So the register is asked first, as a dispatch asks it (:meth:`_mark_borne_out`),
        # and the run halts with the cause on the record.
        why = completion_owner_problem(self.state.subtasks[integration].plan.assigned_role)
        if why is not None:
            self._incident(None, "duty_breach", f"subtask {integration}: {why}")
            return
        if not self._record_holds(integration) or not self._sign_off_holds(step.subtask_id):
            return
        attempt = self.state.subtasks[integration].attempts[-1].number
        self._emit(
            ModuleCompleted(
                **self._env(), subtask_id=step.subtask_id, declared_by=integration, attempt=attempt
            )
        )

    def _record_holds(self, declaring: str | None = None) -> bool:
        """What a completion line, or integration's issued state, rests on is what the stores give.

        Taken again in this order, and the first that differs halts the run with nothing written:
        the merged attempt's declaration (before a completion line, ``declaring`` naming
        integration's subtask), every recorded contract result, and the system-scope result.
        """
        if declaring is not None and not self._declaration_holds(declaring):
            return False
        return self._results_hold() and self._follow_ups(write=False) and self._scope_holds()

    def _owed(
        self,
        events: Sequence[Event],
        *,
        every: bool = False,
        last_only: bool = False,
        dropped_before: bool = True,
    ) -> Mapping[str, tuple[OwedEdge, ...]]:
        """What sizing's closing pass owed the domain modules on the record up to ``events``.

        Every closing pass a restart replaced counts with the one that stands: what each wrote is
        in the design. With ``last_only``, the one that stands alone, as the version before read
        it (:meth:`_follow_ups`).

        Candidates are the domain modules that merged with an attempt left to reopen at: one
        that merged on its fix, or at the last attempt number, has none, and the propagation check
        judges its nodes as written.
        A module whose order its reviewer could not read whole is owed the last closing pass's
        part of it, or none where that does not fit either: the check judges its edges as they
        stand. With ``every``, each done domain module's edges, owed or not: what the integration
        item names. ``dropped_before`` is :func:`owed`'s: without it, and with ``last_only``, what
        the rule a record may have been written by owed.
        """
        state = replay(events)
        closing = state.closing_pass()
        if closing is None or state.subtasks[closing].status != "done":
            return {}
        directory = state.subtasks[closing].plan.module_dir
        candidates = {
            s
            for s in state.integrated()
            if (sub := state.subtasks[s]).status == "done"
            and sub.plan.module_dir != directory
            and (every or sub.attempts[-1].merged is not None)
            and (every or not any(a.fix for a in sub.attempts))
            # A module at the last attempt number has none to reopen at: after a sign-off's fix.
            and (every or sub.attempts[-1].number < attempt_limit(state.repair_budget))
        }
        passes = {s.plan.subtask_id for s in chain(state, closing)}
        if last_only:
            passes = {closing}
        _, change_sets = change_history(events)
        head = max((r for c in change_sets for r in c.revisions), default=0)
        lines = [line for line in self._journal_lines() if line.rev <= head]
        found = owed(lines, change_sets, passes, candidates, dropped_before=dropped_before)
        if every:
            return found

        def fits(subtask_id: str, edges: Sequence[OwedEdge]) -> bool:
            merged_at = state.subtasks[subtask_id].attempts[-1].number
            order = follow_up_order(lines, change_sets, passes, edges, merged_at)
            return fits_one_read(person_order_text(order))

        last = owed(lines, change_sets, {closing}, candidates, dropped_before=dropped_before)
        owes: dict[str, tuple[OwedEdge, ...]] = {}
        for subtask_id, edges in found.items():
            if fits(subtask_id, edges):
                owes[subtask_id] = edges
            elif subtask_id in last and fits(subtask_id, last[subtask_id]):
                owes[subtask_id] = last[subtask_id]
        return owes

    def _follow_ups_told(self) -> str | None:
        """Each module sizing's closing pass reached, its edges, and how its follow-up ended.

        From the record's structured fields alone: why it did not merge, the gate's failing
        check, the review's rejecting rubric items with their results, and its blocking criteria
        and items. Never the gate's, a reviewer's or a session's own words. ``None`` when no edge
        was reached, so the item keeps its words.
        """
        events = self.log.events
        taken = [
            e
            for e in events
            if isinstance(e, SubtaskReopened)
            and e.cause is not None
            and e.seq > self.state.follow_up_scope
        ]
        reached = self._owed(events[: taken[0].seq] if taken else events, every=True)
        if not reached:
            return None
        at = {e.subtask_id: e.attempt for e in taken}
        told = []
        for subtask_id, edges in reached.items():
            named = _listed([f"{render.held(e.source)} -> {render.held(e.target)}" for e in edges])
            sub = self.state.subtasks[subtask_id]
            now = next((a for a in sub.attempts if a.number == at.get(subtask_id)), None)
            who = render.held(
                subtask_id, SUBTASK_PATTERN, PLANNED_ID_MAX_LENGTH, render.REFUSED_SUBTASK
            )
            told.append(
                f"{who} (owed {named}): {_follow_up_end(now, sub, budget=self.state.repair_budget)}"
            )
        return _account(told)

    def _follow_up_order(self, followed: SubtaskReopened) -> PersonOrder:
        """The follow-up's order, from the journal and the history where it was written."""
        _, change_sets = change_history(self.log.events[: followed.seq])
        closing = self.state.closing_pass()
        passes = {s.plan.subtask_id for s in chain(self.state, closing)} if closing else set()
        lines = self._journal_lines()
        edges = followed.owed or ()
        return follow_up_order(lines, change_sets, passes, edges, followed.attempt - 1)

    def _no_follow_up_owed(self) -> bool:
        """Write the line that no follow-up is owed where it is due; whether it was written.

        At the integration step, once it found none owed, in a run that acts while a sign-off
        item is undecided and the record says nothing of the follow-ups: the person is then
        asked after them, on the values the call is made on (ARCH-130).
        """
        if not self.state.no_follow_up_due():
            return False
        self._emit(NoFollowUpOwed(**self._env()))
        return True

    def _follow_ups(self, *, write: bool) -> bool:
        """The follow-ups on the record are what the journal owed where the first was written.

        With ``write``, the integration call's: the ones owed and not yet written are written, in
        plan order, each reopening its domain module at its next attempt, by code (ARCH-051), and
        whether the call may run now is returned. A process killed between two of them left a
        plan-order prefix, and the rest follows; once any of their attempts began, none does.
        Otherwise, whether what is recorded holds. A difference halts the run. The line that no
        follow-up is owed is held the same way, to what the journal owed where it was written:
        after it, none is written.

        Versions before read the last closing pass alone, and the first of them only the edges a
        source had just before or after the change. A run they wrote may hold fewer follow-ups, or
        the line that none is owed. The record is held to today's rule first and to theirs next
        (:data:`_OWED_READINGS`), and a round begun under one of them is finished under it: what
        it left out, the system-scope call still judges. A round with nothing on the record is
        always today's.
        """
        self._follow_ups_checked = True
        events = self.log.events
        none = self.state.no_follow_up
        if none is not None:
            # Under gate off the call is never made, so the line came before the skip and the
            # journal is not asked what that call would have been owed. A call skipped for any
            # other reason has no such release: the line is held to what the journal owed.
            call = self.state.integration
            off = isinstance(call, IntegrationGateSkipped) and call.reason == "gate_mode=off"
            at = events[: none.seq]
            if not off and all(
                self._owed(at, last_only=last_only, dropped_before=dropped_before)
                for last_only, dropped_before in _OWED_READINGS
            ):
                detail = "the journal owed a follow-up where the record says no follow-up is owed"
                self._incident(None, "foreign_journal_line", detail)
                return False
            return True
        taken = [
            e
            for e in events
            if isinstance(e, SubtaskReopened)
            and e.cause is not None
            and e.seq > self.state.follow_up_scope
        ]
        if not taken and not write:
            return True
        at = events[: taken[0].seq] if taken else events
        recorded = [(e.subtask_id, e.owed) for e in taken]
        subs = self.state.subtasks
        begun = any(subs[e.subtask_id].attempts[-1].number >= e.attempt for e in taken)
        for last_only, dropped_before in _OWED_READINGS:
            found = self._owed(at, last_only=last_only, dropped_before=dropped_before)
            wanted = [(s, found[s]) for s in self.state.order if s in found]
            whole = begun or not write
            if recorded == (wanted if whole else wanted[: len(recorded)]):
                break
        else:
            detail = "the follow-ups on the record are not what the journal owed where written"
            self._incident(None, "foreign_journal_line", detail)
            return False
        if begun or not write:
            return True
        for subtask_id, edges in wanted[len(recorded) :]:
            last = subs[subtask_id].attempts[-1]
            merge_commit = last.merged.merge_commit if last.merged is not None else ""
            self._before_a_reopen(subtask_id)
            self._emit(
                SubtaskReopened(
                    **self._env(),
                    subtask_id=subtask_id,
                    merge_commit=merge_commit,
                    attempt=last.number + 1,
                    cause="follow_up",
                    owed=edges,
                )
            )
        return not wanted

    def _no_declaration_at_head(self, declaring: str) -> bool:
        """The run head integration's window would start from holds no declaration; else halted.

        Only integration's own accepted attempt puts one on the run branch, and it is its last:
        one there before its window (in the run's start commit, say) is no attempt's of this run.
        Read before its first window: no line but integration's follows the integration call, so
        the run head does not move between its attempts, and a foreign move halts the run anyway.
        """
        head = self.state.run_head
        try:
            found = head is not None and self._changes.declaration_at(head, declaring) is not None
        except (DeclarationError, GitError):
            found = True
        if found:
            detail = (
                "a completion declaration was on the run branch before integration's window; no "
                "attempt of this run wrote it"
            )
            self._incident(None, "declaration_mismatch", detail)
        return not found

    def _declaration_holds(self, declaring: str) -> bool:
        """The merged attempt's declaration line is what its merged commit holds, read again.

        Replay holds the line to its place and its form, and its modules and its digest are fields
        of their own: a module list rewritten in place with the digest kept still replays. So the
        declaration is read again from the commit the attempt merged, with the change check's
        parser, and both are compared with the line. A difference, or a commit that no longer
        gives a declaration, halts the run, and no completion is written over it.
        """
        now = self.state.subtasks[declaring].attempts[-1]
        line, merged = now.declaration, now.merged
        try:
            again = (
                None
                if merged is None
                else self._changes.declaration_at(merged.merge_commit, declaring)
            )
        except (DeclarationError, GitError):
            again = None
        held = None if again is None else (again.modules, again.sha256)
        if line is not None and held == (line.modules, line.declaration_sha256):
            return True
        detail = (
            f"integration's declaration recorded at line {line.seq if line else 'none'} is not "
            "what the commit its attempt merged holds"
        )
        self._incident(None, "declaration_mismatch", detail)
        return False

    def _scope_holds(self) -> bool:
        """The system-scope result on the record is, whole, what the gate gives again at its place.

        The question is the call's own, read from the log up to the gate's line: the run head, and
        the change history over the canonical store, which the gate refuses unless the journal
        still ends where that history says. In this harness nothing writes the store after the
        call, so an honest run is asked the same question and gives the same answer; a rewritten
        line, a journal moved past the line's revision, or a gate that cannot answer halts the run.
        """
        ran = self.state.integration
        if not isinstance(ran, IntegrationGateRan):
            return True
        prefix = self.log.events[: ran.seq]
        head, mode = run_head_of(prefix), self.config.gate_mode
        again: GateResult | None = None
        if head is not None and mode != "off" and self._gate is not None:
            baseline, change_sets = integration_history(prefix)
            artefact = IntegrationArtefact(
                run_id=self.config.run_id,
                graph_root=str(self._graph.root),
                run_head=head,
                baseline_revision=baseline,
                change_sets=change_sets,
            )
            self._held_journal()
            try:
                again = self._gate.check_integration(artefact, mode=mode)
            except (GateError, DesignStateError):
                again = None
        if again == ran.result:
            return True
        detail = (
            f"the system-scope result recorded at line {ran.seq} is not what the gate gives again "
            "over the canonical store at its place"
        )
        self._incident(None, "foreign_journal_line", detail)
        return False

    def _results_hold(self) -> bool:
        """Every contract result on the record is, whole, what the journal gives at its revision.

        A completion reads each pair's latest result as the log holds it, and replay holds a
        result to its place, never to the graph. So before a completion line each recorded result
        is taken again over the canonical journal at the revision it records, as the contract step
        took it. One that differs, or that the journal can no longer give, is not what the store
        holds: the run halts, and no completion is written over it. Integration's issued state
        quotes the same results, so they are taken again before it is built, too.
        """
        self._held_journal()
        for line in self.state.contracts:
            pair = line.result.pair
            try:
                again = check_pair(pair, nodes_at(self._graph.root, line.revision))
            except (DesignStateError, ContractError):
                again = None
            if again != line.result:
                detail = (
                    f"the contract result of {pair.producer.module} to {pair.consumer.module} "
                    f"recorded at line {line.seq} is not what the canonical journal gives at "
                    f"revision {line.revision}"
                )
                self._incident(None, "foreign_journal_line", detail)
                return False
        return True

    def _diff(self, subtask_id: str, attempt: int) -> None:
        # A person's approve is carried on from the record, never resumed: its attempt ended
        # without a merge, so no resume line takes the cursor back. A process killed after the
        # stage line and before the check leaves the stage entered, and the check is made under
        # it, so the stage is never entered twice and the check never left out.
        if self.state.subtasks[subtask_id].attempts[-1].cursor != "diff":
            self._stage(subtask_id, attempt, "diff")
        self._held_journal()
        now = self.state.subtasks[subtask_id].attempts[-1]
        # A check on the record here named divergences, since a clean one makes the subtask done:
        # a process was killed before the incident it owed, which is written now, and nothing
        # twice. Killed after the incident, it owed the halt alone, the run's next step.
        checked = now.diff
        since = min(now.applied.values()) - 1 if now.applied else self.state.journal_head
        role = self.state.subtasks[subtask_id].plan.assigned_role
        followed = now.changes.followed if now.changes is not None else ()
        admitted = frozenset(
            now.applied[e.interface] for e in followed if e.interface in now.applied
        )
        found = (
            self._graph.divergences(since, role, admitted=admitted)
            if admitted
            else self._graph.divergences(since, role)
        )
        named = tuple(str(d) for d in found)
        if checked is None:
            self._emit(
                DiffChecked(
                    **self._env(), subtask_id=subtask_id, attempt=attempt, divergences=named
                )
            )
            if not named and self.state.sign_off_after is not None:
                # The merge's sign-off items, straight after its clean diff: where the log alone
                # owes one, a process killed before it writes it at its next step.
                self._raise_sign_offs()
        else:
            # The graph still holds those writes, so it gives the cause; the check's own line,
            # the detail.
            named = checked.divergences
        if named:
            # A write past the store's own guard is the graver of the two, and the cause a
            # step that made one was always recorded under; duty breaches alone are a breach.
            # A declared quantity touched past the store's guard is the journal's integrity, as
            # the head check names it, not a role's duty.
            foreign = any(d.reason == REJECT_CROSS_ROLE for d in found)
            declared = any(
                d.reason in (REJECT_DECLARED_FIXED, REJECT_DECLARED_FORGED) for d in found
            )
            cause: IncidentCause = (
                "cross_role_write"
                if foreign
                else "foreign_journal_line"
                if declared
                else "duty_breach"
            )
            self._incident(subtask_id, cause, "; ".join(named))

    # -- what is not an attempt ---------------------------------------------------------

    def _limit_reached(self, subtask_id: str, attempt: int) -> None:
        """Reject the attempt whose session met its own limit, in a run where that spends it.

        Nothing the session left is checked, gated or reviewed. Its commit is kept as any refused
        attempt's is, and the next attempt works on from it.
        """
        session = self.state.subtasks[subtask_id].attempts[-1].session
        cause = session.cause if session is not None else None
        self._reject(subtask_id, attempt, Finding.from_session_limit(cause))

    def _infra_failed(self, subtask_id: str, attempt: int) -> None:
        now = self.state.subtasks[subtask_id].attempts[-1]
        delay = infra_retry_delay(self.config.bounds.infra_retry_delays_s, now.retries_done)
        cause = now.session.cause if now.session else "unknown"
        if now.session is not None and now.session.usage_limit is not None:
            who = f"session {now.session.session_id}"
            self._wait_for_limit(subtask_id, attempt, now.session.usage_limit, who, review=False)
            return
        if cause == "credential_refused":
            variable = SECRET_VARIABLE[self.config.auth]
            detail = (
                f"subtask {subtask_id} attempt {attempt}: the API refused the "
                f"{self.config.auth} credential; replace {variable} and resume"
            )
            self._emit(Halted(**self._env(), reason="credential_refused", detail=detail))
            return
        if cause == "sandbox_unavailable":
            detail = (
                f"subtask {subtask_id} attempt {attempt}: the session's OS layer would not "
                "start, so the session refused to run without it; repair the sandbox's "
                "dependencies and resume (the binary's message is in the session's stream)"
            )
            self._emit(Halted(**self._env(), reason="os_layer_unavailable", detail=detail))
            return
        if cause == "disk_full":
            # Never retried: the binary said a full disk lost the session's own records,
            # and the harness measured the volume as full. Nothing the session did is
            # taken, and no line lifts the halt: a person starts a new run.
            detail = (
                f"subtask {subtask_id} attempt {attempt}: the session's binary said a full "
                "disk lost the session's own records, and the volume holding them was "
                "measured full when it ended. This halt is final: the run is not resumed; free "
                "the space and start a new run from the plan"
            )
            self._emit(Halted(**self._env(), reason="disk_full", detail=detail))
            return
        if delay is None:
            detail = (
                f"subtask {subtask_id} attempt {attempt}: {cause} after "
                f"{now.retries_done} infrastructure retries"
            )
            self._emit(Halted(**self._env(), reason="infrastructure_exhausted", detail=detail))
            return
        self._emit(
            InfraRetryScheduled(
                **self._env(),
                subtask_id=subtask_id,
                attempt=attempt,
                retries_done=now.retries_done,
                delay_s=delay,
            )
        )
        self._sleep(delay)

    def _wait_for_limit(
        self, subtask_id: str, attempt: int, limit: UsageLimit, who: str, *, review: bool
    ) -> None:
        """Halt the run waiting for the account's usage limit to reset.

        No retry is spent and nothing goes to a person: a role session that ended on the limit
        does not move the attempt count, and a review that could not run leaves the attempt
        waiting for it. A resume after the reset goes on exactly there (:meth:`resume`). What a
        role session wrote before the limit is not committed: its worktree is kept as it was,
        the session after the reset runs in it, and the attempt's completed end commits it.
        """
        env = self._env()
        held = held_at(limit, env["ts"])
        waits = (
            "its review is still owed"
            if review
            else "the attempt count does not move; its worktree is kept as it was"
        )
        kind = f"a {limit.limit_type} limit, " if limit.limit_type else ""
        far = (
            f"; the stream's reset {held.out_of_range_reset} is out of range, not taken"
            if held is not None and held.out_of_range_reset is not None
            else ""
        )
        detail = (
            f"subtask {subtask_id} attempt {attempt}: {who} ended on the account's usage limit "
            f"({kind}resets {limit.resets or 'not given'}){far}; {waits}; resume after "
            f"{resume_after(env['ts'], held)}"
        )
        self._emit(Halted(**env, reason="usage_limit", detail=detail, usage_limit=held))

    def _earlier_sessions(self, subtask_id: str, attempt: int) -> tuple[SessionTrajectory, ...]:
        """The attempt's sessions before the one that completed it, each with its stream.

        Raises:
            RunStateError: an earlier session left a sealed stream the log does not name,
                so the attempt's whole trajectory cannot be shown.
        """
        now = self.state.subtasks[subtask_id].attempts[-1]
        found = []
        for session in now.ended[:-1]:
            if session.trajectory_seal is None:
                continue  # it left no stream: nothing it did is on record to show
            if session.trajectory is None:
                msg = "an earlier session of the attempt has a sealed stream the log does not name"
                raise RunStateError(msg, subtask=subtask_id, attempt=str(attempt))
            found.append(
                SessionTrajectory(
                    session_id=session.session_id,
                    trajectory=session.trajectory,
                    trajectory_sha256=session.trajectory_seal.sha256,
                    trajectory_length=session.trajectory_seal.length,
                )
            )
        return tuple(found)

    def _attempt_series(
        self, subtask_id: str, attempt: int, checks: tuple[SeriesCheck, ...]
    ) -> AttemptSeries | None:
        """The records the attempt's sessions sealed or discarded, and its quantities' checks.

        Read from the attempt's own session-end lines, a later session's record superseding
        an earlier one's of the same id, as the change check read them. A discarded record is
        one the collector sealed the bytes of; a list cut at its bound is carried with it, so
        the review is told it was cut. ``None`` for an attempt with none of these.
        """
        ended = self.state.subtasks[subtask_id].attempts[-1].ended
        entries = attempt_records(ended, subtask_id, attempt)
        discarded = tuple(
            AttemptDiscard(session_id=session.session_id, entry=entry)
            for session in ended
            for entry in session.series.discarded
            if entry.sha256 is not None or entry.name == OVERFLOW_NAME
        )
        # What any session of the attempt left as bytecode, found at its end: shown, never kept;
        # with it, why none of that session's records is vouched for, where its end says so.
        bytecode = tuple(
            AttemptBytecode(
                session_id=session.session_id,
                found=max(session.series.bytecode_found, len(session.series.bytecode)),
                files=session.series.bytecode,
                not_vouched=session.series.not_vouched,
            )
            for session in ended
            if session.series.bytecode
            or session.series.bytecode_found
            or session.series.not_vouched is not None
        )
        # What any session left in its scratch folder, recorded before it was emptied.
        scratch = tuple(
            AttemptScratch(
                session_id=session.session_id,
                found=max(session.series.scratch_found, len(session.series.scratch)),
                files=session.series.scratch,
                cut=session.series.scratch_cut,
            )
            for session in ended
            if session.series.scratch or session.series.scratch_found
        )
        if not entries and not checks and not discarded and not bytecode and not scratch:
            return None
        return AttemptSeries(
            run_dir=str(self.run_dir),
            subtask_id=subtask_id,
            attempt=attempt,
            records=tuple(AttemptRecord(session_id=e.session_id, record=e.record) for e in entries),
            checks=checks,
            discarded=discarded,
            bytecode=bytecode,
            scratch=scratch,
        )

    def _sealed_hold(self, sessions: list[SessionEnded]) -> bool:
        """Every stream the sessions name is sealed and still what was sealed; else an incident."""
        for session in sessions:
            if session.trajectory is not None and session.trajectory_seal is None:
                detail = f"session {session.session_id}'s stream is named and has no seal"
                self._incident(None, "trajectory_tampered", detail)
                return False
        return self._trajectories_hold(None, sessions)

    def _decomposition_holds(self) -> bool:
        """The held round's stream is still what its review sealed; else an incident."""
        review = self.state.design_review
        if review is None:
            self._incident(None, "trajectory_tampered", "the plan's review sealed no stream")
            return False
        held = round_stream(len(self.state.earlier_reviews) + 1)
        try:
            read_sealed(self.run_dir.joinpath(*stream_parts(held)), review.stream_seal)
        except TrajectoryTamperedError as exc:
            self._incident(None, "trajectory_tampered", f"{exc}: {exc.context}")
            return False
        return True

    def _trajectories_hold(self, subtask_id: str | None, sessions: list[SessionEnded]) -> bool:
        """Every sealed trajectory is still what it was; otherwise an incident."""
        for session in sessions:
            if session.trajectory is None or session.trajectory_seal is None:
                continue
            try:
                read_sealed(Path(session.trajectory), session.trajectory_seal)
            except TrajectoryTamperedError as exc:
                self._incident(subtask_id, "trajectory_tampered", f"{exc}: {exc.context}")
                return False
        return True

    def _to_a_person(self, subtask_id: str) -> None:
        """Send a subtask whose review blocked it or reached no verdict to a person.

        No attempt is spent. A blocked review is on the record as a review; only the routing is
        shared with a review that reached no verdict.
        """
        now = self.state.subtasks[subtask_id].attempts[-1]
        session = now.session
        if session is None:
            msg = "a review sent to a person with no completed session behind it"
            raise RunStateError(msg, subtask=subtask_id)
        if now.queued and not self._held_holds(subtask_id):
            return
        linked = self._arbitration_sessions(subtask_id) if now.queued else [session]
        if not self._trajectories_hold(subtask_id, linked):
            return
        scan: tuple[ScanHit, ...] = ()
        if source_of(self.state.subtasks[subtask_id]) in SCANNED_SOURCES and self._acts():
            found = self._scan_hits(subtask_id, where=subtask_id)
            if found is None:
                return
            scan = found
        item_id = self._next_item_id(subtask_id)
        if item_id not in {item.item_id for item in self.queue.items()}:
            self.queue.add(
                self._item_for(subtask_id, item_id=item_id, ts=self.log.events[-1].ts, scan=scan)
            )
        self._emit(Escalated(**self._env(), subtask_id=subtask_id, item_id=item_id))

    def _item_for(
        self, subtask_id: str, *, item_id: str, ts: str, scan: tuple[ScanHit, ...]
    ) -> QueueItem:
        """The item the loop lists for a subtask, with a restarted module's earlier rounds.

        Its own round's item (:meth:`_item_of_round`), and on the subtask a person's restart put
        in a module's place, every earlier round as the log holds it, labelled by its round: the
        person deciding sees the whole history the decision rests on.
        """
        item = self._item_of_round(subtask_id, item_id=item_id, ts=ts, scan=scan)
        rounds = chain(self.state, subtask_id)[:-1]
        if not rounds:
            return item
        earlier = []
        for number, sub in enumerate(rounds, start=1):
            restart = self.state.subtasks[sub.successor or ""].issued_by
            if restart is None:  # every predecessor has a successor its restart issued
                msg = "an earlier round with no restart after it"
                raise RunStateError(msg, subtask=sub.plan.subtask_id)
            earlier.append(
                EarlierRound(
                    round=number,
                    subtask_id=sub.plan.subtask_id,
                    attempts=len(sub.attempts),
                    decisions=tuple(
                        EarlierDecision(
                            item_id=t.item_id,
                            verb=t.verb,
                            note=None if t.note is None else quoted_note(t.note),
                            resolved_by=shown_person(t.resolved_by),
                        )
                        for t in self.state.taken.values()
                        if t.subtask_id == sub.plan.subtask_id
                    ),
                    trajectories=tuple(
                        a.session.trajectory
                        for a in sub.attempts
                        if a.session is not None and a.session.trajectory is not None
                    ),
                    restarted_by=shown_person(restart.by),
                    change=quoted_note(restart.note),
                )
            )
        return item.model_copy(update={"earlier_rounds": tuple(earlier)})

    def _item_of_round(
        self, subtask_id: str, *, item_id: str, ts: str, scan: tuple[ScanHit, ...]
    ) -> QueueItem:
        """:meth:`_item_built`, with the assumptions the last attempt stated, where it stated any.

        A person who approves the attempt merges every value it assumed, judged or not, so the
        item shows them, every one: an attempt that stated more than an item holds was refused
        at its change check. Every other item is as it was.
        """
        item = self._item_built(subtask_id, item_id=item_id, ts=ts, scan=scan)
        attempts = self.state.subtasks[subtask_id].attempts
        stated = tuple(line.assumption for line in attempts[-1].assumptions) if attempts else ()
        if not stated:
            return item
        if len(stated) > MAX_ITEM_ASSUMPTIONS:
            # Refused at the change check: an item never shows fewer than the attempt stated.
            msg = "an attempt stated more assumptions than one may, and was not refused"
            raise RunStateError(msg, subtask=subtask_id)
        return item.model_copy(update={"assumptions": stated})

    def _item_built(
        self, subtask_id: str, *, item_id: str, ts: str, scan: tuple[ScanHit, ...]
    ) -> QueueItem:
        """The item the loop lists for a subtask it sends to a person, from the record alone.

        The one builder: what a person is shown, and what a decision on it is held to when the
        loop takes it, are the same function of the event log, so an item listed otherwise than
        this rebuilds it is not one the loop wrote (ARCH-133). ``ts`` is the item's own time;
        ``scan`` what the scan before review found, for an item whose review never judged it.

        Raises:
            RunStateError: the subtask did not end in a way that reaches the queue, or its last
                attempt has no completed session behind it.
        """
        sub = self.state.subtasks[subtask_id]
        try:
            source = source_of(sub)
        except ValueError as exc:
            raise RunStateError(str(exc), subtask=subtask_id) from None
        attempts = sub.attempts
        now = attempts[-1]
        if source in ("review_unavailable", "review_blocked"):
            session = now.session
            if session is None or session.trajectory is None or session.attempt_commit is None:
                msg = "a review sent to a person with no completed session behind it"
                raise RunStateError(msg, subtask=subtask_id)
            blocked, unavailable = now.blocked, now.unavailable_final
            if blocked is not None:
                attempt, cause = blocked.attempt, "blocking_spec_defect"
                detail, defects = blocked.result.finding, blocked.result.spec_defects
            elif unavailable is not None:
                attempt, cause = unavailable.attempt, unavailable.cause
                detail, defects = unavailable.detail, unavailable.spec_defects
            else:  # source_of names one of the two only when the attempt carries it
                msg = "a review sent to a person that neither blocked nor reached no verdict"
                raise RunStateError(msg, subtask=subtask_id)
            return unavailable_item(
                item_id=item_id,
                run_id=self.config.run_id,
                subtask_id=subtask_id,
                attempt=attempt,
                source="review_blocked" if blocked is not None else "review_unavailable",
                cause=cause,
                detail=detail,
                spec_defects=defects,
                artefact_diff=self._merger.artefact_diff(session.attempt_commit),
                trajectory=session.trajectory,
                ts=ts,
                consequence=self._consequence(subtask_id, source, scan),
            )
        if source == "arbitration" and now.changes is not None:
            positions = {(d.position.node_id, d.position.name): d.position for d in now.disputes}
            ruled = [ln for ln in now.arbitrations if ln.level != "gate"]
            linked = self._arbitration_sessions(subtask_id)
            return arbitration_item(
                item_id=item_id,
                run_id=self.config.run_id,
                subtask_id=subtask_id,
                attempt=now.number,
                fix=now.fix,
                rulings=tuple(
                    (
                        positions[(ln.conflict.node_id, ln.conflict.quantity)],
                        ln.held,
                        self.state.writer_of(ln.held),
                        ln.level,
                        ln.standing,
                    )
                    for ln in ruled
                ),
                artefact_diff=self._merger.artefact_diff(now.changes.checked_commit),
                trajectories=tuple(s.trajectory for s in linked if s.trajectory is not None),
                ts=ts,
                budget=self.state.repair_budget,
                consequence=self._consequence(subtask_id, source, scan),
            )
        findings = tuple(a.rejected.finding for a in attempts if a.rejected is not None)
        sessions = [a.session for a in attempts if a.session is not None]
        trajectories = tuple(s.trajectory for s in sessions if s.trajectory is not None)
        commits = [s.attempt_commit for s in sessions if s.attempt_commit is not None]
        decided = now.decided
        if source == "escalation_decision" and decided is not None:
            # Sent to a person with attempts left, by the backend's answer or the confidence
            # floor: an item of its own, with the attempts made so far.
            return decided_item(
                item_id=item_id,
                run_id=self.config.run_id,
                subtask_id=subtask_id,
                decision=decided.decision,
                findings=findings,
                artefact_diff=self._merger.artefact_diff(commits[-1]),
                trajectories=trajectories,
                ts=ts,
                budget=self.state.repair_budget,
                attempt=now.number,
                consequence=self._consequence(subtask_id, "escalation_decision", scan),
                all_declared=decided.state.all_declared,
            )
        return escalation_item(
            item_id=item_id,
            run_id=self.config.run_id,
            subtask_id=subtask_id,
            findings=findings,
            artefact_diff=self._merger.artefact_diff(commits[-1]),
            trajectories=trajectories,
            ts=ts,
            budget=self.state.repair_budget,
            spent_by_person=sum(
                1 for a in attempts if a.person_rejected is not None and a.rejected is None
            ),
            consequence=self._consequence(subtask_id, "repair_budget_exhausted", scan),
            merged=sum(1 for a in attempts if a.merged is not None),
        )

    def _next_item_id(self, subtask_id: str) -> str:
        """The id of the subtask's next queue item: a new round each time it comes back."""
        return item_id_for(
            self.config.run_id, subtask_id, self.state.subtasks[subtask_id].rounds + 1
        )

    def _escalate(self, subtask_id: str) -> None:
        attempts = self.state.subtasks[subtask_id].attempts
        sessions = [a.session for a in attempts if a.session is not None]
        if not self._trajectories_hold(subtask_id, sessions):
            return  # the queue item would link a trajectory that is not what was sealed
        scan: tuple[ScanHit, ...] = ()
        if self._acts():
            # An attempt that ended at the gate or the change check was never reviewed, and its
            # work is in the commit an approve would merge: its streams are scanned as well.
            found = self._scan_hits(subtask_id, where=subtask_id)
            if found is None:
                return
            scan = found
        item_id = self._next_item_id(subtask_id)
        if item_id not in {item.item_id for item in self.queue.items()}:
            self.queue.add(
                self._item_for(subtask_id, item_id=item_id, ts=self.log.events[-1].ts, scan=scan)
            )
        self._emit(Escalated(**self._env(), subtask_id=subtask_id, item_id=item_id))


def _graph_at(lines: Sequence[Any], head: int) -> dict[str, dict[str, Any]]:
    """Each node's payload as journal revision ``head`` left it, by id."""
    return {str(ln.node_id): dict(ln.payload) for ln in lines if ln.rev <= head}


def _quantity_keys(
    graph: Mapping[str, Mapping[str, Any]], keep: Callable[[Mapping[str, Any]], bool]
) -> set[tuple[str, str]]:
    """Each ``(node, quantity)`` of ``graph`` whose quantity ``keep`` keeps."""
    return {
        (node_id, str(name))
        for node_id, payload in graph.items()
        for name, quantity in (payload.get("quantities") or {}).items()
        if isinstance(quantity, Mapping) and keep(quantity)
    }
