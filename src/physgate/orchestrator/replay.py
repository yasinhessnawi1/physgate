"""Where a run stands, derived from its event log and from nothing else.

``RunState`` follows the log line by line. It is handed to the log as its
record state, so it refuses a line that cannot come next at write time and at
replay alike: the stages of an attempt in the architecture's order (ARCH-030),
no review before a gate result that allows one, no merge without a passing
review, no attempt past the budget, nothing after a halt. A killed orchestrator
therefore resumes from exactly where its file says it was, and a file that
could not have been written by this loop does not open.

The task ledger is projected from the same state: one line per change of a
subtask's state, with the fields ARCH-012 names. The merge precondition reads
that ledger back from disk, not from memory.
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Literal, NoReturn

from pydantic import ValidationError

from physgate.contracts.pairs import ContractPair, recorded_pairs_problem
from physgate.flags import Assumptions, Reviewers, replans
from physgate.orchestrator import closing_wait, design_wait, restart_rules
from physgate.orchestrator.accounting import UNRECONCILED_LINE, unreconciled_words
from physgate.orchestrator.arbitration import (
    NOT_COUNTED,
    ClauseConflict,
    Held,
    Standing,
    Withdrawn,
    arbitrate,
    clause_conflicts,
    contract_standing,
    dispute_standing,
    same_value,
)
from physgate.orchestrator.budget import (
    BUDGET_BEFORE_RECORDED,
    OWN_LIMITS,
    after_rejection,
    attempt_limit,
)
from physgate.orchestrator.common import (
    PLANNED_ID_MAX_LENGTH,
    ROLE_PATTERN,
    SUBTASK_PATTERN,
    GateMode,
)
from physgate.orchestrator.completion import open_preconditions, sign_off_open
from physgate.orchestrator.decisions import (
    reopenable,
    require_taken,
    sign_off_reject,
    values_chosen,
)
from physgate.orchestrator.design_pairs import DesignPair, recorded_design_pairs_problem
from physgate.orchestrator.design_wait import DesignWaits, gated, held_for_good, held_subtask
from physgate.orchestrator.escalation import (
    REGISTER,
    TO_THE_QUEUE,
    BackendAnswer,
    RulesBackend,
    forced,
    route,
)
from physgate.orchestrator.escalation_state import EscalationState, escalation_state
from physgate.orchestrator.events import (
    LEVEL5_FRESH_REVIEWS,
    RESUMABLE_HALTS,
    RETRIED_CAUSE,
    AccountRecorded,
    AccountResolved,
    ArbitrationDecided,
    AssumptionStated,
    AttemptRejected,
    AttemptReturned,
    BoundValue,
    BuilderHeld,
    BuilderReleased,
    CompletionDeclared,
    ContractItemRaised,
    ContractPairsPlanned,
    ContractRuled,
    ContractTested,
    ContractValue,
    DecisionsSealed,
    DecisionTaken,
    Decomposed,
    DecompositionRetried,
    DesignPairsPlanned,
    DesignReviewRan,
    DiffChecked,
    DispatchHeld,
    DispatchReleased,
    DisputeRecorded,
    EnvironmentRecorded,
    Escalated,
    EscalationDecided,
    Event,
    FindingsRecorded,
    FindsRechecked,
    Followable,
    FollowUpEnded,
    FollowUpWhy,
    GateRan,
    GateSkipped,
    Halted,
    Incident,
    IncidentResolved,
    InfraRetryScheduled,
    InstallChecked,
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
    PartsGateRan,
    PartsRaisedAgain,
    PartsReleased,
    PartsWriteDone,
    PartsWriteIntended,
    PlanProposed,
    PlanRejected,
    ProposalsChecked,
    RaisedItem,
    RestartReplanned,
    Resumed,
    ReviewRan,
    ReviewSkipped,
    ReviewUnavailable,
    RuleApplied,
    RunStarted,
    SessionEnded,
    SessionSpawned,
    SignOffFixEnded,
    SignOffRaisedAgain,
    SignOffsRaised,
    Stage,
    StageEntered,
    StatedPart,
    SubtaskPlanned,
    SubtaskRejected,
    SubtaskRemoved,
    SubtaskReopened,
    SubtaskRestarted,
    TokensUsed,
    WorktreeRemoved,
    WriteDone,
    WriteIntended,
    read_events,
    start_unrecorded_words,
)
from physgate.orchestrator.exceptions import (
    CorruptEventLogError,
    EscalationBackendError,
    MergePreconditionError,
    QueueError,
    RunConfigError,
    RunStateError,
)
from physgate.orchestrator.follow import rederived
from physgate.orchestrator.managed import policy_limits_change
from physgate.orchestrator.parts_write import (
    PartsWrite,
    TakenPart,
    blocked_parts,
    parts_payload,
    parts_record,
    parts_writes,
    withdrawal_payload,
)
from physgate.orchestrator.plan import (
    INTEGRATION_MODULE_DIR,
    Component,
    CriterionWords,
    SystemRequirement,
)
from physgate.orchestrator.producer_wait import (
    Waits,
    dispatch_due,
    held_dispatch,
    take,
)
from physgate.orchestrator.protocols import ChosenValue, DisputeWithdrawn, QuantityRef
from physgate.orchestrator.queue import (
    DECOMPOSITION_NAME,
    PLAN,
    PartsBody,
    contract_item_id,
    item_id_for,
    parts_item_id,
    parts_sha256,
    raised_again_id,
    sign_off_item_id,
)
from physgate.orchestrator.repair import Finding, FindingSource
from physgate.orchestrator.run_config import load_run_config
from physgate.orchestrator.sign_off import RaisedSignOff, SignOffRules, known_rules
from physgate.orchestrator.wait_cycle import never_ran
from physgate.oslayer.probe import Present
from physgate.reviewers.scan import judged_attempts
from physgate.roles import owners_of as _cross_owners
from physgate.state.store import payload_digest
from physgate.state.task_ledger import Outcome, TaskLedger, TaskLine, read_ledger


@dataclass
class AttemptState:
    """One implementation attempt of one subtask."""

    number: int
    cursor: Stage | None = None
    session: SessionEnded | None = None
    #: Every session this attempt ran, in order, as each ended. Never forgotten by a
    #: restart: an infrastructure retry's earlier sessions are part of the attempt.
    ended: list[SessionEnded] = field(default_factory=list)
    retries_done: int = 0
    changes: ProposalsChecked | None = None
    #: What the attempt declared complete, for integration's subtask: read after its change check.
    declaration: CompletionDeclared | None = None
    #: The disputes the attempt holds, in the order recorded: read after its change check.
    disputes: list[DisputeRecorded] = field(default_factory=list)
    #: The assumptions the attempt states, in the order recorded: read after its change check,
    #: in a run that admits them.
    assumptions: list[AssumptionStated] = field(default_factory=list)
    gate: GateRan | GateSkipped | None = None
    #: Each dispute's ruling, in the disputes' order: written after the gate line.
    arbitrations: list[ArbitrationDecided] = field(default_factory=list)
    #: The journal head each ruling was made at, in the same order.
    ruled_at: list[int] = field(default_factory=list)
    review: ReviewRan | None = None
    #: The review stage's line under ``reviewers: off``: no reviewer ran, and none was asked.
    skipped: ReviewSkipped | None = None
    #: A review that was not a verdict: retried for infrastructure (at once, then along the run's
    #: ladder, then the run halts), otherwise final.
    unavailable: list[ReviewUnavailable] = field(default_factory=list)
    #: At level 5, how many times the attempt's review was run again fresh. Kept across a
    #: resume, as the ladder is the attempt's: a kill between tries never resets it.
    fresh_reviews: int = 0
    rejected: AttemptRejected | None = None
    merged: Merged | None = None
    diff: DiffChecked | None = None
    #: Nodes this attempt wrote into the canonical store, by revision. Kept across
    #: a resume: they are in the store, and a resumed apply must not write them twice.
    applied: dict[str, int] = field(default_factory=dict)
    pending: WriteIntended | None = None
    #: Whether the attempt's end goes to the approval queue: the recorded decision's
    #: route, or on a log written before the escalation interface, the route the rules
    #: give. ``None`` until the attempt has ended without a merge and been decided.
    routed: bool | None = None
    decided: EscalationDecided | None = None
    #: Whether this attempt is the one fix a person ordered after a blocked review (ARCH-133).
    fix: bool = False
    #: A person's approve that is merging this attempt.
    approved: DecisionTaken | None = None
    #: A person's reject that spent this attempt: the next attempt, the fix, or the end follows.
    person_rejected: DecisionTaken | None = None
    #: Integration's issued state, recorded in this window before its session was spawned.
    issued: IntegrationStateIssued | None = None
    #: A person's choice of the domain's value that resized this attempt; never forgotten by a
    #: restart.
    resized: DecisionTaken | None = None

    def restart(self, cursor: Stage | None) -> None:
        """Forget everything the attempt did after ``cursor``."""
        order: list[Stage | None] = [None, "resolve", "spawn", "verify_reading", "implement"]
        if order.index(cursor) < order.index("spawn"):
            self.session = None
            self.issued = None
        self.changes = self.gate = self.review = self.skipped = None
        self.declaration = None
        self.disputes = []
        self.assumptions = []
        self.arbitrations = []
        self.ruled_at = []
        self.unavailable = []
        self.cursor = cursor

    @property
    def blocked(self) -> ReviewRan | None:
        """The review that blocked the attempt, if one did: a person decides, no attempt spent."""
        review = self.review
        return review if review is not None and review.result.verdict == "blocked" else None

    @property
    def queued(self) -> bool:
        """Every dispute ruled, one of them for a person: the attempt ends there (level 3)."""
        ruled = len(self.arbitrations) == len(self.disputes)
        return ruled and any(line.level == "queue" for line in self.arbitrations)

    @property
    def unavailable_final(self) -> ReviewUnavailable | None:
        """The review outcome that sends the attempt to a person, if there is one."""
        last = self.unavailable[-1] if self.unavailable else None
        return last if last is not None and not last.retry and not last.fresh else None


@dataclass
class SubtaskState:
    """One planned subtask and every attempt made at it."""

    plan: SubtaskPlanned
    status: Literal[
        "planned", "removed", "active", "waiting", "done", "escalated", "rejected", "superseded"
    ] = "planned"
    attempts: list[AttemptState] = field(default_factory=list)
    #: The attempt number a ``resolve`` may start or restart now, if any.
    next_resolve: int | None = 1
    #: The approval-queue item an escalated subtask waits on.
    queue_item: str | None = None
    #: How many times the subtask has gone to the queue: its next item's round is one more.
    rounds: int = 0
    #: Whether the next attempt is the fix a person ordered.
    fix_next: bool = False
    #: Every review line of the subtask, in order, never forgotten: the history the
    #: reward-hacking indicator rule reads, which a resumed attempt's restart must not reset.
    reviews: list[ReviewRan] = field(default_factory=list)
    #: Why the subtask is ending without a merge, until its ``subtask_rejected`` line is written.
    ending: Literal["person", "fix_not_accepted"] | None = None
    #: The domain's values a person chose on the subtask's items, for sizing's closing pass to
    #: write: what the attempt's rulings are held to when it returns.
    chosen: list[ChosenValue] = field(default_factory=list)
    #: How often a person's choice on a failed contract, or a follow-up, reopened the merged
    #: subtask, and the last decision's reopen: its worktree and branch are named by the count.
    reopens: int = 0
    reopened: SubtaskReopened | None = None
    #: The follow-up sizing's closing pass owed the subtask, once taken.
    followed_up: SubtaskReopened | None = None
    #: The one fix a person's reject of the module's sign-off item reopened it for, once taken:
    #: once per module per run (ARCH-130).
    sign_off_fixed: SubtaskReopened | None = None
    #: Where a person restarted the module (``subtask_restarted``): the subtask this one replaced
    #: and the line that issued it, or the one that replaced it, its status before it was, and the
    #: review lines of every predecessor, which the reward-hacking indicator rule still reads.
    predecessor: str | None = None
    issued_by: SubtaskRestarted | None = None
    successor: str | None = None
    ended_as: str | None = None
    earlier_reviews: tuple[ReviewRan, ...] = ()
    #: Every predecessor's id, oldest first: a predecessor's round is its place here, plus one.
    earlier_rounds: tuple[str, ...] = ()

    def round_of(self, subtask_id: str) -> int | None:
        """The module's round ``subtask_id`` was, if it is a predecessor of this subtask."""
        if subtask_id in self.earlier_rounds:
            return self.earlier_rounds.index(subtask_id) + 1
        return None

    def judged(self) -> set[int]:
        """The attempts whose streams a review judged: its own, and the earlier ones it was given.

        An attempt refused before review, or left without a verdict, is in it only once a later
        review was given its scan hits and answered every one (ARCH-133). A review line that
        names none judged its own attempt alone, as every line written before did.
        """
        return {r.attempt for r in self.reviews} | {
            n for r in self.reviews for n in r.judged_earlier
        }


@dataclass(frozen=True)
class Step:
    """What the loop does next."""

    kind: Literal[
        "attempt",
        "infra_failed",
        "limit_reached",
        "decide",
        "escalate",
        "end_subtask",
        "integrate",
        "complete",
        "contract",
        "halt",
        "halted",
        "escalated",
        "wait",
        "parts",
        "return",
        "reopen",
        "follow_up_ended",
        "sign_off_fix_ended",
        "hold",
        "release",
        "sign_off",
        "unrun",
        "restart_owed",
        "done",
    ]
    subtask_id: str | None = None
    attempt: int | None = None
    point: Literal["resolve", "verify_reading", "merge", "diff"] | None = None


def at_a_boundary(step: Step) -> bool:
    """Where a person's decision may be taken: no attempt in progress, none half judged.

    Between subtasks, at the integration call, or at the end of the run (ARCH-133). The loop
    takes decisions only where this holds, and the replay refuses one taken anywhere else. A hold
    or release line stands where its subtask's dispatch would: a boundary as that is. A run that
    ends owing sizing's first pass its restart ends between subtasks, where a restart is taken.
    """
    if step.kind in (
        "integrate",
        "done",
        "unrun",
        "escalated",
        "wait",
        "hold",
        "release",
        "restart_owed",
    ):
        return True
    return step.kind == "attempt" and step.point == "resolve"


def following_up(sub: SubtaskState, attempt: int | None = None) -> bool:
    """Whether ``attempt`` (by default the subtask's last) is the follow-up the record owes it."""
    number = attempt if attempt is not None else sub.attempts[-1].number if sub.attempts else 0
    return sub.followed_up is not None and sub.followed_up.attempt == number


def sign_off_fixing(sub: SubtaskState, attempt: int | None = None) -> bool:
    """Whether ``attempt`` (by default the subtask's last) is a rejected sign-off's one fix."""
    number = attempt if attempt is not None else sub.attempts[-1].number if sub.attempts else 0
    return sub.sign_off_fixed is not None and sub.sign_off_fixed.attempt == number


def _verdict(gate: GateRan | GateSkipped | None) -> Outcome | None:
    """A gate line's result as the ledger records it."""
    if gate is None:
        return None
    return gate.result.verdict if isinstance(gate, GateRan) else "skipped"


def why_not_merged(now: AttemptState) -> FollowUpWhy:
    """What ended an attempt that ended without a merge."""
    if now.rejected is not None:
        return "rejected"
    if now.blocked is not None:
        return "blocked"
    return "no_verdict" if now.unavailable_final is not None else "for_a_person"


def _review_outcome(attempt: AttemptState) -> Outcome | None:
    """What the ledger records for an attempt's review: its verdict, ``skipped``, or nothing."""
    if attempt.review is not None:
        return attempt.review.result.verdict
    return "skipped" if attempt.skipped is not None else None


def _refuse(message: str) -> NoReturn:
    raise ValueError(message)


def _item_id(run_id: str, subtask_id: str, round_: int) -> str:
    try:
        return item_id_for(run_id, subtask_id, round_)
    except QueueError as exc:
        _refuse(str(exc))


