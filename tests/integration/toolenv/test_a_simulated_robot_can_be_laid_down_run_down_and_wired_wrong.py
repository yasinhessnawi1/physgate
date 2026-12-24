"""What a scenario does to the robot besides pushing it, on a board that plays its answers."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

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
    found, rows, _ = play(tmp_path, write_robot(tmp_path), [(1500, ASLEEP)], asked)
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


def test_a_robot_is_started_from_its_feet_by_a_hand_that_lets_go_when_the_motors_run(
    tmp_path: Path,
) -> None:
    lift = "lift=loop.Lift(math.radians(-32), 0.5, 0.5, 0.3)"
    woken = [(0, ASLEEP), (900, {"a": {"brake": 1}, "b": {"brake": 1}})]
    found, rows, given = play(
        tmp_path, write_robot(tmp_path), woken, f"seconds=2.2, {lift}"
    )  # fmt: skip
    # The motors run from 0.9 s on, and the hand is done at 1.3 s.
    assert found["let_go_after_power_on"]["value"] == pytest.approx(1.3, abs=0.002)
    assert found["asked"]["lifted"]["rests_at"]["value"] == pytest.approx(-32)
    still, turning, up = (given[step] for step in (400, 750, 1290))
    assert still["accel_g"][0] / still["accel_g"][2] == pytest.approx(
        math.tan(math.radians(32)), rel=0.1
    )
    assert abs(still["gyro_dps"][1]) < 1 < 40 < abs(turning["gyro_dps"][1]) < 200
    let_go = next(row for row in rows if row["released"])
    assert abs(up["accel_g"][0]) < 0.05 and abs(let_go["tilt"]) < 1
    assert let_go["x"] == pytest.approx(0, abs=1e-3), "its way counts from the letting go"
    never, _, _ = play(tmp_path / "b", write_robot(tmp_path / "b"), [(0, ASLEEP)],
                       f"seconds=1, {lift}")  # fmt: skip
    assert never["let_go_after_power_on"] is None and never["outcome"]["value"] == "not decided"
    late, _, _ = play(tmp_path / "c", write_robot(tmp_path / "c"), [(0, ASLEEP), (1600, FREE)],
                      f"seconds=1, {lift}".replace("0.3)", "0.1)"))  # fmt: skip
    assert late["let_go_after_power_on"] is None or late["let_go_after_power_on"]["value"] > 1.6


def test_a_run_can_stop_a_while_after_the_fall(tmp_path: Path) -> None:
    asked = "seconds=8, tilt=0.1, stop_after_fall=0.25"
    found, rows, _ = play(tmp_path, write_robot(tmp_path), [(5, FREE)], asked)
    assert found["outcome"]["value"] == "fell"
    first = next(i for i, row in enumerate(rows) if row["touching"])
    assert len(rows) == first + 251


@pytest.mark.parametrize(
    ("fault", "side", "leads"),
    [
        ("left motor's leads exchanged", "left", ("/L_RED", "/L_BLACK")),
        ("right motor's leads exchanged", "right", ("/R_RED", "/R_BLACK")),
        ("left encoder's leads exchanged", "left", ("/L_A", "/L_B")),
        ("right encoder's leads exchanged", "right", ("/R_A", "/R_B")),
    ],
)
def test_exchanged_leads_are_the_drawing_with_two_leads_exchanged(
    tmp_path: Path, fault: str, side: str, leads: tuple[str, str]
) -> None:
    script = """
