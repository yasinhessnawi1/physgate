"""What a run says of the robot, and what it may not say, on a board that plays its answers.

The robot is the tests' own and stands dead upright with its motors shorted, so for a second or
two nothing but the board's answers decides what the run can say of it.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import robotsim_rig
from robot_fixture import ROBOT, assumed, said, write_robot
from robotsim_rig import ask, play

pytestmark = pytest.mark.integration

FREE = {"a": {"off": 1}, "b": {"off": 1}}
ASLEEP = {"a": {"standby": 1}, "b": {"standby": 1}}


def _outcome(where: Path, changes: list[Any], asked: str = "seconds=2.5") -> tuple[str, str, Any]:
    found, _, _ = play(where, write_robot(where), changes, asked)
    return found["outcome"]["value"], found["outcome"]["reason"], found


def test_a_run_simulated_whole_and_upright_stood(tmp_path: Path) -> None:
    value, reason, found = _outcome(tmp_path, [])
    assert value == "stood" and "simulated whole" in reason
    assert found["chip_resets"] == []
    assert found["firmware_self_check"] == {
        "watched": "failed_checks",
        "first_failed_after_power_on": None,
    }
    assert found["tilt_in_the_last_second"] is not None
    assert found["spoiled_by"] == []


@pytest.mark.parametrize(
    ("changes", "asked", "why"),
    [
        ([(1200, {"ended": "adc_input"})], "seconds=3", "cut short at 1.201 s of 3.000 s"),
        ([(700, {"resets": 1})], "seconds=2.5", "the chip reset itself"),
        ([(700, {"watch": {"failed_checks": 1}}), (800, {"watch": {"failed_checks": 0}})],
         "seconds=2.5", "self-check failed 0.700 s"),
        ([(0, {"watch": {"failed_checks": 7}})], "seconds=2.5", "never read as passed"),
        ([(2499, ASLEEP)], "seconds=2.5", "switched off at the end"),
        # The last millisecond is part of the run: evidence that ends in it is cut short.
        ([(2499, {"ended": "adc_input"})], "seconds=2.5", "cut short at 2.500 s of 2.500 s"),
        ([(0, ASLEEP)], "seconds=2.5", "never drove or held a motor"),
        ([(0, ASLEEP), (900, {"a": {"brake": 1}, "b": {"brake": 1}})], "seconds=2.5",
         "free for less than 2 s"),
        ([], "seconds=2.1, tilt=1e-7", "had not fallen yet"),
    ],
)  # fmt: skip
def test_a_run_that_could_hide_a_fall_is_not_decided(
    tmp_path: Path, changes: list[Any], asked: str, why: str
) -> None:
    value, reason, found = _outcome(tmp_path, changes, asked)
    assert (value, why in reason) == ("not decided", True), reason
    if "of 3.000 s" in why:
        assert found["tilt_in_the_last_second"] is None, "the last second was never simulated"


BREAKS = """
import machine
advance, steps = machine.Machine.advance, []
def breaks(self, *given):
    steps.append(1)
    if len(steps) == 700:
        self.data.qvel[0] = math.nan
    advance(self, *given)
machine.Machine.advance = breaks
"""


def test_a_run_in_which_the_physics_broke_down_is_cut_short_and_never_stood(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MuJoCo then puts the robot back upright, and it would look as if it had stood."""
    monkeypatch.setattr(robotsim_rig, "PLAY", BREAKS + robotsim_rig.PLAY)
    value, reason, found = _outcome(tmp_path, [])
    assert value == "not decided" and "the physics broke down: bad" in reason
    assert found["spoiled_by"] != []


DRIFT = """
import loop
from traces import Traces
from wiring import read_wiring
robot = read_robot(sys.argv[2])
found = loop.simulate(robot, read_wiring(sys.argv[3], robot.motors), sys.argv[4], loop.FREE_S,
                      record=(traces := Traces(robot, {"left": "a", "right": "b"}, {})).add,
                      avrsim=sys.argv[5])
out([found["outcome"]["value"], traces.found()["stood"]["drift"] is not None])
"""


def test_a_robot_free_just_long_enough_to_stand_has_its_drift_taken(tmp_path: Path) -> None:
    _outcome(tmp_path, [], "seconds=0.1")  # writes the played board and its plan
    given = (tmp_path / name for name in ("robot.json", "wiring.net", "plan.json", "player"))
    assert ask(DRIFT, *given) == ["stood", True]


