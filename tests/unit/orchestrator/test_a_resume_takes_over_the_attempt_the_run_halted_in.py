"""A resume takes over the attempt that was at work, never an earlier module that is held.

A module whose attempt a person rejected stays active with its next attempt ordered, and that
attempt can be held while a module it reads from is itself with a person. The run goes on with
the rest of the plan meanwhile. When it then halts, or dies, in a later module, the work to take
over is the later module's: the held one is decided, and its next attempt has not begun. The
journal line a killed process wrote and did not record is the later module's own too.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import KilledError, Rig
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import (
    INTEG,
    hooked,
)
from test_a_queue_decision_acts_at_a_boundary import NO_VERDICT, _layer, decide
from test_a_usage_limit_is_its_own_cause_and_the_run_waits_for_its_reset import (
    NOON,
    RESETS,
    LimitDispatcher,
    clock,  # noqa: F401 - the fixture the rows name
)
from wait_cycle_rig import (
    CONTROL,
    ELECTRICAL,
    FIRMWARE,
    Shape,
    bounded,
    resumed,
    resumed_before,
    resumed_expecting,
)

from physgate import roles
from physgate.orchestrator.budget import InfraCause
from physgate.orchestrator.events import (
    Event,
    Halted,
    Incident,
    Resumed,
    WriteDone,
    read_events,
)
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.queue import read_queue
from physgate.orchestrator.replay import AttemptState, RunState, replay
from physgate.orchestrator.usage_limit import UsageLimit

#: Firmware reads control's interface, so firmware's next attempt waits while control is with a
#: person; electrical reads neither and goes on.
SHAPE = Shape(order=(FIRMWARE, CONTROL, ELECTRICAL), reads=((CONTROL, FIRMWARE),), closing=False)


@pytest.fixture(autouse=True)
def _sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def _events(rig: Rig) -> list[Event]:
    return list(read_events(rig.run_dir / "events.jsonl"))


def _state(rig: Rig) -> RunState:
    return replay(_events(rig))


def _held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    """Firmware rejected by a person and held on control's open item; electrical not begun."""
    rig = SHAPE.rig(tmp_path, verdicts=())
    rig.dispatcher = LimitDispatcher(trajectories=tmp_path / "run" / "sessions")
    rig.reviewer.unavailable.update({1: NO_VERDICT, 2: NO_VERDICT})
    loop = bounded(rig.open())

    def before_electrical(event: Event, written: Any) -> bool:  # noqa: ANN401 - the rig's list
        with_a_person = sum(one.kind == "escalated" for one in written) == 2
        return with_a_person and getattr(event, "subtask_id", None) == ELECTRICAL

    hooked(monkeypatch, loop, declared=SHAPE.order, kill=before_electrical)
    SHAPE.begin(loop)
    _layer(loop)
    with pytest.raises(KilledError):
        loop.run()
    loop.close()
    items = {i.subtask_id: i.item_id for i in read_queue(rig.run_dir).open_items()}
    decide(rig.run_dir, "reject", "again", item_id=items[FIRMWARE])
    return rig


@pytest.mark.parametrize(
    ("cause", "reason"),
    [
        ("usage_limit", "usage_limit"),
        ("api_error", "infrastructure_exhausted"),
        ("credential_refused", "credential_refused"),
    ],
)
def test_the_halted_module_is_resumed_and_not_the_held_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clock: list[Any],  # noqa: F811 - the fixture
    cause: InfraCause,
    reason: str,
) -> None:
    rig = _held(tmp_path, monkeypatch)
    first = len(rig.dispatcher.requests) + 1
    tries = range(first, first + (10 if reason == "infrastructure_exhausted" else 1))
    rig.dispatcher.infra.update(dict.fromkeys(tries, cause))
    if cause == "usage_limit":
        rig.dispatcher.limits[first] = UsageLimit(resets=RESETS)  # type: ignore[attr-defined]
    assert resumed(rig, monkeypatch, SHAPE) == "halted"
    halts = [e for e in _events(rig) if isinstance(e, Halted)]
    assert halts[-1].reason == reason
    state = _state(rig)
    assert state.subtasks[FIRMWARE].status == state.subtasks[ELECTRICAL].status == "active"

    clock[0] = NOON + timedelta(hours=3)
    rig.dispatcher.infra.clear()
    seen = len(_events(rig))
    resumed_expecting(rig, monkeypatch, SHAPE, "the later module's attempt goes on")
    (taken,) = [e for e in _events(rig)[seen:] if isinstance(e, Resumed)]
    assert (taken.subtask_id, taken.attempt, taken.point) == (ELECTRICAL, 1, "resolve")
    state = _state(rig)
    assert state.halted is None
    assert state.subtasks[ELECTRICAL].status == "done"
    assert state.subtasks[FIRMWARE].next_resolve == 2


