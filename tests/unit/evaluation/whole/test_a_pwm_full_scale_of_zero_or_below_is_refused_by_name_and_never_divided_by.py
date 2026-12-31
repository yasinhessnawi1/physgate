"""A PWM full scale of 0 counts, or below, is a refusal of the export by name.

A law's command is rounded to whole counts of the PWM full scale, and a law that keeps the
applied command in its memory divides those counts by it again. So a graph that held a full
scale of 0 ended the export of such a law in a division by zero. A full scale a person supplies
is held to the setting's own rule before anything is worked out, and the graph's is now held to
the same rule where it is 0 or below, and refused as ``answer_not_valid``.

A sample rate or a period of 0 was refused by name already, and the rows below hold it so. A
named structure's numbers are copied as the graph holds them, and those answers keep their bytes.
"""

from __future__ import annotations

import hashlib
import importlib
from pathlib import Path
from typing import Any

import pytest

from physgate.evaluation.whole.export import ExportError, record_path

rows: Any = importlib.import_module(
    "test_a_number_no_float_holds_is_refused_by_name_and_never_ends_the_export_in_an_error"
)
helpers: Any = rows.helpers
COEFFICIENTS: dict[str, Any] = rows.COEFFICIENTS
SETTINGS: dict[str, Any] = rows.SETTINGS

SCALES = pytest.mark.parametrize("scale", [0, 0.0, -0.0, -1, -1000, -0.5])


def _refused(record: Any, out: Path, reason: str, said: str) -> None:  # noqa: ANN401
    assert (record.status, record.law_reason) == ("law_unverified", reason), record.law_detail
    assert said in record.law_detail
    assert record.sha256 is None
    assert not out.exists() and not record_path(out).exists()


def _unapplied(document: dict[str, Any]) -> None:
    """The law with no applied command in its memory: nothing is divided by the full scale."""
    for state in document["memory"]:
        state.pop("applied", None)


def _out_of_scope(document: dict[str, Any]) -> None:
    document["lines"][-1]["terms"].append({"sign": 1, "number": 1.0, "of": "accelerometer"})


@SCALES
@pytest.mark.parametrize("law", ["applied", "not applied", "a term out of scope"])
def test_a_full_scale_of_zero_or_below_in_the_graph_is_refused_as_a_supplied_one_is(
    tmp_path: Path, law: str, scale: float
) -> None:
    edit = {"not applied": _unapplied, "a term out of scope": _out_of_scope}.get(law)
    raw = None if edit is None else rows._law(edit)
    settings = {**SETTINGS, "pwm_full_scale": (scale, "count")}
    record, out, _, _ = rows._export(tmp_path, raw, settings=settings)
    _refused(record, out, "answer_not_valid", "the PWM full scale the graph holds is refused: ")
    # In the very words the supplied one is refused in.
    left = {k: v for k, v in SETTINGS.items() if k != "pwm_full_scale"}
    (tmp_path / "supplied").mkdir()
    with pytest.raises(ExportError) as supplied:
        rows._export(
            tmp_path / "supplied", raw, settings=left, supplied={"pwm_full_scale": (scale, "count")}
        )
    words = str(supplied.value).split(" is refused: ", 1)[1].split(" [", 1)[0]
    assert words.startswith("pwm_full_scale is ") and words in record.law_detail


def test_a_full_scale_of_zero_in_another_unit_is_refused_too(tmp_path: Path) -> None:
    settings = {**SETTINGS, "pwm_full_scale": (0, "1")}
    record, out, _, _ = rows._export(tmp_path, settings=settings)
    _refused(record, out, "answer_not_valid", "the PWM full scale the graph holds is refused: ")


@pytest.mark.parametrize("scale", [1000, 0.25])
def test_a_full_scale_above_zero_is_still_held_to_the_vectors(tmp_path: Path, scale: float) -> None:
    settings = {**SETTINGS, "pwm_full_scale": (scale, "count")}
    record, out, _, _ = rows._export(tmp_path, settings=settings)
    _refused(record, out, "vector_not_reproduced", "the command is ")


# -- a rate or a period of 0 -----------------------------------------------------------------------


@pytest.mark.parametrize("rate", [0, 0.0, -5])
@pytest.mark.parametrize(
    ("name", "said"), [("output_data_rate", "the sensor delay"), ("update_rate", "the period")]
)
def test_a_rate_of_zero_or_below_is_refused_by_name(
    tmp_path: Path, name: str, said: str, rate: float
) -> None:
    held = {n: (rate, "Hz") if n == name else v for n, v in COEFFICIENTS.items()}
    settings = {n: (rate, "Hz") if n == name else v for n, v in SETTINGS.items()}
    record, out, _, _ = rows._export(tmp_path, coefficients=held, settings=settings)
    _refused(record, out, "units_do_not_balance", f"{said} is the reciprocal of {name!r}")


def _in_its_own_period(document: dict[str, Any]) -> None:
    """The law with its period stated by a quantity, and no term that reads it."""
    document["period"] = {"quantity": "my_period"}
    document["coefficients"]["step"] = "my_step"
    for line in document["lines"]:
        for term in line["terms"]:
            for key in ("coefficients", "per"):
                if key in term:
                    term[key] = ["step" if n == "period" else n for n in term[key]]


@pytest.mark.parametrize("read", [True, False], ids=["a term divides by it", "no term reads it"])
@pytest.mark.parametrize("period", [0, 0.0, -0.01])
def test_a_period_of_zero_or_below_is_refused_by_name(
    tmp_path: Path, period: float, read: bool
) -> None:
    held = {**COEFFICIENTS, "my_period": (period, "s"), "my_step": (0.01, "s")}
    law = rows._law(
        (lambda d: d.update(period={"quantity": "my_period"})) if read else _in_its_own_period
    )
    record, out, _, _ = rows._export(tmp_path, law, coefficients=held)
    reason = "answer_not_valid"
    if read:
        reason = "zero_divisor" if period == 0 else "vector_not_reproduced"
    _refused(record, out, reason, "")


# -- what was exported keeps its bytes -------------------------------------------------------------


@pytest.mark.parametrize("name", ["pwm_full_scale", "update_time", "motor_speed_limit"])
@pytest.mark.parametrize("value", [0, -1])
def test_a_named_structure_s_number_is_still_copied(tmp_path: Path, name: str, value: int) -> None:
    controller, settings = dict(rows.KIT), dict(rows.PRESENT)
    held = controller if name in controller else settings
    held[name] = (value, held[name][1])
    record, out = rows._export_named(tmp_path, controller, settings=settings)
    assert record.status == "exported"
    both = out.read_bytes() + record_path(out).read_bytes()
    assert hashlib.sha256(both).hexdigest() == DIGESTS[name, value]


#: The answer and its record, as the export wrote them before the refusal.
DIGESTS = {
    ("pwm_full_scale", 0): "20580ee30ce7c370434778b889a8fb48f583e11e29e1d28466fe6db8f31fb2e4",
    ("update_time", 0): "bee9ce8efad539a0c124752fb6b2bc1128cff6f02c80a731c498d4a07ae39a41",
    ("motor_speed_limit", 0): "d9846bd51a2613586343bfed7db398c61eee29d349653cb84e244808ab88cef5",
    ("pwm_full_scale", -1): "5275e98c53a244290b7061a9005af2bc6302356a78e3383a51b220174f003664",
    ("update_time", -1): "e3ceb418f21611ffd6352cc8704d2f9e7f3b6cd298c623cca1c4474fe79deb3a",
    ("motor_speed_limit", -1): "5350ad8fe2f9b4d0817677e77c8a30d38f358202b16c29b93640d07195c076a5",
}
