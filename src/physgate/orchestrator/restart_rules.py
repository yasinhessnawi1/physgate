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
- B: as A, but the closing pass already ended, merged or rejected: its follow-up record is scoped to
  its successor;
- C: as B, and the integration call was skipped because the design was incomplete: the call is
  taken back, and made again once the design is complete.

Refused always: a module that merged at any attempt, or after the integration call ran or
integration's subtask was dispatched (restarting those is designed, not built: everything that
depends on the merged module would have to run again); sizing's closing pass, and its first pass
but in the one case below; integration's own subtask; a subtask that has not ended; a closing
pass that is running, waits on a person, or whose item was decided without effect; a run whose
first line allows no restart; and a module past its allowance.

A module has ended without a merge by one rule, which the waits of readers and builders ask too
(:func:`~physgate.orchestrator.producer_wait.ended_unmerged`): it is rejected, or its item was
decided and the decision took no effect. Of the second kind only one may be restarted: a person's
approve that was only recorded, once no hold on the record waits for the module any more
(:func:`waited_for_by`). An open item, a decision held for an operator, a decision of another
verb and one a fixed rule wrote leave it refused.

Every module reads what sizing's first pass sizes, so it is restarted only where nothing after it
has run. In a run whose first line names the sizing hold (``sizing_restart: hold``), a first pass
that ended without a merge may be restarted as moment A while no subtask outside sizing's module
directory and integration's has an attempt, and the closing pass has none. Such a run holds every
later dispatch once the first pass is rejected there (:func:`restart_owed`), so that moment lasts
until a person restarts it, or the module's allowance is spent and the run goes on as before.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from physgate.orchestrator.events import (
    LEVEL5_BY,
    ClosedHold,
    DecisionTaken,
    IntegrationGateRan,
    IntegrationGateSkipped,
)
from physgate.orchestrator.producer_wait import ended_unmerged, gated, waiting_item

if TYPE_CHECKING:
    from physgate.orchestrator.protocols import StatedAssumption
    from physgate.orchestrator.replay import RunState, SubtaskState

#: Why a module that merged is not restarted: the case that is designed and not built.
MERGED = (
    "it merged: restarting a module that merged would have to run again everything that depends "
    "on it, which is designed and not built; only a module that ended without a merge restarts"
)

#: Why one of sizing's passes is not restarted: every module reads what they size.
NEVER = "sizing's passes are never restarted: every module depends on them"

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


def order_at(state: RunState, seq: int) -> list[str]:
    """The run's subtasks in plan order as they stood at line ``seq``.

    A restart puts each new subtask in its predecessor's place in the order, so what was built
    from the order at an earlier line is built again only from the subtasks that stood there then.
    """
    found: list[str] = []
    for subtask_id in state.order:
        sub = state.subtasks[subtask_id]
        while sub.predecessor is not None and sub.issued_by is not None and sub.issued_by.seq > seq:
            sub = state.subtasks[sub.predecessor]
        found.append(sub.plan.subtask_id)
    return found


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


def first_pass(state: RunState) -> str | None:
    """Sizing's first pass as the run stands; ``None`` where the plan has no closing pass.

    The live subtask before the closing pass in its module directory: a restart's successor takes
    its predecessor's place in the order.
    """
    closing = state.closing_pass()
    if closing is None:
        return None
    directory = state.subtasks[closing].plan.module_dir
    return next(
        (
            subtask_id
            for subtask_id in state.order
            if subtask_id != closing and state.subtasks[subtask_id].plan.module_dir == directory
        ),
        None,
    )


