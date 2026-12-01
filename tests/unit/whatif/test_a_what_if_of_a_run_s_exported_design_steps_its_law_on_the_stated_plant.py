"""A what-if of a run's exported design steps the export's law, in time, on the stated plant.

The source is a real export: the answer and the record the whole-design exporter wrote for a
recorded design's law (:mod:`whole_design_rig`). The model reads the answer held to its
record's digest, steps it on the frozen plant at its stated values, once as exported and once
with the changes, and carries both.

**What these rows hold, and where the rest is held.** The harness's environment never has the
numerical libraries the evaluation's time run needs, so the rows that hold this model to that
run live with the scorer's rows and run in its environment. Here the pieces are held to closed
forms and to the plant's own equations, the cuts to the delays they are made from, and the run
to what a balancing loop does. The two numbers of the unchanged run are held inside a band
about what the evaluation's own run gave on this export when the fixture was made (1.22772 m/s
held, 2.93717 deg after the push): a band and not a digit, because the command is rounded to
whole counts and a last bit grows until a count flips.

**Not held anywhere:** that the base curve is a record of the run. It is not one: the export
records no time run, and the record of a what-if says so in fixed words.
"""

from __future__ import annotations

import math

import pytest
from whole_design_rig import ANSWER, RECORD, Ask, design, doctored, what_if

from physgate.evaluation.whole import plant as plant_module
from physgate.whatif import whole_design
from physgate.whatif.exceptions import OUTSIDE_THE_DOMAIN, WhatIfRefusedError

#: What the evaluation's linear time run gave on this export, at the frozen plant's values.
EVALUATION_STEADY_SPEED = 1.22772
EVALUATION_PEAK_TILT = 2.93717
#: How far this model's numbers may lie from those: the evaluation's own second run, with a
#: perturbation of 1e-12 rad/s, moved them by 6e-5 m/s and 0.011 deg.
SPEED_BAND = 2e-3
TILT_BAND = 0.1


def test_the_export_is_read_with_each_coefficient_and_each_plant_parameter_in_its_unit() -> None:
    found = design()
    law = [p for p in found.listed if p.group == "law"]
    plant = [p for p in found.listed if p.group == "plant"]
    assert [(p.name, p.value, p.unit) for p in law] == [
        ("k_phi", -0.0054505, "1/rad"),
        ("k_rate", -0.0625146, "s/rad"),
        ("k_theta", -1.03529, "1/rad"),
        ("k_u", -0.346975, "1"),
        ("k_w", -0.038326, "s/rad"),
        ("leak", 0.999, "1"),
    ]
    assert [p.name for p in plant] == [f"plant_{n}" for n in plant_module.LOOP_INPUTS]
    stated = plant_module.parse_plant(whole_design.FROZEN_PLANT).parameters
    for p in plant:
        of = stated[p.name.removeprefix("plant_")]
        assert (p.value, p.unit) == (of.value, of.unit)
        assert (p.low, p.high) == (of.value / 10.0, of.value * 10.0)
        assert p.unit in p.domain
    assert all(p.unit and p.domain for p in found.listed)
    # The friction the powered loop does not read is not on the list.
    assert "plant_gearbox_friction" not in {p.name for p in found.listed}


def test_the_frozen_plant_read_at_load_is_the_one_the_evaluation_holds_by_digest() -> None:
    found = design().source.plant
    assert plant_module.FROZEN_PLANTS[found.sha256] == found.version == "v0"
    assert found.status == "frozen"


def test_the_unchanged_run_balances_reaches_the_demanded_speed_and_recovers_from_the_push() -> None:
    made = what_if(Ask("k_theta", -1.2))
    base = made.base.numbers
    assert base.fell_at is None
    assert base.steady_speed is not None and base.steady_speed.unit == "m/s"
    assert abs(base.steady_speed.value - EVALUATION_STEADY_SPEED) < SPEED_BAND
    assert base.peak_tilt_after_push is not None and base.peak_tilt_after_push.unit == "deg"
    assert abs(base.peak_tilt_after_push.value - EVALUATION_PEAK_TILT) < TILT_BAND
    assert base.updates_beyond_the_limit.value == 0
    times = made.x.values
    tilt, speed, command = (trace.values for trace in made.base.traces)
    assert [t.name for t in made.base.traces] == ["tilt", "ground_speed", "command"]
    assert [t.unit for t in made.base.traces] == ["rad", "m/s", "1"]
    # At rest until the reference moves, at 1 s: nothing is commanded and nothing moves.
    resting = [i for i, t in enumerate(times) if t < 1.0]
    assert resting and all(tilt[i] == speed[i] == command[i] == 0.0 for i in resting)
    # The push at 20 s kicks the tilt; the loop brings it back well inside the fall angle.
    after = [abs(tilt[i]) for i, t in enumerate(times) if t >= 20.0]
    assert max(after) > 5 * max(abs(tilt[i]) for i, t in enumerate(times) if 18.0 <= t < 20.0)
    assert max(after) < math.radians(10.0)
    assert times[0] == 0.0 and times[-1] == pytest.approx(24.0)


