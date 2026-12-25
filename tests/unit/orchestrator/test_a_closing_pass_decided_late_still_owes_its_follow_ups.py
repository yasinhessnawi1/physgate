"""A closing pass a person decides late still owes the follow-ups its merge gives.

A run that acts, whose sizing closing pass is with a person while a control module's sign-off is
undecided, reaches the integration step with nothing the pass changed on the record: it writes
that no follow-up is owed, and waits. A decision that lets the pass merge after all makes that
line say nothing of the merge, so the step decides the follow-ups again, and the domain module
whose values the pass changed is reopened before the integration call is made on it. A decision
that ends the pass without a merge changes nothing, and the line stands.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from loop_fakes import Rig
from sign_off_rig import CLOSING, CONTROL, journal_rig, plant, sign_every_open_item
from test_a_queue_decision_acts_at_a_boundary import NO_VERDICT, decide
from test_a_sign_off_owed_holds_the_integration_call_and_refuses_a_declaration_of_its_module import (  # noqa: E501
    calls,
    drive,
    resume,
    without,
)
from test_a_sign_off_waits_after_the_follow_ups_so_a_person_signs_the_final_values_once import (
    follow_ups,
    none_owed,
)

from physgate.orchestrator.events import DecisionTaken, Event, Incident, IntegrationGateRan
from physgate.orchestrator.queue import read_queue
from physgate.orchestrator.replay import Step, replay

pytestmark = pytest.mark.usefixtures("before_the_budget_was_recorded")


def _closing_with_a_person(tmp_path: Path, mass: float = 0.40) -> tuple[Rig, list[Event]]:
    """The run waiting: the closing pass's review gave no verdict, the control item undecided."""
    rig, graph = journal_rig(tmp_path)
    graph.writes[CLOSING] = [[plant(mass)]]
    rig.reviewer.unavailable.update({4: NO_VERDICT})
    events, step = drive(rig, closing=True)
    assert step == Step(kind="wait")
    assert len(none_owed(events)) == 1
    return rig, events


def _decide_closing(run_dir: Path, verb: str) -> None:
    items = {i.subtask_id: i.item_id for i in read_queue(run_dir).open_items()}
    decide(run_dir, verb, "as it stands" if verb == "approve" else "again", item_id=items[CLOSING])


@pytest.mark.parametrize("verb", ["approve", "reject"])
def test_the_module_the_late_merge_reached_is_followed_up_before_the_call(
    tmp_path: Path, verb: str
) -> None:
    rig, _ = _closing_with_a_person(tmp_path)
    rig.reviewer.unavailable.clear()
    _decide_closing(tmp_path, verb)
    events, step = resume(rig)
    assert step == Step(kind="wait")
    assert [one.subtask_id for one in follow_ups(events)] == [CONTROL]
    (follow_up,) = follow_ups(events)
    assert calls(events) == []
    sign_every_open_item(tmp_path, "the margins hold")
    events, step = resume(rig)
    assert step.kind == "done"
    (call,) = calls(events)
    assert isinstance(call, IntegrationGateRan) and call.seq > follow_up.seq
    assert [e for e in events if isinstance(e, Incident)] == []
    replay(events)


def test_a_late_merge_that_reached_nothing_gets_a_line_of_its_own(tmp_path: Path) -> None:
    rig, _ = _closing_with_a_person(tmp_path, mass=0.32)  # the mass sizing's first pass wrote
    _decide_closing(tmp_path, "approve")
    events, step = resume(rig)
    assert step == Step(kind="wait")
    assert follow_ups(events) == []
    first, second = none_owed(events)
    (taken,) = [e for e in events if isinstance(e, DecisionTaken)]
    assert first.seq < taken.seq < second.seq
    sign_every_open_item(tmp_path, "the margins hold")
    events, step = resume(rig)
    assert step.kind == "done"
    assert len(none_owed(events)) == 2


def test_a_log_with_no_second_line_as_written_before_replays_to_the_same_end(
    tmp_path: Path,
) -> None:
    """The version before wrote the line once and went on to the wait: its logs still replay."""
    rig, _ = _closing_with_a_person(tmp_path, mass=0.32)
    _decide_closing(tmp_path, "approve")
    resume(rig)
    sign_every_open_item(tmp_path, "the margins hold")
    events, step = resume(rig)
    assert step.kind == "done"
    earlier = without(events, none_owed(events)[-1])
    assert len(none_owed(earlier)) == 1
    for end in range(1, len(earlier) + 1):
        replay(earlier[:end])  # refuses no line the version before wrote, wherever it was cut
    assert replay(earlier).next_step() == step


def test_a_decision_that_ends_the_pass_leaves_the_line_standing(tmp_path: Path) -> None:
    rig, _ = _closing_with_a_person(tmp_path)
    rig.reviewer.unavailable.update(dict.fromkeys(range(5, 12), NO_VERDICT))
    effects: list[str] = []
    while not effects or effects[-1] != "end_subtask":
        assert len(effects) < 5
        _decide_closing(tmp_path, "reject")
        events, _step = resume(rig)
        effects.append([e for e in events if isinstance(e, DecisionTaken)][-1].effect)
    last = [e for e in events if isinstance(e, DecisionTaken)][-1]
    assert [line for line in none_owed(events) if line.seq > last.seq] == []
    assert replay(events).no_follow_up == none_owed(events)[-1]
    assert follow_ups(events) == []
