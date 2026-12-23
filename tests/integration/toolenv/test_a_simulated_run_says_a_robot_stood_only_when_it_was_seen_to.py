"""What a run says of the robot, and what it may not say, on a board that plays its answers.

The robot is the tests' own and stands dead upright with its motors shorted, so for a second or
two nothing but the board's answers decides what the run can say of it.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from robot_fixture import ROBOT, assumed, write_robot
from robotsim_rig import play

pytestmark = pytest.mark.integration

ASLEEP = {"a": {"standby": 1}, "b": {"standby": 1}}


def _outcome(where: Path, changes: list[Any], asked: str = "seconds=1.5") -> tuple[str, str, Any]:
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


@pytest.mark.parametrize(
    ("changes", "asked", "why"),
    [
        ([(1200, {"ended": "adc_input"})], "seconds=2", "cut short at 1.201 s of 2.000 s"),
        ([(700, {"resets": 1})], "seconds=1.5", "the chip reset itself"),
        ([(700, {"watch": {"failed_checks": 1}}), (800, {"watch": {"failed_checks": 0}})],
         "seconds=1.5", "self-check failed 0.700 s"),
        ([(0, {"watch": {"failed_checks": 7}})], "seconds=1.5", "never read as passed"),
        ([(1499, ASLEEP)], "seconds=1.5", "asleep at the end"),
        ([(0, ASLEEP)], "seconds=1.5", "never drove or held a motor"),
        ([(0, ASLEEP), (900, {"a": {"brake": 1}, "b": {"brake": 1}})], "seconds=1.5",
         "free for less than 1 s"),
        ([], "seconds=1.1, tilt=0.0002", "had not fallen yet"),
    ],
)  # fmt: skip
def test_a_run_that_could_hide_a_fall_is_not_decided(
    tmp_path: Path, changes: list[Any], asked: str, why: str
) -> None:
    value, reason, found = _outcome(tmp_path, changes, asked)
    assert (value, why in reason) == ("not decided", True), reason
    if "cut short" in why:
        assert found["tilt_in_the_last_second"] is None, "the last second was never simulated"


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
    free = {"a": {"off": 1}, "b": {"off": 1}}
    changes = [(5, free), (1900, {"ended": "adc_input"})]
    value, reason, _ = _outcome(tmp_path, changes, "seconds=2, tilt=0.1")
    assert value == "fell" and "front bumper" in reason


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


def test_a_pack_pulled_to_nothing_ends_the_run_undecided(tmp_path: Path) -> None:
    robot = copy.deepcopy(ROBOT)
    robot["battery"]["resistance"] = assumed(200.0, "ohm", 0, 500)
    found, _, _ = play(tmp_path, write_robot(tmp_path, robot), [], "seconds=2")
    assert found["outcome"]["value"] == "not decided"
    assert "falls to zero" in found["outcome"]["reason"]
