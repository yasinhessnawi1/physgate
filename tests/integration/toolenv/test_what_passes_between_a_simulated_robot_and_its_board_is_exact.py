"""What the board is given and what the robot is given back, each held to its own rule.

The board plays its answers, so each quantity is seen on its own: a firmware that balances would
hide a brake that does not brake, a pack that does not sag or a push of the wrong kind.
"""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import pytest
from robot_fixture import ROBOT, assumed, swapped, write_robot
from robotsim_rig import ask, play

pytestmark = pytest.mark.integration

G = 9.80665
FREE = {"a": {"off": 1}, "b": {"off": 1}}
FORWARD = {"a": {"forward": 0.4}, "b": {"reverse": 0.4}}


def test_a_braked_motor_is_a_closed_circuit_and_a_free_one_is_open(tmp_path: Path) -> None:
    for name, last in (("braked", {"a": {"brake": 1}, "b": {"brake": 1}}), ("free", FREE)):
        where = tmp_path / name
        _, rows, _ = play(where, write_robot(where), [(0, FORWARD), (60, last)], "seconds=0.1")
        after = rows[70]
        assert abs(after["shaft_rate"][0]) > 1, "the motor must turn for its brake to matter"
        # Shorted, the winding carries its back-EMF over its and the driver's resistance.
        expected = -0.5 * after["shaft_rate"][0] / 7.0 if name == "braked" else 0.0
        assert after["current"][0] == pytest.approx(expected, rel=0.05, abs=1e-9)


def test_a_motor_with_its_leads_exchanged_turns_the_other_way(tmp_path: Path) -> None:
    rates = []
    for name, nets in (("a", None), ("b", swapped("/L_RED", "/L_BLACK"))):
        where = tmp_path / name
        _, rows, _ = play(where, write_robot(where, nets=nets), [(0, FORWARD)], "seconds=0.03")
        rates.append(rows[-1]["shaft_rate"])
    assert rates[0][0] > 1 and rates[0][1] > 1
    assert rates[1][0] < -1 and rates[1][1] > 1


def test_nothing_is_simulated_after_the_board_s_evidence_ends(tmp_path: Path) -> None:
    ended = [(50, {"ended": "adc_input"})]
    found, rows, given = play(tmp_path, write_robot(tmp_path), ended, "seconds=0.2", goes_on=True)
    assert len(rows) == len(given) == 51
    assert found["simulated_time"]["value"] == 0.051
    assert "adc_input" in found["outcome"]["reason"]


def test_a_driver_put_to_sleep_on_the_way_is_reported_though_it_wakes(tmp_path: Path) -> None:
    asleep = {"a": {"standby": 1}, "b": {"standby": 1}}
    awake = {"a": {"brake": 1}, "b": {"brake": 1}}
    changes = [(700, asleep), (800, awake)]
    found, _, _ = play(tmp_path, write_robot(tmp_path), changes, "seconds=1.5")
    assert found["driver_first_put_to_sleep"] == {"value": 0.7, "unit": "s"}
    assert found["outcome"]["value"] == "stood"


def test_the_firmware_measures_the_pack_as_it_sags(tmp_path: Path) -> None:
    robot = copy.deepcopy(ROBOT)
    robot["battery"]["resistance"]["value"] = 0.5
    _, rows, given = play(tmp_path, write_robot(tmp_path, robot), [(0, FORWARD)], "seconds=0.05")
    for row, after in zip(rows, given[1:], strict=False):
        assert after["analog_v"]["pack"] == pytest.approx(row["pack"] / 3)
    assert min(row["pack"] for row in rows) < 7.3, "it must sag for this to say anything"


def test_the_largest_tilt_is_the_largest_either_way(tmp_path: Path) -> None:
    found, rows, _ = play(
        tmp_path, write_robot(tmp_path), [(0, FREE), (1, {"a": {"brake": 1}, "b": {"brake": 1}})],
        "seconds=0.3, tilt=-0.1",
    )  # fmt: skip
    assert max(row["tilt"] for row in rows) < 0
    assert found["largest_tilt"]["value"] == pytest.approx(max(abs(r["tilt"]) for r in rows))
    assert found["largest_tilt"]["value"] > 6


@pytest.mark.parametrize("tilt_only", [False, True])
def test_a_push_moves_the_whole_robot_and_a_spin_its_tilt_alone(
    tmp_path: Path, tilt_only: bool
) -> None:
    asked = f"seconds=0.2, pushes=(loop.Push(0.1, 1.0, {tilt_only}),)"
    _, rows, _ = play(tmp_path, write_robot(tmp_path), [(0, {"a": {"off": 0.9, "brake": 0.1}})],
                      asked)  # fmt: skip
    before, after = rows[98], rows[103]
    turned = math.radians(after["tilt_rate"] - before["tilt_rate"])
    assert turned == pytest.approx(1.0, rel=0.1)
    # The wheels' rate over the ground is the shaft's in the body and the body's own together.
    rolled = [row["shaft_rate"][0] + math.radians(row["tilt_rate"]) for row in (before, after)]
    if tilt_only:
        assert abs(rolled[1] - rolled[0]) < 0.2
    else:
        assert rolled[1] - rolled[0] > 0.8


def test_the_sensor_s_zero_level_is_read_held_and_free(tmp_path: Path) -> None:
    robot = copy.deepcopy(ROBOT)
    robot["imu"]["accel_zero"] = {"x": assumed(G / 10, "m/s**2", -1, 1)}
    given = {}
    for name, one in (("plain", None), ("off", robot)):
        where = tmp_path / name
        _, _, given[name] = play(where, write_robot(where, one), [], "seconds=0.02, tilt=0.05")
    for step in (0, 5, 15):  # the first held, the others let go
        plain, off = (given[name][step]["accel_g"] for name in ("plain", "off"))
        assert off[0] - plain[0] == pytest.approx(0.1, abs=1e-9)
        assert off[1:] == pytest.approx(plain[1:], abs=1e-9)


def test_rolling_is_resisted_by_the_coefficient_times_the_wheel_s_radius(tmp_path: Path) -> None:
    robot: dict[str, Any] = copy.deepcopy(ROBOT)
    robot["wheels"]["rolling_resistance"]["value"] = 0.05
    script = """
machine = Machine(read_robot(sys.argv[2]))
for at in machine.shaft_rate:
    machine.data.qvel[at] = 10.0
machine.data.qvel[0] = 10.0 * machine.robot.wheel_radius
machine.settled()
speed = []
for _ in range(100):
    machine.advance(FREE, FREE)
    speed.append(float(machine.data.qvel[0]))
matrix, _ = machine.robot.pendulum()
out([speed[29], speed[89], float(matrix[0, 0]), float(matrix[0, 1]), float(matrix[1, 1])])
"""
    first, last, rolling, both, tilting = ask(script, write_robot(tmp_path, robot)[0])
    # Past the first jolt on the soft floor. Upright and free, a moment -c m g r on the wheels
    # alone turns wheels and body together.
    moment = 0.05 * 0.66 * G * 0.04
    slowed = moment * tilting / (rolling * tilting - both * both) * 0.04
    assert (first - last) / 0.060 == pytest.approx(slowed, rel=0.1)
