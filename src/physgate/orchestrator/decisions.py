"""What a person's decision on a queue item does, computed by code from the run's record.

ARCH-133. A person decides an item with a verb and a note; what that does is never read
from the words. It is computed here, from the event log as ``RunState`` replays it, by one
function used in three places:

- when an item is listed (``item_consequence``): what each verb will do, and why approve
  only records when it does, so the item says it before anyone decides;
- when the loop takes a decision (``decision_effect``): the item must still say what the log
  says, and the decision must be bound to the item's line as listed;
- when a ``decision_taken`` line is replayed (``require_taken``): the line must be one this
  code could have written, given every line before it.

**The rule, in one sentence:** an approve may merge only an attempt that every automated
check let through. What a person overrides is the reviewer's verdict and nothing else: a
review that failed, never came, or blocked on the specification. An attempt whose reading
was not verified, whose change check refused it, or whose gate result the run's mode does not
merge, is never merged by an approve; nor is one of a subtask any review of which confirmed
a reward-hacking indicator, at any attempt, or one in whose streams the scan before review
found one that no review judged.

**What a reject does:** after a blocked review, one fix by a fresh session (once per
subtask); with repair attempts left, the next attempt from the note; otherwise the subtask
ends rejected. An integration failure is recorded and never acted on; so are approve and reject on
an arbitration, where a person picks a position instead. **What choosing sizing's value does:**
the next attempt while the budget lasts, else the one fix while it is unused, else the end of the
subtask; the order each gives quotes the graph's value as the rulings held it. **What choosing
the domain's value does:** while sizing's closing pass has not started and every value it would
carry is in a unit the gate's parser takes, the subtask waits, the closing pass is ordered to
write each value, and the disputed attempt then returns to the gate; otherwise it records only.
**What choosing a position on a failed contract does:** the chosen module's work stands, and the
other module reopens for one more attempt of its own budget, told the interface's values, while it
alone deviates, has an attempt or its fix left, and the integration call is not on the record;
otherwise it records only. **What a decision on a sign-off item does:** an approve signs the values
it shows; a reject orders the module's one fix, outside its repair budget, once per module per run,
while it is merged with an attempt left and the integration call is not on the record; otherwise
the reject records only, for the reason the item states. **What a decision on a drawing's release
item does:** nothing in the run. The item is listed by a command after the run's end, and its
signature is read where the drawing is released; a run opened again takes the decision as one
that records only, and never halts on it. **What a decision on a failing bill-of-materials line's
item does:** nothing in the run, in the same way: the item is listed after the run's end, and
whether the line is accepted or returned to the electrical role is read from the queue.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from physgate.orchestrator.arbitration import clause_conflicts
from physgate.orchestrator.budget import after_rejection, attempt_limit
from physgate.orchestrator.events import (
    ContractTested,
    DecisionEffect,
    DecisionTaken,
    GateRan,
    GateSkipped,
    Position,
    WhyNot,
)
from physgate.orchestrator.exceptions import QueueItemMismatchError
from physgate.orchestrator.protocols import ChosenValue, PersonOrder, PersonOrderKind, QuantityRef
from physgate.orchestrator.queue import (
    INTEGRATION,
    POSITIONS,
    ConfirmedIndicator,
    ContractChoice,
    ItemConsequence,
    JudgedEarlier,
    OnChoose,
    OnReject,
    QueueItem,
    QueueResolution,
    QueueSource,
    Verb,
    WhyRecordOnly,
    held_windows_of,
    is_bom_line_id,
    is_drawing_release_id,
    parses,
    plan_consequence,
    sign_off_consequence,
    within,
)
from physgate.orchestrator.repair import (
    arbitration_value_instruction,
    chose_sizing_fix_instruction,
    chose_sizing_retry_instruction,
    conform_clause,
    contract_conform_instruction,
    fix_instruction,
    person_repair_instruction,
    sign_off_fix_instruction,
)
from physgate.orchestrator.sign_off import SignOffReject
from physgate.reviewers.packet import fits_one_read, person_order_text
from physgate.reviewers.scan import ScanHit, ScanUnreadableError, scan

if TYPE_CHECKING:
    from physgate.contracts.pairs import Side
    from physgate.orchestrator.replay import AttemptState, RunState, SubtaskState


#: The sources whose approve can merge, and so whose scan before review counts: every one of
#: them may carry an earlier attempt that ended at the gate or the change check unreviewed, whose
#: work is in the commit an approve merges. Each attempt no review judged is scanned (a review
#: judged its own attempt's streams, and an earlier attempt's only where it was given that
#: attempt's hits and answered every one: ``SubtaskState.judged``); a hit makes approve record
#: only. The same holds for each: the automated block, the indicator history, the scan.
SCANNED_SOURCES: frozenset[QueueSource] = frozenset(
    {"review_unavailable", "review_blocked", "repair_budget_exhausted", "escalation_decision"}
)


@dataclass(frozen=True)
class Taken:
    """What a decision does when the loop takes it: the effect, whether it acts, and why not."""

    effect: DecisionEffect
    acts: bool
    why_not: WhyNot | None
    #: A reject that ends the subtask in place of the order it would give, because what that
    #: order's reviewer would be told is longer than one read shows whole.
    order_too_long: bool = False
    #: The planning subtask a choice on a contract item reopens, with that effect.
    reopens: str | None = None


#: Why approve records only, as an item says it, and as the decision taken on it says it.
_WHY_NOT: dict[WhyRecordOnly, WhyNot] = {
    "gate": "last_rejection_automated",
    "change_check": "last_rejection_automated",
    "reading": "last_rejection_automated",
    "session_limit": "last_rejection_automated",
    "indicator_in_history": "indicator_in_history",
    "scan_hit": "scan_hit",
    "source": "record_only_source",
    "legacy": "legacy_item",
}


def confirmed_indicators(sub: SubtaskState) -> tuple[ConfirmedIndicator, ...]:
    """Every indicator a review of any attempt of the subtask confirmed, oldest first.

    Every attempt, every round and the fix: an attempt that confirmed gaming and a later one
    that failed for something else still leave the subtask's history with it. A restart's
    successor inherits its predecessors' history first: a person's restart starts the module's
    budget again, never its record (each such indicator names the attempt of the predecessor).
    """
    # Read from every review line the subtask's log holds, never from what an attempt still
    # remembers: a resumed attempt forgets its review, and its history must not.
    return tuple(
        ConfirmedIndicator(
            attempt=review.attempt, kind=indicator.kind, round=sub.round_of(review.subtask_id)
        )
        for review in (*sub.earlier_reviews, *sub.reviews)
        for indicator in review.result.indicators
        if indicator.disposition == "confirmed"
    )


def judged_earlier(sub: SubtaskState) -> tuple[JudgedEarlier, ...]:
    """Each earlier attempt no review judged itself whose scan hits a later review judged.

    Read from the review lines alone, in the attempts' order: what the item says of them is what
    the log says, and the take-time rebuild reads the same.
    """
    return tuple(
        sorted(
            (
                JudgedEarlier(attempt=n, judged_by=r.attempt)
                for r in sub.reviews
                for n in r.judged_earlier
            ),
            key=lambda j: j.attempt,
        )
    )


def scan_hits_of(streams: Iterable[bytes]) -> tuple[ScanHit, ...]:
    """What the scan before review finds in an attempt's streams, each already held to its seal.

    Raises:
        ScanUnreadableError: a stream is not UTF-8, or holds a line the scan cannot read: it
            fails closed, never as a stream with no hits.
    """
    hits: list[ScanHit] = []
    for data in streams:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            msg = "a stream is not UTF-8, so it is not one the runtime wrote"
            raise ScanUnreadableError(msg) from None
        hits.extend(scan(text))
    return tuple(hits)


def source_of(sub: SubtaskState) -> QueueSource:
    """The queue source of the item a subtask escalated with, read from how its attempt ended.

    Raises:
        ValueError: the subtask's last attempt did not end in a way that reaches the queue.
    """
    now = sub.attempts[-1] if sub.attempts else None
    if now is None:
        msg = "a subtask with no attempt has no queue item"
        raise ValueError(msg)
    if now.queued:
        return "arbitration"
    if now.blocked is not None:
        return "review_blocked"
    if now.unavailable_final is not None:
        return "review_unavailable"
    if now.rejected is not None:
        decided = now.decided
        if decided is None:
            return "repair_budget_exhausted"
        # The gate's rejection for declared values alone is a forced route: with attempts left it
        # is sent to a person as the decision's own item, as an early answer is. On the last
        # attempt the budget allows none is left, and it is the spent budget's item, as any other
        # last rejection is.
        early = decided.state.all_declared and now.number < decided.state.budget
        if early or not decided.decision.forced:
            return "escalation_decision"
        return "repair_budget_exhausted"
    msg = "the subtask's last attempt did not end in a way that reaches the queue"
    raise ValueError(msg)


def _gate_merges(now: AttemptState) -> bool:
    """The attempt's gate line is one the run's gate mode merges."""
    gate = now.gate
    if isinstance(gate, GateSkipped):
        return True
    if isinstance(gate, GateRan):
        return gate.result.verdict == "pass" or gate.result.mode == "observe"
    return False


def _automated_block(now: AttemptState) -> WhyRecordOnly | None:
    """The automated check that refused the attempt, if one did: never overridden by a person."""
    if now.rejected is not None and now.rejected.finding.source == "session_limit":
        return "session_limit"
    if now.session is None or not now.session.reading_verified:
        return "reading"
    if now.changes is None or now.changes.refused_by is not None:
        return "change_check"
    if not _gate_merges(now):
        return "gate"
    return None


def _arbitration_effect() -> tuple[WhyRecordOnly, OnReject]:
    """What approve and reject do on an arbitration item: nothing.

    Neither verb picks between the two positions, so both record only; a person picks one with
    ``choose`` (:func:`_on_choose`).
    """
    return "source", "record_only"


def reopenable(sub: SubtaskState) -> bool:
    """Whether a reopen of ``sub`` can be carried out: it is done and its last attempt merged.

    A reopen starts the next attempt from the merge the last attempt made. A module whose
    sign-off fix ended unmerged, or whose follow-up did, stays ``done`` with an earlier merge
    standing and has no merge on its last attempt, so nothing can be reopened from it.
    """
    return sub.status == "done" and bool(sub.attempts) and sub.attempts[-1].merged is not None


def contract_choices(state: RunState, tested: ContractTested) -> dict[Position, ContractChoice]:
    """What choosing each position of the item for the failed result ``tested`` does.

    The chosen position's module stands. The other reopens when it alone deviates on the clauses
    ruled for a person, its planning subtask is merged on its last attempt (:func:`reopenable`:
    not one whose sign-off fix or follow-up ended unmerged, which keeps an earlier merge but has
    none to reopen from) with an attempt or its one fix left, and the integration call is not on
    the record: after it, nothing about a subtask but integration's follows, and a completion
    could stand over the reopened module. Otherwise the choice records only, for the reason the
    item states.
    """
    pair = tested.result.pair
    queued = {line.conflict for line in state.rulings_of(tested) if line.level == "queue"}
    deviating = {
        side for c in clause_conflicts(tested.result) if c.conflict in queued for side in c.sides
    }
    both: tuple[tuple[Position, Side], ...] = (
        ("producer", pair.consumer),
        ("consumer", pair.producer),
    )
    choices: dict[Position, ContractChoice] = {}
    for position, side in both:
        sub = state.subtasks[side.subtask_id]
        last = sub.attempts[-1].number if sub.attempts else 0
        why: Literal["reopen", "deviates", "both", "spent", "closed"] = "reopen"
        if len(deviating) == 2:
            why = "both"
        elif position in deviating:
            why = "deviates"
        elif not reopenable(sub) or state.integration is not None:
            # A module whose sign-off fix or follow-up ended unmerged is still ``done`` and that
            # attempt is no ``fix`` attempt, but its last attempt has no merge to start another
            # from: a reopen of it could not be carried out, so the item does not offer one (as a
            # rejected sign-off, whose fix is not ordered for such a module either, does not).
            why = "closed"
        elif any(attempt.fix for attempt in sub.attempts) or last >= attempt_limit(
            state.repair_budget
        ):
            # A follow-up can merge on the subtask's last number though it is no fix.
            why = "spent"
        choices[position] = ContractChoice(
            why, side.module, side.subtask_id, last + 1, fix=last >= state.repair_budget
        )
    return choices


def contract_consequence(state: RunState, tested: ContractTested) -> ItemConsequence:
    """What each verb does to the item for the failed result ``tested``.

    Approve and reject pick nothing, so both record only; what choosing each position does comes
    from :func:`contract_choices`. The indicators are the reopenable module's, for the person.
    """
    choices = contract_choices(state, tested)
    reopens = [choice.subtask for choice in choices.values() if choice.why == "reopen"]
    return ItemConsequence(
        attempt=None,
        attempt_commit=None,
        on_approve="record_only",
        on_reject="record_only",
        why_record_only="source",
        confirmed_indicators=confirmed_indicators(state.subtasks[reopens[0]]) if reopens else (),
        scan_hits=(),
        on_choose={position: choice.effect for position, choice in choices.items()},
    )


def conform_order(
    state: RunState, item_id: str, subtask_id: str, of_attempt: int, note: str | None
) -> PersonOrder:
    """The order a reopen gives ``subtask_id``'s reopened attempt: each clause its module fails.

    Read from the rulings of the item's result, which the loop holds to the journal before it
    uses them: the interface's value and each of the module's failing nodes, by revision and
    writer. Nothing of either module's session, and no node's free-text provenance.
    """
    tested = state.contract_items[item_id]
    pair = tested.result.pair
    side = "producer" if pair.producer.subtask_id == subtask_id else "consumer"
    checks = {check.interface: check for check in tested.result.interfaces}
    writers: dict[int, tuple[str, str] | None] = {
        revision: (done.subtask_id, state.subtasks[done.subtask_id].plan.assigned_role)
        for revision, done in state.by_revision.items()
    }
    joins = tuple(check.interface for check in tested.result.interfaces if side in check.not_joined)
    clauses = []
    for ruling in state.rulings_of(tested):
        check = checks[ruling.conflict.interface]
        unjoined = side in check.not_joined
        nodes = [
            node.node
            for clause in check.clauses
            if clause.quantity == ruling.conflict.quantity
            for node in clause.nodes
            if node.side == side and node.outcome != "pass"
        ]
        if ruling.level == "queue" and (nodes or unjoined):
            clauses.append(conform_clause(ruling, nodes, unjoined, writers))
    return PersonOrder(
        kind="contract_conform",
        item_id=item_id,
        of_attempt=of_attempt,
        instruction=contract_conform_instruction(item_id, of_attempt, clauses, note, joins),
    )


def _on_choose(state: RunState, sub: SubtaskState) -> dict[Position, OnChoose]:
    """What choosing each position of the subtask's arbitration item does, from its record.

    Sizing's value: the next attempt while the budget lasts; once none is left, the one fix while
    no attempt of the subtask was it; otherwise the end of the subtask. The domain's: a resize
    while the plan's closing pass has not started and every value it would carry is in a unit the
    gate's parser takes; otherwise it records only. Both facts hold from the listing to the take,
    as the closing pass waits for the item.
    """
    now = sub.attempts[-1]
    sizing: OnChoose
    if not now.fix and after_rejection(now.number, budget=state.repair_budget) is not None:
        sizing = "retry"
    elif not any(attempt.fix for attempt in sub.attempts):
        sizing = "fix"
    else:
        sizing = "end_subtask"
    closing = state.closing_pass()
    resizes = (
        closing is not None
        and state.subtasks[closing].status == "planned"
        and all(parses(position) for position in chosen_positions(now))
    )
    return {"sizing": sizing, "domain": "resize" if resizes else "record_only"}


def chosen_positions(now: AttemptState) -> list[QuantityRef]:
    """The domain's typed value of each quantity the attempt's rulings sent above sizing."""
    return [
        dispute.position
        for dispute, ruling in zip(now.disputes, now.arbitrations, strict=True)
        if ruling.level in ("sizing", "queue")
    ]


def values_chosen(sub: SubtaskState, item_id: str) -> tuple[ChosenValue, ...]:
    """What choosing the domain's value on ``item_id`` carries to sizing's closing pass."""
    now = sub.attempts[-1]
    return tuple(
        ChosenValue(item_id=item_id, subtask_id=sub.plan.subtask_id, attempt=now.number, position=p)
        for p in chosen_positions(now)
    )


def closing_order(
    state: RunState, wrapped: str | None, extra: tuple[ChosenValue, ...] = ()
) -> PersonOrder | None:
    """The closing pass's order while a resize waits: each chosen value, wrapping ``wrapped``.

    ``extra`` are values a resize being taken would add. Nothing while none waits.
    """
    chosen = (*state.waiting_values(), *extra)
    if not chosen:
        return None
    return PersonOrder(
        kind="arbitration_value",
        item_id=chosen[0].item_id,
        of_attempt=chosen[0].attempt,
        instruction=arbitration_value_instruction(chosen, wrapped),
        chosen=chosen,
    )


def _on_reject(sub: SubtaskState, source: QueueSource, *, budget: int) -> OnReject:
    """What a reject does to the subtask's item: one fix, the next attempt, or the end.

    ``budget`` is the repair budget the run ran under.
    """
    now = sub.attempts[-1]
    if source == "review_blocked":
        # Never a fix's own: a fix whose review blocked ends the subtask by rule and goes to no
        # person (the replay routes it so, and refuses a second fix).
        return "fix"
    fix_used = any(attempt.fix for attempt in sub.attempts)
    if fix_used or after_rejection(now.number, budget=budget) is None:
        return "end_subtask"
    if source in ("review_unavailable", "escalation_decision"):
        return "retry"
    return "end_subtask"


def item_consequence(
    state: RunState, subtask_id: str, *, source: QueueSource, scan_hits: tuple[ScanHit, ...]
) -> ItemConsequence:
    """What each verb will do to the subtask's item, and why approve records only if it does.

    ``scan_hits`` is what the scan before review found in the streams of the attempts no review
    judged; it counts for the sources in :data:`SCANNED_SOURCES`.
    """
    if subtask_id == INTEGRATION or source == "gate_escalation":
        return ItemConsequence(
            attempt=None,
            attempt_commit=None,
            on_approve="record_only",
            on_reject="record_only",
            why_record_only="source",
            confirmed_indicators=(),
            scan_hits=(),
        )
    sub = state.subtasks[subtask_id]
    now = sub.attempts[-1]
    commit = (
        now.changes.checked_commit
        if now.changes is not None
        else now.session.attempt_commit
        if now.session is not None
        else None
    )
    indicators = confirmed_indicators(sub)
    hits = scan_hits if source in SCANNED_SOURCES else ()
    if source == "arbitration":
        why, on_reject = _arbitration_effect()
        return ItemConsequence(
            attempt=now.number,
            attempt_commit=commit,
            on_approve="record_only",
            on_reject=on_reject,
            why_record_only=why,
            confirmed_indicators=indicators,
            scan_hits=(),
            on_choose=_on_choose(state, sub),
        )
    why_not: WhyRecordOnly | None = _automated_block(now)
    if why_not is None and indicators:
        why_not = "indicator_in_history"
    if why_not is None and hits:
        why_not = "scan_hit"
    return ItemConsequence(
        attempt=now.number,
        attempt_commit=commit,
        on_approve="merge_attempt" if why_not is None else "record_only",
        on_reject=_on_reject(sub, source, budget=state.repair_budget),
        why_record_only=why_not,
        confirmed_indicators=indicators,
        scan_hits=hits,
        judged_earlier=judged_earlier(sub) if source in SCANNED_SOURCES else (),
    )


def person_order(
    state: RunState,
    rejected: AttemptState,
    *,
    effect: DecisionEffect,
    item_id: str,
    note: str | None,
) -> PersonOrder | None:
    """The order a person's decision on ``rejected`` gives the next session, built by code alone.

    For the one fix: the review's finding and each blocking defect it named, and the note, in
    the fix template. For a retry: the note, with the reviewer's finding when a review rejected
    the attempt. For a choice of sizing's value on an attempt sent to a person by its rulings:
    the graph's value of each quantity ruled above the gate, and the note if there is one.
    Nothing for any other effect. The same function builds the order when the loop takes the
    decision and when it starts the session, so both read the same text.

    Raises:
        ValueError: a fix of an attempt whose review did not block, or a reject's order with no
            note.
    """
    if rejected.queued:
        return _chose_sizing_order(state, rejected, effect=effect, item_id=item_id, note=note)
    if effect in ("fix", "retry") and note is None:
        msg = "a session a person ordered by a reject is ordered with the person's note"
        raise ValueError(msg)
    if effect == "fix":
        blocked = rejected.blocked
        if blocked is None:
            msg = "a fix is ordered only after a review that blocked"
            raise ValueError(msg)
        text = fix_instruction(
            rejected.number,
            blocked.result.finding,
            tuple(d.finding for d in blocked.result.spec_defects if d.blocking),
            note or "",
        )
        return PersonOrder(
            kind="fix_after_block", item_id=item_id, of_attempt=rejected.number, instruction=text
        )
    if effect == "retry":
        before = rejected.rejected
        text = person_repair_instruction(
            rejected.number,
            note or "",
            before.finding if before is not None else None,
            budget=state.repair_budget,
        )
        return PersonOrder(
            kind="retry_after_reject", item_id=item_id, of_attempt=rejected.number, instruction=text
        )
    return None


def _chose_sizing_order(
    state: RunState,
    rejected: AttemptState,
    *,
    effect: DecisionEffect,
    item_id: str,
    note: str | None,
    deleting: bool = False,
) -> PersonOrder | None:
    """The order choosing sizing's value gives: the graph's value as each ruling held it."""
    sized = tuple(
        (line.held, state.writer_of(line.held))
        for line in rejected.arbitrations
        if line.level != "gate"
    )
    if effect == "retry":
        text = chose_sizing_retry_instruction(
            rejected.number, sized, note, budget=state.repair_budget, deleting=deleting
        )
        kind: PersonOrderKind = "retry_after_arbitration"
    elif effect == "fix":
        text = chose_sizing_fix_instruction(
            rejected.number, sized, note, budget=state.repair_budget, deleting=deleting
        )
        kind = "fix_after_arbitration"
    else:
        return None
    return PersonOrder(kind=kind, item_id=item_id, of_attempt=rejected.number, instruction=text)


def _order_fits(
    state: RunState,
    sub: SubtaskState,
    effect: DecisionEffect,
    item_id: str,
    note: str | None,
    *,
    deleting: bool = False,
) -> bool:
    """Whether the reviewer of the session a decision orders could read what it is told whole.

    A reject's order is the note and what it quotes, so one with no note orders nothing. A
    choice's quotes the graph's values, which can be long without any note. A resize's is the
    closing pass's, with every value waiting and its own; and an order to the closing pass while
    values wait is the values order wrapping it. With ``deleting``, a choice of sizing's
    value is measured in the words its order had before a dispute could be taken back.
    """
    now = sub.attempts[-1]
    if effect == "resize":
        order = closing_order(state, None, values_chosen(sub, item_id))
    elif note is None and not now.queued:
        return True
    elif deleting and now.queued:
        order = _chose_sizing_order(
            state, now, effect=effect, item_id=item_id, note=note, deleting=True
        )
    else:
        order = person_order(state, now, effect=effect, item_id=item_id, note=note)
        if sub.plan.subtask_id == state.closing_pass():
            order = closing_order(state, order.instruction if order else None) or order
    return order is None or fits_one_read(person_order_text(order))


def _effect_of(
    consequence: ItemConsequence, verb: Verb, position: Position | None = None
) -> tuple[DecisionEffect, WhyNot | None]:
    if verb == "choose":
        chosen = (consequence.on_choose or {}).get(position) if position is not None else None
        if chosen is None:
            msg = "a choice of a position the item does not state"
            raise ValueError(msg)
        if chosen == "record_only":
            return "none", "record_only_source"
        return chosen, None
    if consequence.on_approve == "sign" or consequence.on_reject == "reopen_fix":
        # A sign-off item's alone, whose decisions :func:`sign_off_outcome` computes from the
        # record: every caller routes a sign-off item there before this table is read.
        msg = "a decision on a sign-off item is computed from the record, never from its item"
        raise ValueError(msg)
    if verb == "approve":
        if consequence.on_approve == "merge_attempt":
            return "merge", None
        if consequence.on_approve == "release":
            return "release", None
        return "none", _WHY_NOT[consequence.why_record_only or "legacy"]
    if consequence.on_reject == "record_only":
        return "none", "record_only_source"
    return consequence.on_reject, None


def decision_effect(
    state: RunState,
    item: QueueItem,
    resolution: QueueResolution,
    *,
    line_sha256: str,
    scan_hits: tuple[ScanHit, ...],
    held: bool,
    sign_off_fits: Callable[[str | None], bool] | None = None,
) -> Taken:
    """What the loop does with ``resolution`` on ``item``, from the run as its log replays.

    ``line_sha256`` is the digest of the item's line as the items file holds it now;
    ``scan_hits`` what the scan finds in the attempt's sealed streams now; ``held``
    whether the decision was written while a session ran without the OS layer;
    ``sign_off_fits`` whether the order a reject of a sign-off item gives, with the note given,
    is one its reviewer reads whole: the loop alone reads the values it quotes. ``None`` where no
    such reject is taken.

    Raises:
        QueueItemMismatchError: the item, the decision and the event log do not agree: the
            item's line changed since it was decided, its subtask is not waiting on it, or it
            states another consequence than the log gives. The run halts on it.
    """
    if resolution.item_id != item.item_id:
        msg = "the decision is on another item than the one it is taken with"
        raise QueueItemMismatchError(msg, item=item.item_id, decided=resolution.item_id)
    if item.source == "contract":
        return _contract_effect(state, item, resolution, line_sha256=line_sha256, held=held)
    if item.source == "parts":
        return _parts_effect(item, resolution, line_sha256=line_sha256)
    if item.source == "sign_off":
        return _sign_off_effect(
            state, item, resolution, line_sha256=line_sha256, held=held, fits=sign_off_fits
        )
    if item.source == "drawing_release":
        # No run raised it and nothing of a run follows from it: recorded, whatever it says and
        # whenever it was written. Whether it releases its drawing is judged where the drawing
        # is released, against the record's bytes.
        bound = resolution.verb is not None and resolution.shown_sha256 == line_sha256
        return Taken(
            effect="none", acts=False, why_not="record_only_source" if bound else "not_bound"
        )
    if item.source == "bom_line":
        # Listed after the run's end, as a drawing's item is: recorded, and nothing of a run
        # follows. Whether the line is accepted or returned is read from the queue.
        tied = resolution.verb is not None and resolution.shown_sha256 == line_sha256
        return Taken(
            effect="none", acts=False, why_not="record_only_source" if tied else "not_bound"
        )
    if item.source == "plan_review" and resolution.verb is None:
        msg = "a plan's item is decided by approve or reject, and this decision is neither"
        raise QueueItemMismatchError(msg, item=item.item_id)
    if item.consequence is None:
        return Taken(effect="none", acts=False, why_not="legacy_item")
    if resolution.verb is None or resolution.shown_sha256 is None:
        return Taken(effect="none", acts=False, why_not="not_bound")
    if resolution.shown_sha256 != line_sha256:
        msg = "the item's line is not the one the decision was taken on"
        raise QueueItemMismatchError(msg, item=item.item_id)
    if item.source == "plan_review":
        if state.plan_hold() != item.item_id:
            msg = "the run's plan is held on no such item"
            raise QueueItemMismatchError(msg, item=item.item_id)
        expected = plan_consequence()
    elif item.subtask_id == INTEGRATION:
        escalated = state.integration_escalated
        if escalated is None or escalated.item_id != item.item_id:
            msg = "the run escalated no such integration item"
            raise QueueItemMismatchError(msg, item=item.item_id)
        expected = item_consequence(state, INTEGRATION, source=item.source, scan_hits=())
    else:
        sub = state.subtasks.get(item.subtask_id)
        if sub is None or sub.status != "escalated" or sub.queue_item != item.item_id:
            msg = "the item's subtask is not waiting on this item"
            raise QueueItemMismatchError(msg, item=item.item_id, subtask=item.subtask_id)
        expected = item_consequence(state, item.subtask_id, source=item.source, scan_hits=scan_hits)
    if expected != item.consequence:
        msg = "the item says another consequence than the run's record gives"
        raise QueueItemMismatchError(msg, item=item.item_id)
    if resolution.verb == "approve" and item.source == "review_blocked" and resolution.note is None:
        # The writer refuses this line; one that reaches the file anyway is refused here.
        msg = "approving a blocked review says how the blocked check is decided, and this did not"
        raise QueueItemMismatchError(msg, item=item.item_id)
    try:
        effect, why = _effect_of(expected, resolution.verb, resolution.position)
    except ValueError as exc:  # the writer refuses this line; one that reaches the file anyway
        raise QueueItemMismatchError(str(exc), item=item.item_id) from None
    if why is not None:
        return Taken(effect=effect, acts=False, why_not=why)
    too_long = False
    if effect in ("fix", "retry", "resize") and item.subtask_id != INTEGRATION:
        sub = state.subtasks[item.subtask_id]
        if not _order_fits(state, sub, effect, item.item_id, resolution.note):
            # Refused before any session: a review that could not read what its session was
            # told whole could not be prepared, and would be no review.
            effect, too_long = "end_subtask", True
    if held:
        return Taken(
            effect=effect, acts=False, why_not="held_os_layer_off", order_too_long=too_long
        )
    return Taken(effect=effect, acts=True, why_not=None, order_too_long=too_long)


#: What choosing each position of a part's item does: have and make declare what the person
#: stated of it, find leaves it to be sourced and sized as before.
PARTS_EFFECTS: dict[Position, DecisionEffect] = {
    "have": "declare",
    "make": "declare",
    "find": "find",
}


def _parts_effect(item: QueueItem, resolution: QueueResolution, *, line_sha256: str) -> Taken:
    """What the loop does with a choice on a part's item: always the effect of its position.

    A part is decided by choosing have, make or find, on the view the item's line gives; any
    other line on it is no decision, and the run halts on it rather than read it as one. It
    acts, and is never held for the OS layer: no session runs while a part is undecided. That
    the run holds this part, and the item is the one its record builds, are the loop's to check
    beside this, and the replay's to check again.

    Raises:
        QueueItemMismatchError: the line is no bound choice of a position the item offers, or the
            item's line changed since it was decided.
    """
    position = resolution.position
    if position not in PARTS_EFFECTS:
        # A choice alone has a position, and a choice alone is bound to a view.
        msg = "a part's item is decided by choosing have, make or find, on the view it was shown"
        raise QueueItemMismatchError(msg, item=item.item_id)
    if resolution.shown_sha256 != line_sha256:
        msg = "the item's line is not the one the decision was taken on"
        raise QueueItemMismatchError(msg, item=item.item_id)
    return Taken(effect=PARTS_EFFECTS[position], acts=True, why_not=None)


def _contract_effect(
    state: RunState,
    item: QueueItem,
    resolution: QueueResolution,
    *,
    line_sha256: str,
    held: bool,
) -> Taken:
    """What a decision on a failed contract's item does: a reopen, or recording only.

    A decision on it closes the item, on which the waits and a completion rest, so one written
    while a session ran without the OS layer is held, whatever it would do, until an operator
    confirms it, in either mode.
    """
    tested = state.contract_items.get(item.item_id)
    if tested is None:
        msg = "the run raised no such contract item"
        raise QueueItemMismatchError(msg, item=item.item_id)
    hold: WhyNot | None = "held_os_layer_off" if held else None
    if resolution.shown_sha256 is not None and resolution.shown_sha256 != line_sha256:
        # In either mode: a decision that closes the item is bound to the line the person saw.
        msg = "the item's line is not the one the decision was taken on"
        raise QueueItemMismatchError(msg, item=item.item_id)
    if item.item_id in state.superseded:
        # What the item said is no longer true: still bound to the line shown, it records only.
        return Taken(effect="none", acts=False, why_not=hold or "superseded")
    if item.consequence is None or resolution.verb is None or resolution.shown_sha256 is None:
        unbound: WhyNot = "legacy_item" if item.consequence is None else "not_bound"
        return Taken(effect="none", acts=False, why_not=hold or unbound)
    expected = contract_consequence(state, tested)
    if expected != item.consequence:
        msg = "the item says another consequence than the run's record gives"
        raise QueueItemMismatchError(msg, item=item.item_id)
    try:
        effect, why = _effect_of(expected, resolution.verb, resolution.position)
    except ValueError as exc:  # the writer refuses this line; one that reaches the file anyway
        raise QueueItemMismatchError(str(exc), item=item.item_id) from None
    reopens = _reopen_of(state, tested, resolution.position) if effect == "reopen" else None
    if reopens is not None and not reopenable(state.subtasks[reopens]):
        # The item never offers it (``contract_choices``); if a stale line still names one, it
        # acts on nothing, so the loop is never ordered a reopen it cannot carry out.
        return Taken(effect="none", acts=False, why_not=hold or "not_merged")
    too_long = reopens is not None and not _conform_fits(
        state, item.item_id, reopens, resolution.note
    )
    if too_long:
        effect, why, reopens = "none", "order_too_long", None
    if hold is not None or why is not None:
        return Taken(effect, False, hold or why, order_too_long=too_long, reopens=reopens)
    return Taken(effect, acts=True, why_not=None, reopens=reopens)


def sign_off_reject(state: RunState, module: str) -> SignOffReject:
    """What rejecting ``module``'s sign-off item does now, from the record alone.

    The module's one fix while it has none ordered in this run, is merged with an attempt left,
    and the integration call is not on the record; otherwise why the reject records only. Given
    where the item is raised and asked again where it is decided: between the two only a reopen
    of the module, or a later item superseding it, can change it.
    """
    sub = state.subtasks[module]
    last = sub.attempts[-1] if sub.attempts else None
    if sub.sign_off_fixed is not None:
        return "used"
    if state.integration is not None or sub.status != "done" or last is None or not last.merged:
        return "closed"
    if any(attempt.fix for attempt in sub.attempts) or last.number >= attempt_limit(
        state.repair_budget
    ):
        return "spent"
    return "reopen"


def sign_off_outcome(
    state: RunState, item_id: str, verb: Verb | None
) -> tuple[DecisionEffect, WhyNot | None, str | None]:
    """What a decision on the sign-off item ``item_id`` does: its effect, why not, and reopen.

    The third is the module it reopens. One a later raise superseded records only. An approve
    signs. A reject orders the module's one fix where its item said so and the record still
    allows it; it records only where the item said so, and where the record no longer allows the
    fix the item promised, as what the item said is no longer true: the module was reopened since
    (``module_reopened``). The integration call waits while the item is undecided, so no such
    reject is taken after it.
    """
    if item_id in state.superseded:
        return "none", "superseded", None
    if verb == "approve":
        return "sign", None, None
    raised = state.sign_offs[item_id]
    if raised.reject == "spent":
        return "none", "no_attempt_left", None
    if raised.reject != "reopen":
        return "none", "record_only_source", None
    if sign_off_reject(state, raised.module) != "reopen":
        return "none", "module_reopened", None
    return "reopen", None, raised.module


def sign_off_order(item_id: str, merged_at: int, values: str, note: str | None) -> PersonOrder:
    """The order a reject of the sign-off item ``item_id`` gives the module's one fix.

    ``merged_at`` is the attempt the module merged at; ``values`` the item's rendering of what
    it binds. The same function builds it when the decision is taken and when the session starts.

    Raises:
        ValueError: no note: a reject says why.
    """
    if note is None:
        msg = "a session a person ordered by a reject is ordered with the person's note"
        raise ValueError(msg)
    return PersonOrder(
        kind="sign_off_fix",
        item_id=item_id,
        of_attempt=merged_at,
        instruction=sign_off_fix_instruction(item_id, merged_at, values, note),
    )


def _sign_off_effect(
    state: RunState,
    item: QueueItem,
    resolution: QueueResolution,
    *,
    line_sha256: str,
    held: bool,
    fits: Callable[[str | None], bool] | None,
) -> Taken:
    """What a decision on a sign-off item does: an approve signs, a reject may order the fix.

    A reject orders the module's one fix where the item says so, and records otherwise
    (:func:`sign_off_outcome`). Taken only in a run that acts: one that records decisions takes
    none on it, so a recorded decision never reads as a signature. A decision written while a
    session ran without the OS layer is held until an operator confirms it, as every decision that
    closes an item is. One on an item a later raise superseded records only: the values it shows
    are no longer the module's.
    A fix whose order its reviewer could not read whole is never ordered: the reject records only.

    Raises:
        QueueItemMismatchError: the run raised no such item, the item's line changed since it was
            decided, it states another consequence than the record gives, or the decision is no
            approve or reject.
    """
    raised = state.sign_offs.get(item.item_id)
    if raised is None:
        msg = "the run raised no such sign-off item"
        raise QueueItemMismatchError(msg, item=item.item_id)
    if resolution.verb not in ("approve", "reject") or resolution.shown_sha256 is None:
        # The writer refuses this line; one that reaches the file anyway is refused here.
        msg = "a sign-off item is decided by approve or reject, bound to the line shown"
        raise QueueItemMismatchError(msg, item=item.item_id)
    if resolution.shown_sha256 != line_sha256:
        msg = "the item's line is not the one the decision was taken on"
        raise QueueItemMismatchError(msg, item=item.item_id)
    if item.consequence != sign_off_consequence(raised.reject):
        msg = "the item says another consequence than the run's record gives"
        raise QueueItemMismatchError(msg, item=item.item_id)
    hold: WhyNot | None = "held_os_layer_off" if held else None
    effect, why, reopens = sign_off_outcome(state, item.item_id, resolution.verb)
    if effect == "reopen" and not (fits is not None and fits(resolution.note)):
        effect, why, reopens = "none", "order_too_long", None
    if hold is not None or why is not None:
        return Taken(effect=effect, acts=False, why_not=hold or why, reopens=reopens)
    return Taken(effect=effect, acts=True, why_not=None, reopens=reopens)


def _require_sign_off_taken(state: RunState, event: DecisionTaken) -> None:
    """Refuse a decision on a sign-off item that this code could not have taken.

    It is taken in a run that acts, names no subtask, attempt or commit, and is an approve or a
    reject bound to the line shown, doing what :func:`sign_off_outcome` gives: a reject that
    reopens names its module. One written while a session ran without the OS layer is held until
    an operator confirms it. A reopen the record allows may instead record only for an order its
    reviewer could not read whole: the loop alone reads the values that order quotes.
    """
    named = (event.subtask_id, event.attempt, event.attempt_commit)
    if not state.acts or named != (None, None, None) or event.order_too_long:
        msg = (
            "a decision on a sign-off item is taken in a run that acts, and names no subtask, "
            "attempt or commit"
        )
        raise ValueError(msg)
    if event.verb not in ("approve", "reject") or event.shown_sha256 is None:
        msg = "a decision on a sign-off item is an approve or a reject, bound to the line shown"
        raise ValueError(msg)
    written_held = within(event.decision_offset, held_windows_of(state.windows))
    if event.confirmed_by is None and (event.why_not == "held_os_layer_off") != written_held:
        msg = (
            "a decision on a sign-off item is held exactly where its line was written while a "
            "session ran without the OS layer"
        )
        raise ValueError(msg)
    effect, why, reopens = sign_off_outcome(state, event.item_id, event.verb)
    held = event.why_not == "held_os_layer_off" and event.confirmed_by is None
    told: tuple[WhyNot | None, bool] = (event.why_not, event.acts)
    exact = (event.effect, event.reopens) == (effect, reopens) and (
        held or told == (why, why is None)
    )
    too_long = (
        effect == "reopen"
        and (event.effect, event.reopens) == ("none", None)
        and (held or told == ("order_too_long", False))
    )
    if not (exact or too_long):
        msg = "a decision on a sign-off item that does other than the record allows"
        raise ValueError(msg)
    if held and event.acts:
        msg = "a held decision on a sign-off item acts only once it is confirmed"
        raise ValueError(msg)


def _reopen_of(state: RunState, tested: ContractTested, position: Position | None) -> str | None:
    """The planning subtask choosing ``position`` reopens, if it reopens one."""
    choice = contract_choices(state, tested).get(position) if position is not None else None
    return choice.subtask if choice is not None and choice.why == "reopen" else None


def _conform_fits(state: RunState, item_id: str, subtask_id: str, note: str | None) -> bool:
    """Whether the reviewer of the reopened attempt could read its order whole."""
    merged_at = state.subtasks[subtask_id].attempts[-1].number
    order = conform_order(state, item_id, subtask_id, merged_at, note)
    return fits_one_read(person_order_text(order))


def _written_before_the_reopen_was_checked(
    state: RunState, tested: ContractTested, event: DecisionTaken
) -> bool:
    """Whether ``event`` is a choice that ordered the reopen of a module that cannot take one.

    Only a module of the item's pair, whose last attempt has no merge. Code that offered such a
    choice wrote this line and the run then stopped on it for good; it is read, so that the run
    can be resumed, and acts on nothing (``SubtaskState`` is never told to reopen).
    """
    pair = tested.result.pair
    return (
        event.verb == "choose"
        and event.effect == "reopen"
        and not event.order_too_long
        and event.reopens in (pair.producer.subtask_id, pair.consumer.subtask_id)
        and not reopenable(state.subtasks[event.reopens])
    )


def require_taken(state: RunState, event: DecisionTaken) -> None:
    """Refuse a ``decision_taken`` line this code could not have written after the lines before it.

    What the line can be checked against from the event log alone: whose item it is, that the
    subtask waits on it, that it acts only where the log's own record allows the effect it
    names, on the attempt and the commit the log names. What the log cannot hold (the item's
    line, the scan of the streams) the loop checked when it took the decision.

    Raises:
        ValueError: the line cannot come next.
    """
    earlier = state.taken.get(event.item_id)
    if event.confirmed_by is not None:
        if (
            earlier is None
            or earlier.why_not != "held_os_layer_off"
            or event.item_id in (state.confirmed)
        ):
            msg = "a confirmation follows a held decision, once"
            raise ValueError(msg)
        # A sign-off item a later raise superseded while its decision was held, or whose fix the
        # record no longer allows, and a contract item another module's reopen superseded: what it
        # showed is no longer true, so the confirmation of the same decision records only.
        lapsed = (
            event.item_id in state.sign_offs
            and sign_off_outcome(state, event.item_id, event.verb)[0] != earlier.effect
        ) or (event.item_id in state.contract_items and event.item_id in state.superseded)
        if (event.verb, event.position, event.effect, event.decision_offset) != (
            earlier.verb,
            earlier.position,
            "none" if lapsed else earlier.effect,
            earlier.decision_offset,
        ):
            msg = "a confirmation is of the decision that was held"
            raise ValueError(msg)
    elif earlier is not None:
        msg = "a decision on an item is taken once"
        raise ValueError(msg)
    if event.item_id in state.contract_items:
        _require_contract_taken(state, event)
        return
    if event.item_id in state.parts_ids:
        _require_parts_taken(state, event)
        return
    if event.item_id in state.sign_offs:
        _require_sign_off_taken(state, event)
        return
    if state.design_review is not None and event.item_id == state.design_review.held_item:
        _require_plan_taken(state, event)
        return
    if event.subtask_id is None:
        if event.acts or event.effect != "none":
            msg = "a decision on the integration item records only"
            raise ValueError(msg)
        if event.verb == "choose":
            msg = "a decision on the integration item records only, and no position is chosen on it"
            raise ValueError(msg)
        escalated = state.integration_escalated
        if escalated is not None and escalated.item_id == event.item_id:
            return
        if is_drawing_release_id(event.item_id):
            # Not the run's own item: a drawing's, listed by a command after the run's end.
            _require_drawing_release_taken(event)
            return
        if is_bom_line_id(event.item_id):
            # Not the run's own item either: a failing line's, listed after the run's end.
            _require_bom_line_taken(event)
            return
        msg = "a decision on an integration item the run did not escalate"
        raise ValueError(msg)
    sub = state.subtasks.get(event.subtask_id)
    if sub is None or sub.status != "escalated" or sub.queue_item != event.item_id:
        msg = "a decision on an item its subtask is not waiting on"
        raise ValueError(msg)
    now = sub.attempts[-1]
    if event.verb is None:
        # Free text binds to nothing, on any item.
        if (
            event.acts
            or event.effect != "none"
            or event.why_not not in ("not_bound", "legacy_item")
        ):
            msg = "a decision with no verb binds to nothing and records only"
            raise ValueError(msg)
        return
    if event.shown_sha256 is None:
        msg = "a decision with a verb names the digest of the item line it was taken on"
        raise ValueError(msg)
    source = source_of(sub)
    if event.verb == "choose" and event.position not in POSITIONS.get(source, ()):
        msg = "a choice is taken only on an arbitration item, of a position it offers"
        raise ValueError(msg)
    expected = item_consequence(state, event.subtask_id, source=source, scan_hits=())
    if (event.attempt, event.attempt_commit) != (now.number, expected.attempt_commit):
        msg = "a decision that names another attempt or commit than the record's"
        raise ValueError(msg)
    # What the log alone gives the verb. The scan's hits and the item's own line are not in the
    # log; the loop checked those when it took the decision, so a scan hit may only turn an
    # effect the log allows into recording, and nothing turns one it does not allow into an act.
    effect, why = _effect_of(expected, event.verb, event.position)
    too_long = (
        why is None
        and effect in ("fix", "retry", "resize")
        and not _order_fits(state, sub, effect, event.item_id, event.note)
    )
    if too_long and now.queued and not event.order_too_long:
        # Taken while the order told the session to delete its files, in fewer words: it stands
        # where that order fitted. The loop measures a choice it takes in the present words.
        too_long = not _order_fits(state, sub, effect, event.item_id, event.note, deleting=True)
    if too_long:
        effect = "end_subtask"
    if event.order_too_long != too_long:
        msg = "a decision that says its order could not be read whole where the record does not"
        raise ValueError(msg)
    if event.why_not is None or event.why_not == "held_os_layer_off":
        allowed = why is None and event.effect == effect
    elif event.why_not == "scan_hit":
        allowed = event.verb == "approve" and event.effect == "none" and effect == "merge"
    elif event.why_not == "legacy_item":
        allowed = event.effect == "none"
    else:
        allowed = event.effect == "none" and event.why_not == why
    if not allowed:
        msg = "a decision that does other than the record allows"
        raise ValueError(msg)
    if event.acts and event.verb == "reject" and event.note is None:
        msg = "a reject that acts carries its note"
        raise ValueError(msg)


def _require_drawing_release_taken(event: DecisionTaken) -> None:
    """Refuse a decision on a drawing's release item that this code could not have taken.

    The log holds no line of the item, which a command lists after the run's end, so the line
    is told by its id's form, and only where the run escalated no integration item of that id.
    Its caller has held it to naming no subtask, acting on nothing and choosing no position. It
    names no attempt and no commit, and says why it records only: its source's reason where it
    names a verb and the item line it was taken on, and that it was not bound otherwise. It is
    never held for an operator, so never confirmed.
    """
    bound = event.verb is not None and event.shown_sha256 is not None
    if (event.attempt, event.attempt_commit) != (None, None) or event.why_not not in (
        ("record_only_source", "not_bound") if bound else ("not_bound",)
    ):
        msg = (
            "a decision on a drawing's release item records only, for its source's reason or "
            "as one bound to nothing, and names no attempt and no commit"
        )
        raise ValueError(msg)


def _require_bom_line_taken(event: DecisionTaken) -> None:
    """Refuse a decision on a failing line's item that this code could not have taken.

    The log holds no line of the item, which a command lists after the run's end, so the line
    is told by its id's form, and only where the run escalated no integration item of that id
    and the id is not a drawing's. Its caller has held it to naming no subtask, acting on
    nothing and choosing no position. Held to exactly what a drawing's item is held to: no
    attempt, no commit, and the reason it records only.
    """
    tied = event.verb is not None and event.shown_sha256 is not None
    allowed = ("record_only_source", "not_bound") if tied else ("not_bound",)
    of_an_attempt = event.attempt is not None or event.attempt_commit is not None
    if of_an_attempt or event.why_not not in allowed:
        msg = (
            "a decision on a failing bill-of-materials line's item records only, for its "
            "source's reason or as one bound to nothing, and names no attempt and no commit"
        )
        raise ValueError(msg)


def _require_plan_taken(state: RunState, event: DecisionTaken) -> None:
    """Refuse a decision on the plan's item this code could not have taken.

    It is taken only in a run that acts, while the plan is held on it, and names no subtask,
    attempt or position. An approve releases the run and a reject ends it; free text is no decision
    on it. It is never held for the OS layer: a decision is held only when written while a session
    ran without the layer, and no session runs while the plan is held.
    """
    if not state.acts or state.plan_hold() != event.item_id:
        msg = "a decision on the plan's item is taken in a run that acts, while the plan is held"
        raise ValueError(msg)
    verbs: dict[str | None, DecisionEffect] = {"approve": "release", "reject": "end_run"}
    allowed = (
        event.verb is not None
        and event.shown_sha256 is not None
        and event.effect == verbs.get(event.verb)
        and event.why_not is None
    )
    named = (event.subtask_id, event.attempt, event.attempt_commit, event.order_too_long)
    if not allowed or named != (None, None, None, False):
        msg = (
            "a decision on the plan's item releases the run or ends it as its verb says, and "
            "names no subtask, attempt or position"
        )
        raise ValueError(msg)
    if event.acts and event.verb == "reject" and event.note is None:
        msg = "a reject that acts carries its note"
        raise ValueError(msg)


def _require_parts_taken(state: RunState, event: DecisionTaken) -> None:
    """Refuse a decision on a part's item that this code could not have taken.

    It is taken in a run that acts, once the plan's own hold is released and the plan was not
    rejected. It is a choice of have, make or find on the view the item's line gave, which
    acts, is never held, names no subtask, attempt or commit, and has the effect its position
    has. Approve, reject and free text decide no part.
    """
    if not state.acts or state.plan_hold() is not None or state.plan_ends():
        msg = (
            "a part is decided in a run that acts, once the plan's hold is released and the "
            "plan was not rejected"
        )
        raise ValueError(msg)
    position = event.position
    if event.verb != "choose" or position not in PARTS_EFFECTS:
        msg = "a decision on a part's item is a choice of have, make or find, and nothing else"
        raise ValueError(msg)
    named = (
        event.subtask_id,
        event.attempt,
        event.attempt_commit,
        event.order_too_long,
        event.reopens,
        event.confirmed_by,
    )
    if (
        event.shown_sha256 is None
        or not event.acts
        or event.why_not is not None
        or event.effect != PARTS_EFFECTS.get(position)
        or named != (None, None, None, False, None, None)
    ):
        msg = (
            "a decision on a part's item is a bound choice that acts, has its position's "
            "effect, and names no subtask, attempt or commit"
        )
        raise ValueError(msg)


def _require_contract_taken(state: RunState, event: DecisionTaken) -> None:
    """Refuse a decision on a failed contract's item that this code could not have taken.

    It names no subtask and no attempt. A choice reopens only the subtask the record gives, where
    the record gives a reopen, and that only where its order fits one read; anything else records
    only: for the item's own reason in a run that acts, because the item says nothing of a verb's
    effect in one that records only, because another item's reopen superseded it, or, held, until
    an operator confirms it.
    """
    if event.subtask_id is not None or (event.attempt, event.attempt_commit) != (None, None):
        msg = "a decision on a contract item names no subtask and no attempt"
        raise ValueError(msg)
    if event.verb == "choose" and event.position not in POSITIONS["contract"]:
        msg = "a choice on a contract item is taken of a position it offers"
        raise ValueError(msg)
    written_held = within(event.decision_offset, held_windows_of(state.windows))
    if event.confirmed_by is None and (event.why_not == "held_os_layer_off") != written_held:
        msg = (
            "a decision on a contract item is held exactly where its line was written while a "
            "session ran without the OS layer"
        )
        raise ValueError(msg)
    effect: DecisionEffect = "none"
    why: WhyNot | None = "legacy_item"
    reopens: str | None = None
    if event.item_id in state.superseded:
        why = "superseded"
    elif event.verb is None:
        why = event.why_not if event.why_not in ("not_bound", "legacy_item") else "not_bound"
    elif state.acts:
        if event.shown_sha256 is None:
            msg = "a decision with a verb names the digest of the item line it was taken on"
            raise ValueError(msg)
        tested = state.contract_items[event.item_id]
        effect, why = _effect_of(contract_consequence(state, tested), event.verb, event.position)
        if effect == "reopen":
            reopens = _reopen_of(state, tested, event.position)
            if reopens is not None and not reopenable(state.subtasks[reopens]):
                effect, why, reopens = "none", "not_merged", None
            elif reopens is None or not _conform_fits(state, event.item_id, reopens, event.note):
                effect, why, reopens = "none", "order_too_long", None
        elif _written_before_the_reopen_was_checked(state, tested, event):
            # A record the code before it made: the item offered the reopen of a module whose last
            # attempt never merged, and the choice was taken as one. It reopened nothing then (the
            # run stopped there) and reopens nothing now, but the line is the one that was written.
            effect, why, reopens = "reopen", None, event.reopens
    held = event.why_not == "held_os_layer_off" and event.confirmed_by is None
    if (event.effect, event.reopens, event.order_too_long) != (
        effect,
        reopens,
        why == "order_too_long",
    ) or (not held and (event.why_not, event.acts) != (why, why is None)):
        msg = "a decision on a contract item that does other than the record allows"
        raise ValueError(msg)
