"""Check 9 holds a firmware module's declared timing figures to its period and to the plan's budget.

The fourth slice run on the reference brief declared, on its firmware module's node, a longest
update of 2.2745625 ms at 100.0000129 Hz, a utilisation bound of 0.244 and a computation delay of
1.44725 ms; its plan declared a computation delay budget of 2 ms on the interface node the module's
edge names. Until this check each of those numbers was read for its unit and nothing else. The
graph here has that run's shape and its numbers, under the catalogue's names: an interface node
that holds the budget, and a component whose ``constrains`` edge names it. There is no node of
kind ``module`` in it, as there was none in the run.

Each rule passes on those numbers, and fails, as a warning that names both numbers and where
each came from, once a number is moved past its limit by any amount: the comparison is exact
and gives no allowance. The run declared no utilisation limit and no task count, so on its
numbers those two rules judge nothing and say so; they are judged here on a limit and a count
written for the test.

An instance the check cannot judge is recorded unchecked and never passed, each time naming the
rule and why.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest
from gate_fixtures import node
from timing_fixtures import BUDGET, MODULE, PLANNED, payloads, view_of, with_values

from physgate.gate import check_timing
from physgate.gate.bounds_table import load_bounds
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.result import CheckRun, Observation
from physgate.orchestrator.protocols import Scope, TimingDetails, UncheckedDetails


def ran(view: GraphView, scope: Scope = "system") -> CheckRun:
    return check_timing.run(CheckContext(view=view, scope=scope, bounds=load_bounds()))


def counts(run: CheckRun) -> dict[str, int]:
    return {c.rule: c.evaluated for c in run.rule_evaluated}


def of_rule(run: CheckRun, rule: str) -> list[Observation]:
    return [o for o in run.observations if getattr(o.details, "rule", None) == rule]


def one(observations: list[Observation]) -> Observation:
    assert len(observations) == 1, observations
    return observations[0]


# The run's numbers.


def test_every_rule_the_run_s_numbers_reach_passes_on_them(tmp_path: Path) -> None:
    run = ran(view_of(tmp_path / "g", payloads()))
    assert counts(run) == {
        "update_fits_period": 1,
        "utilisation_covers_update": 1,
        "utilisation_within_limit": 0,
        "delay_within_budget": 1,
    }
    assert run.evaluated == 3
    assert [o.outcome for o in run.observations] == ["unchecked"]


def test_the_run_declared_no_utilisation_limit_and_that_is_said_not_passed(tmp_path: Path) -> None:
    run = ran(view_of(tmp_path / "g", payloads()))
    record = one(of_rule(run, "utilisation_within_limit"))
    assert record.outcome == "unchecked"
    assert record.node == MODULE
    assert "no cpu_utilisation_limit is declared" in record.message
    assert isinstance(record.details, UncheckedDetails)
    assert record.details.quantities == ("cpu_utilisation", "cpu_utilisation_limit")


def test_the_run_declared_no_task_count_so_the_bound_forms_nowhere(tmp_path: Path) -> None:
    run = ran(view_of(tmp_path / "g", payloads()))
    assert "rate_monotonic_bound" not in counts(run)
    assert of_rule(run, "rate_monotonic_bound") == []


@pytest.mark.parametrize("tasks", [1, 2, 3, 7, 64, 256])
def test_the_run_s_utilisation_is_under_the_bound_for_any_number_of_tasks(
    tmp_path: Path, tasks: int
) -> None:
    # 0.244 is below ln 2, the bound's limit as the count grows, so no count is claimed here.
    declared = with_values(periodic_task_count=(tasks, "1"))
    run = ran(view_of(tmp_path / "g", payloads(declared)))
    assert counts(run)["rate_monotonic_bound"] == 1
    assert of_rule(run, "rate_monotonic_bound") == []


def test_a_limit_the_plan_declares_on_the_interface_node_is_judged(tmp_path: Path) -> None:
    planned = {**PLANNED, "cpu_utilisation_limit": (0.5, "1")}
    run = ran(view_of(tmp_path / "g", payloads(planned=planned)))
    assert counts(run)["utilisation_within_limit"] == 1
    assert run.observations == ()
    assert run.evaluated == 4


# One number past its limit.


def test_a_computation_delay_past_the_plan_s_budget_fails_naming_both_numbers_and_their_sources(
    tmp_path: Path,
) -> None:
    declared = with_values(computation_delay=(0.0025, "s"))
    run = ran(view_of(tmp_path / "g", payloads(declared)))
    record = one(of_rule(run, "delay_within_budget"))
    assert record.outcome == "fail"
    assert record.node == MODULE
    details = record.details
    assert isinstance(details, TimingDetails)
    assert details.expression == (
        f"computation_delay({MODULE}) <= computation_delay_budget({BUDGET})"
    )
    assert (details.left.value, details.left.unit) == (0.0025, "s")
    assert (details.right.value, details.right.unit) == (0.002, "s")
    assert (details.excess.value, details.excess.unit) == (0.0005, "s")
    assert details.evaluated == 1
    figure, ceiling = details.inputs
    assert (figure.node_id, figure.name, figure.declared.value) == (
        MODULE,
        "computation_delay",
        0.0025,
    )
    assert figure.source == "the firmware module's figure for computation_delay"
    assert figure.written_by == "firmware"
    assert (ceiling.node_id, ceiling.name, ceiling.declared.value) == (
        BUDGET,
        "computation_delay_budget",
        0.002,
    )
    assert ceiling.source == "the plan's ceiling for computation_delay_budget"
    assert ceiling.written_by == "planner"
    assert "0.0025 s <= 0.002 s is false, by 0.0005 s" in record.message
    assert f"computation_delay of {MODULE} is declared as 0.0025 s" in record.message
    assert f"computation_delay_budget of {BUDGET} is declared as 0.002 s" in record.message
    # The ceiling's node and writer are read from the record, and the module's figure is what is
    # repaired, named first.
    assert f"The ceiling is held on {BUDGET} and was written by planner;" in record.message
    assert f"{MODULE}, which declares the figure, repairs it" in record.message
    assert record.quantities[0].node_id == MODULE
    assert record.quantities[0].name == "computation_delay"
    # The other rules are judged as before.
    assert counts(run)["update_fits_period"] == 1
    assert of_rule(run, "update_fits_period") == []


def test_the_delay_is_compared_exactly_with_no_allowance(tmp_path: Path) -> None:
    at = ran(view_of(tmp_path / "at", payloads(with_values(computation_delay=(0.002, "s")))))
    assert of_rule(at, "delay_within_budget") == []
    assert counts(at)["delay_within_budget"] == 1
    over = with_values(computation_delay=(0.0020000000001, "s"))
    past = ran(view_of(tmp_path / "past", payloads(over)))
    assert one(of_rule(past, "delay_within_budget")).outcome == "fail"


def test_a_delay_in_another_time_unit_is_compared_as_the_same_time(tmp_path: Path) -> None:
    fits = ran(view_of(tmp_path / "a", payloads(with_values(computation_delay=(1.44725, "ms")))))
    assert of_rule(fits, "delay_within_budget") == []
    late = ran(view_of(tmp_path / "b", payloads(with_values(computation_delay=(2.5, "ms")))))
    record = one(of_rule(late, "delay_within_budget"))
    assert isinstance(record.details, TimingDetails)
    assert record.details.inputs[0].declared.unit == "ms"
    assert (record.details.inputs[0].canonical.value, record.details.left.unit) == (0.0025, "s")


def test_an_update_longer_than_its_period_fails(tmp_path: Path) -> None:
    declared = with_values(update_execution_time=(0.011, "s"), update_rate=(100, "Hz"))
    run = ran(view_of(tmp_path / "g", payloads(declared)))
    record = one(of_rule(run, "update_fits_period"))
    assert record.outcome == "fail"
    details = record.details
    assert isinstance(details, TimingDetails)
    assert details.expression == f"update_execution_time({MODULE}) * update_rate({MODULE}) <= 1"
    assert (details.left.value, details.right.value) == (1.1, 1)
    assert details.excess.value == 0.1
    assert [i.name for i in details.inputs] == ["update_execution_time", "update_rate"]
    assert "Liu and J. W. Layland" in details.source


def test_an_update_that_exactly_fills_its_period_passes_and_one_past_it_fails(
    tmp_path: Path,
) -> None:
    full = with_values(update_execution_time=(0.01, "s"), update_rate=(100, "Hz"))
    assert of_rule(ran(view_of(tmp_path / "a", payloads(full))), "update_fits_period") == []
    past = with_values(update_execution_time=(0.0100000001, "s"), update_rate=(100, "Hz"))
    run = ran(view_of(tmp_path / "b", payloads(past)))
    assert one(of_rule(run, "update_fits_period")).outcome == "fail"


def test_a_declared_utilisation_below_the_update_s_own_share_fails(tmp_path: Path) -> None:
    # The run's update alone takes 0.22745... of the processor; a total of 0.2 undercounts it.
    run = ran(view_of(tmp_path / "g", payloads(with_values(cpu_utilisation=(0.2, "1")))))
    record = one(of_rule(run, "utilisation_covers_update"))
    assert record.outcome == "fail"
    details = record.details
    assert isinstance(details, TimingDetails)
    assert details.expression == (
        f"update_execution_time({MODULE}) * update_rate({MODULE}) <= cpu_utilisation({MODULE})"
    )
    assert details.right.value == 0.2
    assert details.left.value == float(Fraction("0.0022745625") * Fraction("100.0000129"))
    assert [i.name for i in details.inputs] == [
        "update_execution_time",
        "update_rate",
        "cpu_utilisation",
    ]


def test_a_utilisation_past_the_plan_s_limit_fails_and_one_at_it_passes(tmp_path: Path) -> None:
    at = {**PLANNED, "cpu_utilisation_limit": (0.244, "1")}
    assert (
        of_rule(ran(view_of(tmp_path / "a", payloads(planned=at))), "utilisation_within_limit")
        == []
    )
    under = {**PLANNED, "cpu_utilisation_limit": (0.2439, "1")}
    run = ran(view_of(tmp_path / "b", payloads(planned=under)))
    record = one(of_rule(run, "utilisation_within_limit"))
    assert record.outcome == "fail"
    details = record.details
    assert isinstance(details, TimingDetails)
    assert details.expression == f"cpu_utilisation({MODULE}) <= cpu_utilisation_limit({BUDGET})"
    assert (details.left.value, details.right.value) == (0.244, 0.2439)
    assert details.inputs[1].written_by == "planner"


def test_a_ceiling_on_the_module_s_own_node_is_judged_beside_the_plan_s(tmp_path: Path) -> None:
    declared = with_values(computation_delay=(0.0018, "s"), computation_delay_budget=(0.0015, "s"))
    run = ran(view_of(tmp_path / "g", payloads(declared)))
    assert counts(run)["delay_within_budget"] == 2
    record = one(of_rule(run, "delay_within_budget"))
    assert isinstance(record.details, TimingDetails)
    assert record.details.expression == (
        f"computation_delay({MODULE}) <= computation_delay_budget({MODULE})"
    )
    assert record.details.evaluated == 2
    # A ceiling the module wrote on its own node is said to be that, never called the plan's.
    assert "The ceiling is held on the figure's own node and was written by firmware;" in (
        record.message
    )
    assert "plan" not in record.message


# The rate-monotonic bound, in exact form.


def bound_run(root: Path, utilisation: float, tasks: float | int) -> CheckRun:
    declared = {
        "cpu_utilisation": (utilisation, "1"),
        "periodic_task_count": (tasks, "1"),
    }
    return ran(view_of(root, payloads(declared, planned={})))


def test_two_tasks_just_under_the_bound_pass(tmp_path: Path) -> None:
    # The bound for two tasks is 2 (sqrt 2 - 1) = 0.82842...
    run = bound_run(tmp_path / "g", 0.828, 2)
    assert counts(run)["rate_monotonic_bound"] == 1
    assert of_rule(run, "rate_monotonic_bound") == []


def test_two_tasks_above_the_bound_and_at_most_one_are_unchecked_never_failed(
    tmp_path: Path,
) -> None:
    for k, utilisation in enumerate([0.83, 0.829, 0.999, 1]):
        run = bound_run(tmp_path / str(k), utilisation, 2)
        record = one(of_rule(run, "rate_monotonic_bound"))
        assert record.outcome == "unchecked", utilisation
        assert "sufficient, not necessary" in record.message
        assert "for 2 task(s)" in record.message
        assert counts(run)["rate_monotonic_bound"] == 0
        assert isinstance(record.details, UncheckedDetails)
        assert record.details.quantities == ("cpu_utilisation", "periodic_task_count")


def test_a_utilisation_above_one_fails_whatever_the_count(tmp_path: Path) -> None:
    for k, tasks in enumerate([1, 2, 40]):
        run = bound_run(tmp_path / str(k), 1.01, tasks)
        record = one(of_rule(run, "rate_monotonic_bound"))
        assert record.outcome == "fail", tasks
        details = record.details
        assert isinstance(details, TimingDetails)
        assert details.expression == f"cpu_utilisation({MODULE}) <= 1"
        assert (details.left.value, details.right.value) == (1.01, 1)
        assert details.excess.value == pytest.approx(0.01)
        assert [i.name for i in details.inputs] == ["cpu_utilisation", "periodic_task_count"]


def test_one_task_is_bounded_at_exactly_one(tmp_path: Path) -> None:
    # (1 + U/1)**1 <= 2 is U <= 1: a single task's bound and the processor's limit coincide.
    run = bound_run(tmp_path / "at", 1, 1)
    assert of_rule(run, "rate_monotonic_bound") == []
    assert counts(run)["rate_monotonic_bound"] == 1


def test_the_bound_is_taken_exactly_at_three_tasks(tmp_path: Path) -> None:
    # 3 (2**(1/3) - 1) = 0.77976314968...
    under = bound_run(tmp_path / "a", 0.7797631496, 3)
    assert of_rule(under, "rate_monotonic_bound") == []
    over = bound_run(tmp_path / "b", 0.7797631497, 3)
    assert one(of_rule(over, "rate_monotonic_bound")).outcome == "unchecked"


@pytest.mark.parametrize(
    ("tasks", "said"),
    [
        (0, "not a whole number of at least 1"),
        (2.5, "not a whole number of at least 1"),
        (257, "above the 256 tasks"),
        (10**9, "above the 256 tasks"),
    ],
)
def test_a_task_count_the_bound_cannot_take_is_unchecked(
    tmp_path: Path, tasks: float | int, said: str
) -> None:
    run = bound_run(tmp_path / "g", 0.3, tasks)
    record = one(of_rule(run, "rate_monotonic_bound"))
    assert record.outcome == "unchecked"
    assert said in record.message
    assert counts(run)["rate_monotonic_bound"] == 0


def test_the_largest_count_the_bound_takes_is_judged(tmp_path: Path) -> None:
    assert check_timing.MAX_TASKS == 256
    run = bound_run(tmp_path / "g", 0.69, 256)
    assert of_rule(run, "rate_monotonic_bound") == []
    assert counts(run)["rate_monotonic_bound"] == 1


# What cannot be judged is said, never passed.


@pytest.mark.parametrize(
    ("left_out", "rule", "names"),
    [
        ("update_rate", "update_fits_period", ("update_execution_time", "update_rate")),
        (
            "update_rate",
            "utilisation_covers_update",
            ("update_execution_time", "cpu_utilisation", "update_rate"),
        ),
        (
            "update_execution_time",
            "utilisation_covers_update",
            ("update_rate", "cpu_utilisation", "update_execution_time"),
        ),
    ],
)
def test_a_rule_missing_an_input_on_its_node_is_unchecked(
    tmp_path: Path, left_out: str, rule: str, names: tuple[str, ...]
) -> None:
    run = ran(view_of(tmp_path / "g", payloads(with_values(**{left_out: None}))))
    record = one(of_rule(run, rule))
    assert record.outcome == "unchecked"
    assert f"it declares no {left_out}" in record.message
    assert f"the timing rule {rule} cannot be judged at {MODULE}" in record.message
    assert counts(run)[rule] == 0
    assert isinstance(record.details, UncheckedDetails)
    assert record.details.quantities == names


def test_a_task_count_with_no_utilisation_beside_it_is_unchecked(tmp_path: Path) -> None:
    declared: dict[str, tuple[float | int, str]] = {"periodic_task_count": (3, "1")}
    run = ran(view_of(tmp_path / "g", payloads(declared, planned={})))
    record = one(of_rule(run, "rate_monotonic_bound"))
    assert record.outcome == "unchecked"
    assert "it declares no cpu_utilisation" in record.message
    assert counts(run) == {"rate_monotonic_bound": 0}
    assert run.evaluated == 0


def test_a_budget_nothing_is_held_to_is_unchecked(tmp_path: Path) -> None:
    run = ran(view_of(tmp_path / "g", payloads(with_values(computation_delay=None))))
    record = one(of_rule(run, "delay_within_budget"))
    assert record.outcome == "unchecked"
    assert record.node == BUDGET
    assert "nothing is held to the ceiling yet" in record.message
    assert counts(run)["delay_within_budget"] == 0


def test_a_delay_no_budget_bounds_is_unchecked(tmp_path: Path) -> None:
    run = ran(view_of(tmp_path / "g", payloads(planned={})))
    record = one(of_rule(run, "delay_within_budget"))
    assert record.outcome == "unchecked"
    assert record.node == MODULE
    assert "no computation_delay_budget is declared" in record.message


@pytest.mark.parametrize(
    ("name", "value", "rule"),
    [
        ("update_rate", (628.3, "rad/s"), "update_fits_period"),
        ("update_execution_time", (2.27, "m"), "update_fits_period"),
        ("cpu_utilisation", (0.244, "s"), "utilisation_covers_update"),
        ("cpu_utilisation", (-0.1, "1"), "utilisation_covers_update"),
        ("computation_delay", (1.4, "Hz"), "delay_within_budget"),
    ],
)
def test_an_input_the_unit_check_refuses_is_unchecked_here_and_never_judged(
    tmp_path: Path, name: str, value: tuple[float | int, str], rule: str
) -> None:
    run = ran(view_of(tmp_path / "g", payloads(with_values(**{name: value}))))
    record = one(of_rule(run, rule))
    assert record.outcome == "unchecked"
    assert f"{name} is in a unit or of a sign the unit check refuses" in record.message
    assert isinstance(record.details, UncheckedDetails)
    assert record.details.quantities == (name,)
    assert counts(run)[rule] == 0


@pytest.mark.parametrize(
    ("name", "rule"),
    [
        ("update_execution_time", "update_fits_period"),
        ("update_execution_time", "utilisation_covers_update"),
        ("computation_delay", "delay_within_budget"),
    ],
)
def test_a_negative_time_is_unchecked_and_never_passed_as_under_its_limit(
    tmp_path: Path, name: str, rule: str
) -> None:
    # The catalogue reads these names as times, which it holds to no sign; a negative one is
    # below every limit, and passing it would be a pass of a figure that cannot be.
    run = ran(view_of(tmp_path / "g", payloads(with_values(**{name: (-0.002, "s")}))))
    record = one(of_rule(run, rule))
    assert record.outcome == "unchecked"
    assert f"{name} is negative" in record.message
    assert counts(run)[rule] == 0


@pytest.mark.parametrize("rule", ["update_fits_period", "utilisation_covers_update"])
@pytest.mark.parametrize("rate", [(0, "Hz"), (0.0, "kHz")])
def test_an_update_rate_of_zero_is_unchecked_and_never_passed_as_fitting(
    tmp_path: Path, rule: str, rate: tuple[float | int, str]
) -> None:
    # A rate of zero makes the update's share zero, which would pass both rules on a loop that
    # never runs: the update has no period, so there is nothing to fit.
    run = ran(view_of(tmp_path / "g", payloads(with_values(update_rate=rate))))
    record = one(of_rule(run, rule))
    assert record.outcome == "unchecked"
    assert "update_rate is 0, so the update has no period" in record.message
    assert isinstance(record.details, UncheckedDetails)
    assert record.details.quantities == ("update_rate",)
    assert counts(run)[rule] == 0


def test_a_negative_budget_is_unchecked(tmp_path: Path) -> None:
    planned = {"computation_delay_budget": (-0.002, "s")}
    run = ran(view_of(tmp_path / "g", payloads(planned=planned)))
    record = one(of_rule(run, "delay_within_budget"))
    assert record.outcome == "unchecked"
    assert "computation_delay_budget is negative" in record.message


def test_the_names_the_run_itself_wrote_are_not_the_catalogue_s_and_the_check_says_its_reach(
    tmp_path: Path,
) -> None:
    # The run's module wrote each figure with a word after it that says which value it is. Such
    # a name joins no relation, so only the plan's budget forms an instance, with nothing held
    # to it: on the run's own names the check judges nothing, and its records say exactly that.
    wrote = {
        "update_duration_max": (0.0022745625, "s"),
        "update_rate": (100.0000129, "Hz"),
        "cpu_utilisation_bound": (0.244, "1"),
        "computation_delay_measured": (0.00144725, "s"),
    }
    run = ran(view_of(tmp_path / "g", payloads(wrote)))
    assert counts(run) == {"delay_within_budget": 0}
    assert run.evaluated == 0
    record = one(list(run.observations))
    assert record.outcome == "unchecked"
    assert record.node == BUDGET
    assert "no computation_delay is declared" in record.message


def test_a_graph_with_no_timing_figure_forms_nothing(tmp_path: Path) -> None:
    plain = [node("electrical.motor", quantities={"stall_current": (1.6, "A")})]
    run = ran(view_of(tmp_path / "g", plain))
    assert (run.evaluated, run.observations, run.rule_evaluated) == (0, (), ())


# Where it is judged.


def test_at_module_scope_the_attempt_s_firmware_node_is_judged_with_no_module_node_in_the_graph(
    tmp_path: Path,
) -> None:
    # The module wrote its own node; the interface node was there before. No node is of kind
    # module, and the ceiling stands on an interface node: both are judged.
    late = payloads(with_values(computation_delay=(0.0025, "s")))
    view = view_of(tmp_path / "g", late, attempt_from=1)
    assert view.own() == (MODULE,)
    assert view.modules_touched() == ()
    run = ran(view, "module")
    assert counts(run)["delay_within_budget"] == 1
    assert one(of_rule(run, "delay_within_budget")).outcome == "fail"
    assert counts(run)["update_fits_period"] == 1


def test_at_module_scope_an_attempt_that_touched_neither_node_is_not_handed_them(
    tmp_path: Path,
) -> None:
    other = node("electrical.motor", quantities={"stall_current": (1.6, "A")})
    late = payloads(with_values(computation_delay=(0.0025, "s")))
    view = view_of(tmp_path / "g", [*late, other], attempt_from=2)
    assert view.own() == ("electrical.motor",)
    module = ran(view, "module")
    assert (module.evaluated, module.observations, module.rule_evaluated) == (0, (), ())
    assert one(of_rule(ran(view, "system"), "delay_within_budget")).outcome == "fail"


def test_at_module_scope_an_attempt_that_rewrote_only_the_ceiling_is_held_to_the_module_s_delay(
    tmp_path: Path,
) -> None:
    # An interface node is written once, so the ceiling here stands on a component the module's
    # edge names; the attempt tightens it and writes nothing else.
    budget, module = payloads()
    budget["kind"] = "component"
    tighter = {**budget, "quantities": dict(budget["quantities"])}
    tighter["quantities"]["computation_delay_budget"] = {
        **budget["quantities"]["computation_delay_budget"],
        "value": 0.001,
        "written_by": "firmware",
    }
    view = view_of(tmp_path / "g", [budget, module, tighter], attempt_from=2)
    assert view.own() == (BUDGET,)
    run = ran(view, "module")
    assert one(of_rule(run, "delay_within_budget")).outcome == "fail"


def test_at_module_scope_a_rewrite_of_only_the_node_the_module_s_edge_names_judges_its_update(
    tmp_path: Path,
) -> None:
    # The attempt writes only the node the module's edge names, which holds no ceiling. The
    # module's update rule reads its own node alone, so it reads no node the attempt affected;
    # it is judged because its anchor's edge names one.
    budget, module = payloads(with_values(update_execution_time=(0.011, "s")), planned={})
    budget["kind"] = "component"
    rewritten = {**budget, "updated": "2026-09-27T12:00:00Z"}
    view = view_of(tmp_path / "g", [budget, module, rewritten], attempt_from=2)
    assert view.own() == (BUDGET,)
    assert MODULE not in view.affected()
    run = ran(view, "module")
    assert counts(run)["update_fits_period"] == 1
    assert one(of_rule(run, "update_fits_period")).outcome == "fail"


def test_the_same_graph_gives_the_same_records_every_time(tmp_path: Path) -> None:
    declared = with_values(
        computation_delay=(0.0025, "s"),
        update_execution_time=(0.011, "s"),
        periodic_task_count=(2.5, "1"),
    )
    view = view_of(tmp_path / "g", payloads(declared))
    first = ran(view).model_dump_json()
    assert all(ran(view).model_dump_json() == first for _ in range(3))
