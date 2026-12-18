"""A run records the repair budget it ran under, and every rule reads that one (ARCH-030).

A run started now writes five on its first line: four rejections are each repaired, the first
by its finding and the second to fourth by the finding, the failing check and its number, and
the fifth goes to the approval queue with all five trajectories. A run whose first line names
no budget ran under three, as every run recorded before the line named one did, and replays as
it did: its third rejection goes to the queue and an attempt past its one fix, the fourth, is
refused though the schema admits the sixth.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from loop_fakes import FakeGate, Rig, plan

from physgate.orchestrator.budget import ATTEMPT_LIMIT, REPAIR_BUDGET
from physgate.orchestrator.events import (
    AttemptRejected,
    EscalationDecided,
    Merged,
    RunStarted,
    StageEntered,
    read_events,
)
from physgate.orchestrator.replay import replay


def _run(tmp_path: Path, rejections: int) -> Rig:
    rig = Rig(tmp_path, gate=FakeGate(verdicts=["fail"] * rejections))
    loop = rig.open()
    loop.start(plan("s1"))
    loop.run()
    loop.close()
    return rig


def _first_line(tmp_path: Path) -> dict[str, object]:
    first: dict[str, object] = json.loads((tmp_path / "events.jsonl").read_text().splitlines()[0])
    return first


def test_a_run_started_now_records_five_on_its_first_line(tmp_path: Path) -> None:
    _run(tmp_path, 0)
    assert _first_line(tmp_path)["repair_budget"] == REPAIR_BUDGET == 5
    events = read_events(tmp_path / "events.jsonl")
    assert isinstance(events[0], RunStarted) and events[0].budget == 5
    assert replay(events).repair_budget == 5


def test_five_rejections_repair_by_template_then_escalate_with_all_five_trajectories(
    tmp_path: Path,
) -> None:
    rig = _run(tmp_path, 5)
    requests = rig.dispatcher.requests
    assert [r.attempt for r in requests] == [1, 2, 3, 4, 5]
    told = [r.repair_instruction for r in requests]
    assert told[0] is None
    first = told[1]
    assert first is not None and "Attempt 1 of 5 was rejected" in first
    assert "Failing check" not in first and "4 attempts remain" in first
    for attempt, left in ((2, "3 attempts remain"), (3, "2 attempts remain"), (4, "1 attempt")):
        text = told[attempt]
        assert text is not None and f"Attempt {attempt} of 5 was rejected" in text
        assert "Failing check: magnitude" in text and "Computed value: 3.4 A" in text
        assert left in text
    events = read_events(tmp_path / "events.jsonl")
    assert [e.attempt for e in events if isinstance(e, AttemptRejected)] == [1, 2, 3, 4, 5]
    decided = [e for e in events if isinstance(e, EscalationDecided)]
    # Only the fifth rejection is forced to a person; each before it was routed back by rule.
    assert [(e.attempt, e.decision.forced) for e in decided] == [
        (1, False),
        (2, False),
        (3, False),
        (4, False),
        (5, True),
    ]
    assert all(e.state.repair_budget == 5 for e in decided)
    state = replay(events)
    assert state.subtasks["s1"].status == "escalated"


def test_the_fifth_rejection_s_item_names_all_five_attempts_and_carries_their_trajectories(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, gate=FakeGate(verdicts=["fail"] * 5))
    loop = rig.open()
    loop.start(plan("s1"))
    loop.run()
    (item,) = loop.queue.open_items()
    loop.close()
    assert item.source == "repair_budget_exhausted"
    assert item.decision_required.startswith("Subtask s1 was rejected on all 5 attempts.")
    assert len(item.trajectories) == 5


def test_four_rejections_and_the_fifth_attempt_merges(tmp_path: Path) -> None:
    rig = _run(tmp_path, 4)
    assert [r.attempt for r in rig.dispatcher.requests] == [1, 2, 3, 4, 5]
    events = read_events(tmp_path / "events.jsonl")
    assert [e.attempt for e in events if isinstance(e, Merged)] == [5]
    assert replay(events).subtasks["s1"].status == "done"


def test_no_attempt_past_the_sixth_exists_even_in_the_record(tmp_path: Path) -> None:
    rig = Rig(tmp_path, gate=FakeGate(verdicts=["fail"] * 5))
    loop = rig.open()
    loop.start(plan("s1"))
    loop.run()
    with pytest.raises(ValueError):
        loop.log.emit(StageEntered, subtask_id="s1", attempt=ATTEMPT_LIMIT + 1, stage="resolve")
    with pytest.raises(ValueError, match="cannot start"):
        loop.log.emit(StageEntered, subtask_id="s1", attempt=ATTEMPT_LIMIT, stage="resolve")
    loop.close()


# --- a run that records no budget ran under three ------------------------------------------------


@pytest.mark.usefixtures("before_the_budget_was_recorded")
def test_a_run_whose_first_line_names_no_budget_escalates_at_its_third_rejection(
    tmp_path: Path,
) -> None:
    rig = _run(tmp_path, 3)
    assert "repair_budget" not in _first_line(tmp_path)
    assert [r.attempt for r in rig.dispatcher.requests] == [1, 2, 3]
    last = rig.dispatcher.requests[-1].repair_instruction
    assert last is not None and "Attempt 2 of 3 was rejected" in last
    events = read_events(tmp_path / "events.jsonl")
    state = replay(events)
    assert state.repair_budget == 3
    assert state.subtasks["s1"].status == "escalated"
    decided = [e for e in events if isinstance(e, EscalationDecided)]
    assert [e.decision.forced for e in decided] == [False, False, True]
    # Its states carry no budget, so they read and hash as every state before the field did.
    assert all("repair_budget" not in e.model_dump(mode="json")["state"] for e in decided)


def test_a_first_line_that_names_three_is_one_no_code_wrote() -> None:
    line = {
        "kind": "run_started",
        "seq": 0,
        "ts": "2026-12-04T00:00:00.000000Z",
        "run_id": "r",
        "gate_mode": "on",
        "config_sha256": "a" * 64,
    }
    assert RunStarted.model_validate(line).budget == 3
    assert RunStarted.model_validate(line | {"repair_budget": 5}).budget == 5
    # A budget a run may name, from one to ten, is a line this code could have written; three is
    # also the reading of no field. Past the largest a run may name, it was put there by hand.
    assert RunStarted.model_validate(line | {"repair_budget": 10}).budget == 10
    for refused in (0, -1, 11):
        with pytest.raises(ValueError):
            RunStarted.model_validate(line | {"repair_budget": refused})
