"""Domain exceptions raised by the orchestrator.

Every one carries a ``context`` mapping, so a caller can report what was
attempted without parsing a message string. None of them is ever answered by
asking a model what to do: an exception here stops the step, and what happens
next is decided by code or by a person.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from physgate.orchestrator.managed import SessionManaged
    from physgate.orchestrator.protocols import (
        MessageUsage,
        ReadingSize,
        SpecDefect,
        UnavailableCause,
        UnreconciledAccount,
    )
    from physgate.orchestrator.usage_limit import UsageLimit


class OrchestratorError(Exception):
    """Base for every error this package raises."""

    def __init__(self, message: str, **context: str) -> None:
        """Store ``context`` alongside the message."""
        super().__init__(message)
        self.context: dict[str, str] = dict(context)


class ArbitrationError(OrchestratorError):
    """A precedence table that could leave a conflict without exactly one outcome."""


class CorruptEventLogError(OrchestratorError):
    """The run-event log holds a complete line this package could not have written.

    A final line without its terminator is a process dying mid-write and is
    dropped. A complete line that does not parse, or that does not follow from
    the lines before it, was written by something else; dropping it would
    discard every valid line after it, so the log refuses to open instead.
    """


class RunConfigError(OrchestratorError):
    """A run's configuration is missing, already written, or not the recorded one."""


class ModelSeparationError(OrchestratorError):
    """A reviewer was about to run on the implementer's model string (ARCH-060)."""


class GateContractError(OrchestratorError):
    """A gate handed back a result for a mode it was not asked to run in."""


class AccountingError(OrchestratorError):
    """The token record contradicts itself: one message, two usages."""


class UnreconciledError(AccountingError):
    """A session's account that the binary's own totals do not bear out, with its figures.

    ``account`` is what the check read; ``lines`` are the session's lines as the account would
    record them, each cut response no settling marked kept apart, so a caller records what was
    spent before it stops on the refusal.
    """

    def __init__(
        self,
        message: str,
        *,
        account: UnreconciledAccount,
        lines: tuple[MessageUsage, ...],
        **context: str,
    ) -> None:
        """Store the figures and the lines beside the message and its context."""
        super().__init__(message, **context)
        self.account = account
        self.lines = lines


class RoutingTokensError(OrchestratorError):
    """Tokens were attributed to routing, which the deterministic binding never spends."""


class RepairBudgetExhaustedError(OrchestratorError):
    """An attempt past the repair budget was asked for. The budget is three (ARCH-030)."""


class QueueError(OrchestratorError):
    """The approval queue was asked to do something its record forbids."""


class StaleViewError(QueueError):
    """A decision was sent for an item as it was shown, and the item is no longer that."""


class QueueItemMismatchError(QueueError):
    """An item, the decision on it and the run's event log do not agree; the run halts."""


class MergePreconditionError(OrchestratorError):
    """A merge was about to happen without what the ledger must show first (ARCH-001)."""


class GateNotRegisteredError(OrchestratorError):
    """The gate stage cannot pass: the run's gate mode needs a gate and none is registered."""


class ReviewerNotRegisteredError(OrchestratorError):
    """A role has no registered reviewer, or one on a model the run did not pin."""


class RoleNotRegisteredError(OrchestratorError):
    """A run names a role the role register does not hold, so it may not dispatch it."""


class RoleRegisterError(OrchestratorError):
    """The role register would hold two roles of one name, or two owning one duty."""


class DutyUnownedError(RoleRegisterError):
    """No registered role owns a cross-cutting duty, so nothing done under it has a doer."""


class RunStateError(OrchestratorError):
    """The run is not in a state that allows what was asked: started twice, or interrupted."""


class LimitNotResetError(RunStateError):
    """A resume of a run waiting for the account's usage limit, asked before it may go on.

    Carries the instant after which a resume goes on (``resume_after``), so a script can wait
    and try again. No session is started and nothing is written.
    """


class GitError(OrchestratorError):
    """A git command failed. The step stops; nothing retries it."""


class MergeConflictError(OrchestratorError):
    """An accepted attempt did not merge cleanly.

    Under serial dispatch this means an invariant broke, so the run halts rather
    than charging the agent.
    """


class MergeRefusedError(OrchestratorError):
    """The commit about to be merged is not the one that was checked."""


class InvocationError(OrchestratorError):
    """A Claude Code session cannot be invoked as measured: no binary, or another version."""


