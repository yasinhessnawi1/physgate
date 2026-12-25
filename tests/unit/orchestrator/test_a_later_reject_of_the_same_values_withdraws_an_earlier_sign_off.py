"""A person's reject of values signed before withdraws that signature (ARCH-130).

A module's new work can merge with the same values as before, and the merge raises a new item.
The digest of the values cannot tell the two apart, so an older approve matches the new item too.
The latest decision on those values stands: a reject after the approve leaves the module not
complete, as its item says, until a person approves again. A held reject counts from its
confirmation. One of other values, of another module, on an item a later one superseded, or taken
after the module was recorded complete changes nothing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sign_off_rig import (
    CLOSING,
    CONTROL,
    ELECTRICAL,
    finished,
    journal_rig,
    plant,
    sign_every_open_item,
)
from test_a_queue_decision_acts_at_a_boundary import decide
from test_a_sign_off_item_is_raised_by_code_at_every_clean_merge_that_owes_one import completions
from test_a_sign_off_owed_holds_the_integration_call_and_refuses_a_declaration_of_its_module import (  # noqa: E501
    calls,
    drive,
    resume,
)

from physgate.orchestrator.completion import open_preconditions
from physgate.orchestrator.events import DecisionTaken, Event, SignOffFixEnded
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.queue import read_queue, sign_off_item_id
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.sign_off import RaisedSignOff

FIRST = sign_off_item_id("run-1", CONTROL, 1)
SECOND = sign_off_item_id("run-1", CONTROL, 2)
THIRD = sign_off_item_id("run-1", CONTROL, 3)
FOURTH = sign_off_item_id("run-1", CONTROL, 4)
WHY = "the margins were not measured on the loop that runs"


# --- in a run ----------------------------------------------------------------------------------


def _signs_two_then(
    monkeypatch: pytest.MonkeyPatch, *, third: str | None, signs_first: bool = True
) -> None:
    """A person who signs rounds 1 and 2 as they come, gives ``third`` on round 3, then stops."""
    take = Loop._take_decisions  # noqa: SLF001 - wrapped, never replaced
    seen: list[str] = []

    def person(self: Loop) -> bool:
        items = {i.item_id for i in read_queue(self.run_dir).open_items()}
        if THIRD in items or seen:
            if third is not None and not seen:
                decide(self.run_dir, third, WHY, item_id=THIRD)
            seen.append(THIRD)
        elif signs_first:
            sign_every_open_item(self.run_dir, "ok")
        return take(self)

    monkeypatch.setattr(Loop, "_take_decisions", person)


def _rounds_of_the_same_values(events: list[Event]) -> None:
    """The premise: rounds 2 and 3 are about the same values, so a digest cannot tell them apart."""
    raised = [r for r in replay(events).sign_offs.values() if r.module == CONTROL]
    assert raised[1].values_sha256 == raised[2].values_sha256


@pytest.mark.usefixtures("before_the_budget_was_recorded")
@pytest.mark.parametrize("signs_first", [True, False], ids=["signed-before", "never-signed"])
def test_a_module_whose_newest_work_a_person_rejected_is_not_complete_on_an_older_approve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, signs_first: bool
) -> None:
    rig, graph = journal_rig(tmp_path)
    graph.writes[CLOSING] = [[plant(0.40)]]  # it moves the plant, so the control module follows up
    rig.reviewer.verdicts = ["pass"] * 5 + ["fail"]  # the last is of the fix the reject orders
    _signs_two_then(monkeypatch, third="reject", signs_first=signs_first)
    events, step = drive(rig, closing=True)
    _rounds_of_the_same_values(events)
    (reject,) = [e for e in events if isinstance(e, DecisionTaken) and e.verb == "reject"]
    assert (reject.item_id, reject.effect, reject.acts) == (THIRD, "reopen", True)
    (ended,) = [e for e in events if isinstance(e, SignOffFixEnded)]
    assert ended.why == "rejected"
    assert completions(events) == [ELECTRICAL]
    assert replay(events).sign_offs_open() == [CONTROL]
    assert step.kind == "escalated"


@pytest.mark.usefixtures("before_the_budget_was_recorded")
def test_a_fix_that_merges_the_same_values_is_signed_again_before_the_module_is_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, graph = journal_rig(tmp_path)
    graph.writes[CLOSING] = [[plant(0.40)]]
    _signs_two_then(monkeypatch, third="reject")
    events, step = drive(rig, closing=True)
    _rounds_of_the_same_values(events)
    assert step.kind == "wait"
    assert calls(events) == [] and completions(events) == []
    decide(tmp_path, "approve", "measured now", item_id=FOURTH)
    events, step = resume(rig)
    assert step.kind == "done"
    assert completions(events) == [CONTROL, ELECTRICAL]


@pytest.mark.usefixtures("before_the_budget_was_recorded")
def test_a_reject_after_the_module_was_recorded_complete_leaves_the_run_as_it_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, graph = journal_rig(tmp_path)
    graph.writes[CLOSING] = [[plant(0.40)]]
    _signs_two_then(monkeypatch, third=None)
    events, step = drive(rig, closing=True)
    _rounds_of_the_same_values(events)
    assert (step.kind, completions(events)) == ("done", [CONTROL, ELECTRICAL])
    decide(tmp_path, "reject", WHY, item_id=THIRD)
    events, step = resume(rig)
    last = [e for e in events if isinstance(e, DecisionTaken)][-1]
    assert (last.item_id, last.verb, last.acts) == (THIRD, "reject", False)
    assert (step.kind, completions(events)) == ("done", [CONTROL, ELECTRICAL])


@pytest.mark.usefixtures("before_the_budget_was_recorded")
def test_a_reject_of_a_superseded_item_leaves_the_later_item_s_signature_standing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The queue says a decision on the superseded item is recorded only and to decide the later
    # one: a person who signed the later and then clears the older one has withdrawn nothing.
    rig, graph = journal_rig(tmp_path)
    graph.writes[CLOSING] = [[plant(0.40)]]
    take = Loop._take_decisions  # noqa: SLF001 - wrapped, never replaced
    decided: set[str] = set()

    def person(self: Loop) -> bool:
        items = {i.item_id for i in read_queue(self.run_dir).open_items()}
        if FIRST in items and FIRST not in decided:
            decide(self.run_dir, "approve", "ok", item_id=FIRST)
            decided.add(FIRST)
        if THIRD in items and THIRD not in decided:
            decide(self.run_dir, "approve", "ok", item_id=THIRD)
            decide(self.run_dir, "reject", WHY, item_id=SECOND)
            decided.add(THIRD)
        return take(self)

    monkeypatch.setattr(Loop, "_take_decisions", person)
    events, step = drive(rig, closing=True)
    _rounds_of_the_same_values(events)
    (reject,) = [e for e in events if isinstance(e, DecisionTaken) and e.verb == "reject"]
    assert (reject.item_id, reject.why_not, reject.acts) == (SECOND, "superseded", False)
    assert (step.kind, completions(events)) == ("done", [CONTROL, ELECTRICAL])


# --- the order of the decisions ------------------------------------------------------------------


class _Decisions:
    """Sign-off items and decisions put on a finished run's state, as replay records them."""

    def __init__(self, tmp_path: Path) -> None:
        self.state: RunState = replay(finished(tmp_path))
        self._seq = 1_000

    def raised(self, item_id: str, digest: str, module: str = CONTROL) -> None:
        earlier = [i for i, line in self.state.sign_offs.items() if line.module == module]
        if earlier and self.state.undecided(earlier[-1]):
            self.state.superseded[earlier[-1]] = item_id
        self.state.sign_offs[item_id] = RaisedSignOff(
            item_id=item_id, module=module, values_sha256=digest * 64
        )

    def _next(self) -> int:
        self._seq += 1
        return self._seq

    def taken(self, item_id: str, verb: str, why_not: str | None = None) -> None:
        fields: dict[str, Any] = {
            "seq": self._next(), "item_id": item_id, "verb": verb, "why_not": why_not,
            "acts": why_not is None,
        }  # fmt: skip
        self.state.taken[item_id] = DecisionTaken.model_construct(**fields)
        if verb == "approve" and why_not is None:
            self.state.signed.append(item_id)

    def confirmed(self, item_id: str) -> None:
        self.state.confirmed.add(item_id)
        self.state.confirmed_at[item_id] = self._next()
        if self.state.taken[item_id].verb == "approve":
            self.state.signed.append(item_id)

    def why(self) -> str | None:
        return dict(open_preconditions(self.state, CONTROL)).get("sign_off")


