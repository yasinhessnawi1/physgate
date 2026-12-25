"""Level 5: every point where a person decides at level 4 is a fixed rule of the harness.

A run at level 5 (``autonomy: level5``) keeps the person's queue as it is, and no item in it
waits: each open item is decided at once by the rule for its kind (:func:`rule_for`), written as
a decision by :data:`LEVEL5_BY` through the one function every decision is written by, and taken
by the loop at its next boundary as any decision is. Each application is a ``rule_applied`` line
on the run's log, written before what the rule does, so a result counts them
(:func:`rule_counts`, :func:`unapproved_modules`).

The rules, by the item's kind:

- a review with no verdict, once the review's repair resumes and fresh runs are spent, and a
  blocked review that still stood: rejected, so the attempt counts as rejected and the next
  attempt follows while the budget lasts;
- the last attempt rejected: where the module may still be restarted, it ends, and the driver
  restarts it with a re-plan (:func:`restart_with_replan`); where its restarts are spent, the
  attempt merges, marked ``unapproved``, with its rejection on record, if an approve may merge it
  (every automated check let it through; only the reviewer is overridden); otherwise it ends
  without a merge and the run goes on;
- a subtask a backend routed to a person with attempts left: its next attempt follows;
- a sign-off: signed, by no person;
- a part the run's parts sheet lists as on hand (:class:`PartsSheet`): had, with the values the
  sheet states for the quantities the plan lists for it, as a person choosing have states them;
- every other part: found as well as made; the role session makes its files and writes its find
  record (:mod:`physgate.orchestrator.find`);
- a part raised again at the release (its gate, or an interface, refused the values the sheet
  states): made and found after all, its values taken off its nodes at the release, the line
  naming why it was raised;
- a plan its review did not pass: released, every module's review judging its own work;
- an arbitration the precedence left open: sizing's value (the graph's) stands;
- a failed contract: the producer's merged work stands, and the consumer reopens;
- an integration failure: recorded, as any decision on one is.

Incidents (seals, tamper, hooks) still halt: they are not decisions.

The driver (:func:`drive`) runs the run, and between drives applies the rules, restarts the
modules owed one, and waits out the account's usage limit to its reset, until the run ends with
nothing left to decide.
"""

from __future__ import annotations

import copy
import hashlib
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from physgate.build.bom.sheet import Entry, Sheet, sheet_bytes, sheet_of
from physgate.orchestrator import restart_rules
from physgate.orchestrator.events import DecisionTaken, Event, Merged, RuleApplied, RuleName
from physgate.orchestrator.exceptions import QueueError
from physgate.orchestrator.plan import Component
from physgate.orchestrator.queue import (
    PartsBody,
    PersonDecision,
    QueueItem,
    ShownItem,
    read_queue,
    record_decision,
    statuses_now,
)
from physgate.orchestrator.replay import RunState

#: Who decides at level 5: the name every rule's decision is written under.
LEVEL5_BY = "no person signed (level 5)"

#: Verdicts two reviewers of one attempt may give, for :func:`combined_verdict`.
Verdict = Literal["pass", "fail", "blocked"]


@dataclass(frozen=True)
class RuleDecision:
    """What one rule decides on one item.

    ``parts`` is what a choice of have states of the part, as a person's would; ``said`` what
    the rule's line says of where that came from, or why the sheet gave nothing to have.
    """

    rule: RuleName
    verb: Literal["approve", "reject", "choose"]
    position: Literal["sizing", "producer", "find", "have"] | None = None
    parts: PartsBody | None = None
    said: str | None = None

    def note(self) -> str | None:
        """The decision's note: a reject says why, as every reject does."""
        return f"level 5 rule: {self.rule}" if self.verb == "reject" else None


@dataclass(frozen=True)
class PartsSheet:
    """The run's parts sheet, as read: its entries, and the sha256 of its bytes."""

    sheet: Sheet
    sha256: str


def read_parts_sheet(path: Path) -> PartsSheet:
    """The parts sheet at ``path``, read as the price check reads it.

    Raises:
        SheetError: the file cannot be read, or is not a sheet.
    """
    raw = sheet_bytes(path)
    return PartsSheet(sheet=sheet_of(raw), sha256=hashlib.sha256(raw).hexdigest())


def _entry_of(sheet: Sheet, component: Component) -> Entry | None:
    """The sheet's entry for the plan's ``component``, or ``None``.

    By its node id, exactly, as the price check finds a line's entry, unless the entry states
    another part number than the plan's (the price check's "another part"); otherwise the one
    entry that states the plan's part number, exactly.
    """
    number = component.part_number
    entry = sheet.entry_for(component.node)
    if entry is not None:
        held = entry.maker_part_number
        if number is None or held is None or held.value == number:
            return entry
    if number is None:
        return None
    same = [
        one
        for one in sheet.entries
        if one.maker_part_number is not None and one.maker_part_number.value == number
    ]
    return same[0] if len(same) == 1 else None


