"""A whole design's phase margin is a distance where its loop is shown stable, and no verdict else.

A stable loop may cross a gain of 1 where its phase lies more than 180 degrees past -180. Read
with a sign, such a crossing is a large negative margin, though the loop is far from the critical
point there. The measure reads the smallest distance to -180 degrees over every crossing, either
way round, as the per-role control scorer does since its version 1.2.0. An unstable loop has no
margin at all, so no distance is ever read as one of its own.

The change is a new version of the measure. Each record names it, a record that names none is of
the version before, and two records of different versions are never compared in silence.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from test_a_whole_design_is_judged_never_on_an_unsourced_value import (
    COMPUTED_SPECS,
    STATIC_SPECS,
    _m,
    _plant,
    _scenario_module,
    _spec,
    _task,
)

from physgate.evaluation.whole import loop as loop_module
from physgate.evaluation.whole.convert import SiLoop
from physgate.evaluation.whole.plant import nominal, parse_plant

VALUES = nominal(parse_plant(_plant()))
#: The kit's own form with three gain crossings, at -127.5, -15.3 and +33.2 degrees from -180.
THREE = {"angle": 0.039, "ratio": 0.2819, "distance": 0.009226, "speed": 0.005803}


def _rising(angle: float, ratio: float, distance: float, speed: float) -> SiLoop:
    return SiLoop(
        incremental=True,
        angle=angle,
        rate=angle * ratio,
        distance=distance,
        speed=speed,
        decay=1.0,
        period=0.01,
        command_limit=0.75,
        sensor_delay=0.0048,
        compute_delay=0.002,
        factors=(),
    )


def _controller(loop: SiLoop) -> dict[str, Any]:
    """``loop`` as an answer's controller states it."""
    shared = {
        "period": _m(loop.period, "s"),
        "command_limit": _m(loop.command_limit, "1"),
        "sensor_delay": _m(loop.sensor_delay, "s"),
        "compute_delay": _m(loop.compute_delay, "s"),
        "angle_gain": _m(loop.angle, "1/rad"),
        "distance_gain": _m(loop.distance, "1/m"),
        "speed_gain": _m(loop.speed, "s/m"),
    }
    if loop.incremental:
        ratio = _m(loop.rate / loop.angle, "s")
        return {"structure": "incremental_rising_offset", "rate_ratio": ratio, **shared}
    return {"structure": "state_feedback", "rate_gain": _m(loop.rate, "s/rad"), **shared}


def _crossings(system: loop_module.System) -> list[float]:
    """This test's own reading: each gain crossing's phase above -180 degrees, wrapped."""
    w = np.logspace(-4, math.log10(math.pi / system.period), 4000)
    size = np.abs(loop_module.response(system, w)) - 1.0
    found = np.nonzero((size[:-1] > 0) != (size[1:] > 0))[0]
    part = size[found] / (size[found] - size[found + 1])
    at = loop_module.response(system, w[found] + part * (w[found + 1] - w[found]))
    return [(math.degrees(float(np.angle(a))) + 360.0) % 360.0 - 180.0 for a in at]


def _judged(tmp_path: Path, loop: SiLoop, bound: float) -> dict[str, Any]:
    """The record of ``loop`` as a new answer, on a task that asks for a phase margin."""
    root = Path(os.path.realpath(tmp_path)) / "answers"
    root.mkdir(parents=True)
    path = root / "answer.json"
    settings = {
        "update_rate": _m(100, "Hz"),
        "output_data_rate": _m(210, "Hz"),
        "gyro_full_scale": _m(1000, "deg/s"),
        "pwm_frequency": _m(20000, "Hz"),
        "pwm_full_scale": _m(400, "count"),
        "encoder_counts_per_wheel_revolution": _m(1322.9, "count"),
    }
    doc = {
        "form": "whole_run",
        "version": 4,
        "controller": _controller(loop),
        "parameters": settings,
    }
    path.write_text(json.dumps(doc))
    specs = [STATIC_SPECS[0], _spec("pm", "phase_margin", ">=", _m(bound, "deg"), "c15")]
    scenario = _scenario_module().WholeDesignScenario(_task(specs), _plant(), root=root, draft=True)
    record: dict[str, Any] = scenario.record(path)
    assert record["answer_valid"] is True, record
    return record


