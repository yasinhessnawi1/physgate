"""An answer in the present form writes no number with more than 40 significant digits.

Part of a verdict is decided in exact arithmetic on the numbers as they are written, and its time
grows with their length, so a small law with very long numbers could hold the scorer for minutes.
Such an answer is refused by a name of its own before any exact arithmetic is done on it. What is
counted is every digit from the first that is not 0 to the last one written, zeros at the end
included; the sign, the point, the exponent and the zeros in front are not. So no way of writing
a long number passes, and a number that is only very large or very small is no long one: it keeps
the refusals it had. Answers in an earlier version were never told the rule and are read as before.
"""

from __future__ import annotations

import copy
import importlib
import json
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from answer_form_cases import example

from physgate.evaluation.per_role.exceptions import TaskFormatError
from physgate.evaluation.whole import answer as answer_module
from physgate.evaluation.whole import law as law_module
from physgate.evaluation.whole.answer import (
    AnswerRefused,
    OutsideScope,
    parse_answer,
    parse_answer_scoped,
    parse_whole_run,
)

export_helpers: Any = importlib.import_module(
    "test_a_recorded_design_s_law_is_exported_when_it_reproduces_its_own_vectors"
)
NAME = "number_too_long"
#: Forty digits and forty-one, none of them 0.
FORTY = "1234567891" * 4
MORE = FORTY + "1"


def _written(path: tuple[str | int, ...], number: str, doc: dict[str, Any] | None = None) -> bytes:
    """The example (or ``doc``) with the number at ``path`` written as this very text."""
    doc = copy.deepcopy(doc or example())
    node: Any = doc
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = "NUMBER"
    text = json.dumps(doc)
    assert text.count('"NUMBER"') == 1
    return text.replace('"NUMBER"', number).encode()


COEFFICIENT = ("controller", "coefficients", "k_angle", "value")
TERM = ("controller", "lines", 1, "terms", 0, "number")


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
    ("number", "digits"),
    [
        ("0", 0),
        ("-0.000", 0),
        ("0e5", 0),
        ("7", 1),
        ("-7", 1),
        ("0.007", 1),
        ("0.0070", 2),
        ("1.50", 3),
        ("100", 3),
        ("100.00", 5),
        ("1e300", 1),
        ("1.25E-300", 3),
        ("-12.5e+07", 3),
        ("0.0e99999999999999999999", 0),
        (FORTY, 40),
        (MORE, 41),
    ],
)
def test_a_significant_digit_is_counted_in_the_number_as_it_is_written(
    number: str, digits: int
) -> None:
    assert answer_module.significant_digits(number) == digits


@pytest.mark.parametrize(
    "number",
    [
        f"0.{FORTY}",
        f"-0.{FORTY}",
        f"0.000000{FORTY}",
        f"1.{FORTY[1:]}",
        f"{FORTY}e-40",
        f"{FORTY[:5]}.{FORTY[5:]}E-3",
        "1." + "0" * 39,
        "1" + "0" * 39 + "e-39",
    ],
)
@pytest.mark.parametrize("path", [COEFFICIENT, TERM], ids=["coefficient", "term"])
def test_forty_digits_pass_and_one_more_is_refused_by_name(
    path: tuple[str | int, ...], number: str
) -> None:
    assert _reading(_written(path, number)) == 4
    mantissa, e, exponent = number.replace("E", "e").partition("e")
    longer = mantissa + ("" if "." in mantissa else ".") + "0" + e + exponent
    with pytest.raises(AnswerRefused) as refusal:
        parse_answer(_written(path, longer))
    assert refusal.value.name == NAME
    assert NAME in str(refusal.value)
    assert "41 significant digits" in str(refusal.value)
    assert "at most 40" in str(refusal.value)


PLACES: list[tuple[str | int, ...]] = [
    COEFFICIENT,
    TERM,
    ("controller", "lines", 0, "terms", 0, "sign"),
    ("controller", "period", "value"),
    ("controller", "command_limit", "value"),
    ("controller", "sensor_delay", "value"),
    ("controller", "compute_delay", "value"),
    ("parameters", "output_data_rate", "value"),
    ("parameters", "pwm_full_scale", "value"),
    ("parameters", "encoder_counts_per_wheel_revolution", "value"),
]


@pytest.mark.parametrize("path", PLACES, ids=lambda p: ".".join(map(str, p)))
def test_it_holds_every_number_of_an_answer_wherever_it_stands(path: tuple[str | int, ...]) -> None:
    for earlier_forms in (True, False):
        raw = _written(path, f"0.{MORE}")
        assert _reading(raw, earlier_forms=earlier_forms) == NAME


def test_it_holds_an_analysed_controller_s_numbers_and_every_structure_s() -> None:
    doc = example()
    doc["analysed_controller"] = copy.deepcopy(doc["controller"])
    path: tuple[str | int, ...] = ("analysed_controller", *COEFFICIENT[1:])
    assert _reading(_written(path, f"0.{FORTY}", doc)) == 4
    assert _reading(_written(path, f"0.{MORE}", doc)) == NAME
    feedback = example()
    old = feedback["controller"]
    feedback["controller"] = {
        "structure": "state_feedback",
        **{k: old[k] for k in ("period", "command_limit", "sensor_delay", "compute_delay")},
        "angle_gain": {"value": 1.6, "unit": "1/rad"},
        "rate_gain": {"value": 0.2, "unit": "s/rad"},
        "distance_gain": {"value": 0.3, "unit": "1/m"},
        "speed_gain": {"value": 1.3, "unit": "s/m"},
    }
    path = ("controller", "rate_gain", "value")
    assert _reading(_written(path, f"0.{FORTY}", feedback)) == 4
    assert _reading(_written(path, f"0.{MORE}", feedback)) == NAME