def _owned(item: QueueItem, state: RunState, sheet: PartsSheet) -> RuleDecision | None:
    """The rule's have on a part the sheet lists as on hand; else ``None``, with why if it does.

    What is declared is every value the sheet states for a quantity the plan lists for the
    part, as a person choosing have states the part's values; a part none of whose listed
    quantities the sheet states is not had. ``None`` where the sheet names nothing of the part.
    """
    components = state.components or ()
    if item.item_id not in state.parts_ids:
        return None
    component = components[state.parts_ids.index(item.item_id)]
    entry = _entry_of(sheet.sheet, component)
    if entry is None or entry.on_hand is None:
        return None
    named = ", ".join(entry.answers)
    where = f"parts sheet {sheet.sha256}, the entry answering {named}"
    stated = entry.on_hand.declared
    listed = (*component.own, *component.shared)
    declared = {
        name: {"value": stated[name].value, "unit": stated[name].unit}
        for name in listed
        if name in stated
    }
    if not declared:
        why = f"{where} states none of the quantities the plan lists for {component.node}"
        return RuleDecision("part_make_and_find", "choose", "find", said=why)
    try:
        body = PartsBody.model_validate({"declared": declared, "texts": ()})
    except ValidationError as exc:
        problem = exc.errors()[0]["msg"]
        why = f"{where} states a value a person could not declare: {problem}"
        return RuleDecision("part_make_and_find", "choose", "find", said=why)
    values = "; ".join(f"{name} = {one['value']} {one['unit']}" for name, one in declared.items())
    said = f"{where}: on hand, declared {values}"
    return RuleDecision("part_have_from_sheet", "choose", "have", parts=body, said=said)


def may_restart(state: RunState, subtask_id: str) -> bool:
    """Whether the module of ``subtask_id`` could be restarted once it ends without a merge.

    Judged apart from a halt the run stands in: the halt is what the rule's decision ends (the
    run resumes to take it), never a reason the module may not be restarted after.
    """
    ended = copy.deepcopy(state)
    sub = ended.subtasks.get(subtask_id)
    if sub is None:
        return False
    sub.status = "rejected"
    ended.halted = None
    return restart_rules.refusal(ended, subtask_id) is None


def rule_for(
    item: QueueItem, state: RunState, sheet: PartsSheet | None = None
) -> RuleDecision | None:
    """The rule's decision on ``item``, or ``None`` for an item no run decides (after its end).

    ``sheet`` is the run's parts sheet, where it names one: a part it lists as on hand is had.
    """
    source = item.source
    consequence = item.consequence
    ending = consequence is not None and consequence.on_reject == "end_subtask"
    if source in ("review_unavailable", "review_blocked") and not ending:
        name: RuleName = (
            "no_verdict_rejected" if source == "review_unavailable" else "blocked_rejected"
        )
        return RuleDecision(name, "reject")
    if source in ("repair_budget_exhausted", "review_unavailable", "review_blocked"):
        # The subtask's last attempt: a reject ends it, so it restarts or merges unapproved.
        if may_restart(state, item.subtask_id):
            return RuleDecision("ended_to_restart", "reject")
        if consequence is not None and consequence.on_approve == "merge_attempt":
            return RuleDecision("merge_unapproved", "approve")
        return RuleDecision("ended_unmerged", "reject")
    if source == "escalation_decision":
        return RuleDecision("routed_back", "reject")
    if source == "sign_off":
        return RuleDecision("sign_off_auto", "approve")
    if source == "parts":
        raised = state.parts_again.get(item.item_id)
        if raised is not None:
            why = f"the release raised it again: {raised[0]}"
            return RuleDecision("part_blocked_make_and_find", "choose", "find", said=why)
        owned = None if sheet is None else _owned(item, state, sheet)
        return owned or RuleDecision("part_make_and_find", "choose", "find")
    if source == "plan_review":
        return RuleDecision("plan_released", "approve")
    if source == "arbitration":
        return RuleDecision("arbitration_sizing", "choose", "sizing")
    if source == "contract":
        return RuleDecision("contract_producer", "choose", "producer")
    if source == "gate_escalation":
        return RuleDecision("integration_recorded", "reject")
    return None