def test_the_base_is_the_same_whatever_is_changed_and_only_the_changed_run_moves() -> None:
    one = what_if(Ask("k_theta", -1.2))
    other = what_if(Ask("plant_wheel_radius", 0.045), Ask("leak", 0.99))
    assert one.base == other.base
    assert one.traces != one.base.traces
    assert other.traces != other.base.traces
    assert one.traces != other.traces
    assert [c.name for c in other.changed] == ["leak", "plant_wheel_radius"]
    assert other.parameters["leak"].value == 0.99
    assert other.parameters["plant_wheel_radius"].value == 0.045
    unchanged = {
        n: q for n, q in other.parameters.items() if n not in ("leak", "plant_wheel_radius")
    }
    assert unchanged == {n: q for n, q in one.parameters.items() if n in unchanged} | {
        "k_theta": one.changed[0].old
    }


def test_a_change_no_loop_survives_is_run_and_said_to_have_fallen_never_given_a_number() -> None:
    made = what_if(Ask("k_theta", 0.001))
    assert made.numbers.fell_at is not None and made.numbers.fell_at.unit == "s"
    assert 1.0 < made.numbers.fell_at.value < 20.0
    assert made.numbers.steady_speed is None
    assert made.numbers.peak_tilt_after_push is None
    # The base beside it is still the design's own.
    assert made.base.numbers.fell_at is None
    # A fallen run is frozen where it fell: the tilt stays past the fall angle to the end.
    assert abs(made.traces[0].values[-1]) > whole_design.FELL_TILT


def test_a_command_beyond_the_limit_is_counted() -> None:
    made = what_if(Ask("k_theta", -5.0))
    assert made.numbers.updates_beyond_the_limit.value > 0
    assert made.numbers.updates_beyond_the_limit.unit == "count"
    limit = made.fixed["command_limit"].value
    assert max(abs(v) for v in made.traces[2].values) <= limit


def test_a_segment_s_exact_hold_is_the_closed_form_where_one_is_known() -> None:
    # A double integrator: position and speed under a constant push.
    phi, gamma = whole_design.held([[0.0, 1.0], [0.0, 0.0]], [0.0, 1.0], 0.25)
    assert phi == [[1.0, 0.25], [0.0, 1.0]]
    assert gamma == pytest.approx([0.25**2 / 2, 0.25], rel=1e-15)
    # A decay with a constant input: the exponential and its integral.
    for rate, span in ((3.0, 0.0025), (40.0, 0.01), (250.0, 0.2)):
        phi, gamma = whole_design.held([[-rate]], [2.0], span)
        assert phi[0][0] == pytest.approx(math.exp(-rate * span), rel=1e-13)
        assert gamma[0] == pytest.approx(2.0 * (1 - math.exp(-rate * span)) / rate, rel=1e-13)
    # An oscillator: a rotation, held over a quarter turn.
    phi, _ = whole_design.held([[0.0, 1.0], [-1.0, 0.0]], [0.0, 0.0], math.pi / 2)
    assert phi[0] == pytest.approx([0.0, 1.0], abs=1e-14)
    assert phi[1] == pytest.approx([-1.0, 0.0], abs=1e-14)


def test_two_holds_one_after_the_other_are_the_hold_of_their_sum_on_the_real_plant() -> None:
    a, b = whole_design.continuous(plant_module.nominal(design().plant))
    first, first_in = whole_design.held(a, b, 0.004)
    second, second_in = whole_design.held(a, b, 0.006)
    whole, whole_in = whole_design.held(a, b, 0.010)
    for row in range(4):
        for col in range(4):
            composed = sum(second[row][k] * first[k][col] for k in range(4))
            assert composed == pytest.approx(whole[row][col], rel=1e-11, abs=1e-13)
        pushed = sum(second[row][k] * first_in[k] for k in range(4)) + second_in[row]
        assert pushed == pytest.approx(whole_in[row], rel=1e-11, abs=1e-13)


