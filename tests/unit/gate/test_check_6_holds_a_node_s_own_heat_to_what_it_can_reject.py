"""Check 6: the heat a node declares of itself is held to the heat it says it can reject.

The heat budget summed the members' heat alone, so a module that dissipates 50 W and can reject
5 W passed as an evaluated margin of 5 W. Its own heat is now a comparison of its own, never added
to the members': it may be their total. A capacity nothing states a heat beside is unchecked.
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
from physgate.gate.result import CheckRun
from physgate.gate.runner import PhysicsGate
from physgate.orchestrator.protocols import ThermalDetails, UncheckedDetails

DRIVE = "electrical.drive"
Quantity = tuple[float | int, str]


def module(**quantities: Quantity) -> dict[str, Any]:
    return node(DRIVE, kind="module", quantities=quantities)


def member(name: str, **quantities: Quantity) -> dict[str, Any]:
    return node(f"electrical.{name}", quantities=quantities, constrains=[DRIVE])


def check(tmp_path: Path, *payloads: dict[str, Any]) -> CheckRun:
    graph(tmp_path / "g", *payloads)
    view = GraphView.read(tmp_path / "g", base_revision=0)
    return check_thermal.run(CheckContext(view=view, scope="system", bounds=load_bounds()))


def margins(ran: CheckRun) -> list[tuple[str, str | None, float | int]]:
    found: list[tuple[str, str | None, float | int]] = []
    for one in ran.observations:
        assert isinstance(one.details, ThermalDetails), one.message
        assert one.details.margin.unit == "W"
        found.append((one.outcome, one.node, one.details.margin.value))
    return found


HOT: dict[str, Quantity] = {
    "heat_dissipation": (50, "W"),
    "heat_rejection_capacity": (5, "W"),
}


@pytest.mark.parametrize(
    "others", [[], [member("chip", heat_dissipation=(1, "W"))]], ids=["alone", "with a member"]
)
def test_a_module_that_makes_more_heat_than_it_can_reject_fails(
    tmp_path: Path, others: list[dict[str, Any]]
) -> None:
    ran = check(tmp_path, module(**HOT), *others)
    assert margins(ran) == [("fail", DRIVE, -45)]
    assert ran.observations[0].message == (
        "electrical.drive has a thermal margin of -45 W: heat_dissipation(electrical.drive) <= "
        "heat_rejection_capacity(electrical.drive) does not hold, so it runs past its limit"
    )
    assert ran.evaluated == 1 + len(others)


def test_a_component_that_holds_both_figures_is_held_to_them(tmp_path: Path) -> None:
    ran = check(tmp_path, node("electrical.sink", quantities=HOT))
    assert margins(ran) == [("fail", "electrical.sink", -45)]


def test_the_whole_gate_refuses_it_at_system_scope(tmp_path: Path) -> None:
    graph(tmp_path / "g", module(**HOT))
    result = PhysicsGate().run(GraphView.read(tmp_path / "g", 0), ["system"], "on")
    assert result.verdict == "fail" and result.failing_check == "thermal"


def test_own_heat_is_never_added_to_the_members_whose_total_it_may_be(tmp_path: Path) -> None:
    total = module(heat_dissipation=(5, "W"), heat_rejection_capacity=(5, "W"))
    parts = [member(n, heat_dissipation=(2.5, "W")) for n in ("left", "right")]
    ran = check(tmp_path, total, *parts)
    assert ran.observations == () and ran.evaluated == 2


def test_the_members_are_still_held_to_the_capacity_where_the_module_states_less(
    tmp_path: Path,
) -> None:
    said = module(heat_dissipation=(1, "W"), heat_rejection_capacity=(5, "W"))
    ran = check(tmp_path, said, member("driver", heat_dissipation=(6, "W")))
    assert margins(ran) == [("fail", DRIVE, -1)]


def test_a_member_with_no_stated_heat_is_named_beside_own_heat_that_fits(tmp_path: Path) -> None:
    said = module(heat_dissipation=(1, "W"), heat_rejection_capacity=(5, "W"))
    ran = check(tmp_path, said, member("motor", power_draw=(50, "W")))
    assert [o.outcome for o in ran.observations] == ["unchecked"]
    record = ran.observations[0]
    assert record.message.endswith("declare no heat_dissipation: electrical.motor (power_draw)")


def test_a_capacity_nothing_states_a_heat_beside_is_unchecked_and_not_counted(
    tmp_path: Path,
) -> None:
    ran = check(
        tmp_path, module(heat_rejection_capacity=(5, "W")), member("bracket", mass=(1, "kg"))
    )
    (record,) = ran.observations
    assert (record.outcome, record.node, record.value) == ("unchecked", DRIVE, None)
    assert record.message == (
        "the thermal margin of electrical.drive cannot be computed: neither it nor a member of it "
        "declares heat_dissipation"
    )
    assert record.details == UncheckedDetails(quantities=("heat_dissipation",))
    assert ran.evaluated == 0
