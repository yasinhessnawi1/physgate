"""One trace per role of a simulated run, each held to its limits.

Every role that designed a part of the robot has quantities that would show its part going
wrong: the body's tilt and contacts, the currents and the voltage, the tilt wanted against the
tilt there is, and the firmware's own account against what the robot did. A limit comes from the
design with its source, or is ours and says so. The first trace to leave its limit names the role
to look at first. That is a pointer and not proof: a fault shows where it is first felt, and that
can be another role's trace than the one it was made in.

It imports nothing of the harness.
"""

from __future__ import annotations

import math
import os
import sys
from collections import deque
from dataclasses import dataclass
from typing import Any

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body import SIDES, Robot  # noqa: E402 - the line above finds it
from quantities import Reader, RobotError, fields  # noqa: E402

FIRMWARE, ELECTRICAL, CONTROL, MECHANICAL = (
    "firmware or wiring", "electrical", "control", "mechanical",
)  # fmt: skip
#: Where two traces leave their limits in the same millisecond, the one named first.
ROLES = (FIRMWARE, ELECTRICAL, CONTROL, MECHANICAL)

#: The limits a case may give: the dimension of each and the unit its trace is shown in.
LIMITS = {
    "tilt": ("angle", "deg"),
    "motor_current_for_a_second": ("current", "A"),
    "motor_current_peak": ("current", "A"),
    "pack_current_for_a_second": ("current", "A"),
    "pack_voltage_least": ("voltage", "V"),
    "floor_force": ("force", "N"),
    "count_difference": ("number", "1"),
    "sensor_difference": ("angle", "deg"),
    "update_late": ("time", "ms"),
}
_SHOWN = {"deg": 180 / math.pi, "ms": 1e3}
#: One sample of a trace in this many milliseconds is kept to be drawn.
EVERY_MS = 10


def read_limits(raw: Any, reader: Reader) -> dict[str, dict[str, Any]]:
    """The limits of a case, each in the unit it is shown in, with where it comes from."""
    given = fields(raw, "limits", (), tuple(LIMITS))
    found = {}
    for name, limit in given.items():
        dimension, unit = LIMITS[name]
        if isinstance(limit, dict) and "assumed" in limit:
            raise RobotError(f"limits.{name} is assumed: a limit has a source, or is ours")
        value = reader.number(limit, f"limits.{name}", dimension) * _SHOWN.get(unit, 1.0)
        found[name] = {"value": round(value, 9), "unit": unit, "source": limit["source"]}
    return found


@dataclass
class Check:
    """One quantity of one role, its limit, and what became of it."""

    role: str
    what: str
    unit: str
    limit: float | None
    source: str
    below: bool = False
    left_at: int | None = None
    worst: float | None = None

    def see(self, at_ms: int, value: float) -> None:
        """Take the value of one millisecond."""
        if self.worst is None or (value < self.worst if self.below else value > self.worst):
            self.worst = value
        assert self.limit is not None
        beyond = value < self.limit if self.below else value > self.limit
        if beyond and self.left_at is None:
            self.left_at = at_ms

    def told(self) -> dict[str, Any]:
        """As the answer has it."""
        return {
            "role": self.role,
            "what": self.what,
            "limit": {"value": self.limit, "unit": self.unit, "source": self.source},
            "worst": None if self.worst is None else {"value": self.worst, "unit": self.unit},
            "left_its_limit_after_let_go": (
                None if self.left_at is None else {"value": self.left_at / 1000, "unit": "s"}
            ),
        }


