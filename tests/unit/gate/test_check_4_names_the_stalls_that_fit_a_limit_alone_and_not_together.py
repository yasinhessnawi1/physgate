"""Check 4: stalls that each fit a current limit and together exceed it are named, not passed over.

Each stall is held to the limit on its own, which is right for a driver rated per channel and
wrong for a battery or a fuse that carries every motor. The graph does not say which a limit is,
so the sum is unchecked and never refused. One motor is often written in several nodes, once by
each role that reads its interface: those are one stall, or every real plan would be named here.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from gate_fixtures import graph, node

from physgate.gate import check_power
from physgate.gate.bounds_table import load_bounds
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.result import CheckRun, Observation
from physgate.gate.runner import PhysicsGate
from physgate.orchestrator.protocols import Scope, UncheckedDetails

BATTERY = "electrical.battery"
MOTOR = "sizing.motor"


def limited(node_id: str = BATTERY, amps: float = 3, **more: Any) -> dict[str, Any]:
    return node(node_id, quantities={"current_limit": (amps, "A")}, **more)


def motor(
    name: str, amps: float, *on: str, stall: str = "stall_current", unit: str = "A"
) -> dict[str, Any]:
    """A motor whose edges name ``on``, the battery unless a case says otherwise."""
    return node(f"electrical.{name}", quantities={stall: (amps, unit)}, constrains=on or (BATTERY,))


def interface(constrains: Sequence[str] = ()) -> dict[str, Any]:
    """The interface that fixes one motor and the limit its driver holds it to."""
    return node(
        MOTOR,
        kind="interface",
        domain="cross",
        quantities={"stall_current": (1.58, "A"), "current_limit": (1.8, "A")},
        constrains=constrains,
    )


def joined(node_id: str, domain: str, *on: str, amps: float = 1.58) -> dict[str, Any]:
    """A role's node joined to that interface: it holds each quantity the interface holds."""
    return node(
        node_id,
        domain=domain,
        quantities={"stall_current": (amps, "A"), "current_limit": (1.8, "A")},
        constrains=on or (MOTOR,),
    )


def check(tmp_path: Path, scope: Scope, *payloads: dict[str, Any], base: int = 0) -> CheckRun:
    graph(tmp_path / "g", *payloads)
    view = GraphView.read(tmp_path / "g", base_revision=base)
    return check_power.run(CheckContext(view=view, scope=scope, bounds=load_bounds()))


def only(ran: CheckRun) -> Observation:
    """The one record a case expects."""
    assert len(ran.observations) == 1, [o.message for o in ran.observations]
    return ran.observations[0]


@pytest.mark.parametrize("scope", ["module", "system"])
@pytest.mark.parametrize(
    ("stall", "said"), [("stall_current", "stall"), ("peak_stall_current", "peak stall")]
)
def test_two_motors_that_fit_a_battery_alone_and_not_together_leave_one_record_naming_both(
    tmp_path: Path, scope: Scope, stall: str, said: str
) -> None:
    ran = check(
        tmp_path,
        scope,
        limited(),
        motor("motor_left", 2, stall=stall),
        motor("motor_right", 2, stall=stall),
    )
    record = only(ran)
    assert record.outcome == "unchecked" and record.node == BATTERY
    assert record.message == (
        f"the {said} currents on electrical.battery cannot be judged together: "
        "electrical.motor_left 2 A, electrical.motor_right 2 A come to 4 A, more than its 3 A "
        "current limit, which covers each of them alone; the graph does not say whether that "
        "limit is for each or for all of them"
    )
    assert record.details == UncheckedDetails(quantities=("current_limit", stall))
    # Each stall was judged against the limit, and both are counted. Their sum was not.
    assert ran.evaluated == 2


def test_stalls_that_fill_a_limit_together_leave_no_record(tmp_path: Path) -> None:
    ran = check(tmp_path, "system", limited(), motor("left", 1.5), motor("right", 1.5))
    assert ran.observations == () and ran.evaluated == 2