def test_resets_and_failed_self_checks_stand_at_the_top_of_the_answer(tmp_path: Path) -> None:
    changes = [(700, {"resets": 1}), (900, {"watch": {"failed_checks": 2}})]
    _, _, found = _outcome(tmp_path, changes)
    assert found["chip_resets"] == [
        {"cause": "watchdog", "after_power_on": {"value": 0.701, "unit": "s"}}
    ]
    assert found["firmware_self_check"]["first_failed_after_power_on"] == {
        "value": 0.9,
        "unit": "s",
    }


def test_a_fall_that_was_seen_is_a_fall_whatever_came_after(tmp_path: Path) -> None:
    changes = [(5, FREE), (1900, {"ended": "adc_input"})]
    value, reason, _ = _outcome(tmp_path, changes, "seconds=2, tilt=0.1")
    assert value == "fell" and "front bumper" in reason


@pytest.mark.parametrize(
    ("changes", "spoiled"),
    [
        ([(5, FREE)], []),
        ([(5, FREE), (1900, {"ended": "adc_input"})], ["cut short at 1.901 s of 2.000 s"]),
        ([(5, FREE), (1900, {"resets": 1})], ["the chip reset itself"]),
        ([(5, FREE), (1900, {"watch": {"failed_checks": 1}})], ["self-check failed 1.900 s"]),
        ([(0, {"watch": {"failed_checks": 1}}), (5, FREE)], ["never read as passed"]),
    ],
)
def test_a_fall_is_no_excuse_for_a_run_cut_short_reset_or_failing_its_own_check(
    tmp_path: Path, changes: list[Any], spoiled: list[str]
) -> None:
    value, _, found = _outcome(tmp_path, changes, "seconds=2, tilt=0.1")
    assert value == "fell" and len(found["spoiled_by"]) == len(spoiled)
    for told, wanted in zip(found["spoiled_by"], spoiled, strict=True):
        assert wanted in told


OFFSETS = {
    "unmodelled": {"mpu6050:0x06": {"first_cycle": 1, "count": 1}},
    "behaviour_evaluable": False,
    "behaviour_not_evaluable_because": ["mpu6050:0x06"],
}


@pytest.mark.parametrize(
    ("end", "names"),
    [
        (OFFSETS, ["mpu6050:0x06"]),
        # A use the board calls without effect is one it does not model all the same.
        ({"unmodelled": {"pll_frequency": {}}}, ["pll_frequency"]),
        ({"behaviour_evaluable": False}, ["something it does not name"]),
        ({"timing_evaluable": False, "timing_not_evaluable_because": ["timer4"]}, ["timer4"]),
    ],
)
def test_firmware_that_used_what_the_board_does_not_model_neither_stood_nor_fell(
    tmp_path: Path, end: dict[str, Any], names: list[str]
) -> None:
    robot = write_robot(tmp_path)
    stood, _, _ = play(tmp_path, robot, [], "seconds=2.5", end=end)
    fell, _, _ = play(tmp_path, robot, [(5, FREE)], "seconds=2, tilt=0.1", end=end)
    for found in (stood, fell):
        assert found["outcome"]["value"] == "not decided"
        assert found["firmware_used_unmodelled"] == names
        assert names[0] in found["outcome"]["reason"] and len(found["spoiled_by"]) == 1
    assert "its body touched the floor" in fell["outcome"]["reason"], "the fall is told"


@pytest.mark.parametrize(
    "end", [{"unmodelled": None}, {"behaviour_evaluable": None}, {"timing_evaluable": "yes"}]
)
def test_a_board_that_does_not_say_what_it_can_stand_behind_ends_the_run_undecided(
    tmp_path: Path, end: dict[str, Any]
) -> None:
    found, _, _ = play(tmp_path, write_robot(tmp_path), [], "seconds=2.5", end=end)
    assert found["outcome"]["value"] == "not decided"
    assert "account of the run is not one" in found["outcome"]["reason"]
    assert found["firmware_used_unmodelled"] is None, "not known is not nothing"


