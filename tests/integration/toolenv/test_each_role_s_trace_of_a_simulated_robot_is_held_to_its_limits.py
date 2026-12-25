"""One trace per role, its limits, and what leaves them.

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

SIGNALS = "firmware, a sensor or its wiring"
LIMITS = {
    "tilt": stated(30, "deg"),
    "motor_current_for_a_second": stated(1.0, "A"),
    "motor_current_peak": stated(3.0, "A"),
    "pack_current_for_a_second": stated(1.5, "A"),
    "pack_voltage_least": stated(7.0, "V"),
    "floor_force": stated(50, "N"),
    "count_difference": stated(8, "1"),
    "sensor_difference": stated(1, "deg"),
    "drift": stated(0.03, "m/s"),
    "turned": stated(10, "deg"),
    "rocking": stated(5, "deg"),
    "uneven_motors": stated(1.5, "1"),
    "part_off_by": stated(0.2, "1"),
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
        "applied": {"left": 0.0, "right": 0.0}, "y": 0.0, "turned": 0.0,
        "asked_current": [0.0, 0.0],
        "accel_g": {"true": [0.0, 0.0, 1.0], "given": [0.0, 0.0, 1.0]},
        "gyro_dps": {"true": [0.0, 0.0, 0.0], "given": [0.0, 0.0, 0.0]},
        "driver": {"a": quiet, "b": quiet},
        "firmware_says": {"failed_checks": 0, "count_left": 3, "count_right": 5},
    }
    if ms >= 1100:
        exec(sys.argv[4])
    traces.add(row)
out(traces.found())
"""


def _first(where: Path, change: str, setting: str = "{}") -> tuple[Any, list[dict[str, Any]]]:
    """The first trace to leave its limit, and all that did."""
    description, _ = write_robot(where)
    found = ask(FEED, description, json.dumps(LIMITS), change, setting)
    left = found["left"]
    seen = [check for check in found["checks"] if check["left_its_limit_after_let_go"]]
    assert sorted(c["key"] for c in left) == sorted(c["key"] for c in seen)
    return (left[0] if left else None), left


def test_a_quiet_run_leaves_no_limit(tmp_path: Path) -> None:
    first, left = _first(tmp_path, "pass")
    assert first is None and left == []