def test_a_stall_that_does_not_fit_alone_is_the_refusal_it_was_and_the_only_record(
    tmp_path: Path,
) -> None:
    ran = check(tmp_path, "system", limited(), motor("a", 4), motor("b", 2), motor("c", 2))
    record = only(ran)
    assert record.outcome == "fail" and ran.evaluated == 3
    assert record.message == (
        "electrical.a stalls at 4 A, more than the 3 A current limit of electrical.battery by "
        "1 A: at stall a motor has no back-EMF and draws its stall current, which its supply is "
        "not rated to deliver"
    )


@pytest.mark.parametrize(("amps", "unit"), [(-0.5, "A"), (2, "W")])
def test_a_stall_that_is_no_magnitude_or_in_a_refused_unit_says_so_alone(
    tmp_path: Path, amps: float, unit: str
) -> None:
    odd = motor("odd", amps, unit=unit)
    record = only(check(tmp_path, "system", limited(), motor("a", 2), motor("b", 2), odd))
    assert record.outcome == "unchecked"
    assert "cannot be judged together" not in record.message


# --- one motor written in several nodes ---------------------------------------------------


ROLES = (
    joined("integration.drive_budget", "cross"),
    joined("control.balance_law", "control"),
    joined("electrical.motor_wiring", "electrical"),
    joined("firmware.balance_program", "firmware"),
)


def test_a_motor_every_role_writes_again_from_its_interface_is_one_stall(tmp_path: Path) -> None:
    ran = check(tmp_path, "system", interface(), *ROLES)
    # The interface's own stall and each copy, against the interface's limit and the copy's own.
    assert ran.observations == () and ran.evaluated == 9


def test_two_roles_copies_of_one_motor_are_one_stall_on_the_driver_they_name(
    tmp_path: Path,
) -> None:
    driver = "electrical.driver"
    wired = joined("electrical.motor_wiring", "electrical", MOTOR, driver)
    coded = joined("firmware.balance_program", "firmware", MOTOR, driver)
    ran = check(tmp_path / "one", "system", interface(), limited(driver, 2), wired, coded)
    assert ran.observations == ()
    # The join is an edge either way: here the interface names the nodes.
    names = interface(["electrical.motor_wiring", "firmware.balance_program"])
    wired = joined("electrical.motor_wiring", "electrical", driver)
    coded = joined("firmware.balance_program", "firmware", driver)
    ran = check(tmp_path / "other", "system", names, limited(driver, 2), wired, coded)
    assert ran.observations == ()


def test_two_motors_of_one_role_are_two_stalls_though_one_interface_fixes_both(
    tmp_path: Path,
) -> None:
    driver = "electrical.driver"
    left = joined("electrical.motor_left", "electrical", MOTOR, driver)
    right = joined("electrical.motor_right", "electrical", MOTOR, driver)
    coded = joined("firmware.balance_program", "firmware", MOTOR, driver)
    ran = check(tmp_path, "system", interface(), limited(driver, 2), coded, left, right)
    messages = [o.message for o in ran.observations if o.node == driver]
    assert len(messages) == 1, messages
    assert (
        "electrical.motor_left 1.58 A, electrical.motor_right 1.58 A come to 3.16 A"
        in (messages[0])
    )
    assert "firmware" not in messages[0]


def test_the_largest_writing_of_one_motor_is_the_one_added_to_the_others(tmp_path: Path) -> None:
    # Two roles' copies may differ within the contract's rounding. The larger is held, whichever
    # role wrote it and whichever is read first.
    driver = "electrical.driver"
    wired = joined("electrical.motor_wiring", "electrical", MOTOR, driver, amps=1.57)
    coded = joined("firmware.balance_program", "firmware", MOTOR, driver, amps=1.58)
    fan = motor("fan", 0.425, driver)
    ran = check(tmp_path, "system", interface(), limited(driver, 2), wired, coded, fan)
    record = only(ran)
    assert "electrical.fan 0.425 A, firmware.balance_program 1.58 A come to 2.005 A" in (
        record.message
    )


