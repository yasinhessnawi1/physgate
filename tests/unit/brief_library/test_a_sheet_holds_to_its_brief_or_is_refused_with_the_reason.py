"""A sheet states exactly the limits its brief prints, or it is refused and the reason is said.

Each rule is shown refusing the committed pan-tilt sheet after one change that breaks it. The
sheet passes as committed, so each refusal is that change's.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest
from library_files import BRIEF, CONFIRMED, SHEET, Change, changed, clause, problems

from physgate.brief_library.sheet import (
    MAX_FILE_BYTES,
    LibraryFileError,
    load_confirmations,
    load_sheet,
    sheet_notices,
    sheet_problems,
)


def _drop_16b(sheet: dict[str, Any]) -> None:
    sheet["criteria"]["16"]["clauses"].pop()


def _set(name: str, **fields: Any) -> Change:
    return lambda sheet: clause(sheet, name).update(fields)


def _limit(name: str, **fields: Any) -> Change:
    return lambda sheet: clause(sheet, name)["limit"].update(fields)


def test_the_committed_sheet_holds_and_names_what_it_judges_once() -> None:
    sheet = load_sheet(SHEET.read_bytes())
    assert sheet_problems(sheet, BRIEF.read_bytes()) == ()
    noticed = [notice.split()[1] for notice in sheet_notices(sheet, BRIEF.read_bytes())]
    assert noticed == ["4a", "13b", "13c", "19a"]
    assert len(sheet.value_clauses()) == 24


@pytest.mark.parametrize(
    ("change", "said"),
    [
        # Which criteria there are.
        (lambda s: s["criteria"].pop("31"), "criterion 31 of the brief is not in the sheet"),
        (
            lambda s: s["criteria"].update({"32": s["criteria"]["31"]}),
            "criterion 32 of the sheet is not in the brief",
        ),
        # Quotes.
        (_set("6a", quote="shall not excced 1.8 A"), "stands 0 times"),
        (_set("6a", quote="1.8-A Maximum Drive Current"), "stands 0 times"),
        (_set("20a", quote="1"), "stands 2 times"),
        (_set("22a", quote="30 s after the last edge"), "cuts a number"),
        # A number left out, and one hidden in another limit's quote.
        (_drop_16b, "criterion 16 states 2, which no quote of the sheet holds"),
        (
            _set("16a", quote="at most 1.0 s, with an overshoot of at most 2°"),
            "also holds 2, which is not its limit",
        ),
        # The printed number and unit.
        (_limit("6a", value=1.9), "its limit is 1.9 A, and the brief prints 1.8 A"),
        (_limit("6a", unit="mA"), "its limit is 1.8 mA, and the brief prints 1.8 A"),
        (_limit("1a", unit="percent"), "its limit is 110.25 percent"),
        (_limit("14a", unit="1"), "its limit is 1323 1, and the brief prints 1323 count"),
        (
            _limit("19a", tolerance={"value": 2, "unit": "percent"}),
            "its tolerance is 2 percent, and the brief prints 1 percent",
        ),
        (_set("19a", quote="100 Hz"), "does not hold the 2 numbers"),
        (_set("8a", quote="the maker's 2 kg·cm"), "cannot be read"),
        # Units and sets.
        (_limit("6a", unit="flurbs"), "is not one pint can read"),
        (_limit("19a", tolerance={"value": 1, "unit": "s"}), "of another kind"),
        (_set("7a", each="wheel"), "names no set"),
        # Ids.
        (_set("6a", id="7a"), "an id of criterion 6 is 6 and one letter"),
        (_set("1b", id="1a"), "the id is used twice"),
    ],
)
def test_a_sheet_that_does_not_hold_to_its_brief_is_refused(change: Change, said: str) -> None:
    found = problems(change)
    assert [one for one in found if said in one], found


def test_a_quote_may_not_stop_before_the_end_of_the_unit_it_is_read_by() -> None:
    # "1 m" stands in "1 ms": the unit is read from the brief, never from the shortened quote.
    def cut(sheet: dict[str, Any]) -> None:
        clause(sheet, "20a")["quote"] = "more than 1 m"
        clause(sheet, "20a")["limit"]["unit"] = "m"

    assert [one for one in problems(cut) if "the brief prints 1 ms" in one]


def _small(statement: str, limit: dict[str, Any], quote: str) -> tuple[str, ...]:
    brief = (
        f"# A lamp\n\n## Context\n\nA lamp.\n\n## Acceptance criteria\n\n1. {statement} [a note].\n"
    ).encode()
    sheet = {
        "format": "physgate.brief_sheet/1",
        "id": "lamp",
        "brief": {"path": "lamp.md", "sha256": hashlib.sha256(brief).hexdigest()},
        "sets": {},
        "criteria": {
            "1": {
                "clauses": [
                    {
                        "id": "1a",
                        "shown_by": "value",
                        "quantity": "a quantity",
                        "quote": quote,
                        "limit": limit,
                        "reads": "not_negative",
                        "once": "there is one lamp",
                    }
                ],
                "other_numbers": [],
            }
        },
    }
    return sheet_problems(load_sheet(json.dumps(sheet).encode()), brief)


def _within(value: float, unit: str, tolerance: float, tolerance_unit: str) -> dict[str, Any]:
    return {
        "op": "within",
        "value": value,
        "unit": unit,
        "tolerance": {"value": tolerance, "unit": tolerance_unit},
    }


@pytest.mark.parametrize(
    ("statement", "limit", "quote", "said"),
    [
        ("It is 5 V ± 1 V.", _within(5, "V", 1, "V"), "5 V ± 1 V", None),
        ("It is at least -5 V.", {"op": ">=", "value": 5, "unit": "V"}, "5 V", "a minus sign"),
        (
            "It is 5 V to 6 V.",
            _within(5, "V", 6, "V"),
            "5 V to 6 V",
            "no ± stands between",
        ),
        (
            "It is 50 % ± 2 %.",
            _within(50, "percent", 2, "percent"),
            "50 % ± 2 %",
            "in two ways",
        ),
        (
            "It is at most 60 degC.",
            {"op": "<=", "value": 60, "unit": "degC"},
            "at most 60 degC",
            "a zero of its own",
        ),
    ],
)
def test_a_limit_that_could_be_read_wrongly_is_refused(
    statement: str, limit: dict[str, Any], quote: str, said: str | None
) -> None:
    found = _small(statement, limit, quote)
    if said is None:
        assert found == ()
    else:
        assert [one for one in found if said in one], found


def _at_most(value: float, unit: str) -> dict[str, Any]:
    return {"op": "<=", "value": value, "unit": unit}


@pytest.mark.parametrize(
    ("quote", "limit", "said"),
    [
        # A number in round brackets is a restatement only where it is all the bracket holds.
        ("at most 5 A (5000 mA)", _at_most(5, "A"), None),
        ("at most 5 A (and at least 2 A)", _at_most(5, "A"), "also holds 2"),
        ("at most 5 A (2 A or more)", _at_most(5, "A"), "also holds 2"),
        ("at most 5 A (5000 mA) (2 A)", _at_most(5, "A"), "also holds 2"),
        ("at most 5 A when warm (2 A)", _at_most(5, "A"), "also holds 2"),
        # A number whose point or thousands comma this check does not read.
        ("at most .5 V", _at_most(5, "V"), "only a part of a longer number"),
        ("0,5 V", _at_most(5, "V"), "0 is only a part of a longer number"),
        ("1,000 A", _at_most(1, "1"), "1 is only a part of a longer number"),
        ("5 V ± .1 V", _within(5, "V", 1, "V"), "only a part of a longer number"),
        # A unit that goes on after its first word.
        ("at most 2 N m", _at_most(2, "N"), "cannot be read"),
        ("at most 2 rad / s", _at_most(2, "rad"), "cannot be read"),
        ("at most 2 N * m", _at_most(2, "N"), "cannot be read"),
        ("at most 2 N · m", _at_most(2, "N"), "cannot be read"),
        ("at most 2 degrees per second", _at_most(2, "degrees"), "cannot be read"),
        ("at most 2 m2", _at_most(2, "m"), "cannot be read"),
        ("5 V ± 1 V per second", _within(5, "V", 1, "V"), "cannot be read"),
        ("at most 2 counts per output revolution", _at_most(2, "count"), None),
        ("at most 2 A at any time", _at_most(2, "A"), None),
        # A printed power.
        ("at most 5 m²", _at_most(5, "m**2"), None),
        ("at most 5 g/cm³", _at_most(5, "g/cm**3"), None),
        ("at most 5 m²", _at_most(5, "m"), "the brief prints 5 m**2"),
    ],
)
def test_a_quote_is_read_to_the_end_of_its_number_its_unit_and_its_bracket(
    quote: str, limit: dict[str, Any], said: str | None
) -> None:
    found = _small(f"It is {quote}.", limit, quote)
    if said is None:
        assert found == ()
    else:
        assert [one for one in found if said in one], found


@pytest.mark.parametrize("printed", ["2 per second", "2 updates per second", "2 square metres"])
def test_a_unit_after_a_word_is_not_read_as_a_plain_number(printed: str) -> None:
    # Without a word that sets a bound the brief's own form lets such a figure stand.
    found = _small(f"It makes {printed}.", _at_most(2, "1"), printed)
    assert [one for one in found if "cannot be read" in one], found


def test_a_sheet_is_for_the_bytes_of_one_brief() -> None:
    sheet = load_sheet(SHEET.read_bytes())
    found = sheet_problems(sheet, BRIEF.read_bytes() + b"\n")
    assert len(found) == 1
    assert "digest differs" in found[0]


def test_a_text_that_is_no_brief_has_no_sheet() -> None:
    text = b"# Only a title\n"
    sheet = load_sheet(
        changed(SHEET, lambda s: s["brief"].update(sha256=hashlib.sha256(text).hexdigest()))
    )
    found = sheet_problems(sheet, text)
    assert len(found) == 1
    assert "## Acceptance criteria" in found[0]


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (_set("6a", once="both"), "exactly one of `each`"),
        (lambda s: clause(s, "6a").pop("each"), "exactly one of `each`"),
        (lambda s: clause(s, "6a").pop("reads"), "Field required"),
        (_set("6a", reads="signed"), "signed_because"),
        (_set("6a", note="x"), "Extra inputs"),
        (_set("6a", quantity="hidden \u202e text"), "U+202E"),
        (_limit("6a", value=True), "valid"),
        (_limit("6a", tolerance={"value": 1, "unit": "A"}), "exactly when its op is `within`"),
        (lambda s: clause(s, "19a")["limit"].pop("tolerance"), "exactly when its op is `within`"),
        (lambda s: s["sets"].update(axis=["pan", "pan"]), "names a member twice"),
        (lambda s: s["criteria"]["6"].update(clauses=[]), "at least 1 item"),
    ],
)
def test_a_sheet_out_of_its_form_is_not_loaded(change: Change, said: str) -> None:
    with pytest.raises(LibraryFileError) as refused:
        load_sheet(changed(SHEET, change))
    assert said in str(refused.value)


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (b'{"format": 1, "format": 2}', "appears twice"),
        (b"[" * 100_000, "nests too deep"),
        (b"\xff", "strict JSON"),
        (b" " * (MAX_FILE_BYTES + 1), "at most"),
    ],
)
def test_bytes_that_are_not_strict_json_are_not_loaded(data: bytes, said: str) -> None:
    with pytest.raises(LibraryFileError) as refused:
        load_sheet(data)
    assert said in str(refused.value)


def test_a_key_that_would_move_the_cursor_is_shown_escaped() -> None:
    with pytest.raises(LibraryFileError) as refused:
        load_sheet(changed(SHEET, lambda s: s.update({"\x1b[2J": 1})))
    assert "\\x1b[2J: Extra inputs" in str(refused.value)
    assert "\x1b" not in str(refused.value)


def test_no_sheet_is_confirmed_until_a_person_writes_it_down() -> None:
    assert load_confirmations(CONFIRMED.read_bytes()).confirmed == ()
    with pytest.raises(LibraryFileError):
        load_confirmations(
            changed(
                CONFIRMED,
                lambda c: c["confirmed"].append(
                    {"sheet_sha256": "0" * 64, "by": "a person", "on": "2026-13-01"}
                ),
            )
        )