class RunState:
    """A run's position, rebuilt by following its event log."""

    def __init__(self) -> None:
        """An empty run: nothing started."""
        self.gate_mode: GateMode | None = None
        #: Who reviews the role work, as the run's first line says: the paired specialists on a
        #: log that names no other value, as every run before the switch was.
        self.reviewers: Reviewers = "paired"
        #: Whether the run's work may state an assumption: ``off`` for a run whose first line
        #: names none, as every run before the switch existed.
        self.assumptions: Assumptions = "off"
        #: The escalation backend the run's first line names; ``None`` on a log written
        #: before the escalation interface existed.
        self.escalation_backend: str | None = None
        #: The repair budget the run ran under, as its first line says: three on a log that names
        #: none, as every run before the line named it ran under (ARCH-030).
        self.repair_budget = BUDGET_BEFORE_RECORDED
        #: Whether the run acts on a person's decisions, as its first line says.
        self.acts = False
        #: Whether the run reviews its plan, as its first line says; the plan's digest the
        #: decomposition's line gives, and the review's line once it is on the record.
        self.reviews_plan = False
        self.plan_sha256: str | None = None
        self.design_review: DesignReviewRan | None = None
        #: The review lines of the rounds re-planned before the plan the run starts from, in order,
        #: and how many the run's first line allows.
        self.earlier_reviews: list[DesignReviewRan] = []
        self.replans = 0
        #: Whom the tokens since the last review line, but the calls', are attributed to.
        self.review_tokens: set[str] = set()
        #: Each round's proposal, in order, and whom the call tokens since the last are attributed
        #: to: a round's call is its own session's, tied to its round by its proposal.
        self.proposals: list[PlanProposed] = []
        self.call_tokens: set[str] = set()
        #: Whether the review holds the plan it did not pass (``on``), and the rejection line a
        #: person's reject of the plan's item led to.
        self.holds_plan = False
        self.plan_rejected: PlanRejected | None = None
        #: Whether the run asks which parts a person has, as its first line says; the components
        #: the decomposition's line lists, and the id of the item each one is decided on.
        self.asks_parts = False
        self.components: tuple[Component, ...] | None = None
        self.parts_ids: tuple[str, ...] = ()
        #: The write the parts decisions owe that is intended and not done, each node's write
        #: as it landed in the order they were intended, and the line that released the run.
        self.parts_pending: PartsWriteIntended | None = None
        self.parts_landed: list[tuple[str, str, int]] = []
        self.parts_places: list[tuple[int, bool]] = []
        self._parts_place = (0, False)
        self.parts_released: PartsReleased | None = None
        #: The journal's head before the first parts write (what every round of the release is
        #: judged from), the release's gate line of this round, each part raised again with why
        #: and when, each declared node's names and the component it holds values of, and the
        #: payload of the intended write.
        self.parts_base: int | None = None
        self.parts_gate: PartsGateRan | None = None
        self.parts_again: dict[str, tuple[str, str]] = {}
        self.parts_declared: dict[str, frozenset[str]] = {}
        self.parts_holder: dict[str, str] = {}
        self._parts_payload: dict[str, Any] | None = None
        self.order: list[str] = []
        self.subtasks: dict[str, SubtaskState] = {}
        self.halted: Halted | None = None
        #: The last halt on the record, kept when a resume takes the run up again.
        self.last_halt: Halted | None = None
        self.incident: Incident | None = None
        #: A findings line whose halt is not yet written, and how many of its incidents are.
        self.findings: FindingsRecorded | None = None
        self.findings_written = 0
        self.ledger: list[TaskLine] = []
        #: The newest canonical journal revision the orchestrator accounts for: the
        #: decomposition's head, then each recorded write. Anything after it that no
        #: pending intent names is a foreign write.
        self.journal_head = 0
        #: The last fingerprint of the journal on the record, with its revision: the
        #: decomposition's, then each landed write's. Kept past a later write that records none:
        #: that line is no proof of the journal.
        self.journal_print: tuple[int, str] | None = None
        #: The decomposition's journal head, and each node's latest recorded write: what a ruling's
        #: held revision is held to; and each recorded write by the revision it put.
        self.base_revision = 0
        self.written: dict[str, WriteDone] = {}
        self.by_revision: dict[int, WriteDone] = {}
        #: Subtasks whose worktree removal was tried, whatever came of it: a refused
        #: removal is left, not retried or forced.
        self.worktrees_handled: set[str] = set()
        #: The integration call's line, once every planned subtask but integration's own is
        #: resolved, and the escalation a blocking failure there led to.
        self.integration: IntegrationGateRan | IntegrationGateSkipped | None = None
        self.integration_escalated: IntegrationEscalated | None = None
        #: The holds on dispatches while a subtask read from waits on a person.
        self.producer_waits = Waits()
        #: Whether the run started under the closing pass's wait: its first line says so.
        self.closing_wait = False
        #: The builders held while the module whose design each implements has not merged.
        self.design_waits = DesignWaits()
        #: Integration's subtask, if the plan has one: the one subtask whose planning line marks
        #: it as the completion owner's, read from that line and never from the role register or
        #: a role's name. It reads the system-scope result, so it runs after the integration
        #: call, and its lines are the only lines about a subtask that may follow that call.
        self.completion_subtask: str | None = None
        #: Every person's decision the run took, by item, and the held ones since confirmed.
        self.taken: dict[str, DecisionTaken] = {}
        self.confirmed: set[str] = set()
        #: The line each held decision was confirmed on, by item.
        self.confirmed_at: dict[str, int] = {}
        #: Each interface node's consumers, as the decomposition's line records them; ``None`` in
        #: a run whose plan names none, which then records no contract pairs.
        self.consumers: dict[str, tuple[str, ...]] | None = None
        self.interfaces: tuple[str, ...] = ()
        #: The module pairs whose contract the run tests, once their line is on the record.
        self.contract_pairs: tuple[ContractPair, ...] | None = None
        #: The modules that build what another designs, once their line is on the record;
        #: ``None`` in a run whose plan has none, or recorded before they were read.
        self.design_pairs: tuple[DesignPair, ...] | None = None
        #: The builders the plan lists before the designers they may build, as it was accepted.
        self.design_misordered: tuple[DesignPair, ...] = ()
        #: The modules recorded complete, by the subtask that planned each. Merged is not
        #: complete: a module's subtask is ``done`` once it merged, whether or not it is here.
        self.completed: dict[str, ModuleCompleted] = {}
        #: Every contract result on the record, in order.
        self.contracts: list[ContractTested] = []
        #: The run branch's head as the log records it: the decomposition's commit, then each merge.
        self.run_head: str | None = None
        #: Where each module directory's last merge with a clean diff is on the record, by line, and
        #: the subtask whose merge it was.
        self.merged_at: dict[str, int] = {}
        self.merged_by: dict[str, str] = {}
        #: Each failed contract result's rulings, in order, by the result's line; and the result
        #: each contract item was raised for, by item id.
        self.contract_rulings: dict[int, list[ContractRuled]] = {}
        self.contract_items: dict[str, ContractTested] = {}
        #: Each contract item a reopen superseded, by id: the item whose decision reopened it; and
        #: each sign-off item a later one about its module superseded undecided, by that one's id.
        self.superseded: dict[str, str] = {}
        #: The system requirements the plan allocates to integration, and the brief's own words for
        #: each one given by number, as the decomposition's line records them.
        self.system_requirements: tuple[SystemRequirement, ...] | None = None
        self.brief_words: tuple[CriterionWords, ...] = ()
        #: A taken decision that reopens a merged subtask, until its reopen line is written.
        self.pending_reopen: DecisionTaken | None = None
        #: The lines a session's window in the decisions file is read from, in order: what tells
        #: a decision written while a session ran without the OS layer (``queue.held_windows_of``).
        self.windows: list[Event] = []
        #: The module directories a subtask of has entered ``spawn``: once one other than the
        #: opening pass's own has, no interface follows.
        self.spawned_dirs: set[str] = set()
        #: Every interface node the decomposition wrote, as its line names them, whether or not
        #: the plan names their consumers.
        self.interface_nodes: tuple[str, ...] = ()
        #: The interfaces that may follow, and the role whose opening pass they follow, as the
        #: decomposition recorded them; ``None`` where it recorded none, and then none follows.
        self.followable: Followable | None = None
        #: The policy limits every session is held to: the decomposition call's, then each
        #: resolution's new ones, and moved by nothing else.
        self.policy_baseline: str | None = None
        self._baseline_taken = False
        #: The rounds' first calls whose output was refused and that were made again, in turn.
        self.retried_calls: list[PlanProposed] = []
        #: Whether the run's one decomposition line has been taken.
        self._decomposed = False
        #: A run that does not review its plan: its one call's refused first try, if it had one.
        self.decomposition_retried: DecompositionRetried | None = None
        #: The incidents since the run last resumed: those of the halt a person resolves.
        self.open_incidents: list[Incident] = []
        #: A person's resolution of the halt that stands, if one is recorded since it.
        self.resolved: IncidentResolved | None = None
        #: The reviews an incident names for a change of policy limits, by the digest received: a
        #: review's files lie outside the run directory, so a later change is compared by these.
        self.reviews_limits: dict[str, str] = {}
        #: Whether the last layer line says the OS layer is present, and the sessions spawned
        #: while it did: only one of those is released where its start was not recorded.
        self.layered = False
        self.spawned_layered: set[str] = set()
        #: The rule's resolution of a session's change, before the session's end line.
        self.ruled: IncidentResolved | None = None
        #: A person's resolution of the halt on an unreconciled account, if one is recorded since.
        self.account_resolved: AccountResolved | None = None
        #: Every rule of level 5 the run applied, in order.
        self.rules_applied: list[RuleApplied] = []
        #: Every reading of the run's find records, in order (level 5).
        self.finds_rechecked: list[FindsRechecked] = []
        #: ``level5`` where the first line names it: every point a person decides is a rule.
        self.autonomy: Literal["level4", "level5"] = "level4"
        #: The line before the one being taken: a resolution of an account follows its own line.
        self.last_line: Event | None = None
        #: The version of the sign-off rule table the run's first line names; ``None`` on a run
        #: started before the table existed, which owes no sign-off.
        self.sign_off_rules: SignOffRules | None = None
        #: Every sign-off item on the record, by id, in the order raised.
        self.sign_offs: dict[str, RaisedSignOff] = {}
        #: The sign-off items whose approve acts, in the order each came to act: taken acting, or
        #: held and since confirmed.
        self.signed: list[str] = []
        #: The clean merge whose sign-off line is owed next, by subtask and attempt, in a run whose
        #: first line names the rule table, where the log alone says it owes one; the clean merge
        #: whose diff is the last line, after which a sign-off line may come where the graph says
        #: one is owed; and each sign-off item's line and its place in it.
        self.sign_off_due: tuple[str, int] | None = None
        self.sign_off_after: tuple[str, int] | None = None
        #: The clean merge whose sign-off lines may still follow: its line, and any raised again.
        self.sign_off_tail: tuple[str, int] | None = None
        self.sign_off_lines: dict[str, tuple[SignOffsRaised | SignOffRaisedAgain, RaisedItem]] = {}
        #: The integration step's line that no follow-up is owed, where it wrote one.
        self.no_follow_up: NoFollowUpOwed | None = None
        #: Restarts a person may take of one module, as the run's first line allows: none on a line
        #: that names none. The follow-up record counts only lines after the last restart, which
        #: superseded the closing pass they followed.
        self.restarts = 0
        self.follow_up_scope = -1
        #: Whether the first line names the sizing hold: a rejected first sizing pass holds every
        #: later dispatch while nothing after it has run, and the run ends owing its restart.
        self.sizing_hold = False
        #: Whether a role session that met its own limit spent its attempt, as the first line says.
        self.limit_spends = False
        #: Each re-plan a person's restart made, by its line's sequence number; the token lines
        #: just before the line now read, by attribution, in order; and how many token lines each
        #: decomposition session has, so a re-plan's session is one that spent just before it.
        self.restart_replans: dict[int, RestartReplanned] = {}
        self.tokens_before: list[str] = []
        #: The run's plan sizes as a multiple of the code's, as its first line names it: one where
        #: it names none. A reader holds the plan to it, never to its own process's setting.
        self.plan_scale = 1
        #: The session ends, by line, that a recorded log explains straight after them
        #: (:func:`_explained_ends`). A writer names none, so it writes no such end.
        self.ends_explained: frozenset[int] = frozenset()
        self.call_lines: dict[str, int] = {}

    # -- following the log -------------------------------------------------------

    def check(self, event: Event) -> None:
        """Raise ``ValueError`` unless ``event`` may be the next line."""
        copy.deepcopy(self).record(event)

    def record(self, event: Event) -> None:
        """Take ``event`` as the next line, or raise ``ValueError`` if it cannot be.

        Once the integration call is on the record the plan is closed: no line about
        a subtask may follow, except a worktree removal, a person's decision, or a module's
        completion, which follows integration's accepted attempt (:meth:`_complete`). The rule is
        applied after the line's own rules, so a line that breaks one of those is refused for
        it. A decision that acts on a design the call skipped as incomplete reopens it, and so
        does one under ``off`` while a subtask but integration's has not merged.

        One subtask is exempt: integration's own, marked on its planning line, whose lines
        follow the call wherever the call lets it run (:meth:`integration_may_run`). Every other
        subtask's line is refused as before, whatever its role is named.
        """
        subtask_id = getattr(event, "subtask_id", None)
        closed = (
            self.integration is not None
            and subtask_id is not None
            and not isinstance(
                event,
                WorktreeRemoved
                | DecisionTaken
                | RuleApplied
                | ModuleCompleted
                | SubtaskRestarted
                | RestartReplanned,
            )
            and not (subtask_id == self.completion_subtask and self.integration_may_run())
        )
        if (
            isinstance(event, SessionSpawned | SessionEnded | LeftoverRead)
            and event.session_id == DECOMPOSITION_NAME
        ):
            # The route that serves a session's stream by its id serves the decomposition's under
            # this name: no session is ever named so, by the record's rule, not a harness's habit.
            _refuse(f"no session is named {DECOMPOSITION_NAME}, the decomposition stream's name")
        self._record(event)
        self.last_line = event
        if isinstance(event, TokensUsed):
            self.tokens_before.append(event.attribution)
            if event.attribution.startswith("decomposition:"):
                self.call_lines[event.attribution] = self.call_lines.get(event.attribution, 0) + 1
        else:
            self.tokens_before = []
        if closed:
            _refuse("nothing about a subtask follows the integration call")
        if isinstance(event, OsLayerChecked | LeftoverRead | SessionEnded) or (
            isinstance(event, StageEntered) and event.decisions_bytes is not None
        ):
            self.windows.append(event)

    def _record(self, event: Event) -> None:
        if isinstance(event, OsLayerChecked):
            self.layered = isinstance(event.state, Present)
        elif isinstance(event, SessionSpawned) and self.layered:
            self.spawned_layered.add(event.session_id)
        if isinstance(event, RunStarted):
            self.gate_mode = event.gate_mode
            self.reviewers = event.reviewers or "paired"
            self.assumptions = event.assumptions or "off"
            self.escalation_backend = event.escalation_backend
            self.repair_budget = event.budget
            self.plan_scale = event.plan_scale or 1
            self.restarts = event.restarts or 0
            self.sizing_hold = event.sizing_restart == "hold"
            self.limit_spends = event.session_limit_end == "attempt"
            self.autonomy = "level5" if event.autonomy == "level5" else "level4"
            if self.sizing_hold and not self.restarts:
                _refuse("a run under the sizing hold allows restarts: its first line names them")
            self.acts = event.queue_decisions == "act"
            self.producer_waits.strict = event.producer_wait == "hold"
            self.closing_wait = event.closing_wait == "hold"
            self.producer_waits.cycle = event.wait_cycle in ("release", "release_2")
            self.producer_waits.narrow = event.wait_cycle == "release_2"
            self.reviews_plan = event.design_review is not None
            self.holds_plan = self.reviews_plan and event.design_review != "observe"
            self.replans = replans(event.design_review or "off")
            self.asks_parts = event.parts_on_hand == "on"
            if self.asks_parts and not self.acts:
                _refuse("a run that asks which parts a person has acts on decisions")
            if event.sign_offs is not None:
                rules = known_rules(event.sign_offs)
                if rules is None:
                    _refuse(
                        "the run's first line names a version of the sign-off rule table this "
                        "code does not hold"
                    )
                self.sign_off_rules = rules
            return
        if isinstance(event, IncidentResolved):
            self._incident_resolved(event)
            return
        if isinstance(event, AccountResolved):
            self._account_resolved(event)
            return
        if isinstance(event, RuleApplied):
            if self.autonomy != "level5":
                _refuse("a rule of level 5 is applied only in a run whose first line names it")
            self.rules_applied.append(event)
            return
        if isinstance(event, FindsRechecked):
            if self.autonomy != "level5":
                _refuse("find records are read again only in a run at level 5")
            self.finds_rechecked.append(event)
            return
        if isinstance(event, Halted):
            listed = self.findings
            if listed is not None:
                where = f" in {listed.subtask_id}" if listed.subtask_id else ""
                if (
                    self.findings_written != len(listed.findings)
                    or event.reason != "incident"
                    or event.detail != f"{listed.halt}{where}"
                ):
                    _refuse(
                        "a findings line's halt follows every finding it names, under its cause"
                    )
                self.findings = None
            if event.reason == "decomposition_failed" and self.reviews_plan:
                self._proposals_end(None)
            self.halted = self.last_halt = event
            return
        if isinstance(event, TokensUsed) and self.reviews_plan and self.design_review is None:
            if self.plan_sha256 is None and event.attribution.startswith("decomposition:"):
                self.call_tokens.add(event.attribution)  # a round's call's: its proposal follows
            else:  # a round's review's spending: before the plan, only the calls' are not
                if event.attribution.startswith("reviewer:") and len(self.proposals) == len(
                    self.earlier_reviews
                ):
                    _refuse("a round's review spends after its own proposal, never before it")
                self.review_tokens.add(event.attribution)
        if isinstance(
            event,
            LeftoverStopped
            | LeftoverRead
            | TokensUsed
            | AccountRecorded
            | InstallChecked
            | SessionSpawned
            | OsLayerChecked
            | DecisionsSealed,
        ):
            return  # recorded at any time, a halted run's resume included
        if isinstance(event, WorktreeRemoved):
            if event.subtask_id not in self.subtasks or event.subtask_id in self.worktrees_handled:
                _refuse("a worktree removal for no subtask, or for one already handled")
            sub = self.subtasks[event.subtask_id]
            status = sub.ended_as if sub.status == "superseded" else sub.status
            allowed = {
                "done": status == "done",
                "queue_resolved": status in ("escalated", "rejected"),
            }
            self._expect(allowed[event.reason], "a worktree removal")
            self.worktrees_handled.add(event.subtask_id)
            return
        if isinstance(event, FindingsRecorded):
            if self.findings is not None or self.owed_halt() is not None:
                _refuse("a findings line comes before its incidents, with no halt owed before it")
            held = self.subtasks.get(event.subtask_id or "")
            now = held.attempts[-1] if held is not None and held.attempts else None
            if event.subtask_id is not None and (
                now is None or now.cursor != "spawn" or now.session is not None
            ):
                _refuse("a session end's findings line comes before the session's end line")
            self.findings, self.findings_written = event, 0
            return
        listed, n = self.findings, self.findings_written
        # A session end's findings line is followed by the session's own end line, then the rest.
        if listed is not None and not (
            isinstance(event, SessionEnded) and n == 0 and event.subtask_id == listed.subtask_id
        ):
            if not isinstance(event, Incident) or n == len(listed.findings):
                _refuse("nothing comes between a findings line and its incidents and halt")
            found = listed.findings[n]
            if (event.subtask_id, event.cause, event.detail) != (
                listed.subtask_id,
                found.cause,
                found.detail,
            ):
                _refuse("an incident after a findings line is the next finding it names")
            self.findings_written += 1
        if isinstance(event, Incident):
            if event.cause == "waits_on_nothing" and not self.producer_waits.narrow:
                # Only a run that began under ``release_2`` (which only a run that acts is marked
                # with) writes it; no earlier run did.
                _refuse(
                    "a wait with nothing to decide is an incident of a run under release_2 only"
                )
            self.open_incidents.append(event)
            seen = event.limits
            if seen is not None and seen.kind == "review" and seen.new_sha256 is not None:
                self.reviews_limits[seen.new_sha256] = seen.session_id
        if isinstance(event, Incident) and event.subtask_id is None:
            opening = self.reviews_plan and self.design_review is None
            if opening and event.cause == "held_out_read" and len(self.review_tokens) != 1:
                _refuse("an exposure in a plan's review follows that one review session's tokens")
            self.incident = event
            return
        if self.halted is not None and not isinstance(event, Resumed | Incident):
            _refuse("the run is halted; only a resume, or an incident found at one, may follow")
        if isinstance(event, SubtaskReopened):
            if event.attempt > attempt_limit(self.repair_budget):
                _refuse("a reopen past the last attempt number the run's repair budget allows")
            self._reopen(event)
            return
        if self.pending_reopen is not None and not isinstance(event, Resumed | Incident):
            _refuse("nothing comes between a decision that reopens a subtask and its reopen")
        if isinstance(event, SignOffsRaised):
            self._signed_off(event)
            return
        if self.sign_off_due is not None and not isinstance(event, Resumed | Incident):
            _refuse("nothing comes between a clean merge and the line of the sign-offs it raised")
        if isinstance(event, SignOffRaisedAgain):
            self._raised_again(event)
            return
        if isinstance(event, Resumed) and self._resumes_a_sign_off_line(event):
            return
        self.sign_off_after = self.sign_off_tail = None
        if isinstance(event, ContractRuled):
            self._ruled(event)
            return
        if isinstance(event, ContractItemRaised):
            self._raised(event)
            return
        if (self.owed_ruling() is not None or self.owed_item() is not None) and not isinstance(
            event, Resumed | Incident
        ):
            _refuse("nothing follows a failed contract result but its rulings and its item")
        if isinstance(event, SubtaskRestarted):
            self._restart(event)
            return
        if isinstance(event, RestartReplanned):
            self._replanned(event)
            return
        if isinstance(event, SubtaskPlanned):
            if self.contract_pairs is not None or self.design_pairs is not None:
                _refuse("nothing is planned after the run's contract pairs or its design pairs")
            self._plan(event)
            return
        if isinstance(event, PlanProposed):
            self._proposed(event)
            return
        if isinstance(event, DecompositionRetried):
            self._retried(event)
            return
        if isinstance(event, Decomposed):
            # One line per run: a call its schema refused and that was made again is recorded
            # by its own lines (the retry line, or its round's second proposal), never by this.
            if self._decomposed:
                _refuse("a run is decomposed once")
            self._decomposed = True
            if not self._baseline_taken:
                self.policy_baseline, self._baseline_taken = event.policy_limits_sha256, True
            if self.reviews_plan:
                self._proposals_end(event)
            self.journal_head = self.base_revision = event.head_revision
            self._fingerprinted(event.head_revision, event.journal_sha256)
            self.run_head = event.spec_commit
            self.interface_nodes = event.interface_nodes
            self.followable = event.followable
            if event.interface_consumers is not None:
                self.consumers = {e.interface: e.consumers for e in event.interface_consumers}
                self.interfaces = event.interface_nodes
            self.system_requirements = event.system_requirements
            self.brief_words = event.brief_words or ()
            self.plan_sha256 = event.plan_sha256
            if (event.components is not None) != self.asks_parts:
                _refuse(
                    "the decomposition's line lists the plan's components exactly when the run "
                    "asks which parts a person has"
                )
            self.components = event.components
            rounds = len(self.earlier_reviews) + 1
            self.parts_ids = tuple(
                parts_item_id(event.run_id, number, rounds)
                for number, _ in enumerate(event.components or (), start=1)
            )
            return
        if isinstance(event, ContractPairsPlanned):
            if self.design_pairs is not None:
                _refuse("the run's contract pairs come before its design pairs")
            self._pairs(event)
            return
        if isinstance(event, DesignPairsPlanned):
            self._design_pairs(event)
            return
        if isinstance(event, DesignReviewRan):
            self._plan_reviewed(event)
            return
        dispatch = isinstance(
            event, StageEntered | IntegrationGateRan | IntegrationGateSkipped | IntegrationEscalated
        )
        if dispatch and self.reviews_plan and self.design_review is None:
            _refuse("nothing is dispatched in a run that reviews its plan before its review")
        if isinstance(event, PlanRejected):
            decided = self.plan_decision()
            if (
                decided is None
                or decided.effect != "end_run"
                or self.plan_rejected is not None
                or event.item_id != decided.item_id
            ):
                _refuse("a plan is rejected once, after a person's reject of the plan's item")
            self.plan_rejected = event
            return
        if isinstance(
            event,
            PartsWriteIntended | PartsWriteDone | PartsReleased | PartsGateRan | PartsRaisedAgain,
        ):
            self._parts_line(event)
            return
        if dispatch and self.plan_hold() is not None:
            _refuse("nothing is dispatched while the plan's review holds the run")
        if dispatch and self.parts_hold() is not None:
            _refuse("nothing is dispatched while a part is undecided")
        if dispatch and self.parts_owed():
            _refuse("nothing is dispatched before the parts are released")
        if dispatch and self.plan_ends() and not isinstance(event, IntegrationGateSkipped):
            _refuse("nothing is dispatched in a run whose plan a person rejected")
        if isinstance(event, ContractTested):
            self._tested(event)
            return
        if dispatch and self.consumers is not None and self.contract_pairs is None:
            _refuse("nothing is dispatched before the run's contract pairs are recorded")
        if (
            isinstance(
                event,
                StageEntered
                | IntegrationGateRan
                | IntegrationGateSkipped
                | IntegrationEscalated
                | CompletionDeclared
                | ModuleCompleted,
            )
            and self.owed_contract() is not None
        ):
            _refuse("nothing is dispatched or completed while a pair's contract result is owed")
        if isinstance(event, TokensUsed | EnvironmentRecorded):
            return  # attributed or recorded, never a transition
        if isinstance(event, NoFollowUpOwed):
            self._no_follow_up(event)
            return
        if isinstance(event, IntegrationGateRan | IntegrationGateSkipped | IntegrationEscalated):
            self._integrate(event)
            return
        if isinstance(event, DecisionTaken):
            self._take(event)
            return
        if isinstance(event, BuilderHeld | BuilderReleased):
            why = design_wait.take(self, event)
            if why is not None:
                _refuse(why)
            return
        if isinstance(event, DispatchHeld | DispatchReleased):
            why = take(self, event)
            if why is not None:
                _refuse(why)
            return
        if isinstance(event, ModuleCompleted):
            self._complete(event)
            return
        if event.subtask_id is None:
            return  # an incident with no subtask, taken above; for the type checker
        sub = self.subtasks[event.subtask_id]
        if isinstance(event, SubtaskRemoved):
            if sub.status != "planned":
                _refuse("only a subtask not yet dispatched can be removed from the plan")
            sub.status = "removed"
            return
        if isinstance(event, StageEntered) and event.stage == "resolve":
            self._resolve(sub, event.attempt)
            return
        if isinstance(event, AttemptReturned) or (
            isinstance(event, SubtaskRejected)
            and (sub.status == "waiting" or event.by == "closing_pass")
        ):
            self._back(sub, event)
            return
        if sub.status != "active" or not sub.attempts:
            _refuse(f"subtask {event.subtask_id!r} has no attempt in progress")
        now = sub.attempts[-1]
        if getattr(event, "attempt", now.number) != now.number:
            _refuse(f"attempt {getattr(event, 'attempt', '?')} is not the one in progress")
        if isinstance(event, StageEntered):
            if event.stage == "spawn" and sub.plan.subtask_id == self.completion_subtask:
                self._expect_issued(now)
            self._enter(now, event.stage)
            if event.stage == "spawn":
                self.spawned_dirs.add(sub.plan.module_dir)
        elif isinstance(event, IntegrationStateIssued):
            self._issued(sub, now, event)
        elif isinstance(event, SessionEnded):
            self._expect(now.cursor == "spawn" and now.session is None, "a session end")
            self._limits_held(event)
            now.session = event
            now.ended.append(event)
        elif isinstance(event, InfraRetryScheduled):
            failed = now.session is not None and now.session.outcome == "infrastructure"
            failed = failed and not self.limit_reached(now)
            self._expect(failed and event.retries_done == now.retries_done, "a retry")
            now.retries_done += 1
            sub.next_resolve = now.number
        elif isinstance(event, ProposalsChecked):
            self._expect(now.cursor == "implement" and now.changes is None, "a change check")
            if event.refused_by == "assumption" and self.assumptions != "on":
                _refuse("an assumption check's refusal in a run that admits no assumption")
            if event.followed:
                self._followed(sub, event)
            if event.withdrawn:
                self._withdrew(sub, event)
            now.changes = event
        elif isinstance(event, CompletionDeclared):
            self._declared(sub, now, event)
        elif isinstance(event, DisputeRecorded):
            self._disputed(sub, now, event)
        elif isinstance(event, AssumptionStated):
            self._assumed(now, event)
        elif isinstance(event, ArbitrationDecided):
            self._arbitrated(sub, now, event)
        elif isinstance(event, GateRan | GateSkipped):
            self._expect(now.cursor == "gate" and now.gate is None, "a gate line")
            now.gate = event
            verdict = event.result.verdict if isinstance(event, GateRan) else "skipped"
            self._ledger(sub.plan.subtask_id, gate_result=verdict)
        elif isinstance(event, ReviewRan):
            done = now.cursor == "review" and now.review is None
            self._expect(done and now.unavailable_final is None, "a review line")
            self._expect(self.reviewers != "off", "a review under reviewers: off")
            self._require_arm_s_rubric(event)
            self._judged_assumptions(now, event)
            self._judged_earlier(sub, now, event)
            now.review = event
            sub.reviews.append(event)
            self._ledger(sub.plan.subtask_id, review_result=event.result.verdict)
            if now.blocked is not None:
                self._ended(sub, now)
        elif isinstance(event, ReviewUnavailable):
            open_ = now.cursor == "review" and now.review is None
            self._expect(open_ and now.unavailable_final is None, "an unavailable review")
            self._expect(self.reviewers != "off", "a review under reviewers: off")
            # A review the machine ended is retried at once and then along the run's ladder, so
            # more than one retry line is a machine end's; any other cause is never retried twice.
            retried = any(u.retry for u in now.unavailable)
            machine = event.cause == "infrastructure"
            self._expect(
                not (event.retry and retried and not machine), "a second retry of a review"
            )
            if event.fresh:
                # Level 5's ladder: a review with no verdict run again fresh, twice at most.
                self._expect(
                    self.autonomy == "level5" and now.fresh_reviews < LEVEL5_FRESH_REVIEWS,
                    "a fresh review past level 5's ladder",
                )
                now.fresh_reviews += 1
            now.unavailable.append(event)
            if now.unavailable_final is not None:
                self._ended(sub, now)
        elif isinstance(event, ReviewSkipped):
            # Under off, the one review line of an attempt the gate let reach review; under every
            # other value, never: a run that reviews its role work never skips a review.
            self._expect(self.reviewers == "off", "a skipped review in a run that reviews")
            self._expect(now.cursor == "review" and now.skipped is None, "a skipped review")
            now.skipped = event
            self._ledger(sub.plan.subtask_id, review_result="skipped")
        elif isinstance(event, AttemptRejected):
            basis = self.rejection_basis(now)
            self._expect(now.cursor == "decide" and basis == event.finding.source, "a rejection")
            if basis == "arbitration" and event.finding.subject != ",".join(self.sized(now)):
                _refuse("a rejection whose subject is not the nodes ruled for sizing")
            if basis == "session_limit" and now.session is not None:
                met = Finding.from_session_limit(now.session.cause)
                if event.finding != met:
                    _refuse("a rejection that does not name the limit the attempt's session met")
            before = sub.attempts[-2].rejected if len(sub.attempts) > 1 else None
            repeats = before is not None and before.finding_key == event.finding_key
            keyed = event.finding_key == event.finding.key()
            self._expect(keyed and event.repeats_previous == repeats, "a rejection's key")
            now.rejected = event
            self._ended(sub, now)
        elif isinstance(event, WriteIntended):
            ready = now.cursor == "decide" and self.mergeable(now) and now.pending is None
            fresh = event.node_id not in now.applied
            next_rev = event.expected_revision == self.journal_head + 1
            own = event.actor_role == sub.plan.assigned_role
            self._expect(ready and fresh and next_rev and own, "a write intent")
            self._intended(now, event)
            now.pending = event
        elif isinstance(event, WriteDone):
            pending = now.pending
            landed = (
                pending is not None
                and pending.node_id == event.node_id
                and pending.expected_revision == event.revision
            )
            self._expect(landed, "a write")
            now.applied[event.node_id] = event.revision
            self.written[event.node_id] = self.by_revision[event.revision] = event
            self.journal_head = event.revision
            self._fingerprinted(event.revision, event.journal_sha256)
            now.pending = None
        elif isinstance(event, NodeFilesRepaired):
            done = now.session is not None and now.session.outcome == "completed"
            self._expect(now.cursor == "spawn" and done, "a node-file repair")
        elif isinstance(event, Merged):
            checked = now.changes.checked_commit if now.changes is not None else None
            self._expect(now.cursor == "decide" and self.mergeable(now), "a merge")
            if now.pending is not None:
                _refuse("a merge with a store write still unaccounted for")
            followed = now.changes.followed if now.changes is not None else ()
            if any(entry.interface not in now.applied for entry in followed):
                _refuse("a merge before every interface its change check followed is written")
            if event.attempt_commit != checked:
                _refuse("a merge of a commit other than the one that was checked")
            now.merged = event
            self.run_head = event.merge_commit
            self._ledger(sub.plan.subtask_id, merge_commit=event.merge_commit)
        elif isinstance(event, DiffChecked):
            self._expect(now.cursor == "diff" and now.diff is None, "a diff line")
            now.diff = event
            if not event.divergences:
                sub.status = "done"
                self.merged_at[sub.plan.module_dir] = event.seq
                self.merged_by[sub.plan.module_dir] = sub.plan.subtask_id
                if self.sign_off_rules is not None:
                    merge = (sub.plan.subtask_id, now.number)
                    self.sign_off_after = self.sign_off_tail = merge
                    if any(
                        self.sign_off_owed(module, sub.plan.subtask_id)
                        for module in self.owing_sign_off()
                    ):
                        self.sign_off_due = merge
        elif isinstance(event, FollowUpEnded):
            ended = following_up(sub) and self._ended_without_merge(now)
            self._expect(ended and event.why == why_not_merged(now), "a follow-up's end")
            sub.status = "done"
            # The merge the reopen named stands again, with its results; the follow-up's beside.
            standing = sub.followed_up.merge_commit if sub.followed_up else None
            stands = next(a for a in sub.attempts if a.merged and a.merged.merge_commit == standing)
            self._ledger(
                sub.plan.subtask_id,
                merge_commit=standing,
                gate_result=_verdict(stands.gate),
                review_result=_review_outcome(stands),
                follow_up_gate_result=_verdict(now.gate),
                follow_up_review_result=_review_outcome(now),
            )
        elif isinstance(event, SignOffFixEnded):
            ended = sign_off_fixing(sub) and self._ended_without_merge(now)
            self._expect(ended and event.why == why_not_merged(now), "a sign-off fix's end")
            sub.status = "done"
            # The merge the fix reopened stands again, with its results; the fix's are its lines.
            standing = sub.sign_off_fixed.merge_commit if sub.sign_off_fixed else None
            stands = next(a for a in sub.attempts if a.merged and a.merged.merge_commit == standing)
            self._ledger(
                sub.plan.subtask_id,
                merge_commit=standing,
                gate_result=_verdict(stands.gate),
                review_result=_review_outcome(stands),
            )
        elif isinstance(event, EscalationDecided):
            self._decided(sub, now, event)
        elif isinstance(event, Escalated):
            self._expect(now.routed is True and sub.ending is None, "an escalation")
            if event.item_id != _item_id(event.run_id, sub.plan.subtask_id, sub.rounds + 1):
                _refuse("an escalation names another item than its subtask's next round")
            sub.status = "escalated"
            sub.queue_item = event.item_id
            sub.rounds += 1
        elif isinstance(event, SubtaskRejected):
            self._expect(sub.ending == event.by, "a subtask's end")
            spent = now.person_rejected
            named = spent.item_id if spent is not None and event.by == "person" else None
            if event.item_id != named:
                _refuse("a subtask's end names another item than the decision that ended it")
            sub.status = "rejected"
            sub.ending = None
        elif isinstance(event, Incident):
            self.incident = event
        elif isinstance(event, Resumed):
            self._resume(sub, now, event.point)

    def _proposed(self, event: PlanProposed) -> None:
        """Take a round's proposal: in turn, within the budget, its call its own session's.

        A round's second call follows its first alone, once, where the first's output was refused
        by its schema; it stands for the round in place of the refused one, which is kept apart.
        """
        last = self.proposals[-1] if self.proposals else None
        retrying = event.call == 2
        k = len(self.proposals) + (0 if retrying else 1)
        if not self.reviews_plan or self.design_review is not None or self.plan_sha256 is not None:
            _refuse(
                "a round is proposed in a run that reviews its plan, before its plan is written"
            )
        if retrying and (
            last is None
            or last.round != event.round
            or last.call != 1
            or last.cause != RETRIED_CAUSE
        ):
            _refuse("a round's second call follows its first alone, whose output was refused")
        if event.round != k or k > self.replans + 1 or len(self.earlier_reviews) != k - 1:
            _refuse("each round is proposed in turn, after its earlier round's review, in budget")
        spent = [*self.proposals, *self.retried_calls]
        if event.session_id in {one.session_id for one in spent}:
            _refuse("each round's call is a session of its own")
        if self.call_tokens - {f"decomposition:{event.session_id}"} or (
            event.plan_sha256 is not None and not self.call_tokens
        ):
            _refuse("a round's call tokens are its own session's, and a call that planned spent")
        self.call_tokens = set()
        if retrying and last is not None:
            self.retried_calls.append(last)
            self.proposals[-1] = event
        else:
            self.proposals.append(event)

    def _retried(self, event: DecompositionRetried) -> None:
        """Take a run's retried call: one that does not review its plan, once, before its plan."""
        if self.reviews_plan or self.run_head is not None or self.decomposition_retried:
            _refuse(
                "a run that does not review its plan retries its one call once, before its plan"
            )
        self.decomposition_retried = event

    def _proposals_end(self, decomposed: Decomposed | None) -> None:
        """The opening's plan, or its failed decomposition, follows its last round's proposal.

        The plan's line names the last round's call: its session, digest and turns, and its model
        (the pinned one where the call's answer named none).
        """
        last = self.proposals[-1] if self.proposals else None
        if (
            last is None
            or self.call_tokens
            or len(self.earlier_reviews) != len(self.proposals) - 1
            or (last.plan_sha256 is not None) != (decomposed is not None)
            or (
                decomposed is not None
                and (
                    (last.session_id, last.plan_sha256, last.num_turns)
                    != (decomposed.session_id, decomposed.plan_sha256, decomposed.num_turns)
                    or last.model not in (None, decomposed.model)
                )
            )
        ):
            _refuse(
                "a run that reviews its plan writes its plan, or its failed decomposition, after "
                "its last round's proposal, by that round's session, digest, model and turns"
            )

    def _plan_reviewed(self, event: DesignReviewRan) -> None:
        """Take a round's review: in a reviewing run, before dispatch, the plan's once after it.

        A review before the plan the run starts from is a round re-planned within the run's budget:
        a verdict that did not pass, holding on nothing.
        """
        if not self.reviews_plan:
            _refuse("a plan's review in a run that does not review its plan")
        if self.design_review is not None:
            _refuse("a plan is reviewed once")
        ending = event.result or event.unavailable
        named = f"reviewer:{(ending.session_id if ending else None) or 'none'}"
        if self.review_tokens - {named} or (event.result is not None and not self.review_tokens):
            _refuse(
                "a plan's review's tokens are attributed to the session its line names, and a "
                "review that gave a verdict spent"
            )
        self.review_tokens = set()
        proposal = self.proposals[-1] if self.proposals else None
        if (
            proposal is None
            or event.round != proposal.round
            or event.plan_sha256 != proposal.plan_sha256
            or len(self.earlier_reviews) != proposal.round - 1
            or event.started is None
            or event.ended is None
        ):
            _refuse("a plan's review names its round and the plan it proposed, never another plan")
        if self.plan_sha256 is None:
            if (
                len(self.earlier_reviews) >= self.replans
                or event.held_item is not None
                or event.result is None
                or event.result.verdict == "pass"
            ):
                _refuse(
                    "a plan's review follows the plan it names, but a round re-planned within "
                    "the run's budget: a verdict that did not pass, holding on nothing"
                )
            self.earlier_reviews.append(event)
            return
        if event.plan_sha256 != self.plan_sha256:
            _refuse("a plan's review names another plan than the run recorded")
        held = self.holds_plan and (event.result is None or event.result.verdict != "pass")
        if event.held_item != (_item_id(event.run_id, PLAN, 1) if held else None):
            _refuse(
                "a plan's review holds the run on the plan's item exactly where the run holds "
                "its plan and the review did not pass"
            )
        self.design_review = event

    def plan_decision(self) -> DecisionTaken | None:
        """The person's decision on the plan's item, once it acted (taken, or confirmed)."""
        held = None if self.design_review is None else self.design_review.held_item
        taken = None if held is None else self.taken.get(held)
        return taken if taken is not None and (taken.acts or held in self.confirmed) else None

    def plan_hold(self) -> str | None:
        """The plan's item every dispatch is held on, until a decision on it acts."""
        held = None if self.design_review is None else self.design_review.held_item
        return held if self.plan_decision() is None else None

    def plan_ends(self) -> bool:
        """Whether a person's reject of the plan's item was taken: nothing of it is dispatched."""
        decided = self.plan_decision()
        return decided is not None and decided.effect == "end_run"

    def parts_hold(self) -> str | None:
        """The first part's item every dispatch is held on, until each one is decided.

        None once a person rejected the plan: no part of a plan that is not run is decided. The
        plan's own hold, while open, is checked before this one wherever both are.
        """
        if self.plan_ends():
            return None
        return next((one for one in self.parts_ids if one not in self.taken), None)

    def parts_owed(self) -> bool:
        """Whether every part is decided and the line that releases the run is not yet written.

        What the decisions owe is written first, and the release closes it, an empty plan's too:
        the run says that it asked. None once a person rejected the plan.
        """
        return (
            self.asks_parts
            and self.components is not None
            and self.parts_released is None
            and not self.plan_ends()
            and self.parts_hold() is None
        )

    def _stated_body(self, item_id: str, stated: StatedPart | None) -> PartsBody | None:
        """What a line states of the part decided on ``item_id``, held to the decision's digest.

        ``None`` for a part to find, which states nothing. A body that is not the body the
        decision's own line names is refused, and so is one that does not read as a body.
        """
        decided = self.taken[item_id]
        if decided.position == "find":
            if stated is not None:
                _refuse(f"{item_id} was to be found, and a line states values of it")
            return None
        if stated is None:
            _refuse(f"{item_id} was decided as {decided.position}, and a line states nothing of it")
        try:
            body = PartsBody.model_validate(stated.model_dump())
        except ValueError as exc:
            _refuse(f"what a line states of {item_id} is not a part's body: {exc}")
        if parts_sha256(body) != decided.parts_sha256:
            _refuse(f"what a line states of {item_id} is not what its decision stated")
        return body

    def _cross_owner(self) -> str | None:
        owners = _cross_owners("cross_nodes")
        return owners[0] if len(owners) == 1 else None

    def declared_heads(self) -> frozenset[tuple[str, str]]:
        """Each ``(node, name)`` a landed parts write declared: the declared values at the head.

        The head check holds the journal to the landed writes, so these are the head's.
        """
        return frozenset(
            (node, name) for node, names in self.parts_declared.items() for name in names
        )

    def _fingerprinted(self, revision: int, journal_sha256: str | None) -> None:
        """Keep the fingerprint a line recorded, if it recorded one; read no journal."""
        if journal_sha256 is not None:
            self.journal_print = (revision, journal_sha256)

    def _parts_line(
        self,
        event: PartsWriteIntended
        | PartsWriteDone
        | PartsReleased
        | PartsGateRan
        | PartsRaisedAgain,
    ) -> None:
        """Hold a line of the parts' release to the derivation the plan and the decisions give.

        A value is written only once every part is decided, as the payload those decisions and
        the plan give, at the revision after the last, one write at a time and in the plan's order:
        each component's node, then its cross node. The release names every component with what
        its decision stated, and only after every write owed has landed.
        """
        if self.parts_released is not None or not self.parts_owed():
            _refuse("a part's values are written, once, after every part is decided")
        components = self.components or ()
        if isinstance(event, PartsWriteDone):
            pending = self.parts_pending
            if pending is None or pending.node_id != event.node_id:
                _refuse("a parts write that was not intended landed")
            if event.revision != pending.expected_revision:
                _refuse("a parts write landed at another revision than the one intended")
            self.parts_landed.append((event.node_id, pending.payload_sha256, event.revision))
            self.parts_places.append(self._parts_place)
            self.journal_head = event.revision
            self._fingerprinted(event.revision, event.journal_sha256)
            self.parts_pending = None
            quantities = (self._parts_payload or {}).get("quantities") or {}
            self.parts_declared[event.node_id] = frozenset(quantities)
            if quantities:
                self.parts_holder[event.node_id] = components[self._parts_place[0]].node
            else:
                # Withdrawn: the node holds no declared value, so no gate or interface raises
                # its part again.
                self.parts_holder.pop(event.node_id, None)
            self.parts_gate = None
            return
        if isinstance(event, PartsGateRan):
            self._parts_gate_ran(event)
            return
        if isinstance(event, PartsRaisedAgain):
            self._parts_raised_again(event)
            return
        if isinstance(event, PartsWriteIntended):
            held = self.parts_pending
            # A process killed after its intent and before the write that journal line belongs
            # to finds no line and intends the same write again; any other is refused.
            if held is not None and (
                held.node_id,
                held.item_id,
                held.payload_sha256,
                held.expected_revision,
            ) != (event.node_id, event.item_id, event.payload_sha256, event.expected_revision):
                _refuse("a parts write is intended while another is not done")
            if event.item_id not in self.parts_ids:
                _refuse(f"{event.item_id} is no item of the plan's parts")
            if event.expected_revision != self.journal_head + 1:
                _refuse("a parts write intends a revision that does not follow the journal's")
            body = self._stated_body(event.item_id, event.parts)
            index = self.parts_ids.index(event.item_id)
            component = components[index]
            shared = event.node_id != component.node
            if shared and self._cross_owner() != event.actor_role:
                _refuse("a parts write is the part's own node, or its cross node by sizing's role")
            decided = self.taken[event.item_id]
            payload: dict[str, Any] | None
            if body is None:
                # A part to find writes nothing, but at level 5 a node an earlier round's write
                # landed on: its declared values are taken off it.
                if self.autonomy != "level5" or event.node_id not in self._landed_nodes():
                    _refuse("a part to be found owes no write but a withdrawal, at level 5")
                payload = withdrawal_payload(
                    component,
                    shared=shared,
                    owner_role=event.actor_role,
                    decided_ts=decided.decided_ts,
                )
            else:
                payload = parts_payload(
                    component,
                    shared=shared,
                    owner_role=event.actor_role,
                    item_id=event.item_id,
                    body=body,
                    operator=decided.resolved_by,
                    decided_ts=decided.decided_ts,
                )
            if (
                payload is None
                or payload["id"] != event.node_id
                or payload_digest(payload) != event.payload_sha256
            ):
                _refuse(f"the write of {event.node_id} is not the derivation of its decision")
            if self.parts_places and (index, shared) <= self.parts_places[-1]:
                _refuse("the parts are written in the plan's order, each node once")
            self._parts_place = (index, shared)
            self.parts_pending = event
            self._parts_payload = payload
            if self.parts_base is None:
                self.parts_base = self.journal_head
            return
        self._parts_released(event)

    def _parts_released(self, event: PartsReleased) -> None:
        """Hold the release to the plan, the decisions and what has landed."""
        components = self.components or ()
        if self.parts_pending is not None:
            _refuse("the parts are released while a write is not done")
        if len(event.components) != len(components):
            _refuse("the release names every component of the plan, once")
        stated: list[TakenPart] = []
        for item_id, component, named in zip(
            self.parts_ids, components, event.components, strict=True
        ):
            decided = self.taken[item_id]
            body = self._stated_body(item_id, named.parts)
            if (named.item_id, named.node, named.choice) != (
                item_id,
                component.node,
                decided.position,
            ):
                _refuse(f"the release names {named.node} as it was not decided")
            stated.append(
                TakenPart(
                    item_id=item_id,
                    choice=named.choice,
                    body=body,
                    operator=decided.resolved_by,
                    decided_ts=decided.decided_ts,
                )
            )
        owed: tuple[PartsWrite, ...]
        try:
            owed = parts_writes(
                components,
                self.parts_ids,
                {t.item_id: t for t in stated},
                self._cross_owner(),
                self._landed_nodes(),
            )
        except ValueError as exc:
            _refuse(str(exc))
        latest = {node: digest for node, digest, _ in self.parts_landed}
        if [(w.node_id, w.payload_sha256) for w in owed] != [
            (w.node_id, latest.get(w.node_id)) for w in owed
        ] or not set(latest) <= {w.node_id for w in owed}:
            _refuse("the release comes before every write the decisions owe has landed")
        if self.parts_base is not None and (
            self.parts_gate is None or self._parts_blocked(self.parts_gate)
        ):
            _refuse("the parts are released only after the release's gate passed their values")
        record = parts_record(components, stated)
        if (event.record_sha256, event.record_length) != (
            hashlib.sha256(record).hexdigest(),
            len(record),
        ):
            _refuse("the release's record is not the record the decisions give")
        self.parts_released = event

    def _landed_nodes(self) -> frozenset[str]:
        """Every node a parts write of this run landed on."""
        return frozenset(node for node, _, _ in self.parts_landed)

    @staticmethod
    def _parts_blocked(ran: PartsGateRan) -> bool:
        """Whether the release's gate line holds the run: a failing result under ``on``."""
        return ran.result is not None and ran.result.verdict == "fail" and ran.gate_mode == "on"

    def _parts_gate_ran(self, event: PartsGateRan) -> None:
        """Hold the release's gate line to the run's mode and to the base of the first write."""
        if self.parts_pending is not None or self.parts_base is None:
            _refuse("the release's gate judges the parts' values once their writes have landed")
        if event.base_revision != self.parts_base:
            _refuse("the release's gate judges from the head before the first parts write")
        if event.gate_mode != self.gate_mode:
            _refuse("the release's gate runs in the run's gate mode")
        self.parts_gate = event

    def _parts_raised_again(self, event: PartsRaisedAgain) -> None:
        """Hold a part raised again to what raised it, and take its new round's item."""
        components = self.components or ()
        if self.parts_pending is not None or self.parts_base is None:
            _refuse("a part is raised again only at the release, after its values were written")
        gate = self.parts_gate
        if event.cause == "gate":
            if gate is None or gate.result is None or not self._parts_blocked(gate):
                _refuse("a part is raised again for the gate only after the gate blocked it")
            named = blocked_parts(gate.result, self.parts_holder)
        else:
            if gate is not None:
                _refuse("a part is raised again for an interface before the release's gate runs")
            named = tuple(dict.fromkeys(p.node for p in event.parts))
        if tuple(p.node for p in event.parts) != named:
            _refuse("the parts raised again are not the ones the release's gate named")
        ids = list(self.parts_ids)
        nodes = [c.node for c in components]
        for part in event.parts:
            index = nodes.index(part.node) if part.node in nodes else None
            now = ids[index] if index is not None else None
            if now is None or now not in self.taken or raised_again_id(now) != part.item_id:
                _refuse(f"{part.item_id} is not the next round of a decided part raised again")
            ids[nodes.index(part.node)] = part.item_id
            self.parts_again[part.item_id] = (part.why, event.ts)
        self.parts_ids = tuple(ids)
        self.parts_places = []
        self._parts_place = (0, False)
        self.parts_gate = None

    def planned(self) -> tuple[str, ...]:
        """Every planned subtask not yet dispatched or removed, in plan order."""
        return tuple(s for s in self.order if self.subtasks[s].status == "planned")

    def _plan(self, event: SubtaskPlanned) -> None:
        """Take a planned subtask, and note it if its line marks it as integration's.

        The mark is read from the line, never from the role register: the writer held it to the
        register when the line was written, and a register changed since cannot move it. The
        marked subtask is planned last, in the integration module directory, as the one subtask
        of its role. A second marked line, a line after it, or a second subtask of its role
        would run before the call as an ordinary subtask or after it as a second exception.
        """
        # Both reach every session's prompt: each is held to what the harness writes, a plan's
        # module name or an id minted from a name, and a role the register names, as rendered.
        for value, pattern, what in (
            (event.subtask_id, SUBTASK_PATTERN, "subtask id"),
            (event.assigned_role, ROLE_PATTERN, "role"),
        ):
            if len(value) > PLANNED_ID_MAX_LENGTH or not pattern.fullmatch(value):
                _refuse(f"a planned {what} the harness's name pattern refuses: {value[:80]!r}")
        marked = self.completion_subtask
        if event.owns_completion and marked is not None:
            _refuse(
                "two subtasks are marked as the completion owner's: "
                f"{marked!r} and {event.subtask_id!r}"
            )
        if marked is not None:
            _refuse(
                f"nothing is planned after {marked!r}, the subtask of the role that owns "
                "completion: it is planned last"
            )
        # Compared as the plan check compares them: where case is ignored, as on the machine runs
        # are made on, two directories written differently can be one, and two modules share it.
        folded = PurePosixPath(event.module_dir.casefold())
        for planned in self.order:
            other = self.subtasks[planned].plan.module_dir
            if other != event.module_dir and PurePosixPath(other.casefold()) == folded:
                _refuse(f"module directories {other} and {event.module_dir} are one directory")
        if event.owns_completion:
            if event.module_dir != INTEGRATION_MODULE_DIR:
                _refuse(
                    "the completion owner's subtask is planned in the integration module "
                    f"directory, {INTEGRATION_MODULE_DIR}, not {event.module_dir}"
                )
            same = [
                s for s in self.order if self.subtasks[s].plan.assigned_role == event.assigned_role
            ]
            if same:
                _refuse(
                    f"a second subtask of the marked role {event.assigned_role!r}: {same[0]!r} "
                    "is planned already, and one subtask at most is the completion owner's"
                )
            self.completion_subtask = event.subtask_id
        self.order.append(event.subtask_id)
        self.subtasks[event.subtask_id] = SubtaskState(plan=event)
        self._ledger(event.subtask_id, attempt_count=0)

    def _pairs(self, event: ContractPairsPlanned) -> None:
        """Take the run's contract pairs, once, if they are the ones its recorded plan gives."""
        if self.consumers is None:
            _refuse(
                "contract pairs are recorded only in a run whose plan names its interfaces' "
                "consumers"
            )
        if self.contract_pairs is not None:
            _refuse("the run's contract pairs are recorded once")
        why = recorded_pairs_problem(
            event.pairs,
            interfaces=self.interfaces,
            consumers=self.consumers,
            planned={s: sub.plan.assigned_role for s, sub in self.subtasks.items()},
            completion=self.completion_subtask,
        )
        if why is not None:
            _refuse(f"the run's contract pairs are not its plan's: {why}")
        self.contract_pairs = event.pairs

    def _design_pairs(self, event: DesignPairsPlanned) -> None:
        """Take the run's design pairs, once, before any dispatch, if a plan could give them."""
        if self.design_pairs is not None:
            _refuse("the run's design pairs are recorded once")
        if not self._decomposed:
            _refuse("design pairs are recorded only in a run its decomposition planned")
        if self.consumers is not None and self.contract_pairs is None:
            _refuse("the run's design pairs follow its contract pairs")
        if any(sub.attempts for sub in self.subtasks.values()) or self.integration is not None:
            _refuse("the run's design pairs are recorded before anything is dispatched")
        why = recorded_design_pairs_problem(
            event.pairs,
            modules=self.modules(),
            interfaces=self.interface_nodes,
            mutual=event.mutual,
            misordered=event.misordered,
        )
        if why is not None:
            _refuse(f"the run's design pairs are not its plan's: {why}")
        self.design_pairs = event.pairs
        self.design_misordered = event.misordered

    def integrated(self) -> list[str]:
        """The planned subtasks the integration call waits for and judges: all but integration's."""
        return [s for s in self.order if s != self.completion_subtask]

    def integration_may_run(self) -> bool:
        """Whether the integration call on the record lets integration's subtask be dispatched.

        Integration's session reads the system-scope result, so its subtask runs only after a
        result that passed, or one that failed where the gate only observes; or after the call
        was skipped because the gate is off, once every other subtask merged. Under ``off`` the
        call is skipped as off whether or not they did, so the subtasks' own states say whether
        the design is complete. Never before the call, after a blocking failure, after a design
        found incomplete, or with nothing else planned.
        """
        ran = self.integration
        if isinstance(ran, IntegrationGateRan):
            return ran.result.verdict == "pass" or ran.result.mode == "observe"
        if isinstance(ran, IntegrationGateSkipped) and ran.reason == "gate_mode=off":
            others = self.integrated()
            return bool(others) and all(self.subtasks[s].status == "done" for s in others)
        return False

    def modules(self) -> list[str]:
        """The plan's modules in plan order, each named by the first subtask of its directory.

        A later subtask planned in the same directory, as sizing's closing pass is, is a pass
        over that module and no module of its own; integration's subtask is no module.
        """
        seen: set[str] = set()
        found: list[str] = []
        for subtask_id in self.order:
            directory = self.subtasks[subtask_id].plan.module_dir
            if directory not in seen and subtask_id != self.completion_subtask:
                found.append(subtask_id)
            seen.add(directory)
        return found

    def follows(self, subtask_id: str) -> int | None:
        """The attempt in progress, if it is due to follow its role's interfaces; else ``None``.

        Due is an attempt of a module's first subtask, never a reopen, of the role the
        decomposition recorded as producing the interfaces that follow, while no subtask of any
        other module directory has entered ``spawn``: the opening pass, before any
        module reads what it produces. Read from the record alone, so a run whose decomposition
        recorded no such role follows nothing.
        """
        sub = self.subtasks.get(subtask_id)
        if sub is None or not sub.attempts or sub.reopens or subtask_id not in self.modules():
            return None
        if self.followable is None or sub.plan.assigned_role != self.followable.role:
            return None
        if any(d != sub.plan.module_dir for d in self.spawned_dirs):
            return None
        return sub.attempts[-1].number

    def _followed(self, sub: SubtaskState, event: ProposalsChecked) -> None:
        """Hold a change check's followed interfaces to their derivation, where one is due.

        Only the recorded role follows, and each revision revises the interface as the
        decomposition wrote it: the only revision of an interface before its follow, since an
        interface is written after that only at the opening pass's own merge, and nothing follows
        once that pass has merged.
        """
        recorded = self.followable
        if recorded is None or sub.plan.assigned_role != recorded.role:
            _refuse(
                f"the {sub.plan.assigned_role} role's change check follows an interface: only the "
                "role the decomposition recorded as producing the interfaces that follow does"
            )
        if self.follows(sub.plan.subtask_id) != event.attempt:
            _refuse(
                "a change check follows an interface where no follow is due: only an attempt of "
                "a module's opening subtask, before any other module spawned, follows one"
            )
        ids = [entry.interface for entry in event.followed]
        if ids != sorted(set(ids)):
            _refuse("a change check follows each interface once, in id order")
        for entry in event.followed:
            if entry.interface not in self.interface_nodes:
                _refuse(f"{entry.interface} is no interface node of the plan, so none follows it")
            if entry.attempt != event.attempt:
                _refuse(f"the revision of {entry.interface} names another attempt than its own")
            why = rederived(entry, sub.plan.assigned_role)
            if why is not None:
                _refuse(why)
            if payload_digest(entry.before) != recorded.payload_sha256.get(entry.interface):
                _refuse(
                    f"the followed revision of {entry.interface} revises another interface than "
                    "the one the decomposition wrote"
                )

    def _intended(self, now: AttemptState, event: WriteIntended) -> None:
        """Hold a write intent to the change check's followed revisions, and their joined nodes.

        An interface is written only as the revision its change check followed, after every node
        the attempt proposed; a node joined to a followed interface is written as the payload the
        followed line records it with.
        """
        followed = {e.interface: e for e in (now.changes.followed if now.changes else ())}
        entry = followed.get(event.node_id)
        if entry is None and event.node_id in self.interface_nodes:
            _refuse(
                f"a write of the interface {event.node_id} that no followed line explains: an "
                "interface is written from the plan, and revised only as its change check followed"
            )
        if entry is not None:
            proposed = now.changes.proposed if now.changes is not None else ()
            if event.payload_sha256 != entry.payload_sha256 or any(
                n not in now.applied for n in (*proposed, *entry.joined)
            ):
                _refuse(
                    f"the write of the interface {event.node_id} is not the revision its change "
                    "check followed, written after the attempt's own nodes it follows"
                )
        for one in followed.values():
            if event.node_id in one.joined:
                held = one.joined_payloads[one.joined.index(event.node_id)]
                if payload_digest(held) != event.payload_sha256:
                    _refuse(
                        f"{event.node_id} is joined to the interface {one.interface}, and its "
                        "write is not the payload the followed revision was derived from"
                    )

    def _declared(self, sub: SubtaskState, now: AttemptState, event: CompletionDeclared) -> None:
        """Take integration's declaration: after the attempt's accepted change check, once.

        It is read from the commit that check held, so it comes before the attempt's gate, and it
        names modules of the plan, each once, in plan order.
        """
        if sub.plan.subtask_id != self.completion_subtask:
            _refuse(
                "a completion declaration comes only from the subtask marked as the completion "
                "owner's"
            )
        accepted = now.changes is not None and now.changes.refused_by is None
        self._expect(
            now.cursor == "implement" and accepted and now.declaration is None,
            "a completion declaration",
        )
        modules = self.modules()
        for module in event.modules:
            if module not in modules:
                _refuse(
                    f"a completion declaration names {module!r}, which is no module of the plan"
                )
        places = [modules.index(module) for module in event.modules]
        if places != sorted(set(places)):
            _refuse("a completion declaration names each module once, in plan order")
        for module in event.modules:
            # The change check refuses it, in either mode: such a module is not complete.
            why = sign_off_open(self, module)
            if why is not None:
                _refuse(
                    f"a completion declaration names {module!r}, whose {why.removeprefix('its ')}"
                )
        now.declaration = event

    def _withdrew(self, sub: SubtaskState, event: ProposalsChecked) -> None:
        """Hold a change check's withdrawn disputes to the lines before it.

        Each quantity once, in order, its held value one the log gives, and the withdrawal one
        :meth:`withdraws` takes: so no line drops a dispute that was never ruled.
        """
        if sub.plan.subtask_id == self.completion_subtask:
            _refuse("a withdrawal never comes from the subtask marked as the completion owner's")
        names = [(w.position.node_id, w.position.name) for w in event.withdrawn]
        if names != sorted(set(names)):
            _refuse("an attempt withdraws each dispute once, in order")
        for one in event.withdrawn:
            held = one.held.position
            if (held.node_id, held.name) != (one.position.node_id, one.position.name):
                _refuse("a withdrawal's held value is of the quantity it was disputed on")
            self._held_by_the_log(one.held, one.position.unit, of="a withdrawal")
            if not self.withdraws(sub.plan.subtask_id, one.position, one.reason, one.held):
                _refuse(
                    "a change check withdraws a dispute the lines before it do not: only after a "
                    "ruling, by stating the value the graph holds or by a withdrawal left as it was"
                )

    def _disputed(self, sub: SubtaskState, now: AttemptState, event: DisputeRecorded) -> None:
        """Take a dispute: after the attempt's accepted change check, each quantity once, sorted."""
        if sub.plan.subtask_id == self.completion_subtask:
            _refuse("a dispute never comes from the subtask marked as the completion owner's")
        accepted = now.changes is not None and now.changes.refused_by is None
        self._expect(now.cursor == "implement" and accepted, "a dispute")
        last = now.disputes[-1].position if now.disputes else None
        here = event.position
        if last is not None and (here.node_id, here.name) <= (last.node_id, last.name):
            _refuse("an attempt disputes each quantity once, in order")
        back = now.changes.withdrawn if now.changes is not None else ()
        if any((w.position.node_id, w.position.name) == (here.node_id, here.name) for w in back):
            _refuse("a dispute of a quantity whose dispute the same attempt withdrew")
        now.disputes.append(event)

    def _assumed(self, now: AttemptState, event: AssumptionStated) -> None:
        """Take a stated assumption: in a run that admits them, after the accepted check, sorted.

        Each quantity once, before the gate.
        """
        if self.assumptions != "on":
            _refuse("a stated assumption in a run that admits no assumption")
        accepted = now.changes is not None and now.changes.refused_by is None
        self._expect(now.cursor == "implement" and accepted, "a stated assumption")
        here = event.assumption
        last = now.assumptions[-1].assumption if now.assumptions else None
        if last is not None and (here.node_id, here.quantity) <= (last.node_id, last.quantity):
            _refuse("an attempt states each assumption once, in order")
        now.assumptions.append(event)

    def _judged_assumptions(self, now: AttemptState, event: ReviewRan) -> None:
        """A review judges exactly the assumptions its attempt stated, and only where they are."""
        result = event.result
        owes = result.owes_assumptions
        if self.assumptions != "on":
            if result.assumptions or owes:
                _refuse("a review judges an assumption in a run that admits none")
            return
        stated = sorted(line.assumption.id for line in now.assumptions)
        judged = sorted(line.assumption for line in result.assumptions)
        if judged != stated:
            _refuse("a review judges other assumptions than its attempt stated")

    def _arbitrated(self, sub: SubtaskState, now: AttemptState, event: ArbitrationDecided) -> None:
        """Take a ruling: after the gate line, the next dispute's, ruled again from the record.

        The standing is built from the lines before it (the attempt's gate line, the rulings of
        the subtask's earlier attempts, the attempt's place in the budget) and must be the one
        recorded, and the table must give the level recorded. ``held`` names the disputed
        quantity; its value and revision are the loop's to hold against the journal, which no
        line carries.
        """
        due = now.cursor == "gate" and now.gate is not None
        self._expect(due and len(now.arbitrations) < len(now.disputes), "an arbitration")
        disputed = now.disputes[len(now.arbitrations)].position
        conflict = event.conflict
        if (conflict.node_id, conflict.quantity) != (disputed.node_id, disputed.name):
            _refuse("an arbitration answers the next dispute of its attempt, in order")
        held = event.held.position
        if (held.node_id, held.name) != (disputed.node_id, disputed.name):
            _refuse("an arbitration's held value is of the quantity disputed")
        self._held_by_the_log(event.held, disputed.unit)
        earlier = [
            (line.conflict, line.level) for a in sub.attempts[:-1] for line in a.arbitrations
        ]
        gate = now.gate.result if isinstance(now.gate, GateRan) else None
        chosen = self.chosen_holds(sub.plan.subtask_id, disputed, event.held)
        standing = dispute_standing(
            conflict,
            gate=gate,
            earlier=earlier,
            attempt=now.number,
            fix=now.fix,
            budget=self.repair_budget,
            chosen=chosen,
        )
        if event.standing != standing:
            _refuse("an arbitration about a standing the lines before it do not give")
        if event.level != arbitrate(conflict, standing).level:
            _refuse("an arbitration whose level is not the one the precedence table gives")
        now.arbitrations.append(event)
        now.ruled_at.append(self.journal_head)
        if now.queued:
            self._ended(sub, now)

    def _held_by_the_log(
        self, held: Held, disputed_unit: str, *, of: str = "an arbitration"
    ) -> None:
        """Refuse a held value the log does not give: its revision, or its unit's kind.

        The revision is the node's latest recorded write, or for a node no line wrote, at most the
        decomposition's head; the unit is of the disputed quantity's kind. The registry is loaded
        here, where a ruling is replayed, and never by the hook. ``of`` names the line's part.
        """
        from physgate.series.consistency import unit_kind_problem

        done = self.written.get(held.position.node_id)
        revision_held = (
            held.revision == done.revision
            if done is not None
            else held.revision <= self.base_revision
        )
        if not revision_held:
            _refuse(f"{of}'s held value at a revision no write of its node puts there")
        if unit_kind_problem(held.position.unit, disputed_unit) is not None:
            _refuse(f"{of}'s held value in a unit of another kind than the dispute's")

    def write_of(self, held: Held) -> WriteDone | None:
        """The recorded write that put ``held``'s revision; ``None`` for one before the run.

        It is that write however often the node was written since.
        """
        done = self.by_revision.get(held.revision)
        return done if done is not None and done.node_id == held.position.node_id else None

    def writer_of(self, held: Held) -> tuple[str, str] | None:
        """Who wrote ``held``'s revision, by subtask and role; ``None`` before the run."""
        done = self.write_of(held)
        if done is None:
            return None
        return done.subtask_id, self.subtasks[done.subtask_id].plan.assigned_role

    def _arbitrated_basis(self, now: AttemptState) -> FindingSource | None:
        """Sizing's value stands where a ruling says so and none sends the attempt to a person."""
        return "arbitration" if self.sized(now) and not now.queued else None

    @staticmethod
    def sized(now: AttemptState) -> list[str]:
        """The nodes the attempt's rulings leave sizing's value standing on, sorted, each once."""
        return sorted(
            {line.conflict.node_id for line in now.arbitrations if line.level == "sizing"}
        )

    def _issued(self, sub: SubtaskState, now: AttemptState, event: IntegrationStateIssued) -> None:
        """Take integration's issued state: in its window, after ``resolve``, once.

        Held to its place and its form alone. Its bytes are the loop's to hold: a rebuild here
        would make every recorded log unreadable after any change to the document's wording.
        """
        if sub.plan.subtask_id != self.completion_subtask:
            _refuse(
                "an issued state is integration's subtask's alone, the subtask marked as the "
                "completion owner's"
            )
        self._expect(now.cursor == "resolve" and now.issued is None, "integration's issued state")
        now.issued = event

    @staticmethod
    def _expect_issued(now: AttemptState) -> None:
        if now.issued is None:
            _refuse(
                "integration's session is spawned only after its issued state is recorded in "
                "the same window"
            )

    def owed_contract(self) -> ContractPair | None:
        """The pair whose contract result the record owes next, if any (ARCH-051).

        A pair is owed its first result once the subtasks its two sides name are both done (merged,
        their diffs clean), and a retest after every later clean merge in either side's module
        directory, as sizing's closing pass is one: the first such pair, in the recorded order.
        """
        return next((pair for pair in self.contract_pairs or () if self._owes(pair)), None)

    def _owes(self, pair: ContractPair) -> bool:
        """Whether ``pair`` is owed a result: both sides done, and a merge since its latest."""
        sides = [self.subtasks[side.subtask_id] for side in (pair.producer, pair.consumer)]
        if any(sub.status != "done" for sub in sides):
            return False
        latest = self.latest_contract(pair)
        merged = max(self.merged_at[sub.plan.module_dir] for sub in sides)
        return latest is None or latest.seq < merged

    def latest_contract(self, pair: ContractPair) -> ContractTested | None:
        """The pair's latest contract result on the record, if it has one."""
        return next((line for line in reversed(self.contracts) if line.result.pair == pair), None)

    def _tested(self, event: ContractTested) -> None:
        """Take a pair's contract result: the one the record owes next, at the recorded head.

        Its clauses cannot be recomputed here, where there is no graph: the result is held to
        itself as it is read, and its definition's digest to the form of one, never to the code's
        digest now, which a later change to that code would move.
        """
        if self.contract_pairs is None:
            _refuse("a contract result in a run that records no contract pairs")
        owed = self.owed_contract()
        if owed is None:
            _refuse("a contract result where none is owed")
        if event.result.pair != owed:
            _refuse(
                f"the contract result owed next is {owed.producer.module} to {owed.consumer.module}"
            )
        if event.first != (self.latest_contract(owed) is None):
            _refuse("a pair's first result is marked first, and no other is")
        if (event.commit, event.revision) != (self.run_head, self.journal_head):
            _refuse("a contract result is taken at the run's recorded head and journal revision")
        self.contracts.append(event)

    def failed_result(self) -> ContractTested | None:
        """The latest contract result on the record, if it failed."""
        last = self.contracts[-1] if self.contracts else None
        return last if last is not None and last.result.outcome == "fail" else None

    def rulings_of(self, tested: ContractTested) -> list[ContractRuled]:
        """The rulings of the failed result ``tested``, in order."""
        return self.contract_rulings.get(tested.seq, [])

    def owed_ruling(self) -> ClauseConflict | None:
        """The failed clause of the latest result whose ruling the record owes next, if any."""
        tested = self.failed_result()
        if tested is None:
            return None
        owed, done = clause_conflicts(tested.result), len(self.rulings_of(tested))
        return owed[done] if done < len(owed) else None

    def owed_item(self) -> ContractTested | None:
        """The failed result whose item the record owes, if any.

        Once every ruling owed is written: the first pair, in the recorded order, whose latest
        result failed with a clause ruled for a person and has no item, while the pair has no
        item a decision has not been taken on. Whatever results of other pairs landed after it:
        a failure held back while the pair's item was open gets its own once that is decided.
        An item a reopen superseded counts as none. Never while a module of the pair is
        unsettled, neither merged nor ended rejected, as a module sent to a person still may
        merge, or while a retest is owed: a result the retest leaves failing gets a new round
        made from what is true then.
        """
        if self.owed_ruling() is not None:
            return None
        for pair in self.contract_pairs or ():
            tested = self.latest_contract(pair)
            if tested is None or tested.result.outcome != "fail":
                continue
            if not any(line.level == "queue" for line in self.rulings_of(tested)):
                continue
            raised = [i for i, result in self.contract_items.items() if result.seq == tested.seq]
            if any(i not in self.superseded for i in raised):
                continue
            if any(self.undecided(item) for item in self.items_of(pair)):
                continue
            sides = (pair.producer.subtask_id, pair.consumer.subtask_id)
            unsettled = any(self.subtasks[s].status not in ("done", "rejected") for s in sides)
            if unsettled or self._owes(pair):
                continue
            return tested
        return None

    def pair_of(self, item_id: str) -> ContractPair:
        """The pair a contract item is about: its failed result's."""
        return self.contract_items[item_id].result.pair

    def items_of(self, pair: ContractPair) -> list[str]:
        """The contract items raised about ``pair``, oldest first."""
        return [i for i in self.contract_items if self.pair_of(i) == pair]

    def undecided(self, item_id: str) -> bool:
        """No decision was taken on the item, or the one taken is held and not yet confirmed.

        An item a reopen superseded is never undecided: what it said is no longer true, so it holds
        no wait and no completion, and a decision on it records only.
        """
        if item_id in self.superseded:
            return False
        taken = self.taken.get(item_id)
        held = taken is not None and taken.why_not == "held_os_layer_off"
        return taken is None or (held and item_id not in self.confirmed)

    def next_contract_item(self, tested: ContractTested, run_id: str) -> str:
        """The id the item for ``tested`` takes: the pair's number, and its next round."""
        pair = tested.result.pair
        number = (self.contract_pairs or ()).index(pair) + 1
        try:
            return contract_item_id(run_id, number, len(self.items_of(pair)) + 1)
        except QueueError as exc:
            _refuse(str(exc))

    def contract_standing_of(self, tested: ContractTested, clause: ClauseConflict) -> Standing:
        """A failed clause's standing, from the lines before its ruling (the loop asks this too).

        The gate line is the one of the attempt whose clean merge owed the result: the later of
        the two modules' last merges. A choice could reopen a module only when it alone deviates,
        and it has an attempt or its fix left: a subtask that ran its fix has neither.
        """
        pair = tested.result.pair
        dirs = [self.subtasks[s.subtask_id].plan.module_dir for s in (pair.producer, pair.consumer)]
        merging = self.subtasks[self.merged_by[max(dirs, key=self.merged_at.__getitem__)]]
        gate = merging.attempts[-1].gate
        sides = {"producer": pair.producer, "consumer": pair.consumer}
        alone = sides[clause.sides[0]] if len(clause.sides) == 1 else None
        left = alone is not None and not any(
            a.fix for a in self.subtasks[alone.subtask_id].attempts
        )
        earlier = [
            (line.conflict, line.level)
            for result in self.contracts
            if result.result.pair == pair
            for line in self.rulings_of(result)
        ]
        return contract_standing(
            clause.conflict,
            gate=gate.result if isinstance(gate, GateRan) else None,
            nodes=clause.failing,
            earlier=earlier,
            attempt_left=left,
        )

    def _ruled(self, event: ContractRuled) -> None:
        """Take a failed clause's ruling: the one the record owes next, ruled by the table."""
        owed, tested = self.owed_ruling(), self.failed_result()
        if owed is None or tested is None:
            _refuse("a contract ruling where none is owed")
        if event.conflict != owed.conflict:
            _refuse("a contract ruling of another clause than the one ruled next")
        standing = self.contract_standing_of(tested, owed)
        if event.standing != standing:
            _refuse("a contract ruling whose standing the lines before it do not give")
        if event.level != arbitrate(owed.conflict, standing).level:
            _refuse("a contract ruling at another level than the table gives")
        if tuple(value.position.node_id for value in event.found) != owed.carrying:
            _refuse("a contract ruling that holds other nodes than the clause's failing ones")
        values = (*([event.wanted] if event.wanted is not None else []), *event.found)
        if any(not self._revision_of(value) for value in values):
            _refuse("a contract ruling that holds a value at a revision the log does not give")
        self.contract_rulings.setdefault(tested.seq, []).append(event)

    def _revision_of(self, value: ContractValue) -> bool:
        """The node's line at the result is the log's: its last recorded write, or the opening's.

        A person's declared part is written before any role runs, so it is one of those writes.
        """
        return self._bound_revision(value.position.node_id, value.revision)

    def owing_sign_off(self) -> list[str]:
        """The modules, in plan order, whose role owes a sign-off and that merged anything."""
        rules = self.sign_off_rules
        if rules is None:
            return []
        return [
            module
            for module in self.modules()
            if rules.rule_of(self.subtasks[module].plan.assigned_role) is not None
            and self.subtasks[module].plan.module_dir in self.merged_at
        ]

    def sign_offs_of(self, module: str) -> list[RaisedItem]:
        """The sign-off items raised about ``module``, oldest first."""
        return [item for _, item in self.sign_off_lines.values() if item.module == module]

    def sign_offs_open(self) -> list[str]:
        """The modules, in plan order, whose sign-off is owed: the ``sign_off`` precondition open.

        Each one's role owes a person's sign-off and it merged anything, and no approve that acts
        was given on the values its latest item shows (:func:`completion.sign_off_open`).
        """
        return [m for m in self.owing_sign_off() if sign_off_open(self, m) is not None]

    def _sign_off_waits(self) -> bool:
        """In a run that acts, a module whose sign-off is owed and whose latest item is undecided.

        A decision a person can still take would close it. One whose latest item a decision closed
        without signing (a reject, which records only) has ended not complete, and holds no wait;
        nor does one with no item on the record, which no decision can close.
        """
        if not self.acts:
            return False
        for module in self.sign_offs_open():
            raised = self.sign_offs_of(module)
            if raised and self.undecided(raised[-1].item_id):
                return True
        return False

    def follow_ups_decided(self) -> bool:
        """Whether the record says which follow-ups the integration call is owed: each, or none.

        The integration step reads them from the journal: it writes each one owed, or, where a
        sign-off waits and none is, the line that none is (:meth:`no_follow_up_due`).
        """
        written = any(self.followed_now(sub) is not None for sub in self.subtasks.values())
        return written or self.no_follow_up is not None

    def no_follow_up_due(self) -> bool:
        """Whether the integration step, finding no follow-up owed, writes the line that says so.

        Before the call, in a run that acts, while a sign-off item is undecided and the record
        says nothing of the follow-ups: the sign-off's wait comes after them, since they can
        change the values it binds, and replay learns that none is owed only from this line.
        """
        return self.integration is None and self._sign_off_waits() and not self.follow_ups_decided()

    def _no_follow_up(self, event: NoFollowUpOwed) -> None:
        """Take the line that no follow-up is owed: once, where the integration step decides them.

        That is where the next step is the integration call's, the record says nothing of the
        follow-ups yet, and a sign-off waits; anywhere else no step writes it.
        """
        if not self.no_follow_up_due() or self.next_step() != Step(kind="integrate"):
            _refuse(
                "a line that no follow-up is owed comes once, at the integration step, while a "
                "sign-off item is undecided and before any follow-up"
            )
        self.no_follow_up = event

    def sign_off_owed(self, module: str, merged: str) -> bool:
        """Whether the clean merge of ``merged`` owes ``module`` a sign-off item, as the log says.

        Owed where the merge was in the module's own directory, or wrote a node the module's
        latest item binds. A merge can also bind new nodes to it (a cross node it wrote that now
        constrains the module's): the loop raises then too, from the graph, and the line names
        that node, which explains it (:meth:`_signed_off`).
        """
        sub = self.subtasks[merged]
        if sub.plan.module_dir == self.subtasks[module].plan.module_dir:
            return True
        earlier = self.sign_offs_of(module)
        bound = {value.node_id for value in earlier[-1].bound} if earlier else set()
        return bool(bound & set(sub.attempts[-1].applied))

    def revisions_given(self, bound: Iterable[BoundValue]) -> bool:
        """Whether the log gives each bound node at its revision, as a sign-off line binds it."""
        return all(self._bound_revision(value.node_id, value.revision) for value in bound)

    def _bound_revision(self, node_id: str, revision: int) -> bool:
        """A bound node's revision is the log's: its last recorded write, or the opening's."""
        written = self.written.get(node_id)
        if written is not None:
            return revision == written.revision
        landed = [rev for node, _, rev in self.parts_landed if node == node_id]
        if landed:
            return revision == landed[-1]
        return 1 <= revision <= self.base_revision

    def _signed_off(self, event: SignOffsRaised) -> None:
        """Take a clean merge's sign-off line: each item the log owes, and none it cannot explain.

        In plan order, one a module. An item is about a module whose role owes a sign-off and that
        merged anything; it is owed, or the merge wrote a node it binds; it takes the module's next
        id; and each node it binds is at the revision the log gives. Every item the log owes is
        on the line. A module's earlier item that no decision closed is superseded by its new one.
        """
        merge = (event.subtask_id, event.attempt)
        if merge not in (self.sign_off_due, self.sign_off_after):
            _refuse("a sign-off line follows the clean merge it is about, once")
        owing = self.owing_sign_off()
        wrote = set(self.subtasks[event.subtask_id].attempts[-1].applied)
        modules = [item.module for item in event.raised]
        if modules != [m for m in owing if m in modules]:
            _refuse("a sign-off line names modules whose role owes one and that merged, in order")
        for item in event.raised:
            named = {value.node_id for value in item.bound}
            if not (self.sign_off_owed(item.module, event.subtask_id) or wrote & named):
                _refuse(f"a sign-off item for {item.module!r} that no write of the merge explains")
            if not all(self._bound_revision(v.node_id, v.revision) for v in item.bound):
                _refuse("a sign-off item binds a node at a revision the log does not give")
            if item.item_id != self._sign_off_id(event.run_id, item.module):
                _refuse(f"a sign-off item with another id than {item.module!r}'s next")
        missing = [m for m in owing if m not in modules and self.sign_off_owed(m, event.subtask_id)]
        if missing:
            _refuse(f"a merge that owed a sign-off item raised none for {', '.join(missing)}")
        for item in event.raised:
            self._take_sign_off(event, item)
        self.sign_off_due = self.sign_off_after = None

    def _take_sign_off(self, event: SignOffsRaised | SignOffRaisedAgain, item: RaisedItem) -> None:
        """Record a raised item: it supersedes the module's earlier one if none closed it."""
        earlier = self.sign_offs_of(item.module)
        if earlier and self.undecided(earlier[-1].item_id):
            self.superseded[earlier[-1].item_id] = item.item_id
        self.sign_off_lines[item.item_id] = (event, item)
        self.sign_offs[item.item_id] = RaisedSignOff(
            item_id=item.item_id,
            module=item.module,
            values_sha256=item.values_sha256,
            # What its reject does, as the loop listed it: from the record as it stands here.
            reject=sign_off_reject(self, item.module),
        )

    def _raised_again(self, event: SignOffRaisedAgain) -> None:
        """Take a sign-off raised again: on other values than its latest item, where the loop looks.

        The loop reads what a module's sign-off binds from the graph, which replay cannot see,
        straight after each clean merge and before each completion line. So the line comes there
        and nowhere else: after the clean merge it names (its diff, its sign-off line, or another
        line raised again), or where the module's completion line is owed, naming integration's
        merge. It is about a module whose role owes a sign-off and that merged, binds each node
        at the revision the log gives, takes the module's next id, and binds other nodes,
        revisions or values than the module's latest item: on the same ones nothing moved. It
        can only add an item a person must decide, so it never completes or signs anything.
        """
        item, merge = event.raised, (event.subtask_id, event.attempt)
        if item.module not in self.owing_sign_off():
            _refuse("a sign-off raised again for a module whose role owes none, or not merged")
        if event.found == "merge" and merge != self.sign_off_tail:
            _refuse("a sign-off raised again at a merge follows that clean merge, before any line")
        if event.found == "completion":
            integration = self.completion_subtask
            last = self.subtasks[integration].attempts[-1].number if integration else None
            owed = self.next_step() == Step(kind="complete", subtask_id=item.module)
            if not owed or merge != (integration, last):
                _refuse(
                    "a sign-off raised again before a completion comes where that module's "
                    "completion line is owed, naming integration's merge"
                )
        if not self.revisions_given(item.bound):
            _refuse("a sign-off item binds a node at a revision the log does not give")
        if item.item_id != self._sign_off_id(event.run_id, item.module):
            _refuse(f"a sign-off item with another id than {item.module!r}'s next")
        earlier = self.sign_offs_of(item.module)
        if earlier and (earlier[-1].bound, earlier[-1].values_sha256) == (
            item.bound,
            item.values_sha256,
        ):
            _refuse("a sign-off raised again on the values its latest item shows")
        self._take_sign_off(event, item)

    def _sign_off_id(self, run_id: str, module: str) -> str:
        try:
            return sign_off_item_id(run_id, module, len(self.sign_offs_of(module)) + 1)
        except QueueError as exc:
            _refuse(str(exc))

    def _raised(self, event: ContractItemRaised) -> None:
        """Take a contract item: the one the record owes, with the pair's next id."""
        owed = self.owed_item()
        if owed is None:
            _refuse("a contract item where none is owed")
        if event.item_id != self.next_contract_item(owed, event.run_id):
            _refuse("a contract item with another id than its pair's next")
        self.contract_items[event.item_id] = owed

    def owed_completion(self) -> str | None:
        """The module whose completion line the record owes next, if any.

        Once integration's attempt merged and its diff found nothing: the first module, in plan
        order, that the attempt's declaration names, that has no completion line yet, and for
        which every registered precondition holds. A declared module with a precondition open is
        withheld: it is never owed, and the run ends without its line.
        """
        integration = self.completion_subtask
        if integration is None or self.subtasks[integration].status != "done":
            return None
        declared = self.subtasks[integration].attempts[-1].declaration
        if declared is None:
            return None
        return next(
            (
                module
                for module in declared.modules
                if module not in self.completed and not open_preconditions(self, module)
            ),
            None,
        )

    def _complete(self, event: ModuleCompleted) -> None:
        """Take a module's completion line: the one the record owes next, and no other (ARCH-051).

        Integration's attempt that merged, with its diff clean, explains it: that attempt's
        declaration names the module, the module is not complete already, and every registered
        precondition holds for it, asked here as the writer asked it.
        """
        integration = self.completion_subtask
        if integration is None or event.declared_by != integration:
            _refuse("a completion is declared only by the subtask marked as the completion owner's")
        sub = self.subtasks[integration]
        if sub.status != "done":
            _refuse(
                "a completion follows integration's accepted attempt: merged, and its diff clean"
            )
        merged = sub.attempts[-1]
        if event.attempt != merged.number:
            _refuse("a completion names the attempt of integration that merged")
        declared = merged.declaration
        if declared is None or event.subtask_id not in declared.modules:
            _refuse(f"{event.subtask_id!r} is not a module the merged attempt declared complete")
        if event.subtask_id in self.completed:
            _refuse(f"{event.subtask_id!r} is recorded complete once")
        still_open = open_preconditions(self, event.subtask_id)
        if still_open:
            named = "; ".join(f"{name}: {why}" for name, why in still_open)
            _refuse(f"a precondition of completion is open for {event.subtask_id!r}: {named}")
        owed = self.owed_completion()
        if event.subtask_id != owed:
            _refuse(f"{owed!r} is owed its completion line first, in plan order")
        self.completed[event.subtask_id] = event

    @staticmethod
    def _ended_without_merge(now: AttemptState) -> bool:
        return (
            now.rejected is not None
            or now.blocked is not None
            or now.unavailable_final is not None
            or now.queued
        )

    def _ended(self, sub: SubtaskState, now: AttemptState) -> None:
        """The attempt ended without a merge: the escalation question is due.

        A log that names an escalation backend carries the answer on a line of its own,
        which comes next. A log written before the interface existed has no such line; its
        loop sent to a person exactly where the rules do, so the rules' route is taken as
        the answer it would have recorded.
        """
        if now.fix:
            # The fix a person ordered is routed by rule, never asked about: not accepted, the
            # subtask ends; a review that reached no verdict, or a dispute ruled for a person
            # (ARCH-040), goes to the person once more.
            if now.unavailable_final is not None or now.queued:
                now.routed = True
            else:
                sub.ending = "fix_not_accepted"
            return
        if self.escalation_backend is not None:
            return
        state = self._state_of(sub.plan.subtask_id)
        answered = RulesBackend().decide(TO_THE_QUEUE, state)
        basis = route(forced=forced(state), answer=answered.answer, confidence=answered.confidence)
        self._route(sub, now, routed=basis is not None)

    def _state_of(self, subtask_id: str) -> EscalationState:
        try:
            return escalation_state(self, subtask_id)
        except RunStateError as exc:
            _refuse(f"no escalation state can be built here: {exc}")

    def _decided(self, sub: SubtaskState, now: AttemptState, event: EscalationDecided) -> None:
        """Take a decision line: due, about the state the log implies, routed by the rule."""
        if self.escalation_backend is None:
            _refuse("a decision line in a log whose run names no escalation backend")
        due = self._ended_without_merge(now) and now.decided is None and not now.fix
        due = due and not following_up(sub) and not sign_off_fixing(sub)
        self._expect(due and now.cursor in ("decide", "review", "gate"), "an escalation decision")
        decision = event.decision
        if decision.backend_id != self.escalation_backend:
            _refuse("a decision by another backend than the one the run names")
        try:
            row = REGISTER.row(decision.backend_id)
        except EscalationBackendError:
            _refuse("a decision by a backend the register does not name")
        if decision.backend_version != row.version or decision.question != TO_THE_QUEUE:
            _refuse("a decision under another backend version or question")
        if event.state != self._state_of(sub.plan.subtask_id):
            _refuse("a decision about a state the lines before it do not imply")
        if decision.forced != forced(event.state):
            _refuse("a decision whose forced route is not the state's")
        if decision.backend_id == "rules":
            answered = RulesBackend().decide(TO_THE_QUEUE, event.state)
            recorded = BackendAnswer(answer=decision.answer, confidence=decision.confidence)
            if recorded != answered:
                _refuse("a rules decision whose answer is not the rules' own")
        now.decided = event
        self._route(sub, now, routed=decision.routed)

    def _route(self, sub: SubtaskState, now: AttemptState, *, routed: bool) -> None:
        now.routed = routed
        if not routed:
            # Only a rejection with budget left can go on; the forced routes always route.
            sub.next_resolve = after_rejection(now.number, budget=self.repair_budget)

    def _take(self, event: DecisionTaken) -> None:
        """Take a person's decision: held to what the lines before it allow, then acted on."""
        if not at_a_boundary(self.next_step()):
            _refuse("a decision is taken only where no attempt is in progress")
        try:
            require_taken(self, event)
        except ValueError as exc:
            _refuse(str(exc))
        if (
            event.item_id in self.parts_again
            and event.position == "find"
            and self.autonomy != "level5"
        ):
            # Its values are on its nodes: only at level 5 are they taken off for a find.
            _refuse("a part raised again after its values were written is found only at level 5")
        if event.confirmed_by is not None:
            self.confirmed.add(event.item_id)
            self.confirmed_at[event.item_id] = event.seq
        else:
            self.taken[event.item_id] = event
        if event.acts and event.effect == "sign":
            self.signed.append(event.item_id)
        if event.acts and event.effect == "reopen":
            target = self.subtasks.get(event.reopens or "")
            # An older record can end at a reopen of a module whose last attempt never merged: the
            # run stopped there, unable to reopen it. It is read as a decision that acts on nothing.
            if target is not None and reopenable(target):
                self.pending_reopen = event
            return
        if not event.acts or event.subtask_id is None:
            return
        sub = self.subtasks[event.subtask_id]
        now = sub.attempts[-1]
        if self._design_incomplete():
            # The design changes again: integration is judged once more when it is complete.
            self.integration = None
        if event.effect != "end_subtask" and event.subtask_id in self.integrated():
            # The subtask goes back to work and may merge now, sizing's closing pass among them:
            # a line that no follow-up is owed was read without that merge and says nothing of it,
            # so the integration step decides the follow-ups again.
            self.no_follow_up = None
        sub.status = "active"
        self._ledger(sub.plan.subtask_id, person_decision=event.verb, queue_item=event.item_id)
        if event.effect == "merge":
            now.approved = event
            now.cursor = "decide"
            return
        if event.effect == "resize":
            sub.status = "waiting"
            now.resized = event
            sub.chosen += values_chosen(sub, event.item_id)
            return
        now.person_rejected = event
        if event.effect == "retry":
            sub.next_resolve = after_rejection(now.number, budget=self.repair_budget)
        elif event.effect == "fix":
            sub.next_resolve = now.number + 1
            sub.fix_next = True
        else:
            sub.ending = "person"

    def _reopen(self, event: SubtaskReopened) -> None:
        """Take a reopen: the one the taken decision before it ordered, of the record's merge.

        The subtask takes its next attempt, or its one fix after its last, in a fresh worktree;
        its earlier merge stays on the record. A reopen a sign-off item's reject ordered is the
        module's one fix after a rejected sign-off, outside its repair budget, and never the one
        fix a blocked review orders.
        """
        if event.cause is not None:
            self._follow_up(event)
            return
        pending = self.pending_reopen
        if pending is None:
            _refuse("a reopen that no taken decision explains")
        if (event.subtask_id, event.item_id, event.shown_sha256) != (
            pending.reopens,
            pending.item_id,
            pending.shown_sha256,
        ):
            _refuse("a reopen of another subtask, item or view than its decision's")
        sub = self.subtasks[event.subtask_id]
        last = sub.attempts[-1] if sub.attempts else None
        if sub.status != "done" or last is None or last.merged is None:
            _refuse("a reopen of a subtask that is not merged")
        if event.merge_commit != last.merged.merge_commit:
            _refuse("a reopen of another commit than the subtask's last merge")
        if event.attempt != last.number + 1:
            _refuse("a reopen at another attempt than the subtask's next")
        # Every other item on a pair of the reopened module said what this reopen changes.
        for item_id, tested in self.contract_items.items():
            pair = tested.result.pair
            sides = (pair.producer.subtask_id, pair.consumer.subtask_id)
            if item_id != pending.item_id and event.subtask_id in sides and self.undecided(item_id):
                self.superseded[item_id] = pending.item_id
        sub.status = "active"
        sub.next_resolve = event.attempt
        self.worktrees_handled.discard(event.subtask_id)
        sub.reopens += 1
        if event.item_id in self.sign_offs:
            sub.sign_off_fixed = event
        else:
            sub.fix_next = last.number == self.repair_budget
            sub.reopened = event
        self._ledger(event.subtask_id, reset=True, reopened_by=event.item_id)
        self.pending_reopen = None

    def _follow_up(self, event: SubtaskReopened) -> None:
        """Take a follow-up: of a domain module that merged, owed once the closing pass merged.

        Only before the integration call, under a gate that runs, with no decision's reopen
        pending, and all of a run's follow-ups together, before any of their attempts begins:
        one round. What the edges are is held to the journal by the loop, which can read it.
        """
        closing = self.closing_pass()
        sub = self.subtasks.get(event.subtask_id)
        last = sub.attempts[-1] if sub is not None and sub.attempts else None
        taken = [s for s in self.subtasks.values() if self.followed_now(s) is not None]
        if closing is None or self.subtasks[closing].status != "done":
            _refuse("a follow-up is owed only after sizing's closing pass merged")
        if self.integration is not None or event.gate_mode == "off" or self.pending_reopen:
            _refuse("a follow-up comes before the integration call, under a gate that runs")
        if sub is not None and self.followed_now(sub) is not None:
            _refuse("a module is followed up once")
        if self.no_follow_up is not None:
            _refuse("no follow-up comes after the line that none is owed")
        directory = self.subtasks[closing].plan.module_dir
        if (
            sub is None
            or event.subtask_id not in self.integrated()
            or sub.plan.module_dir == directory
            or sub.status != "done"
            or last is None
            or last.merged is None
        ):
            _refuse("a follow-up reopens a domain module that merged, never sizing's")
        if any(a.fix for a in sub.attempts):  # a fix is always the subtask's last attempt
            _refuse("a module that merged on its fix has no attempt left to follow up")
        if any(s.attempts[-1].number >= (s.followed_up or event).attempt for s in taken):
            _refuse("every follow-up is written together, before any of their attempts begins")
        if event.merge_commit != last.merged.merge_commit or event.attempt != last.number + 1:
            _refuse("a follow-up reopens the subtask's last merge at its next attempt")
        sub.status = "active"
        sub.next_resolve = event.attempt
        self.worktrees_handled.discard(event.subtask_id)
        sub.reopens += 1
        sub.followed_up = event
        self._ledger(event.subtask_id, reset=True, reopened_by=event.cause)

    # -- a person's restart of a module ---------------------------------------------------------

    def followed_now(self, sub: SubtaskState) -> SubtaskReopened | None:
        """The follow-up the current closing pass owed ``sub``, once taken; ``None`` before.

        A follow-up written before the last restart followed a closing pass that restart
        superseded: the successor's follow-ups are a round of their own.
        """
        taken = sub.followed_up
        return taken if taken is not None and taken.seq > self.follow_up_scope else None

    def issued_commit(self, subtask_id: str) -> str | None:
        """The commit that issued ``subtask_id``'s specification, where a restart issued it."""
        line = self.subtasks[subtask_id].issued_by
        return line.commit if line is not None else None

    def _restart(self, event: SubtaskRestarted) -> None:
        """Take a person's restart of a module that ended without a merge (restart_rules).

        The line names exactly what the rules replace and close; every name is held to them, and
        nothing of the record it supersedes is forgotten.
        """
        why = restart_rules.refusal(self, event.subtask_id)
        if why is not None:
            _refuse(f"a restart of {event.subtask_id} is refused: {why}")
        passes = restart_rules.passes(self)
        if tuple(one.subtask_id for one in event.superseded) != tuple(passes):
            _refuse("a restart supersedes exactly the closing pass and integration's subtask")
        replaced = {event.subtask_id, *passes}
        where = restart_rules.place_refusal(self, event.subtask_id)
        if where is not None:
            _refuse(f"a restart of {event.subtask_id} is refused: {where}")
        if event.number != restart_rules.taken(self, event.subtask_id) + 1:
            _refuse("a restart's number is its place in its module's chain")
        minted = [
            (event.subtask_id, event.successor, event.spec_path),
            *((one.subtask_id, one.successor, one.spec_path) for one in event.superseded),
        ]
        names = [new for _, new, _ in minted]
        if len(set(names)) != len(names):
            _refuse("a restart mints a distinct id for each successor")
        for old, new, spec_path in minted:
            if len(new) > PLANNED_ID_MAX_LENGTH or not SUBTASK_PATTERN.fullmatch(new):
                _refuse(f"a successor id the harness's name pattern refuses: {new[:80]!r}")
            if new in self.subtasks:
                _refuse(f"a successor id already planned: {new!r}")
            sibling = PurePosixPath(self.subtasks[old].plan.spec_path).parent / f"{new}.md"
            if spec_path != str(sibling):
                _refuse("a successor's specification sits beside its predecessor's, named by id")
        if event.parent != self.run_head:
            _refuse("a restart's commit is made on the run branch's head as the record gives it")
        if event.holds_closed != restart_rules.holds_to_close(self, replaced):
            _refuse("a restart closes exactly the open holds of the subtasks it replaces")
        if event.integration_reset != (self.integration is not None):
            _refuse("a restart takes back the integration call exactly where one is on the record")
        if event.replanned is not None:
            made = self.restart_replans.get(event.replanned)
            if (
                made is None
                or (made.subtask_id, made.number) != (event.subtask_id, event.number)
                or made.spec is None
                or (made.by, made.note_sha256) != (event.by, event.note_sha256)
            ):
                _refuse(
                    "a restart names the re-plan of its own restart, one that gave an answer, "
                    "made for the same change by the same person"
                )
        for old, new, spec_path in minted:
            self._supersede(old, new, spec_path, event)
        renamed = {old: new for old, new, _ in minted}
        if self.contract_pairs is not None:
            self.contract_pairs = tuple(_repointed(pair, renamed) for pair in self.contract_pairs)
        if self.design_pairs is not None:
            self.design_pairs = tuple(
                pair.model_copy(
                    update={
                        "designer": renamed.get(pair.designer, pair.designer),
                        "builder": renamed.get(pair.builder, pair.builder),
                    }
                )
                for pair in self.design_pairs
            )
        for hold in event.holds_closed:
            if hold.wait == "builder":
                del self.design_waits.open[(hold.subtask_id, hold.on)]
            else:
                del self.producer_waits.open[(hold.subtask_id, hold.on)]
        self.integration = None
        self.no_follow_up = None
        self.follow_up_scope = event.seq
        self.run_head = event.commit

    def _replanned(self, event: RestartReplanned) -> None:
        """Take the one model call a person's restart of a module may make (``replan``).

        Only where the restart it serves may stand now, under the run's allowance and the same
        rules (restart_rules), for that restart's number; once per restart of a module, whatever
        it answered; and with the call's own tokens just before it, under its session and no
        other, which spent nowhere else in the log. A call that gave no answer may have spent
        nothing. Other token lines of a decomposition session stay as they were read.
        """
        why = restart_rules.refusal(self, event.subtask_id)
        if why is not None:
            _refuse(f"a re-plan of {event.subtask_id} is refused: {why}")
        where = restart_rules.place_refusal(self, event.subtask_id)
        if where is not None:
            _refuse(f"a re-plan of {event.subtask_id} is refused: {where}")
        if event.number != restart_rules.taken(self, event.subtask_id) + 1:
            _refuse("a re-plan's number is the place of the restart it serves in its chain")
        if any(
            (made.subtask_id, made.number) == (event.subtask_id, event.number)
            for made in self.restart_replans.values()
        ):
            _refuse("a restart of a module is re-planned once, whatever the call answered")
        own = f"decomposition:{event.session_id}"
        before = self.tokens_before
        if any(one != own for one in before) or self.call_lines.get(own, 0) != len(before):
            _refuse("a re-plan's session spends just before its line, and nowhere else")
        if event.spec is not None and not before:
            _refuse("a re-plan that answered follows the tokens its call spent")
        self.restart_replans[event.seq] = event

    def _supersede(self, old_id: str, new_id: str, spec_path: str, event: SubtaskRestarted) -> None:
        """Put ``new_id`` in ``old_id``'s place: its role, directory and place in the order."""
        old = self.subtasks[old_id]
        plan = old.plan.model_copy(update={"subtask_id": new_id, "spec_path": spec_path})
        self.subtasks[new_id] = SubtaskState(
            plan=plan,
            predecessor=old_id,
            issued_by=event,
            earlier_reviews=(*old.earlier_reviews, *old.reviews),
            earlier_rounds=(*old.earlier_rounds, old_id),
        )
        old.ended_as, old.status, old.successor = old.status, "superseded", new_id
        self.order[self.order.index(old_id)] = new_id
        if old_id == self.completion_subtask:
            self.completion_subtask = new_id
        self._ledger(new_id, attempt_count=0)

    def _contract_item_open(self) -> bool:
        """In a run that acts, a failed contract's item no decision has closed yet."""
        return self.acts and any(self.undecided(item) for item in self.contract_items)

    def _design_incomplete(self) -> bool:
        """Whether the call on the record skipped a design a decision can still complete.

        A design found incomplete; or, under ``off``, where the skip line is written whether or
        not every subtask merged, a design with a subtask but integration's that did not. Never
        a design every other subtask merged: a decision then acts on integration's own subtask,
        and the design it reads is the one the call already let it run on.
        """
        skipped = self.integration
        if not isinstance(skipped, IntegrationGateSkipped):
            return False
        if skipped.reason == "not_all_merged":
            return True
        return skipped.reason == "gate_mode=off" and any(
            self.subtasks[s].status != "done" for s in self.integrated()
        )

    def _back(self, sub: SubtaskState, event: AttemptReturned | SubtaskRejected) -> None:
        """A waiting subtask's attempt returns once the closing pass merged, or ends once it ended.

        Once, for the attempt that waits and the item its resize was chosen on. The return takes
        the attempt back to its completed session: what it did after that is judged again.
        """
        if sub.status != "waiting":
            _refuse("only a waiting subtask returns to the gate, or ends with the closing pass")
        now = sub.attempts[-1]
        closing = self.subtasks[self.closing_pass() or sub.plan.subtask_id].status
        item = now.resized.item_id if now.resized is not None else None
        if isinstance(event, SubtaskRejected):
            ended = event.by == "closing_pass" and closing in ("rejected", "removed")
            if not ended or (event.attempt, event.item_id) != (now.number, item):
                _refuse("a waiting subtask ends only with the closing pass, naming its item")
            sub.status = "rejected"
            return
        if closing != "done" or (event.attempt, event.item_id) != (now.number, item):
            _refuse("an attempt returns once the closing pass merged, for the item that resized it")
        sub.status = "active"
        now.restart("spawn")
        now.routed = now.decided = None
        sub.next_resolve = None
        self._ledger(sub.plan.subtask_id, gate_result=None, review_result=None)

    def closing_pass(self) -> str | None:
        """Sizing's closing pass: the subtask planned in a module directory an earlier one holds.

        ``None`` with none planned, or with more than one, where no one of them carries a choice.
        """
        seen: set[str] = set()
        found: list[str] = []
        for subtask_id in self.integrated():
            directory = self.subtasks[subtask_id].plan.module_dir
            if directory in seen:
                found.append(subtask_id)
            seen.add(directory)
        return found[0] if len(found) == 1 else None

    def _waits(self, subtask_id: str) -> bool:
        """The closing pass waits, in a run that acts, before its first attempt, for every item.

        Every arbitration or contract item without a decision taken, or with one held for the
        operator's confirmation and not yet confirmed.
        """
        if not self.acts or subtask_id != self.closing_pass():
            return False
        if self._contract_item_open():
            return True
        for sub in self.subtasks.values():
            if sub.status != "escalated" or not sub.attempts or not sub.attempts[-1].queued:
                continue
            taken = self.taken.get(sub.queue_item or "")
            if taken is None or (
                taken.why_not == "held_os_layer_off" and taken.item_id not in self.confirmed
            ):
                return True
        return False

    def waiting_values(self) -> list[ChosenValue]:
        """The values every waiting subtask's resize carries to the closing pass, in plan order."""
        return [
            value
            for s in self.order
            if self.subtasks[s].status == "waiting"
            for value in self.subtasks[s].chosen
        ]

    def chosen_holds(self, subtask_id: str, disputed: QuantityRef, held: Held) -> bool:
        """A person's resize chose ``disputed``'s value, and the dispute and the graph hold it.

        The value exactly, the unit by the gate parser's items.
        """
        return any(
            (value.position.node_id, value.position.name) == (disputed.node_id, disputed.name)
            and same_value(value.position, disputed)
            and same_value(value.position, held.position)
            for value in self.subtasks[subtask_id].chosen
        )

    def ruled_before(self, subtask_id: str, position: QuantityRef) -> bool:
        """Whether an earlier attempt's dispute of the quantity was ruled, by more than the gate."""
        here = (position.node_id, position.name)
        return any(
            (line.conflict.node_id, line.conflict.quantity) == here and line.level != NOT_COUNTED
            for attempt in self.subtasks[subtask_id].attempts[:-1]
            for line in attempt.arbitrations
        )

    def withdraws(self, subtask_id: str, position: QuantityRef, reason: str, held: Held) -> bool:
        """Whether the dispute the attempt in progress holds is one its role took back.

        No tool of a session deletes a dispute's file, so it is taken back by writing it again
        with the value the graph holds. In order:

        1. A person's choice of the value stands and is ruled as one: no withdrawal.
        2. No earlier attempt's dispute of the quantity was ruled: no withdrawal, so a first
           worry about the graph's own value is never lost. A dispute the gate decided was never
           weighed, and does not count.
        3. The dispute states the value the graph holds: withdrawn.
        4. The file is as the last word on the quantity left it, a withdrawal: withdrawn still,
           though sizing has written another value since.
        """
        if self.chosen_holds(subtask_id, position, held):
            return False
        if not self.ruled_before(subtask_id, position):
            return False
        here = (position.node_id, position.name)
        earlier = self.subtasks[subtask_id].attempts[:-1]
        if same_value(position, held.position):
            return True
        last: DisputeRecorded | Withdrawn | None = None
        for attempt in earlier:
            said: list[DisputeRecorded | Withdrawn] = [*attempt.disputes]
            said += attempt.changes.withdrawn if attempt.changes is not None else ()
            for one in said:
                if (one.position.node_id, one.position.name) == here:
                    last = one
        return isinstance(last, Withdrawn) and (last.position, last.reason) == (position, reason)

    def withdrawn(self, subtask_id: str) -> tuple[DisputeWithdrawn, ...]:
        """Each quantity the subtask's last word on is a withdrawal, sorted, for its reviewer.

        The dispute shown is the latest ruled one that held another value than the graph did
        then, so the reviewer sees what was wanted; where none did, the latest ruled one.
        ``held`` is the graph's value as the last withdrawal read it.
        """
        back: dict[tuple[str, str], Held] = {}
        ruled: dict[tuple[str, str], list[tuple[bool, int, QuantityRef]]] = {}
        for attempt in self.subtasks[subtask_id].attempts:
            for one in attempt.changes.withdrawn if attempt.changes is not None else ():
                back[(one.position.node_id, one.position.name)] = one.held
            for dispute in attempt.disputes:
                back.pop((dispute.position.node_id, dispute.position.name), None)
            for dispute, ruling in zip(attempt.disputes, attempt.arbitrations, strict=False):
                position = dispute.position
                other = not same_value(position, ruling.held.position)
                ruled.setdefault((position.node_id, position.name), []).append(
                    (other, attempt.number, position)
                )
        found = []
        for key, held in sorted(back.items(), key=lambda item: item[0]):
            _, number, disputed = max(ruled[key], key=lambda entry: entry[:2])
            found.append(DisputeWithdrawn(attempt=number, disputed=disputed, held=held.position))
        return tuple(found)

    def _integrate(
        self, event: IntegrationGateRan | IntegrationGateSkipped | IntegrationEscalated
    ) -> None:
        """The integration call: once, after every planned subtask but integration's is resolved."""
        if isinstance(event, IntegrationEscalated):
            ran = self.integration
            blocked = (
                isinstance(ran, IntegrationGateRan)
                and ran.result.verdict == "fail"
                and ran.result.mode == "on"
            )
            if not blocked or self.integration_escalated is not None:
                _refuse("an integration escalation without a blocking integration failure")
            self.integration_escalated = event
            return
        if self.integration is not None:
            _refuse("the integration call is made once")
        if self._contract_item_open():
            _refuse("the integration call waits while a contract item is undecided")
        if self._sign_off_waits():
            _refuse("the integration call waits while a sign-off item is undecided")
        skip = event if isinstance(event, IntegrationGateSkipped) else None
        skips = skip is not None and skip.reason == "plan_rejected"
        if skips or self.plan_rejected is not None:
            if not (skip and skips and self.plan_rejected and skip.subtasks == self.planned()):
                _refuse(
                    "a rejected plan's integration call, and only its, is skipped as plan_rejected "
                    "after its rejection, naming every planned subtask"
                )
            self.integration = event
            return
        order = self.integrated()
        # A builder whose designer can no longer merge is held for good: unmerged, as one ended.
        unresolved = [
            s
            for s in order
            if self.subtasks[s].status in ("planned", "active") and not held_for_good(self, s)
        ]
        if unresolved:
            _refuse(f"integration before every planned subtask is merged or queued: {unresolved}")
        not_merged = tuple(s for s in order if self.subtasks[s].status != "done")
        if isinstance(event, IntegrationGateRan) and not_merged:
            _refuse("the integration gate ran on a design with subtasks that did not merge")
        if isinstance(event, IntegrationGateRan) and not order:
            _refuse("the integration gate ran on a run that planned nothing")
        if isinstance(event, IntegrationGateSkipped):
            if event.reason == "not_all_merged" and event.subtasks != not_merged:
                _refuse("an incomplete design names exactly the subtasks that did not merge")
            if event.reason == "nothing_planned" and order:
                _refuse("integration skipped as nothing planned in a run that planned subtasks")
        self.integration = event

    def _judged_earlier(self, sub: SubtaskState, now: AttemptState, event: ReviewRan) -> None:
        """A review names only earlier attempts of its subtask no review had judged, in order.

        And only those its own answers bear out: every hit it was shown of such an attempt
        confirmed or dismissed by an answer naming the attempt, and no answer naming it to a
        hit it was not shown. A line written before records neither, and names none.
        """
        named = list(event.judged_earlier)
        earlier = {a.number for a in sub.attempts if a.number < now.number} - sub.judged()
        shown = {hit.attempt for hit in event.earlier_hits}
        if named != sorted(set(named)) or not set(named) | shown <= earlier:
            _refuse(
                "a review line names as judged only earlier attempts of its subtask that no "
                "review had judged, each once and in order"
            )
        if tuple(named) != judged_attempts(event.earlier_hits, event.result.indicators):
            _refuse(
                "a review line names as judged exactly the earlier attempts whose hits it was "
                "shown its answers confirmed or dismissed, and no other"
            )

    def _expect(self, condition: bool, what: str) -> None:
        if not condition:
            _refuse(f"{what} cannot come at this point of the attempt")

    def _resolve(self, sub: SubtaskState, attempt: int) -> None:
        if sub.plan.subtask_id == self.completion_subtask and not self.integration_may_run():
            _refuse(
                "integration's subtask is dispatched only after the system gate passed or "
                "observed, or after the gate was off and every other subtask merged"
            )
        if sub.status not in ("planned", "active") or sub.next_resolve != attempt:
            _refuse(f"attempt {attempt} of {sub.plan.subtask_id!r} cannot start now")
        if sub.status == "planned" and self._waits(sub.plan.subtask_id):
            _refuse(
                "sizing's closing pass waits while a dispute's or a contract's item is undecided"
            )
        due = dispatch_due(self, sub.plan.subtask_id)
        if due and (held := restart_rules.held_dispatch(self, sub.plan.subtask_id)):
            _refuse(held)
        if due and (held := held_dispatch(self, sub.plan.subtask_id)):
            _refuse(held)
        if due and (held := closing_wait.held_dispatch(self, sub.plan.subtask_id)):
            _refuse(held)
        if due and (held := design_wait.held_dispatch(self, sub.plan.subtask_id)):
            _refuse(held)
        if not sub.attempts or sub.attempts[-1].number != attempt:
            if attempt > attempt_limit(self.repair_budget):
                _refuse("an attempt past the last number the run's repair budget allows")
            if any(a.fix for a in sub.attempts):
                _refuse("the fix a person ordered is a subtask's last attempt")
            if (
                attempt > self.repair_budget
                and not sub.fix_next
                and not following_up(sub, attempt)
                and not sign_off_fixing(sub, attempt)
            ):
                _refuse("an attempt past the repair budget is only the fix a person ordered")
            sub.attempts.append(AttemptState(number=attempt, fix=sub.fix_next))
            sub.fix_next = False
            self._ledger(sub.plan.subtask_id, attempt_count=attempt, reset=True)
        sub.status = "active"
        sub.next_resolve = None
        sub.attempts[-1].restart("resolve")

    def _enter(self, now: AttemptState, stage: Stage) -> None:
        session_ok = now.session is not None and now.session.outcome == "completed"
        # Nothing past the gate line until every dispute of the attempt is ruled (ARCH-040).
        ruled = now.cursor != "gate" or len(now.arbitrations) == len(now.disputes)
        allowed = {
            "spawn": now.cursor == "resolve",
            "verify_reading": now.cursor == "spawn" and session_ok,
            "implement": now.cursor == "verify_reading"
            and now.session is not None
            and now.session.reading_verified,
            "gate": now.cursor == "implement"
            and now.changes is not None
            and now.changes.refused_by is None,
            "review": now.cursor == "gate"
            and self._gate_allows_review(now)
            and not any(line.level not in ("gate", "person") for line in now.arbitrations)
            and ruled,
            "decide": now.cursor != "decide"
            and (self.rejection_basis(now) is not None or self.mergeable(now))
            and ruled,
            "diff": now.cursor == "decide" and now.merged is not None,
        }
        if not allowed.get(stage, False) or (now.rejected is not None and now.approved is None):
            _refuse(f"stage {stage!r} cannot follow {now.cursor!r}")
        now.cursor = stage

    def _require_arm_s_rubric(self, event: ReviewRan) -> None:
        """A review line judged with the rubric the run's arm names: generalist under generalist.

        Under ``paired`` a line that names no rubric reads as paired, as every line written
        before rubrics were named did.
        """
        kind = event.result.rubric_kind
        wanted = "generalist" if self.reviewers == "generalist" else "paired"
        if (kind or "paired") != wanted:
            named = kind or "unnamed"
            _refuse(f"a review judged with a {named} rubric under reviewers: {self.reviewers}")

    def _gate_allows_review(self, now: AttemptState) -> bool:
        if isinstance(now.gate, GateSkipped):
            return True
        if isinstance(now.gate, GateRan):
            return now.gate.result.verdict == "pass" or now.gate.result.mode == "observe"
        return False

    def limit_reached(self, now: AttemptState) -> bool:
        """Whether the attempt's session met its own limit, in a run where that spends it."""
        session = now.session
        return self.limit_spends and session is not None and session.cause in OWN_LIMITS

    def rejection_basis(self, now: AttemptState) -> FindingSource | None:
        """What would reject the attempt at its current stage, if anything."""
        if now.merged is not None or now.cursor == "decide" and now.rejected is not None:
            return None
        if self.limit_reached(now):
            return "session_limit"
        cursor = now.cursor if now.cursor != "decide" else self._decided_from(now)
        if cursor == "verify_reading" and now.session and not now.session.reading_verified:
            return "reading"
        if cursor == "implement" and now.changes is not None and now.changes.refused_by:
            return now.changes.refused_by
        gate = now.gate
        if cursor == "gate":
            ran = isinstance(gate, GateRan) and gate.result.mode == "on"
            refused = ran and isinstance(gate, GateRan) and gate.result.verdict == "fail"
            return "gate" if refused else self._arbitrated_basis(now)
        if cursor == "review" and now.review and now.review.result.verdict == "fail":
            return "review"
        return None

    def _decided_from(self, now: AttemptState) -> Stage | None:
        """The last stage whose outcome the decision was taken on."""
        done: list[tuple[Stage, object]] = [
            ("review", now.review or now.skipped),
            ("gate", now.gate),
            ("implement", now.changes),
            ("verify_reading", now.session),
        ]
        return next((stage for stage, outcome in done if outcome is not None), None)

    def mergeable(self, now: AttemptState) -> bool:
        """The attempt passed review, or a person approved it, after a gate result that merges.

        A person's approve overrides the reviewer and nothing else (ARCH-133): the gate result
        must still be one the run's mode merges.
        """
        reviewed = now.review is not None and now.review.result.verdict == "pass"
        # Under reviewers: off the skipped line stands where a pass would: the gate's result
        # alone decides, and the gate condition below is the same for every value.
        reviewed = reviewed or (now.skipped is not None and self.reviewers == "off")
        return (
            (reviewed or now.approved is not None)
            and now.merged is None
            and self._gate_allows_review(now)
        )

    def _resume(self, sub: SubtaskState, now: AttemptState, point: str) -> None:
        if self._ended_without_merge(now):
            # An attempt that ended without a merge is never taken over: what follows it is
            # its escalation decision and the route that decision gives. A resume there would
            # restart the attempt and drop a decision that is due, or one already recorded.
            _refuse("an attempt that ended without a merge is not resumed; it is decided")
        if self.halted is not None and not self.halt_resumable():
            _refuse(f"a run halted for {self.halted.reason} is not resumed by the loop")
        if self.halted is not None:
            self.halted = None
            now.retries_done = 0
        self.open_incidents, self.ruled = [], None
        if point != self.resume_point(now):
            _refuse(f"the attempt resumes at {self.resume_point(now)!r}, not {point!r}")
        # A resume follows the journal check, which has recorded a pending write
        # that landed and found none that did not; what is still pending never ran.
        now.pending = None
        if point == "resolve":
            now.restart(None)
            sub.next_resolve = now.number
        elif point == "verify_reading":
            now.restart("spawn")
        else:
            now.cursor, now.diff = "decide", None

    def halted_at_a_sign_off_line(self) -> tuple[str, int] | None:
        """The clean merge a resumable halt came after, before its sign-off line, if any.

        After a clean merge's diff its sign-off line is owed (``sign_off_due``), or asked of the
        graph (``sign_off_after``); a halt can land in between, and then no attempt is in
        progress for a resume to take over. A resume there names that merge at its diff, and
        the line comes next, so the run neither stays halted with nothing for a person to do
        nor loses a raise only the graph owes.
        """
        if self.halted is None or not self.halt_resumable() or self.interrupted() is not None:
            return None
        return self.sign_off_due or self.sign_off_after

    def _resumes_a_sign_off_line(self, event: Resumed) -> bool:
        """Take a resume that names a clean merge whose sign-off line a halt came before.

        Only where :meth:`halted_at_a_sign_off_line` gives that merge, at its diff: it lifts the
        halt and keeps what owes the line. Any other resume of a merged subtask is not one, and
        is refused where a resume of an attempt in progress is held.
        """
        merge = (event.subtask_id, event.attempt)
        if merge not in (self.sign_off_due, self.sign_off_after):
            return False
        if self.subtasks[event.subtask_id].status != "done":
            return False
        if self.halted_at_a_sign_off_line() != merge or event.point != "diff":
            _refuse(
                "a resume of a merged attempt comes only after a halt a resume continues from, "
                "between its clean diff and its sign-off line, at its diff"
            )
        self.halted = None
        self.open_incidents, self.ruled = [], None
        return True

    def halt_resumable(self) -> bool:
        """Whether the run's halt is one a resume continues from.

        One the loop's schedule names (:data:`RESUMABLE_HALTS`), or an incident a person has
        resolved on the record since it (:class:`IncidentResolved`).
        """
        halted = self.halted
        if halted is None or halted.reason in RESUMABLE_HALTS:
            return True
        if halted.reason != "incident":
            return False
        return any(
            line is not None and line.seq > halted.seq
            for line in (self.resolved, self.account_resolved)
        )

    def _account_resolved(self, event: AccountResolved) -> None:
        """Take a person's resolution of a lone ``account_unreconciled`` halt, once.

        Bound to the incident: the same subtask, and the very figures it carries, its words the
        ones those figures give (``accounting.unreconciled_words``). A token line of the
        difference, marked ``unreconciled`` and under the incident's attribution, comes first.
        """
        halted, incident = self.halted, self.incident
        lone = (
            halted is not None
            and halted.reason == "incident"
            and incident is not None
            and self.open_incidents == [incident]
            and incident.cause == "account_unreconciled"
            and incident.subtask_id == event.subtask_id
            and incident.account == event.account
            and incident.detail == unreconciled_words(event.account)
            and event.account.seal_sha256 is not None
            and not self.halt_resumable()
        )
        if not lone:
            _refuse("a person resolves the halt of one unreconciled account, once, by its figures")
        # Right after the line that settles the difference, as the resolution writes it: under the
        # incident's attribution, with exactly the usage its figures give. A process killed between
        # the two leaves the line, and the next resolution writes it again before its own line.
        line = self.last_line
        settled = (
            isinstance(line, TokensUsed)
            and line.message_id == UNRECONCILED_LINE
            and line.unreconciled
            and line.attribution == event.account.attribution
            and line.usage == event.account.settling()
        )
        if not settled:
            _refuse("a resolution of an account follows the line that settles its difference")
        self.account_resolved = event
        if self.design_review is not None and not any(s.attempts for s in self.subtasks.values()):
            # The plan's review's account, before anything was dispatched: a resume names an
            # attempt it takes over, and there is none, so the resolution itself ends the halt.
            self.halted = None
            self.open_incidents, self.ruled = [], None

    def _incident_resolved(self, event: IncidentResolved) -> None:
        """Take a resolution: from the baseline as it stands, of the one change it names.

        The rule's, while the run goes on and the session it judged has not yet ended; a
        person's, after the halt of a lone ``managed_settings_changed`` incident, naming the
        session that saw it and the limits it received (:meth:`limits_seen`). Either moves the
        baseline. Or a person's, after the halt of a lone ``start_unrecorded`` incident, naming
        its session (:meth:`start_unrecorded`), which moves nothing.
        """
        if event.old_sha256 != self.policy_baseline:
            _refuse("a resolution starts from the run's policy limits as they stand")
        sub = self.subtasks.get(event.subtask_id or "")
        now = sub.attempts[-1] if sub is not None and sub.attempts else None
        if event.rule:
            running = self.halted is None and self.findings is None and self.owed_halt() is None
            ending = now is not None and now.cursor == "spawn" and now.session is None
            if not running or not ending or self.ruled is not None:
                _refuse("the rule resolves a running session's change, before its end line")
            self.ruled = event
        else:
            halted, incident = self.halted, self.incident
            lone = (
                halted is not None
                and halted.reason == "incident"
                and incident is not None
                and self.open_incidents == [incident]
                and incident.cause == event.cause
                and incident.subtask_id == event.subtask_id
                and (self.resolved is None or self.resolved.seq < halted.seq)
            )
            if not lone:
                _refuse("a person resolves the halt of one incident the command takes, once")
            if event.cause == "start_unrecorded":
                if self.start_unrecorded() != event.session_id:
                    _refuse("a release names the session whose start was not recorded")
            elif self.limits_seen() != (event.session_id, event.new_sha256):
                _refuse("a resolution names the session that saw the change, and its limits")
            self.resolved = event
        self.policy_baseline = event.new_sha256

    def limits_seen(self) -> tuple[str, str | None] | None:
        """The session and the limits the run's last incident is about, or ``None``.

        ``None`` unless the incident says exactly the change to those limits, so other managed
        settings, another catalog or other flags beside it are never taken for it. Where its line
        names who saw the change (``limits``), that is the session; a role session's end line,
        where one came, must show the same limits, and a process that stopped before that line
        leaves none. A line from before the field is held to the session's end line alone, so a
        review's or a left-over session's change on such a line is none.
        """
        incident = self.incident
        if incident is None or incident.cause != "managed_settings_changed":
            return None
        sub = self.subtasks.get(incident.subtask_id or "")
        ended = sub.attempts[-1].session if sub is not None and sub.attempts else None
        shown = None if ended is None else (ended.session_id, ended.policy_limits_sha256)
        seen = incident.limits
        if seen is None:
            words = None if shown is None else policy_limits_change(self.policy_baseline, shown[1])
            return shown if words is not None and incident.detail == words else None
        named = (seen.session_id, seen.new_sha256)
        if seen.kind == "session" and shown is not None and shown != named:
            return None
        return named if incident.detail == seen.words(self.policy_baseline) else None

    def start_unrecorded(self) -> str | None:
        """The session the run's last incident says was stopped before its first hook, or ``None``.

        Only one the record shows spawned while the OS layer was present, and only where the
        incident says exactly that (:func:`start_unrecorded_words`).
        """
        incident = self.incident
        if incident is None or incident.cause != "start_unrecorded":
            return None
        return next(
            (s for s in self.spawned_layered if incident.detail == start_unrecorded_words(s)), None
        )

    def _limits_held(self, event: SessionEnded) -> None:
        """Refuse a session end under other limits than the baseline, with nothing recorded for it.

        Its change is the rule's resolution just before it, or the incident the loop records
        first and halts on. A session no model answered before it ended left limits unjudged.
        Runs recorded before 12.11.2026 hold the end first and its incident straight after it;
        :func:`replay`, which has the whole log, names those ends.
        """
        ruled, self.ruled = self.ruled, None
        if ruled is not None and (
            ruled.session_id != event.session_id or ruled.new_sha256 != event.policy_limits_sha256
        ):
            _refuse("the rule's resolution names the session that ends next, and its limits")
        if (
            event.policy_limits_unjudged is None
            and event.policy_limits_sha256 != self.policy_baseline
            and event.seq not in self.ends_explained
            and self.findings is None
            and self.owed_halt() is None
        ):
            _refuse(
                "a session ended under other policy limits, and no incident or resolution says so"
            )

    def resume_point(self, now: AttemptState) -> Literal["resolve", "verify_reading", "diff"]:
        """The checkpoint an interrupted attempt restarts from."""
        if now.merged is not None:
            return "diff"
        if now.session is not None and now.session.outcome == "completed":
            return "verify_reading"
        if self.limit_reached(now):
            return "verify_reading"  # its session spent it: it is rejected, never run again
        return "resolve"

    def _ledger(self, subtask_id: str, *, reset: bool = False, **changes: object) -> None:
        last = next((line for line in reversed(self.ledger) if line.id == subtask_id), None)
        if last is None:
            plan = self.subtasks[subtask_id].plan
            base: dict[str, object] = {"id": subtask_id, "spec_path": plan.spec_path}
            base |= {"assigned_role": plan.assigned_role, "attempt_count": 0}
        else:
            base = last.model_dump()
        if reset:
            base |= {"gate_result": None, "review_result": None, "merge_commit": None}
            base |= {"person_decision": None, "queue_item": None}
        self.ledger.append(TaskLine.model_validate(base | changes))

    # -- deciding what happens next ------------------------------------------------

    def next_step(self) -> Step:
        """What the loop does next, from the state alone.

        Every planned subtask in order, then the integration call, then integration's own
        subtask where the call lets it run, then each completion its accepted attempt owes. A
        contract result the record owes comes before all of them, and the halt an incident owes
        before anything. A restart of sizing's first pass the run owes ends it before any
        dispatch.
        """
        if self.halt_owed():
            return Step(kind="halt")
        if self.halted is not None:
            return Step(kind="halted")
        if self.sign_off_due is not None:
            subtask_id, attempt = self.sign_off_due
            return Step(kind="sign_off", subtask_id=subtask_id, attempt=attempt)
        if self.plan_hold() is not None:
            # A run that records only leaves the item open, and ends escalated.
            return Step(kind="wait") if self.acts else Step(kind="escalated")
        if self.plan_ends():
            return Step(kind="integrate") if self.integration is None else Step(kind="done")
        if self.parts_hold() is not None:
            return Step(kind="wait")  # only a run that acts asks, and so only a run that acts waits
        if self.parts_owed():
            return Step(kind="parts")
        if self.pending_reopen is not None:
            return Step(kind="reopen", subtask_id=self.pending_reopen.reopens)
        if any(o is not None for o in (self.owed_ruling(), self.owed_item(), self.owed_contract())):
            return Step(kind="contract")
        owed = restart_rules.restart_owed(self)
        if owed is not None:
            # A run under the sizing hold whose first pass ended rejected before anything after it
            # ran: nothing more is dispatched, and the run ends owing the restart.
            return Step(kind="restart_owed", subtask_id=owed)
        for subtask_id in self.integrated():
            step = self._step_of(subtask_id)
            # A dispatch held while a subtask it reads from waits on a person, or while the module
            # whose design it implements has not merged, is passed over.
            gate = gated(self, subtask_id) if step is not None and step.kind == "attempt" else None
            if gate == "hold" or gate == "release":
                return Step(gate, subtask_id)
            if (
                gate is None
                and step is not None
                and step.kind == "attempt"
                and step.point == "resolve"
                and closing_wait.waits(self, subtask_id)
            ):
                return Step("wait", subtask_id)  # sizing's closing pass waits for a module
            if step is not None and gate is None:
                return step
        held = held_subtask(self)
        if held is not None:
            return Step(kind="wait", subtask_id=held)
        ran = self.integration
        if ran is None:
            # A person's decision still to come on a failed contract's item, or on a sign-off owed
            # once the follow-ups, which can change what it binds, are decided by the step.
            signs = self._sign_off_waits() and self.follow_ups_decided()
            waits = self._contract_item_open() or signs
            return Step(kind="wait") if waits else Step(kind="integrate")
        blocked = self._integration_blocked()
        if blocked and self.integration_escalated is None:
            return Step(kind="integrate")
        if blocked:
            return Step(kind="escalated")
        if self.completion_subtask is not None and self.integration_may_run():
            step = self._step_of(self.completion_subtask)
            if step is not None:
                return step
            owed = self.owed_completion()
            if owed is not None:
                return Step(kind="complete", subtask_id=owed)
        # A module whose sign-off is owed is not complete, and the run ends naming it (ARCH-130).
        if self.sign_offs_open():
            return Step(kind="escalated")
        # A run started under ``release_2`` that acts ends naming the subtasks that never ran.
        return Step(kind="unrun") if never_ran(self) else Step(kind="done")

    def _integration_blocked(self) -> bool:
        """The integration call ran and failed where a failure blocks."""
        ran = self.integration
        return (
            isinstance(ran, IntegrationGateRan)
            and ran.result.verdict == "fail"
            and ran.result.mode == "on"
        )

    def ends_on_sign_offs_alone(self) -> bool:
        """The run's next step is its escalated end, and the sign-offs owed are all it ends for.

        False where it ends escalated because the integration call failed, whose item a person may
        still decide, as well as where it does not end escalated at all.
        """
        return self.next_step().kind == "escalated" and not self._integration_blocked()

    def owed_halt(self) -> Incident | None:
        """The incident on the record with no halt after it, whose halt comes next, if any.

        The process that finds an incident writes its halt straight after it. One killed between
        the two leaves the incident alone, and the next step is its halt, whatever else is due.
        """
        incident, halt = self.incident, self.last_halt
        if incident is None or (halt is not None and halt.seq > incident.seq):
            return None
        return incident

    def halt_owed(self) -> bool:
        """Whether the next step is a halt the record owes, with any incident it names before it.

        After an incident with no halt (:meth:`owed_halt`), or a findings line whose incidents and
        halt are not all written yet.
        """
        return self.findings is not None or self.owed_halt() is not None

    def _step_of(self, subtask_id: str) -> Step | None:
        """What the loop does next for ``subtask_id``; ``None`` once the subtask is resolved."""
        sub = self.subtasks[subtask_id]
        if sub.status in ("removed", "done", "escalated", "rejected"):
            return None
        if sub.status == "planned":
            if self._waits(subtask_id):
                return Step("wait", subtask_id)
            return Step("attempt", subtask_id, 1, "resolve")
        now = sub.attempts[-1]
        if sub.status == "waiting":
            closing = self.subtasks[self.closing_pass() or subtask_id].status
            if closing == "done":
                return Step("return", subtask_id, now.number)
            if closing in ("rejected", "removed"):
                return Step("end_subtask", subtask_id, now.number)
            return None
        if sub.ending is not None:
            return Step("end_subtask", subtask_id, now.number)
        if following_up(sub) and self._ended_without_merge(now):
            return Step("follow_up_ended", subtask_id, now.number)
        if sign_off_fixing(sub) and self._ended_without_merge(now):
            return Step("sign_off_fix_ended", subtask_id, now.number)
        if now.merged is not None and sub.next_resolve is not None:
            return Step("attempt", subtask_id, sub.next_resolve, "resolve")  # reopened
        if now.approved is not None:
            # A person's approve: merge exactly the attempt it names, then diff.
            point: Literal["merge", "diff"] = "merge" if now.merged is None else "diff"
            return Step("attempt", subtask_id, now.number, point)
        if now.person_rejected is not None and sub.next_resolve is not None:
            return Step("attempt", subtask_id, sub.next_resolve, "resolve")
        if self._ended_without_merge(now):
            # Asked once at every attempt end that did not merge; then the queue, or
            # the next attempt.
            if now.routed is None:
                return Step("decide", subtask_id, now.number)
            if now.routed:
                return Step("escalate", subtask_id, now.number)
            return Step("attempt", subtask_id, sub.next_resolve, "resolve")
        if self.limit_reached(now):
            return Step("limit_reached", subtask_id, now.number)
        failed = now.session is not None and now.session.outcome == "infrastructure"
        if failed and sub.next_resolve is None:
            return Step("infra_failed", subtask_id, now.number)
        return Step("attempt", subtask_id, now.number, self.resume_point(now))

    def working(self) -> SubtaskState | None:
        """The active subtask whose latest attempt a process was in, if any.

        Several subtasks may be active: one whose next attempt is ordered and held on another
        module's item stays active while the run goes on with the rest. Its latest attempt is
        over, so it is passed over: one that ended without a merge is decided, never resumed, and
        one reopened after its merge has not begun its next. A reopened one is given only where
        no attempt is in progress at all, since a resume may name its merge.
        """
        begun = [
            sub
            for sub in (self.subtasks[s] for s in self.order)
            if sub.status == "active"
            and sub.attempts
            and not self._ended_without_merge(sub.attempts[-1])
        ]
        return next(
            (s for s in begun if s.attempts[-1].merged is None or s.next_resolve is None),
            begun[0] if begun else None,
        )

    def interrupted(self) -> SubtaskState | None:
        """The subtask a previous process left mid-attempt, if any.

        Also the subtask whose infrastructure schedule ran out, since a resume
        continues that attempt with a fresh schedule. In a halted run it is the subtask at work
        when the run halted (:meth:`working`), never an earlier one whose next attempt is held.
        """
        if self.halted is not None:
            return self.working() if self.halt_resumable() else None
        for subtask_id in self.order:
            sub = self.subtasks[subtask_id]
            if sub.status != "active" or not sub.attempts:
                continue
            now = sub.attempts[-1]
            clean = now.cursor is None or sub.next_resolve is not None
            failed = now.session is not None and now.session.outcome == "infrastructure"
            # An infrastructure failure not yet answered is answered by the retry
            # schedule, not by a resume, so a crash there cannot reset the count.
            final = now.unavailable_final is not None or now.blocked is not None or now.queued
            if not clean and not failed and not final and now.rejected is None and now.diff is None:
                return sub
        return None