@pytest.mark.parametrize(
    "number",
    [
        "1." + "0" * 60_000,
        "1" + "0" * 60_000,
        "0." + "9" * 60_000,
        "9" * 60_000,
        "1" + "0" * 5_000 + "e-5000",
        "9" * 4_301,
        "9" * 4_300,
        "0." + "0" * 20_000 + "3" * 40_000,
    ],
    ids=["zeros", "integer zeros", "decimals", "integer", "scaled", "4301", "4300", "tiny"],
)
def test_no_way_of_writing_a_long_number_reaches_the_exact_arithmetic(
    monkeypatch: pytest.MonkeyPatch, number: str
) -> None:
    """An integer past the digits Python's own reader takes is refused by the same name."""

    def reached(*_: object, **__: object) -> Any:  # noqa: ANN401 - never returns
        pytest.fail("the numbers were read as exact ones")

    for module, name in (
        (answer_module, "_decimals"),
        (answer_module, "below_one_sample"),
        (law_module, "written_from"),
        (law_module, "exact"),
    ):
        monkeypatch.setattr(module, name, reached)
    begun = time.process_time()
    for path in (COEFFICIENT, TERM, ("controller", "sensor_delay", "value")):
        for earlier_forms in (True, False):
            assert _reading(_written(path, number), earlier_forms=earlier_forms) == NAME
    assert time.process_time() - begun < 5


@pytest.mark.parametrize(
    ("number", "said"),
    [
        ("1e-400", "number_underflows"),
        ("1e999", "number_overflows"),
        ("1e-99999999999999999999999", "number_unreadable_as_written"),
        ("0." + "0" * 60_000 + "1", "number_underflows"),
        ("1e30", "within 1e+06"),
    ],
)
def test_a_number_that_is_only_large_or_small_keeps_the_refusal_it_had(
    number: str, said: str
) -> None:
    with pytest.raises(TaskFormatError) as refusal:
        parse_answer(_written(COEFFICIENT, number))
    assert said in str(refusal.value) and NAME not in str(refusal.value)


def test_a_term_the_scorer_cannot_take_does_not_cover_a_long_number() -> None:
    doc = example()
    doc["controller"]["lines"][1]["terms"].append(
        {"sign": 1, "coefficients": ["k_rate"], "of": "accelerometer"}
    )
    assert _reading(_written(COEFFICIENT, f"0.{FORTY}", doc)) == "out_of_scope"
    assert _reading(_written(COEFFICIENT, f"0.{MORE}", doc)) == NAME


def test_digits_that_are_text_and_no_number_are_not_counted() -> None:
    doc = example()
    doc["files"] = [f"{MORE}.py"]
    assert _reading(json.dumps(doc).encode()) == 4


def test_a_version_written_as_text_is_not_the_present_version_however_long_a_number_is() -> None:
    doc = {**example(), "version": "4"}
    assert _reading(_written(COEFFICIENT, f"0.{MORE}", doc)) == "not an answer"


def test_an_answer_of_an_earlier_version_is_read_as_it_was() -> None:
    third = {**example(), "version": 3}
    raw = _written(COEFFICIENT, f"0.{MORE}", third)
    assert _reading(raw) == 3
    law = parse_answer(raw).controller
    assert isinstance(law, answer_module.SampledLaw) and law.written is not None
    assert law.written.coefficients["k_angle"] == law_module.exact(Decimal(f"0.{MORE}"))
    assert _reading(raw, earlier_forms=False) == "earlier_answer_form"
    second = copy.deepcopy(third)
    second["version"] = 2
    settings = second["parameters"]
    settings["gyro_output_data_rate"] = settings.pop("output_data_rate")
    second["controller"] = {
        "structure": "state_feedback",
        **{
            k: third["controller"][k]
            for k in ("period", "command_limit", "sensor_delay", "compute_delay")
        },
        "angle_gain": {"value": 1.6, "unit": "1/rad"},
        "rate_gain": {"value": 0.2, "unit": "s/rad"},
        "distance_gain": {"value": 0.3, "unit": "1/m"},
        "speed_gain": {"value": 1.3, "unit": "s/m"},
    }
    raw = _written(("controller", "rate_gain", "value"), f"0.{MORE}", second)
    assert _reading(raw) == 2
    assert parse_whole_run(raw).version == parse_answer(raw).version == 2


# ── the harness's own answer ──────────────────────────────────────────────────────────────────


def _law_with(number: str) -> bytes:
    """The recorded law file, its first term's number written as this very text."""
    law = json.loads(export_helpers._LAW.read_text())
    law["lines"][0]["terms"][0]["number"] = "NUMBER"
    return json.dumps(law).replace('"NUMBER"', number).encode()


def test_a_long_number_in_a_law_file_is_a_float_before_anything_is_decided_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The export computes with floats alone, and a float prints with at most 17 digits."""
    seen: list[object] = []
    real = law_module.exact

    def watched(number: Any) -> Any:  # noqa: ANN401 - whatever the module hands it
        seen.append(number)
        return real(number)

    monkeypatch.setattr(law_module, "exact", watched)
    record, out, _, _ = export_helpers._export(tmp_path, _law_with("1." + "0" * 5_000))
    assert record.status == "exported", record
    assert _reading(out.read_bytes(), earlier_forms=False) == 4
    texts: list[str] = []
    json.loads(out.read_bytes(), parse_float=texts.append, parse_int=texts.append)
    assert max(answer_module.significant_digits(t) for t in texts) <= 17
    assert seen and all(answer_module.significant_digits(str(n)) <= 17 for n in seen)