class WorktreeMisplacedError(OrchestratorError):
    """A sandboxed session was not started: its worktree lies where the OS layer lets all write.

    Sandboxed sessions there abort each other's commands. Recorded as an incident.
    """


class DecompositionError(OrchestratorError):
    """The decomposition's plan cannot be written: a node the store refuses, a bad path."""


class PlanRefusedError(DecompositionError):
    """A plan the run cannot start for its own content: its shape, its ids, its pairs, its words.

    The plan's outcome, the designer's, as a call that gives no usable plan is.
    """

    cause = "plan_refused"


class LibraryRefusedError(DecompositionError):
    """A plan the run cannot start for the library or the target repository it is put into.

    The instrument's failure, never the designer's: the plan was not judged.
    """

    cause = "library_refused"


class StoreRefusalError(OrchestratorError):
    """The store refused a write the pre-check had accepted. An incident, never a retry."""


class TrajectoryTamperedError(OrchestratorError):
    """A session's captured stream is not what the runtime wrote, or not what was sealed."""


class ReviewUnavailableError(OrchestratorError):
    """A review ran, or was to run, and is not a verdict.

    Carries why (``cause``, one of the protocol's unavailable causes), what the
    review spent, the session that spent it, and any specification defects the
    reviewer recorded. The loop records it and escalates, or retries once for an
    infrastructure cause; it never reads it as a pass or a fail.
    """

    def __init__(
        self,
        message: str,
        *,
        cause: UnavailableCause,
        session_id: str | None = None,
        reviewer_model: str | None = None,
        usage: tuple[MessageUsage, ...] = (),
        spec_defects: tuple[SpecDefect, ...] = (),
        usage_limit: UsageLimit | None = None,
        managed: tuple[SessionManaged, ...] = (),
        compactions: int | None = None,
        session_cause: str | None = None,
        unreconciled: UnreconciledAccount | None = None,
        reading_size: ReadingSize | None = None,
        blocked_refused: int | None = None,
        **context: str,
    ) -> None:
        """Store the cause and what the review spent beside the message."""
        super().__init__(message, cause=cause, **context)
        self.cause = cause
        self.session_id = session_id
        self.reviewer_model = reviewer_model
        self.usage = usage
        self.spec_defects = spec_defects
        #: The account's usage limit the review session ended on, if its stream named one: the
        #: review could not run, and the attempt waits for it (the cause stays ``infrastructure``).
        self.usage_limit = usage_limit
        #: Per invocation of the review's session, the conditions it ran under (see
        #: ``ReviewResult.managed``); empty on a pin whose sessions carry no such traffic.
        self.managed = managed
        #: How many times the review's session compacted before it ended (ARCH-060); ``None``
        #: where it never did.
        self.compactions = compactions
        #: For an ``infrastructure`` end, the session's end as every session's is classified
        #: (``credential_refused``, ``sandbox_unavailable``, ``disk_full``, ``api_error``, ...), so
        #: the loop halts the run for the machine's cause as it does for a role session; ``None``
        #: for every other cause, or where no session ended.
        self.session_cause = session_cause
        #: In a run that records an unreconciled account, the figures of this session's: the
        #: loop records them beside what the review spent.
        self.unreconciled = unreconciled
        #: How much the review was required to read, where its packet was built.
        self.reading_size = reading_size
        #: In a run at level 5, how many ``blocked`` verdicts the review gave and had refused;
        #: ``None`` where it gave none.
        self.blocked_refused = blocked_refused


class HeldOutExposedError(OrchestratorError):
    """A review session's stream showed one of the run's held-out canaries.

    Raised before anything else is concluded from the review: the held-out tier counts
    as exposed (ARCH-141) whatever else the review's end shows. Carries the session and
    what it spent, never the canary. The loop records the exposure and halts the run.
    """

    def __init__(
        self,
        message: str,
        *,
        session_id: str,
        reviewer_model: str,
        usage: tuple[MessageUsage, ...] = (),
        **context: str,
    ) -> None:
        """Store the session and what the review spent beside the message."""
        super().__init__(message, session_id=session_id, **context)
        self.session_id = session_id
        self.reviewer_model = reviewer_model
        self.usage = usage


class EscalationBackendError(OrchestratorError):
    """An escalation backend is not admitted, or answered with something that is not an answer.

    Raised for a name the backend register has no row for, a row that does not ship,
    a shipping row with no implementation, and a backend whose answer is not the
    interface's answer type. Each stops the step: a decision about who sees a subtask
    is never taken by a backend nobody admitted.
    """