def nothing_after(state: RunState, subtask_id: str) -> bool:
    """Whether nothing after sizing's first pass ``subtask_id`` has run: moment A for it.

    No subtask but the first pass, the ones it replaced and integration's has an attempt: no
    domain module, and not the closing pass, has been dispatched. Integration's own subtask is
    refused a restart on its own terms.
    """
    own = {sub.plan.subtask_id for sub in chain(state, subtask_id)}
    completion = state.completion_subtask
    integration = state.subtasks[completion].plan.module_dir if completion is not None else None
    return not any(
        sub.attempts
        for sub in state.subtasks.values()
        if sub.plan.subtask_id not in own and sub.plan.module_dir != integration
    )


def restart_owed(state: RunState) -> str | None:
    """Sizing's first pass, where the run ends owing its restart now; ``None`` otherwise.

    In a run whose first line names the sizing hold, once the first pass ended rejected while it
    may be restarted (:func:`refusal`): nothing after it has run, the run is not halted, and its
    module's allowance is not spent. Until then every later dispatch is held.
    """
    if not state.sizing_hold:
        return None
    first = first_pass(state)
    if first is None or state.subtasks[first].status != "rejected":
        return None
    return first if refusal(state, first) is None else None


def held_dispatch(state: RunState, subtask_id: str) -> str | None:
    """Why ``subtask_id`` cannot be dispatched now while a first pass's restart is owed."""
    owed = restart_owed(state)
    if owed is None:
        return None
    return (
        f"{subtask_id!r} is dispatched while sizing's first pass {owed!r} ended rejected and "
        "its restart is owed: nothing after it runs until a person restarts it"
    )


def holds_to_close(state: RunState, replaced: set[str]) -> tuple[ClosedHold, ...]:
    """Every open hold whose held or holding subtask is ``replaced``, builders' first, sorted."""
    builders = sorted((b, d) for b, d in state.design_waits.open if b in replaced or d in replaced)
    readers = sorted((r, p) for r, p in state.producer_waits.open if r in replaced or p in replaced)
    return tuple(
        [ClosedHold(wait="builder", subtask_id=b, on=d) for b, d in builders]
        + [ClosedHold(wait="reader", subtask_id=r, on=p) for r, p in readers]
    )


def _recorded_only(state: RunState, subtask_id: str) -> DecisionTaken | None:
    """The decision that ended ``subtask_id`` without taking effect; ``None`` if none did."""
    sub = state.subtasks[subtask_id]
    if sub.status != "escalated" or not ended_unmerged(state, subtask_id):
        return None
    return state.taken.get(sub.queue_item or "")


def _persons_approve(taken: DecisionTaken) -> bool:
    """Whether ``taken`` is an approve, and a person's: not one a fixed rule of the run wrote."""
    return taken.verb == "approve" and taken.resolved_by != LEVEL5_BY


def waited_for_by(state: RunState, subtask_id: str) -> list[str]:
    """The subtasks the record still holds back for ``subtask_id``, which has ended; sorted.

    A reader whose hold on it is not let go, and a builder whose hold does not yet say that its
    designer ended without a merge. The run writes either line where it next goes on. A builder
    whose hold says so is held for good and waits for nothing: a restart closes that hold. The
    builder's line waits for the end of its reader's wait (:func:`_items_in_the_way`).
    """
    readers = {r for r, producer in state.producer_waits.open if producer == subtask_id}
    builders = {
        b
        for (b, designer), held in state.design_waits.open.items()
        if designer == subtask_id and held.why != "ended_unmerged"
    }
    return sorted(readers | builders)


def _held_to_confirm(state: RunState, item_id: str | None) -> bool:
    """Whether ``item_id``, still undecided, waits for the operator's confirmation, not a decision.

    An undecided item with a decision on the record has it held until the operator confirms it.
    """
    return item_id in state.taken


