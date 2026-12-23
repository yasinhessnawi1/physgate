"""One trace per role, its limits, and which role is looked at first.

The rows are written here: a quiet millisecond, changed from some moment on, so that each check
is seen to leave its own limit at the right time and no other's.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from robot_fixture import stated, write_robot
from robotsim_rig import ask

pytestmark = pytest.mark.integration

LIMITS = {
    "tilt": stated(30, "deg"),
    "motor_current_for_a_second": stated(1.0, "A"),
    "motor_current_peak": stated(3.0, "A"),
    "pack_current_for_a_second": stated(1.5, "A"),
    "pack_voltage_least": stated(7.0, "V"),
    "floor_force": stated(50, "N"),
    "count_difference": stated(8, "1"),
    "sensor_difference": stated(1, "deg"),
    "update_late": stated(1, "ms"),
}
FEED = """
from quantities import Reader
from traces import Traces, read_limits
robot = read_robot(sys.argv[2], json.loads(sys.argv[5]))
traces = Traces(robot, {"left": "a", "right": "b"}, read_limits(json.loads(sys.argv[3]), Reader()))
quiet = {"standby": 0, "off": 1, "forward": 0, "reverse": 0, "brake": 0}
for ms in range(3000):
    row = {
        "t": (ms + 1) / 1000, "released": ms >= 100, "laid": False, "tilt": 0.0, "x": 0.0,
        "current": [0.0, 0.0], "drawn": 0.1, "pack": 7.4, "touching": [], "floor_force": 0.0,
        "resets": 0, "imu_reads": ms // 5, "rolled": {"left": 40.0, "right": 40.0},
        "applied": {"left": 0.0, "right": 0.0}, "driver": {"a": quiet, "b": quiet},
        "firmware_says": {"failed_checks": 0, "count_left": 3, "count_right": 5},
    }
    if ms >= 1100:
        exec(sys.argv[4])
    traces.add(row)
out(traces.found())
"""


def _first(where: Path, change: str, setting: str = "{}") -> tuple[Any, list[dict[str, Any]]]:
    description, _ = write_robot(where)
    found = ask(FEED, description, json.dumps(LIMITS), change, setting)
    return found["look_first_at"], [
        check for check in found["checks"] if check["left_its_limit_after_let_go"]
    ]


def test_a_quiet_run_leaves_no_limit(tmp_path: Path) -> None:
    first, left = _first(tmp_path, "pass")
    assert first is None and left == []


@pytest.mark.parametrize(
    ("change", "role", "what", "after_s"),
    [
        # Counts up on the left and down on the right are both forward for this firmware.
        ('row["rolled"]["left"] += ms - 1099', "firmware or wiring", "count of the left", 1.009),
        ('row["firmware_says"]["count_right"] -= 9', "firmware or wiring", "count of the right",
         1.001),
        ('row["driver"] = {"a": {**quiet, "off": 0, "forward": 1}, "b": quiet}; '
         'row["applied"]["left"] = -0.2', "firmware or wiring", "left motor turned the other",
         1.001),
        ('row["driver"] = {"a": quiet, "b": {**quiet, "off": 0, "reverse": 1}}; '
         'row["applied"]["right"] = -0.2', "firmware or wiring", "right motor turned the other",
         1.001),
        ('row["resets"] = 1', "firmware or wiring", "the chip reset itself", 1.001),
        ('row["firmware_says"]["failed_checks"] = 1', "firmware or wiring", "self-check", 1.001),
        # The last reading came at the 1000th millisecond; the next is due by the 1005th.
        ('row["imu_reads"] = 220', "firmware or wiring", "how late", 1.008),
        ('row["current"] = [0.0, -2.0]', "electrical", "current, over a second", 1.501),
        ('row["current"] = [3.1 if ms < 1110 else 0.0, 0.0]', "electrical", "at any moment", 1.001),
        ('row["drawn"] = 1.6', "electrical", "pack's current", 1.934),
        ('row["pack"] = 6.9', "electrical", "pack's voltage", 1.001),
        ('row["tilt"] = -31.0', "control", "the tilt, against", 1.001),
        ('row["touching"] = ["front bumper"]', "mechanical", "touched the floor", 1.001),
        ('row["floor_force"] = 51.0', "mechanical", "force on the body", 1.001),
    ],
)  # fmt: skip
def test_what_leaves_its_limit_names_its_role_and_when(
    tmp_path: Path, change: str, role: str, what: str, after_s: float
) -> None:
    first, left = _first(tmp_path, change)
    assert [check["what"] for check in left] == [first["what"]], "one change, one trace"
    assert first["role"] == role and what in first["what"]
    assert first["left_its_limit_after_let_go"]["value"] == pytest.approx(after_s, abs=0.0021)


def test_the_first_to_leave_its_limit_is_named_and_a_sensor_s_mounting_is_seen(
    tmp_path: Path,
) -> None:
    # Falling a degree in ten milliseconds: turned round, the sensor is a degree out at half one.
    fall = 'row["tilt"] = (ms - 1099) / 10'
    first, left = _first(tmp_path / "a", fall)
    assert first["role"] == "control" and len(left) == 1
    first, left = _first(tmp_path / "b", fall, '{"imu.mounting": "x back, z up"}')
    assert first["role"] == "firmware or wiring" and "reads from its sensor" in first["what"]
    assert {check["role"] for check in left} == {"firmware or wiring", "control"}


def test_a_count_follows_its_wheel_the_way_the_firmware_counts_it(tmp_path: Path) -> None:
    # This firmware counts the left wheel up and the right one down as the robot rolls forward.
    rolls = (
        "n = ms - 1099; row['rolled'] = {'left': 40.0 + n, 'right': 40.0 + n}; "
        "row['firmware_says'].update(count_left=3 + n, count_right=5 - n)"
    )
    assert _first(tmp_path / "a", rolls) == (None, [])
    first, _ = _first(tmp_path / "b", rolls.replace("5 - n", "5 + n"))
    assert "count of the right wheel" in first["what"]


def test_a_robot_laid_down_by_hand_is_not_blamed_for_touching_the_floor(tmp_path: Path) -> None:
    first, _ = _first(tmp_path, 'row["touching"] = ["front bumper"]; row["laid"] = True')
    assert first is None