def _repointed(pair: ContractPair, renamed: dict[str, str]) -> ContractPair:
    """``pair`` with each side a restart replaced named by its successor."""
    sides = {}
    for name in ("producer", "consumer"):
        side = getattr(pair, name)
        if side.subtask_id in renamed:
            sides[name] = side.model_copy(update={"subtask_id": renamed[side.subtask_id]})
    return pair.model_copy(update=sides) if sides else pair


def project_ledger(state: RunState, ledger: TaskLedger) -> int:
    """Append the ledger lines the state implies and the ledger lacks; return how many.

    Raises:
        MergePreconditionError: the ledger holds lines the event log does not imply,
            so the two records disagree and neither can be trusted to merge from.
    """
    held = ledger.read_all()
    require_projection(held, state, ledger.path)
    for line in state.ledger[len(held) :]:
        ledger.append(line)
    return len(state.ledger) - len(held)


def require_projection(held: list[TaskLine], state: RunState, ledger: Path) -> None:
    """Refuse a ledger whose lines are not the start of what the event log implies.

    The ledger is projected from the event log, and appended to only by
    ``project_ledger``, so what it holds must be a prefix of the projection: equal
    to it, or behind it by the lines a killed process had not yet appended.

    Raises:
        MergePreconditionError: the two records disagree, so neither can be
            trusted to merge from or to show.
    """
    if held != state.ledger[: len(held)]:
        msg = "the task ledger disagrees with the run-event log"
        raise MergePreconditionError(msg, ledger=str(ledger))


