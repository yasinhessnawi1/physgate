"""Check 4: stalls that each fit a current limit and together exceed it are named, not passed over.

Each stall is held to the limit on its own, which is right for a driver rated per channel and
wrong for a battery or a fuse that carries every motor. The graph does not say which a limit is,
so the sum is unchecked and never refused. One motor is often written in several nodes: by each
role that repeats its interface, and by the driver or the module it is behind. Those are one
stall, or the record would state a sum that no motor draws.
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
DRIVE = "electrical.drive"
DRIVER = "electrical.driver"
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


def joined(
    node_id: str, domain: str, *on: str, amps: float = 1.58, unit: str = "A"
) -> dict[str, Any]:
    """A role's node joined to that interface: it holds each quantity the interface holds."""
    return node(
        node_id,
        domain=domain,
        quantities={"stall_current": (amps, unit), "current_limit": (1.8, "A")},
        constrains=on or (MOTOR,),
    )


def holding(
    node_id: str, amps: float, *on: str, limit: float | None = None, kind: str = "component"
) -> dict[str, Any]:
    """A node that motors are behind and that holds a stall itself, with a limit or without."""
    held: dict[str, tuple[float | int, str]] = {"stall_current": (amps, "A")}
    if limit is not None:
        held["current_limit"] = (limit, "A")
    return node(node_id, kind=kind, quantities=held, constrains=on)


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
    wired = joined("electrical.motor_wiring", "electrical", MOTOR, DRIVER)
    coded = joined("firmware.balance_program", "firmware", MOTOR, DRIVER)
    ran = check(tmp_path / "one", "system", interface(), limited(DRIVER, 2), wired, coded)
    assert ran.observations == ()
    # The join is an edge either way: here the interface names the nodes.
    names = interface(["electrical.motor_wiring", "firmware.balance_program"])
    wired = joined("electrical.motor_wiring", "electrical", DRIVER)
    coded = joined("firmware.balance_program", "firmware", DRIVER)
    ran = check(tmp_path / "other", "system", names, limited(DRIVER, 2), wired, coded)
    assert ran.observations == ()


def test_two_motors_of_one_role_are_two_stalls_though_one_interface_fixes_both(
    tmp_path: Path,
) -> None:
    left = joined("electrical.motor_left", "electrical", MOTOR, DRIVER)
    right = joined("electrical.motor_right", "electrical", MOTOR, DRIVER)
    coded = joined("firmware.balance_program", "firmware", MOTOR, DRIVER)
    ran = check(tmp_path, "system", interface(), limited(DRIVER, 2), coded, left, right)
    messages = [o.message for o in ran.observations if o.node == DRIVER]
    assert len(messages) == 1, messages
    assert (
        "electrical.motor_left 1.58 A, electrical.motor_right 1.58 A come to 3.16 A"
        in (messages[0])
    )
    assert "firmware" not in messages[0]


def test_the_largest_writing_of_one_motor_is_the_one_added_to_the_others(tmp_path: Path) -> None:
    # Two roles' copies may differ by the rounding of three figures. The larger is held, whichever
    # role wrote it and whichever is read first.
    wired = joined("electrical.motor_wiring", "electrical", MOTOR, DRIVER, amps=1.57)
    coded = joined("firmware.balance_program", "firmware", MOTOR, DRIVER, amps=1.58)
    fan = motor("fan", 0.425, DRIVER)
    ran = check(tmp_path, "system", interface(), limited(DRIVER, 2), wired, coded, fan)
    record = only(ran)
    assert "electrical.fan 0.425 A, firmware.balance_program 1.58 A come to 2.005 A" in (
        record.message
    )


@pytest.mark.parametrize(("amps", "unit"), [(1580, "mA"), (1.575, "A")])
def test_a_copy_in_another_unit_or_rounded_is_still_the_interface_s_motor(
    tmp_path: Path, amps: float, unit: str
) -> None:
    wired = joined("electrical.motor_wiring", "electrical", MOTOR, DRIVER, amps=amps, unit=unit)
    coded = joined("firmware.balance_program", "firmware", MOTOR, DRIVER)
    ran = check(tmp_path, "system", interface(), limited(DRIVER, 2), wired, coded)
    assert ran.observations == ()


