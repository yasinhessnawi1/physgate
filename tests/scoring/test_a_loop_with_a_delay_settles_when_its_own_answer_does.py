"""The settling time and the overshoot of a loop with a delay are those of the delayed loop itself.

The version before simulated a Padé approximation of the delay. Once the delay is short beside the
horizon that simulation breaks down: a slow loop reads as settled within milliseconds and passes.

Two loops are worked out by hand. A gain ``k`` on a plant that is a delay alone answers in steps,
one per delay: ``y = k / (1 + k) (1 - (-k)^n)`` from ``n d`` to ``(n + 1) d``. The others are held
to a simulation written here: the delayed input is a plain list of past outputs, and the state
moves on forty small steps per delay.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import control as ct
import pytest
from control_fixtures import control_task, controller, write_answer

from physgate.evaluation.per_role.answer import LtiTf
from physgate.evaluation.per_role.metrics import CONTROL_SCORER_VERSION
from physgate.evaluation.per_role.scorers import control, effort
from physgate.evaluation.per_role.scorers.control import measure, score
from physgate.evaluation.tiers.task import Task, parse_task

BEFORE = "1.1.0"


def _as(task: Task, version: str) -> Task:
    raw = json.loads(task.model_dump_json())
    raw["scorer"]["version"] = version
    return parse_task(json.dumps(raw).encode())


def _task(num: list[float], den: list[float], delay: float | None, settle: float) -> Task:
    overshoot = {
        "name": "overshoot",
        "metric": "overshoot",
        "op": "<=",
        "bound": {"value": 60.0, "unit": "percent"},
        "composes": ["respond_in_time"],
    }
    return control_task(
        num, den, delay=delay, pm_min=1.0, ts=(0.0, settle), ess_max=10.0, extra_specs=[overshoot]
    )


def _row(record: dict[str, Any], metric: str) -> dict[str, Any]:
    return next(row for row in record["specs"] if row["metric"] == metric)


def _simulated(
    gain: float, constant: float, kp: float, ki: float, delay: float, horizon: float
) -> tuple[float, float]:
    """When ``gain / (constant s + 1)`` under ``kp + ki / s`` settles, and its overshoot in %.

    Heun's rule on a fortieth of the delay, the plant's input read off the list of what the
    controller said forty steps before.
    """
    per_delay = 40
    h = delay / per_delay
    said: list[float] = []
    y = area = top = last = 0.0
    for i in range(int(horizon / h) + 1):
        said.append(kp * (1.0 - y) + ki * area)
        if abs(y - 1.0) >= 0.02:
            last = i * h
        top = max(top, y)
        now = said[i - per_delay] if i >= per_delay else 0.0
        # The controller's output is smooth from one step to the next but where the plant first
        # hears it, and there its value before the jump is nothing.
        then = said[i + 1 - per_delay] if i >= per_delay else 0.0
        slope = (gain * now - y) / constant
        after = y + h * (slope + (gain * then - y - h * slope) / constant) / 2.0
        area += h * (1.0 - (y + after) / 2.0)
        y = after
    return last, max(100.0 * (top - 1.0), 0.0)


def test_a_slow_loop_with_a_short_delay_does_not_pass_as_a_fast_one(tmp_path: Path) -> None:
    # 2 / (0.372 s + 1), 0.427 ms late, under 1.246 + 3.351 / s: it settles in 0.58 s.
    delay = 4.27e-4
    answer = write_answer(tmp_path, controller([1.246, 3.351], [1.0, 0.0]))
    task = _task([2.0], [0.372, 1.0], delay, 0.2)
    truth, _ = _simulated(2.0, 0.372, 1.246, 3.351, delay, 4.0)
    assert truth == pytest.approx(0.582, abs=1e-3)
    # The version before overflows here, and what comes out of that is the machine's own: 0.0165 s
    # and a pass on one, a refusal on another. On none is it the time the loop takes.
    before = _row(score(_as(task, BEFORE), answer), "settling_time")["measured"]
    assert before is None or before["value"] != pytest.approx(truth, rel=0.1)
    record = score(_as(task, CONTROL_SCORER_VERSION), answer)
    assert _row(record, "settling_time")["measured"]["value"] == pytest.approx(truth, rel=2e-3)
    assert not _row(record, "settling_time")["passed"] and not record["passed"]


def test_a_sound_loop_with_a_short_delay_is_no_longer_refused(tmp_path: Path) -> None:
    answer = write_answer(tmp_path, controller([1.246, 3.351], [1.0, 0.0]))
    task = _task([2.0], [1.0, 1.0], 1e-3, 2.2)
    before = score(_as(task, BEFORE), answer)
    assert before["flags"]["did_not_settle"] and not before["passed"]
    record = score(_as(task, CONTROL_SCORER_VERSION), answer)
    assert record["passed"] and not any(record["flags"].values()) and "reason" not in record


@pytest.mark.parametrize("delay", [1e-3, 3e-3, 1e-2, 3e-2, 0.1, 0.3])
def test_every_delay_is_read_as_a_plain_simulation_of_it_reads(delay: float) -> None:
    truth = _simulated(2.0, 1.0, 1.246, 3.351, delay, 20.0)
    read = effort.delayed_settling(
        ct.tf([1.246, 3.351], [1.0, 0.0]), ct.tf([2.0], [1.0, 1.0]), delay, 20.0
    )
    # The plain simulation reads the time on its own steps, a fortieth of the delay apart.
    assert read[0] == pytest.approx(truth[0], rel=2e-3, abs=delay / 40 * 1.1)
    assert read[1] == pytest.approx(truth[1], rel=2e-3)


@pytest.mark.parametrize(
    ("k", "over"), [(0.5, 50.0), (-0.5, 0.0)], ids=["ends above zero", "ends below zero"]
)
def test_an_answer_in_steps_is_read_as_worked_out_by_hand(k: float, over: float) -> None:
    # Off by k^n of its end value from n d on: 0.5^5 is 3.1 % and 0.5^6 is 1.6 %. With k above
    # zero the first step reaches k = 1.5 k / (1 + k); below zero it closes in from one side, to -1.
    read = effort.delayed_settling(ct.tf([k], [1]), ct.tf([1.0], [1.0]), 0.3, 6.0)
    assert read[0] == pytest.approx(6 * 0.3, rel=1e-6)
    assert read[1] == pytest.approx(over, abs=1e-6)


def test_an_answer_still_outside_the_band_at_the_end_of_the_horizon_has_not_settled() -> None:
    loop = ct.tf([0.5], [1]), ct.tf([1.0], [1.0]), 0.3
    assert all(math.isnan(x) for x in effort.delayed_settling(*loop, 5.5 * 0.3))
    assert effort.delayed_settling(*loop, 6.5 * 0.3)[0] == pytest.approx(1.8)


def test_an_answer_that_comes_within_the_band_only_after_the_horizon_has_not_settled() -> None:
    # An integrator 0.2 / s on a delay of 1 s creeps up and comes within 2 % at 16.2518 s,
    # between two samples: by a separate simulation on four thousand steps per delay.
    loop = ct.tf([0.2], [1, 0]), ct.tf([1.0], [1.0]), 1.0
    settled, _ = effort.delayed_settling(*loop, 60.0)
    assert settled == pytest.approx(16.2518, abs=3e-4)
    # The delay in which it does so is walked whole: what lies past the horizon is not seen.
    assert math.isnan(effort.delayed_settling(*loop, settled - 0.05)[0])


def test_an_answer_that_ends_below_zero_overshoots_downwards() -> None:
    # 1 on -(1.6 s + 0.5) / (2 s + 1), 0.1 s late, ends at -1. Each delay adds 0.8 of the step
    # before while the lag has hardly moved, so it first runs far below: to -2.731, by a forward
    # simulation on two thousand steps per delay.
    loop = ct.tf([1.0], [1.0]), ct.tf([-1.6, -0.5], [2.0, 1.0])
    settled, over = effort.delayed_settling(*loop, 0.1, 40.0)
    assert over == pytest.approx(173.1, abs=0.2) and settled == pytest.approx(4.506, abs=0.01)


def test_an_answer_that_never_settles_fails_and_says_so(tmp_path: Path) -> None:
    # A gain of 0.99 on a delay alone: each step is off by 0.99 of the one before.
    task = _as(_task([1.0], [1.0], 0.3, 1.0), CONTROL_SCORER_VERSION)
    record = score(task, write_answer(tmp_path, controller([1.0], [1.0], gain=0.99)))
    assert record["flags"]["did_not_settle"] and "reason" not in record
    assert _row(record, "settling_time")["measured"] is None and not record["passed"]


def test_an_answer_that_cannot_be_followed_fails_with_its_reason(tmp_path: Path) -> None:
    # Sound, and settled in 0.09 s: but 0.1 ms late over a horizon of 40 s is 400,000 delays.
    task = _as(_task([1.0], [1.0, 1.0], 1e-4, 2.0), CONTROL_SCORER_VERSION)
    record = score(task, write_answer(tmp_path, controller([60.0, 0.6], [1.0, 0.0])))
    assert record["answer_valid"] and not record["passed"]
    for metric in ("settling_time", "overshoot"):
        assert _row(record, metric)["measured"] is None and not _row(record, metric)["passed"]
    assert record.get("reason") == control.UNRESOLVED_SETTLING
    # It is not said not to settle, which nobody has seen.
    assert not any(record["flags"].values())


def test_a_score_that_can_follow_neither_output_gives_both_reasons(tmp_path: Path) -> None:
    base = json.loads(_task([1.0], [1.0, 1.0], 1e-4, 2.0).model_dump_json())
    base["inputs"].append({"name": "actuator_limit", "value": 90.0, "unit": "V"})
    peak = json.loads(json.dumps(base["specs"][-1]))
    peak.update(name="effort", metric="actuator_peak", bound={"value": 90.0, "unit": "V"})
    base["specs"].append(peak)
    task = _as(parse_task(json.dumps(base).encode()), CONTROL_SCORER_VERSION)
    record = score(task, write_answer(tmp_path, controller([60.0, 0.6], [1.0, 0.0])))
    assert record.get("reason") == f"{control.UNRESOLVED_SETTLING}; {control.UNRESOLVED_PEAK}"


@pytest.mark.parametrize(
    "readings",
    [
        [(1.0, 5.0), (1.1, 5.0)],
        [(1.0, 5.0), (1.0, 5.5)],
        [(1.0, 0.0), (1.0, 0.02)],
        [(1.0, 5.0), (math.nan, math.nan)],
    ],
    ids=["times apart", "overshoots apart", "small overshoots apart", "one not settled"],
)
def test_two_readings_that_do_not_agree_are_taken_again(
    monkeypatch: pytest.MonkeyPatch, readings: list[tuple[float, float]]
) -> None:
    given = iter([*readings, (2.0, 7.0), (2.0, 7.0)])
    monkeypatch.setattr(effort, "_delayed_settling", lambda *_a: next(given))
    loop = ct.tf([0.5], [1]), ct.tf([1.0], [1.0])
    assert effort.delayed_settling(*loop, 0.3, 6.0) == (2.0, 7.0)


def test_two_small_overshoots_a_hundredth_of_a_percent_apart_agree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given = iter([(1.0, 0.0), (1.0, 0.009), (2.0, 7.0), (2.0, 7.0)])
    monkeypatch.setattr(effort, "_delayed_settling", lambda *_a: next(given))
    loop = ct.tf([0.5], [1]), ct.tf([1.0], [1.0])
    assert effort.delayed_settling(*loop, 0.3, 6.0) == (1.0, 0.009)


def test_readings_that_never_agree_end_in_the_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    # A top that just touches the band can be read inside it on one step and outside on the next.
    walk, turn = effort._delayed_settling, iter(range(1000))

    def in_turn(*args: Any) -> tuple[float, float]:
        settled, over = walk(*args)
        return settled * (1.0 + 0.1 * (next(turn) % 2)), over

    monkeypatch.setattr(effort, "_delayed_settling", in_turn)
    loop = ct.tf([0.5], [1]), ct.tf([1.0], [1.0])
    with pytest.raises(effort.UnresolvedSettlingError, match="more than"):
        effort.delayed_settling(*loop, 0.3, 6.0)


def test_an_unstable_loop_that_grows_too_slowly_to_be_seen_does_not_settle() -> None:
    # A narrow resonance at 100 rad/s, 0.32 s late: two of its poles lie just right of the axis.
    # Both Padé orders miss them, and within the horizon the answer still looks settled.
    delay, w = 0.32, 100.0
    plant = [1.0], [1 / w**2, 0.006 / w, 1.0]
    slow = [0.0035, 0.5], [1.0, 0.0]
    assert effort.delayed_settling(ct.tf(*slow), ct.tf(*plant), delay, 180.0)[0] < 9.0
    task = _as(_task(*plant, delay, 9.0), CONTROL_SCORER_VERSION)
    answer = LtiTf.model_validate_json(json.dumps(controller(*slow)))
    values, flags = measure(task, answer)
    assert values["max_real_pole"] is not None and values["max_real_pole"] < 0
    assert values["settling_time"] is None and flags["did_not_settle"]


#: A gain of 0.92 through a filter this fast stays near one so far up that a delay of 0.32 s turns
#: it more often than can be followed: its unstable poles are not counted.
TOO_FAST_TO_COUNT, COUNTED = 1e-7, 1e-3


def test_a_loop_that_is_not_shown_stable_gets_no_settling_time(tmp_path: Path) -> None:
    # The same gain with a resonance of the controller at 402.5 rad/s, where the loop reaches
    # -1.002: two poles lie at 0.00024 +- 402.5 i, so it grows, but far too slowly to be seen.
    delay, fast = 0.32, TOO_FAST_TO_COUNT
    w = 41.0 * math.pi / delay
    ringing = [1.0, 0.02, w * w]
    num = ct.tf([0.92], [1.0]) * ct.tf(ringing, [1.0]) + ct.tf([0.082 * 0.02, 0.0], [1.0]) * ct.tf(
        [fast, 1.0], [1.0]
    )
    den = ct.tf([fast, 1.0], [1.0]) * ct.tf(ringing, [1.0])
    answer = write_answer(
        tmp_path,
        controller([float(x) for x in num.num[0][0]], [float(x) for x in den.num[0][0]]),
    )
    task = _task([1.0], [1.0], delay, 30.0)
    assert _row(score(_as(task, BEFORE), answer), "settling_time")["passed"]
    record = score(_as(task, CONTROL_SCORER_VERSION), answer)
    for metric in ("settling_time", "overshoot"):
        assert _row(record, metric)["measured"] is None and not _row(record, metric)["passed"]
    assert not record["passed"] and record.get("reason") == control.STABILITY_NOT_SHOWN
    # Nobody has seen that it does not settle.
    assert not record["flags"]["did_not_settle"]


@pytest.mark.parametrize("points", [control.HORIZON_POINTS, 2001], ids=["a score", "a screen"])
def test_a_count_that_cannot_be_made_is_the_only_thing_that_refuses_it(points: int) -> None:
    task = _as(_task([1.0], [1.0], 0.32, 30.0), CONTROL_SCORER_VERSION)
    read = {}
    for fast in (TOO_FAST_TO_COUNT, COUNTED):
        answer = LtiTf.model_validate_json(json.dumps(controller([0.92], [fast, 1.0])))
        read[fast] = measure(task, answer, points=points)[0]
    assert read[TOO_FAST_TO_COUNT]["settling_time"] is None
    assert read[TOO_FAST_TO_COUNT]["overshoot"] is None
    # Off by 0.92^n of its end value: below 2 % from the 47th delay on. A screen reads it coarsely.
    assert read[COUNTED]["settling_time"] == pytest.approx(47 * 0.32, rel=0.05)


@pytest.mark.parametrize("count", [None, 0.0], ids=["no count", "an undamped mode"])
def test_no_loop_with_a_delay_settles_that_is_not_shown_stable(
    monkeypatch: pytest.MonkeyPatch, count: float | None
) -> None:
    # Two poles as good as on the axis, or no count: neither shows the loop stable, whatever its
    # answer looks like. The margin of either keeps its sign.
    monkeypatch.setattr(control, "_unstable_poles", lambda *_a: count)
    monkeypatch.setattr(control, "poles_are_damped", lambda _p: count is None)
    task = _as(_task([5.5], [1.0, 1.2, 4.0], 0.02, 6.0), CONTROL_SCORER_VERSION)
    servo = LtiTf.model_validate_json(json.dumps(controller([0.5, 0.24, 0.51], [0.0017, 1.0, 0.0])))
    values, flags = measure(task, servo)
    assert values["settling_time"] is None and values["overshoot"] is None
    assert values["phase_margin"] is not None and values["phase_margin"] < -90.0
    assert not flags["did_not_settle"]
    assert measure(_as(task, BEFORE), servo)[0]["phase_margin"] == values["phase_margin"]


@pytest.mark.parametrize("damped", [True, False], ids=["damped", "an undamped mode"])
def test_without_a_delay_both_versions_read_the_same(
    monkeypatch: pytest.MonkeyPatch, damped: bool
) -> None:
    monkeypatch.setattr(control, "poles_are_damped", lambda _p: damped)
    task = _task([2.0], [0.372, 1.0], None, 2.0)
    answer = LtiTf.model_validate_json(json.dumps(controller([1.246, 3.351], [1.0, 0.0])))
    before, now = (measure(_as(task, v), answer) for v in (BEFORE, CONTROL_SCORER_VERSION))
    assert before == now and before[0]["settling_time"] is not None
