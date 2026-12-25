"""One trace per role of a simulated run, each held to its limits.

Every role that designed a part of the robot has quantities that would show its part going
wrong: the body's tilt and contacts, the currents and the voltage, the way the robot stands,
and what the sensors and the firmware's own counts say against what the robot did. A limit comes
from the design with its source, or is ours and says so.

A trace that leaves its limit says what was wrong and when. Only some traces say where to look:
those that hold one part against what it should have given (``Check.points``). The rest show a
robot going wrong and not why.

It imports nothing of the harness.
"""

from __future__ import annotations

import math
import os
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body import SIDES, Robot  # noqa: E402 - the line above finds it
from faults import CONTROL, ELECTRICAL, MECHANICAL, SIGNALS  # noqa: E402
from loop import FREE_S, MAX_SECONDS  # noqa: E402
from quantities import Reader, RobotError, fields  # noqa: E402

#: Traces that leave their limits in the same millisecond are listed in this order.
ROLES = (SIGNALS, ELECTRICAL, CONTROL, MECHANICAL)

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
    "drift": ("speed", "m/s"),
    "turned": ("angle", "deg"),
    "rocking": ("angle", "deg"),
    "uneven_motors": ("number", "1"),
    "part_off_by": ("number", "%"),
}
#: Ours, for what a design seldom states; a case that states one is held to its own.
OURS: dict[str, tuple[float, str]] = {
    "count_difference": (8, "a few counts of lag are normal, eight are not"),
    "sensor_difference": (1, "a sensor sits the way the firmware takes it, or it does not"),
    "update_late": (1, "a reading a tenth of a period late is late"),
    "drift": (0.03, "a robot told to stand should stay; this is nearly two metres a minute"),
    "turned": (10, "a robot told to stand should go on facing the way it was put"),
    "rocking": (5, "a robot that stands still does not rock so that one sees it"),
    "uneven_motors": (1.5, "two like motors that carry one robot share the work"),
    "part_off_by": (20, "more than the makers allow a motor or a sensor"),
}
_SHOWN = {"deg": 180 / math.pi, "ms": 1e3, "%": 1e2}
#: One sample of a trace in this many milliseconds is kept to be drawn.
EVERY_MS = 10
#: Drift and rocking are taken over this long at the end of a run, the least a robot must have
#: been free to be called standing.
END_S = FREE_S
#: Leaning more than this the robot is on its way down, and how it stood is over.
STANDING_DEG = 30.0
#: A robot must have stood this long for its motors' work to be compared.
WORKED_S = 1.0
#: The least share of the harder working motor's work that the other is taken to have done.
WORK_FLOOR = 1e-3
#: Driven for less than this share of the time, a motor has hardly worked.
WORKING = 0.01
#: The spread a part must have been put through before it is judged, as a sum of squares over
#: time: 10 deg/s, 0.03 g or 0.05 A for a tenth or a fifth of a second.
ENOUGH = {"turning rate": 10.0, "acceleration": 9e-5, "current": 5e-4}
#: A reading that has not moved at all while the truth moved so much is stuck.
STUCK = {"turning rate": 3.0, "acceleration": 0.02}
#: From here on nothing can leave a limit, in the unit it is shown in, and why.
UNREACHED: dict[str, tuple[float, str]] = {
    "tilt": (90, "a robot that leans so far lies on its side"),
    "sensor_difference": (180, "no two ways to sit are further apart"),
    "rocking": (2 * STANDING_DEG, "a robot that leans more is no longer standing"),
    "uneven_motors": (1 / WORK_FLOOR, "a motor that does nothing is counted as that"),
    "part_off_by": (100, "a part that gives nothing is off by that"),
    "update_late": (1000 * MAX_SECONDS, "no run is longer"),
}


def read_limits(raw: Any, reader: Reader) -> dict[str, dict[str, Any]]:
    """The limits of a case, each in the unit it is shown in, with where it comes from.

    One that no run can leave is refused: it would read as a check and be none. A current or a
    force that this robot's own parts never reach is no such limit but a margin of the design.
    """
    given = fields(raw, "limits", (), tuple(LIMITS))
    found = {
        name: {"value": value, "unit": LIMITS[name][1], "source": f"ours: {why}"}
        for name, (value, why) in OURS.items()
    }
    for name, limit in given.items():
        dimension, unit = LIMITS[name]
        if isinstance(limit, dict) and "assumed" in limit:
            raise RobotError(f"limits.{name} is assumed: a limit has a source, or is ours")
        value = reader.number(limit, f"limits.{name}", dimension) * _SHOWN.get(unit, 1.0)
        most, why = UNREACHED.get(name, (math.inf, ""))
        if name == "pack_voltage_least" and value <= 0:
            most, why = 0.0, "the pack's voltage is always above nothing"
        if value > most or math.isclose(value, most):
            raise RobotError(f"limits.{name} is {value:g} {unit}: nothing can leave it, as {why}")
        found[name] = {"value": round(value, 9), "unit": unit, "source": limit["source"]}
    return found


