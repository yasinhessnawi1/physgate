"""A module whose item a person approved without effect has ended, and may be restarted.

An approve is only recorded where a check of the harness refused the attempt (a confirmed
indicator, an unjudged scan hit, a failed gate). The item is then decided for good and nothing
runs the module again. It used to be said to wait on a person's decision for ever, and a restart
was refused with those words. One rule now says when a module has ended, and the waits of readers
and builders, the restart, the run's printed end and the served status all ask it.

Refused as before: an item still open, a decision held for an operator, a decision of another
verb or of a fixed rule, a module something is still held back for, and one past its allowance.
Every recorded log replays to the state it had: the same next step, statuses and ledger. The one
log here that holds such an approve was written by the code before the rule; only what its end
says of the module changes.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from loop_fakes import FakeReviewer, Rig, plan
from sign_off_rig import before_the_sign_off_rule  # noqa: F401 - the fixture, by name
from test_a_person_restarts_a_module_that_ended_without_a_merge import (
    _layer,
    _restart,
    _rig,
    _state,
    _store,
)
from test_a_queue_decision_acts_at_a_boundary import _confirmed, decide
from test_a_reader_is_held_only_on_a_producer_that_is_with_a_person import HELD_FOR_GOOD
from test_a_reader_is_let_go_by_a_producer_that_waits_for_it import item_of
from test_a_restarted_designer_supersedes_the_passes_and_lets_its_builder_run import (
    Store as DesignerStore,
)
from test_a_restarted_designer_supersedes_the_passes_and_lets_its_builder_run import (
    _restart as _restart_designer,
)
from wait_cycle_rig import (
    CLOSING,
    CONTROL,
    ELECTRICAL,
    FIRMWARE,
    SIZING,
    Shape,
    first_run,
    resumed,
    resumed_before,
)

from physgate import roles
from physgate.orchestrator import autonomy
from physgate.orchestrator.decisions import confirmed_indicators
from physgate.orchestrator.events import (
    BuilderHeld,
    DecisionTaken,
    DispatchReleased,
    IntegrationGateRan,
    read_events,
)
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.producer_wait import ended_unmerged
from physgate.orchestrator.queue import read_queue
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.restart_rules import complete_except, refusal, why_unmerged
from physgate.orchestrator.waiting import printed_step

TESTS = Path(__file__).resolve().parents[2]
RECORDED = Path(__file__).parent / "recorded" / "run_incomplete_after_an_approve_that_only_recorded"
#: What the code before the rule said of every other recorded log here.
REPLAYED: dict[str, dict[str, Any]] = json.loads((RECORDED / "other_logs.json").read_text())
OPEN = "it waits on a person's decision on its item: decide the item instead"


def _log(rig: Rig) -> list[dict[str, Any]]:
    return [json.loads(row) for row in (rig.run_dir / "events.jsonl").read_text().splitlines()]


def _open_run(run_dir: Path) -> Rig:
    """s1 and s3 merge; s2 fails every attempt, one with a confirmed indicator, and escalates."""
    rig = _rig(
        run_dir,
        reviewer=FakeReviewer(
            results={2: _confirmed(2)}, verdicts=["pass", *["fail"] * 5, "pass", *["fail"] * 10]
        ),
    )
    loop = rig.open()
    loop.start(plan("s1", "s2", "s3"))
    _layer(loop)
    assert loop.run().kind == "done"
    loop.close()
    return rig


def _resume(rig: Rig) -> str:
    loop = rig.open()
    _layer(loop)
    try:
        return str(loop.resume().kind)
    finally:
        loop.close()


def _approved_run(run_dir: Path) -> Rig:
    rig = _open_run(run_dir)
    decide(rig.run_dir, "approve")
    assert _resume(rig) == "done"
    return rig


def _recorded() -> RunState:
    return replay(read_events(RECORDED / "events.jsonl"))


# -- the module has ended, and may be restarted ---------------------------------------------------


def test_the_module_may_be_restarted_and_its_successor_runs(tmp_path: Path) -> None:
    rig = _approved_run(tmp_path / "run")
    rig.reviewer.verdicts[:] = []  # the successor's review passes
    store = _store(rig)
    shown = _restart(rig, store).proposal
    assert shown.ended == (
        "a person's approve of run-1-s2 was only recorded, so nothing merged, attempt 5"
    )
    assert shown.rejected_with is None
    line = _restart(rig, store, dry_run=False, sha256=shown.sha256).line
    assert line is not None
    state = _state(rig)
    # What kept the approve from merging stays binding on the successor.
    assert confirmed_indicators(state.subtasks[line.successor]) != ()
    assert _resume(rig) == "done"
    state = _state(rig)
    assert state.subtasks[line.successor].status == "done"
    assert isinstance(state.integration, IntegrationGateRan)
    assert printed_step("done", state) == ({"step": "done"}, 0)


def test_the_allowance_still_bounds_the_restarts(tmp_path: Path) -> None:
    rig = _approved_run(tmp_path / "run")
    store = _store(rig)
    subtask = "s2"
    for _ in range(2):
        shown = _restart(rig, store, subtask=subtask).proposal
        line = _restart(rig, store, subtask=subtask, dry_run=False, sha256=shown.sha256).line
        assert line is not None
        subtask = line.successor
        rig.reviewer.verdicts[:] = ["fail"] * 40
        assert _resume(rig) == "done"
        # The next item shows the earlier rounds, the approve that ended each among them.
        (item,) = read_queue(rig.run_dir).open_items()
        assert item.subtask_id == subtask and item.earlier_rounds is not None
        assert {d.verb for r in item.earlier_rounds for d in r.decisions} == {"approve"}
        decide(rig.run_dir, "approve")
        assert _resume(rig) == "done"
        assert ended_unmerged(_state(rig), subtask)
    with pytest.raises(RunStateError, match="restarted 2 times, the run's allowance per module"):
        _restart(rig, store, subtask=subtask)


# -- refused as before ----------------------------------------------------------------------------


def test_an_open_item_is_refused_until_the_run_has_taken_its_decision(tmp_path: Path) -> None:
    rig = _open_run(tmp_path / "run")
    state = _state(rig)
    assert refusal(state, "s2") == OPEN
    assert why_unmerged(state, "s2") == "waits on a person's decision on run-1-s2, attempt 5"
    decide(rig.run_dir, "approve")
    assert refusal(_state(rig), "s2") == OPEN
    with pytest.raises(RunStateError, match="decide the item instead"):
        _restart(rig, _store(rig))


def test_a_held_decision_has_not_ended_the_module() -> None:
    state = _recorded()
    taken = state.taken["run-1-s2"]
    state.taken["run-1-s2"] = taken.model_copy(update={"why_not": "held_os_layer_off"})
    assert not ended_unmerged(state, "s2")
    assert refusal(state, "s2") == OPEN


@pytest.mark.parametrize(
    "changed",
    [
        {"resolved_by": autonomy.LEVEL5_BY},
        {"verb": "reject"},
        {"verb": "choose", "position": "domain"},
        {"verb": None},
    ],
    ids=["a_rule_s_approve", "a_reject", "a_choice", "no_verb"],
)
def test_any_other_decision_without_effect_restarts_nothing_and_is_not_said_to_wait(
    changed: dict[str, object],
) -> None:
    state = _recorded()
    state.taken["run-1-s2"] = state.taken["run-1-s2"].model_copy(update=changed)
    assert ended_unmerged(state, "s2")
    said = refusal(state, "s2")
    assert said is not None and "took no effect" in said and "waits" not in said
    assert why_unmerged(state, "s2") == (
        "the decision on run-1-s2 was only recorded, so nothing merged, attempt 5"
    )
    (row,) = complete_except(state)
    assert row["restartable"] is False


def test_the_rule_of_level_5_restarts_no_module_on_a_recorded_approve() -> None:
    state = _recorded()
    assert refusal(state, "s2") is None
    assert autonomy.owed_restarts(state) == []


# -- something still waits for it -----------------------------------------------------------------


@pytest.fixture
def _older_rules(  # the wait rigs' histories are three attempts long, with no sign-off owed
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    request.getfixturevalue("before_the_sign_off_rule")
    request.getfixturevalue("before_the_budget_was_recorded")
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


@pytest.mark.usefixtures("_older_rules")
def test_a_module_a_reader_is_held_for_is_refused_until_the_reader_is_let_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shape = Shape(order=(CONTROL, FIRMWARE), reads=((CONTROL, FIRMWARE),))
    rig = shape.rig(tmp_path)
    rig.reviewer.results[1] = _confirmed(1)
    assert first_run(rig, monkeypatch, shape) == "wait"
    decide(rig.run_dir, "approve", item_id=item_of(_log(rig), CONTROL))
    resumed_before(rig, monkeypatch, shape, lambda e: isinstance(e, DispatchReleased))
    state = _state(rig)
    assert ended_unmerged(state, CONTROL)
    said = refusal(state, CONTROL)
    assert said is not None and f"still holds {FIRMWARE} for it" in said
    resumed(rig, monkeypatch, shape)
    state = _state(rig)
    assert state.subtasks[FIRMWARE].status == "done"
    assert refusal(state, CONTROL) is None


def _approved_designer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    """Sizing merges on a person's approve; control's is only recorded, and firmware builds it."""
    rig = HELD_FOR_GOOD.rig(tmp_path, verdicts=("fail",) * 6)
    rig.reviewer.results[4] = _confirmed(4)
    assert first_run(rig, monkeypatch, HELD_FOR_GOOD) == "wait"
    rows = _log(rig)
    decide(rig.run_dir, "approve", item_id=item_of(rows, CONTROL))
    decide(rig.run_dir, "approve", item_id=item_of(rows, SIZING))
    resumed(rig, monkeypatch, HELD_FOR_GOOD)
    return rig


@pytest.mark.usefixtures("_older_rules")
def test_a_designer_is_refused_while_its_builder_s_hold_still_names_the_item(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ended(event: object) -> bool:
        return isinstance(event, BuilderHeld) and event.why == "ended_unmerged"

    shape = Shape(
        order=(CONTROL, FIRMWARE, ELECTRICAL),
        reads=((FIRMWARE, ELECTRICAL),),
        design=((CONTROL, FIRMWARE),),
    )
    rig = shape.rig(tmp_path)
    rig.reviewer.results[1] = _confirmed(1)
    assert first_run(rig, monkeypatch, shape) == "wait"
    decide(rig.run_dir, "approve", item_id=item_of(_log(rig), CONTROL))
    resumed_before(rig, monkeypatch, shape, ended)
    state = _state(rig)
    held = state.design_waits.open.get((FIRMWARE, CONTROL))
    assert held is not None and held.why == "escalated"
    said = refusal(state, CONTROL)
    assert said is not None and f"still holds {FIRMWARE} for it" in said
    resumed(rig, monkeypatch, shape)
    assert refusal(_state(rig), CONTROL) is None


@pytest.mark.usefixtures("_older_rules")
def test_a_designer_is_restarted_once_its_builder_is_held_for_good(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _approved_designer(tmp_path, monkeypatch)
    state = _state(rig)
    assert state.next_step().kind == "unrun"
    assert [(r["subtask"], r["restartable"]) for r in complete_except(state)] == [
        (CONTROL, True),
        (FIRMWARE, False),
    ]
    store = DesignerStore(state, state.run_head or "")
    shown = _restart_designer(rig, store).proposal
    line = _restart_designer(rig, store, dry_run=False, sha256=shown.sha256).line
    assert [h.model_dump() for h in line.holds_closed] == [
        {"wait": "builder", "subtask_id": FIRMWARE, "on": CONTROL}
    ]
    assert _state(rig).subtasks[line.successor].status == "planned"


@pytest.mark.usefixtures("_older_rules")
def test_a_closing_pass_decided_without_effect_still_refuses_and_is_not_said_to_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shape = Shape(order=(SIZING, ELECTRICAL), reads=((SIZING, ELECTRICAL),))
    rig = shape.rig(tmp_path, verdicts=("pass", *["fail"] * 6))
    rig.reviewer.results[5] = _confirmed(5)
    first_run(rig, monkeypatch, shape)
    decide(rig.run_dir, "reject", "no", item_id=item_of(_log(rig), ELECTRICAL))
    resumed(rig, monkeypatch, shape)
    state = _state(rig)
    assert state.subtasks[CLOSING].status == "escalated"
    assert refusal(state, ELECTRICAL) == (
        "sizing's closing pass waits on a person's decision: decide it first"
    )
    decide(rig.run_dir, "approve", item_id=item_of(_log(rig), CLOSING))
    resumed(rig, monkeypatch, shape)
    state = _state(rig)
    assert ended_unmerged(state, CLOSING)
    said = refusal(state, ELECTRICAL)
    assert said is not None and said.startswith("sizing's closing pass did not merge")
    assert "waits" not in said


# -- older logs -----------------------------------------------------------------------------------


@pytest.mark.parametrize("log", sorted(REPLAYED))
def test_every_recorded_log_replays_to_the_state_it_had(log: str) -> None:
    """Read by the code before the rule, and kept beside the logs: none of them says otherwise."""
    state = replay(read_events(TESTS / log))
    kind = state.next_step().kind
    ledger = b"".join(line.model_dump_json().encode() + b"\n" for line in state.ledger)
    assert {
        "step": kind,
        "printed": list(printed_step(kind, state)),
        "statuses": {s: sub.status for s, sub in state.subtasks.items()},
        "ledger_sha256": hashlib.sha256(ledger).hexdigest(),
    } == REPLAYED[log]


def test_a_log_with_such_an_approve_replays_step_for_step_and_only_its_end_s_words_change() -> None:
    events = read_events(RECORDED / "events.jsonl")
    before = json.loads((RECORDED / "steps.json").read_text())
    kinds = [replay(events[:n]).next_step().kind for n in range(1, len(events) + 1)]
    assert kinds == before["next_steps"]
    state = replay(events)
    (taken,) = [e for e in events if isinstance(e, DecisionTaken)]
    assert (taken.verb, taken.acts) == ("approve", False)
    assert state.subtasks["s2"].status == "escalated"
    ledger = b"".join(line.model_dump_json().encode() + b"\n" for line in state.ledger)
    assert ledger == (RECORDED / "ledger.jsonl").read_bytes()
    printed, code = printed_step(kinds[-1], state)
    assert code == before["exit"]
    (was,), (now,) = before["printed"].pop("complete_except"), printed.pop("complete_except")  # type: ignore[misc]
    assert printed == before["printed"]
    assert was == {
        "subtask": "s2",
        "role": "electrical",
        "why": "waits on a person's decision on run-1-s2, attempt 5",
        "restartable": False,
        "why_not": OPEN,
    }
    assert now == {
        "subtask": "s2",
        "role": "electrical",
        "why": "a person's approve of run-1-s2 was only recorded, so nothing merged, attempt 5",
        "restartable": True,
    }
