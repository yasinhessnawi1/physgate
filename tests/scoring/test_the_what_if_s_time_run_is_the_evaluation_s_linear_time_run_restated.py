"""The what-if's time run is the evaluation's linear time run, restated without its libraries.

The what-if of a run's exported design steps the export's law in the product's own process,
which never has the numerical libraries the evaluation's time run is written with, and never
imports the answer's reader (it reaches the tier code). So the what-if restates, in the
standard library, the plant's matrices, a segment's exact hold, the cuts of a period, the
timeline, the stepping and the reading of an exported answer. These rows hold each restated
piece to the evaluation's own, here, where both can be loaded:

- every number of the timeline and every bound of the answer's form, equal;
- the reading of a real export, equal to the scorer's reading of it;
- the matrices and each segment's hold, to 1e-12;
- the cuts, the update indices and the reference, equal;
- the whole run with the rounding to whole counts left out of both, to 1e-9: the smooth loop,
  where a last bit does not grow. Both the numbers read off it and the curves a what-if
  draws: the tilt, the ground speed and the command at every update, sample for sample;
- the whole run as it is, rounded, inside a stated band. The band is wide on purpose: the
  command is rounded to whole counts, so a difference in the last bit grows until a count
  flips, and the evaluation's own second run (its tilt rate moved by 1e-12 rad/s) differs from
  its first by as much. A row shows that too, so the band is read against it.

The export is the real one the what-if's own rows use: the exporter's answer and record for a
recorded design's law.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from physgate.evaluation.whole import answer as answer_module
from physgate.evaluation.whole import dynamic
from physgate.evaluation.whole import loop as loop_module
from physgate.evaluation.whole.answer import parse_answer
from physgate.evaluation.whole.export import record_path
from physgate.evaluation.whole.plant import LOOP_INPUTS, corners, nominal, parse_plant
from physgate.evaluation.whole.whatif import cli, whole_design
from physgate.ui import whatif as ui_whatif
from physgate.whatif.exceptions import WhatIfRefusedError

_TESTS = Path(__file__).resolve().parents[1]
_EXPORT = _TESTS / "unit" / "whatif" / "whole_design_export"
ANSWER = (_EXPORT / "answer.json").read_bytes()
RECORD = (_EXPORT / "answer.json.record.json").read_bytes()
_PLANT = parse_plant(whole_design.FROZEN_PLANT)
#: The band the rounded run is held in, about the evaluation's own numbers: some eight times
#: what the evaluation's own second run moves each by (6e-5 m/s and 0.011 deg, a row below),
#: since the two codes differ in the last bit at every step and not at the start alone.
SPEED_BAND = 5e-4
TILT_BAND = 0.1
SMOOTH = 1e-9


def _points() -> list[dict[str, float]]:
    return [nominal(_PLANT), *list(corners(_PLANT, LOOP_INPUTS))[:: 1024 // 5]]


def _design() -> whole_design.Design:
    return whole_design.read_design(
        ANSWER,
        RECORD,
        whole_design.FROZEN_PLANT,
        answer_name="answer.json",
        record_name="answer.json.record.json",
    )


# ── the numbers and the rules ────────────────────────────────────────────────────────────────


def test_every_number_of_the_timeline_is_the_evaluation_s_own() -> None:
    for name in (
        "REST_TIME", "RAMP_ACCELERATION", "DEMAND_SPEED", "PUSH_TIME", "HOLD_LENGTH",
        "SPEED_AVERAGE", "OBSERVE", "PUSH_RATE", "FELL_TILT", "OUTPUT_SPACING", "INDEX_TOLERANCE",
    ):  # fmt: skip
        assert getattr(whole_design, name) == getattr(dynamic, name), name
    assert whole_design.FRACTION_EPSILON == loop_module.FRACTION_EPSILON
    # The what-if pushes at the push's nominal size, the middle of the evaluation's band.
    assert dynamic.PUSH_BAND[1] == 0.0
    assert whole_design.LOOP_INPUTS == LOOP_INPUTS


def test_every_bound_an_exported_answer_is_held_to_is_the_answer_s_form_s_own() -> None:
    bounds = answer_module.FIELD_BOUNDS
    assert (
        bounds["period"].low,
        bounds["period"].high,
    ) == (whole_design.MIN_PERIOD, whole_design.MAX_PERIOD)
    assert whole_design.MAX_DELAY == answer_module.MAX_DELAY_SECONDS
    assert whole_design.MAX_DELAY == bounds["sensor_delay"].high == bounds["compute_delay"].high
    assert whole_design.MAX_DELAY_PERIODS == answer_module.MAX_DELAY_SAMPLES
    assert bounds["pwm_full_scale"].high == whole_design.MAX_FULL_SCALE
    assert whole_design.LAW_MAGNITUDE == answer_module.LAW_MAGNITUDE
    assert whole_design.MAX_ANSWER_BYTES == answer_module.MAX_ANSWER_BYTES
    assert (bounds["command_limit"].low, bounds["command_limit"].high) == (0.0, 1.0)
    assert bounds["command_limit"].low_open


def test_the_export_s_record_is_looked_for_where_the_exporter_writes_it() -> None:
    answer = Path("somewhere") / "answer.json"
    assert record_path(answer).name == f"{answer.name}{cli.EXPORT_RECORD_SUFFIX}"
    assert record_path(Path(ui_whatif.ANSWER_NAME)).name == ui_whatif.RECORD_NAME


def test_a_real_export_is_read_as_the_scorer_reads_it() -> None:
    mine = _design().answer
    theirs = parse_answer(ANSWER)
    law, scored = mine.controller, theirs.controller
    assert isinstance(scored, answer_module.SampledLaw)
    for name in ("period", "command_limit", "sensor_delay", "compute_delay"):
        ours, held = getattr(law, name), getattr(scored, name)
        assert (ours.value, ours.unit) == (held.value, held.unit), name
    assert {n: (q.value, q.unit) for n, q in law.coefficients.items()} == {
        n: (m.value, m.unit) for n, m in scored.coefficients.items()
    }
    include = {"memory", "lines", "command"}
    assert law.model_dump(include=include) == scored.model_dump(include=include)
    assert mine.parameters.pwm_full_scale.value == theirs.parameters.pwm_full_scale.value
    assert _design().record.answer_sha256 == json.loads(RECORD)["answer_sha256"]


def _changed(change: Any) -> bytes:
    stated = json.loads(ANSWER)
    change(stated)
    return json.dumps(stated).encode()


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["controller"]["period"].update(value=0.0005),
        lambda d: d["controller"]["period"].update(value=1.5),
        lambda d: d["controller"]["command_limit"].update(value=0),
        lambda d: d["controller"]["sensor_delay"].update(value=0.51),
        lambda d: d["controller"]["coefficients"]["k_theta"].update(value=1.1e6),
        lambda d: d["controller"]["coefficients"]["k_theta"].update(unit="rad"),
        lambda d: d["controller"]["lines"][0]["terms"][0].update(number=0),
        lambda d: d["controller"]["lines"][0]["terms"][0].update(of="tilt * tilt"),
        lambda d: d["parameters"]["pwm_full_scale"].update(value=400.5),
        lambda d: d["parameters"]["pwm_full_scale"].update(value=70000),
    ],
)
def test_an_answer_the_scorer_s_reader_does_not_take_whole_is_refused_here_too(change: Any) -> None:
    raw = _changed(change)
    with pytest.raises(Exception) as theirs:  # noqa: PT011 - the scorer's refusals are several
        parse_answer(raw)
    assert theirs.type.__name__ in ("TaskFormatError", "OutsideScope")
    record = json.loads(RECORD)
    import hashlib  # noqa: PLC0415

    record["answer_sha256"] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(WhatIfRefusedError):
        whole_design.read_export(raw, json.dumps(record).encode())


# ── the pieces ───────────────────────────────────────────────────────────────────────────────


def test_the_plant_s_matrices_are_the_margins_own_at_the_stated_values_and_at_corners() -> None:
    for values in _points():
        a, b = whole_design.continuous(values)
        theirs_a, theirs_b = loop_module.continuous(values)
        np.testing.assert_allclose(np.array(a), theirs_a, rtol=1e-12, atol=1e-15)
        np.testing.assert_allclose(np.array(b), theirs_b[:, 0], rtol=1e-12, atol=1e-15)


@pytest.mark.parametrize("span", [1e-6, 1.923e-4, 0.001, 0.0015, 0.0025])
def test_a_segment_s_exact_hold_is_the_margins_own_exponential(span: float) -> None:
    for values in _points():
        a, b = whole_design.continuous(values)
        phi, gamma = whole_design.held(a, b, span)
        theirs_phi, theirs_gamma = loop_module._held(  # noqa: SLF001 - the helper the run uses
            np.array(a), np.array(b)[:, None], span
        )
        np.testing.assert_allclose(np.array(phi), theirs_phi, rtol=1e-12, atol=1e-15)
        np.testing.assert_allclose(np.array(gamma), theirs_gamma[:, 0], rtol=1e-12, atol=1e-15)


TIMINGS = [
    (0.01, 1 / 208, 0.004),
    (0.01, 0.0, 0.0),
    (0.01, 0.02, 0.0073),
    (0.005, 0.0048, 0.0302),
    (0.001, 0.0123, 0.0),
    (0.02, 0.0, 0.025),
    (0.0025, 0.0025, 0.0025),
    (0.25, 0.1, 0.3),
    (1.0, 0.5, 0.5),
]


@pytest.mark.parametrize(("period", "sensor", "compute"), TIMINGS)
def test_a_period_is_cut_and_the_updates_counted_exactly_as_the_evaluation_does(
    period: float, sensor: float, compute: float
) -> None:
    mine = whole_design.timing(period, sensor, compute)
    theirs = dynamic.timing(period, sensor, compute)
    assert mine.offsets == theirs.offsets
    assert (mine.apply_cut, mine.snapshot_cut) == (theirs.apply_cut, theirs.snapshot_cut)
    assert (mine.compute_periods, mine.sensor_periods) == (
        theirs.compute_periods,
        theirs.sensor_periods,
    )
    ours, held = whole_design.updates(period), dynamic.updates(period)
    assert (ours.window_first, ours.push, ours.observed) == (
        held.window_first,
        held.push,
        held.observed,
    )
    assert whole_design.output_points(period) == dynamic.output_points(period)
    for delay in (sensor, compute):
        assert whole_design.split(delay, period) == loop_module._split(delay, period)  # noqa: SLF001


def test_the_reference_is_the_evaluation_s_at_every_instant() -> None:
    for step in range(0, 2401):
        t = step * 0.01
        assert whole_design.reference_position(t) == dynamic.reference_position(t)


def test_the_law_s_size_counts_what_the_evaluation_counts_and_each_factor_of_a_term() -> None:
    law = _design().answer.controller
    scored = parse_answer(ANSWER).controller
    assert isinstance(scored, answer_module.SampledLaw)
    terms = sum(len(line.terms) for line in scored.lines)
    factors = sum(len(t.coefficients) + len(t.per) for line in scored.lines for t in line.terms)
    # The evaluation counts a line and a term once each; a what-if's bound is on time in an
    # interpreter, so it weighs a term and counts each of its factors too.
    assert dynamic.law_size(scored) == len(scored.lines) + terms
    assert whole_design.law_size(law) == whole_design.law_size(scored)
    assert whole_design.law_size(law) == (
        len(scored.lines) + whole_design.TERM_WEIGHT * terms + factors
    )
    assert factors > 0 and whole_design.law_size(law) > dynamic.law_size(scored)


# ── the whole run ────────────────────────────────────────────────────────────────────────────


def _delays(law: Any, delays: tuple[float, float] | None) -> tuple[float, float]:
    """The two delays a row runs with: the export's own, or the row's."""
    if delays is not None:
        return delays
    return float(law.sensor_delay.value), float(law.compute_delay.value)


def _theirs(
    values: dict[str, float],
    coefficients: dict[str, float],
    delays: tuple[float, float] | None = None,
) -> dynamic.Result:
    read = parse_answer(ANSWER)
    law = read.controller
    assert isinstance(law, answer_module.SampledLaw)
    period = float(law.period.value)
    sensor, compute = _delays(law, delays)
    plan = dynamic.Plan(
        law=dynamic.compile_law(law, coefficients, period),
        period=period,
        sensor_delay=sensor,
        compute_delay=compute,
        command_limit=float(law.command_limit.value),
        full_scale=float(read.parameters.pwm_full_scale.value),
        points=(values,),
    )
    return dynamic.run(plan)


def _mine(
    values: dict[str, float],
    coefficients: dict[str, float],
    *,
    whole_counts: bool,
    delays: tuple[float, float] | None = None,
) -> whole_design.Stepped:
    answer = _design().answer
    law = answer.controller
    sensor, compute = _delays(law, delays)
    return whole_design.simulate(
        law,
        coefficients,
        period=float(law.period.value),
        sensor_delay=sensor,
        compute_delay=compute,
        command_limit=float(law.command_limit.value),
        full_scale=float(answer.parameters.pwm_full_scale.value),
        plant=values,
        whole_counts=whole_counts,
    )


def _coefficients(**changed: float) -> dict[str, float]:
    law = _design().answer.controller
    return {name: float(q.value) for name, q in law.coefficients.items()} | changed


CASES = [
    ({}, {}),
    ({"k_theta": -1.2}, {}),
    ({"k_w": -0.05, "leak": 0.99}, {}),
    ({}, {"wheel_radius": 0.041, "com_height": 0.03}),
    ({"k_phi": -0.008}, {"motor_no_load_speed": 60.0, "body_inertia": 0.0007}),
]


@pytest.mark.parametrize(("gains", "plant"), CASES)
def test_with_the_rounding_left_out_of_both_the_two_runs_agree_to_1e_9(
    monkeypatch: pytest.MonkeyPatch, gains: dict[str, float], plant: dict[str, float]
) -> None:
    def limited_only(duty: Any, limit: float, full_scale: float) -> Any:
        return np.minimum(np.maximum(duty, -limit), limit) * full_scale

    monkeypatch.setattr(dynamic, "counts_of", limited_only)
    values = nominal(_PLANT) | plant
    theirs = _theirs(values, _coefficients(**gains))
    mine = _mine(values, _coefficients(**gains), whole_counts=False)
    assert not theirs.fell_before[0] and mine.fell_at is None
    assert mine.steady_speed == pytest.approx(float(theirs.speed[0]), rel=SMOOTH)
    assert mine.peak_tilt == pytest.approx(float(theirs.peak[1][0]), rel=SMOOTH)
    push = whole_design.updates(0.01).push
    assert mine.speed[push] == pytest.approx(float(theirs.speed_at_push[0]), rel=SMOOTH)


#: (sensor delay, compute delay), s: none, whole periods, and fractions past a period, each
#: short enough that the recorded design's loop still balances.
DELAYS = [(0.0, 0.0), (0.01, 0.0), (0.0, 0.01), (0.0123, 0.0027), (0.0031, 0.0142)]


@pytest.mark.parametrize("delays", DELAYS)
def test_under_other_delays_the_two_smooth_runs_agree_to_1e_9_too(
    monkeypatch: pytest.MonkeyPatch, delays: tuple[float, float]
) -> None:
    def limited_only(duty: Any, limit: float, full_scale: float) -> Any:
        return np.minimum(np.maximum(duty, -limit), limit) * full_scale

    monkeypatch.setattr(dynamic, "counts_of", limited_only)
    values = nominal(_PLANT)
    theirs = _theirs(values, _coefficients(), delays)
    mine = _mine(values, _coefficients(), whole_counts=False, delays=delays)
    assert bool(theirs.fell_before[0]) == (mine.steady_speed is None)
    if mine.steady_speed is None:
        assert mine.fell_at == pytest.approx(float(theirs.fell_at[0]), rel=SMOOTH)
        return
    assert mine.steady_speed == pytest.approx(float(theirs.speed[0]), rel=SMOOTH)
    assert mine.peak_tilt == pytest.approx(float(theirs.peak[1][0]), rel=SMOOTH)


def _their_curves(
    values: dict[str, float], coefficients: dict[str, float], delays: tuple[float, float] | None
) -> tuple[list[float], list[float], list[float], list[float]]:
    """The evaluation's own stepper, one period at a time: the state at each update.

    Its run reads only numbers off the state; here the state itself is kept, as the what-if
    keeps it: the time, the tilt and the ground speed as each update begins, and the duty
    that update applies.
    """
    read = parse_answer(ANSWER)
    law = read.controller
    assert isinstance(law, answer_module.SampledLaw)
    period = float(law.period.value)
    sensor, compute = _delays(law, delays)
    plan = dynamic.Plan(
        law=dynamic.compile_law(law, coefficients, period),
        period=period,
        sensor_delay=sensor,
        compute_delay=compute,
        command_limit=float(law.command_limit.value),
        full_scale=float(read.parameters.pwm_full_scale.value),
        points=(values,),
    )
    tm = dynamic.timing(period, sensor, compute)
    u = dynamic.updates(period)
    radius, phis, gams = dynamic._segments(plan, tm)  # noqa: SLF001 - the run's own set-up
    sim = dynamic._Sim(plan, radius, phis, gams, tm)  # noqa: SLF001 - the run's own stepper
    times, tilt, speed, command = [], [], [], []
    for k in range(u.push + u.observed):
        if k == u.push:
            sim.branch(1, np.array([dynamic.PUSH_RATE]))
        times.append(k * period)
        tilt.append(float(sim.x[0, 0]))
        speed.append(float(sim.x[0, 3]))
        sim.period(k, in_hold=False, after_push=k >= u.push)
        command.append(float(sim.commands[-1][0]))
    return times, tilt, speed, command


@pytest.mark.parametrize("delays", [None, *DELAYS])
def test_the_curves_a_what_if_draws_are_the_evaluation_s_stepper_s_sample_for_sample(
    monkeypatch: pytest.MonkeyPatch, delays: tuple[float, float] | None
) -> None:
    def limited_only(duty: Any, limit: float, full_scale: float) -> Any:
        return np.minimum(np.maximum(duty, -limit), limit) * full_scale

    monkeypatch.setattr(dynamic, "counts_of", limited_only)
    values = nominal(_PLANT)
    times, tilt, speed, command = _their_curves(values, _coefficients(), delays)
    mine = _mine(values, _coefficients(), whole_counts=False, delays=delays)
    if mine.fell_at is not None:
        # Past a fall both are frozen; the curves are compared up to it.
        last = int(mine.fell_at / 0.01) - 1
        assert last > 100
    else:
        last = len(times)
    assert mine.times[: len(times)] == tuple(times)
    for theirs, ours, scale in (
        (tilt, mine.tilt, max(abs(v) for v in tilt[:last])),
        (speed, mine.speed, max(abs(v) for v in speed[:last])),
        (command, mine.command, max(abs(v) for v in command[:last])),
    ):
        assert scale > 0
        worst = max(abs(a - b) for a, b in zip(theirs[:last], ours[:last], strict=True))
        assert worst <= SMOOTH * scale
    # The curves move: the comparison is not of two flat lines.
    assert max(abs(v) for v in speed[:last]) > 1.0


@pytest.mark.parametrize(("gains", "plant"), CASES)
def test_as_it_is_run_rounded_the_two_runs_agree_inside_the_stated_band(
    gains: dict[str, float], plant: dict[str, float]
) -> None:
    values = nominal(_PLANT) | plant
    theirs = _theirs(values, _coefficients(**gains))
    mine = _mine(values, _coefficients(**gains), whole_counts=True)
    assert not theirs.fell_before[0] and mine.fell_at is None
    assert mine.steady_speed is not None and mine.peak_tilt is not None
    assert abs(mine.steady_speed - float(theirs.speed[0])) < SPEED_BAND
    assert abs(mine.peak_tilt - float(theirs.peak[1][0])) < TILT_BAND
    # The what-if counts every update beyond the limit; the evaluation counts those of the
    # hold window and of the push, so the what-if's count is never the smaller.
    assert mine.at_limit >= int(theirs.saturated_hold[0]) + int(theirs.saturated_push[1][0])


def test_the_evaluation_s_own_second_run_moves_its_numbers_by_as_much_as_the_band_is_for() -> None:
    read = parse_answer(ANSWER)
    law = read.controller
    assert isinstance(law, answer_module.SampledLaw)
    period = float(law.period.value)
    plan = dynamic.Plan(
        law=dynamic.compile_law(law, _coefficients(), period),
        period=period,
        sensor_delay=float(law.sensor_delay.value),
        compute_delay=float(law.compute_delay.value),
        command_limit=float(law.command_limit.value),
        full_scale=float(read.parameters.pwm_full_scale.value),
        points=(nominal(_PLANT),),
    )
    first = dynamic.run(plan)
    second = dynamic.run(plan, rate_offset=dynamic.SENSITIVITY_RATE_OFFSET)
    moved_speed = abs(float(first.speed[0]) - float(second.speed[0]))
    moved_tilt = abs(float(first.peak[1][0]) - float(second.peak[1][0]))
    # A push of the tilt rate by 1e-12 rad/s is far past the eleventh figure of either number.
    assert moved_speed > 1e-7
    assert moved_tilt > 1e-5
    assert moved_speed < SPEED_BAND
    assert moved_tilt < TILT_BAND


def test_a_loop_that_falls_falls_in_both_at_the_same_instant() -> None:
    values = nominal(_PLANT)
    theirs = _theirs(values, _coefficients(k_theta=0.001))
    mine = _mine(values, _coefficients(k_theta=0.001), whole_counts=True)
    assert bool(theirs.fell_before[0])
    assert mine.fell_at is not None and mine.steady_speed is None and mine.peak_tilt is None
    assert mine.fell_at == pytest.approx(float(theirs.fell_at[0]), abs=whole_design.OUTPUT_SPACING)
