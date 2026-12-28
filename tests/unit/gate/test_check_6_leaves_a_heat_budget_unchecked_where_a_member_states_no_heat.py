"""Check 6: a member that takes in power and states no heat is named, never left out unsaid.

The heat budget sums ``heat_dissipation``. A module that can reject 5 W passed with a 50 W motor
in it, because the motor stated no heat and so was in no sum. Such a budget is unchecked and
names the member. The heat that is declared is still held to what the module can reject.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from gate_fixtures import graph, node

from physgate.gate import check_thermal
from physgate.gate.bounds_table import load_bounds
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.result import CheckRun, Observation
from physgate.gate.runner import PhysicsGate
from physgate.orchestrator.protocols import Scope, UncheckedDetails

DRIVE = "electrical.drive"
MODULE = node(DRIVE, kind="module", quantities={"heat_rejection_capacity": (5, "W")})


def member(name: str, **quantities: tuple[float | int, str]) -> dict[str, Any]:
    return node(f"electrical.{name}", quantities=quantities, constrains=[DRIVE])


def check(tmp_path: Path, scope: Scope, *payloads: dict[str, Any]) -> CheckRun:
    graph(tmp_path / "g", *payloads)
    view = GraphView.read(tmp_path / "g", base_revision=0)
    return check_thermal.run(CheckContext(view=view, scope=scope, bounds=load_bounds()))


def only(ran: CheckRun) -> Observation:
    """The one record a case expects."""
    assert len(ran.observations) == 1, [o.message for o in ran.observations]
    return ran.observations[0]


@pytest.mark.parametrize("scope", ["module", "system"])
def test_a_motor_that_states_no_heat_is_named_by_its_module_s_heat_budget(
    tmp_path: Path, scope: Scope
) -> None:
    ran = check(tmp_path, scope, MODULE, member("motor", power_draw=(50, "W")))
    record = only(ran)
    assert record.outcome == "unchecked" and record.node == DRIVE
    assert record.message == (
        "the thermal margin of electrical.drive cannot be computed: it is 5 W without the heat of "
        "members that take in power and declare no heat_dissipation: electrical.motor (power_draw)"
    )
    assert record.details == UncheckedDetails(quantities=("heat_dissipation",))
    assert ran.evaluated == 0


@pytest.mark.parametrize(
    ("name", "unit"),
    [
        ("power_draw", "W"),
        ("input_power", "W"),
        ("current_draw", "A"),
        ("stall_current", "A"),
        ("peak_stall_current", "A"),
        ("rated_stall_current", "A"),
        ("no_load_current", "A"),
        # Names the catalogue reads as one of these, or as a heat the sum does not take in.
        ("power_draw_max", "W"),
        ("stall_current_max", "A"),
        ("heat_dissipation_max", "W"),
    ],
)
def test_every_way_to_state_power_taken_in_without_its_heat_is_seen(
    tmp_path: Path, name: str, unit: str
) -> None:
    record = only(check(tmp_path, "system", MODULE, member("motor", **{name: (1, unit)})))
    assert record.outcome == "unchecked"
    assert record.message.endswith(f"declare no heat_dissipation: electrical.motor ({name})")


def test_every_member_that_states_no_heat_is_named(tmp_path: Path) -> None:
    ran = check(
        tmp_path,
        "system",
        MODULE,
        member("driver", heat_dissipation=(1, "W"), input_power=(10, "W")),
        member("left", power_draw=(9, "W"), stall_current=(2, "A")),
        member("right", stall_current=(2, "A")),
    )
    record = only(ran)
    assert record.message.endswith(
        "it is 4 W without the heat of members that take in power and declare no "
        "heat_dissipation: electrical.left (power_draw), electrical.right (stall_current)"
    )


def test_declared_heat_past_the_capacity_is_refused_whatever_else_is_not_stated(
    tmp_path: Path,
) -> None:
    hot = member("driver", heat_dissipation=(6, "W"))
    ran = check(tmp_path, "system", MODULE, hot, member("motor", power_draw=(50, "W")))
    record = only(ran)
    assert record.outcome == "fail" and ran.evaluated == 1
    assert record.value is not None and (record.value.value, record.value.unit) == (-1, "W")
    assert record.message == (
        "electrical.drive has a thermal margin of -1 W: heat_dissipation(electrical.driver) <= "
        "heat_rejection_capacity(electrical.drive) does not hold, so it runs past its limit"
    )


def test_members_that_state_their_heat_or_take_in_no_power_leave_the_budget_judged(
    tmp_path: Path,
) -> None:
    ran = check(
        tmp_path,
        "system",
        MODULE,
        member("motor", power_draw=(50, "W"), heat_dissipation=(5, "W")),
        member("bracket", mass=(0.1, "kg")),
    )
    assert ran.observations == () and ran.evaluated == 1


def test_an_interface_s_own_draw_hides_no_member_that_does_not_repeat_it(tmp_path: Path) -> None:
    fixed: dict[str, tuple[float | int, str]] = {
        "heat_rejection_capacity": (5, "W"),
        "power_draw": (3, "W"),
    }
    enclosure = node("iface.enclosure", kind="interface", quantities=fixed)
    copy = node("electrical.enclosure", quantities=fixed, constrains=["iface.enclosure"])
    alone = check(tmp_path / "copy", "system", enclosure, copy).observations
    # Neither states any heat, which is said of each; the copy is named as nobody's load.
    assert [(o.node, o.outcome) for o in alone] == [
        ("electrical.enclosure", "unchecked"),
        ("iface.enclosure", "unchecked"),
    ]
    assert not any("power_draw" in o.message for o in alone)
    motor = node(
        "electrical.motor", quantities={"power_draw": (50, "W")}, constrains=["iface.enclosure"]
    )
    beside = check(tmp_path / "motor", "system", enclosure, copy, motor).observations
    (record,) = [o for o in beside if o.node == "iface.enclosure"]
    assert record.outcome == "unchecked"
    assert record.message.endswith("declare no heat_dissipation: electrical.motor (power_draw)")


def test_a_margin_in_a_unit_the_unit_check_refuses_is_not_counted_as_evaluated(
    tmp_path: Path,
) -> None:
    ran = check(tmp_path, "system", MODULE, member("driver", heat_dissipation=(1, "N")))
    record = only(ran)
    assert record.outcome == "unchecked"
    assert "is in a unit the unit check refuses" in record.message
    assert ran.evaluated == 0


def test_an_unstated_heat_never_blocks_and_never_stands_beside_a_pass(tmp_path: Path) -> None:
    graph(tmp_path / "g", MODULE, member("motor", power_draw=(50, "W")))
    result = PhysicsGate().run(GraphView.read(tmp_path / "g", 0), ["system"], "on")
    assert result.verdict == "pass"
    thermal = [c for c in result.checks if c.name == "thermal"]
    assert [(c.outcome, c.node) for c in thermal] == [("unchecked", DRIVE)]