@dataclass
class Check:
    """One quantity of one role, its limit, and what became of it."""

    key: str
    role: str
    what: str
    unit: str
    limit: float
    source: str
    below: bool = False
    #: Whether it holds one part against what it should have given, and so says where to look.
    points: bool = False
    left_at: int | None = None
    worst: float | None = None

    def see(self, at_ms: int, value: float) -> None:
        """Take the value of one millisecond."""
        if self.worst is None or (value < self.worst if self.below else value > self.worst):
            self.worst = value
        beyond = value < self.limit if self.below else value > self.limit
        if beyond and self.left_at is None:
            self.left_at = at_ms

    def told(self) -> dict[str, Any]:
        """As the answer has it."""
        return {
            "key": self.key,
            "role": self.role,
            "what": self.what,
            "points": self.points,
            "limit": {"value": self.limit, "unit": self.unit, "source": self.source},
            "worst": None if self.worst is None else {"value": self.worst, "unit": self.unit},
            "left_its_limit_after_let_go": (
                None if self.left_at is None else {"value": self.left_at / 1000, "unit": "s"}
            ),
        }


@dataclass
class Slope:
    """How much of what a part should give it gives: 1 as it should, 0 nothing, -1 turned round.

    With ``level`` a steady error of the part is no part of it.
    """

    enough: float
    level: bool = True
    n: int = 0
    sums: list[float] = field(default_factory=lambda: [0.0] * 4)

    def see(self, true: float, given: float) -> float | None:
        """Take one millisecond; the share so far, once enough was seen to say it."""
        self.n += 1
        for at, value in enumerate((true, given, true * true, true * given)):
            self.sums[at] += value
        x, y, xx, xy = self.sums
        if self.level:
            xx, xy = xx - x * x / self.n, xy - x * y / self.n
        return xy / xx if xx / 1000 >= self.enough else None


@dataclass
class Still:
    """How far the truth has moved since the part's reading last did."""

    held: Any = None
    low: Any = None
    high: Any = None

    def see(self, true: Any, given: Any) -> float:
        """Take one millisecond."""
        now = np.asarray(true)
        if self.held is None or given != self.held:
            self.held, self.low, self.high = given, now, now
        self.low, self.high = np.minimum(self.low, now), np.maximum(self.high, now)
        return float(np.max(self.high - self.low))


def _off(share: float) -> float:
    """How far a share is from the whole, in percent."""
    return 100 * abs(share - 1)


