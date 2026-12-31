"""An answer in the present form states a sensor delay of at least one sample of its own sensor.

The rule is read in the answer itself, so it holds whichever arm wrote it and whatever structure
its controller is. It is decided on the two numbers as they are written, and a delay within one
part in 10^12 of 1 / the output data rate passes, so the quotient a program prints does: the bound
itself passes, and a number below it that no float can tell from it does not. A refusal has a
name of its own. An answer written in an earlier version was never told the rule and is read as it
was; where a new round is scored such an answer is refused by name, since the version is the
writer's own word and an older number would otherwise be a way round the rule.
"""

from __future__ import annotations

import copy
import json
import math
import time
from decimal import Decimal
from typing import Any

import pytest
from answer_form_cases import example

from physgate.evaluation.per_role.exceptions import TaskFormatError
from physgate.evaluation.whole import answer as answer_module
from physgate.evaluation.whole import export as export_module
from physgate.evaluation.whole import law as law_module
from physgate.evaluation.whole.answer import (
    AnswerRefused,
    OutsideScope,
    below_one_sample,
    parse_answer,
    parse_answer_scoped,
)

NAME = "sensor_delay_below_one_sample"


def _m(value: object, unit: str) -> dict[str, object]:
    return {"value": value, "unit": unit}


def _written(delay: str, rate: str, doc: dict[str, Any] | None = None) -> bytes:
    """The example (or ``doc``) with the two numbers written as these very texts."""
    doc = copy.deepcopy(doc or example())
    doc["controller"]["sensor_delay"]["value"] = "DELAY"
    doc["parameters"]["output_data_rate"]["value"] = "RATE"
    return json.dumps(doc).replace('"DELAY"', delay).replace('"RATE"', rate).encode()


FEEDBACK = {
    "structure": "state_feedback",
    "period": _m(0.01, "s"),
    "command_limit": _m(0.75, "1"),
    "sensor_delay": _m(0.01, "s"),
    "compute_delay": _m(0.002, "s"),
    "angle_gain": _m(1.6643, "1/rad"),
    "rate_gain": _m(0.191, "s/rad"),
    "distance_gain": _m(0.2853, "1/m"),
    "speed_gain": _m(1.3421, "s/m"),
}
NATIVE = {
    "structure": "native_incremental_rising_offset",
    "sensor_delay": _m(0.01, "s"),
    "compute_delay": _m(0.002, "s"),
    "update_time": _m(10, "ms"),
    "motor_speed_limit": _m(200, "count"),
    "angle_rate_ratio": _m(140, "ms"),
    "angle_response": _m(11, "1"),
    "distance_response": _m(73, "1"),
    "speed_response": _m(3300, "1"),
    "response_divisor": _m(100, "1"),
    "gear_ratio_coefficient": _m(111, "1"),
    "gyro_divisor": _m(29, "count*s/deg"),
    "angle_decay_numerator": _m(999, "1"),
    "angle_decay_denominator": _m(1000, "1"),
}


def _with(controller: dict[str, Any]) -> dict[str, Any]:
    doc = example()
    doc["controller"] = copy.deepcopy(controller)
    doc["parameters"]["gyro_sensitivity"] = _m(28.571, "count*s/deg")
    return doc


def _reading(raw: bytes, *, earlier_forms: bool = True) -> int | str:
    """The version an answer is read in, or the name of what refuses it (its class for no name)."""
    try:
        return parse_answer_scoped(raw, earlier_forms=earlier_forms)[0].version
    except OutsideScope as refusal:
        return refusal.name
    except AnswerRefused as refusal:
        return refusal.name
    except TaskFormatError:
        return "not an answer"


@pytest.mark.parametrize(
    ("delay", "rate"),
    [
        ("0.01", "100"),
        ("1e-2", "1E+2"),
        ("0.0100", "100.0"),
        ("0.0048828125", "204.8"),
        ("0.008333333333333334", "120"),
        ("0.008333333333333333", "120"),
        ("0.0099999999999999999999999", "100"),
        ("0.01", "99.9999999999999999999999"),
        # Their product is 1 - 10^-12 exactly: the bound itself.
        ("0.00999999999999", "100"),
        ("0.01", "99.9999999999"),
        ("0.499999999999500", "2"),
        ("0.5", "2"),
        ("0.02", "208"),
    ],
)
def test_a_delay_at_one_sample_or_within_one_part_in_10_to_the_12_of_it_is_read(
    delay: str, rate: str
) -> None:
    assert _reading(_written(delay, rate)) == 4


