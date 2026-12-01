"""A what-if is run only where the harness model reproduces the recorded series.

A series record names a script and no model, so the model is the record's own only when, run on
the record's unchanged inputs, it gives the recorded samples. The recorded curves here come from
code that is not the model: a closed form, and a script's own integration of the physical
equation, each written through the real series writer.

**The tolerance:** 1e-6 of the trace's largest magnitude, on every sample. The solver's own
difference from both independent curves is held below 1e-9 here, so the tolerance leaves it
three orders of margin; a curve 3e-6 away is refused and one 3e-7 away is run.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import what_if_rig as rig

from physgate.series.record import parse_record
from physgate.whatif.exceptions import BASE_CASE_NOT_REPRODUCED, WhatIfRefusedError
from physgate.whatif.models import TOLERANCE, model_of
from physgate.whatif.runner import Requested, run_what_if

HEAVIER = Requested("denominator_s2", 1.0)


def test_the_tolerance_is_one_millionth_of_the_trace_s_size() -> None:
    assert TOLERANCE == 1e-6


def test_the_base_case_of_a_closed_form_record_is_reproduced(tmp_path: Path) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    made = run_what_if(path, digest, [HEAVIER])
    (case,) = made.base_case
    recorded = parse_record(path.read_bytes()).traces[0]
    assert case.trace == "displacement"
    assert case.tolerance.model_dump() == {"value": 1e-6, "unit": "dimensionless"}
    assert case.scale.unit == case.largest_difference.unit == "mm"
    assert case.scale.value == pytest.approx(max(abs(v) for v in recorded.values), rel=1e-9)
    assert 0 < case.largest_difference.value < 1e-9 * case.scale.value


def test_the_base_case_of_a_record_integrated_by_its_own_script_is_reproduced(
    tmp_path: Path,
) -> None:
    path, digest = rig.recorded(tmp_path, rig.loop_script(), "loop_step")
    made = run_what_if(path, digest, [Requested("step", 2.0)])
    (case,) = made.base_case
    assert case.trace == "position"
    assert case.largest_difference.value < 1e-9 * case.scale.value
    # A step twice the size, of a linear system: twice the recorded response.
    recorded = parse_record(path.read_bytes()).traces[0].values
    for found, was in zip(made.traces[0].values, recorded, strict=True):
        assert found == pytest.approx(2.0 * was, abs=1e-8)


def test_the_model_run_on_the_record_s_own_inputs_is_the_closed_form(tmp_path: Path) -> None:
    # The solver alone, asked nothing of the base case's check: its curve is the closed form's
    # to a billionth of the trace's size, which only a solver of the order the module states
    # reaches at its step (one evaluation of the rate per step is a million times further off).
    path, _ = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    record = parse_record(path.read_bytes())
    (found,) = model_of(record).run(record, record.inputs)
    expected = [rig.spring_displacement_mm(t) for t in record.x.values]
    scale = max(abs(v) for v in expected)
    assert len(found) == len(expected)
    assert max(abs(a - b) for a, b in zip(found, expected, strict=True)) < 1e-9 * scale


def test_a_what_if_of_the_mass_is_the_closed_form_for_the_new_mass(tmp_path: Path) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    made = run_what_if(path, digest, [HEAVIER])
    (trace,) = made.traces
    assert (trace.name, trace.unit) == ("displacement", "mm")
    assert made.x == parse_record(path.read_bytes()).x
    expected = [rig.spring_displacement_mm(t, mass=1.0) for t in made.x.values]
    scale = max(abs(v) for v in expected)
    assert max(abs(a - b) for a, b in zip(trace.values, expected, strict=True)) < 1e-9 * scale
    # And it is not the recorded curve: the change is in the numbers.
    recorded = parse_record(path.read_bytes()).traces[0].values
    assert max(abs(a - b) for a, b in zip(trace.values, recorded, strict=True)) > 0.01 * scale


def test_a_new_value_in_another_unit_of_the_same_kind_is_the_same_what_if(tmp_path: Path) -> None:
    path, digest = rig.recorded(tmp_path, rig.spring_script(), "spring_step")
    in_kg = run_what_if(path, digest, [HEAVIER])
    in_g = run_what_if(path, digest, [Requested("denominator_s2", 1000, "g")])
    assert in_g.traces == in_kg.traces
    assert in_g.changed[0].new.model_dump() == {"value": 1000, "unit": "g"}
    assert in_g.changed[0].old.model_dump() == {"value": 0.5, "unit": "kg"}


def test_a_what_if_of_the_gain_is_what_the_script_gives_at_that_gain(tmp_path: Path) -> None:
    path, digest = rig.recorded(tmp_path / "a", rig.loop_script(), "loop_step")
    again, _ = rig.recorded(tmp_path / "b", rig.loop_script(gain=3.0), "loop_step")
    made = run_what_if(
        path, digest, [Requested("numerator_s0", 3.0), Requested("denominator_s0", 3.0)]
    )
    expected = parse_record(again.read_bytes()).traces[0].values
    scale = max(abs(v) for v in expected)
    found = made.traces[0].values
    assert max(abs(a - b) for a, b in zip(found, expected, strict=True)) < 1e-9 * scale


def test_a_record_whose_curve_is_not_its_inputs_is_refused(tmp_path: Path) -> None:
    # The curve of a 0.6 kg mass, recorded with a mass of 0.5 kg among its inputs.
    path, digest = rig.recorded(tmp_path, rig.spring_script(curve_mass=0.6), "spring_step")
    assert parse_record(path.read_bytes()).inputs["denominator_s2"].value == 0.5
    with pytest.raises(WhatIfRefusedError) as refused:
        run_what_if(path, digest, [HEAVIER])
    assert refused.value.kind == BASE_CASE_NOT_REPRODUCED
    assert "does not reproduce the recorded trace 'displacement'" in str(refused.value)


@pytest.mark.parametrize(("off_by", "runs"), [(3e-7, True), (3e-6, False)])
def test_a_curve_is_held_to_the_tolerance_on_the_trace_s_scale(
    tmp_path: Path, off_by: float, runs: bool
) -> None:
    script = rig.spring_script(curve_scale=1.0 + off_by)
    path, digest = rig.recorded(tmp_path, script, "spring_step")
    if runs:
        made = run_what_if(path, digest, [HEAVIER])
        difference = made.base_case[0].largest_difference.value / made.base_case[0].scale.value
        assert difference == pytest.approx(off_by, rel=0.01)
    else:
        with pytest.raises(WhatIfRefusedError) as refused:
            run_what_if(path, digest, [HEAVIER])
        assert refused.value.kind == BASE_CASE_NOT_REPRODUCED


def test_one_sample_off_is_enough_to_refuse(tmp_path: Path) -> None:
    record = rig.lag_record()
    record["traces"][0]["values"][3] += 1e-4
    path, digest = rig.seal(tmp_path, "lag_step.json", json.dumps(record).encode())
    with pytest.raises(WhatIfRefusedError) as refused:
        run_what_if(path, digest, [Requested("step", 2.0)])
    assert refused.value.kind == BASE_CASE_NOT_REPRODUCED


@pytest.mark.parametrize(
    ("silent", "changes"),
    [
        # No step, and a numerator of zero: the model gives zeros whatever its denominator is.
        ({"step": {"value": 0.0, "unit": "V"}}, [Requested("step", 1.0)]),
        (
            {"step": {"value": 0.0, "unit": "V"}},
            [Requested("step", 1.0), Requested("denominator_s1", 50.0)],
        ),
        ({"numerator_s0": {"value": 0, "unit": "dimensionless"}}, [Requested("numerator_s0", 1)]),
    ],
)
@pytest.mark.parametrize("zero", [0.0, -0.0])
def test_a_record_that_shows_no_response_is_refused_since_every_model_reproduces_it(
    tmp_path: Path, silent: dict[str, Any], changes: list[Requested], zero: float
) -> None:
    record = rig.lag_record()
    record["inputs"].update(silent)
    record["traces"][0]["values"] = [zero] * len(rig.LAG_TIMES)
    path, digest = rig.seal(tmp_path, "lag_step.json", json.dumps(record).encode())
    refused = None
    try:
        run_what_if(path, digest, changes)
    except WhatIfRefusedError as exc:
        refused = exc
    assert refused is not None, "a what-if was made of a record that shows no response"
    assert refused.kind == BASE_CASE_NOT_REPRODUCED
    assert "the recorded trace 'voltage' shows no response" in str(refused)


def test_one_sample_that_is_not_zero_is_a_response_to_be_reproduced(tmp_path: Path) -> None:
    record = rig.lag_record()
    record["inputs"]["step"] = {"value": 1e-9, "unit": "V"}
    record["traces"][0]["values"] = [1e-9 * v for v in rig.lag_record()["traces"][0]["values"]]
    path, digest = rig.seal(tmp_path, "lag_step.json", json.dumps(record).encode())
    made = run_what_if(path, digest, [Requested("step", 1.0)])
    assert made.base_case[0].scale.value == pytest.approx(1e-9, rel=1e-3)