def test_the_plant_s_matrices_satisfy_the_plant_s_own_equations_of_motion() -> None:
    values = plant_module.nominal(design().plant)
    a, b = whole_design.continuous(values)
    c, mo = plant_module.bodies(values), plant_module.motor(values)
    r = c.wheel_radius
    assert a[0] == [0.0, 1.0, 0.0, 0.0]
    assert a[2] == [0.0, 0.0, 0.0, 1.0]
    # Any state and duty: the accelerations the matrices give balance both equations.
    theta, theta_d, v, u = 0.03, -0.4, 0.7, 0.35
    state = [theta, theta_d, 0.2, v]
    theta_dd = sum(a[1][k] * state[k] for k in range(4)) + b[1] * u
    phi_dd = (sum(a[3][k] * state[k] for k in range(4)) + b[3] * u) / r
    torque = (
        2.0
        * (mo.torque_constant / mo.resistance)
        * (u * mo.pack_voltage - mo.back_emf_constant * (v / r - theta_d))
    )
    assert (c.b + c.j) * phi_dd + (c.a - c.j) * theta_dd == pytest.approx(torque, rel=1e-10)
    assert (c.a - c.j) * phi_dd + (c.i_p + c.j) * theta_dd - c.mgh * theta == pytest.approx(
        -torque, rel=1e-10
    )
    # Upright with no command the plant falls: the tilt's own acceleration grows with the tilt.
    assert a[1][0] > 0


def test_a_period_is_cut_at_the_output_points_the_command_s_landing_and_the_reading() -> None:
    law = design().answer.controller
    found = whole_design.timing(
        float(law.period.value), float(law.sensor_delay.value), float(law.compute_delay.value)
    )
    # A 10 ms period: four output points; the command lands 4 ms in; the reading the law takes
    # at the next update was made 1/208 s before it.
    assert found.offsets == pytest.approx((0.0, 0.0025, 0.004, 0.005, 0.01 - 1 / 208, 0.0075, 0.01))
    assert (found.apply_cut, found.snapshot_cut) == (2, 4)
    assert (found.compute_periods, found.sensor_periods) == (0, 0)
    # Delays of whole periods cut nothing: they are counted in periods.
    whole = whole_design.timing(0.01, 0.02, 0.01)
    assert whole.offsets == pytest.approx((0.0, 0.0025, 0.005, 0.0075, 0.01))
    assert (whole.apply_cut, whole.snapshot_cut) == (0, None)
    assert (whole.compute_periods, whole.sensor_periods) == (1, 2)
    periods, fraction = whole_design.split(0.014, 0.01)
    assert periods == 1 and fraction == pytest.approx(0.004)
    assert whole_design.output_points(1.0) == 400
    assert whole_design.output_points(0.001) == 1


def test_the_reference_stands_ramps_and_then_runs_at_the_demanded_speed() -> None:
    assert whole_design.reference_position(0.5) == 0.0
    assert whole_design.reference_position(1.0) == 0.0
    assert whole_design.reference_position(1.5) == pytest.approx(0.125)
    assert whole_design.reference_position(2.25) == pytest.approx(0.78125)
    later = whole_design.reference_position(10.0) - whole_design.reference_position(9.0)
    assert later == pytest.approx(whole_design.DEMAND_SPEED)
    found = whole_design.updates(0.01)
    assert (found.window_first, found.push, found.observed) == (1800, 2000, 400)


def test_a_run_is_thinned_to_the_most_samples_a_record_holds_and_keeps_its_last_one() -> None:
    made = what_if(Ask("k_theta", -1.2))
    assert len(made.x.values) == whole_design.MAX_SAMPLES
    assert made.model.settings["sample_stride"].value == 2
    assert made.x.values[1] == pytest.approx(0.02)
    for trace in (*made.traces, *made.base.traces):
        assert len(trace.values) == len(made.x.values)


def test_a_law_whose_run_would_cost_more_than_the_bound_is_refused_before_any_step() -> None:
    def heavy(answer: dict) -> None:  # type: ignore[type-arg]
        controller = answer["controller"]
        controller["period"]["value"] = 0.001
        extra = [
            {
                "name": f"filler_{n}",
                "unit": "rad",
                "terms": [{"sign": 1, "of": "tilt"} for _ in range(12)],
            }
            for n in range(26)
        ]
        controller["lines"] = extra + controller["lines"]

    answer, record = doctored(heavy)
    found = design(answer, record)
    assert whole_design.work(found.answer.controller) > whole_design.MAX_WORK
    with pytest.raises(WhatIfRefusedError) as refused:
        whole_design.run_whole_design(found, [Ask("k_theta", -1.2)])
    assert refused.value.kind == OUTSIDE_THE_DOMAIN
    assert "refused before any step" in str(refused.value)
    # The recorded design's own law is far inside the bound.
    assert whole_design.work(design(ANSWER, RECORD).answer.controller) * 10 < whole_design.MAX_WORK
