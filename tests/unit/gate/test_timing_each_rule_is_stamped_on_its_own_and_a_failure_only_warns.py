"""The timing check's records: check 9, each rule on its own, and a failure that only warns.

The runner stamps each timing rule that formed an instance as a record set of its own, as it
does each law: a pass with the rule's own count where it failed nowhere, its count on its
failing record where it failed, and its unchecked records where it judged nothing. So a rule
that judged nothing is never hidden behind one that judged much, and a run can state how many
instances each rule evaluated. Where no timing figure is declared at all, one empty pass says
so, and that record, like every record of checks 1 to 8, names no rule.

The check runs at module and at system scope and blocks at neither: its failure is a warning in
either gate mode, and the verdict is what it was without it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from gate_fixtures import all_six, fixed, graph, node
from timing_fixtures import BUDGET, LATE, MODULE, PLANNED, payloads, view_of, with_values

from physgate.gate.exceptions import TimingRecordError
from physgate.gate.graph import GraphView
from physgate.gate.registry import CADENCE, REGISTRY, RegisteredCheck
from physgate.gate.result import CheckRun, Observation, RuleCount
from physgate.gate.runner import PhysicsGate
from physgate.orchestrator.protocols import (
    CHECK_NUMBERS,
    LAST_CHECK,
    CheckRecord,
    GateResult,
    PassDetails,
    RunningGateMode,
    Scope,
    TimingDetails,
    UncheckedDetails,
)

SCOPES: tuple[Scope, ...] = ("subtask", "module", "system")


def timing(result: GateResult, scope: Scope | None = None) -> list[CheckRecord]:
    return [r for r in result.checks if r.name == "timing" and scope in (None, r.scope)]


def test_the_timing_check_is_the_ninth_and_last_and_warns_at_both_its_scopes() -> None:
    assert CHECK_NUMBERS["timing"] == 9 == LAST_CHECK
    assert REGISTRY[-1].name == "timing"
    assert REGISTRY[-1].number == 9
    assert dict(CADENCE["timing"]) == {"module": "warn", "system": "warn"}


@pytest.mark.parametrize("mode", ["on", "observe"])
def test_a_delay_past_its_budget_is_a_warning_and_the_verdict_stays_a_pass(
    tmp_path: Path, mode: RunningGateMode
) -> None:
    late = view_of(tmp_path / "late", payloads(with_values(computation_delay=LATE)))
    clean = view_of(tmp_path / "clean", payloads())
    result = PhysicsGate().run(late, SCOPES, mode)
    without = PhysicsGate().run(clean, SCOPES, mode)
    warnings = [r for r in result.checks if r.outcome == "warn"]
    assert [(r.check, r.name, r.scope, r.blocking) for r in warnings] == [
        (9, "timing", "module", False),
        (9, "timing", "system", False),
    ]
    for record in warnings:
        assert isinstance(record.details, TimingDetails)
        assert record.details.rule == "delay_within_budget"
        assert record.node == MODULE
        assert record.gate_mode == mode
    assert (result.verdict, result.failing_check, result.numeric_output, result.quantities) == (
        without.verdict,
        without.failing_check,
        without.numeric_output,
        without.quantities,
    )
    assert result.verdict == "pass"
    assert "with 2 warning(s)" in result.finding
    assert "the timing rule delay_within_budget does not hold" in result.finding
    assert not any(r.outcome == "fail" for r in timing(result))


def test_the_timing_check_does_not_run_at_subtask_scope(tmp_path: Path) -> None:
    view = view_of(tmp_path / "g", payloads(with_values(computation_delay=LATE)))
    result = PhysicsGate().run(view, ("subtask",), "on")
    assert timing(result) == []


def test_each_rule_that_formed_has_its_own_pass_with_its_own_count(tmp_path: Path) -> None:
    planned = {**PLANNED, "cpu_utilisation_limit": (0.5, "1")}
    declared = with_values(computation_delay_budget=(0.0019, "s"))
    result = PhysicsGate().run(view_of(tmp_path / "g", payloads(declared, planned)), SCOPES, "on")
    for scope in ("module", "system"):
        records = timing(result, scope)
        assert [r.outcome for r in records] == ["pass"] * 4
        assert [(r.details.rule, r.details.evaluated) for r in records] == [  # type: ignore[union-attr]
            ("update_fits_period", 1),
            ("utilisation_covers_update", 1),
            ("utilisation_within_limit", 1),
            ("delay_within_budget", 2),
        ]
        assert records[3].message == (
            "the timing rule delay_within_budget found nothing wrong (2 evaluated)"
        )
        assert all(r.node is None and r.blocking is False for r in records)


def test_a_rule_that_judged_nothing_writes_its_unchecked_record_and_no_pass(
    tmp_path: Path,
) -> None:
    result = PhysicsGate().run(view_of(tmp_path / "g", payloads()), ("system",), "on")
    by_rule: dict[str | None, list[str]] = {}
    for record in timing(result):
        by_rule.setdefault(getattr(record.details, "rule", None), []).append(record.outcome)
    assert by_rule == {
        "update_fits_period": ["pass"],
        "utilisation_covers_update": ["pass"],
        "utilisation_within_limit": ["unchecked"],
        "delay_within_budget": ["pass"],
    }
    (unjudged,) = [r for r in timing(result) if r.outcome == "unchecked"]
    assert isinstance(unjudged.details, UncheckedDetails)
    assert unjudged.details.rule == "utilisation_within_limit"
    assert unjudged.node == MODULE


def test_a_failing_rule_carries_its_count_and_the_other_rules_keep_their_passes(
    tmp_path: Path,
) -> None:
    declared = with_values(computation_delay=LATE, computation_delay_budget=(0.003, "s"))
    result = PhysicsGate().run(view_of(tmp_path / "g", payloads(declared)), ("system",), "on")
    records = timing(result)
    (warned,) = [r for r in records if r.outcome == "warn"]
    assert isinstance(warned.details, TimingDetails)
    # Two ceilings bound the delay, the module's own and the plan's; one of them is passed.
    assert warned.details.evaluated == 2
    assert f"computation_delay_budget({BUDGET})" in warned.details.expression
    passes = {r.details.rule: r.details.evaluated for r in records if r.outcome == "pass"}  # type: ignore[union-attr]
    assert passes == {"update_fits_period": 1, "utilisation_covers_update": 1}


def test_a_graph_with_no_timing_figure_gets_one_empty_pass_that_names_no_rule(
    tmp_path: Path,
) -> None:
    graph(tmp_path / "g", node("electrical.motor", quantities={"stall_current": (1.6, "A")}))
    view = GraphView.read(tmp_path / "g", base_revision=0)
    result = PhysicsGate().run(view, SCOPES, "on")
    records = timing(result)
    assert [(r.scope, r.outcome) for r in records] == [("module", "pass"), ("system", "pass")]
    for record in records:
        assert record.message == "the timing check found nothing wrong (0 evaluated)"
        assert json.loads(record.model_dump_json())["details"] == {"form": "pass", "evaluated": 0}


def test_no_record_of_checks_1_to_8_carries_a_rule_field(tmp_path: Path) -> None:
    graph(tmp_path / "g", *all_six())
    view = GraphView.read(tmp_path / "g", base_revision=0)
    result = PhysicsGate().run(view, SCOPES, "on")
    others = [r for r in result.checks if r.name != "timing"]
    assert len({r.name for r in others}) == 8
    for record in others:
        assert "rule" not in json.loads(record.model_dump_json())["details"]


def test_a_gate_result_with_timing_records_reads_back_from_its_line_unchanged(
    tmp_path: Path,
) -> None:
    declared = with_values(computation_delay=LATE, periodic_task_count=(2.5, "1"))
    result = PhysicsGate().run(view_of(tmp_path / "g", payloads(declared)), SCOPES, "observe")
    assert {r.outcome for r in timing(result)} == {"pass", "warn", "unchecked"}
    assert GateResult.model_validate_json(result.model_dump_json()) == result


# What a record may say.


def _record(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "check": 9,
        "name": "timing",
        "scope": "module",
        "outcome": "pass",
        "blocking": False,
        "node": None,
        "module": None,
        "value": None,
        "expected": None,
        "tool": "t",
        "message": "m",
        "gate_mode": "on",
        "details": PassDetails(evaluated=1, rule="update_fits_period"),
    }
    return {**base, **changes}


def test_a_timing_record_names_its_rule_unless_nothing_formed() -> None:
    CheckRecord(**_record())  # type: ignore[arg-type]
    CheckRecord(**_record(details=PassDetails(evaluated=0)))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="names its rule"):
        CheckRecord(**_record(details=PassDetails(evaluated=1)))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="names its rule"):
        CheckRecord(
            **_record(  # type: ignore[arg-type]
                outcome="unchecked", details=UncheckedDetails(quantities=("update_rate",))
            )
        )


def test_no_other_check_s_record_names_a_rule() -> None:
    for details in (
        PassDetails(evaluated=1, rule="update_fits_period"),
        UncheckedDetails(quantities=("update_rate",), rule="update_fits_period"),
    ):
        with pytest.raises(ValueError, match="only the timing check names a rule"):
            CheckRecord(
                **_record(  # type: ignore[arg-type]
                    check=4, name="power", outcome=details.form, details=details
                )
            )


def test_a_timing_warning_cannot_be_recorded_as_blocking(tmp_path: Path) -> None:
    view = view_of(tmp_path / "g", payloads(with_values(computation_delay=LATE)))
    (warned,) = [
        r for r in PhysicsGate().run(view, ("system",), "on").checks if r.outcome == "warn"
    ]
    with pytest.raises(ValueError, match="a warning never blocks"):
        CheckRecord(**{**warned.model_dump(), "details": warned.details, "blocking": True})


def test_a_rule_name_the_check_does_not_have_is_refused() -> None:
    with pytest.raises(ValueError, match="rule"):
        PassDetails(evaluated=1, rule="deadline_met")  # type: ignore[arg-type]


# What the runner refuses.


def _unjudged(rule: str | None) -> Observation:
    return Observation(
        outcome="unchecked",
        node=MODULE,
        module=None,
        value=None,
        expected=None,
        message="cannot be judged",
        details=UncheckedDetails(quantities=("update_rate",), rule=rule),  # type: ignore[arg-type]
    )


def _reporting(run: CheckRun) -> PhysicsGate:
    return PhysicsGate(registry=(RegisteredCheck(name="timing", run=lambda ctx: run),))


@pytest.mark.parametrize("rule", [None, "delay_within_budget"])
def test_an_observation_of_a_rule_the_check_did_not_count_stops_the_gate(
    tmp_path: Path, rule: str | None
) -> None:
    view = view_of(tmp_path / "g", payloads())
    run = CheckRun(
        tool="t",
        evaluated=1,
        observations=(_unjudged(rule),),
        rule_evaluated=(RuleCount(rule="update_fits_period", evaluated=1),),
    )
    with pytest.raises(TimingRecordError):
        _reporting(run).run(view, ("system",), "on")


def test_a_rule_reported_without_any_count_stops_the_gate(tmp_path: Path) -> None:
    view = view_of(tmp_path / "g", payloads())
    run = CheckRun(tool="t", evaluated=0, observations=(_unjudged("update_fits_period"),))
    with pytest.raises(TimingRecordError):
        _reporting(run).run(view, ("system",), "on")


def test_the_rules_counts_add_up_to_the_check_s_and_no_rule_is_counted_twice() -> None:
    one = RuleCount(rule="update_fits_period", evaluated=1)
    with pytest.raises(ValueError, match="do not add up"):
        CheckRun(tool="t", evaluated=3, observations=(), rule_evaluated=(one,))
    with pytest.raises(ValueError, match="counted twice"):
        CheckRun(tool="t", evaluated=2, observations=(), rule_evaluated=(one, one))


def test_a_check_that_counts_no_rule_is_stamped_as_it_always_was(tmp_path: Path) -> None:
    view = view_of(tmp_path / "g", payloads())
    result = PhysicsGate(registry=(fixed("power", evaluated=3),)).run(view, ("module",), "on")
    (record,) = result.checks
    assert record.message == "the power check found nothing wrong (3 evaluated)"
    assert json.loads(record.model_dump_json())["details"] == {"form": "pass", "evaluated": 3}