@pytest.mark.parametrize("lists", [(), ("electrical.left", "mechanical.right")])
def test_a_stall_that_is_not_its_interface_s_is_another_motor(
    tmp_path: Path, lists: tuple[str, ...]
) -> None:
    # 1.9 A does not repeat the 2 A the interface fixes. The join is an edge either way.
    fixed = node(
        MOTOR,
        kind="interface",
        domain="cross",
        quantities={"stall_current": (2, "A")},
        constrains=lists,
    )
    on = (BATTERY,) if lists else (BATTERY, MOTOR)
    left = motor("left", 2, *on)
    right = node(
        "mechanical.right",
        domain="mechanical",
        quantities={"stall_current": (1.9, "A")},
        constrains=on,
    )
    ran = check(tmp_path, "system", fixed, limited(), left, right)
    messages = [o.message for o in ran.observations if o.node == BATTERY]
    assert len(messages) == 1, [o.message for o in ran.observations]
    assert "electrical.left 2 A, mechanical.right 1.9 A come to 3.9 A" in messages[0]


@pytest.mark.parametrize("copied", [False, True])
def test_an_interface_that_fixes_two_motors_stall_together_is_not_one_more_load(
    tmp_path: Path, copied: bool
) -> None:
    # The supply's interface fixes 3.16 A for the pair beside its limit. Each motor is written at
    # the 1.58 A its own interface fixes, and the two come to that figure.
    held = {"stall_current": (3.16, "A"), "current_limit": (3.6, "A")}
    pair = node("sizing.power", kind="interface", domain="cross", quantities=held)
    copy = node("electrical.power_input", quantities=held, constrains=["sizing.power"])
    left = joined("electrical.motor_left", "electrical", MOTOR, "sizing.power")
    right = joined("electrical.motor_right", "electrical", MOTOR, "sizing.power")
    written = [interface(), pair, *([copy] if copied else []), left, right]
    ran = check(tmp_path, "system", *written)
    assert [o.message for o in ran.observations if o.node == "sizing.power"] == []


def test_one_motor_joined_to_two_interfaces_is_one_stall_beside_its_copy(tmp_path: Path) -> None:
    # The motor repeats both interfaces and the other role's copy only one of them.
    wiring = node("electrical.io", kind="interface", quantities={"stall_current": (1.58, "A")})
    wired = joined("electrical.motor", "electrical", MOTOR, "electrical.io", DRIVER)
    coded = joined("firmware.balance_program", "firmware", MOTOR, DRIVER)
    ran = check(tmp_path, "system", interface(), wiring, limited(DRIVER, 2), wired, coded)
    assert [o.message for o in ran.observations if o.node == DRIVER] == []


def test_an_interface_s_motor_no_role_writes_again_is_one_stall_beside_a_motor_not_joined_to_it(
    tmp_path: Path,
) -> None:
    # The fan's stall is the interface's by chance. No edge joins the two.
    fixed = node(
        MOTOR,
        kind="interface",
        domain="cross",
        quantities={"stall_current": (2, "A")},
        constrains=[BATTERY],
    )
    record = only(check(tmp_path, "system", limited(), fixed, motor("fan", 2)))
    assert "together: electrical.fan 2 A, sizing.motor 2 A come to 4 A" in record.message


def test_a_motor_that_names_an_interface_with_another_stall_is_added_to_it(tmp_path: Path) -> None:
    # An edge to an interface joins. It does not put the motor behind the interface's own.
    fixed = node(
        MOTOR,
        kind="interface",
        domain="cross",
        quantities={"stall_current": (2, "A")},
        constrains=[BATTERY],
    )
    other = motor("other", 1.9, BATTERY, MOTOR)
    ran = check(tmp_path, "system", limited(), fixed, other)
    messages = [o.message for o in ran.observations if o.node == BATTERY]
    assert len(messages) == 1, [o.message for o in ran.observations]
    assert "electrical.other 1.9 A, sizing.motor 2 A come to 3.9 A" in messages[0]


def test_an_interface_whose_stall_cannot_be_read_fixes_no_motor(tmp_path: Path) -> None:
    # The unit check refuses the interface. Whose motor the two nodes write is not known.
    fixed = node(MOTOR, kind="interface", domain="cross", quantities={"stall_current": (2, "V")})
    left = motor("left", 2, BATTERY, MOTOR)
    right = node(
        "mechanical.right",
        domain="mechanical",
        quantities={"stall_current": (2, "A")},
        constrains=[BATTERY, MOTOR],
    )
    ran = check(tmp_path, "system", fixed, limited(), left, right)
    messages = [o.message for o in ran.observations if o.node == BATTERY]
    assert len(messages) == 1, [o.message for o in ran.observations]
    assert "electrical.left 2 A, mechanical.right 2 A come to 4 A" in messages[0]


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