@pytest.mark.parametrize(
    ("delay", "rate"),
    [
        ("0", "120"),
        ("0.0048", "208"),
        ("0.00999999999998", "100"),
        ("0.00999999999998999", "100"),
        # Each of these is at the bound as a float, and below it as written.
        ("0.00999999999998999999999999999999", "100"),
        ("0.01", "99.99999999989999999999999999999"),
        # Zero as a float, and far too small to write out.
        ("1e-400", "120"),
        ("1e-999999999", "120"),
        ("0.5", "1e-300"),
    ],
)
def test_a_delay_below_one_sample_is_refused_by_its_own_name(delay: str, rate: str) -> None:
    with pytest.raises(AnswerRefused) as refusal:
        parse_answer(_written(delay, rate))
    assert refusal.value.name == NAME
    assert NAME in str(refusal.value) and "malformed" not in str(refusal.value)
    assert isinstance(refusal.value, TaskFormatError)


def test_the_floats_of_a_delay_just_below_the_bound_would_have_passed_it() -> None:
    bound, below = Decimal("0.00999999999999"), Decimal("0.00999999999998999999999999999999")
    assert float(below) == float(bound)
    assert not below_one_sample(bound, 100)
    assert not below_one_sample(float(bound), 100)
    assert below_one_sample(below, 100)


def _found(delay: float, rate: int) -> dict[str, tuple[Any, str, tuple[str, ...]]]:
    """A graph's named loop whose sensor delay is held as ``delay``."""
    held = {n: (m["value"], m["unit"]) for n, m in FEEDBACK.items() if isinstance(m, dict)}
    held |= {"sensor_delay": (delay, "s"), "output_data_rate": (rate, "Hz")}
    return {n: (value, unit, ("control.loop",)) for n, (value, unit) in held.items()}


def _interface(rate: float) -> dict[str, dict[str, Any]]:
    """The control module's node, and an interface node that states the sensor's rate."""
    quantity = {"value": rate, "unit": "Hz", "written_by": "electrical"}
    names = [*FEEDBACK, "output_data_rate"]
    loop = {n: {"written_by": "control"} for n in names if n != "structure"}
    return {
        "control.loop": {"kind": "module", "quantities": loop},
        "interface.imu": {"kind": "interface", "quantities": {"output_data_rate": quantity}},
    }


def test_the_quotient_a_program_prints_passes_at_every_whole_rate_from_both_arms() -> None:
    """At 1 Hz the delay is past the form's longest, so the rule alone is asked there."""
    assert not below_one_sample(1 / 1, 1)
    short = 0
    # A period of 0.1 s, so that half a second of delay is within the periods an answer may span.
    base = json.dumps(_with({**FEEDBACK, "period": _m(0.1, "s")}))
    for rate in range(2, 10_001):
        printed = repr(1 / rate)
        short += Decimal(printed) * rate < 1
        doc = json.loads(base)
        doc["controller"]["sensor_delay"]["value"] = json.loads(printed)
        doc["parameters"]["output_data_rate"]["value"] = rate
        assert _reading(json.dumps(doc).encode(), earlier_forms=False) == 4, rate
        # The harness's own check of the same number against its run's interface.
        held = export_module._named_timing(
            "state_feedback", _found(1 / rate, rate), _interface(rate)
        )
        assert held["sensor_delay"]["value"] == 1 / rate
    assert short > 5000  # the exact floor refused each of these


def _interface_takes(delay: float, rate: float) -> bool:
    try:
        export_module._named_timing("state_feedback", _found(delay, 100), _interface(rate))
    except law_module.LawRefused as refusal:
        assert refusal.code == "delay_or_limit_not_stated_by_the_interface"
        return False
    except ValueError as crash:
        msg = f"the check of a delay of {delay} s crashed: {crash}"
        raise AssertionError(msg) from crash
    return True


@pytest.mark.parametrize("rate", [3, 7, 100, 119, 120, 208, 6664, 99.9])
def test_the_interface_s_check_and_the_answer_s_rule_part_at_the_same_number(rate: float) -> None:
    """Float by float over the bound: neither check takes a number the other refuses."""
    bound = (1 - Decimal(10) ** -12) / Decimal(repr(rate))
    delay = float(bound)
    for _ in range(20):
        delay = math.nextafter(delay, 0)
    seen = set()
    for _ in range(40):
        want = Decimal(repr(delay)) * Decimal(repr(rate)) >= 1 - Decimal(10) ** -12
        assert _interface_takes(delay, rate) is want, delay
        assert below_one_sample(delay, rate) is not want, delay
        seen.add(want)
        delay = math.nextafter(delay, 1)
    assert seen == {True, False}


def test_a_delay_no_float_holds_does_not_crash_the_interface_s_check() -> None:
    assert _interface_takes(math.inf, 100)
    assert not _interface_takes(-math.inf, 100)
    assert not _interface_takes(5e-324, 100)