def _margin(record: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = next(r for r in record["specs"] if r["name"] == "pm")
    return row


def test_the_stable_loop_with_three_crossings_is_read_at_its_nearest_one() -> None:
    system = loop_module.system(VALUES, _rising(**THREE))
    assert loop_module.stable(system, 1.0)
    assert sorted(_crossings(system)) == pytest.approx([-127.5, -15.3, 33.2], abs=0.05)
    margins = loop_module.margins(VALUES, _rising(**THREE))
    assert margins.phase_margin == pytest.approx(15.3, abs=0.05)
    # Read as a loop that is not shown stable is, it keeps the sign it had.
    assert loop_module.phase_margin(system)[0] == pytest.approx(-127.5, abs=0.05)


@pytest.mark.parametrize(("bound", "verdict"), [(15.0, "pass"), (16.0, "fail"), (30.0, "fail")])
def test_its_record_holds_the_distance_and_is_judged_on_it(
    tmp_path: Path, bound: float, verdict: str
) -> None:
    record = _judged(tmp_path, _rising(**THREE), bound)
    assert _margin(record)["measured"]["value"] == pytest.approx(15.3, abs=0.05)
    assert _margin(record)["verdict"] == record["outcome"] == verdict


def _random_loops(count: int) -> list[SiLoop]:
    rng = np.random.default_rng(20261228)
    loops = []
    for at in range(count):
        scale = np.exp(rng.uniform(-1.5, 1.5, 4))
        if at % 2:
            kit = (0.1398 * scale[0], 0.14 * scale[1], 0.173 * scale[2], 0.0782 * scale[3])
            loops.append(_rising(*(float(k) for k in kit)))
        else:
            good = np.array([1.6643, 0.191, 0.2853, 1.3421]) * scale
            angle, rate, distance, speed = (float(k) for k in good)
            loops.append(
                SiLoop(
                    incremental=False,
                    angle=angle,
                    rate=rate,
                    distance=distance,
                    speed=speed,
                    decay=1.0,
                    period=0.01,
                    command_limit=0.75,
                    sensor_delay=0.0048,
                    compute_delay=0.002,
                    factors=(),
                )
            )
    return loops


def test_on_random_loops_a_stable_one_is_read_as_a_distance_and_an_unstable_one_never_passes(
    tmp_path: Path,
) -> None:
    stable = tempting = turned = 0
    for at, loop in enumerate(_random_loops(400)):
        system = loop_module.system(VALUES, loop)
        poles = np.abs(np.linalg.eigvals(loop_module.closed(system, 1.0)))
        margins = loop_module.margins(VALUES, loop)
        found = _crossings(system)
        nearest = min((abs(c) for c in found), default=math.inf)
        if float(np.max(poles)) > 1.0 + 1e-6:
            assert (margins.stable, margins.phase_margin) == (False, None), at
            if nearest >= 30.0 and tempting < 12:
                # Its crossings are all far from -180 degrees, and it still falls over.
                tempting += 1
                record = _judged(tmp_path / str(at), loop, 1.0)
                assert _margin(record)["verdict"] == record["outcome"] == "fail", at
                assert _margin(record)["measured"] is None, at
        elif margins.stable:
            stable += 1
            assert margins.phase_margin == pytest.approx(nearest, abs=0.05), at
            before = loop_module.phase_margin(system)[0]
            turned += before < 0
            # Whatever passed a bound above zero passes it still, with the same number.
            assert before < 0 or margins.phase_margin == before, at
    assert stable >= 40 and tempting >= 5 and turned >= 3, (stable, tempting, turned)


def test_each_record_names_the_measure_and_an_older_one_is_not_compared_in_silence(
    tmp_path: Path,
) -> None:
    module = _scenario_module()
    now = _judged(tmp_path, _rising(**THREE), 30.0)
    assert now["measure_version"] == module.MEASURE_VERSION == "1.1.0"
    before = {k: v for k, v in now.items() if k != "measure_version"}
    assert module.measure_version(now) == "1.1.0"
    assert module.measure_version(before) == "1.0.0"
    assert module.measures_differ(now, now) is None
    assert module.measures_differ(before, before) is None
    for pair in ((now, before), (before, now)):
        said = module.measures_differ(*pair)
        assert said is not None and "1.0.0" in said and "1.1.0" in said


def test_a_record_of_a_refused_answer_names_the_measure_too(tmp_path: Path) -> None:
    root = Path(os.path.realpath(tmp_path)) / "answers"
    root.mkdir()
    (root / "answer.json").write_text("{not json")
    scenario = _scenario_module().WholeDesignScenario(
        _task([STATIC_SPECS[0], COMPUTED_SPECS[1]]), _plant(), root=root, draft=True
    )
    assert scenario.record(root / "answer.json")["measure_version"] == "1.1.0"
