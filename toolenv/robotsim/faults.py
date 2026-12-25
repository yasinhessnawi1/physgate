"""Parts of a simulated robot broken on purpose, to see what a report makes of them.

Each fault is one part that is wired wrong, dead, stuck, weak or not what the design says. The
robot as it then is moves in the simulation; what the design says of it stays as it was, so the
traces can hold the one against the other. ``ROLES`` says of each fault whose part it is, which
is what a report that names somebody has to name.

It imports nothing of the harness.
"""

from __future__ import annotations

import copy
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body import SIDES, Robot  # noqa: E402 - the line above finds it
from quantities import RobotError  # noqa: E402

SIGNALS, ELECTRICAL, CONTROL, MECHANICAL = (
    "firmware, a sensor or its wiring", "electrical", "control", "mechanical",
)  # fmt: skip
#: How much of its current a weak motor takes, and how many of its counts a poor encoder gives.
WEAK = 0.25
ONE_IN = 4
#: What a gyroscope says it turns at while it does not.
CREEP_DPS = -5.0
LOW_PACK_V = 6.8
HEAVIER = 1.5


@dataclass
class Broken:
    """A robot as it is, faults included, and what stands between it and its board."""

    robot: Robot
    wiring: dict[str, Any]
    #: The share of its current each motor takes, left first.
    strength: Any = field(default_factory=lambda: np.ones(2))
    #: By side, how many of the encoder's counts make one that reaches the board.
    one_in: dict[str, int] = field(default_factory=lambda: dict.fromkeys(SIDES, 1))
    #: What the sensor makes of the acceleration and of the turning rate it is given.
    senses: dict[str, Callable[[Any], Any]] = field(default_factory=dict)

    def sensed(self, accel: list[float], gyro: list[float]) -> tuple[list[float], list[float]]:
        """What the sensor gives the board for the motion it is in."""
        unchanged: Callable[[Any], Any] = lambda value: value  # noqa: E731
        return (
            self.senses.get("accelerometer", unchanged)(accel),
            self.senses.get("gyroscope", unchanged)(gyro),
        )

    def counted(self, counts: dict[str, int]) -> dict[str, int]:
        """The counts that reach the board."""
        return {side: count // self.one_in[side] for side, count in counts.items()}


def _stuck() -> Callable[[Any], Any]:
    held: list[Any] = []

    def sense(value: Any) -> Any:
        if not held:
            held.append(value)
        return held[0]

    return sense


_SENSES: dict[str, Callable[[], Callable[[Any], Any]]] = {
    "dead": lambda: lambda value: [0.0, 0.0, 0.0],
    "stuck": _stuck,
    "the wrong way round": lambda: lambda value: [-value[0], -value[1], value[2]],
    "at half its scale": lambda: lambda value: [v / 2 for v in value],
}


def _sensor(device: str, how: str) -> Callable[[Broken], None]:
    def breaks(it: Broken) -> None:
        it.senses[device] = _SENSES[how]()

    return breaks


def _turned(it: Broken) -> None:
    half = [[-1.0], [-1.0], [1.0]]
    it.robot = replace(
        it.robot, imu_axes=it.robot.imu_axes * half, imu_mounted=it.robot.imu_mounted * half
    )


def _creeps(it: Broken) -> None:
    # About the wheels' axis, however the sensor sits.
    creep = it.robot.imu_axes @ np.array([0.0, CREEP_DPS, 0.0])
    it.senses["gyroscope"] = lambda value: (np.array(value) + creep).tolist()


def _reversed(side: str) -> Callable[[Broken], None]:
    def breaks(it: Broken) -> None:
        it.wiring["polarity"][side] *= -1

    return breaks


def _strength(share: float, *sides: str) -> Callable[[Broken], None]:
    def breaks(it: Broken) -> None:
        for side in sides:
            it.strength[SIDES.index(side)] = share

    return breaks


def _leads(side: str) -> Callable[[Broken], None]:
    def breaks(it: Broken) -> None:
        pins = it.wiring["setup"]["encoders"][side]
        pins["a"], pins["b"] = pins["b"], pins["a"]

    return breaks


def _loose(side: str, *leads: str) -> Callable[[Broken], None]:
    def breaks(it: Broken) -> None:
        for lead in leads:
            it.wiring["setup"]["encoders"][side][lead] = None

    return breaks


def _poor(side: str) -> Callable[[Broken], None]:
    def breaks(it: Broken) -> None:
        it.one_in[side] = ONE_IN

    return breaks


def _exchanged(it: Broken) -> None:
    pins = it.wiring["setup"]["encoders"]
    pins["left"], pins["right"] = pins["right"], pins["left"]


def _backwards(side: str) -> Callable[[Broken], None]:
    def breaks(it: Broken) -> None:
        _reversed(side)(it)
        _leads(side)(it)

    return breaks


def _low(it: Broken) -> None:
    it.robot = replace(it.robot, battery=replace(it.robot.battery, voltage=LOW_PACK_V))


def _heavier(it: Broken) -> None:
    robot = it.robot
    it.robot = replace(
        robot, body_mass=robot.body_mass * HEAVIER, body_inertia=robot.body_inertia * HEAVIER
    )


FAULTS: dict[str, tuple[str, Callable[[Broken], None]]] = {
    **{f"{device} {how}": (SIGNALS, _sensor(device, how))
       for device in ("accelerometer", "gyroscope") for how in _SENSES},
    "sensor board turned half round": (SIGNALS, _turned),
    f"gyroscope off by {CREEP_DPS:g} degrees/s": (SIGNALS, _creeps),
    **{name: fault for side in SIDES for name, fault in {
        f"{side} motor's leads exchanged": (SIGNALS, _reversed(side)),
        f"{side} motor open": (ELECTRICAL, _strength(0.0, side)),
        f"{side} motor at a quarter of its strength": (ELECTRICAL, _strength(WEAK, side)),
        f"{side} encoder's leads exchanged": (SIGNALS, _leads(side)),
        f"{side} encoder dead": (SIGNALS, _loose(side, "a", "b")),
        f"{side} encoder's yellow wire loose": (SIGNALS, _loose(side, "a")),
        f"{side} encoder's white wire loose": (SIGNALS, _loose(side, "b")),
        f"{side} encoder counting one in {ONE_IN}": (SIGNALS, _poor(side)),
        f"{side} motor and its encoder both exchanged": (SIGNALS, _backwards(side)),
    }.items()},
    "both motors at a quarter of their strength": (ELECTRICAL, _strength(WEAK, *SIDES)),
    "the two encoders exchanged": (SIGNALS, _exchanged),
    f"battery at {LOW_PACK_V:g} V": (ELECTRICAL, _low),
    "body half as heavy again": (MECHANICAL, _heavier),
}  # fmt: skip


def broken(robot: Robot, wiring: dict[str, Any], names: tuple[str, ...]) -> Broken:
    """The robot with these of :data:`FAULTS` in it; what is given stays as it was."""
    it = Broken(robot, copy.deepcopy(wiring))
    for name in names:
        if name not in FAULTS:
            raise RobotError(f"{name} is not one of {', '.join(FAULTS)}")
        FAULTS[name][1](it)
    return it
