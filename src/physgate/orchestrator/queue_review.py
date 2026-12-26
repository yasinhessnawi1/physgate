"""What a run's decisions left standing in its design, and who took each one.

``physgate queue review`` prints it: first the few points a person should look at, then how many
decisions are not among them, by what they were on. It is read from the run's event log and its
queue, and it writes nothing. It says what stands, never whether that is right.

**It lists what stands at the end, not what was asked on the way.** A sign-off a later one took
the place of covers values that are no longer the module's, so it is counted and not listed. Work
that was merged over its review is always listed. A later attempt starts from the run branch,
which holds that work, and its reviewer is given the later change to judge, so a later merge does
not show that the objection was met.

**Every queue source is named** (:data:`ROWS`), and an item of any other is refused. A source this
list did not know, counted with the routine ones, would hide a person's decision on it.

**A rule decided only where the run's log says so.** The name a rule signs with is one a person
can type, so it is read together with the rule's own line on the item.
"""

from __future__ import annotations

import copy
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Literal, get_args

from physgate.orchestrator.autonomy import LEVEL5_BY
from physgate.orchestrator.events import (
    DecisionTaken,
    Event,
    IntegrationGateRan,
    Merged,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, QueueError
from physgate.orchestrator.protocols import QuantityRef, ReviewResult
from physgate.orchestrator.queue import (
    AFTER_RUN_SOURCES,
    QueueItem,
    QueueResolution,
    QueueSource,
    QueueView,
)
from physgate.orchestrator.replay import AttemptState, RunState, SubtaskState, sign_off_fixing

#: The form ``--json`` prints; a change of its fields or their meaning is another number.
FORMAT = "physgate.queue-review/1"

#: What a point of the list is about, in the order the list gives them.
Kind = Literal["unapproved_merge", "integration_failed", "plan", "contract", "dispute", "sign_off"]

#: Where a decided item is counted: behind a point of the list, or why it is behind none.
#: ``replaced``: a later item took its place. ``same_value``: a dispute whose two sides held the
#: same value. ``routine``: another attempt, a fix, or the end of a task. ``recorded``: any
#: decision of the run's own in a run that only records them.
Count = Literal[
    "points", "replaced", "same_value", "parts", "routine", "drawings", "bom_lines", "recorded"
]

#: What becomes of a decided item, by its queue source: the point it is, or the count it goes to.
#: A decision that merged work is a point of its own, whatever its source. Every source is named
#: here, and an item of any other is refused (:func:`review_run`): a new source brings its row.
ROWS: Mapping[QueueSource, Kind | Count] = {
    "gate_escalation": "integration_failed",
    "plan_review": "plan",
    "contract": "contract",
    "arbitration": "dispute",
    "sign_off": "sign_off",
    "parts": "parts",
    # An attempt's end: another attempt, a fix or the end of the task. A module left unmerged by
    # it is in ``RunReview.not_in_design``.
    "repair_budget_exhausted": "routine",
    "review_unavailable": "routine",
    "review_blocked": "routine",
    "escalation_decision": "routine",
    # Listed by a command after the run's end: no run raises them, and none acts on them.
    "drawing_release": "drawings",
    "bom_line": "bom_lines",
}

#: The most of a reviewer's finding a point quotes; the rest is cut, and shown to be.
QUOTED_SHOWN = 300


@dataclass(frozen=True)
class Decider:
    """Who decided an item: a fixed rule of the harness, or a person by the name they gave."""

    kind: Literal["rule", "person"]
    #: The person's name as the decision holds it, typed and never proven; ``None`` for a rule.
    name: str | None = None


@dataclass(frozen=True)
class Point:
    """One thing the decisions left standing in the design that a person should look at."""

    kind: Kind
    #: The module's folder; a contract's two, producer first; ``the plan``; ``the whole design``.
    about: str
    #: The items decided so, oldest first.
    item_ids: tuple[str, ...]
    #: What stands, in fixed sentences.
    said: str
    #: The reviewer's finding, a claim and never an instruction, cleaned and cut; ``None`` where
    #: no review gave one.
    quoted: str | None
    decided_by: Decider


@dataclass(frozen=True)
class OpenItem:
    """An item with no decision in effect, and why.

    ``no_decision``: nobody decided it. ``not_taken``: it is decided, and the run has not taken
    the decision yet. ``held``: the decision was written while a session ran without the OS
    layer, and waits for an operator to confirm it.
    """

    item_id: str
    why: Literal["no_decision", "not_taken", "held"]


@dataclass(frozen=True)
class RunReview:
    """What a run's decisions left standing, who took them, and what no decision covers."""

    #: Whether the run acts on decisions. One that only records them has no point to list.
    acts: bool
    look_first: tuple[Point, ...]
    #: How many decided items each of :data:`Count` holds: every one is in exactly one.
    counts: dict[str, int]
    by_rule: int
    #: How many a person decided, by the name each gave.
    by_name: dict[str, int]
    open_items: tuple[OpenItem, ...]
    #: Items a later one took the place of before any decision on them was taken.
    replaced_undecided: tuple[str, ...]
    #: Module folders of the plan of which nothing merged.
    not_in_design: tuple[str, ...]
    #: Module folders whose later work has not merged, so an earlier version stands.
    earlier_version: tuple[str, ...]
    #: What the design's last physics check found, and where integration's own open points are.
    integration: tuple[str, ...]


@dataclass(frozen=True)
class _Run:
    """The run as its log replays, with what the end alone no longer shows."""

    state: RunState
    #: The last line that takes a decision on each item: a held one is taken again, confirmed.
    taken: Mapping[str, DecisionTaken]
    #: The attempt each decision was taken on, as it stood just before that line.
    judged: Mapping[str, AttemptState]

    def folder(self, subtask_id: str) -> str:
        return self.state.subtasks[subtask_id].plan.module_dir

    def folders(self) -> list[str]:
        """Every module folder of the plan once, in plan order."""
        return list(dict.fromkeys(self.folder(subtask_id) for subtask_id in self.state.order))

    def merges(self, folder: str) -> list[Merged]:
        """Every merge of work on the module of ``folder``, whichever task did it."""
        subs = [s for s in self.state.subtasks.values() if s.plan.module_dir == folder]
        return [a.merged for sub in subs for a in sub.attempts if a.merged is not None]

    def about(self, taken: DecisionTaken) -> tuple[str, ...]:
        """The module folders a decision is about: one, a contract's two in its order, or none."""
        state, item_id = self.state, taken.item_id
        if item_id in state.contract_items:
            pair = state.pair_of(item_id)
            return self.folder(pair.producer.subtask_id), self.folder(pair.consumer.subtask_id)
        if item_id in state.sign_offs:
            return (self.folder(state.sign_offs[item_id].module),)
        return () if taken.subtask_id is None else (self.folder(taken.subtask_id),)


def _follow(events: Iterable[Event]) -> _Run:
    """The run followed line by line, as a replay follows it.

    An attempt a person's choice sent back to the gate is judged again on the values that choice
    put into the design, and its first rulings are forgotten. So the attempt is kept as each
    decision found it: at the end nothing would show what was decided.

    Raises:
        CorruptEventLogError: a line cannot come next in the run.
    """
    state = RunState()
    taken: dict[str, DecisionTaken] = {}
    judged: dict[str, AttemptState] = {}
    for event in events:
        if isinstance(event, DecisionTaken):
            taken[event.item_id] = event
            sub = state.subtasks.get(event.subtask_id or "")
            if sub is not None and sub.attempts:
                judged[event.item_id] = copy.copy(sub.attempts[-1])
        try:
            state.record(event)
        except ValueError as exc:
            msg = "the run-event log does not replay as a run"
            raise CorruptEventLogError(msg, seq=str(event.seq), reason=str(exc)) from None
    return _Run(state, taken, judged)


def _standing(
    run: _Run, item: QueueItem, on_file: Mapping[str, QueueResolution]
) -> Literal["decided", "replaced", "no_decision", "not_taken", "held"]:
    """Whether a decision on ``item`` is in effect, or why none is.

    An item a command lists after the run's end is decided by its line in the decisions file,
    which no run has to take; so is any item of a run that only records decisions, which takes
    almost none into its log.
    """
    filed = item.item_id in on_file
    by_file = item.source in AFTER_RUN_SOURCES or not run.state.acts
    if by_file and filed:
        return "decided"
    if not by_file and item.item_id in run.taken:
        return "held" if run.state.undecided(item.item_id) else "decided"
    if item.item_id in run.state.superseded:
        return "replaced"
    return "not_taken" if filed else "no_decision"


def _decider(run: _Run, item_id: str, name: str) -> Decider:
    """Who decided the item: a rule where the decision holds its name and the log its line."""
    ruled = any(line.item_id == item_id for line in run.state.rules_applied)
    return Decider("rule") if ruled and name == LEVEL5_BY else Decider("person", name)


def _is_latest(run: _Run, item: QueueItem) -> bool:
    """Whether no later item took the place of a contract's or a sign-off's ``item``."""
    state = run.state
    if item.item_id in state.superseded:
        return False
    if item.source == "contract":
        return state.items_of(state.pair_of(item.item_id))[-1] == item.item_id
    return state.sign_offs_of(state.sign_offs[item.item_id].module)[-1].item_id == item.item_id


def _same_value(stated: QuantityRef, held: QuantityRef) -> bool:
    """The same number in the same unit, as a replay holds a chosen value to the design's.

    One value written in two units reads as two, so the list may be longer than it needs to be
    and never shorter. A unit the gate's parser refuses is the same as no other.
    """
    from physgate.gate.units import UnitRefusedError, parse

    try:
        units = [parse(1, one.unit).unit_items() for one in (stated, held)]
    except UnitRefusedError:
        return False
    return stated.value == held.value and units[0] == units[1]


def _disputed(run: _Run, item_id: str) -> list[tuple[QuantityRef, QuantityRef]]:
    """Each quantity a decision on the item settled on which the two sides held different values.

    What the module stated, then what the design held, as the decision found them. One repeated
    dispute sends an attempt to a person, and the decision settles every one of its disputes but
    those the gate ruled: a choice of the module's value has sizing write all of them.
    """
    judged = run.judged[item_id]
    pairs = zip(judged.disputes, judged.arbitrations, strict=True)
    return [
        (dispute.position, ruling.held.position)
        for dispute, ruling in pairs
        if ruling.level != "gate" and not _same_value(dispute.position, ruling.held.position)
    ]


def _row(run: _Run, item: QueueItem) -> Kind | Count:
    """What a decided item is on the list: the point it is, or the count it goes to."""
    row = ROWS[item.source]
    if item.source in AFTER_RUN_SOURCES:
        return row
    if not run.state.acts:
        return "recorded"
    taken = run.taken[item.item_id]
    if taken.acts and taken.effect == "merge":
        return "unapproved_merge"
    if row in ("contract", "sign_off") and not _is_latest(run, item):
        return "replaced"
    if row == "dispute" and not _disputed(run, item.item_id):
        return "same_value"
    return row


def _printable(line: str) -> str:
    """``line`` with a space for every character that is not printable, a line break included."""
    return "".join(char if char.isprintable() else " " for char in line)


def _quoted(result: ReviewResult | None) -> str | None:
    """The review's finding on one line of printable characters, cut where it is long."""
    if result is None:
        return None
    text = " ".join(_printable(result.finding).split())
    return text if len(text) <= QUOTED_SHOWN else text[:QUOTED_SHOWN] + "..."


def _objection(result: ReviewResult | None) -> str:
    """Why the review of an attempt that was let through all the same did not pass it."""
    if result is None:
        return "no review gave a verdict"
    if result.verdict == "blocked":
        return "its review could not decide"
    return "its review turned it down"


def _merged(run: _Run, taken: DecisionTaken) -> Merged | None:
    """The merge of the attempt an approve let through; ``None`` where the log holds none."""
    (folder,), number = run.about(taken), run.judged[taken.item_id].number
    named = (taken.subtask_id, number)
    return next((m for m in run.merges(folder) if (m.subtask_id, m.attempt) == named), None)


def _merge_point(run: _Run, taken: DecisionTaken, by: Decider) -> Point:
    """Work an approve let through over its review, whoever approved it."""
    (folder,), judged, merged = run.about(taken), run.judged[taken.item_id], _merged(run, taken)
    result = None if judged.review is None else judged.review.result
    what, why = f"{folder}, attempt {judged.number},", _objection(result)
    if merged is None:
        said = f"{what} was approved although {why}. No merge of it is on record."
    else:
        said = f"{what} was used although {why}."
        if any(later.seq > merged.seq for later in run.merges(folder)):
            said += " Later work on this module was merged on top of it."
    return Point("unapproved_merge", folder, (taken.item_id,), said, _quoted(result), by)


def _integration_point(run: _Run, taken: DecisionTaken, by: Decider) -> Point:
    """The whole design refused by the gate: a decision on it is only ever recorded."""
    ran = run.state.integration
    failing = ran.result.failing_check if isinstance(ran, IntegrationGateRan) else None
    check = "" if failing is None else f" ({failing})"
    said = (
        f"The last physics check of the whole design failed{check}. The decision on it was only "
        "recorded."
    )
    return Point("integration_failed", "the whole design", (taken.item_id,), said, None, by)


def _plan_point(run: _Run, taken: DecisionTaken, by: Decider) -> Point:
    """A plan its review did not pass: released all the same, or rejected."""
    review = run.state.design_review
    said = (
        "The plan was released although its review did not pass it."
        if taken.effect == "release"
        else "The plan was rejected, and the run ended with nothing built."
    )
    quoted = None if review is None else _quoted(review.result)
    return Point("plan", "the plan", (taken.item_id,), said, quoted, by)


def _contract_point(run: _Run, taken: DecisionTaken, by: Decider) -> Point:
    """A failed contract between two modules, and how its last test came out."""
    about = " to ".join(run.about(taken))
    what = (
        f"the {taken.position}'s work was kept"
        if taken.acts
        else "the decision on it was only recorded"
    )
    latest = run.state.latest_contract(run.state.pair_of(taken.item_id))
    outcome = "not on record" if latest is None else latest.result.outcome
    said = f"The contract {about} failed; {what}. Its last test: {outcome}."
    return Point("contract", about, (taken.item_id,), said, None, by)


def _ended_unmerged(sub: SubtaskState) -> bool:
    """Whether the task is done and its last attempt did not merge, so an earlier merge stands.

    So ends a follow-up after sizing's closing pass, and a rejected sign-off's one fix, that was
    not accepted: the task counts as done again, and no queue item says that the work is missing.
    """
    return sub.status == "done" and bool(sub.attempts) and sub.attempts[-1].merged is None


def _fix_unmerged(run: _Run, taken: DecisionTaken) -> bool:
    """Whether the one fix this reject of a sign-off ordered has ended without a merge."""
    sub = run.state.subtasks[run.state.sign_offs[taken.item_id].module]
    ordered = sub.sign_off_fixed
    named = ordered is not None and ordered.item_id == taken.item_id
    return named and sign_off_fixing(sub) and _ended_unmerged(sub)


def _sign_off_point(
    run: _Run, taken: DecisionTaken, by: Decider, overruled: Iterable[Merged]
) -> Point:
    """A module's latest values, signed or turned down.

    ``overruled`` is every merge an approve let through over its review. A signature is on such
    work where the values it signed were put up after the merge.
    """
    (folder,), (raised, _) = run.about(taken), run.state.sign_off_lines[taken.item_id]
    unpassed = any(m.seq < raised.seq and run.folder(m.subtask_id) == folder for m in overruled)
    if taken.verb == "reject":
        then = "one fix was ordered" if taken.acts else "nothing was changed"
        said = f"The values of {folder} were turned down, and {then}."
        if _fix_unmerged(run, taken):
            said += " The fix did not merge, so the values turned down are still in the design."
    elif taken.acts:
        over = ", on work its review did not pass" if unpassed else ""
        said = f"The values of {folder} were signed{over}."
    else:
        said = f"A decision on the values of {folder} was only recorded."
    return Point("sign_off", folder, (taken.item_id,), said, None, by)


def _dispute_outcome(taken: DecisionTaken) -> str:
    """What a decision on a dispute did with the two values.

    Only a choice acts on a dispute: the stated value's has sizing write it, and the held one's
    orders another attempt or, where none is left, ends the task. Either choice ends the task
    where the order it would give is too long for the next session's reviewer to read whole.
    """
    if not taken.acts:
        return "The decision was only recorded."
    if taken.order_too_long:
        chosen = (
            "The stated value was chosen but never written"
            if taken.position == "domain"
            else "The held value was kept"
        )
        return (
            f"{chosen}, and the task ended: the order for the next session was too long for its "
            "reviewer to read whole."
        )
    if taken.effect == "resize":
        return "The stated value was chosen."
    if taken.effect == "end_subtask":
        return "The held value was kept, and the task ended with no attempt left."
    return "The held value was kept."


def _dispute_points(run: _Run, decided: Iterable[tuple[DecisionTaken, Decider]]) -> list[Point]:
    """The disputes a person was asked about, one point for each pair of values and its outcome.

    The same two values of the same quantity, settled alike by the same decider, are one point
    however often they came back. An item on two quantities is behind two points.
    """
    alike: dict[tuple[str, QuantityRef, QuantityRef, str, Decider], list[str]] = {}
    for taken, by in decided:
        (folder,), outcome = run.about(taken), _dispute_outcome(taken)
        for stated, held in _disputed(run, taken.item_id):
            alike.setdefault((folder, stated, held, outcome, by), []).append(taken.item_id)
    return [
        Point(
            "dispute",
            folder,
            tuple(item_ids),
            f"{folder} stated {stated.value} {stated.unit} for {stated.name} of {stated.node_id}; "
            f"the design held {held.value} {held.unit}. {outcome}",
            None,
            by,
        )
        for (folder, stated, held, outcome, by), item_ids in alike.items()
    ]


def _points(run: _Run, listed: Mapping[Kind, list[tuple[DecisionTaken, Decider]]]) -> list[Point]:
    """The points of the decided items ``listed``: by kind, then in plan order.

    A module that holds work merged over its review comes first with its sign-off right after
    that work, since the sign-off signs the values of it.
    """
    folders = run.folders()

    def in_plan_order(kind: Kind) -> list[tuple[DecisionTaken, Decider]]:
        return sorted(listed[kind], key=lambda one: [folders.index(f) for f in run.about(one[0])])

    let_through = in_plan_order("unapproved_merge")
    overruled = [m for taken, _ in let_through if (m := _merged(run, taken)) is not None]
    merges = [_merge_point(run, *one) for one in let_through]
    unapproved = list(dict.fromkeys(point.about for point in merges))
    signed = [_sign_off_point(run, *one, overruled) for one in in_plan_order("sign_off")]
    return [
        *(point for folder in unapproved for point in (*merges, *signed) if point.about == folder),
        *(_integration_point(run, *one) for one in listed["integration_failed"]),
        *(_plan_point(run, *one) for one in listed["plan"]),
        *(_contract_point(run, *one) for one in in_plan_order("contract")),
        *_dispute_points(run, in_plan_order("dispute")),
        *(point for point in signed if point.about not in unapproved),
    ]


def _unmerged(run: _Run) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The module folders with work not merged: those of which nothing is, then the others.

    A module that merged and was opened again keeps its earlier merge in the design whatever
    becomes of the later attempt, so it is never said to be missing. A task can be done and its
    last attempt not merged (:func:`_ended_unmerged`): that is an earlier version too.
    """
    nothing: list[str] = []
    earlier: list[str] = []
    for folder in run.folders():
        subs = [s for s in run.state.subtasks.values() if s.plan.module_dir == folder]
        if any(
            sub.status not in ("done", "superseded", "removed") or _ended_unmerged(sub)
            for sub in subs
        ):
            (earlier if run.merges(folder) else nothing).append(folder)
    return tuple(nothing), tuple(earlier)


def _integration(run: _Run) -> tuple[str, ...]:
    """What the list itself does not cover: the design's last physics check, and integration's.

    What passed is never said without what could not be checked: nothing failed is not the same
    as everything checked. Integration writes its own open points in its folder, in words no
    code reads, so the list says where they are.
    """
    ran, owner = run.state.integration, run.state.completion_subtask
    said = ["No physics check of the whole design ran."]
    if isinstance(ran, IntegrationGateRan):
        seen = Counter(check.outcome for check in ran.result.checks)
        warned = f", {seen['warn']} gave a warning" if seen["warn"] else ""
        said = [
            f"The last physics check of the whole design: {seen['pass']} passed, "
            f"{seen['unchecked']} could not be checked, {seen['fail']} failed{warned}."
        ]
    if owner is not None:
        said.append(
            "Integration's own open points (not met, not verified, left to a person) are not in "
            f"this list. Read them in {run.folder(owner)} on the run branch."
            if run.merges(run.folder(owner))
            else "Integration's own work is not in the design, so what it would leave open is not "
            "known."
        )
    return tuple(said)


def review_run(events: Sequence[Event], view: QueueView) -> RunReview:
    """What the decisions of the run left standing, from its log and its queue as they were read.

    Raises:
        QueueError: the queue holds an item of a source this list has no row for, or the log
            takes a decision on an item the queue does not hold.
        CorruptEventLogError: the log does not replay.
    """
    for item in view.items:
        if item.source not in ROWS:
            msg = "the review list has no row for this item's queue source"
            raise QueueError(msg, item=item.item_id, source=str(item.source))
    run = _follow(events)
    queued = {item.item_id for item in view.items}
    for item_id in run.taken:
        if item_id not in queued:
            msg = "the run took a decision on an item its queue does not hold"
            raise QueueError(msg, item=item_id)
    on_file = {decision.item_id: decision for _, decision in view.decisions}
    counts: dict[str, int] = dict.fromkeys(get_args(Count), 0)
    listed: dict[Kind, list[tuple[DecisionTaken, Decider]]] = {k: [] for k in get_args(Kind)}
    deciders: list[Decider] = []
    open_items: list[OpenItem] = []
    replaced: list[str] = []
    for item in view.items:
        standing = _standing(run, item, on_file)
        if standing == "replaced":
            replaced.append(item.item_id)
            continue
        if standing != "decided":
            open_items.append(OpenItem(item.item_id, standing))
            continue
        decision = run.taken.get(item.item_id) or on_file[item.item_id]
        by = _decider(run, item.item_id, decision.resolved_by)
        deciders.append(by)
        row = _row(run, item)
        if row in listed:
            counts["points"] += 1
            listed[row].append((run.taken[item.item_id], by))
        else:
            counts[row] += 1
    nothing, earlier = _unmerged(run)
    return RunReview(
        acts=run.state.acts,
        look_first=tuple(_points(run, listed)),
        counts=counts,
        by_rule=sum(by.kind == "rule" for by in deciders),
        by_name=dict(Counter(by.name for by in deciders if by.name is not None)),
        open_items=tuple(open_items),
        replaced_undecided=tuple(replaced),
        not_in_design=nothing,
        earlier_version=earlier,
        integration=_integration(run),
    )


#: Each count of items that are behind no point, in the words the text gives it.
_NOT_LISTED: Mapping[Count, str] = {
    "parts": "on parts",
    "replaced": "replaced by a later item",
    "same_value": "on disputes with equal values",
    "routine": "routine",
    "drawings": "on drawings",
    "bom_lines": "on bill of materials lines",
}

_WHY_OPEN: Mapping[str, str] = {
    "no_decision": "no decision yet",
    "not_taken": "decided, and the run has not taken the decision yet",
    "held": "decided, and held until an operator confirms it",
}


def review_text(found: RunReview) -> str:
    """The review as a person reads it at a terminal.

    Every line is held to printable characters: names, units and findings in it were written by
    an AI session, and none of them may move the cursor or start a line of its own.
    """
    people = sum(found.by_name.values())
    taken = found.by_rule + people
    lines = [
        f"{taken} queue decision{'' if taken == 1 else 's'}: {found.by_rule} by a rule, "
        f"{people} by a person."
    ]
    if not found.acts:
        lines.append("This run only records decisions, so none of them changed the design.")
    lines += [*found.integration, ""]
    if found.acts:
        lines.append("LOOK AT THESE FIRST")
    if found.acts and not found.look_first:
        lines.append("No decision is on this list.")
    for number, point in enumerate(found.look_first, start=1):
        lines.append(f"{number}. {point.said}")
        if point.quoted is not None:
            lines.append(f'   The review said: "{point.quoted}"')
        by = point.decided_by
        who = "a rule" if by.kind == "rule" else f'a person, signed as "{by.name}"'
        items = "Item" if len(point.item_ids) == 1 else "Items"
        lines.append(f"   Decided by: {who}. {items}: {', '.join(point.item_ids)}")
    if found.acts:
        rest = ", ".join(f"{found.counts[name]} {words}" for name, words in _NOT_LISTED.items())
        lines += ["", f"NOT ON THE LIST: {rest}."]
    for heading, folders in (
        ("NOT IN THE DESIGN", found.not_in_design),
        ("ONLY AN EARLIER VERSION IS IN THE DESIGN", found.earlier_version),
        ("REPLACED BEFORE A DECISION WAS TAKEN", found.replaced_undecided),
    ):
        if folders:
            lines.append(f"{heading}: {', '.join(folders)}")
    if found.open_items:
        lines.append("STILL OPEN")
        lines += [f"   {one.item_id}: {_WHY_OPEN[one.why]}" for one in found.open_items]
    return "\n".join(_printable(line) for line in lines)


def review_json(found: RunReview) -> dict[str, object]:
    """The review's fields by their own names, and the form they are in."""
    return {"format": FORMAT, **asdict(found)}