class Traces:
    """The traces of one run, fed its rows one by one (:data:`loop.ROW_UNITS`)."""

    def __init__(
        self, robot: Robot, channel: dict[str, str], limits: dict[str, dict[str, Any]]
    ) -> None:
        """Hold a run of ``robot``, each side on its driver ``channel``, to ``limits``."""
        self.channel = channel
        self.says = says = robot.firmware
        self.axes = robot.imu_axes
        #: As its mounting has them: a board a little off level in its seat is not turned round.
        self.mounted = robot.imu_mounted
        #: The sensor's axes on the robot as the firmware takes them.
        self.taken = robot.imu_mounted if says.mounting is None else says.mounting
        self.checks: dict[str, Check] = {}
        #: The limits this run would be held to and the case does not give.
        self.no_limit: set[str] = set()

        def check(key: str, role: str, what: str, name: str, **more: bool) -> None:
            if name not in limits:
                self.no_limit.add(name)
                return
            limit = limits[name]
            self.checks[key] = Check(
                key, role, what, limit["unit"], limit["value"], limit["source"], **more
            )

        def never(key: str, role: str, what: str, points: bool = False) -> None:
            self.checks[key] = Check(
                key, role, what, "1", 0.0, "ours: it must not happen at all", points=points
            )

        for side in SIDES:
            if says.counts:
                check(f"count {side}", SIGNALS, f"the firmware's count of the {side} wheel, "
                      "against how far it turned", "count_difference", points=True)  # fmt: skip
            if says.drives_forward:
                never(f"drive {side}", SIGNALS, f"the {side} motor turned the other way than the "
                      "firmware meant", points=True)  # fmt: skip
            check(f"motor {side}", ELECTRICAL, f"the {side} motor's current, against what it "
                  "should take", "part_off_by", points=True)  # fmt: skip
        if says.mounting is not None:
            check("mounting", SIGNALS, "the way the sensor board sits, against the way the "
                  "firmware takes it", "sensor_difference", points=True)  # fmt: skip
        for name in ENOUGH:
            if name == "current":
                continue
            check(f"{name} share", SIGNALS, f"the sensor's {name}, against the body's own",
                  "part_off_by", points=True)  # fmt: skip
            never(f"{name} stuck", SIGNALS, f"the sensor's {name} did not change while the body "
                  "moved", points=True)  # fmt: skip
        check("gravity", SIGNALS, "the pull the sensor feels while held still, against "
              "gravity", "part_off_by", points=True)  # fmt: skip
        if says.update_period is not None:
            check("update", SIGNALS, "how late a reading of the sensor came", "update_late")
        never("reset", SIGNALS, "the chip reset itself")
        if says.self_check:
            never("self-check", SIGNALS, "the firmware's own self-check failed")
        check("current mean", ELECTRICAL, "a motor's current, over a second",
              "motor_current_for_a_second")  # fmt: skip
        check("current peak", ELECTRICAL, "a motor's current, at any moment", "motor_current_peak")
        check("fuse", ELECTRICAL, "the pack's current, over a second", "pack_current_for_a_second")
        check("pack", ELECTRICAL, "the pack's voltage, over a second", "pack_voltage_least",
              below=True, points=True)  # fmt: skip
        check("tilt", CONTROL, "the tilt, against the upright one wanted", "tilt")
        check("drift", CONTROL, f"how fast it moved away in its last {END_S:g} seconds", "drift")
        check("turned", CONTROL, "how far it turned from the way it was put", "turned")
        check("rocking", CONTROL, f"how far it rocked in its last {END_S:g} seconds", "rocking")
        check("uneven", CONTROL, "how much harder one motor worked than the other",
              "uneven_motors")  # fmt: skip
        never("contact", MECHANICAL, "the body touched the floor")
        check("force", MECHANICAL, "the floor's force on the body", "floor_force")

        self.series: dict[str, list[Any]] = {
            name: []
            for name in ("t", "tilt", "moved", "turned", "current_left", "current_right",
                         "pack", "floor_force", "count_left", "count_right", "rolled_left",
                         "rolled_right", "motors_on")
        }  # fmt: skip
        # The furthest these went since the last point kept: a blow is over within milliseconds.
        self._furthest: dict[str, float] = {}
        self._from: dict[str, Any] | None = None
        self._start = 0
        self._second: deque[list[float]] = deque(maxlen=1000)
        self._sums = [0.0] * 4
        self._read_at: tuple[int, int] | None = None
        self._slopes = {
            "turning rate": Slope(ENOUGH["turning rate"]),
            "acceleration": Slope(ENOUGH["acceleration"]),
            **{side: Slope(ENOUGH["current"], level=False) for side in SIDES},
        }
        self._still = {name: Still() for name in STUCK}
        self._end: deque[tuple[float, float, float]] = deque(maxlen=round(END_S * 1000))
        self._work = [0.0, 0.0]
        #: How long it stood before it went down, was laid down or leant too far; None: it stands.
        self._stood_ms = 0
        self._down = False
        self._at = 0

    def _see(self, key: str, at_ms: int, value: float) -> None:
        if key in self.checks:
            self.checks[key].see(at_ms, value)

    def add(self, row: dict[str, Any]) -> None:
        """Take one millisecond's row; of those before the robot is let go, only its sensor."""
        if not row["released"]:
            given = float(np.linalg.norm(row["accel_g"]["given"]))
            self._see("gravity", 0, _off(given / float(np.linalg.norm(row["accel_g"]["true"]))))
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
        self._at = at = now - self._start
        self._down = self._down or bool(
            row["laid"] or row["touching"] or abs(row["tilt"]) > STANDING_DEG
        )
        self._firmware(at, row, counts, told)
        self._sensor(at, row)
        self._power(at, row)
        self._body(at, row)
        now_at = {f"current_{s}": c for s, c in zip(SIDES, row["current"], strict=True)}
        now_at |= {"floor_force": row["floor_force"], "pack": row["pack"]}
        for name, value in now_at.items():
            known = self._furthest.setdefault(name, value)
            # The pack's worst is its least, the others' how far they are from none.
            if value < known if name == "pack" else abs(value) > abs(known):
                self._furthest[name] = value
        if (at - 1) % EVERY_MS == 0:
            self._keep(at, row, counts)
            self._furthest = {}

    def _power(self, at: int, row: dict[str, Any]) -> None:
        # Over the last second, a time before the robot was let go counting as no current.
        flows = [*map(abs, row["current"]), row["drawn"], row["pack"]]
        if len(self._second) == self._second.maxlen:
            self._sums = [s - old for s, old in zip(self._sums, self._second[0], strict=True)]
        self._second.append(flows)
        self._sums = [s + new for s, new in zip(self._sums, flows, strict=True)]
        self._see("current mean", at, max(self._sums[:2]) / 1000)
        self._see("current peak", at, max(flows[:2]))
        self._see("fuse", at, self._sums[2] / 1000)
        if len(self._second) == self._second.maxlen:
            self._see("pack", at, self._sums[3] / 1000)
        for side, true, given in zip(SIDES, row["asked_current"], row["current"], strict=True):
            share = self._slopes[side].see(true, given)
            if share is not None:
                self._see(f"motor {side}", at, _off(share))

    def _body(self, at: int, row: dict[str, Any]) -> None:
        # A hand that lays the robot down tilts it and puts it on the floor: neither is its own.
        if not row["laid"]:
            self._see("tilt", at, abs(row["tilt"]))
            self._see("contact", at, float(bool(row["touching"])))
        self._see("force", at, row["floor_force"])
        if self._down:
            return
        self._stood_ms = at
        self._see("turned", at, abs(row["turned"]))
        self._end.append((row["x"], row["y"], row["tilt"]))
        for n, side in enumerate(SIDES):
            self._work[n] += abs(row["applied"][side]) / 1000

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
        self._see("reset", at, float(row["resets"] - self._from["resets"]))
        if self.says.self_check:
            self._see("self-check", at, float(told[self.says.self_check[0]]))
        if self.says.update_period is not None:
            reads = row["imu_reads"]
            if self._read_at is None or self._read_at[0] != reads:
                self._read_at = (reads, at)
            self._see("update", at, max(0.0, at - self._read_at[1] - self.says.update_period * 1e3))

    def _sensor(self, at: int, row: dict[str, Any]) -> None:
        # The angle the board would have to be turned by to sit as the firmware takes it.
        half = (float(np.trace(self.taken.T @ self.mounted)) - 1) / 2
        self._see("mounting", at, math.degrees(math.acos(max(-1.0, min(1.0, half)))))
        # The turning rate about the wheels' axis and the acceleration along the robot.
        for name, kind, axis in (("turning rate", "gyro_dps", 1), ("acceleration", "accel_g", 0)):
            true, given = row[kind]["true"], row[kind]["given"]
            share = self._slopes[name].see(
                float(self.axes[:, axis] @ np.asarray(true)),
                float(self.taken[:, axis] @ np.asarray(given)),
            )
            if share is not None:
                self._see(f"{name} share", at, _off(share))
            moved = self._still[name].see(true, given)
            self._see(f"{name} stuck", at, float(moved > STUCK[name]))

    def _keep(self, at: int, row: dict[str, Any], counts: dict[str, int]) -> None:
        assert self._from is not None
        kept = {
            "t": at / 1000,
            "tilt": row["tilt"],
            "moved": math.hypot(row["x"], row["y"]),
            "turned": row["turned"],
            **self._furthest,
            "motors_on": any(
                share["standby"] + share["off"] < 1 for share in row["driver"].values()
            ),
        }
        for side in SIDES:
            kept[f"rolled_{side}"] = row["rolled"][side] - self._from["rolled"][side]
            kept[f"count_{side}"] = (
                counts[side] - self._from["counts"][side] if side in counts else None
            )
        for name, value in kept.items():
            self.series[name].append(round(value, 4) if isinstance(value, float) else value)

    def _stood(self) -> dict[str, Any]:
        """How the robot stood, for as long as it did, held to its limits; the numbers."""
        found: dict[str, Any] = {"drift": None, "rocking": None, "work": None}
        if self._stood_ms >= WORKED_S * 1000:
            work = [w / (self._stood_ms / 1000) for w in self._work]
            found["work"] = {
                side: {"value": w, "unit": "1"} for side, w in zip(SIDES, work, strict=True)
            }
            if max(work) > WORKING:
                self._see(
                    "uneven", self._stood_ms, max(work) / max(min(work), WORK_FLOOR * max(work))
                )
        if not self._down and len(self._end) == self._end.maxlen:
            (x0, y0, _), (x1, y1, _) = self._end[0], self._end[-1]
            drift = math.hypot(x1 - x0, y1 - y0) / END_S
            tilts = [tilt for _, _, tilt in self._end]
            rocking = max(tilts) - min(tilts)
            self._see("drift", self._at, drift)
            self._see("rocking", self._at, rocking)
            found |= {
                "drift": {"value": drift, "unit": "m/s"},
                "rocking": {"value": rocking, "unit": "deg"},
            }
        return found

    def found(self) -> dict[str, Any]:
        """How the robot stood, each check, and those that left their limit, the first first.

        ``no_limit`` names the limits that are missing: nobody looked at what they would judge.
        """
        stood = self._stood()
        left = [check for check in self.checks.values() if check.left_at is not None]
        left.sort(key=lambda c: (c.left_at, ROLES.index(c.role)))
        return {
            "stood": stood,
            "checks": [check.told() for check in self.checks.values()],
            "left": [check.told() for check in left],
            "no_limit": sorted(self.no_limit),
        }