def test_numbers_as_long_as_an_answer_may_write_them_are_decided_exactly() -> None:
    # Forty significant digits each, the most a number of an answer may have.
    nines, zeros = "9" * 28, "0" * 28
    assert _reading(_written(f"0.00999999999999{zeros}", f"100.{'0' * 37}")) == 4
    assert _reading(_written(f"0.00999999999999{zeros[1:]}1", f"100.{'0' * 37}")) == 4
    assert _reading(_written(f"0.00999999999998{nines}", f"100.{'0' * 37}")) == NAME
    assert _reading(_written("0.01", f"99.9999999998{nines}")) == NAME


def test_a_number_as_long_as_a_file_can_hold_is_refused_or_decided_soon() -> None:
    nines, zeros = "9" * 25_000, "0" * 25_000
    begun = time.process_time()
    assert _reading(_written(f"0.00999999999999{zeros}", f"100.{zeros}")) == "number_too_long"
    assert _reading(_written(f"0.00999999999998{nines}", "100")) == "number_too_long"
    assert _reading(_written(f"0.{zeros}1", "100")) == NAME
    # The rule itself, on numbers no answer may write.
    assert not below_one_sample(Decimal(f"0.00999999999999{zeros}1"), Decimal(f"100.{zeros}"))
    assert below_one_sample(Decimal(f"0.00999999999998{nines}"), Decimal(f"100.{zeros}"))
    assert time.process_time() - begun < 10


@pytest.mark.parametrize("controller", [FEEDBACK, NATIVE], ids=lambda c: c["structure"])
def test_every_structure_is_held_to_it(controller: dict[str, Any]) -> None:
    doc = _with(controller)
    assert _reading(_written("0.01", "100", doc)) == 4
    assert _reading(_written("0.0099", "100", doc)) == NAME


def test_a_number_no_decimal_holds_is_a_refusal_whatever_the_structure() -> None:
    for doc in (example(), _with(FEEDBACK)):
        assert _reading(_written("1e-99999999999999999999999", "120", doc)) == "not an answer"


def test_the_compute_delay_has_no_floor() -> None:
    doc = example()
    doc["controller"]["compute_delay"]["value"] = 0
    assert _reading(_written("0.01", "100", doc)) == 4


def test_a_term_the_scorer_cannot_take_does_not_cover_a_delay_below_one_sample() -> None:
    doc = example()
    doc["controller"]["lines"][1]["terms"].append(
        {"sign": 1, "coefficients": ["k_rate"], "of": "accelerometer"}
    )
    assert _reading(_written("0.01", "100", doc)) == "out_of_scope"
    assert _reading(_written("0.0099", "100", doc)) == NAME


def _earlier(version: int) -> bytes:
    """An answer of an earlier version with no sensor delay at all."""
    doc = _with(FEEDBACK)
    doc["version"] = version
    doc["controller"]["sensor_delay"]["value"] = 0
    if version == 2:
        settings = doc["parameters"]
        settings["gyro_output_data_rate"] = settings.pop("output_data_rate")
    return json.dumps(doc).encode()


@pytest.mark.parametrize("version", [2, 3])
def test_an_answer_of_an_earlier_version_is_read_as_before_and_refused_in_a_new_round(
    version: int,
) -> None:
    raw = _earlier(version)
    assert _reading(raw) == version
    assert _reading(raw, earlier_forms=False) == "earlier_answer_form"


@pytest.mark.parametrize("version", [2, 3])
def test_the_refusal_of_an_earlier_version_names_both_rules_it_was_never_told(
    version: int,
) -> None:
    with pytest.raises(AnswerRefused) as refusal:
        parse_answer_scoped(_earlier(version), earlier_forms=False)
    said = str(refusal.value)
    assert f"written in version {version} of the form" in said
    assert "rules on the sensor delay and on a number's digits" in said


def test_an_earlier_version_is_refused_before_its_law_is_found_out_of_scope() -> None:
    doc = example()
    doc["version"] = 3
    doc["controller"]["lines"][1]["terms"].append(
        {"sign": 1, "coefficients": ["k_rate"], "of": "accelerometer"}
    )
    raw = json.dumps(doc).encode()
    assert _reading(raw) == "out_of_scope"
    assert _reading(raw, earlier_forms=False) == "earlier_answer_form"


@pytest.mark.parametrize("version", [1, 5, True, "4", None, [3], {"a": 1}])
def test_a_version_that_is_none_is_refused_either_way(version: object) -> None:
    doc = {**example(), "version": version}
    for earlier_forms in (True, False):
        assert _reading(json.dumps(doc).encode(), earlier_forms=earlier_forms) == "not an answer"


def test_the_present_version_is_read_in_a_new_round_and_is_the_example_s() -> None:
    read = _reading(json.dumps(example()).encode(), earlier_forms=False)
    assert read == answer_module.ANSWER_VERSION == example()["version"]
