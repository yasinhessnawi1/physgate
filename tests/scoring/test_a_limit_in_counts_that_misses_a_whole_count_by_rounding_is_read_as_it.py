"""A command limit counted in steps is read as the whole step it misses by a float's rounding.

The limit is a duty and the full scale a whole number of counts. Their product in floats can miss
the whole count that was meant: 0.55 of 400 counts comes out as 220.00000000000003, which failed a
bound of at most 220. A product within one part in 10^12 of a whole count is read as that count,
for every structure and so for either arm. Nothing else moves: a limit further off keeps the
number it had, a bound need not be whole, and an excess of more than that still fails.
"""

from __future__ import annotations

import json
import math
import os
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from test_a_whole_design_is_judged_never_on_an_unsourced_value import (
    _answer,
    _feedback,
    _m,
    _native,
    _plant,
    _scenario_module,
    _spec,
    _task,
)

from physgate.evaluation.whole.answer import parse_answer
from physgate.evaluation.whole.law import counts as law_counts

FULL_SCALES = (255, 320, 400, 1000, 1023)


def _document(limit: float, full_scale: int, controller: dict[str, Any] | None = None) -> bytes:
    """An answer in the present form, its limit and its full scale the ones given."""
    doc = _answer(controller or _feedback(command_limit=_m(limit, "1")), version=4)
    del doc["analysed_controller"]
    settings = doc["parameters"]
    settings["output_data_rate"] = settings.pop("gyro_output_data_rate")
    settings["output_data_rate"]["value"] = 210
    settings["pwm_full_scale"]["value"] = full_scale
    return json.dumps(doc).encode()


def _read(limit: float, full_scale: int) -> float:
    """What the measure reads of an answer's limit in counts."""
    value, reason = _scenario_module()._static(
        parse_answer(_document(limit, full_scale)), "command_limit_counts"
    )
    assert reason is None and isinstance(value, float)
    return value


def _verdict(tmp_path: Path, raw: bytes, op: str, bound: Any) -> tuple[str, float]:
    root = Path(os.path.realpath(tmp_path)) / "answers"
    root.mkdir(parents=True)
    (root / "answer.json").write_bytes(raw)
    task = _task([_spec("counts", "command_limit_counts", op, bound, "c5")])
    scenario = _scenario_module().WholeDesignScenario(task, _plant(), root=root, draft=True)
    record = scenario.record(root / "answer.json")
    (row,) = record["specs"]
    return row["verdict"], row["measured"]["value"]


@pytest.mark.parametrize("full_scale", FULL_SCALES)
def test_every_whole_limit_is_read_as_itself(full_scale: int) -> None:
    """Written as the quotient a program prints, and to 15 digits as the form asks."""
    off = 0
    for whole in range(1, full_scale + 1):
        printed = whole / full_scale
        off += printed * full_scale != whole
        for limit in (printed, float(f"{printed:.15g}")):
            assert _read(limit, full_scale) == whole, (whole, limit)
    assert off == (35 if full_scale == 400 else 0)


def test_the_limit_of_0_55_at_400_counts_meets_a_bound_of_220(tmp_path: Path) -> None:
    assert 0.55 * 400 == 220.00000000000003
    raw = _document(0.55, 400)
    for at, (op, bound) in enumerate(
        (
            ("<=", _m(220, "count")),
            (">=", _m(220, "count")),
            ("in", [_m(220, "count"), _m(220, "count")]),
        )
    ):
        assert _verdict(tmp_path / str(at), raw, op, bound) == ("pass", 220.0)
    assert _verdict(tmp_path / "below", raw, "<", _m(220, "count")) == ("fail", 220.0)
    assert _verdict(tmp_path / "above", raw, ">", _m(220, "count")) == ("fail", 220.0)