def _explained_ends(events: Sequence[Event]) -> frozenset[int]:
    """The session ends whose own incident and the run's halt on it come straight after them.

    The loop before 12.11.2026 wrote a session's end, then what the end showed, then the halt.
    An end counts only where one or more incidents of its own subtask follow it at once, and then
    the halt for an incident, or nothing where the process died before it.
    """
    found: set[int] = set()
    for at, event in enumerate(events):
        if not isinstance(event, SessionEnded):
            continue
        after = at + 1
        while after < len(events):
            line = events[after]
            if not isinstance(line, Incident) or line.subtask_id != event.subtask_id:
                break
            after += 1
        halts = after == len(events) or (
            isinstance(line := events[after], Halted) and line.reason == "incident"
        )
        if after > at + 1 and halts:
            found.add(event.seq)
    return frozenset(found)


def replay(events: Iterable[Event]) -> RunState:
    """The run's state, followed line by line from its events, with nothing written.

    Raises:
        CorruptEventLogError: a line cannot come next in the run, so the log could
            not have been written by this loop.
    """
    lines = list(events)
    state = RunState()
    state.ends_explained = _explained_ends(lines)
    for event in lines:
        try:
            state.record(event)
        except ValueError as exc:
            msg = "the run-event log does not replay as a run"
            raise CorruptEventLogError(msg, seq=str(event.seq), reason=str(exc)) from None
    return state