def test_a_run_ended_on_purpose_a_while_after_its_fall_is_not_cut_short(tmp_path: Path) -> None:
    asked = "seconds=8, tilt=0.1, stop_after_fall=0.25"
    _, _, found = _outcome(tmp_path / "a", [(5, FREE)], asked)
    assert found["spoiled_by"] == [] and found["simulated_time"]["value"] < 4
    # A fall after the scenario began runs on: what the motors do then is what was asked.
    late = asked.replace("8", "2") + ", stop_only_before=0.0"
    _, _, found = _outcome(tmp_path / "b", [(5, FREE)], late)
    assert found["simulated_time"]["value"] == 2


@pytest.mark.parametrize(
    ("answers", "wired", "says", "motors"),
    [
        # Nothing driven for a second is a robot at rest, whatever a report would like it to be.
        (FREE, False, None, "no command"),
        (ASLEEP, False, None, "off"),
        (FREE, False, 0, "off"),
        (FREE, False, 1, "on"),
        ({"a": {"brake": 1}, "b": {"brake": 1}}, False, 0, "on"),
    ],
)
def test_switched_off_is_told_from_no_command_just_now(
    tmp_path: Path, answers: Any, wired: bool, says: int | None, motors: str
) -> None:
    robot = copy.deepcopy(ROBOT)
    change = dict(answers)
    if says is not None:
        robot["firmware"]["motors_on"] = said("motors_on:uint8")
        change["watch"] = {"motors_on": says}
    asked = "seconds=2.5, pushes=(loop.Push(0.1, 0.0),)"
    tmp_path.mkdir(exist_ok=True)
    found, _, _ = play(
        tmp_path, write_robot(tmp_path, robot),
        [(0, {"watch": {"motors_on": 1}}), (400, change)], asked,
    )  # fmt: skip
    assert found["motors_at_the_end"] == motors
    went = found["motors_last_went_off"]
    assert went is None if motors != "off" else went["value"] == pytest.approx(0.4, abs=0.002)


def test_what_lies_in_the_check_s_memory_before_the_firmware_clears_it_is_no_failure(
    tmp_path: Path,
) -> None:
    changes = [(0, {"watch": {"failed_checks": 165}}), (66, {"watch": {"failed_checks": 0}})]
    value, _, found = _outcome(tmp_path, changes)
    assert value == "stood"
    assert found["firmware_self_check"]["first_failed_after_power_on"] is None


@pytest.mark.parametrize(
    ("how", "why"),
    [
        ("hang", "gave no answer in 2 s"),
        ("endless", "a line longer than"),
        ("garbage", "not JSON"),
        ("no driver", "no shares of the driver's channel a"),
        ("nan", "no shares of the driver's channel a"),
        ("die", "it broke"),
    ],
)
@pytest.mark.parametrize("when", ["at the start", "on the way"])
def test_a_board_that_stops_answering_ends_the_run_undecided_with_the_reason(
    tmp_path: Path, how: str, why: str, when: str
) -> None:
    changes = [(1300, {"misbehaves": how})] if when == "on the way" else []
    plan = {} if changes else {"header": how}
    found, rows, _ = play(tmp_path, write_robot(tmp_path), changes, "seconds=2, answer_s=2", **plan)
    assert found["outcome"]["value"] == "not decided"
    if when == "on the way":
        assert why in found["outcome"]["reason"] and len(rows) == 1300
        assert "cut short at 1.300 s of 2.000 s" in found["outcome"]["reason"]
    else:
        assert "cut short at 0.000 s" in found["outcome"]["reason"] and rows == []


def test_a_fall_with_no_account_from_the_board_is_a_fall_and_says_what_is_not_known(
    tmp_path: Path,
) -> None:
    changes: list[tuple[int, dict[str, Any]]] = [(5, FREE), (1900, {"misbehaves": "die"})]
    robot = write_robot(tmp_path)
    found, _, _ = play(tmp_path, robot, changes, "seconds=2, tilt=0.1, answer_s=2")
    assert found["outcome"]["value"] == "fell", "a fall that was seen is a fall"
    assert found["firmware_used_unmodelled"] is None
    assert any("not known whether" in told for told in found["spoiled_by"])


def test_a_pack_pulled_to_nothing_ends_the_run_undecided(tmp_path: Path) -> None:
    robot = copy.deepcopy(ROBOT)
    robot["battery"]["resistance"] = assumed(200.0, "ohm", 0, 500)
    found, _, _ = play(tmp_path, write_robot(tmp_path, robot), [], "seconds=2")
    assert found["outcome"]["value"] == "not decided"
    assert "falls to zero" in found["outcome"]["reason"]