# --- a node that holds the stall of the motors behind it -----------------------------------


#: One load, written on the motors and once more on what they draw from or belong to.
WRITTEN_AGAIN: dict[str, tuple[dict[str, Any], ...]] = {
    "a drive module and its two motors, all on one battery": (
        limited(amps=5),
        holding(DRIVE, 4, BATTERY, kind="module"),
        motor("left", 2, BATTERY, DRIVE),
        motor("right", 2, BATTERY, DRIVE),
    ),
    "a battery that holds the stalls of its two motors": (
        holding(BATTERY, 4, limit=5),
        motor("left", 2),
        motor("right", 2),
    ),
    "a driver that holds a copy of its one motor's stall": (
        holding(DRIVER, 2, limit=3),
        motor("motor", 2, DRIVER),
    ),
    "a driver whose figure is not its motor's to the digit": (
        holding(DRIVER, 1.58, limit=1.8),
        motor("motor", 1.5, DRIVER),
    ),
    # The motors name the driver and not the module that the driver belongs to.
    "a module, its driver and their motors, all on one battery": (
        limited(amps=5),
        holding(DRIVE, 4, BATTERY, kind="module"),
        holding(DRIVER, 2, BATTERY, DRIVE),
        motor("left", 2, BATTERY, DRIVER),
        motor("right", 2, BATTERY, DRIVER),
    ),
    # Each driver writes its motor's 1.55 A rounded up, and neither stall is one more.
    "a motor on two drivers, all on one battery": (
        limited(amps=3),
        holding("electrical.driver_a", 1.6, BATTERY),
        holding("electrical.driver_b", 1.6, BATTERY),
        motor("motor", 1.55, BATTERY, "electrical.driver_a", "electrical.driver_b"),
    ),
    # The driver does not name the module, and what it holds is the right motor's all the same.
    "a module and the driver of one of its motors, all on one battery": (
        limited(amps=6),
        holding(DRIVE, 5, BATTERY, kind="module"),
        holding(DRIVER, 2.1, BATTERY),
        motor("left", 2, BATTERY, DRIVE),
        motor("right", 2, BATTERY, DRIVE, DRIVER),
    ),
}


@pytest.mark.parametrize("written", WRITTEN_AGAIN)
def test_a_node_that_holds_the_stall_of_what_names_it_is_not_one_more_load(
    tmp_path: Path, written: str
) -> None:
    payloads = WRITTEN_AGAIN[written]
    ran = check(tmp_path, "system", *payloads)
    assert [o.message for o in ran.observations] == []
    # Every stall was still held to the limit on its own.
    assert ran.evaluated == sum("stall_current" in p["quantities"] for p in payloads)


@pytest.mark.parametrize("kind", ["module", "component"])
def test_motors_that_exceed_the_limit_together_are_named_without_the_node_they_are_behind(
    tmp_path: Path, kind: str
) -> None:
    behind = holding(DRIVE, 2, limit=3, kind=kind)
    left, right = motor("left", 2, DRIVE), motor("right", 2, DRIVE)
    record = only(check(tmp_path / "two", "system", behind, left, right))
    assert "together: electrical.left 2 A, electrical.right 2 A come to 4 A" in record.message
    # The same where that node writes an interface's motor again.
    fixed = {**behind, "constrains": [MOTOR]}
    ran = check(tmp_path / "fixed", "system", interface(), fixed, left)
    assert [o.message for o in ran.observations if o.node == DRIVE] == []


def test_a_module_that_states_more_than_its_written_motors_counts_at_its_own_figure(
    tmp_path: Path,
) -> None:
    # One of the drive's two motors is written on the battery. The fan is another load.
    drive = holding(DRIVE, 4, BATTERY, kind="module")
    left, fan = motor("left", 2, BATTERY, DRIVE), motor("fan", 2)
    record = only(check(tmp_path / "one", "system", limited(amps=5), drive, left, fan))
    assert "together: electrical.drive 4 A, electrical.fan 2 A come to 6 A" in record.message
    # Its driver holds one motor's stall again, which does not make the written motors more.
    drive, driver = holding(DRIVE, 5, BATTERY, kind="module"), holding(DRIVER, 2, BATTERY, DRIVE)
    left, right = (motor(side, 2, BATTERY, DRIVE, DRIVER) for side in ("left", "right"))
    fan = motor("fan", 1.5)
    ran = check(tmp_path / "two", "system", limited(amps=6), drive, driver, left, right, fan)
    assert "together: electrical.drive 5 A, electrical.fan 1.5 A come to 6.5 A" in (
        only(ran).message
    )


