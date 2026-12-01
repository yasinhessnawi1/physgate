"""A computation delay past the plan's budget, through the real loop: a warning, nothing blocked.

The fourth slice run on the reference brief declared a longest update of 2.2745625 ms at
100.0000129 Hz, a utilisation of 0.244 and a computation delay of 1.44725 ms on its firmware
module's node, against a computation delay budget of 2 ms the plan had written on the interface
node that module's edge names. This drives one stand-in run through the ``physgate`` command
with the real binary on the scripted endpoint (no model, no key) and the real gate, on nodes
of that shape that carry those numbers under the catalogue's names, and reads what the loop
wrote:

- **The delay raised to 2.5 ms.** Under ``on`` and under ``observe`` the timing check writes one
  warning at module scope, on the module's node, that names the rule, both numbers with the
  node and source of each, and how far the delay is over. The verdict is the same pass a clean
  design gets, nothing is blocked, the reviewer stand-in runs, the module merges and nothing is
  escalated. The integration call judges the same instance again at system scope and warns too.
- **The catch table** counts the warning as no catch.
- **Gate mode off**: no check runs, so no timing record is written.
- **The run's own numbers**: every rule those numbers reach passes with its own count, the
  rule the plan declared no limit for says so as unchecked, and nothing warns.

The stand-in role is ``electrical``, which owes no sign-off, so the run ends; the plan's one
interface node is the one that holds the budget, as it was in the run. Nothing here says the
firmware is schedulable or that a declared figure was measured: the gate compared declared
numbers. The injected design is this row's own and is not one of the evaluation's.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

import pytest
from gate_fixtures import node
from gate_run import build_install, drive_run

from physgate.orchestrator.catches import catches
from physgate.orchestrator.events import (
    GateRan,
    GateSkipped,
    IntegrationGateRan,
    Merged,
    ReviewRan,
)
from physgate.orchestrator.gate_events import GateEvent
from physgate.orchestrator.protocols import (
    CheckRecord,
    PassDetails,
    TimingDetails,
    UncheckedDetails,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (os.environ.get("PHYSGATE_CLAUDE_BIN") or shutil.which("claude")),
        reason="no Claude Code binary on this machine",
    ),
]

BRIEF = (
    "STAND-IN BRIEF, written for the timing-budget check's integration rows; not the reference "
    "design's brief.\n\nState the loop timing of a small robot's controller.\n"
)

BUDGET = "iface.loop_timing"
MODULE = "electrical.build_result"

#: The plan's interface node: the computation delay budget, 2 ms, as the run's plan wrote it.
PLAN: dict[str, Any] = {
    "id": BUDGET,
    "kind": "interface",
    "domain": "electrical",
    "owner_role": "electrical",
    "quantities": {
        "computation_delay_budget": {
            "value": 0.002,
            "unit": "s",
            "source": "the plan's budget from the sample to the command",
            "written_by": "electrical",
        }
    },
    "requirements": [],
    "constrains": [],
    "model": None,
    "geometry_hash": "sha256:0",
    "updated": "2026-09-26T00:00:00Z",
}


def module(delay: float) -> tuple[dict[str, Any], ...]:
    """The module's node with the run's figures and a computation delay of ``delay`` seconds."""
    return (
        node(
            MODULE,
            quantities={
                "update_execution_time": (0.0022745625, "s"),
                "update_rate": (100.0000129, "Hz"),
                "cpu_utilisation": (0.244, "1"),
                "computation_delay": (delay, "s"),
            },
            constrains=[BUDGET],
        ),
    )


LATE = module(0.0025)
CLEAN = module(0.00144725)

#: One run per (design, mode), made by the first row that asks for it.
_RUNS: dict[tuple[str, str], tuple[Any, list[Any], Any, list[dict[str, Any]]]] = {}


@pytest.fixture(scope="module")
def install(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_install(tmp_path_factory)


def run_of(
    design: str,
    mode: str,
    tmp_path: Path,
    install: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[Any, list[Any], Any, list[dict[str, Any]]]:
    if (design, mode) not in _RUNS:
        _RUNS[design, mode] = drive_run(
            tmp_path,
            install,
            monkeypatch,
            capsys,
            [("timing", "modules/timing")],
            LATE if design == "late" else CLEAN,
            f"timing_{design}_{mode}",
            gate_mode=mode,
            brief=BRIEF,
            interface=PLAN,
        )
    return _RUNS[design, mode]


def timing_records(result: Any) -> list[CheckRecord]:
    return [r for r in result.checks if r.name == "timing"]


@pytest.mark.parametrize("mode", ["on", "observe"])
def test_a_delay_past_the_budget_is_a_warning_that_names_both_numbers_and_blocks_nothing(
    mode: str,
    tmp_path: Path,
    install: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    printed, events, reviewer, lines = run_of("late", mode, tmp_path, install, monkeypatch, capsys)
    (gated,) = [e for e in events if isinstance(e, GateRan)]
    (record,) = [r for r in timing_records(gated.result) if r.outcome == "warn"]
    assert (record.check, record.node, record.scope, record.blocking, record.gate_mode) == (
        9,
        MODULE,
        "module",
        False,
        mode,
    )
    details = record.details
    assert isinstance(details, TimingDetails)
    # The record names the rule, the instance, both numbers and where each came from.
    assert details.rule == "delay_within_budget"
    assert (
        details.expression == f"computation_delay({MODULE}) <= computation_delay_budget({BUDGET})"
    )
    assert (details.left.value, details.right.value, details.left.unit) == (0.0025, 0.002, "s")
    assert details.excess.value == 0.0005
    assert details.evaluated == 1
    figure, ceiling = details.inputs
    assert (figure.node_id, figure.name, figure.declared.value) == (
        MODULE,
        "computation_delay",
        0.0025,
    )
    assert (ceiling.node_id, ceiling.name, ceiling.declared.value) == (
        BUDGET,
        "computation_delay_budget",
        0.002,
    )
    assert figure.source and figure.written_by == "electrical"
    assert ceiling.source == "the plan's budget from the sample to the command"
    assert details.statement and details.source
    # Nothing is blocked: the verdict is not a failure, the reviewer runs, the module merges.
    assert (gated.result.verdict, gated.result.failing_check, gated.result.mode) == (
        "pass",
        None,
        mode,
    )
    assert [r for r in gated.result.checks if r.outcome == "fail"] == []
    assert len([e for e in events if isinstance(e, ReviewRan)]) == 1 and reviewer.calls == 1
    assert len([e for e in events if isinstance(e, Merged)]) == 1
    assert set(printed["subtasks"].values()) == {"done"}
    assert printed["open_queue_items"] == []
    # The gate's lines carry the warning on its node, stamped with the run's mode.
    carried = [
        x for x in lines if x["name"] == "timing" and x["outcome"] == "warn" and x["node"] == MODULE
    ]
    assert [(x["scope"], x["check"], x["blocking"], x["gate_mode"]) for x in carried] == [
        ("module", 9, False, mode),
        ("system", 9, False, mode),
    ]
    # The integration call judges the same instance again at system scope, and warns too.
    (integrated,) = [e for e in events if isinstance(e, IntegrationGateRan)]
    assert (integrated.result.verdict, integrated.result.mode) == ("pass", mode)
    assert [
        r.details.rule
        for r in timing_records(integrated.result)
        if r.outcome == "warn" and isinstance(r.details, TimingDetails)
    ] == ["delay_within_budget"]


@pytest.mark.parametrize("mode", ["on", "observe"])
def test_the_verdict_is_the_one_the_run_s_own_numbers_get(
    mode: str,
    tmp_path: Path,
    install: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    late_printed, late, _, _ = run_of("late", mode, tmp_path, install, monkeypatch, capsys)
    clean_printed, clean, _, _ = run_of("clean", mode, tmp_path, install, monkeypatch, capsys)

    def verdicts(events: list[Any]) -> list[tuple[str, str | None]]:
        return [
            (e.result.verdict, e.result.failing_check)
            for e in events
            if isinstance(e, GateRan | IntegrationGateRan)
        ]

    assert verdicts(late) == verdicts(clean) == [("pass", None), ("pass", None)]
    assert late_printed["subtasks"] == clean_printed["subtasks"]
    assert late_printed["step"] == clean_printed["step"]

    # Every other check wrote the same records for both designs' attempts, but for the numbers
    # the delay itself appears in: only the timing check tells the two apart by its outcome.
    def outcomes(events: list[Any]) -> list[tuple[str, str, str]]:
        (gated,) = [e for e in events if isinstance(e, GateRan)]
        return [(r.name, r.scope, r.outcome) for r in gated.result.checks if r.name != "timing"]

    assert outcomes(late) == outcomes(clean)


@pytest.mark.parametrize("mode", ["on", "observe"])
def test_the_catch_table_counts_the_warning_as_no_catch(
    mode: str,
    tmp_path: Path,
    install: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, events, reviewer, lines = run_of("late", mode, tmp_path, install, monkeypatch, capsys)
    assert reviewer.calls == 1
    rows = catches([GateEvent.model_validate(x) for x in lines])
    (timing,) = [r for r in rows if r.name == "timing"]
    assert timing.check == 9 and timing.gate_mode == mode
    assert timing.checks_run == 2
    assert (
        timing.blocking_failures,
        timing.reviewer_had_passed,
        timing.artefacts_caught,
        timing.caught_after_reviewer_passed,
    ) == (0, 0, 0, 0)
    (every,) = [r for r in rows if r.name == "all"]
    assert (every.blocking_failures, every.artefacts_caught) == (0, 0)


def test_with_the_gate_off_no_timing_record_is_written(
    tmp_path: Path,
    install: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    printed, events, reviewer, lines = run_of("late", "off", tmp_path, install, monkeypatch, capsys)
    assert [e for e in events if isinstance(e, GateRan)] == []
    (skipped,) = [e for e in events if isinstance(e, GateSkipped)]
    assert skipped.reason == "gate_mode=off"
    assert lines == []
    assert len([e for e in events if isinstance(e, Merged)]) == 1 and reviewer.calls == 1
    assert printed["step"] == "done"


def test_the_run_s_own_numbers_pass_each_rule_they_reach_and_none_warns(
    tmp_path: Path,
    install: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    printed, events, reviewer, _ = run_of("clean", "on", tmp_path, install, monkeypatch, capsys)
    (gated,) = [e for e in events if isinstance(e, GateRan)]
    records = timing_records(gated.result)
    assert [r for r in records if r.outcome in ("warn", "fail")] == []
    passes = {
        r.details.rule: r.details.evaluated
        for r in records
        if r.outcome == "pass" and isinstance(r.details, PassDetails)
    }
    assert passes == {
        "update_fits_period": 1,
        "utilisation_covers_update": 1,
        "delay_within_budget": 1,
    }
    # The plan declared no utilisation limit: that rule judged nothing here, and says why.
    (unjudged,) = [r for r in records if r.outcome == "unchecked"]
    assert isinstance(unjudged.details, UncheckedDetails)
    assert unjudged.details.rule == "utilisation_within_limit"
    assert "no cpu_utilisation_limit is declared" in unjudged.message
    assert gated.result.verdict == "pass"
    assert reviewer.calls == 1 and set(printed["subtasks"].values()) == {"done"}