def combined_verdict(verdicts: Sequence[Verdict]) -> Verdict:
    """The one verdict of reviewers who disagree, at level 5: a reject wins, and is a verdict.

    Any ``fail`` makes the whole a ``fail``; with none, any ``blocked`` stands as blocked (which
    level 5 refuses for its form); only every reviewer's ``pass`` is a pass.
    """
    if not verdicts:
        msg = "no verdict to combine"
        raise ValueError(msg)
    if "fail" in verdicts:
        return "fail"
    if "blocked" in verdicts:
        return "blocked"
    return "pass"


def _fallbacks(decided: RuleDecision, item: QueueItem) -> list[RuleDecision]:
    """``decided``, then the rules that follow it where the queue refuses it.

    An item that ends a module merges unapproved where an approve may merge it, else ends
    unmerged; a part the sheet has is made and found; any other item has none.
    """
    chain = [decided]
    if decided.rule == "part_have_from_sheet":
        return [*chain, RuleDecision("part_make_and_find", "choose", "find")]
    ending = decided.rule in ("ended_to_restart", "merge_unapproved")
    if not ending:
        return chain
    consequence = item.consequence
    if decided.rule != "merge_unapproved" and (
        consequence is not None and consequence.on_approve == "merge_attempt"
    ):
        chain.append(RuleDecision("merge_unapproved", "approve"))
    chain.append(RuleDecision("ended_unmerged", "reject"))
    return chain


def decide_open_items(
    run_dir: Path,
    state: RunState,
    emit: Callable[[dict[str, object]], RuleApplied],
    sheet: PartsSheet | None = None,
) -> list[RuleApplied]:
    """Decide every open item by its rule: its line, then its decision, written as the rule's.

    The loop takes each decision at its next boundary, as it takes any. An item no rule decides
    (one only a command lists after a run's end) is left. A rule's line is written once per item:
    a later round, after a process was killed between the line and its decision, writes the
    decision under the line already there. Where the queue refuses a decision (a merge whose
    trajectories no longer hold their seals, a view gone stale), the item's next rule follows
    (:func:`_fallbacks`), its line saying why the one before was refused; an item no rule can
    decide is left, and the driver goes on. ``sheet`` is the run's parts sheet, where it names
    one (:func:`rule_for`). Returns the line of every decision written now.
    """
    applied: list[RuleApplied] = []
    view = read_queue(run_dir)
    written = {(e.item_id, e.rule): e for e in state.rules_applied if e.item_id is not None}
    for item in view.open_items():
        first = rule_for(item, state, sheet)
        if first is None:
            continue
        why: str | None = None
        for decided in _fallbacks(first, item):
            line = written.get((item.item_id, decided.rule))
            if line is None:
                # An item of the whole run (a part, the plan) names no planned subtask, and the
                # log refuses one it never planned: the line names none there.
                planned = item.subtask_id if item.subtask_id in state.subtasks else None
                shown = f" {decided.position}" if decided.position else ""
                said = f"{item.source}: {decided.verb}{shown}"
                if decided.said:
                    said = f"{said}; {decided.said}"
                line = emit(
                    {
                        "rule": decided.rule,
                        "subtask_id": planned,
                        "item_id": item.item_id,
                        "verb": decided.verb,
                        "position": decided.position,
                        "detail": (f"{said}; {why}" if why else said)[:900],
                    }
                )
                written[(item.item_id, decided.rule)] = line
            try:
                record_decision(
                    run_dir,
                    item.item_id,
                    person=PersonDecision(
                        verb=decided.verb,
                        note=decided.note(),
                        position=decided.position,
                        parts=decided.parts,
                    ),
                    resolved_by=LEVEL5_BY,
                    shown=ShownItem(
                        item_sha256=view.digests[item.item_id],
                        trajectories=statuses_now(run_dir, item.item_id),
                    ),
                )
            except QueueError as exc:
                why = f"the queue refused {decided.rule}: {exc}"
                continue
            applied.append(line)
            break
    return applied


def owed_restarts(state: RunState, events: Iterable[Event] = ()) -> list[str]:
    """Every module that ended without a merge and may be restarted now, by the run's state.

    Read from the state alone, whatever ended the module (the last attempt rejected, a review
    with no verdict at the last attempt, a fix that was not accepted): at level 5 each is
    restarted while its allowance lasts. ``events`` is kept for callers that pass the log.
    """
    del events
    return [
        subtask_id
        for subtask_id, sub in state.subtasks.items()
        if sub.status == "rejected"
        and sub.successor is None
        and restart_rules.refusal(state, subtask_id) is None
    ]


