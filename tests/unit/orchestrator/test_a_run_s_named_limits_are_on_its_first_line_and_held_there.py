"""A run's named repair budget, restart allowance and autonomy level are on its first line.

Replay reads the log, not the configuration: what a rule reads of the run is what the first line
names. A run that names no limit writes the line it wrote before (a budget of five, and two
restarts where a person may restart), byte for byte. One that names ten attempts and four restarts
writes those, a measured run included, and is held to them: its tenth rejection goes to the
queue, never its fifth. ``level5`` is named only by a run at level 5.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from loop_fakes import FakeGate, Rig, plan
from pydantic import ValidationError
from sizing_restart_rig import layer

from physgate.orchestrator.budget import ATTEMPT_LIMIT, MAX_REPAIR_BUDGET
from physgate.orchestrator.events import AttemptRejected, EscalationDecided, RunStarted, read_events
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import RunLimits
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")


def _first(tmp_path: Path) -> dict[str, object]:
    line: dict[str, object] = json.loads((tmp_path / "events.jsonl").read_text().splitlines()[0])
    return line


def _run(tmp_path: Path, rejections: int, **overrides: object) -> Rig:
    rig = Rig(tmp_path, gate=FakeGate(verdicts=["fail"] * rejections), config_overrides=overrides)
    loop = rig.open()
    loop.start(plan("s1"))
    if overrides.get("queue_decisions") == "act":
        layer(loop)
    loop.run()
    loop.close()
    return rig


def test_a_run_that_names_no_limit_writes_today_s_line(tmp_path: Path) -> None:
    _run(tmp_path, 0)
    first = _first(tmp_path)
    assert first["repair_budget"] == 5
    assert "restarts" not in first and "autonomy" not in first


def test_a_run_that_names_ten_attempts_is_held_to_ten(tmp_path: Path) -> None:
    rig = _run(tmp_path, 10, limits=RunLimits(repair_budget=10))
    assert _first(tmp_path)["repair_budget"] == 10
    assert [r.attempt for r in rig.dispatcher.requests] == list(range(1, 11))
    events = read_events(tmp_path / "events.jsonl")
    assert [e.attempt for e in events if isinstance(e, AttemptRejected)] == list(range(1, 11))
    forced = [e.attempt for e in events if isinstance(e, EscalationDecided) and e.decision.forced]
    assert forced == [10]
    assert replay(events).repair_budget == 10


def test_the_schemas_hold_the_largest_budget_and_its_one_fix() -> None:
    assert ATTEMPT_LIMIT == MAX_REPAIR_BUDGET + 1
    with pytest.raises(ValidationError):
        RunStarted.model_validate(
            {
                "kind": "run_started",
                "seq": 0,
                "ts": "2026-12-18T00:00:00.000000Z",
                "run_id": "r",
                "gate_mode": "on",
                "config_sha256": "a" * 64,
                "repair_budget": MAX_REPAIR_BUDGET + 1,
            }
        )


def test_a_measured_run_that_names_restarts_writes_them(tmp_path: Path) -> None:
    _run(
        tmp_path,
        0,
        limits=RunLimits(module_restarts=4),
        queue_decisions="act",
        os_layer=PRESENT,
        held_out=("/held",),
    )
    assert _first(tmp_path)["restarts"] == 4


def test_a_level5_run_names_its_level_on_its_first_line(tmp_path: Path) -> None:
    _run(tmp_path, 0, autonomy="level5", queue_decisions="act", os_layer=PRESENT)
    assert _first(tmp_path)["autonomy"] == "level5"
    events = read_events(tmp_path / "events.jsonl")
    assert isinstance(events[0], RunStarted) and events[0].autonomy == "level5"
    assert replay(events).autonomy == "level5"


def test_a_review_may_be_resumed_three_times() -> None:
    from orch_helpers import make_config

    assert make_config(review_repair_resumes=3).review_repair_resumes == 3
    with pytest.raises(ValidationError):
        make_config(review_repair_resumes=4)
