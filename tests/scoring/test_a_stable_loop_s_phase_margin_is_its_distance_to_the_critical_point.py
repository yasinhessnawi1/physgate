"""The phase margin of a loop shown stable when closed is a distance; any other's keeps its sign.

A crossover whose phase is above zero lies more than 180 degrees past -180, and the sign turns it
into a large negative margin although the loop is stable and far from the critical point. Without
the sign, though, an unstable loop would read as one with a margin: so the sign goes only where the
closed loop is shown stable, with a delay by an exact count of its unstable poles. An integrator
``k / s`` behind a delay ``d`` is stable below ``k d = pi / 2``, and two more of its poles become
unstable there and at every ``2 pi`` after.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import control as ct
import numpy as np
import pytest
from control_fixtures import control_task, controller, write_answer

from physgate.evaluation.per_role.answer import LtiTf, read_lti_tf
from physgate.evaluation.per_role.metrics import CONTROL_SCORER_VERSION
from physgate.evaluation.per_role.scorers.control import (
    _unstable_poles,
    measure,
    phase_margin,
    score,
)
from physgate.evaluation.per_role.scorers.stability import poles_are_damped, unstable_poles
from physgate.evaluation.tiers.task import Task, load_task, parse_task

ROOT = Path(__file__).resolve().parents[2]
BEFORE = "1.1.0"
SERVO = ROOT / "experiments" / "R-ROLE-02" / "visible-tier" / "b3.servo_lead_robust"
#: Sound on the servo task: stable, settled in 4.89 s, its three crossovers 100.3, 165.8 and 109.1
#: degrees from the critical point.
SOUND = controller([0.5, 0.24, 0.51], [0.0017, 1.0, 0.0])
#: A resonance at 30 rad/s, and a slow controller: with a delay of 0.9 s it is unstable, and both
#: Padé orders call it stable.
RESONANCE = [1.0], [1 / 900.0, 0.08 / 30.0, 1.0]
SLOW = [0.2, 0.1], [2.0, 0.0]


def _as(task: Task, version: str) -> Task:
    raw = json.loads(task.model_dump_json())
    raw["scorer"]["version"] = version
    return parse_task(json.dumps(raw).encode())


def _margin(record: dict[str, Any]) -> dict[str, Any]:
    return next(row for row in record["specs"] if row["metric"] == "phase_margin")


def _measured(task: Task, answer: dict[str, Any]) -> dict[str, float | None]:
    now = _as(task, CONTROL_SCORER_VERSION)
    return measure(now, LtiTf.model_validate_json(json.dumps(answer)))[0]


def test_a_sound_servo_loop_is_no_longer_read_as_far_past_the_critical_point(
    tmp_path: Path,
) -> None:
    task = load_task(SERVO).task
    answer = write_answer(tmp_path, SOUND)
    before = score(_as(task, BEFORE), answer)
    assert _margin(before)["measured"]["value"] == pytest.approx(-165.8, abs=0.05)
    assert not before["passed"]
    record = score(_as(task, CONTROL_SCORER_VERSION), answer)
    assert _margin(record)["measured"]["value"] == pytest.approx(100.3, abs=0.05)
    assert record["passed"]


def test_the_same_loop_with_a_delay_that_leaves_it_stable_is_read_so_too() -> None:
    task = control_task([5.5], [1.0, 1.2, 4.0], delay=0.02, ts=(0.0, 6.0))
    assert _measured(task, SOUND)["phase_margin"] == pytest.approx(99.66, abs=0.05)


@pytest.mark.parametrize(
    ("num", "den", "past"),
    [([10.0], [1.0, -1.0, 1.0], -18.9), ([30.0], [1.0, 3.0, 2.0, 1.0], -37.2)],
)
def test_an_unstable_loop_keeps_the_sign_and_fails(
    tmp_path: Path, num: list[float], den: list[float], past: float
) -> None:
    task = _as(control_task(num, den, pm_min=10.0), CONTROL_SCORER_VERSION)
    record = score(task, write_answer(tmp_path, controller([1.0], [1.0])))
    assert _margin(record)["measured"]["value"] == pytest.approx(past, abs=0.05)
    assert not _margin(record)["passed"]


def test_an_unstable_loop_that_pade_calls_stable_keeps_the_sign_and_fails(tmp_path: Path) -> None:
    task = _as(control_task(*RESONANCE, delay=0.9, ts=(0.0, 90.0)), CONTROL_SCORER_VERSION)
    record = score(task, write_answer(tmp_path, controller(*SLOW)))
    assert next(r for r in record["specs"] if r["name"] == "stable")["passed"]  # by Padé
    # Without the sign it would read 71 degrees.
    assert _margin(record)["measured"]["value"] == pytest.approx(-96.0, abs=0.05)
    assert not _margin(record)["passed"]


@pytest.mark.parametrize("delay", [None, 0.05])
def test_a_mode_without_damping_that_the_controller_cancels_is_not_shown_stable(
    delay: float | None,
) -> None:
    # The servo loop with s^2 + 3 both in the plant's denominator and in the controller's
    # numerator: it rings for ever, and rounding puts its poles on either side of the axis.
    ringing = [1.0, 0.0, 3.0]
    task = control_task(
        [5.5], [float(x) for x in np.polymul([1.0, 1.2, 4.0], ringing)], delay=delay
    )
    num = [float(x) for x in np.polymul([0.5, 0.24, 0.51], ringing)]
    den = [float(x) for x in np.polymul([0.0017, 1.0, 0.0], [1e-6, 2e-3, 1.0])]
    margin = _measured(task, controller(num, den))["phase_margin"]
    assert margin is not None and margin < -90.0


@pytest.mark.parametrize(
    ("poles", "damped"),
    [
        ([-1.0, -2.0 + 3.0j], True),
        ([-1.0, 1e-3], False),
        ([-1.0, 0.0], False),
        ([-1.0, -1e-9 + 1.0j], False),
        ([-1e-9], True),
    ],
    ids=["all left", "one right", "one at zero", "one on the axis to rounding", "one slow"],
)
def test_a_pole_counts_as_left_of_the_axis_only_by_more_than_rounding(
    poles: list[complex], damped: bool
) -> None:
    assert poles_are_damped(np.array(poles)) is damped


@pytest.mark.parametrize(
    ("turn", "count"), [(0.1, 0), (1.5, 0), (1.65, 2), (7.7, 2), (8.0, 4), (14.3, 6), (2001.5, 638)]
)
def test_the_unstable_poles_of_an_integrator_behind_a_delay_are_counted(
    turn: float, count: int
) -> None:
    c, g = ct.tf([turn / 0.3], [1, 0]), ct.tf([1], [1])
    assert _unstable_poles(c, g, 0.3) == count


@pytest.mark.parametrize(
    ("den", "count"),
    [
        ([1.0, -2.0, 3.0], 0),  # held by the controller: its own two unstable poles are stilled
        ([1.0, -12.0, 3.0], 2),
        ([-1.0, -2.0, 3.0], 1),
    ],
)
def test_the_unstable_poles_of_an_unstable_plant_are_counted(den: list[float], count: int) -> None:
    c, g = ct.tf([1.02, 2.04, 4.0], [0.01, 1.0, 0.0]), ct.tf([10.0], den)
    closed = ct.poles(ct.feedback(c * g, 1))
    assert int(np.sum(np.real(closed) > 0)) == count
    assert _unstable_poles(c, g, 1e-6) == count


@pytest.mark.parametrize(
    ("gain", "count"), [(0.8, 0.0), (0.98, 0.0), (1.0, math.inf), (-1.1, math.inf)]
)
def test_a_gain_that_does_not_fall_below_one_is_lost_with_any_delay(
    gain: float, count: float
) -> None:
    assert _unstable_poles(ct.tf([gain], [1]), ct.tf([1], [1]), 0.1) == count


def test_a_gain_that_grows_without_end_is_lost_with_any_delay() -> None:
    # (s^2 + s + 1) / (s + 1): a plant may be given so.
    assert _unstable_poles(ct.tf([0.1], [1]), ct.tf([1.0, 1.0, 1.0], [1.0, 1.0]), 0.1) == math.inf


def test_a_resonance_narrower_than_the_grid_is_counted() -> None:
    # 0.6 % wide and 1.02 high at 100 rad/s: between two frequencies of the grid.
    c, g = ct.tf([0.0035, 0.5], [1.0, 0.0]), ct.tf([1.0], [1e-4, 6e-5, 1.0])
    assert (_unstable_poles(c, g, 0.3), _unstable_poles(c, g, 0.32)) == (0, 2)


def test_unstable_poles_above_every_crossover_are_counted() -> None:
    # 10 / (s^2 - 2 s + 100) under a gain of 0.1: too weak to reach one anywhere, or to hold it.
    c, g = ct.tf([0.1], [1]), ct.tf([10.0], [1.0, -2.0, 100.0])
    assert _unstable_poles(c, g, 0.05) == 2


def test_a_gain_just_below_one_is_counted_with_a_delay_beyond_the_grid() -> None:
    assert _unstable_poles(ct.tf([0.98], [1]), ct.tf([1], [1]), 1e5) == 0


def test_a_pole_on_the_axis_is_not_counted_either_way() -> None:
    c, g = ct.tf([math.pi / 2], [1, 0]), ct.tf([1], [1])
    assert _unstable_poles(c, g, 1.0) is None


def test_a_turn_too_long_to_follow_is_not_counted() -> None:
    assert unstable_poles([1e7], [1.0, 0.0], 1.0, np.logspace(4, 10, 600)) is None


def test_a_margin_already_above_zero_is_the_same_number_for_a_stable_loop() -> None:
    c, g = ct.tf([1.02, 2.04, 4.0], [0.01, 1.0, 0.0]), ct.tf([10], [1, -2, 3])
    assert phase_margin(c, g, 0.0, stable=True) == phase_margin(c, g, 0.0)


@pytest.mark.parametrize("experiment", ["R-ROLE-01", "R-ROLE-02"])
def test_no_published_reference_s_margin_moves(experiment: str) -> None:
    seen = 0
    for path in sorted((ROOT / "experiments" / experiment / "visible-tier").glob("*/task.json")):
        loaded = load_task(path.parent)
        tasks = [_as(loaded.task, v) for v in (BEFORE, CONTROL_SCORER_VERSION)]
        for ref in loaded.references:
            answer = read_lti_tf(Path(ref.answer_path))
            before, now = (measure(t, answer, points=2001, secondary=False)[0] for t in tasks)
            assert before["phase_margin"] == now["phase_margin"], (path.parent.name, ref.name)
            seen += 1
    assert seen > 20