def test_a_module_that_holds_just_its_motors_stalls_leaves_them_to_be_named(tmp_path: Path) -> None:
    drive = holding(DRIVE, 4, BATTERY, kind="module")
    left, right = (motor(side, 2, BATTERY, DRIVE) for side in ("left", "right"))
    record = only(check(tmp_path, "system", limited(amps=5), drive, left, right, motor("fan", 2)))
    assert (
        "together: electrical.fan 2 A, electrical.left 2 A, electrical.right 2 A come to 6 A"
        in record.message
    )


def test_the_larger_of_two_drivers_that_hold_one_motor_s_stall_is_the_one_counted(
    tmp_path: Path,
) -> None:
    one = holding("electrical.driver_a", 1.6, BATTERY)
    two = holding("electrical.driver_b", 2.5, BATTERY)
    shared = motor("motor", 1.55, BATTERY, "electrical.driver_a", "electrical.driver_b")
    record = only(check(tmp_path, "system", limited(), one, two, shared, motor("fan", 1)))
    assert "together: electrical.driver_b 2.5 A, electrical.fan 1 A come to 3.5 A" in record.message


def test_two_motors_of_one_role_behind_a_driver_that_repeats_their_interface_are_two(
    tmp_path: Path,
) -> None:
    # The driver holds the interface's stall too, as its own role's copy. It is no third motor.
    driver = joined(DRIVER, "electrical", MOTOR)
    left = joined("electrical.motor_left", "electrical", MOTOR, DRIVER)
    right = joined("electrical.motor_right", "electrical", MOTOR, DRIVER)
    ran = check(tmp_path, "system", interface(), driver, left, right)
    messages = [o.message for o in ran.observations if o.node == DRIVER]
    assert len(messages) == 1, messages
    assert (
        "together: electrical.motor_left 1.58 A, electrical.motor_right 1.58 A come to 3.16 A"
        in (messages[0])
    )


def test_a_role_s_two_motors_are_held_though_another_role_s_driver_repeats_the_one_it_writes(
    tmp_path: Path,
) -> None:
    # The electrical role writes one motor and its driver, both at the interface's stall. That is
    # one stall, and the mechanical role's two motors come to more.
    driver = joined(DRIVER, "electrical", MOTOR)
    wired = joined("electrical.motor", "electrical", MOTOR, DRIVER)
    arms = (joined(f"mechanical.arm_{n}", "mechanical", MOTOR, DRIVER) for n in ("a", "b"))
    ran = check(tmp_path, "system", interface(), driver, wired, *arms)
    messages = [o.message for o in ran.observations if o.node == DRIVER]
    assert len(messages) == 1, messages
    assert (
        "together: mechanical.arm_a 1.58 A, mechanical.arm_b 1.58 A come to 3.16 A" in (messages[0])
    )


def test_two_motors_that_name_each_other_are_two_stalls(tmp_path: Path) -> None:
    # Neither can belong to the other, so neither is the other written again.
    left = motor("left", 2, BATTERY, "electrical.right")
    right = motor("right", 2, BATTERY, "electrical.left")
    record = only(check(tmp_path, "system", limited(), left, right))
    assert "electrical.left 2 A, electrical.right 2 A come to 4 A" in record.message


def test_a_component_with_a_stall_of_its_own_fixes_no_motor_that_names_it(tmp_path: Path) -> None:
    # Only an interface is one motor written again by its readers. Two roles' motors on a driver
    # that holds one motor's stall itself are two motors.
    arm = node(
        "mechanical.arm",
        domain="mechanical",
        quantities={"stall_current": (1.6, "A")},
        constrains=[DRIVER],
    )
    fan = motor("fan", 1.6, DRIVER)
    record = only(check(tmp_path, "system", holding(DRIVER, 1.6, limit=3), fan, arm))
    assert "together: electrical.fan 1.6 A, mechanical.arm 1.6 A come to 3.2 A" in record.message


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