class Traces:
    """The traces of one run, fed its rows one by one (:data:`loop.ROW_UNITS`)."""

    def __init__(
        self, robot: Robot, channel: dict[str, str], limits: dict[str, dict[str, Any]]
    ) -> None:
        """Hold a run of ``robot``, each side on its driver ``channel``, to ``limits``."""
        self.channel = channel
        self.says = robot.firmware
        self.axes = robot.imu_axes
        self.checks: dict[str, Check] = {}

        def check(key: str, role: str, what: str, name: str, below: bool = False) -> None:
            if name in limits:
                limit = limits[name]
                self.checks[key] = Check(
                    role, what, limit["unit"], limit["value"], limit["source"], below
                )

        def never(key: str, role: str, what: str) -> None:
            self.checks[key] = Check(role, what, "1", 0.0, "ours: it must not happen at all")

        for side in SIDES:
            if self.says.counts:
                check(f"count {side}", FIRMWARE, f"the firmware's count of the {side} wheel, "
                      "against how far it turned", "count_difference")  # fmt: skip
            if self.says.drives_forward:
                never(f"drive {side}", FIRMWARE,
                      f"the {side} motor turned the other way than the firmware meant")  # fmt: skip
        if self.says.mounting is not None:
            check("sensor", FIRMWARE, "the tilt the firmware reads from its sensor, against the "
                  "body's", "sensor_difference")  # fmt: skip
        if self.says.update_period is not None:
            check("update", FIRMWARE, "how late a reading of the sensor came", "update_late")
        never("reset", FIRMWARE, "the chip reset itself")
        if self.says.self_check:
            never("self-check", FIRMWARE, "the firmware's own self-check failed")
        check("current mean", ELECTRICAL, "a motor's current, over a second",
              "motor_current_for_a_second")  # fmt: skip
        check("current peak", ELECTRICAL, "a motor's current, at any moment", "motor_current_peak")
        check("fuse", ELECTRICAL, "the pack's current, over a second", "pack_current_for_a_second")
        check("pack", ELECTRICAL, "the pack's voltage", "pack_voltage_least", below=True)
        check("tilt", CONTROL, "the tilt, against the upright one wanted", "tilt")
        never("contact", MECHANICAL, "the body touched the floor")
        check("force", MECHANICAL, "the floor's force on the body", "floor_force")

        self.series: dict[str, list[Any]] = {
            name: []
            for name in ("t", "tilt", "believed_tilt", "x", "current_left", "current_right",
                         "pack", "floor_force", "count_left", "count_right", "rolled_left",
                         "rolled_right", "motors_on")
        }  # fmt: skip
        self._from: dict[str, Any] | None = None
        self._start = 0
        self._second: deque[list[float]] = deque(maxlen=1000)
        self._sums = [0.0, 0.0, 0.0]
        self._read_at: tuple[int, int] | None = None

    def _believed(self, tilt: float) -> float:
        """The tilt a firmware reads that takes its sensor to sit as it says, at rest."""
        if self.says.mounting is None:
            return tilt
        angle = math.radians(tilt)
        up = np.array([-math.sin(angle), 0.0, math.cos(angle)])
        found = self.says.mounting.T @ (self.axes @ up)
        return math.degrees(math.atan2(-found[0], found[2]))

    def _see(self, key: str, at_ms: int, value: float) -> None:
        if key in self.checks:
            self.checks[key].see(at_ms, value)

    def add(self, row: dict[str, Any]) -> None:
        """Take one millisecond's row; those before the robot is let go say nothing."""
        if not row["released"]:
            return
        now = round(row["t"] * 1000)
        told = row.get("firmware_says", {})
        counts = {}
        if self.says.counts:
            counts = {
                side: sign * told[symbol] for side, (symbol, _, sign) in self.says.counts.items()
            }
        if self._from is None:
            self._from = {"counts": counts, "rolled": row["rolled"], "resets": row["resets"]}
            self._start = now - 1
        at = now - self._start
        self._firmware(at, row, counts, told)
        # Over the last second, a time before the robot was let go counting as no current.
        flows = [*map(abs, row["current"]), row["drawn"]]
        if len(self._second) == self._second.maxlen:
            self._sums = [s - old for s, old in zip(self._sums, self._second[0], strict=True)]
        self._second.append(flows)
        self._sums = [s + new for s, new in zip(self._sums, flows, strict=True)]
        self._see("current mean", at, max(self._sums[:2]) / 1000)
        self._see("current peak", at, max(flows[:2]))
        self._see("fuse", at, self._sums[2] / 1000)
        self._see("pack", at, row["pack"])
        self._see("tilt", at, abs(row["tilt"]))
        if not row["laid"]:
            self._see("contact", at, float(bool(row["touching"])))
        self._see("force", at, row["floor_force"])
        if (at - 1) % EVERY_MS == 0:
            self._keep(at, row, counts)

    def _firmware(
        self, at: int, row: dict[str, Any], counts: dict[str, int], told: dict[str, Any]
    ) -> None:
        assert self._from is not None
        for side, count in counts.items():
            turned = row["rolled"][side] - self._from["rolled"][side]
            self._see(f"count {side}", at, abs(count - self._from["counts"][side] - turned))
        if self.says.drives_forward:
            for side, channel in self.channel.items():
                shares = row["driver"][channel]
                meant = self.says.drives_forward[side] * (shares["forward"] - shares["reverse"])
                self._see(f"drive {side}", at, float(meant * row["applied"][side] < 0))
        apart = abs(self._believed(row["tilt"]) - row["tilt"])
        self._see("sensor", at, min(apart, 360 - apart))
        self._see("reset", at, float(row["resets"] - self._from["resets"]))
        if self.says.self_check:
            self._see("self-check", at, float(told[self.says.self_check[0]]))
        if self.says.update_period is not None:
            reads = row["imu_reads"]
            if self._read_at is None or self._read_at[0] != reads:
                self._read_at = (reads, at)
            self._see("update", at, max(0.0, at - self._read_at[1] - self.says.update_period * 1e3))

    def _keep(self, at: int, row: dict[str, Any], counts: dict[str, int]) -> None:
        assert self._from is not None
        kept = {
            "t": at / 1000,
            "tilt": row["tilt"],
            "believed_tilt": self._believed(row["tilt"])
            if self.says.mounting is not None
            else None,
            "x": row["x"],
            "pack": row["pack"],
            "floor_force": row["floor_force"],
            "motors_on": any(
                share["standby"] + share["off"] < 1 for share in row["driver"].values()
            ),
        }
        for at_side, side in enumerate(SIDES):
            kept[f"current_{side}"] = row["current"][at_side]
            kept[f"rolled_{side}"] = row["rolled"][side] - self._from["rolled"][side]
            kept[f"count_{side}"] = (
                counts[side] - self._from["counts"][side] if side in counts else None
            )
        for name, value in kept.items():
            self.series[name].append(round(value, 4) if isinstance(value, float) else value)

    def found(self) -> dict[str, Any]:
        """Each check and what became of it, and the role to look at first."""
        left = [check for check in self.checks.values() if check.left_at is not None]
        first = min(left, key=lambda c: (c.left_at, ROLES.index(c.role)), default=None)
        return {
            "checks": [check.told() for check in self.checks.values()],
            "look_first_at": None if first is None else first.told(),
        }