@pytest.fixture
def run(tmp_path: Path) -> _Decisions:
    """One module's two items of the same values, the first approved."""
    run = _Decisions(tmp_path)
    run.raised("a", "1")
    run.taken("a", "approve")
    run.raised("b", "1")
    assert run.why() is None
    return run


@pytest.mark.parametrize(
    "why_not",
    [None, "record_only_source", "no_attempt_left", "order_too_long", "module_reopened"],
)
def test_a_reject_withdraws_the_approve_whether_it_orders_a_fix_or_records_only(
    run: _Decisions, why_not: str | None
) -> None:
    run.taken("b", "reject", why_not)
    why = run.why()
    assert why is not None
    assert "stability margin owes a person's sign-off" in why
    assert "the reject of queue item b" in why


def test_an_approve_after_the_reject_signs_the_values_again(run: _Decisions) -> None:
    run.taken("b", "reject")
    run.raised("c", "1")
    assert run.why() is not None
    run.taken("c", "approve")
    assert run.why() is None


def test_a_reject_of_other_values_or_of_another_module_withdraws_nothing(run: _Decisions) -> None:
    run.raised("other", "2")
    run.taken("other", "reject")
    run.raised("c", "1")
    run.raised("x", "1", module=ELECTRICAL)
    run.taken("x", "reject")
    assert run.why() is None


def test_a_held_reject_withdraws_the_approve_once_it_is_confirmed(run: _Decisions) -> None:
    run.taken("b", "reject", "held_os_layer_off")
    assert run.why() is None
    run.confirmed("b")
    assert "the reject of queue item b" in str(run.why())


def test_a_decision_on_a_superseded_item_neither_signs_nor_withdraws(run: _Decisions) -> None:
    run.raised("c", "1")  # nobody decided b, so c supersedes it
    run.taken("b", "reject", "superseded")
    assert run.why() is None
    run.taken("c", "reject")
    assert "the reject of queue item c" in str(run.why())


def test_a_held_reject_superseded_before_it_was_confirmed_withdraws_nothing(
    run: _Decisions,
) -> None:
    run.taken("b", "reject", "held_os_layer_off")
    run.raised("c", "1")
    run.taken("c", "approve")
    run.confirmed("b")
    assert run.why() is None