def test_motors_no_interface_fixes_are_two_stalls_whatever_role_writes_them(
    tmp_path: Path,
) -> None:
    # An interface that holds the limit and no stall says nothing of either motor.
    shared = limited("iface.power", 3, kind="interface")
    left = motor("motor", 2, "iface.power")
    right = node(
        "mechanical.arm",
        domain="mechanical",
        quantities={"stall_current": (2, "A")},
        constrains=["iface.power"],
    )
    record = only(check(tmp_path, "system", shared, left, right))
    assert "electrical.motor 2 A, mechanical.arm 2 A come to 4 A" in record.message


# --- a node that holds a stall and the limit itself ---------------------------------------


def unit(kind: str) -> dict[str, Any]:
    return node(
        "electrical.drive",
        kind=kind,
        quantities={"stall_current": (2, "A"), "current_limit": (3, "A")},
    )


def test_a_module_s_own_stall_is_its_members_and_is_not_added_to_theirs(tmp_path: Path) -> None:
    left, right = motor("left", 2, "electrical.drive"), motor("right", 2, "electrical.drive")
    assert check(tmp_path / "one", "system", unit("module"), left).observations == ()
    record = only(check(tmp_path / "two", "system", unit("module"), left, right))
    assert "together: electrical.left 2 A, electrical.right 2 A come to 4 A" in record.message
    # The same where the module writes an interface's motor again.
    fixed = {**unit("module"), "constrains": [MOTOR]}
    ran = check(tmp_path / "fixed", "system", interface(), fixed, left)
    assert [o.message for o in ran.observations if o.node == "electrical.drive"] == []


def test_a_component_s_own_stall_is_one_more_on_its_limit(tmp_path: Path) -> None:
    record = only(
        check(tmp_path, "system", unit("component"), motor("right", 2, "electrical.drive"))
    )
    assert "electrical.right 2 A, electrical.drive 2 A come to 4 A" in record.message


def test_a_component_with_a_stall_of_its_own_fixes_no_motor_that_names_it(tmp_path: Path) -> None:
    # Only an interface is one motor written again by its readers. Two roles' motors on a driver
    # that holds a stall itself are two motors.
    arm = node(
        "mechanical.arm",
        domain="mechanical",
        quantities={"stall_current": (0.6, "A")},
        constrains=["electrical.drive"],
    )
    fan = motor("fan", 0.6, "electrical.drive")
    record = only(check(tmp_path, "system", unit("component"), fan, arm))
    assert "electrical.fan 0.6 A, mechanical.arm 0.6 A, electrical.drive 2 A come to 3.2 A" in (
        record.message
    )


# --- scope and verdict ---------------------------------------------------------------------


def test_an_attempt_that_reaches_one_motor_is_told_of_both_and_of_no_other_limit(
    tmp_path: Path,
) -> None:
    before = (
        limited(),
        motor("left", 2),
        motor("right", 2),
        limited("electrical.fuse"),
        motor("fan", 2, "electrical.fuse"),
        motor("pump", 2, "electrical.fuse"),
    )
    coupling = node(
        "mechanical.coupling",
        domain="mechanical",
        quantities={"mass": (0.01, "kg")},
        constrains=["electrical.left"],
    )
    ran = check(tmp_path, "module", *before, coupling, base=len(before))
    record = only(ran)
    assert record.node == BATTERY
    assert "electrical.left 2 A, electrical.right 2 A" in record.message


def test_a_limit_that_may_be_shared_never_blocks(tmp_path: Path) -> None:
    graph(tmp_path / "g", limited(), motor("left", 2), motor("right", 2))
    result = PhysicsGate().run(GraphView.read(tmp_path / "g", 0), ["system"], "on")
    assert result.verdict == "pass"
    power = [c for c in result.checks if c.name == "power"]
    assert [(c.outcome, c.node) for c in power] == [("pass", None), ("unchecked", BATTERY)]
