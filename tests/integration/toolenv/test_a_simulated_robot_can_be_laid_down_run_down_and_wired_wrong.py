"""What a scenario does to the robot besides pushing it, on a board that plays its answers."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from robot_fixture import swapped, write_robot
from robotsim_rig import ask, play

pytestmark = pytest.mark.integration

G = 9.80665
FREE = {"a": {"off": 1}, "b": {"off": 1}}
ASLEEP = {"a": {"standby": 1}, "b": {"standby": 1}}


def test_a_pack_that_runs_down_reaches_the_firmware_s_pin_and_the_motors(tmp_path: Path) -> None:
    drives = [(300, {"a": {"forward": 0.1}, "b": {"reverse": 0.1}})]
    found, rows, given = play(
        tmp_path, write_robot(tmp_path), drives, "seconds=1, pack=(loop.Pack(0.5, 6.0),)"
    )
    # The divider puts a third of the pack on the pin; 0.1 ohm carries the current drawn.
    before, after = given[400]["analog_v"]["pack"], given[700]["analog_v"]["pack"]
    assert before == pytest.approx(7.4 / 3, abs=0.01)
    assert after == pytest.approx(6.0 / 3, abs=0.01) and after < 2.0
    assert rows[700]["pack"] == pytest.approx(6.0 - 0.1 * rows[700]["drawn"], abs=1e-6)
    assert found["asked"]["pack"][0]["given"] is True


def test_a_robot_laid_down_by_hand_rests_there_and_is_not_called_fallen(tmp_path: Path) -> None:
    asked = "seconds=2.5, lay=loop.Lay(0.2, math.radians(32), 0.4, 0.3)"
    found, rows, _ = play(tmp_path, write_robot(tmp_path), [(1500, FREE)], asked)
    assert found["outcome"]["value"] == "not decided" and "by hand" in found["outcome"]["reason"]
    assert found["body_first_touched_the_floor"] is None
    held = [row for row in rows if 0.65 < row["t"] < 0.85]
    assert all(abs(row["tilt"] - 32) < 1.5 for row in held)
    last = rows[-1]
    assert last["touching"] == ["front bumper"] and last["laid"]
    # What the bumper carries is the body's weight by the lever from the wheels' axis.
    tilt = math.radians(last["tilt"])
    lever = 0.6 * G * 0.048 * math.sin(tilt)
    expected = lever / (0.060 * math.cos(tilt) - 0.010 * math.sin(tilt))
    assert last["floor_force"] == pytest.approx(expected, rel=0.03)
    assert held[0]["floor_force"] >= 0 and rows[10]["floor_force"] == 0
    assert found["motors_at_the_end"] == "off"
    assert found["motors_last_went_off"]["value"] == pytest.approx(1.5, abs=0.002)
    assert found["asked"]["laid_down"]["on_the_floor_in_the_hand"] is True
    # Held short of the floor and let go, it was never laid on it, though it falls there after.
    short, _, _ = play(tmp_path / "c", write_robot(tmp_path / "c"), [(700, FREE)],
                       asked.replace("radians(32)", "radians(20)"))  # fmt: skip
    assert short["asked"]["laid_down"]["on_the_floor_in_the_hand"] is False
    awake, _, _ = play(tmp_path / "b", write_robot(tmp_path / "b"), [], asked)
    assert awake["motors_at_the_end"] == "on" and awake["motors_last_went_off"] is None


def test_a_run_can_stop_a_while_after_the_fall(tmp_path: Path) -> None:
    asked = "seconds=8, tilt=0.1, stop_after_fall=0.25"
    found, rows, _ = play(tmp_path, write_robot(tmp_path), [(5, FREE)], asked)
    assert found["outcome"]["value"] == "fell"
    first = next(i for i, row in enumerate(rows) if row["touching"])
    assert len(rows) == first + 251


@pytest.mark.parametrize(
    ("flip", "side", "leads"),
    [
        ("left motor", "left", ("/L_RED", "/L_BLACK")),
        ("right motor", "right", ("/R_RED", "/R_BLACK")),
        ("left encoder", "left", ("/L_A", "/L_B")),
        ("right encoder", "right", ("/R_A", "/R_B")),
    ],
)
def test_a_flip_is_the_drawing_with_two_leads_exchanged(
    tmp_path: Path, flip: str, side: str, leads: tuple[str, str]
) -> None:
    script = """
import loop
from wiring import read_wiring
robot = read_robot(sys.argv[2])
plain, crossed = (read_wiring(path, robot.motors) for path in sys.argv[3:5])
same, turned = loop.flipped(robot, plain, (sys.argv[5],))
out([plain == crossed, turned == crossed, plain == read_wiring(sys.argv[3], robot.motors)])
"""
    description, plain = write_robot(tmp_path / "a")
    _, crossed = write_robot(tmp_path / "b", nets=swapped(*leads))
    assert ask(script, description, plain, crossed, flip) == [False, True, True], side


def test_a_turned_sensor_reads_the_tilt_the_other_way(tmp_path: Path) -> None:
    _, _, given = play(
        tmp_path, write_robot(tmp_path), [], 'seconds=0.1, tilt=0.1, flips=("sensor",)'
    )
    assert given[0]["accel_g"] == pytest.approx([math.sin(0.1), 0, math.cos(0.1)], abs=1e-9)


@pytest.mark.parametrize(
    ("asked", "said"),
    [
        ("seconds=1, pack=(loop.Pack(1.0, 6.0),)", "the change of the pack 1 s after"),
        ("seconds=1, lay=loop.Lay(0.2, 0.5, 0.4, 0.5)", "the hand's letting go 1.1 s after"),
        ('seconds=1, flips=("middle motor",)', "middle motor is not one of left motor"),
    ],
)
def test_what_cannot_be_done_to_it_is_refused(tmp_path: Path, asked: str, said: str) -> None:
    found, _, _ = play(tmp_path, write_robot(tmp_path), [], asked)
    assert said in found["refused"]