def recorded_ledger(events: Path, ledger: Path) -> list[TaskLine]:
    """The task ledger as recorded, read without writing, held to the event log's projection.

    What ``physgate ledger`` prints and the operator UI serves.

    Raises:
        CorruptEventLogError: the event log does not read or does not replay.
        CorruptRecordError: a ledger line is not a record this package could write.
        MergePreconditionError: the ledger is not a prefix of the log's projection.
    """
    state = replay(read_events(events))
    held = read_ledger(ledger)
    require_projection(held, state, ledger)
    return held


def require_mergeable(
    ledger_path: Path, subtask_id: str, gate_mode: GateMode, reviewers: Reviewers
) -> TaskLine:
    """The subtask's ledger line, read back from disk, if it permits a merge (ARCH-001).

    A merge needs a gate result and a review result on the ledger line. The review
    must have passed, or a person's approve bound to the attempt must have overridden its
    verdict (ARCH-133), or, under ``reviewers: off`` only, have been skipped. The gate result
    must be one the run's gate mode allows, whatever the reviewers:
    a pass when the gate blocks, a pass or a logged failure when it observes, and
    ``skipped`` when it is off.

    Raises:
        MergePreconditionError: the line is missing, or lacks either result, or
            carries one the mode does not allow.
    """
    ledger = TaskLedger(ledger_path)
    try:
        line = ledger.find(subtask_id)
    finally:
        ledger.close()
    allowed = {"on": {"pass"}, "observe": {"pass", "fail"}, "off": {"skipped"}}[gate_mode]
    approved = line is not None and line.person_decision == "approve"
    if line is None or line.gate_result is None or (line.review_result is None and not approved):
        msg = "a merge needs a gate result and a review result on the ledger line"
        raise MergePreconditionError(msg, subtask=subtask_id)
    reviewed = (
        line.review_result == "pass"
        or (line.person_decision == "approve" and line.review_result in ("fail", "blocked", None))
        or (reviewers == "off" and line.review_result == "skipped")
    )
    if not reviewed or line.gate_result not in allowed:
        msg = "the ledger line does not permit a merge"
        raise MergePreconditionError(
            msg,
            subtask=subtask_id,
            gate_result=line.gate_result,
            review_result=str(line.review_result),
            gate_mode=gate_mode,
        )
    return line