def _items_in_the_way(state: RunState, waiting: list[str]) -> list[str]:
    """The items a person must still act on before a resume ends the wait of ``waiting``; sorted.

    A builder's line that its designer ended is written only once no reader's hold keeps the
    builder back. Where one does, a resume alone writes nothing: the item is that of the module
    it reads from, or, where that one is at work again and held itself, of the module that holds
    it, link by link.
    """
    found: set[str] = set()
    seen: set[str] = set()
    todo = [one for one in waiting if gated(state, one) == "held"]
    while todo:
        one = todo.pop()
        if one in seen:
            continue
        seen.add(one)
        on = [producer for reader, producer in state.producer_waits.open if reader == one]
        if one not in waiting:
            on += [designer for builder, designer in state.design_waits.open if builder == one]
        for other in on:
            item = waiting_item(state, other)
            if item is None:
                todo.append(other)
            else:
                found.add(item)
    return sorted(found)


def _resume_after(state: RunState, items: list[str]) -> str:
    """What a person does so that a resume helps: decide or confirm each of ``items``, resume."""
    decide = [item for item in items if not _held_to_confirm(state, item)]
    confirm = "".join(f" --confirm {item}" for item in items if item not in decide)
    if not items:
        return "resume the run first"
    first = f"decide {' and '.join(decide)}, then " if decide else ""
    return f"{first}resume the run{f' with{confirm}' if confirm else ''}"


def _why_not_ended(state: RunState, subtask_id: str) -> str | None:
    """Why ``subtask_id`` has not ended so that it may be restarted; ``None`` where it has."""
    sub = state.subtasks[subtask_id]
    if sub.status == "rejected":
        return None
    taken = _recorded_only(state, subtask_id)
    if taken is None:
        if sub.status == "escalated" and _held_to_confirm(state, sub.queue_item):
            return (
                "the decision on its item is held until the operator confirms it: "
                f"resume the run with --confirm {sub.queue_item}"
            )
        return _NOT_ENDED.get(sub.status, f"it is {sub.status}")
    if not _persons_approve(taken):
        return (
            "the decision on its item was recorded and took no effect: of such decisions only a "
            "person's approve lets a module be restarted"
        )
    waiting = waited_for_by(state, subtask_id)
    if waiting:
        return (
            "a person's approve of its item was only recorded, and the record still holds "
            f"{', '.join(waiting)} for it: "
            f"{_resume_after(state, _items_in_the_way(state, waiting))}"
        )
    return None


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
        held = state.sizing_hold and subtask_id == first_pass(state)
        if not held or not nothing_after(state, subtask_id):
            return NEVER
    if sub.status == "done" or any(attempt.merged is not None for attempt in sub.attempts):
        return MERGED
    not_ended = _why_not_ended(state, subtask_id)
    if not_ended is not None:
        return not_ended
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
            if ended_unmerged(state, closing):
                return (
                    "sizing's closing pass did not merge: the decision on its item was recorded "
                    "and took no effect, and no module is restarted after that"
                )
            item = state.subtasks[closing].queue_item
            if _held_to_confirm(state, item):
                return (
                    "the decision on the item of sizing's closing pass is held until the operator "
                    f"confirms it: resume the run with --confirm {item}"
                )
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
    taken = _recorded_only(state, sub.plan.subtask_id)
    if taken is not None:
        whose = "a person's approve of" if _persons_approve(taken) else "the decision on"
        return f"{whose} {sub.queue_item} was only recorded, so nothing merged{attempt}"
    if sub.status == "escalated":
        if _held_to_confirm(state, sub.queue_item):
            return (
                f"waits for the operator to confirm the held decision on {sub.queue_item}{attempt}"
            )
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
    design was incomplete: each subtask the call named, why, and whether it can be restarted. In
    a run that ended owing sizing's first pass its restart (:func:`restart_owed`): that pass.
    Empty for every other run, which prints as it always has.
    """
    owed = restart_owed(state)
    if owed is not None:
        # The run ended owing the first pass's restart: it names that pass alone, restartable.
        sub = state.subtasks[owed]
        return [
            {
                "subtask": owed,
                "role": sub.plan.assigned_role,
                "why": _why_unmerged(state, sub),
                "restartable": True,
            }
        ]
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
