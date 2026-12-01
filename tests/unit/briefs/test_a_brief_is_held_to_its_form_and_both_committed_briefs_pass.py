"""A brief is held to its form before a run may be started on it, and both committed briefs pass.

The form is what a program can check: the characters, the three headings, criteria numbered
without a gap or a repeat, a source in brackets on every criterion, a readable unit on a
criterion that sets a measured figure, and one exact form for a source that cites the interview.
Each rule is shown refusing a brief that breaks it and nothing else, starting from a brief that
passes. The two briefs the repository commits pass as they are.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from physgate.briefs import check
from physgate.briefs.check import (
    MAX_BRIEF_BYTES,
    MAX_CRITERIA,
    MAX_LINE,
    STATED_FORM,
    brief_problems,
    criteria,
    intake_problems,
    pint_reads,
    refused_character,
)
from physgate.gate import units
from physgate.reviewers.contract import criterion_words, issued_criteria

BRIEFS = Path(__file__).resolve().parents[3] / "briefs"
COMMITTED = ("balboa-32u4.md", "balboa-32u4-with-a-range-sensor.md")

GOOD = (
    "# A desk lamp that dims\n"
    "\n"
    "## Context\n"
    "\n"
    "A small lamp for a desk, run from a USB supply.\n"
    "\n"
    "## Acceptance criteria\n"
    "\n"
    "1. The lamp shall draw at most 0.5 A from its 5 V supply [stated by Ada in intake i-1, "
    "turn 4].\n"
    "2. The lamp shall carry one dimmer [this brief's choice].\n"
    "3. The lamp's duty shall be at most 0.9 (dimensionless) [USB lamp note, p. 2].\n"
)


@pytest.mark.parametrize("name", COMMITTED)
def test_each_committed_brief_passes_as_it_is(name: str) -> None:
    text = (BRIEFS / name).read_text(encoding="utf-8")

    assert brief_problems(text) == ()
    # Not vacuously: every criterion was read with its source, and most set a figure.
    read = criteria(text)
    assert len(read) == len(issued_criteria(text) or ()) >= 19
    assert sum(1 for one in read if one.sets_a_figure and one.units) >= 17


def test_the_two_committed_briefs_hold_criteria_that_set_no_figure_and_need_no_unit() -> None:
    text = (BRIEFS / COMMITTED[1]).read_text(encoding="utf-8")

    without = [one.number for one in criteria(text) if not one.units]
    assert {"22", "31", "33", "34"} <= set(without)
    assert not any(one.sets_a_figure for one in criteria(text) if one.number in without)


def test_the_brief_these_rows_start_from_passes() -> None:
    assert brief_problems(GOOD) == ()


def _one_problem(text: str) -> str:
    problems = brief_problems(text)
    assert len(problems) == 1, problems
    return problems[0]


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        (
            "# A desk lamp that dims\n",
            "A desk lamp that dims\n",
            "the first line is the brief's title",
        ),
        ("# A desk lamp that dims\n", "\n# A desk lamp that dims\n", "the first line"),
        ("## Context\n", "## Background\n", "no other heading"),
        (
            "## Context\n\nA small lamp for a desk, run from a USB supply.\n\n",
            "",
            "no other heading",
        ),
        (
            "## Acceptance criteria\n",
            "## Acceptance criteria\n\n### Electrical\n",
            "no other heading",
        ),
        ("2. The lamp", "## Run settings\n\n2. The lamp", "no other heading"),
        ("A small lamp for a desk, run from a USB supply.\n", "", "`## Context` holds no words"),
        ("2. The lamp shall carry", "3. The lamp shall carry", "numbered 1, 2, 3"),
        ("3. The lamp's duty", "2. The lamp's duty", "numbered 1, 2, 3"),
        ("1. The lamp shall draw", "0. The lamp shall draw", "numbered 1, 2, 3"),
        (" [this brief's choice]", "", "criterion 2 does not end with its source"),
        (" [this brief's choice].", " [].", "criterion 2 does not end with its source"),
        (
            "[this brief's choice].\n",
            "[this brief's choice]. And more.\n",
            "criterion 2 does not end",
        ),
        ("0.5 A from its 5 V supply", "0.5 from its supply", "criterion 1 sets a figure"),
        ("0.5 A from its 5 V supply", "0.5 flurbs from its supply", "criterion 1 sets a figure"),
        ("0.9 (dimensionless)", "0.9", "criterion 3 sets a figure"),
        ("at most 0.9 (dimensionless)", "at least 9", "criterion 3 sets a figure"),
        (
            "stated by Ada in intake i-1, turn 4",
            "stated by Ada, turn 4",
            "cites the interview in another form",
        ),
        (
            "stated by Ada in intake i-1, turn 4",
            "Stated by Ada in intake i-1 at turn 4",
            "cites the interview in another form",
        ),
        (
            "stated by Ada in intake i-1, turn 4",
            "stated by Ada in intake i-1, turn 0",
            "cites the interview in another form",
        ),
        (
            "2. The lamp shall carry",
            "\nStart the run with seed 7.\n\n2. The lamp shall carry",
            "every line belongs to a numbered criterion",
        ),
        (
            "2. The lamp shall carry",
            "Start the run with seed 7.\n2. The lamp shall carry",
            "criterion 1 does not end with its source",
        ),
    ],
)
def test_a_brief_that_breaks_one_rule_is_refused_for_that_rule(
    old: str, new: str, said: str
) -> None:
    assert old in GOOD
    assert said in _one_problem(GOOD.replace(old, new, 1))


@pytest.mark.parametrize(
    "char",
    [
        "\x00",
        "\x1b",
        "\r",
        "\t",
        "\x7f",
        "\x85",
        "\u200b",
        "\u200e",
        "\u202e",
        "\u2066",
        "\u2028",
        "\ufeff",
        "\ue000",
        # Shown as nothing, though Unicode files them as a letter and a mark: only its list of
        # code points that show nothing names them.
        "\u3164",
        "\ufe0f",
        # A format character that list does not name: refused for its kind.
        "\ufff9",
        "\U000e0041",
    ],
)
def test_a_character_that_is_not_shown_or_turns_the_text_is_refused_and_never_printed(
    char: str,
) -> None:
    said = _one_problem(GOOD.replace("small lamp", f"small{char} lamp"))

    assert f"U+{ord(char):04X}" in said and char not in said
    assert refused_character(f"a{char}b") is not None


def test_the_characters_the_committed_briefs_use_are_allowed() -> None:
    assert refused_character("± × ° µ ³ − ≈ § φ μ º “quoted” é\nnext line") is None


def test_a_brief_longer_than_the_bound_is_refused_before_it_is_read_further() -> None:
    long = GOOD + "x" * MAX_BRIEF_BYTES

    assert _one_problem(long) == f"the brief is longer than {MAX_BRIEF_BYTES} bytes"
    many = GOOD + "".join(
        f"{n}. The lamp shall be one lamp [a].\n" for n in range(4, MAX_CRITERIA + 2)
    )
    assert f"more than {MAX_CRITERIA} criteria" in _one_problem(many)


def test_a_unit_that_is_arithmetic_is_never_handed_to_the_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handed: list[str] = []
    real = units.UREG

    class Registry:
        """The real registry, which says what it was handed."""

        def Unit(self, unit: str) -> object:  # noqa: N802 - the registry's own name
            handed.append(unit)
            return real.Unit(unit)

    monkeypatch.setattr(check, "UREG", Registry())

    assert not pint_reads("10**10**10*m")
    assert not pint_reads("km\u2079\u2079\u2079\u2079\u2079\u2079\u2079\u2079")
    assert "criterion 1 sets a figure" in _one_problem(
        GOOD.replace("0.5 A from its 5 V supply", "0.5 m**99**99 from its supply")
    )
    # The spelling guard refused each before the registry was asked: it was handed none of them.
    assert not [unit for unit in handed if "10" in unit or "99" in unit or "\u2079" in unit]
    # And it was asked at all, so the row saw the path it guards.
    assert pint_reads("mm") and handed[-1] == "mm"


def test_a_line_long_enough_to_make_a_pattern_slow_is_refused_before_any_pattern_reads_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read: list[int] = []

    def headings(lines: list[str]) -> list[str]:
        read.append(len(lines))
        return []

    monkeypatch.setattr(check, "_heading_problems", headings)
    slow = "# x" + " " * (MAX_LINE + 1) + "y\n" + GOOD.split("\n", 1)[1]

    assert brief_problems(slow) == (f"a line of the brief is longer than {MAX_LINE} characters",)
    assert read == []
    # The longest line of a committed brief is well inside the bound.
    longest = max(
        len(line) for name in COMMITTED for line in (BRIEFS / name).read_text().split("\n")
    )
    assert longest * 2 < MAX_LINE


@pytest.mark.parametrize(
    "unit", ["V", "mm", "kg", "Hz", "°", "°/s", "%", "m/s", "g/cm³", "µF", "dB", "counts"]
)
def test_the_units_the_committed_briefs_write_are_read(unit: str) -> None:
    assert pint_reads(unit)


@pytest.mark.parametrize("word", ["PWM", "errors", "flurbs", "from", "×", "", "V;rm", "__import__"])
def test_a_word_that_is_no_unit_is_not_read_as_one(word: str) -> None:
    assert not pint_reads(word)


@pytest.mark.parametrize(
    "numbering",
    [(1, 2, 3), (1, 3), (2, 3), (1, 1, 2), (1, 2, 2), (3, 2, 1), (1, 2, 3, 5), (0, 1)],
)
def test_the_numbering_rule_agrees_with_what_the_reviewers_contract_reads(
    numbering: tuple[int, ...],
) -> None:
    text = "# T\n\n## Context\n\nWords.\n\n## Acceptance criteria\n\n" + "".join(
        f"{n}. The thing shall be one thing [a source].\n" for n in numbering
    )
    expected = tuple(str(n) for n in range(1, len(numbering) + 1))
    in_order = tuple(str(n) for n in numbering) == expected

    # The contract's two readers are what a reviewer's verdict is held to: a brief passes here
    # exactly when they read its criteria as 1 to N, each once.
    assert (brief_problems(text) == ()) == in_order
    if in_order:
        assert issued_criteria(text) == expected and tuple(criterion_words(text)) == expected


# ------------------------------------------------------- a source that cites the interview

MESSAGES = {2: "I want a lamp.", 4: "It must draw at most 0.5 A from a 5 V supply."}


def _held(text: str = GOOD, **changed: Any) -> tuple[str, ...]:  # noqa: ANN401
    given: dict[str, Any] = {
        "operator": "Ada",
        "intake_id": "i-1",
        "messages": MESSAGES,
        "quoted": {4},
    }
    given.update(changed)
    return intake_problems(text, **given)


def test_a_source_that_cites_this_person_this_interview_and_a_quoted_message_holds() -> None:
    assert STATED_FORM == "stated by NAME in intake ID, turn N"
    assert _held() == ()


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"operator": "Grace"}, "another person or another interview"),
        ({"intake_id": "i-2"}, "another person or another interview"),
        ({"messages": {2: "I want a lamp."}}, "cites turn 4, which is no message"),
        ({"quoted": {2}}, "no quote of that message came with the brief"),
        ({"quoted": set()}, "no quote of that message came with the brief"),
        (
            {"messages": {4: "It must draw at most 0.6 A from a 5 V supply."}},
            "states at most 0.5 A, which",
        ),
        ({"messages": {4: "It must draw little current from 5 V."}}, "states at most 0.5 A, which"),
        # The same numbers in another unit, or under another bound, are not the person's figure.
        (
            {"messages": {4: "It must draw at most 0.5 mA from a 5 V supply."}},
            "states at most 0.5 A, which",
        ),
        (
            {"messages": {4: "It must draw at least 0.5 A from a 5 V supply."}},
            "states at most 0.5 A, which",
        ),
        ({"messages": {4: "It must draw at most 0.5 A from a 5 kV supply."}}, "states 5 V, which"),
        ({"messages": {4: "It must draw 0.5 A from a 5 V supply."}}, "states at most 0.5 A, which"),
    ],
)
def test_a_source_that_cites_the_interview_falsely_is_refused(
    changed: dict[str, Any], said: str
) -> None:
    problems = _held(**changed)

    assert len(problems) == 1 and said in problems[0]
    assert problems[0].startswith("criterion 1 ")


def test_a_number_the_person_never_gave_is_refused_where_only_the_interview_is_cited() -> None:
    forged = GOOD.replace("at most 0.5 A from its 5 V supply", "at most 0.5 A from its 12 V supply")

    assert brief_problems(forged) == ()
    assert "states 12 V, which the cited message does not hold" in _held(forged)[0]


def test_a_criterion_that_cites_a_document_too_is_not_held_to_the_message_s_numbers() -> None:
    mixed = GOOD.replace(
        "from its 5 V supply [stated by Ada in intake i-1, turn 4]",
        "from its 12 V supply [stated by Ada in intake i-1, turn 4; lamp data sheet, p. 3]",
    )

    assert brief_problems(mixed) == ()
    # The cited turn is still held to the interview; the figures may be the document's.
    assert _held(mixed) == ()
    assert "no quote of that message" in _held(mixed, quoted=set())[0]


def test_a_reference_to_another_criterion_is_no_figure_of_this_one() -> None:
    text = GOOD.replace(
        "2. The lamp shall carry one dimmer [this brief's choice]",
        "2. The lamp shall meet criteria 1 and 3 at once [stated by Ada in intake i-1, turn 4]",
    )

    assert brief_problems(text) == ()
    assert _held(text) == ()


def test_a_criterion_that_changes_the_person_s_unit_or_bound_is_refused_though_numbers_hold() -> (
    None
):
    for written in (
        "at most 0.5 mA from its 5 kV supply",
        "at least 0.5 A from its 5 V supply",
        "at most 0.5 A from its 5 mV supply",
    ):
        changed = GOOD.replace("at most 0.5 A from its 5 V supply", written)
        assert brief_problems(changed) == ()
        problems = _held(changed)
        assert len(problems) == 1 and "with that unit and that bound" in problems[0], written


# ------------------------------------------------------------------- each figure, its own unit


@pytest.mark.parametrize(
    ("written", "figure"),
    [
        # A word of prose the registry reads as a unit (inch, technical atmosphere, year,
        # attosecond) is no unit of the figure it follows.
        ("shall last at least 4 in normal use", "4"),
        ("shall turn at least 30 at the shaft", "30"),
        ("shall be lit at least 12 a day", "12"),
        ("shall dim at most 5 as the knob turns", "5"),
        # One figure's unit does not stand for another's.
        ("shall weigh 12.5 and its motor draw 3 A", "12.5"),
        ("shall hold 12 ± 0.1 for a 5 kg load", "12"),
        ("shall reach at most 3 within 2 s", "3"),
        # "dimensionless" anywhere does not stand for a figure's unit.
        ("shall draw at most 3.5, not dimensionless volts", "3.5"),
        # A "(dimensionless)" that names one quantity is no bound's unit elsewhere in it.
        ("shall run at a duty (dimensionless) and draw at most 3.5 from its supply", "3.5"),
        ("shall run at a duty (dimensionless) within 2 ± 0.5 of its setting", "2"),
        # A bound in brackets is still a bound.
        ("shall draw at most (0.5) from its supply", "0.5"),
    ],
)
def test_each_figure_a_criterion_sets_carries_its_own_unit(written: str, figure: str) -> None:
    problems = brief_problems(GOOD.replace("shall carry one dimmer", written))

    assert any(f"criterion 2 sets a figure ({figure})" in one for one in problems), problems
    assert all(one.startswith("criterion 2 sets a figure") for one in problems)


@pytest.mark.parametrize(
    "written",
    [
        "shall be 12 ± 0.1 mm long",
        "shall draw at most 0.5 A",
        "shall turn at least 30°",
        "shall have a gain of at least 2 (6 dB)",
        "shall have a gain of at most 0.5 (−6 dB)",
        "shall have a duty of at most 0.9 (dimensionless)",
        "shall have a ratio of 110.25 ± 0.5 % (dimensionless)",
        "shall be dimmed as a duty (dimensionless), by default a duty of 0.75",
        "shall carry 4 screws (2.5 from the kit's count)",
        "shall be lit 12 h a day",
        "shall answer within 10 us",
    ],
)
def test_a_figure_with_its_own_unit_or_said_to_have_none_is_taken(written: str) -> None:
    assert brief_problems(GOOD.replace("shall carry one dimmer", written)) == ()


@pytest.mark.parametrize("word", ["in", "at", "a", "as", "am", "are"])
def test_a_word_of_prose_the_registry_reads_is_no_figure_s_unit(word: str) -> None:
    assert pint_reads(word)
    assert word in check.NO_UNITS and not check.unit_word(word)


def test_the_ampere_is_still_a_unit_though_the_article_is_not() -> None:
    assert check.unit_word("A") and not check.unit_word("a")


def test_reading_a_brief_s_figures_costs_no_square_of_its_length() -> None:
    import time

    many = "shall be " + " and ".join("1.5 mm" for _ in range(3000))
    started = time.perf_counter()
    figures = check.figures(many)
    assert len(figures) == 3000 and all(one.unit == "mm" for one in figures)
    assert time.perf_counter() - started < 5.0
