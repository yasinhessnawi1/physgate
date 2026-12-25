"""Every recorded value is judged or refused, and an answer says no more than the values show.

A failing value cannot be lost to a misspelt name, a wrong sign or another unit; a value that
does not say which axis it is for can show a fault and no more; and the best answer is "number
within limit", never "met".
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, get_args

import pytest
from library_files import SHEET, VALUES, Change, answers, changed, clause, lines

from physgate.brief_library.judge import ORDER, Answer, judge, passes, worst
from physgate.brief_library.sheet import (
    LibraryFileError,
    load_sheet,
    load_values,
    values_problems,
)

SHEET_SHA256 = "efbe559ce10be46abfe7f07e17f0b9ea63d528a0f1dd760b816a755d1fb5282b"


def _set(name: str, for_: object = None, **fields: Any) -> Change:
    return lambda values: [one.update(fields) for one in lines(values, name, for_)]


def _drop(name: str, keep: Callable[[dict[str, Any]], bool]) -> Change:
    def change(values: dict[str, Any]) -> None:
        values["values"] = [one for one in values["values"] if one["clause"] != name or keep(one)]

    return change


def test_no_answer_says_met() -> None:
    assert get_args(Answer) == ORDER
    assert ORDER == (
        "not met",
        "records disagree",
        "not shown",
        "given",
        "number within limit",
    )
    assert worst(["number within limit", "given", "not met", "not shown"]) == "not met"


def test_a_large_negative_error_is_not_within_an_upper_limit() -> None:
    found = answers(_set("15a", ["tilt"], value=-0.5))["15"]
    instances = {one.name: one.answer for one in found.clauses[0].instances}
    assert instances == {"pan": "records disagree", "tilt": "not met"}
    assert found.answer == "not met"


def test_an_axis_no_value_names_is_not_shown() -> None:
    assert answers(_drop("7a", lambda one: one["for"] != ["pan"]))["7"].answer == "not shown"


def test_a_value_that_does_not_say_its_axis_never_earns_a_pass() -> None:
    assert answers(_drop("8a", lambda one: one["value"] < 0.196))["8"].answer == "not shown"
    assert answers(_drop("8a", lambda one: one["value"] > 0.196))["8"].answer == "not met"


def test_a_value_that_repeats_the_brief_is_given() -> None:
    assert answers(_set("6a", basis="given"))["6"].answer == "given"


def test_one_value_of_the_design_s_own_beside_a_given_one_is_a_number_within_limit() -> None:
    def change(values: dict[str, Any]) -> None:
        values["values"].append({**lines(values, "6a")[0], "basis": "given"})

    assert answers(change)["6"].answer == "number within limit"


def test_one_assumed_value_among_several_marks_the_answer() -> None:
    def change(values: dict[str, Any]) -> None:
        values["values"].append({**lines(values, "6a")[0], "assumed": True})

    assert not answers(lambda values: None)["6"].assumed
    assert answers(change)["6"].assumed


@pytest.mark.parametrize(
    ("clause", "number", "value", "unit", "answer"),
    [
        ("8a", "8", 0.196, "N*m", "not met"),  # less than
        ("6a", "6", 1.8, "A", "number within limit"),  # at most
        ("6a", "6", 1800, "mA", "number within limit"),
        ("6a", "6", 1.8000001, "A", "not met"),
        ("18a", "18", 2, "1", "number within limit"),  # at least
        ("18a", "18", 1.9999999, "1", "not met"),
        ("19a", "19", 99, "Hz", "number within limit"),  # 100 Hz and 1 % either side
        ("19a", "19", 101, "Hz", "number within limit"),
        ("19a", "19", 98.999, "Hz", "not met"),
        ("19a", "19", 101.001, "Hz", "not met"),
    ],
)
def test_a_value_on_its_limit_is_compared_exactly(
    clause: str, number: str, value: float, unit: str, answer: str
) -> None:
    def change(values: dict[str, Any]) -> None:
        _drop(clause, lambda one: one is lines(values, clause)[0])(values)
        line = lines(values, clause)[0]
        line.update(value=value, unit=unit, same_for_each_because="a test")
        line["for"] = [] if clause == "19a" else ["pan", "tilt"]

    assert answers(change)[number].answer == answer


@pytest.mark.parametrize(("value", "inside"), [(2, False), (2.0000001, True)])
def test_a_value_on_a_limit_it_must_be_above_does_not_pass(value: float, inside: bool) -> None:
    sheet = load_sheet(changed(SHEET, lambda s: clause(s, "18a")["limit"].update(op=">")))
    values = load_values(changed(VALUES, _set("18a", value=value)))
    line = next(one for one in values.values if one.clause == "18a")
    assert passes(sheet.value_clauses()["18a"], line) is inside


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (_set("6a", value=-1.35), "-1.35 is negative"),
        (_set("7a", ["pan"], **{"for": ["Pan"]}), "'Pan' is none of pan, tilt"),
        (_set("7a", ["pan"], **{"for": []}), "names none of pan, tilt"),
        (_set("7a", ["pan"], clause="7z"), "no value clause of that id"),
        (_set("1a", clause="1b"), "no value clause of that id"),
        (_set("16a", **{"for": ["pan"]}), "judged once"),
        (_set("16a", **{"for": "not stated"}), "judged once"),
        (_set("19a", unit="rad/s"), "another kind"),
        (_set("21b", unit="1"), "another kind"),
        (_set("6a", unit="10**10**10*A"), "is not a product of named units"),
    ],
)
def test_a_value_that_cannot_be_judged_is_refused_and_never_passed_over(
    change: Change, said: str
) -> None:
    sheet = load_sheet(SHEET.read_bytes())
    values = load_values(changed(VALUES, change))
    found = values_problems(values, sheet, SHEET_SHA256)
    assert [one for one in found if said in one], found
    with pytest.raises(LibraryFileError):
        judge(sheet, values)


def test_values_typed_against_another_sheet_are_refused() -> None:
    sheet = load_sheet(SHEET.read_bytes())
    values = load_values(VALUES.read_bytes())
    assert values_problems(values, sheet, SHEET_SHA256) == ()
    assert values_problems(values, sheet, "0" * 64) == (
        "the values were typed against another sheet than this one: its digest differs",
    )


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (_set("6a", value=True), "valid"),
        (_set("6a", value=10**30), "at most"),
        (_set("6a", note="x"), "Extra inputs"),
        (_set("6a", **{"for": ["pan", "pan"]}), "twice"),
        (
            lambda values: [one.pop("same_for_each_because") for one in lines(values, "6a")],
            "same_for_each_because",
        ),
    ],
)
def test_values_out_of_their_form_are_not_loaded(change: Change, said: str) -> None:
    with pytest.raises(LibraryFileError) as refused:
        load_values(changed(VALUES, change))
    assert said in str(refused.value)


@pytest.mark.parametrize("token", ["NaN", "-Infinity", "Infinity", "1e999"])
def test_a_value_that_is_no_finite_number_is_not_loaded(token: str) -> None:
    text = VALUES.read_text(encoding="utf-8")
    assert '"value": 1.35' in text
    with pytest.raises(LibraryFileError, match="finite"):
        load_values(text.replace('"value": 1.35', f'"value": {token}').encode())