@pytest.mark.parametrize(
    ("change", "role", "what", "after_s"),
    [
        # Counts up on the left and down on the right are both forward for this firmware.
        ('row["rolled"]["left"] += ms - 1099', SIGNALS, "count of the left", 1.009),
        ('row["firmware_says"]["count_right"] -= 9', SIGNALS, "count of the right",
         1.001),
        ('row["driver"] = {"a": {**quiet, "off": 0, "forward": 1}, "b": quiet}; '
         'row["applied"] = {"left": -0.2, "right": 0.2}', SIGNALS, "left motor turned the other",
         1.001),
        ('row["driver"] = {"a": quiet, "b": {**quiet, "off": 0, "reverse": 1}}; '
         'row["applied"] = {"left": 0.2, "right": -0.2}', SIGNALS, "right motor turned the other",
         1.001),
        ('row["resets"] = 1', SIGNALS, "the chip reset itself", 1.001),
        ('row["firmware_says"]["failed_checks"] = 1', SIGNALS, "self-check", 1.001),
        # The last reading came at the 1000th millisecond; the next is due by the 1005th.
        ('row["imu_reads"] = 220', SIGNALS, "how late", 1.008),
        ('row["current"] = [0.0, -2.0]', "electrical", "current, over a second", 1.501),
        ('row["current"] = [3.1 if ms < 1110 else 0.0, 0.0]', "electrical", "at any moment", 1.001),
        ('row["drawn"] = 1.6', "electrical", "pack's current", 1.934),
        ('row["pack"] = 6.9', "electrical", "pack's voltage", 1.801),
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


def test_the_first_to_leave_its_limit_comes_first_and_a_sensor_turned_round_is_seen(
    tmp_path: Path,
) -> None:
    fall = 'row["tilt"] = (ms - 1099) / 10'
    first, left = _first(tmp_path / "a", fall)
    assert first["role"] == "control" and len(left) == 1
    first, left = _first(tmp_path / "b", fall, '{"imu.mounting": "x back, z up"}')
    assert first["key"] == "mounting" and first["worst"]["value"] == pytest.approx(180)
    assert [check["key"] for check in left] == ["mounting", "tilt"]


def test_traces_that_leave_their_limits_together_are_listed_in_the_roles_order(
    tmp_path: Path,
) -> None:
    together = (
        'row["touching"] = ["front bumper"]; row["tilt"] = -31.0; '
        'row["current"] = [3.1, 0.0]; row["resets"] = 1'
    )
    _, left = _first(tmp_path, together)
    at = left[0]["left_its_limit_after_let_go"]
    first = [check["role"] for check in left if check["left_its_limit_after_let_go"] == at]
    assert first == [SIGNALS, "electrical", "control", "mechanical"]


def test_a_blow_of_a_millisecond_is_in_the_drawn_series_at_its_height(tmp_path: Path) -> None:
    description, _ = write_robot(tmp_path)
    blow = (
        'row["floor_force"] = 140.0 if ms == 1504 else 0.0; row["pack"] -= ms == 1505; '
        'row["current"] = [-2.5 if ms == 1506 else 0.1, 0.0]'
    )
    series = ask(FEED + "out(traces.series)", description, json.dumps(LIMITS), blow, "{}")
    assert max(series["floor_force"]) == 140 and min(series["current_left"]) == -2.5
    assert min(series["pack"]) == pytest.approx(max(series["pack"]) - 1)
    assert series["floor_force"].count(140) == 1, "and in one point only"


SWINGS = "s = math.sin((ms - 1100) / 80)\n"


@pytest.mark.parametrize(
    ("change", "keys"),
    [
        ('row["gyro_dps"] = {"true": [0, 40 * s, 0], "given": [0, 34 * s, 0]}', set()),
        ('row["gyro_dps"] = {"true": [0, 40 * s, 0], "given": [0, 30 * s, 0]}',
         {"turning rate share"}),
        ('row["gyro_dps"] = {"true": [0, 40 * s, 0], "given": [0, -40 * s, 0]}',
         {"turning rate share"}),
        ('row["gyro_dps"] = {"true": [0, 40 * s, 0], "given": [0, 0, 0]}',
         {"turning rate share", "turning rate stuck"}),
        # Turning about an axis the balance does not use, a stuck sensor is stuck all the same.
        ('row["gyro_dps"] = {"true": [0, 0, 40 * s], "given": [0, 0, 0]}', {"turning rate stuck"}),
        ('row["accel_g"] = {"true": [0.1 * s, 0, 1], "given": [0, 0, 1]}',
         {"acceleration share", "acceleration stuck"}),
        ('row["accel_g"] = {"true": [0.1 * s, 0, 1], "given": [-0.1 * s, 0, 1]}',
         {"acceleration share"}),
        # A robot at rest puts its sensor through nothing, so nothing is said of it.
        ('row["accel_g"] = {"true": [0.005 * s, 0, 1], "given": [0, 0, 1]}', set()),
        ('row["asked_current"] = [0.5 * s, 0.5 * s]; row["current"] = [0.5 * s, 0.45 * s]', set()),
        ('row["asked_current"] = [0.5 * s, 0.5 * s]; row["current"] = [0.5 * s, 0.3 * s]',
         {"motor right"}),
        ('row["asked_current"] = [0.5 * s, 0.5 * s]; row["current"] = [0.0, 0.5 * s]',
         {"motor left"}),
    ],
)  # fmt: skip
def test_a_sensor_or_motor_that_gives_too_little_the_wrong_way_or_nothing_new_is_told(
    tmp_path: Path, change: str, keys: set[str]
) -> None:
    _, left = _first(tmp_path, SWINGS + change)
    assert {check["key"] for check in left} == keys
    assert all(check["points"] for check in left)


def test_a_steady_error_of_a_sensor_is_no_wrong_share_of_it(tmp_path: Path) -> None:
    feed = FEED.replace("if ms >= 1100:", "if True:")
    change = SWINGS + 'row["gyro_dps"] = {"true": [0, 40 * s, 0], "given": [0, 40 * s + 5, 0]}'
    description, _ = write_robot(tmp_path)
    assert ask(feed, description, json.dumps(LIMITS), change, "{}")["left"] == []


def test_the_weight_a_held_sensor_gives_is_held_to_gravity(tmp_path: Path) -> None:
    feed = FEED.replace("if ms >= 1100:", "if ms < 100:")
    description, _ = write_robot(tmp_path)
    for given, keys in (("0.5", ["gravity"]), ("0.95", [])):
        change = f'row["accel_g"]["given"] = [0.0, 0.0, {given}]'
        found = ask(feed, description, json.dumps(LIMITS), change, "{}")
        assert [check["key"] for check in found["left"]] == keys


@pytest.mark.parametrize(
    ("change", "keys"),
    [
        ('row["x"] = (ms - 1099) * 2.9e-5', []),
        ('row["x"] = (ms - 1099) * 3.1e-5', ["drift"]),
        ('row["y"] = -(ms - 1099) * 3.1e-5', ["drift"]),
        ('row["turned"] = -(ms - 1099) / 100', ["turned"]),
        ('row["tilt"] = 2.4 * math.sin(ms / 100)', []),
        ('row["tilt"] = 2.6 * math.sin(ms / 100)', ["rocking"]),
        ('row["applied"] = {"left": 0.14, "right": -0.1}', []),
        ('row["applied"] = {"left": 0.1, "right": -0.16}', ["uneven"]),
        ('row["applied"] = {"left": 0.0, "right": -0.16}', ["uneven"]),
        # Motors that hardly work are not compared: a hair of difference is no fault.
        ('row["applied"] = {"left": 0.002, "right": 0.001}', []),
        # Once it is down or in a hand, how it stood is over.
        ('row["x"] = ms / 1000; row["turned"] = 90.0; row["laid"] = True', []),
    ],
)
def test_a_robot_that_stands_and_wanders_turns_rocks_or_strains_one_motor_is_told_so(
    tmp_path: Path, change: str, keys: list[str]
) -> None:
    # Let go a second before the change, so that the last two seconds all have it.
    description, _ = write_robot(tmp_path)
    feed = FEED.replace("range(3000)", "range(3200)")
    found = ask(feed, description, json.dumps(LIMITS), change, "{}")
    assert [check["key"] for check in found["left"]] == keys
    assert not any(check["points"] for check in found["left"])


def test_the_limits_a_case_does_not_give_are_ours_and_say_so(tmp_path: Path) -> None:
    script = """
from quantities import Reader
from traces import read_limits
out(read_limits(json.loads(sys.argv[2]), Reader()))
"""
    found = ask(script, json.dumps({"drift": stated(0.1, "m/s")}))
    assert found["drift"]["value"] == 0.1 and "ours" not in found["drift"]["source"]
    assert {name for name, limit in found.items() if limit["source"].startswith("ours")} == {
        "count_difference", "sensor_difference", "update_late", "turned", "rocking",
        "uneven_motors", "part_off_by",
    }  # fmt: skip


def test_a_limit_the_case_does_not_give_is_named_and_not_passed_over(tmp_path: Path) -> None:
    description, _ = write_robot(tmp_path)
    asked = ("row['floor_force'] = 900.0; row['tilt'] = 80.0", "{}")
    whole = ask(FEED, description, json.dumps(LIMITS), *asked)
    assert whole["no_limit"] == [] and len(whole["left"]) == 2
    none = ask(FEED, description, "{}", *asked)
    assert none["left"] == [] and none["no_limit"] == [
        "floor_force", "motor_current_for_a_second", "motor_current_peak",
        "pack_current_for_a_second", "pack_voltage_least", "tilt",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("name", "value", "unit", "refused"),
    [
        ("pack_voltage_least", 0, "V", True),
        ("pack_voltage_least", 0.1, "V", False),
        ("tilt", 90, "deg", True),
        ("tilt", 89, "deg", False),
        ("sensor_difference", 180, "deg", True),
        ("sensor_difference", 179, "deg", False),
        ("rocking", 60, "deg", True),
        ("rocking", 59, "deg", False),
        ("uneven_motors", 1000, "1", True),
        ("uneven_motors", 999, "1", False),
        ("part_off_by", 1, "1", True),
        ("part_off_by", 0.99, "1", False),
        ("update_late", 600, "s", True),
        ("update_late", 599, "s", False),
        # A limit of nothing on what must stay small is a strict one.
        ("motor_current_peak", 0, "A", False),
        ("floor_force", 0, "N", False),
    ],
)
def test_a_limit_that_nothing_can_leave_is_refused(
    name: str, value: float, unit: str, refused: bool
) -> None:
    script = """
from quantities import Reader
from traces import read_limits
try:
    out(read_limits(json.loads(sys.argv[2]), Reader()) and None)
except RobotError as error:
    out(str(error))
"""
    told = ask(script, json.dumps({name: stated(value, unit)}))
    assert (told is not None) is refused
    assert not refused or f"limits.{name}" in told and "nothing can leave it" in told


def test_a_count_follows_its_wheel_the_way_the_firmware_counts_it(tmp_path: Path) -> None:
    # This firmware counts the left wheel up and the right one down as the robot rolls forward.
    rolls = (
        "n = ms - 1099; row['rolled'] = {'left': 40.0 + n, 'right': 40.0 + n}; "
        "row['firmware_says'].update(count_left=3 + n, count_right=5 - n)"
    )
    assert _first(tmp_path / "a", rolls) == (None, [])
    first, _ = _first(tmp_path / "b", rolls.replace("5 - n", "5 + n"))
    assert "count of the right wheel" in first["what"]


def test_a_robot_laid_down_by_hand_is_not_blamed_for_its_tilt_or_the_floor(tmp_path: Path) -> None:
    laid = 'row["touching"] = ["front bumper"]; row["laid"] = True; row["tilt"] = 34.0'
    first, _ = _first(tmp_path, laid)
    assert first is None
