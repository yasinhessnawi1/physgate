"""Check 6: heat that is declared with no limit beside it is recorded as unchecked.

A component with 50 W and an ambient temperature, and a module whose members dissipate 50 W, drew no
thermal record at all where the limit was left out, so leaving it out hid the gap. The record names
what is missing. It refuses nothing, and heat that a limit does stand beside draws none.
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
from physgate.orchestrator.protocols import Scope, UncheckedDetails

DRIVE = "electrical.drive"
HEAT: tuple[float | int, str] = (50, "W")
AMBIENT: tuple[float | int, str] = (40, "degC")


def drive(**quantities: tuple[float | int, str]) -> dict[str, Any]:
    return node(DRIVE, kind="module", quantities=quantities)


def chip(**quantities: tuple[float | int, str]) -> dict[str, Any]:
    return node("electrical.chip", quantities=quantities, constrains=[DRIVE])


def check(tmp_path: Path, scope: Scope, *payloads: dict[str, Any]) -> CheckRun:
    graph(tmp_path / "g", *payloads)
    view = GraphView.read(tmp_path / "g", base_revision=0)
    return check_thermal.run(CheckContext(view=view, scope=scope, bounds=load_bounds()))


def said(ran: CheckRun) -> list[tuple[str, str | None, str]]:
    return [(o.outcome, o.node, o.message) for o in ran.observations]


@pytest.mark.parametrize("scope", ["module", "system"])
def test_members_heat_in_a_module_that_states_no_capacity_is_unchecked(
    tmp_path: Path, scope: Scope
) -> None:
    ran = check(tmp_path, scope, drive(), chip(heat_dissipation=HEAT))
    assert said(ran) == [
        (
            "unchecked",
            DRIVE,
            "the thermal margin of electrical.drive cannot be computed: it declares no "
            "heat_rejection_capacity",
        )
    ]
    assert ran.observations[0].details == UncheckedDetails(quantities=("heat_rejection_capacity",))
    assert ran.evaluated == 0


def test_heat_at_an_ambient_temperature_with_no_resistance_and_no_maximum_is_unchecked(
    tmp_path: Path,
) -> None:
    ran = check(
        tmp_path,
        "system",
        drive(heat_rejection_capacity=(60, "W")),
        chip(heat_dissipation=HEAT, ambient_temperature=AMBIENT),
    )
    assert said(ran) == [
        (
            "unchecked",
            "electrical.chip",
            "the thermal margin of electrical.chip cannot be computed: it declares no "
            "thermal_resistance, max_temperature",
        )
    ]
    assert ran.evaluated == 1  # the module's budget, which holds


@pytest.mark.parametrize(
    ("module", "part"),
    [
        # A member's heat alone is its module's budget's, and that has its limit.
        ({"heat_rejection_capacity": (60, "W")}, {"heat_dissipation": HEAT}),
        # An ambient temperature with no heat beside it says nothing is dissipated.
        ({}, {"ambient_temperature": AMBIENT}),
        ({}, {"mass": (1, "kg")}),
    ],
)
def test_what_a_limit_stands_beside_or_what_states_no_heat_draws_no_record(
    tmp_path: Path, module: dict[str, Any], part: dict[str, Any]
) -> None:
    assert check(tmp_path, "system", drive(**module), chip(**part)).observations == ()


def test_an_interface_that_carries_heat_owes_no_capacity(tmp_path: Path) -> None:
    face = node("iface.mount", kind="interface", quantities={})
    part = node(
        "electrical.chip", quantities={"heat_dissipation": HEAT}, constrains=["iface.mount"]
    )
    assert check(tmp_path, "system", face, part).observations == ()


def test_heat_with_no_limit_refuses_nothing(tmp_path: Path) -> None:
    graph(tmp_path / "g", drive(), chip(heat_dissipation=HEAT, ambient_temperature=AMBIENT))
    result = PhysicsGate().run(GraphView.read(tmp_path / "g", 0), ["system"], "on")
    assert result.verdict == "pass"
    thermal = [(c.outcome, c.node) for c in result.checks if c.name == "thermal"]
    assert thermal == [("unchecked", "electrical.chip"), ("unchecked", DRIVE)]