import faults
from wiring import read_wiring
robot = read_robot(sys.argv[2])
plain, crossed = (read_wiring(path, robot.motors) for path in sys.argv[3:5])
turned = faults.broken(robot, plain, (sys.argv[5],)).wiring
out([plain == crossed, turned == crossed, plain == read_wiring(sys.argv[3], robot.motors)])
"""
    description, plain = write_robot(tmp_path / "a")
    _, crossed = write_robot(tmp_path / "b", nets=swapped(*leads))
    assert ask(script, description, plain, crossed, fault) == [False, True, True], side


def test_a_turned_sensor_reads_the_tilt_the_other_way(tmp_path: Path) -> None:
    _, _, given = play(
        tmp_path,
        write_robot(tmp_path),
        [],
        'seconds=0.1, tilt=0.1, faults=("sensor board turned half round",)',
    )
    assert given[0]["accel_g"] == pytest.approx([math.sin(0.1), 0, math.cos(0.1)], abs=1e-9)


@pytest.mark.parametrize(
    ("asked", "said"),
    [
        ("seconds=1, pack=(loop.Pack(1.0, 6.0),)", "the change of the pack 1 s after"),
        ("seconds=1, lay=loop.Lay(0.2, 0.5, 0.4, 0.5)", "the hand's letting go 1.1 s after"),
        ("seconds=1, lift=loop.Lift(-0.5, 61, 1, 1)", "leaning still lasts 61 s, not 0 to 60 s"),
        ("seconds=1, lift=loop.Lift(-0.5, 1, math.inf, 1)", "the lift lasts inf s"),
        ("seconds=1, lift=loop.Lift(-0.5, 1, 1, math.nan)", "the steadying lasts nan s"),
        ("seconds=1, lift=loop.Lift(-0.5, 1, 0, 1)", "not lifted in no time at all"),
        # The bound on a run holds for all of it.
        ("seconds=599, lift=loop.Lift(-0.5, 1, 1, 1)", "at most 600.0 s, its lift included"),
        ("seconds=601", "at most 600.0 s"),
        ('seconds=1, faults=("middle motor",)', "middle motor is not one of accelerometer dead"),
    ],
)
def test_what_cannot_be_done_to_it_is_refused(tmp_path: Path, asked: str, said: str) -> None:
    found, _, _ = play(tmp_path, write_robot(tmp_path), [], asked)
    assert said in found["refused"]


DRIVES = [(20, {"a": {"forward": 0.2}, "b": {"reverse": 0.2}})]


def test_a_broken_part_gives_what_such_a_part_gives(tmp_path: Path) -> None:
    def broken(*names: str, asked: str = "seconds=0.6, tilt=0.05") -> tuple[list[Any], list[Any]]:
        where = tmp_path / "".join(filter(str.isalnum, "".join(names) or "none"))
        _, rows, given = play(where, write_robot(where), DRIVES, f"{asked}, faults={names!r}")
        return rows, given

    rows, given = broken()
    turns = given[-1]["gyro_dps"][1]
    assert abs(turns) > 5 and rows[-1]["current"][0] == pytest.approx(rows[-1]["asked_current"][0])
    for how, size in (("dead", 0), ("the wrong way round", -1), ("at half its scale", 0.5)):
        rows, given = broken(f"gyroscope {how}")
        true = rows[-1]["gyro_dps"]["true"]
        assert given[-1]["gyro_dps"][1] == pytest.approx(size * true[1], abs=1e-9)
        rows, given = broken(f"accelerometer {how}")
        true = rows[-1]["accel_g"]["true"]
        assert given[-1]["accel_g"][0] == pytest.approx(size * true[0], abs=1e-9)
    _, given = broken("accelerometer stuck")
    assert len({tuple(one["accel_g"]) for one in given}) == 1 and given[0]["accel_g"][2] > 0.9
    rows, given = broken("gyroscope off by -5 degrees/s")
    assert given[-1]["gyro_dps"][1] == pytest.approx(rows[-1]["gyro_dps"]["true"][1] - 5)
    for how, share in (("open", 0), ("at a quarter of its strength", 0.25)):
        rows, _ = broken(f"left motor {how}")
        for row in rows[25:]:
            assert row["current"][0] == pytest.approx(share * row["asked_current"][0], abs=1e-9)
            assert row["current"][1] == pytest.approx(row["asked_current"][1])
    rows, given = broken("left encoder counting one in 4")
    assert given[-1]["counts"]["left"] == rows[-2]["counts"]["left"] // 4
    assert given[-1]["counts"]["right"] == rows[-2]["counts"]["right"] != 0
    _, given = broken("battery at 6.8 V")
    assert given[0]["analog_v"]["pack"] <= 6.8 / 3


def test_a_heavier_body_is_the_robot_s_and_what_is_given_stays_as_it_was(tmp_path: Path) -> None:
    script = """
import faults
from wiring import read_wiring
robot = read_robot(sys.argv[2])
wires = read_wiring(sys.argv[3], robot.motors)
heavy = faults.broken(robot, wires, ("body half as heavy again",)).robot
loose = {name: faults.broken(robot, wires, (name,)).wiring["setup"]["encoders"]["left"]
         for name in ("left encoder dead", "left encoder's yellow wire loose",
                      "left encoder's white wire loose", "the two encoders exchanged")}
out([heavy.body_mass / robot.body_mass, [*loose.values()], wires["setup"]["encoders"]])
"""
    share, loose, whole = ask(script, *write_robot(tmp_path))
    assert share == pytest.approx(1.5)
    left = whole["left"]
    assert loose == [{"a": None, "b": None}, {**left, "a": None}, {**left, "b": None},
                     whole["right"]]  # fmt: skip
