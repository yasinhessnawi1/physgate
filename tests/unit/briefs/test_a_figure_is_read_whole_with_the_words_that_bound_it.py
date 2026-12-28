"""A figure is read whole, with the words that bound it, so another value is never the person's.

A criterion that cites nothing but the interview states only what the person stated. Every row
here gives a criterion and the person's message, and holds the check to refusing the two when
they differ in a number, a unit, a bound or a tolerance, and to taking them when they do not.
Bounds are told apart in plain English and plain Norwegian, before a figure and after it. A
wording that can be read in two ways, and a number written in a way that is not read, are
refused with what to ask the person.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from physgate.briefs.check import brief_problems, figures, intake_problems, unit_word

BRIEFS = Path(__file__).resolve().parents[3] / "briefs"


def _brief(criterion: str, source: str = "stated by Ada in intake i-1, turn 2") -> str:
    return f"# T\n\n## Context\n\nWords.\n\n## Acceptance criteria\n\n1. {criterion} [{source}].\n"


def _against(criterion: str, message: str) -> tuple[str, ...]:
    """Every problem of a brief whose one criterion cites only ``message``."""
    text = _brief(criterion)
    return brief_problems(text) + intake_problems(
        text, operator="Ada", intake_id="i-1", messages={2: message}, quoted={2}
    )


# ------------------------------------------------------------------------------------ bounds

OPPOSITE = [
    ("It draws more than 5 A", "It draws not more than 5 A"),
    ("It draws more than 5 A", "It must not draw more than 5 A"),
    ("It draws more than 5 A", "It mustn't draw more than 5 A"),
    ("It draws less than 5 A", "It can never draw less than 5 A"),
    ("It is greater than 5 A", "It is no greater than 5 A"),
    ("It takes more than 5 s", "It takes no more than 5 s"),
    ("It is within 5 mm", "It must not come within 5 mm"),
    ("It draws at least 5 A", "It must not draw at least 5 A"),
    ("It goes up to 5 V", "It can't go up to 5 V"),
    ("It exceeds 5 A", "It shall never exceed 5 A"),
    ("It is above 5 V", "It is below 5 V"),
    ("It is over 5 V", "It is under 5 V"),
    ("It is above 5 V", "It is not above 5 V"),
    ("It is heavier than 5 kg", "It is lighter than 5 kg"),
    ("It is < 5 A", "It is > 5 A"),
    ("It is ≤ 5 A", "It is ≥ 5 A"),
    ("It weighs 2.5 kg minimum", "It weighs 2.5 kg maximum"),
    ("It weighs 5 kg or more", "It weighs 5 kg or less"),
    ("It weighs 5 kg at least", "It weighs 5 kg at most"),
    ("The minimum current is 5 A", "The maximum current is 5 A"),
    ("The upper limit is 5 V", "The lower limit is 5 V"),
    ("Den trekker mer enn 5 A", "Den skal ikke trekke mer enn 5 A"),
    ("Den veier mindre enn 5 kg", "Den må aldri veie mindre enn 5 kg"),
    ("Den veier minst 5 kg", "Den veier høyst 5 kg"),
    ("Den veier maks 5 kg", "Den veier minimum 5 kg"),
    ("Den er over 5 V", "Den er ikke over 5 V"),
    ("Den er over 5 V", "Den er under 5 V"),
    ("Den overstiger 5 A", "Den skal ikke overstige 5 A"),
    ("Den er 5 kg eller mer", "Den er 5 kg eller mindre"),
    ("Den største strømmen er 5 A", "Den minste strømmen er 5 A"),
    ("It draws 5 A or more", "It must not draw 5 A or more"),
]


@pytest.mark.parametrize(("criterion", "message"), OPPOSITE)
def test_the_opposite_bound_is_never_the_person_s(criterion: str, message: str) -> None:
    for one, other in ((criterion, message), (message, criterion)):
        problems = _against(one, other)
        assert len(problems) == 1 and "with that unit and that bound" in problems[0], one


BOUND_LEFT_OUT = [
    "It draws under 5 A",
    "It draws max. 5 A",
    "It draws 5 A, that is the maximum",
    "5 A is the limit",
    "Den trekker høyst 5 A",
    "It draws from 5 A to 7 A",
    "It draws between 5 A and 7 A",
    "It must not draw 5 A",
    "It draws ±5 A",
]


@pytest.mark.parametrize("message", BOUND_LEFT_OUT)
def test_a_bound_the_person_gave_is_not_left_out(message: str) -> None:
    problems = _against("It draws 5 A", message)

    assert len(problems) == 1 and "states 5 A, which the cited message does not hold" in problems[0]


TWO_WAYS = [
    "Not allowed: more than 5 A",
    "More than 5 A is not allowed",
    "Mer enn 5 A er ikke greit",
    "More than 5 A is too much",
    "It must not, when it is cold and dark, or else, draw more than 5 A",
    "It must not, when cold, draw more than 5 A",
    "Den skal ikke, når det er kaldt ute, trekke mer enn 5 A",
    "I don't want a lamp that draws more than 5 A",
    "I don't want a lamp that should draw more than 5 A",
    "It must not hum or at least 5 A",
    "It must not draw no more than 5 A",
    "It must not hum or draw more than 5 A",
    "It must never draw not more than 5 A",
    "Avoid more than 5 A",
    "It draws more than - 5 A",
    "It draws more than minus 5 A",
    "It is more than 5 A below zero",
    "More than 5 A isn't ok",
    "It must not when it is cold draw more than 5 A",
    "It must not, when it is cold draw more than 5 A",
    "It mustn't even if it is cold draw more than 5 A",
    "Den må ikke når den er kald trekke mer enn 5 A",
    "Stop it drawing more than 5 A",
    "Stop drawing more than 5 A",
    "Keep the motor from drawing more than 5 A",
    "It must refrain from drawing more than 5 A",
    "It must not fail to draw more than 5 A",
    "Stay away from more than 5 A",
    "Keep away from about 5 A or more",
    "It must not draw... more than 5 A",
    "It must not draw... 5 A at most",
    "It must not draw, when cold, 5 A or more",
    "Avoid a motor that hums or draws more than 5 A",
    "Stopp den fra å trekke mer enn 5 A",
    "La være å trekke mer enn 5 A",
]


@pytest.mark.parametrize("message", TWO_WAYS)
def test_words_that_can_be_read_in_two_ways_hold_nothing_and_are_asked_about(message: str) -> None:
    for criterion in ("It draws more than 5 A", "It draws not more than 5 A", "It draws 5 A"):
        problems = _against(criterion, message)
        assert len(problems) == 1, criterion
        assert "ask the person to say it again: its words around 5 can be read" in problems[0]


@pytest.mark.parametrize("bound", ["or more", "or less", "at most", "max", "eller mer"])
@pytest.mark.parametrize(
    "message",
    [
        "It must not hum or draw 5 A {}",
        "I do not want a motor that draws 5 A {}",
        "It must not, when cold, draw 5 A {}",
        "It must not when it is cold draw 5 A {}",
        "No motor which draws 5 A {} is allowed here",
        "Avoid drawing 5 A {}",
        "Avoid a motor that hums or draws 5 A {}",
    ],
)
def test_a_negation_reaches_a_bound_written_after_its_figure_as_one_before_it(
    message: str, bound: str
) -> None:
    said = message.format(bound)
    for criterion in (f"It draws 5 A {bound}", "It draws at most 5 A", "It draws 5 A"):
        problems = _against(criterion, said)
        assert len(problems) == 1, criterion
        assert "ask the person to say it again: its words around 5 can be read" in problems[0]


@pytest.mark.parametrize("figure", ["3 obstacles", "0.5 A"])
@pytest.mark.parametrize("word", ["avoid", "prevent", "keep away from", "unngå"])
def test_a_word_that_turns_a_figure_with_no_bound_is_part_of_its_words(
    word: str, figure: str
) -> None:
    said = f"It shall {word} {figure}"

    assert _against(said, said) == ()
    assert len(_against(said, said.replace(figure[0], "7"))) == 1
    assert len(_against(f"It shall have {figure}", said)) == 1
    assert len(_against(said, f"It shall have {figure}")) == 1


def test_a_word_that_turns_a_figure_is_one_in_each_of_its_forms() -> None:
    assert _against("It shall avoid 3 obstacles", "It avoids 3 obstacles") == ()
    assert _against("It shall avoid 3 obstacles", "Avoiding 3 obstacles is its task") == ()
    assert len(_against("It shall avoid 3 obstacles", "It prevents 3 obstacles")) == 1


def test_a_figure_with_no_bound_is_not_told_to_write_its_bound() -> None:
    (problem,) = _against("5 A is not allowed", "5 A is not allowed")

    assert "in more than one way: state the figure, in a statement of its own" in problem


def test_a_criterion_whose_own_words_can_be_read_in_two_ways_is_refused_for_that() -> None:
    problems = _against("More than 5 A is not allowed", "More than 5 A is not allowed")

    assert len(problems) == 1
    assert "the words around more than 5 A can be read in more than one way" in problems[0]
    # Only a criterion that rests on the interview alone is held to it.
    assert brief_problems(_brief("More than 5 A is not allowed", "lamp note, p. 2")) == ()


SAME = [
    ("It draws at most 0.5 A from its 5 V supply", "It must draw at most 0.5 A from a 5 V supply."),
    ("It draws not more than 5 A", "It must not draw more than 5 A"),
    ("It shall not exceed 5 A", "It must not exceed 5 A"),
    ("It draws no more than 5 A", "Keep it quiet. It must draw no more than 5 A."),
    ("It draws at most 5 A", "It should not be noisy, and it must draw at most 5 A"),
    ("It draws at most 5 A", "It should not be noisy, at most 5 A"),
    ("It draws at most 5 A", "It must draw at most 5 A and it must not flicker"),
    ("It draws at most 5 A", "I don't know much about it, but it should draw at most 5 A"),
    ("It weighs at most 2 kg and is at least 10 mm wide", "At most 2 kg and at least 10 mm wide"),
    ("Den trekker høyst 5 A", "Den skal trekke høyst 5 A fra 12 V"),
    ("Den trekker ikke mer enn 5 A", "Den skal ikke trekke mer enn 5 A"),
    ("Den er under 2 kg", "Den må være under 2 kg"),
    ("The maximum current is 5 A", "max. 5 A"),
    ("It draws 0.5 A max from its 5 V supply", "It draws 0.5 A max from a 5 V supply"),
    ("It lasts at least 20 min", "It must last at least 20 min"),
    ("It is 10-20 mm long", "between 10 and 20 mm"),
    ("It carries 4 screws", "It carries 4 screws, M3"),
    ("The gain is at least 2 (6 dB)", "a gain of at least 2 (6 dB)"),
    ("It is above 5 V", "It is over 5 V"),
    ("It is > 5 V", "It is above 5 V"),
    ("It draws at most 5 A", "It draws 5 A at most"),
    ("It draws 5 A at least", "It draws at least 5 A"),
    ("It draws 5 A or more", "It must not be loud, and it must draw 5 A or more"),
    ("It draws at most 5 A", "It should not be noisy, 5 A at most"),
    ("It draws at most 5 A", "No, it must draw at most 5 A"),
    ("It must stop within 5 mm", "It must not hum, and it must stop within 5 mm"),
    ("It stays at least 5 cm away from the wall", "Keep at least 5 cm away from the wall"),
    ("It stays away from the wall by at least 5 cm", "Keep away from the wall by at least 5 cm"),
    ("It draws at most 5 A", "It must not hum... It draws at most 5 A"),
    ("It draws more than 5 A", "It must not hum... More than 5 A is fine"),
    ("It must stop turning within 5 s", "It must stop turning within 5 s"),
    ("It must not stall when the load is at most 2 kg",) * 2,
    ("It shall avoid obstacles and weigh at most 2 kg",) * 2,
    ("It runs on 7.4 V", "Like criterion 6, 7.4 V"),
]


@pytest.mark.parametrize(("criterion", "message"), SAME)
def test_the_person_s_own_figure_and_bound_are_taken(criterion: str, message: str) -> None:
    assert _against(criterion, message) == ()


@pytest.mark.parametrize(
    ("criterion", "message"),
    [
        ("It draws at most 5 A", "It draws less than 5 A"),
        ("It draws at most 5 A", "It draws up to 5 A"),
        ("It draws at most 5 A", "It draws at most about 5 A"),
        ("It draws more than 5 A", "It draws more than the 5 A"),
        ("It shall not exceed 5 A", "It shall never exceed 5 A"),
        ("It is at least 30°", "It is at least 30 degrees"),
    ],
)
def test_a_bound_in_no_row_and_a_unit_are_compared_by_their_words(
    criterion: str, message: str
) -> None:
    assert len(_against(criterion, message)) == 1


# ----------------------------------------------------------------------------------- numbers


@pytest.mark.parametrize(
    ("criterion", "message"),
    [
        ("It works at least at 20 °C", "It works at least at -20 °C"),
        ("It works at 20 °C", "It works at \u221220 °C"),
        ("It draws 5 A", "It draws 0,5 A"),
        ("It weighs 500 g", "It weighs 1,500 g"),
        ("It turns at 200 rpm", "It turns at 1 200 rpm"),
        ("It turns at 200 rpm", "It turns at 1\u00a0200 rpm"),
        ("It turns at 200 rpm", "It turns at 1'200 rpm"),
        ("It draws 9 A", "It draws .9 A"),
        ("It weighs 5 g", "It weighs 5e2 g"),
        ("It holds 5 Pa", "It holds 5 × 10³ Pa"),
        ("It weighs 2 kg", "It weighs 1/2 kg"),
        ("It weighs 1 kg", "It weighs 1½ kg"),
        ("It turns 2 times", "It turns 2 thousand times"),
        ("It is of release 1.1", "It is of release 1.1.2"),
        ("It is 3..7 mm", "It is 3..5 mm"),
        ("It holds 2 N", "It holds 2 N m"),
        ("It is at 30 degrees", "It is at 30 degrees C"),
        ("It is 5 V", "It is 5 V per cell"),
        ("It draws 5 A", "It draws 5 A.."),
        ("It draws 5 A", "It draws 5 A..."),
        ("It draws 5 A", "It draws ..5 A"),
        ("It draws 5 A", "It draws, well...5 A"),
        ("It draws 5 A", "It draws max..5 A"),
        ("It draws max 5 A", "It draws max..5 A"),
        ("It runs for 7 h", "It meets criteria 2 and 7h"),
    ],
)
def test_a_part_of_a_number_or_of_a_unit_is_not_the_person_s_figure(
    criterion: str, message: str
) -> None:
    problems = _against(criterion, message)

    assert any("which the cited message does not hold" in one for one in problems)


@pytest.mark.parametrize(
    ("written", "how"),
    [
        ("0,5", "write a decimal as 0.5"),
        ("1,500", "a thousand as 1500"),
        ("1 200", "write 1200"),
        ("1'200", "write 1200"),
        ("5e3", "write the digits out"),
        ("5 × 10³", "write the digits out"),
        (".9", "write 0.9"),
    ],
)
def test_a_number_that_can_be_taken_for_another_is_refused_with_how_to_write_it(
    written: str, how: str
) -> None:
    for criterion in (f"It draws {written} A", f"It draws at most {written} A", f"A {written}"):
        problems = brief_problems(_brief(criterion, "lamp note, p. 2"))
        assert len(problems) == 1 and f"writes a number ({written})" in problems[0]
        assert how in problems[0]
    # In the person's message it holds no figure, and the refusal says what to ask for.
    # With a unit right behind, "0,5 A" and "1 200 A" are read there, and are still not 5 A.
    assert len(_against("It draws 5 A", f"It draws {written} A")) == 1
    asked = _against("It draws 5 A", f"It draws {written} of them")
    assert len(asked) == 1 and f"ask the person to say it again: it writes {written} " in asked[0]


def test_a_minus_is_the_number_s_own_and_a_dash_between_two_numbers_is_not() -> None:
    def numbers(text: str) -> list[str]:
        return [one.number for one in figures(text)]

    assert numbers("from -20 to +40 °C") == ["-20", "40"]
    assert numbers("10-20 mm, 5 V-12 V, an LM-35 and 2 +/-5") == [
        "10",
        "20",
        "5",
        "12",
        "35",
        "2",
    ] + ["5"]
    assert _against("It works at -20 °C", "It works at \u221220 °C") == ()


@pytest.mark.parametrize("written", ["at most 1/2 kg", "at most 5.3.0 (dimensionless)"])
def test_a_number_that_is_not_plain_never_carries_a_unit_of_its_own(written: str) -> None:
    problems = brief_problems(_brief(f"It is {written}", "lamp note, p. 2"))

    assert len(problems) == 1 and "sets a figure" in problems[0]


def test_a_figure_right_after_a_reference_to_a_criterion_is_a_figure() -> None:
    met = _brief("It meets criterion 1, 7.4 V ± 0 V")

    assert [one.number for one in figures("the voltage of criterion 6, 7.4 V ± 0 V")] == [
        "7.4",
        "0",
    ]
    assert [one.number for one in figures("the voltage of criterion 6, 7 V")] == ["7"]
    assert figures("Criteria 14 to 19 and criterion 3, 4 and 5 at once") == ()
    assert brief_problems(met) == ()
    assert "± 0 V" in _against("It meets criterion 1, 7.4 V ± 0 V", "It runs on 7.2 V ± 0 V")[0]


# ----------------------------------------------------------------------------- a ± pair


@pytest.mark.parametrize(
    ("criterion", "message"),
    [
        ("The shaft is 12 ± 0.5 mm", "The shaft is 12 mm, in a 0.5 mm sleeve"),
        ("The shaft is 12 ± 0.5 mm", "The shaft is 0.5 ± 12 mm"),
        ("The shaft is 12 ± 0.5 mm and the hub 14 ± 0.1 mm", "12 ± 0.1 mm and 14 ± 0.5 mm"),
        ("The shaft is 12 mm", "The shaft is 12 ± 0.5 mm"),
    ],
)
def test_a_tolerance_is_the_person_s_only_as_the_pair_they_gave(
    criterion: str, message: str
) -> None:
    assert len(_against(criterion, message)) == 1


def test_a_pair_the_person_gave_is_taken_however_its_first_side_writes_the_unit() -> None:
    assert _against("The shaft is 12 ± 0.5 mm", "Make the shaft 12 mm ± 0.5 mm.") == ()


# ------------------------------------------------------ the person's own words, read right


@pytest.mark.parametrize("torque", ["2 Nm", "2 N·m", "2 N\u22c5m", "2 N*m"])
@pytest.mark.parametrize("said", ["2 Nm", "2 N·m", "2 N\u22c5m", "2 N*m"])
def test_a_torque_is_one_unit_in_its_three_ordinary_spellings(torque: str, said: str) -> None:
    assert _against(f"It gives at least {torque}", f"It must give at least {said}.") == ()


@pytest.mark.parametrize("other", ["2 mNm", "2 nm", "2 N", "2 NM", "2 J"])
def test_a_torque_is_no_other_unit(other: str) -> None:
    assert _against("It gives at least 2 Nm", f"It must give at least {other}") != ()
    assert unit_word("mN·m") and not unit_word("NM")


@pytest.mark.parametrize("said", ["{}?", "{}!", "{}?!", 'I want "{}"', "I want “{}”.", "«{}»"])
def test_a_mark_that_closes_the_person_s_sentence_is_no_part_of_the_unit(said: str) -> None:
    assert _against("It draws less than 0.5 A", said.format("less than 0.5 A")) == ()
    assert len(_against("It draws less than 0.5 A", said.format("less than 0.5 mA"))) == 1
    # Read so only in what a person typed: a brief's unit stands by itself.
    assert brief_problems(_brief("It draws at most 0.5 A? Yes", "lamp note, p. 2")) != ()


# ---------------------------------------------------------------------------- what must stand


@pytest.mark.parametrize(
    "words", ["spread over 4 wheels", "mounted under 4 standoffs", "kept inside 2 walls"]
)
def test_a_count_after_a_word_that_says_where_needs_no_unit(words: str) -> None:
    assert brief_problems(_brief(f"The load is {words}", "lamp note, p. 2")) == ()
    # A decimal still does, and so does a count whose bound is one of size.
    for held in (words.replace(" 4", " 4.5").replace(" 2", " 2.5"), "at most 4", "4 or more"):
        problems = brief_problems(_brief(f"The load is {held}", "lamp note, p. 2"))
        assert len(problems) == 1 and "with no unit of its own" in problems[0], held


def test_every_committed_brief_still_passes() -> None:
    found = sorted(BRIEFS.glob("*.md"))

    assert len(found) >= 4
    assert {path.name: brief_problems(path.read_text(encoding="utf-8")) for path in found} == {
        path.name: () for path in found
    }


@pytest.mark.parametrize(
    "text",
    [
        "at most" + " " * 60_000 + "5 A",
        "not more than 5 A and " * 3_000,
        "between " * 7_000 + "5 A",
        "not " * 15_000 + "more than 5 A",
        "1 200 " * 10_000,
        "- " * 30_000 + "5 A",
        "(" * 30_000 + "5 A",
        "5 A and it is " * 5_000,
        "5 " + "." * 30_000 + "x",
        "5 A" + "?" * 30_000 + "x",
        "5 A" + "." * 30_000 + "x",
        "stop the " * 7_000 + "5 A",
        "stop " + "a" * 60_000 + " 5 A",
    ],
)
def test_a_text_written_to_be_slow_is_read_at_a_cost_near_its_length(text: str) -> None:
    started = time.perf_counter()
    assert figures(text)
    assert time.perf_counter() - started < 5.0
