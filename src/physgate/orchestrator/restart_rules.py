"""What a restart of a module may be and what it replaces, read from the run's state alone.

A person restarts a module that ended without a merge (``physgate restart-role``). Its subtask is
superseded and a successor takes its place in the run's order, with a fresh repair budget and the
old specification followed by the person's change. Sizing's closing pass and integration's
subtask name the old id in their specifications, so they are superseded too while neither has
run past the point a restart may still change: the closing pass not running, integration's
subtask never dispatched.

The same rules serve replay, which refuses a restart line they do not allow, and the command,
which proposes one: what is refused here is refused in both. Three moments are allowed:

- A: the module ended unmerged and sizing's closing pass has not been dispatched;
- B: as A, but the closing pass already ended, merged or not: its follow-up record is scoped to
  its successor;
- C: as B, and the integration call was skipped because the design was incomplete: the call is
  taken back, and made again once the design is complete.

Refused always: a module that merged at any attempt, or after the integration call ran or
integration's subtask was dispatched (restarting those is designed, not built: everything that
depends on the merged module would have to run again); sizing's passes and integration's own
subtask; a subtask that has not ended, or waits on a person's decision; a closing pass that is
running or waits on a person; a run whose first line allows no restart; and a module past its
allowance.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from physgate.orchestrator.events import (
    ClosedHold,
    DecisionTaken,
    IntegrationGateRan,
    IntegrationGateSkipped,
)

if TYPE_CHECKING:
    from physgate.orchestrator.protocols import StatedAssumption
    from physgate.orchestrator.replay import RunState, SubtaskState

#: Why a module that merged is not restarted: the case that is designed and not built.
MERGED = (
    "it merged: restarting a module that merged would have to run again everything that depends "
    "on it, which is designed and not built; only a module that ended without a merge restarts"
)

_NOT_ENDED = {
    "planned": "it has not run yet",
    "active": "it is running",
    "waiting": "it waits for sizing's closing pass",
    "escalated": "it waits on a person's decision on its item: decide the item instead",
    "removed": "it was taken out of the plan",
}


def chain(state: RunState, subtask_id: str) -> list[SubtaskState]:
    """The subtask and every predecessor a restart replaced, oldest first."""
    found: list[SubtaskState] = []
    current: str | None = subtask_id
    while current is not None:
        sub = state.subtasks[current]
        found.append(sub)
        current = sub.predecessor
    return found[::-1]


def taken(state: RunState, subtask_id: str) -> int:
    """How many restarts the module of ``subtask_id`` has had: its chain's length, less one."""
    return len(chain(state, subtask_id)) - 1


def rejected_assumptions(
    state: RunState, subtask_id: str, *, but_the_last: bool
) -> list[StatedAssumption]:
    """Each assumption an attempt of the module stated and its review rejected, oldest first.

    Every attempt of every predecessor a restart replaced, then the subtask's own; its last left
    out where ``but_the_last``, as the attempt now judged is no earlier one. A module never
    restarted gives its own earlier attempts' alone.
    """
    found: list[StatedAssumption] = []
    for sub in chain(state, subtask_id):
        attempts = sub.attempts
        if but_the_last and sub.plan.subtask_id == subtask_id:
            attempts = attempts[:-1]
        for earlier in attempts:
            review = earlier.review
            if review is None:
                continue
            rejected = {
                line.assumption for line in review.result.assumptions if line.result == "rejected"
            }
            found += [
                line.assumption for line in earlier.assumptions if line.assumption.id in rejected
            ]
    return found


def passes(state: RunState) -> list[str]:
    """The harness-written subtasks a restart supersedes, in run order: closing, integration.

    Each one planned in the run and not taken out of it, since its specification names every
    domain module by id.
    """
    found = [
        subtask_id
        for subtask_id in (state.closing_pass(), state.completion_subtask)
        if subtask_id is not None and state.subtasks[subtask_id].status != "removed"
    ]
    return sorted(found, key=state.order.index)


def touched(state: RunState, subtask_id: str) -> set[str]:
    """What a restart of ``subtask_id`` replaces or re-points: itself, the passes, its partners.

    Its partners are every subtask on either side of a contract or design pair with it.
    """
    partners = {
        side
        for pair in state.contract_pairs or ()
        if subtask_id in (pair.producer.subtask_id, pair.consumer.subtask_id)
        for side in (pair.producer.subtask_id, pair.consumer.subtask_id)
    } | {
        side
        for pair in state.design_pairs or ()
        if subtask_id in (pair.designer, pair.builder)
        for side in (pair.designer, pair.builder)
    }
    return {subtask_id, *passes(state), *partners}


def holds_to_close(state: RunState, replaced: set[str]) -> tuple[ClosedHold, ...]:
    """Every open hold whose held or holding subtask is ``replaced``, builders' first, sorted."""
    builders = sorted((b, d) for b, d in state.design_waits.open if b in replaced or d in replaced)
    readers = sorted((r, p) for r, p in state.producer_waits.open if r in replaced or p in replaced)
    return tuple(
        [ClosedHold(wait="builder", subtask_id=b, on=d) for b, d in builders]
        + [ClosedHold(wait="reader", subtask_id=r, on=p) for r, p in readers]
    )


