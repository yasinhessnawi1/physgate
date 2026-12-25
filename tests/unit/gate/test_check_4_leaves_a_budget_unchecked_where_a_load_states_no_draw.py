"""Check 4: a load that names a supply and states no power draw is named, never left out unsaid.

The budget sums ``power_draw``. A heater that states 10 A and no ``power_draw`` was in no sum, so
a 10 W battery passed with a 120 W heater on it and no record said so. Such a budget is unchecked
and names the load. The draws that are declared are still held to the supply.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from gate_fixtures import graph, node

from physgate.gate import check_power, check_units
from physgate.gate.bounds_table import load_bounds
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.result import CheckRun, Observation
from physgate.gate.runner import PhysicsGate
from physgate.orchestrator.protocols import Scope, UncheckedDetails

BATTERY = "electrical.battery"


def battery(**more: tuple[float | int, str]) -> dict[str, Any]:
    """A battery that supplies 10 W, within its rating."""
    return node(
        BATTERY,
        quantities={
            "energy_capacity": (50, "W*h"),
            "max_discharge_power": (10, "W"),
            "power_supply": (10, "W"),
            **more,
        },
    )


def on(
    supply: str, name: str, quantities: Mapping[str, tuple[float | int, str]], *more: str
) -> dict[str, Any]:
    """A node that draws from ``supply``."""
    return node(f"electrical.{name}", quantities=quantities, constrains=[supply, *more])


def heater(supply: str = BATTERY) -> dict[str, Any]:
    """120 W at 12 V, stated as a current alone."""
    return on(supply, "heater", {"current_draw": (10, "A"), "supply_voltage": (12, "V")})


def context(tmp_path: Path, scope: Scope, *payloads: dict[str, Any]) -> CheckContext:
    graph(tmp_path / "g", *payloads)
    view = GraphView.read(tmp_path / "g", base_revision=0)
    return CheckContext(view=view, scope=scope, bounds=load_bounds())


def check(tmp_path: Path, scope: Scope, *payloads: dict[str, Any]) -> CheckRun:
    return check_power.run(context(tmp_path, scope, *payloads))


def only(ran: CheckRun) -> Observation:
    """The one record a case expects."""
    assert len(ran.observations) == 1, [o.message for o in ran.observations]
    return ran.observations[0]


def about(ran: CheckRun, node_id: str) -> Observation:
    """The one record a case expects on ``node_id``."""
    records = [o for o in ran.observations if o.node == node_id]
    assert len(records) == 1, [o.message for o in ran.observations]
    return records[0]


def test_a_heater_that_states_a_current_and_no_draw_is_named_by_its_supply_s_budget(
    tmp_path: Path,
) -> None:
    part = on(BATTERY, "part", {"power_draw": (0.1, "W")})
    ran = check(tmp_path, "system", battery(), part, heater())
    record = about(ran, BATTERY)
    assert record.outcome == "unchecked"
    assert record.message == (
        "the power budget of electrical.battery cannot be closed: the draws declared on it come "
        "to 0.1 W of its 10 W, and these loads on it declare no power_draw: electrical.heater "
        "(current_draw)"
    )
    assert record.details == UncheckedDetails(quantities=("power_draw",))
    # The rating and the discharge rate were judged; the budget was not, so it is not counted.
    assert len(ran.observations) == 1 and ran.evaluated == 2


@pytest.mark.parametrize(
    ("name", "unit"),
    [
        ("current_draw", "A"),
        ("input_power", "W"),
        ("stall_current", "A"),
        ("peak_stall_current", "A"),
        # A motor written from its data sheet alone states only these two.
        ("rated_stall_current", "A"),
        ("no_load_current", "A"),
    ],
)
def test_every_way_to_state_an_electrical_load_without_its_draw_is_seen(
    tmp_path: Path, name: str, unit: str
) -> None:
    ran = check(tmp_path, "system", battery(), on(BATTERY, "motor", {name: (1, unit)}))
    record = about(ran, BATTERY)
    assert record.outcome == "unchecked"
    assert f"declare no power_draw: electrical.motor ({name})" in record.message


@pytest.mark.parametrize(
    ("name", "unit"),
    [
        ("power_draw_max", "W"),
        ("current_draw_max", "A"),
        ("stall_current_max", "A"),
        ("rated_no_load_current", "A"),
        ("rated_motor_current", "A"),
        ("peak_motor_current", "A"),
    ],
)
def test_a_load_stated_under_a_name_the_catalogue_reads_as_one_is_seen(
    tmp_path: Path, name: str, unit: str
) -> None:
    # The catalogue reads these as a draw, a stall or a no-load current by their words. The sum
    # takes in ``power_draw`` alone, so a 120 W heater written so was in no sum either.
    ran = check(tmp_path, "system", battery(), on(BATTERY, "heater", {name: (120, unit)}))
    record = about(ran, BATTERY)
    assert record.outcome == "unchecked"
    assert f"declare no power_draw: electrical.heater ({name})" in record.message


def test_each_load_that_states_no_draw_is_named_once(tmp_path: Path) -> None:
    motor = on(
        BATTERY,
        "motor",
        {
            "stall_current": (2, "A"),
            "current_draw_max": (0.5, "A"),
            "current_draw": (0.3, "A"),
            "current_draw_min": (0.1, "A"),
        },
    )
    record = about(check(tmp_path, "system", battery(), heater(), motor), BATTERY)
    assert record.message.endswith(
        "declare no power_draw: electrical.heater (current_draw), electrical.motor (current_draw)"
    )


def test_a_module_s_budget_is_unchecked_at_module_scope_too(tmp_path: Path) -> None:
    drive = node(
        "electrical.drive",
        kind="module",
        quantities={"power_supply": (5, "W"), "power_draw": (5, "W")},
        constrains=[BATTERY],
    )
    ran = check(tmp_path, "module", battery(), drive, heater("electrical.drive"))
    assert about(ran, "electrical.drive").outcome == "unchecked"


def test_a_load_that_states_its_draw_beside_its_current_is_summed(tmp_path: Path) -> None:
    motor = on(BATTERY, "motor", {"power_draw": (9, "W"), "current_draw": (0.8, "A")})
    ran = check(tmp_path, "system", battery(), motor)
    # The budget, the rating and the discharge rate.
    assert ran.observations == () and ran.evaluated == 3


def test_a_part_that_states_no_electrical_load_leaves_the_budget_judged(tmp_path: Path) -> None:
    ratings = {"current_limit": (5, "A"), "current_limit_max": (6, "A")}
    clip = on(BATTERY, "clip", {"mass": (0.01, "kg"), **ratings})
    ran = check(tmp_path, "system", battery(), clip)
    assert ran.observations == () and ran.evaluated == 3


def test_declared_draws_past_the_supply_are_refused_whatever_else_is_not_stated(
    tmp_path: Path,
) -> None:
    motor = on(BATTERY, "motor", {"power_draw": (12, "W")})
    record = about(check(tmp_path, "system", battery(), motor, heater()), BATTERY)
    assert record.outcome == "fail"
    assert record.value is not None and (record.value.value, record.value.unit) == (2, "W")
    assert record.message == (
        "power drawn by the consumers on electrical.battery (12 W) exceeds its supply (10 W) by "
        "2 W; it cannot run as designed. Consumers: electrical.motor"
    )


#: What an interface fixes of the supply it stands for, its own current among it.
FIXED: dict[str, tuple[float | int, str]] = {
    "energy_capacity": (50, "W*h"),
    "max_discharge_power": (10, "W"),
    "power_supply": (10, "W"),
    "current_draw": (0.8, "A"),
}
SUPPLY = node("iface.power", kind="interface", quantities=FIXED)


@pytest.mark.parametrize(
    "written",
    [
        FIXED,
        # The same figures in other units, and one of them rounded.
        {
            "energy_capacity": (0.05, "kW*h"),
            "max_discharge_power": (10000, "mW"),
            "power_supply": (0.01, "kW"),
            "current_draw": (798, "mA"),
        },
    ],
)
def test_a_node_that_only_repeats_an_interface_s_own_current_is_no_load_on_it(
    tmp_path: Path, written: dict[str, tuple[float | int, str]]
) -> None:
    # A node joined to an interface holds every quantity the interface holds. The current here is
    # the interface's own, written again, and not one more load on what the interface supplies.
    joined = on("iface.power", "power_input", written)
    ran = check(tmp_path / "joined", "system", SUPPLY, joined)
    assert [o for o in ran.observations if o.node == "iface.power"] == []
    # A load the interface says nothing of is one, on a node of its own or on that one.
    motor = on("iface.power", "motor", {"stall_current": (2, "A")})
    ran = check(tmp_path / "load", "system", SUPPLY, joined, motor)
    assert about(ran, "iface.power").message.endswith(
        "declare no power_draw: electrical.motor (stall_current)"
    )
    both = on("iface.power", "power_input", {**written, "stall_current": (2, "A")})
    ran = check(tmp_path / "both", "system", SUPPLY, both)
    assert about(ran, "iface.power").message.endswith(
        "declare no power_draw: electrical.power_input (stall_current)"
    )


@pytest.mark.parametrize(
    "stated",
    [
        # Another current than the interface's.
        {"current_draw": (10, "A")},
        # The interface's current, and none of its other quantities.
        {"current_draw": (0.8, "A")},
        # Every quantity of the interface, and one of them at another value.
        {**FIXED, "max_discharge_power": (30, "W")},
        # The same, in a unit that cannot be compared.
        {**FIXED, "max_discharge_power": (10, "A")},
    ],
)
def test_a_current_the_interface_states_too_hides_no_load_that_is_not_its_copy(
    tmp_path: Path, stated: dict[str, tuple[float | int, str]]
) -> None:
    ran = check(tmp_path, "system", SUPPLY, on("iface.power", "heater", stated))
    record = about(ran, "iface.power")
    assert record.outcome == "unchecked"
    assert record.message.endswith("declare no power_draw: electrical.heater (current_draw)")


@pytest.mark.parametrize(
    ("name", "fixed_in", "other"),
    [
        # A spelling the unit check refuses on both nodes.
        ("supply_voltage", "volts DC", "V"),
        # Two units that arithmetic alone takes for one: a turn is 2 pi radians.
        ("switching_frequency", "Hz", "rad/s"),
    ],
)
def test_a_figure_is_the_interface_s_where_both_are_written_alike_and_not_in_another_kind_of_unit(
    tmp_path: Path, name: str, fixed_in: str, other: str
) -> None:
    fixed = {**FIXED, name: (12, fixed_in)}
    supply = node("iface.power", kind="interface", quantities=fixed)
    ran = check(tmp_path / "alike", "system", supply, on("iface.power", "power_input", fixed))
    assert [o for o in ran.observations if o.node == "iface.power"] == []
    apart = on("iface.power", "power_input", {**fixed, name: (12, other)})
    ran = check(tmp_path / "apart", "system", supply, apart)
    assert about(ran, "iface.power").message.endswith(
        "declare no power_draw: electrical.power_input (current_draw)"
    )


def test_a_rail_that_states_its_own_draw_and_current_still_names_the_heater_on_it(
    tmp_path: Path,
) -> None:
    rail = node(
        "iface.rail",
        kind="interface",
        quantities={"power_supply": (10, "W"), "power_draw": (10, "W"), "current_draw": (1, "A")},
        constrains=[BATTERY],
    )
    part = on("iface.rail", "part", {"power_draw": (0.1, "W")})
    ran = check(tmp_path, "system", battery(), rail, part, heater("iface.rail"))
    record = only(ran)
    assert record.outcome == "unchecked" and record.node == "iface.rail"
    assert "come to 0.1 W of its 10 W" in record.message
    assert record.message.endswith("declare no power_draw: electrical.heater (current_draw)")


def test_a_current_the_battery_states_itself_hides_no_load_s(tmp_path: Path) -> None:
    first = battery(current_draw=(1, "A"))
    ran = check(tmp_path / "heater", "system", first, heater())
    assert about(ran, BATTERY).message.endswith(
        "declare no power_draw: electrical.heater (current_draw)"
    )
    # Nor that of a second battery that states all the same: only an interface is written again.
    second = {**first, "id": "electrical.second", "constrains": [BATTERY]}
    ran = check(tmp_path / "second", "system", first, second)
    assert about(ran, BATTERY).message.endswith(
        "declare no power_draw: electrical.second (current_draw)"
    )


def test_the_unit_check_says_and_counts_what_it_did(tmp_path: Path) -> None:
    # What a load states instead of its draw is no term of the budget: amperes are not added to
    # watts, and the unit check evaluates the relations it evaluated before.
    part = on(BATTERY, "part", {"power_draw": (0.1, "W")})
    before = check_units.run(context(tmp_path / "before", "system", battery(), part))
    after = check_units.run(context(tmp_path / "after", "system", battery(), part, heater()))
    assert before.observations == after.observations == ()
    # The heater's own two quantities, and no relation.
    assert after.evaluated == before.evaluated + 2


def test_an_unstated_draw_never_blocks(tmp_path: Path) -> None:
    graph(tmp_path / "g", battery(), heater())
    result = PhysicsGate().run(GraphView.read(tmp_path / "g", 0), ["system"], "on")
    assert result.verdict == "pass"
    power = [c for c in result.checks if c.name == "power"]
    assert [(c.outcome, c.node) for c in power] == [("pass", None), ("unchecked", BATTERY)]
