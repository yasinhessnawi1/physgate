"""What a scenario does to the robot besides pushing it, on a board that plays its answers."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import pytest
from robot_fixture import NETS, ROBOT, said, swapped, write_robot
from robotsim_rig import ask, play

pytestmark = pytest.mark.integration

G = 9.80665
FREE = {"a": {"off": 1}, "b": {"off": 1}}
ASLEEP: dict[str, Any] = {"a": {"standby": 1}, "b": {"standby": 1}}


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
    assert said in found.get("refused", "it was not refused")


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


HAND = "lift=loop.Lift(math.radians(-32), 0.5, 0.5, 0.5)"
#: Both wheels forward, and both motors the same way round, which turns the robot on the spot.
FORWARD: dict[str, Any] = {"a": {"forward": 0.4}, "b": {"reverse": 0.4}}
SPIN: dict[str, Any] = {"a": {"forward": 0.4}, "b": {"forward": 0.4}}
AWAKE: dict[str, Any] = {"a": {"off": 1}, "b": {"off": 1}}


def test_the_time_in_the_hand_is_recorded_from_power_on(tmp_path: Path) -> None:
    """Motors that run in the hand and stop before it opens did run, and the run says so."""
    changes = [(0, ASLEEP), (900, FORWARD), (1200, ASLEEP)]
    found, rows, _ = play(tmp_path, write_robot(tmp_path), changes, f"seconds=1, {HAND}")
    hand = found["in_the_hand"]
    assert found["let_go_after_power_on"] is None and found["outcome"]["value"] == "not decided"
    assert hand["motors_first_acted_after_power_on"] == {"value": 0.9, "unit": "s"}
    assert len(hand["motors_stopped"]) == 1
    stop = hand["motors_stopped"][0]
    assert stop["after_power_on"] == {"value": 1.2, "unit": "s"}
    ran = rows[900:1200]
    fastest = max(abs(rate) for row in rows[900:] for rate in row["shaft_rate"])
    assert hand["fastest_wheel"]["value"] == pytest.approx(fastest / (2 * math.pi), rel=1e-9)
    assert hand["fastest_wheel"]["unit"] == "turns/s" and fastest > 2
    assert hand["fastest_wheel"]["value"] > abs(ran[0]["shaft_rate"][0]) / (2 * math.pi)
    assert hand["moved"]["value"] > 0.005 and abs(hand["turned"]["value"]) < 1
    assert "never drove or held" not in found["outcome"]["reason"]
    assert "its motors ran in the hand from 0.900 s after power-on" in found["outcome"]["reason"]
    assert "were off when the hand was to let go" in found["outcome"]["reason"]


def test_never_drove_is_said_only_of_motors_that_never_did(tmp_path: Path) -> None:
    never, _, _ = play(tmp_path / "a", write_robot(tmp_path / "a"), [(0, ASLEEP)],
                       f"seconds=1, {HAND}")  # fmt: skip
    assert "never drove or held a motor" in never["outcome"]["reason"]
    assert never["in_the_hand"] == {
        "motors_first_acted_after_power_on": None, "leant_then": None, "motors_stopped": [],
        "fastest_wheel": None,
        "turned": None, "moved": None, "whole": True,
    }  # fmt: skip
    # A run cut short while they had not acted yet cannot say that they never do.
    ends = [(0, ASLEEP), (1100, {"ended": "adc_input"})]
    cut, _, _ = play(tmp_path / "b", write_robot(tmp_path / "b"), ends, f"seconds=1, {HAND}")
    assert cut["in_the_hand"]["whole"] is False
    assert "never" not in cut["outcome"]["reason"] and "cut short" in cut["outcome"]["reason"]
    # One let go is told of up to there: what its motors do afterwards is no part of it.
    good, _, _ = play(tmp_path / "c", write_robot(tmp_path / "c"),
                      [(0, ASLEEP), (900, {"a": {"brake": 1}, "b": {"brake": 1}}), (1700, ASLEEP)],
                      f"seconds=1, {HAND}")  # fmt: skip
    assert good["let_go_after_power_on"]["value"] == pytest.approx(1.5, abs=0.002)
    assert good["in_the_hand"]["whole"] is True and good["in_the_hand"]["motors_stopped"] == []
    # Held in place until its motors act, a robot has no time in the hand with them running.
    placed, _, _ = play(tmp_path / "d", write_robot(tmp_path / "d"), [(0, ASLEEP), (300, FORWARD)],
                        "seconds=1")  # fmt: skip
    assert placed["in_the_hand"]["motors_first_acted_after_power_on"]["value"] == 0.3
    assert placed["in_the_hand"]["fastest_wheel"]["value"] == 0


def test_how_far_the_robot_turned_in_the_hand_is_counted_past_a_whole_turn(tmp_path: Path) -> None:
    changes = [(0, ASLEEP), (900, SPIN)]
    asked = f"seconds=1, {HAND}".replace("0.5, 0.5, 0.5)", "0.5, 0.5, 3)")
    found, rows, _ = play(tmp_path, write_robot(tmp_path), changes, asked)
    turned = 0.0
    before = rows[899]["heading"]
    for row in rows[900:4001]:
        turned += math.remainder(row["heading"] - before, 360)
        before = row["heading"]
    assert abs(turned) > 400 and found["in_the_hand"]["turned"]["value"] == pytest.approx(
        turned, abs=1
    )
    assert max(abs(row["tilt"]) for row in rows[1100:4000]) < 6, "the hand keeps it upright"


@pytest.mark.parametrize(
    ("also", "why"),
    [
        ({"resets": 1}, "the chip reset itself"),
        ({"watch": {"failed_checks": 1, "ready": 1}}, "the firmware's own self-check failed"),
        ({"watch": {"ready": 0}}, "the firmware gave up on its inertial sensor"),
        ({}, None),
    ],
)
def test_why_the_motors_stopped_in_the_hand_is_the_firmware_s_own_word_or_not_known(
    tmp_path: Path, also: dict[str, Any], why: str | None
) -> None:
    robot = copy.deepcopy(ROBOT)
    robot["firmware"]["sensor_ready"] = said("ready:uint8")
    watch = {"watch": {"ready": 1}}
    changes: list[tuple[int, dict[str, Any]]] = [
        (0, {**ASLEEP, **watch}),
        (900, {**FORWARD, **watch}),
        (1200, {**ASLEEP, **watch, **also}),
    ]
    found, rows, _ = play(tmp_path, write_robot(tmp_path, robot), changes, f"seconds=1, {HAND}")
    assert len(found["in_the_hand"]["motors_stopped"]) == 1
    stop = found["in_the_hand"]["motors_stopped"][0]
    assert stop["why"] == why
    assert stop["leant"]["value"] == pytest.approx(rows[1200]["tilt"], abs=0.5)
    ax, _, az = rows[1200]["accel_g"]["given"]
    assert stop["leant_by_its_sensor"]["value"] == pytest.approx(
        math.degrees(math.atan2(-ax, az)), abs=0.5
    )


def test_a_hand_may_hold_the_robot_off_the_upright_and_against_turning(tmp_path: Path) -> None:
    changes = [(0, ASLEEP), (1100, SPIN)]

    def asked(more: str = "") -> str:
        lift = "math.radians(-32), 0.5, 0.5, 0.5, upright=math.radians(3)"
        return f"seconds=1, lift=loop.Lift({lift}{more})"

    free, rows, _ = play(tmp_path / "a", write_robot(tmp_path / "a"), changes,
                         asked())  # fmt: skip
    assert rows[1090]["tilt"] == pytest.approx(3, abs=0.6)
    assert free["asked"]["lifted"]["held_at"] == {"value": pytest.approx(3), "unit": "deg"}
    firm, _, _ = play(tmp_path / "b", write_robot(tmp_path / "b"), changes,
                      asked(", against_turning=True"))  # fmt: skip
    assert abs(free["in_the_hand"]["turned"]["value"]) > 5 * abs(
        firm["in_the_hand"]["turned"]["value"]
    )


NEVER = """
from verdict import never_acted
out([never_acted(json.loads(one)) for one in sys.argv[2:]])
"""


def test_a_robot_let_go_before_its_motors_are_first_driven_did_not_stay_quiet(
    tmp_path: Path,
) -> None:
    """A driver kept awake is let go of; what its motors do afterwards belongs to the run too."""
    nets = copy.deepcopy(NETS)
    nets["+5V"] = [node for node in nets["+5V"] if node[1] != "STBY"]
    nets["/STBY"] = [("U1", "20", "A2_(D20_PF5_ADC5)_20"), ("U2", "STBY", "STBY_STBY")]
    late, _, _ = play(tmp_path / "a", write_robot(tmp_path / "a", nets=nets),
                      [(0, ASLEEP), (300, AWAKE), (600, FORWARD)], "seconds=1")  # fmt: skip
    assert late["let_go_after_power_on"]["value"] == pytest.approx(0.4, abs=0.002)
    assert late["in_the_hand"]["motors_first_acted_after_power_on"] is None
    assert late["motors_first_acted_after_power_on"] == {"value": 0.6, "unit": "s"}
    asleep, _, _ = play(tmp_path / "b", write_robot(tmp_path / "b", nets=nets), [(0, ASLEEP)],
                        "seconds=1")  # fmt: skip
    cut, _, _ = play(tmp_path / "c", write_robot(tmp_path / "c", nets=nets),
                     [(0, ASLEEP), (500, {"ended": "adc_input"})], "seconds=1")  # fmt: skip
    told = ask(NEVER, *(json.dumps(one) for one in (late, asleep, cut)))
    assert told == [False, True, False]