def test_the_kit_s_own_structure_and_a_law_are_read_the_same_way(tmp_path: Path) -> None:
    for whole in (28, 55, 110, 220, 300):
        native = _document(0.0, 400, _native(motor_speed_limit=whole))
        verdict = _verdict(tmp_path / f"n{whole}", native, "<=", _m(whole, "count"))
        assert verdict == ("pass", float(whole))
    form = Path(__file__).resolve().parents[2] / "src/physgate/evaluation/whole"
    doc = json.loads((form / "answer_form_example.json").read_text())
    doc["controller"]["command_limit"]["value"] = 0.55
    doc["parameters"]["pwm_full_scale"]["value"] = 400
    law = json.dumps(doc).encode()
    assert _verdict(tmp_path / "law", law, "<=", _m(220, "count")) == ("pass", 220.0)


@pytest.mark.parametrize("full_scale", FULL_SCALES)
@pytest.mark.parametrize("side", [-1, 1])
def test_a_limit_just_past_one_part_in_10_to_the_12_keeps_the_number_it_had(
    full_scale: int, side: int
) -> None:
    """Float by float over the edge: the reading parts exactly where the rule says."""
    whole = full_scale * 11 // 20
    limit = whole * (1 + side * 1e-12) / full_scale
    for _ in range(30):
        limit = math.nextafter(limit, whole / full_scale)
    seen = set()
    for _ in range(60):
        exact = Fraction(repr(limit)) * full_scale
        near = abs(exact - whole) <= Fraction(whole, 10**12)
        assert _read(limit, full_scale) == (whole if near else limit * full_scale), limit
        assert (_read(limit, full_scale) == whole) is near, limit
        seen.add(near)
        limit = math.nextafter(limit, side * math.inf)
    assert seen == {True, False}


def test_an_excess_of_more_than_one_part_in_10_to_the_12_still_fails(tmp_path: Path) -> None:
    over, under = 0.55 * (1 + 2e-12), 0.55 * (1 - 2e-12)
    verdict, value = _verdict(tmp_path / "over", _document(over, 400), "<=", _m(220, "count"))
    assert verdict == "fail" and value == over * 400 > 220
    verdict, value = _verdict(tmp_path / "under", _document(under, 400), ">=", _m(220, "count"))
    assert verdict == "fail" and value == under * 400 < 220


def test_a_bound_that_is_not_whole_and_a_limit_between_two_counts_are_not_touched(
    tmp_path: Path,
) -> None:
    half = _document(0.55125, 400)
    value = 0.55125 * 400
    assert _verdict(tmp_path / "at", half, "<=", _m(value, "count")) == ("pass", value)
    assert _verdict(tmp_path / "below", half, "<=", _m(220.4, "count")) == ("fail", value)
    whole = _document(0.55, 400)
    assert _verdict(tmp_path / "over", whole, "<=", _m(219.9999999999, "count"))[0] == "fail"
    assert _verdict(tmp_path / "under", whole, ">=", _m(220.0000000001, "count"))[0] == "fail"
    assert _verdict(tmp_path / "half", whole, "<=", _m(220.5, "count")) == ("pass", 220.0)


def test_a_limit_far_below_one_count_is_not_read_as_none() -> None:
    assert _read(1e-15, 400) == 1e-15 * 400 > 0


def test_no_other_metric_and_not_the_law_s_own_counts_are_read_so() -> None:
    module = _scenario_module()
    near = 1322 * (1 + 5e-13)
    doc = json.loads(_document(0.55 * (1 + 5e-13), 400))
    doc["parameters"]["encoder_counts_per_wheel_revolution"]["value"] = near
    read = parse_answer(json.dumps(doc).encode())
    assert module._static(read, "command_limit_counts") == (220.0, None)
    assert module._static(read, "command_limit") == (0.55 * (1 + 5e-13), None)
    assert module._static(read, "encoder_counts_per_wheel_revolution") == (near, None)
    assert near != 1322
    assert law_counts(1.0, 0.55, 400) == 220 and law_counts(0.55125, 1.0, 400) == 221


def test_a_record_of_the_measure_before_this_one_is_not_compared_in_silence() -> None:
    module = _scenario_module()
    assert module.MEASURE_VERSION == "1.2.0"
    said = module.measures_differ({"measure_version": "1.1.0"}, {"measure_version": "1.2.0"})
    assert said is not None and "1.1.0" in said and "1.2.0" in said