def recorded_implementer(run_dir: Path, subtask_id: str) -> str:
    """The model string the run recorded for the role that implements ``subtask_id``.

    Read from the durable record, never from a parameter: the subtask's role from its
    task-ledger line, read back from disk, and that role's model from the run's
    configuration file, held to the digest the run's first event line carries. A
    caller holding a configuration object that says something else changes nothing.
    The model that actually answered each session was already held to this string
    when the session ended, so the record is the implementer's model.

    Raises:
        MergePreconditionError: the subtask has no ledger line.
        RunConfigError: the configuration is not the one the run started with, or
            names no model for the line's role.
    """
    run_dir = Path(run_dir)
    ledger = TaskLedger(run_dir / "ledger.jsonl")
    try:
        line = ledger.find(subtask_id)
    finally:
        ledger.close()
    if line is None:
        msg = "a subtask with no ledger line has no recorded implementer"
        raise MergePreconditionError(msg, subtask=subtask_id)
    config = load_run_config(run_dir / "run.json")
    with (run_dir / "events.jsonl").open("rb") as log:
        first = log.readline()
    try:
        started = RunStarted.model_validate_json(first) if first.endswith(b"\n") else None
    except ValidationError:
        started = None
    if started is None or started.config_sha256 != config.sha256():
        msg = "the run's configuration is not the one its first event line recorded"
        raise RunConfigError(msg, run_dir=str(run_dir))
    model = config.models.roles.get(line.assigned_role)
    if model is None:
        msg = "the run recorded no model for the role on the ledger line"
        raise RunConfigError(msg, role=line.assigned_role)
    return model
