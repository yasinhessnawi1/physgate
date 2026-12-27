"""The controller's peak output is read where its own fastest modes are, not on even samples.

Every value is by hand. A controller that adds ``a s / (e s + 1)^2`` answers a step with a kick
``a t / e^2 exp(-t / e)``: it is over in a few ``e`` and its top is ``a / (e exp(1))`` at
``t = e``. With ``e`` far below the even sample step the kick falls between two samples. Before a
delay has passed the plant has not answered, so the controller's output is its own step response.

An integrator ``k / s`` on a plant that is a delay alone gives ``u' = k (1 - u(t - d))``: the output
rises as ``k t`` until ``d`` and, for ``k d >= 1``, peaks at ``t = d + 1 / k`` at ``k d + 1 / 2``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import control as ct
import pytest
from control_fixtures import control_task, controller, write_answer

from physgate.evaluation.per_role.exceptions import TaskFormatError
from physgate.evaluation.per_role.metrics import CONTROL_SCORER_VERSION
from physgate.evaluation.per_role.scorers import effort
from physgate.evaluation.per_role.scorers.control import measure, score
from physgate.evaluation.tiers.task import Task, load_task, parse_task

ROOT = Path(__file__).resolve().parents[2]
EVEN = "1.1.0"
#: The published visible tasks that bound the peak.
PUBLISHED = [
    path.parent
    for experiment in ("R-ROLE-01", "R-ROLE-02")
    for path in sorted((ROOT / "experiments" / experiment / "visible-tier").glob("*/task.json"))
    if '"actuator_peak"' in path.read_text(encoding="utf-8")
]
FAN = ROOT / "experiments" / "R-ROLE-01" / "visible-tier" / "b2.fan_torque_actuator"


def _as(task: Task, version: str) -> Task:
    raw = json.loads(task.model_dump_json())
    raw["scorer"]["version"] = version
    return parse_task(json.dumps(raw).encode())


def _task(
    num: list[float],
    den: list[float],
    limit: float,
    *,
    delay: float | None = None,
    settle: float = 4.0,
    step: float | None = None,
) -> Task:
    effort_spec = {
        "name": "effort",
        "metric": "actuator_peak",
        "op": "<=",
        "bound": {"value": limit, "unit": "V"},
        "composes": ["respect_the_actuator"],
    }
    base = control_task(
        num, den, delay=delay, pm_min=1.0, ts=(0.0, settle), ess_max=1.0, extra_specs=[effort_spec]
    )
    raw = json.loads(base.model_dump_json())
    raw["inputs"].append({"name": "actuator_limit", "value": limit, "unit": "V"})
    if step is not None:
        raw["inputs"].append({"name": "reference_step", "value": step, "unit": "rad"})
    return parse_task(json.dumps(raw).encode())


def _peak(record: dict[str, Any]) -> dict[str, Any]:
    return next(row for row in record["specs"] if row["metric"] == "actuator_peak")


def _kicked(k: float, a: float, e: float) -> dict[str, Any]:
    """``k + a s / (e s + 1)^2`` over one denominator."""
    return controller([k * e * e, 2 * k * e + a, k], [e * e, 2 * e, 1.0])


def _fan_with_a_kick(tmp_path: Path) -> tuple[Task, Path]:
    """The published good reference plus ``0.05 s / (1e-4 s + 1)^2``."""
    loaded = load_task(FAN)
    raw = json.loads(
        Path(next(r for r in loaded.references if r.fails is None).answer_path).read_text()
    )
    gain = raw["gain"]["value"]
    good = ct.tf([gain * c["value"] for c in raw["num"]], [c["value"] for c in raw["den"]])
    summed = good + ct.tf([0.05, 0.0], [1e-8, 2e-4, 1.0])
    answer = controller([float(c) for c in summed.num[0][0]], [float(c) for c in summed.den[0][0]])
    return loaded.task, write_answer(tmp_path, answer)


def test_the_good_reference_with_a_small_derivative_kick_fails_the_peak(tmp_path: Path) -> None:
    task, answer = _fan_with_a_kick(tmp_path)
    record = score(_as(task, CONTROL_SCORER_VERSION), answer)
    assert not _peak(record)["passed"] and not record["passed"]
    # The kick alone tops at 0.05 / (1e-4 e) = 184 N*m, on the reference's own output.
    assert _peak(record)["measured"]["value"] > 0.05 / (1e-4 * math.e)


def test_a_task_of_the_version_before_keeps_its_reading_and_its_verdict(tmp_path: Path) -> None:
    task, answer = _fan_with_a_kick(tmp_path)
    assert task.scorer.version == EVEN != CONTROL_SCORER_VERSION
    record = score(task, answer)
    assert _peak(record)["passed"]
    assert _peak(record)["measured"]["value"] == pytest.approx(15.0, rel=1e-6)


@pytest.mark.parametrize("version", [EVEN, CONTROL_SCORER_VERSION])
def test_a_score_names_the_version_that_judged_it(tmp_path: Path, version: str) -> None:
    task = _as(_task([1.0], [1.0, 1.0], 12.0), version)
    record = score(task, write_answer(tmp_path, controller([1.0], [1.0], gain=4.0)))
    assert record["scorer"]["version"] == version


@pytest.mark.parametrize("version", ["1.0.0", "1.3.0", "9.9.9"])
def test_a_version_the_scorer_does_not_hold_is_refused(tmp_path: Path, version: str) -> None:
    task = _as(_task([1.0], [1.0, 1.0], 12.0), version)
    with pytest.raises(TaskFormatError, match="asks for scorer"):
        score(task, write_answer(tmp_path, controller([1.0], [1.0])))


def test_a_measure_taken_without_a_score_reads_the_peak_by_the_task_s_version() -> None:
    from physgate.evaluation.per_role.answer import LtiTf

    task = _task([1.0], [1.0, 1.0], 12.0)
    answer = LtiTf.model_validate_json(json.dumps(_kicked(2.0, 0.01, 1e-4)))
    even = measure(_as(task, EVEN), answer)[0]["actuator_peak"]
    fine = measure(_as(task, CONTROL_SCORER_VERSION), answer)[0]["actuator_peak"]
    assert even is not None and even < 12.0
    assert fine is not None and fine > 0.01 / (1e-4 * math.e)


def test_the_top_of_a_kick_is_read_to_the_stated_tolerance(tmp_path: Path) -> None:
    # 4 (s + 1) / (e s + 1)^2 on 1 / (s (s + 1)). The loop's own answer moves the top by about e.
    e = 1e-4
    answer = controller([4.0, 4.0], [e * e, 2 * e, 1.0])
    task = _task([1.0], [1.0, 1.0, 0.0], 12.0)
    record = score(_as(task, CONTROL_SCORER_VERSION), write_answer(tmp_path, answer))
    assert _peak(record)["measured"]["value"] == pytest.approx(
        4.0 / (e * math.e), rel=effort.TOLERANCE
    )
    assert not _peak(record)["passed"]


def test_a_kick_is_scaled_by_the_reference_step(tmp_path: Path) -> None:
    e = 1e-4
    answer = controller([4.0, 4.0], [e * e, 2 * e, 1.0])
    task = _task([1.0], [1.0, 1.0, 0.0], 12.0, step=0.5)
    record = score(_as(task, CONTROL_SCORER_VERSION), write_answer(tmp_path, answer))
    assert _peak(record)["measured"]["value"] == pytest.approx(
        2.0 / (e * math.e), rel=effort.TOLERANCE
    )


@pytest.mark.parametrize("e", [1e-4, 1e-5, 1e-6])
def test_a_kick_before_the_plant_answers_is_read_with_a_delay(tmp_path: Path, e: float) -> None:
    # The top of 1.5 + a t / e^2 exp(-t / e), a = 0.02: the plant has not answered yet.
    task = _task([1.0], [1.0, 1.0], 5.0, delay=0.3)
    path = write_answer(tmp_path, _kicked(1.5, 0.02, e))
    assert _peak(score(_as(task, EVEN), path))["passed"]
    record = score(_as(task, CONTROL_SCORER_VERSION), path)
    # The gain's share of the output rises to 1.5 as the kick does: 1.5 at every instant.
    assert _peak(record)["measured"]["value"] == pytest.approx(
        1.5 + 0.02 / (e * math.e), rel=effort.TOLERANCE
    )
    assert not _peak(record)["passed"]


@pytest.mark.parametrize("delay", [1.0, 0.05, 1e-4])
def test_a_peak_after_the_plant_has_answered_is_read_with_a_delay(delay: float) -> None:
    # k d = 1.2: the peak is 1.2 + 1/2, in the second interval.
    peak = effort.step_peak(ct.tf([1.2 / delay], [1, 0]), ct.tf([1], [1]), delay, 80.0)
    assert peak == pytest.approx(1.7, rel=effort.TOLERANCE)


def test_a_delay_shorter_than_an_even_sample_is_not_dropped(tmp_path: Path) -> None:
    # The even step is 2 ms here and the delay 0.5 ms: read without it the output only rises to 1.
    delay = 5e-4
    task = _task([1.0], [1.0], 1.5, delay=delay)
    path = write_answer(tmp_path, controller([1.2 / delay], [1.0, 0.0]))
    assert _peak(score(_as(task, EVEN), path))["measured"]["value"] < 1.01
    row = _peak(score(_as(task, CONTROL_SCORER_VERSION), path))
    assert row["measured"]["value"] == pytest.approx(1.7, rel=effort.TOLERANCE)


def test_a_horizon_that_ends_before_the_peak_ends_the_reading_with_a_delay() -> None:
    # u = 1.2 t until the delay of 1 s: at a horizon of 0.5 s the output has reached 0.6.
    peak = effort.step_peak(ct.tf([1.2], [1, 0]), ct.tf([1], [1]), 1.0, 0.5)
    assert peak == pytest.approx(0.6, rel=0.05) and peak <= 0.6 + 1e-9


def test_an_output_that_stands_still_while_the_plant_moves_is_not_yet_at_rest() -> None:
    # 0.8 on -s / (s + 1), 0.5 s late. The output stands at its end value, 0.8, until the plant
    # has heard it. Then u = 0.8 (1 + u' - x), with u' the output one delay before and x what
    # the plant's lag has made of it: 0.8 (1 + 0.8) at 0.5 s, and its top at 1 s, where
    # x = 0.8 (1 - exp(-0.5)).
    peak = effort.step_peak(ct.tf([0.8], [1]), ct.tf([-1, 0], [1, 1]), 0.5, 20.0)
    top = 0.8 * (1 + 0.8 * (1 + 0.8) - 0.8 * (1 - math.exp(-0.5)))
    assert peak == pytest.approx(top, rel=effort.TOLERANCE)


def test_an_output_still_creeping_up_to_its_end_value_is_not_yet_at_rest() -> None:
    # k d = 0.2, below 1 / e: the output rises to 1 and never passes it, so 1 is its peak. Taken
    # for rest a hundredth short of it, the reading would be low, and equally low on half the step.
    peak = effort.step_peak(ct.tf([0.2], [1, 0]), ct.tf([1], [1]), 1.0, 200.0)
    assert peak == pytest.approx(1.0, rel=1e-5)


def test_an_output_not_yet_at_its_end_value_is_not_at_rest_though_no_state_moves() -> None:
    # 0.8 on a plant that is a gain of -0.5, 0.5 s late: neither holds a state. The output climbs
    # in steps, u = 0.8 (1 + 0.5 u'), towards 0.8 / (1 - 0.4).
    peak = effort.step_peak(ct.tf([0.8], [1]), ct.tf([-0.5], [1]), 0.5, 40.0)
    assert peak == pytest.approx(0.8 / 0.6, rel=1e-5)


@pytest.mark.parametrize("poles", [9, 15])
def test_a_kick_that_tops_late_in_its_own_decay_is_read(poles: int) -> None:
    # e s / (e s + 1)^n answers a step with (t / e)^(n-1) exp(-t / e) / (n-1)!, which tops at
    # t = (n-1) e: its modes have fallen by exp(-(n-1)) there. Samples given up or spread out too
    # soon miss the top, and two coarse readings can agree on the same wrong value. Fifteen
    # poles are more than an answer may have: they hold the margin.
    e, top_at = 1e-3, poles - 1
    lag = [math.comb(poles, i) * e ** (poles - i) for i in range(poles + 1)]
    peak = effort.step_peak(ct.tf([e, 0.0], lag), ct.tf([1.0], [1.0, 1.0]), 0.3, 20.0)
    top = top_at**top_at * math.exp(-top_at) / math.factorial(top_at)
    assert peak == pytest.approx(top, rel=effort.TOLERANCE)


@pytest.mark.parametrize("readings", [(2.0, 2.001), (2.001, 2.0)])
def test_of_two_readings_that_agree_the_larger_is_given(
    monkeypatch: pytest.MonkeyPatch, readings: tuple[float, float]
) -> None:
    given = iter(readings)
    monkeypatch.setattr(effort, "_direct_peak", lambda *_a: next(given))
    assert effort.step_peak(ct.tf([1.0], [1.0]), ct.tf([1.0], [1.0, 1.0]), 0.0, 1.0) == 2.001


def _ringing(w: float, damping: float) -> dict[str, Any]:
    """``1 + 0.5 w^2 / (s^2 + 2 z w s + w^2)``: rings near ``w`` and dies as ``exp(-z w t)``."""
    return controller([1.0, 2 * damping * w, 1.5 * w * w], [1.0, 2 * damping * w, w * w])


@pytest.mark.parametrize("delay", [None, 0.3], ids=["without a delay", "with a delay"])
def test_an_output_too_fast_to_follow_in_bounded_samples_fails_with_its_reason(
    tmp_path: Path, delay: float | None
) -> None:
    # Rings at 1e7 rad/s for some 40 s: about 1e10 samples would be needed.
    task = _task([1.0], [1.0, 1.0], 5.0, delay=delay)
    path = write_answer(tmp_path, _ringing(1e7, 1e-7))
    record = score(_as(task, CONTROL_SCORER_VERSION), path)
    assert record["answer_valid"] and not record["passed"]
    assert _peak(record)["measured"] is None and not _peak(record)["passed"]
    assert "cannot be read" in record.get("reason", "")
    assert next(r for r in record["specs"] if r["name"] == "stable")["measured"] is not None


def test_a_ringing_that_can_be_followed_is_read_and_not_refused(tmp_path: Path) -> None:
    # 1 + 0.5 (1 - cos(w t)) tops at 2 half a period in, before the plant has moved.
    w = 1e4
    task = _task([1.0], [1.0, 1.0], 2.5)
    record = score(_as(task, CONTROL_SCORER_VERSION), write_answer(tmp_path, _ringing(w, 1e-2)))
    top = 1.0 + 0.5 * (1.0 + math.exp(-1e-2 * math.pi))
    assert _peak(record)["measured"]["value"] == pytest.approx(top, rel=effort.TOLERANCE)
    assert _peak(record)["passed"] and "reason" not in record


def test_a_loop_that_grows_without_end_has_no_finite_peak() -> None:
    # An integrator on a delay is lost past k d = pi / 2.
    peak = effort.step_peak(ct.tf([20.0], [1, 0]), ct.tf([1], [1]), 1.0, 2000.0)
    assert peak == math.inf


@pytest.mark.parametrize("directory", PUBLISHED, ids=lambda p: f"{p.parts[-3]}-{p.name}")
def test_the_published_references_read_the_same_and_are_held_by_both_versions(
    directory: Path,
) -> None:
    loaded = load_task(directory)
    assert loaded.task.scorer.version == EVEN
    renewed = _as(loaded.task, CONTROL_SCORER_VERSION)
    for ref in loaded.references:
        old, new = (score(t, Path(ref.answer_path)) for t in (loaded.task, renewed))
        assert _peak(new)["measured"]["value"] == pytest.approx(
            _peak(old)["measured"]["value"], rel=effort.TOLERANCE
        )
        for record in (old, new):
            failed = {row["name"] for row in record["specs"] if not row["passed"]}
            assert record["passed"] if ref.fails is None else ref.fails in failed
        others = [
            [row for row in record["specs"] if row["metric"] != "actuator_peak"]
            for record in (old, new)
        ]
        assert others[0] == others[1] and old["passed"] == new["passed"]


def test_all_ten_published_tasks_that_bound_the_peak_are_held() -> None:
    assert len(PUBLISHED) == 10


@pytest.mark.parametrize("even", [math.nan, math.inf, 7.0])
def test_a_finer_reading_never_lowers_what_the_even_samples_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, even: float
) -> None:
    from physgate.evaluation.per_role.scorers import control

    monkeypatch.setattr(control, "actuator_peak", lambda *_a: even)
    task = _as(_task([1.0], [1.0, 1.0], 5.0), CONTROL_SCORER_VERSION)
    record = score(task, write_answer(tmp_path, controller([1.0], [1.0], gain=4.0)))
    assert not _peak(record)["passed"] and not record["passed"]


def test_a_delay_too_short_for_the_horizon_is_refused_once_the_samples_are_spent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The loop settles in seconds and the delay is 1 ms: thousands of intervals to walk.
    slow = ct.tf([2.0, 1.0], [1.0, 0.0]), ct.tf([1.0], [1.0, 1.0]), 1e-3, 80.0
    monkeypatch.setattr(effort, "MAX_SAMPLES", 20_000)
    with pytest.raises(effort.UnresolvedPeakError, match="more than 20000 samples"):
        effort.step_peak(*slow)


@pytest.mark.parametrize("delay", [0.0, 0.3], ids=["without a delay", "with a delay"])
def test_a_reading_too_coarse_is_taken_again_until_two_agree(
    monkeypatch: pytest.MonkeyPatch, delay: float
) -> None:
    # 1 + 0.5 (1 - cos(w t)), dying slowly, tops half a period in, before the plant has moved. Two
    # samples in 1/w read that top some 0.3 % low; the reading must still come within 0.1 %.
    w, damping = 1e4, 1e-1 if delay else 1e-2
    monkeypatch.setattr(effort, "SAMPLES_PER_MODE", 2)
    ringing = ct.tf([1.0, 2 * damping * w, 1.5 * w * w], [1.0, 2 * damping * w, w * w])
    peak = effort.step_peak(ringing, ct.tf([1.0], [1.0, 1.0]), delay, 0.29 if delay else 8.0)
    top = 1.5 + 0.5 * math.exp(-math.pi * damping / math.sqrt(1 - damping**2))
    assert peak == pytest.approx(top, rel=effort.TOLERANCE)
