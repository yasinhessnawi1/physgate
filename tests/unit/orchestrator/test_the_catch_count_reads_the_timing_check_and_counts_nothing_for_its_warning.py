"""The readers of gate records take the timing check, and its warning is no catch.

Catch accounting (ARCH-083) counts per check number. A timing record is check 9, so the
per-check events and the catch table must each accept it; a reader capped at eight would refuse
the gate's line outright. The timing check blocks nowhere, so its failure is a warning, and a
warning is never a catch: on a real gate result in which a firmware module's computation delay
is past the plan's budget, with a reviewer who passed the attempt, the table counts the checks
run and no blocking failure, no artefact caught and nothing caught after a reviewer passed.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from gate_fixtures import node
from synthetic_ledger import Log

from physgate.gate.graph import GraphView
from physgate.gate.runner import PhysicsGate
from physgate.orchestrator.catches import CatchRow, catches
from physgate.orchestrator.escalation_state import GateCheck
from physgate.orchestrator.events import GateRan, IntegrationGateRan
from physgate.orchestrator.gate_events import gate_checks, gate_events
from physgate.orchestrator.protocols import GateResult, RunningGateMode, TimingDetails
from physgate.state.store import Store

MODULE = "firmware.build_result"


def late(root: Path, mode: RunningGateMode, scopes: tuple[str, ...]) -> GateResult:
    """The real gate's result on a firmware module 0.5 ms past the plan's 2 ms budget."""
    plan = node(
        "firmware.loop_timing",
        kind="interface",
        domain="firmware",
        quantities={"computation_delay_budget": (0.002, "s")},
    )
    module = node(
        MODULE,
        domain="firmware",
        quantities={"computation_delay": (0.0025, "s")},
        constrains=["firmware.loop_timing"],
    )
    store = Store(root)
    try:
        for payload in (plan, module):
            assert store.write_node(payload, "firmware").accepted
    finally:
        store.close()
    view = GraphView.read(root, base_revision=0)
    return PhysicsGate().run(view, scopes, mode)  # type: ignore[arg-type]


def logged(root: Path, mode: RunningGateMode) -> Log:
    """One attempt gated and passed by its reviewer, then the integration call."""
    log = Log(mode=mode)
    attempt = late(root / "attempt", mode, ("subtask", "module"))
    log.lines.append(GateRan(**log.env(), subtask_id="s1", attempt=1, result=attempt))
    log.review("s1", 1, "pass")
    whole = late(root / "whole", mode, ("system",))
    log.lines.append(IntegrationGateRan(**log.env(), result=whole))
    return log


def row(rows: list[CatchRow], name: str) -> CatchRow:
    (found,) = [r for r in rows if r.name == name]
    return found


@pytest.mark.parametrize("mode", ["on", "observe"])
def test_the_timing_warning_is_an_event_of_check_nine_and_the_catch_table_counts_nothing_for_it(
    tmp_path: Path, mode: RunningGateMode
) -> None:
    log = logged(tmp_path, mode)
    events = gate_events(log.lines, log.manifest_id)
    timing = [e for e in events if e.name == "timing"]
    assert {e.check for e in timing} == {9}
    assert [(e.scope, e.outcome, e.blocking) for e in timing] == [
        ("module", "warn", False),
        ("system", "warn", False),
    ]
    # The reviewer had passed the attempt the warning is about, and it is still no catch.
    assert timing[0].reviewer_had_passed is True
    rows = catches(events)
    nine = row(rows, "timing")
    assert nine.check == 9
    assert nine.checks_run == 2
    assert (
        nine.blocking_failures,
        nine.reviewer_had_passed,
        nine.reviewer_had_failed,
        nine.no_review,
        nine.artefacts_caught,
        nine.caught_after_reviewer_passed,
    ) == (0, 0, 0, 0, 0, 0)
    every = row(rows, "all")
    assert (every.blocking_failures, every.artefacts_caught) == (0, 0)
    assert every.caught_after_reviewer_passed == 0


def test_the_gate_check_view_keeps_the_warning_s_rule_and_both_numbers(tmp_path: Path) -> None:
    log = logged(tmp_path, "observe")
    (first, _) = [c for c in gate_checks(log.lines, log.manifest_id) if c.event.outcome == "warn"]
    assert isinstance(first.details, TimingDetails)
    assert first.details.rule == "delay_within_budget"
    assert (first.details.left.value, first.details.right.value) == (0.0025, 0.002)
    assert first.event.node == MODULE
    assert "0.0025 s <= 0.002 s is false" in first.message


def test_the_escalation_state_reads_a_timing_record() -> None:
    summary = GateCheck(check="timing", scope="module", outcome="warn", blocking=False)
    assert summary.check == "timing"