def test_a_write_that_landed_before_a_kill_is_the_later_module_s_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _held(tmp_path, monkeypatch)
    resumed_before(
        rig,
        monkeypatch,
        SHAPE,
        lambda event: isinstance(event, WriteDone) and event.subtask_id == ELECTRICAL,
    )
    resumed(rig, monkeypatch, SHAPE)
    events = _events(rig)
    assert [e for e in events if isinstance(e, Incident)] == []
    done = [e for e in events if isinstance(e, WriteDone) and e.subtask_id == ELECTRICAL]
    assert len(done) == 1
    assert _state(rig).subtasks[ELECTRICAL].status == "done"


def test_an_approved_module_s_write_that_landed_before_a_kill_is_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A person's approve merges an attempt that had ended, so only its write says whose it is."""
    rig = _held(tmp_path, monkeypatch)
    rig.reviewer.unavailable[3] = NO_VERDICT
    resumed(rig, monkeypatch, SHAPE)
    items = {i.subtask_id: i.item_id for i in read_queue(rig.run_dir).open_items()}
    decide(rig.run_dir, "approve", "as built", item_id=items[ELECTRICAL])
    resumed_before(
        rig,
        monkeypatch,
        SHAPE,
        lambda event: isinstance(event, WriteDone) and event.subtask_id == ELECTRICAL,
    )
    state = _state(rig)
    assert state.subtasks[FIRMWARE].status == state.subtasks[ELECTRICAL].status == "active"
    resumed(rig, monkeypatch, SHAPE)
    assert [e for e in _events(rig) if isinstance(e, Incident)] == []
    assert _state(rig).subtasks[ELECTRICAL].status == "done"


def test_a_foreign_line_after_a_later_module_s_session_names_that_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _held(tmp_path, monkeypatch)
    loop = bounded(rig.open())
    hooked(monkeypatch, loop, declared=SHAPE.order)
    _layer(loop)
    call = len(rig.dispatcher.requests) + 1
    genuine = loop._graph.records_after  # noqa: SLF001 - the journal the loop accounts for

    def forge() -> None:
        monkeypatch.setattr(
            loop._graph,  # noqa: SLF001
            "records_after",
            lambda revision: [*genuine(revision), *genuine(0)[-1:]],
        )

    rig.dispatcher.during[call] = forge
    loop.resume()
    loop.close()
    (found,) = [e for e in _events(rig) if isinstance(e, Incident)]
    assert (found.cause, found.subtask_id) == ("foreign_journal_line", ELECTRICAL)


def test_a_halt_with_no_attempt_in_progress_is_said_and_never_passes_for_a_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _held(tmp_path, monkeypatch)
    # Firmware's reject is taken, then the run halts before electrical's session: no such halt is
    # written by the loop, whose resumable ones all come inside an attempt.
    resumed_before(
        rig, monkeypatch, SHAPE, lambda e: getattr(e, "subtask_id", None) == ELECTRICAL
    )
    loop = rig.open()
    loop.record.emit(Halted(**loop.record.envelope(), reason="os_layer_unavailable", detail="x"))
    loop.close()
    state = _state(rig)
    assert state.subtasks[FIRMWARE].status == "active"
    assert state.interrupted() is None
    before = len(_events(rig))
    with pytest.raises(RunStateError, match="no attempt in progress"):
        resumed(rig, monkeypatch, SHAPE)
    assert not any(isinstance(e, Resumed) for e in _events(rig)[before:])


def test_a_module_reopened_after_its_merge_is_passed_over_but_can_still_lift_a_halt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _held(tmp_path, monkeypatch)
    resumed(rig, monkeypatch, SHAPE)
    state = _state(rig)
    assert state.working() is None  # firmware is decided and held, control is with a person
    # What a reopen leaves: merged, active again, its next attempt ordered and not begun. A resume
    # may name its merge, so it is taken where nothing else is at work.
    reopened = state.subtasks[ELECTRICAL]
    assert reopened.attempts[-1].merged is not None
    reopened.status, reopened.next_resolve = "active", 2
    assert state.working() is reopened
    later = state.subtasks[INTEG]
    assert state.order.index(INTEG) > state.order.index(ELECTRICAL)
    later.status = "active"
    later.attempts.append(AttemptState(1))
    assert state.working() is later