def refusal(state: RunState, subtask_id: str) -> str | None:
    """Why ``subtask_id`` cannot be restarted now; ``None`` if it can."""
    if state.restarts == 0:
        return (
            "the run's first line allows no restart: a run that records only, a measured run, "
            "and a run started before restarts existed take none"
        )
    if state.halted is not None:
        return "the run is halted: resolve or resume it first"
    sub = state.subtasks.get(subtask_id)
    if sub is None:
        return f"the run has no subtask {subtask_id!r}"
    if sub.successor is not None:
        return f"it was restarted already, as {sub.successor}: restart that one"
    closing = state.closing_pass()
    if subtask_id == state.completion_subtask:
        return "integration's subtask is never restarted: it depends on every module"
    if closing is not None and sub.plan.module_dir == state.subtasks[closing].plan.module_dir:
        return "sizing's passes are never restarted: every module depends on them"
    if sub.status == "done" or any(attempt.merged is not None for attempt in sub.attempts):
        return MERGED
    if sub.status != "rejected":
        return _NOT_ENDED.get(sub.status, f"it is {sub.status}")
    ran = state.integration
    if isinstance(ran, IntegrationGateRan) or state.integration_escalated is not None:
        return "the integration call ran on the design: restarting after it is designed, not built"
    if isinstance(ran, IntegrationGateSkipped) and ran.reason == "plan_rejected":
        return "a person rejected the run's plan"
    completion = state.completion_subtask
    if completion is not None and state.subtasks[completion].attempts:
        # Not reached by today's loop, which dispatches integration's subtask only on a design
        # every module merged; kept so a later path that dispatches it sooner is still refused.
        return "integration's subtask was dispatched: restarting after it is designed, not built"
    if closing is not None:
        status = state.subtasks[closing].status
        if status in ("active", "waiting"):
            return "sizing's closing pass is running: restart once it has ended"
        if status == "escalated":
            return "sizing's closing pass waits on a person's decision: decide it first"
    done = taken(state, subtask_id)
    if done >= state.restarts:
        return f"its module was restarted {done} times, the run's allowance per module"
    return None


def _why_unmerged(state: RunState, sub: SubtaskState) -> str:
    """Why a subtask the integration call named did not merge, in a few words."""
    now = sub.attempts[-1] if sub.attempts else None
    attempt = f", attempt {now.number}" if now is not None else ""
    if sub.status == "rejected" and now is not None:
        if now.person_rejected is not None:
            return f"rejected by a person{attempt}"
        if now.resized is not None:
            return f"ended with sizing's closing pass{attempt}"
        return f"its fix was not accepted{attempt}"
    if sub.status == "escalated":
        return f"waits on a person's decision on {sub.queue_item}{attempt}"
    if sub.status == "removed":
        return "taken out of the plan"
    if sub.status == "planned":
        return "never ran: held while a module it builds on had not merged"
    return f"{sub.status}{attempt}"


#: The most of a person's note a proposal or an item quotes; the rest is cut, and said to be.
NOTE_SHOWN = 500


def shown(text: str) -> str:
    """A person's words as a proposal or an item quotes them: one JSON string, bounded."""
    cut = text if len(text) <= NOTE_SHOWN else text[:NOTE_SHOWN] + " [cut]"
    return json.dumps(cut)


#: The most of a person's name an item shows; the rest is cut, and said to be.
NAME_SHOWN = 100


def shown_name(name: str) -> str:
    """A person's name as an item shows it: bounded, as a note is."""
    return name if len(name) <= NAME_SHOWN else name[:NAME_SHOWN] + " [cut]"


def why_unmerged(state: RunState, subtask_id: str) -> str:
    """Why ``subtask_id`` did not merge, in a few words."""
    return _why_unmerged(state, state.subtasks[subtask_id])


def person_rejection(state: RunState, subtask_id: str) -> DecisionTaken | None:
    """The person's reject that ended ``subtask_id``, as the log took it; ``None`` if none did."""
    found = [
        t
        for t in state.taken.values()
        if t.subtask_id == subtask_id and t.verb == "reject" and t.effect == "end_subtask"
    ]
    return found[-1] if found else None


def complete_except(state: RunState) -> list[dict[str, object]]:
    """What a run that ended without its design whole names: each module that did not merge.

    In a run whose first line allows restarts, once the integration call was skipped because the
    design was incomplete: each subtask the call named, why, and whether it can be restarted.
    Empty for every other run, which prints as it always has.
    """
    ran = state.integration
    if state.restarts == 0 or not (
        isinstance(ran, IntegrationGateSkipped) and ran.reason == "not_all_merged"
    ):
        return []
    found: list[dict[str, object]] = []
    for subtask_id in ran.subtasks:
        sub = state.subtasks[subtask_id]
        why_not = refusal(state, subtask_id)
        found.append(
            {
                "subtask": subtask_id,
                "role": sub.plan.assigned_role,
                "why": _why_unmerged(state, sub),
                "restartable": why_not is None,
                **({"why_not": why_not} if why_not is not None else {}),
            }
        )
    return found


def place_refusal(state: RunState, subtask_id: str) -> str | None:
    """Why a restart of ``subtask_id`` cannot stand where the log is now; ``None`` if it can.

    Where a person's decision may be taken: no attempt in progress. Or beside an attempt a stopped
    run left interrupted, of a subtask the restart neither replaces nor re-points; the resume then
    takes that attempt over first.
    """
    from physgate.orchestrator.replay import at_a_boundary  # noqa: PLC0415 - replay imports this

    held = state.interrupted()
    if held is not None and held.plan.subtask_id in touched(state, subtask_id):
        return (
            f"the attempt left interrupted is of {held.plan.subtask_id}, which the restart "
            "replaces or re-points: resume the run past it first"
        )
    if held is None and not at_a_boundary(state.next_step()):
        return "a restart is taken only where no attempt is in progress"
    return None