def _decided_by(line: RuleApplied, taken: DecisionTaken) -> bool:
    """Whether the decision ``taken`` is the one the rule of ``line`` wrote."""
    if taken.resolved_by != LEVEL5_BY or taken.verb != line.verb:
        return False
    if (taken.position or None) != (line.position or None):
        return False
    return taken.verb != "reject" or taken.note == f"level 5 rule: {line.rule}"


def _applied(events: Iterable[Event]) -> list[RuleApplied]:
    """Every rule line that took effect: one on an item only once its decision was taken.

    A rule's line is written before its decision, so a process killed between the two leaves a
    line the next round writes the decision under; a decision the queue refused leaves a line
    the item's next rule follows. Of an item's lines, only the one whose rule wrote the decision
    taken counts: its verb, its position and, for a reject, the note naming the rule.
    """
    lines = list(events)
    taken = {e.item_id: e for e in lines if isinstance(e, DecisionTaken)}
    return [
        e
        for e in lines
        if isinstance(e, RuleApplied)
        and (e.item_id is None or (e.item_id in taken and _decided_by(e, taken[e.item_id])))
    ]


#: Lines that say a rule could not be applied: written, and never counted as a rule applied.
NOT_APPLIED: frozenset[str] = frozenset({"restart_refused"})


def rule_counts(events: Iterable[Event]) -> dict[str, int]:
    """How often each rule of level 5 took effect in the run, by its name."""
    return dict(Counter(e.rule for e in _applied(events) if e.rule not in NOT_APPLIED))


def unapproved_modules(events: Iterable[Event]) -> tuple[str, ...]:
    """The subtasks whose merge that stands is ``unapproved``: its review rejected it, unread.

    That is one whose last merge is of the attempt the rule's decision approved. A module
    reopened since, and merged again once its review passed, stands on work a reviewer accepted.
    A result reports ``complete`` and ``complete with N unapproved modules`` apart.
    """
    lines = list(events)
    last = {e.subtask_id: e.attempt for e in lines if isinstance(e, Merged)}
    approved = {e.item_id: e.attempt for e in lines if isinstance(e, DecisionTaken)}
    return tuple(
        e.subtask_id
        for e in _applied(lines)
        if e.rule == "merge_unapproved"
        and e.subtask_id in last
        and e.item_id in approved
        and last[e.subtask_id] == approved[e.item_id]
    )


@dataclass(frozen=True)
class Driven:
    """How a drive of the run ended: the command's exit code, and when to come back, if waiting."""

    code: int
    resume_after: datetime | None = None


#: The exit code of a drive whose bound on drives was spent with something still to do: the
#: driver stops rather than loop for good, and says so.
EXIT_DRIVES_SPENT = 70

#: The exit code of a ``resume`` that was refused: the run may not go on as things stand (another
#: review root, harness, binary or account, a missing credential, a halt a person resolves).
EXIT_REFUSED = 2


def drive(  # noqa: PLR0913 - the driver's ports, each a test's to replace
    *,
    run_once: Callable[[], Driven],
    level5: bool,
    decide: Callable[[], list[RuleApplied]],
    restart: Callable[[], list[str]],
    now: Callable[[], datetime],
    sleep: Callable[[float], None] = time.sleep,
    limit_resumed: Callable[[], None] = lambda: None,
    rounds: int = 1_000,
    stopped: Callable[[str, int], None] = lambda _reason, _drives: None,
) -> int:
    """Drive the run until it ends with nothing left to decide; the last drive's exit code.

    After each drive: where it waits for the account's usage limit, sleep to the reset and drive
    again (at either level: the kit's wait, built in); at level 5, decide every open item by its
    rule and restart every module a rule ended to restart, and drive again if anything was done.
    A drive that was refused (:data:`EXIT_REFUSED`) ends it there: what may not be resumed is not
    decided, re-planned or restarted either, since each writes to the run or pays for a call.
    ``rounds`` bounds the drives, a guard against a loop no rule ends: once spent with something
    still to do, the driver stops with :data:`EXIT_DRIVES_SPENT`. ``stopped`` is told why it
    stopped (``ended``, ``resume_refused`` or ``drives_spent``) and after how many drives.
    """
    code = 0
    for done in range(1, rounds + 1):
        ended = run_once()
        code = ended.code
        if ended.resume_after is not None:
            left = (ended.resume_after - now()).total_seconds()
            if left > 0:
                sleep(left)
            if level5:
                limit_resumed()
            continue
        if not level5:
            stopped("ended", done)
            return code
        if code == EXIT_REFUSED:
            stopped("resume_refused", done)
            return code
        if decide() or restart():
            continue
        stopped("ended", done)
        return code
    stopped("drives_spent", rounds)
    return EXIT_DRIVES_SPENT
