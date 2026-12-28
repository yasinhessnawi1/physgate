"""A typed range has one unit for both its ends, and a limit said loosely is asked about again.

In what a person typed, the first number after "between" carries the unit written behind the last,
so "between 1,5 and 2,5 A" holds "between 1.5 A and 2.5 A" and nothing but that range. And "at most
5 A" is held by no message that asks it, says it of about 5 A, or says it for a time, on average or
but for something. A brief's own words are read as they were.
"""

from __future__ import annotations

import time

import pytest

from physgate.briefs.check import brief_problems, figures, intake_problems


def _brief(criterion: str) -> str:
    source = "stated by Ada in intake i-1, turn 2"
    return f"# T\n\n## Context\n\nWords.\n\n## Acceptance criteria\n\n1. {criterion} [{source}].\n"


def _against(criterion: str, message: str) -> tuple[str, ...]:
    """Every problem of a brief whose one criterion cites only ``message``."""
    text = _brief(criterion)
    return brief_problems(text) + intake_problems(
        text, operator="Ada", intake_id="i-1", messages={2: message}, quoted={2}
    )


# ---------------------------------------------------------------------- a range with one unit

RANGE = "It draws between 1.5 A and 2.5 A"


@pytest.mark.parametrize(
    "typed",
    [
        "between 1,5 and 2,5 A",
        "between 1.5 and 2.5 A",
        "It draws between 1.5 and 2.5 A at 12 V.",
        "mellom 1,5 og 2,5 A",
        "Mellom 1,5 til 2,5 A",
        "between 1,5 to 2,5 A",
        "between 1.5 to 2.5 A",
        "mellom 1,5-2,5 A",
        "mellom 1,5 - 2,5 A",
        "mellom 1,5- 2,5 A",
        "between 1.5\u20132.5 A",
        "between 1.5 \u2013 2.5 A",
        "between 1.5\u22122.5 A",
        "between 1.5 and 2.5 A and 3 V",
        "between 1.5 and 2.5 A, 3 A at the start",
        "between 1.5 and 2.5 A or 3 V",
        "between 1.5 and 2.5 A with a 3 A fuse",
        "between 1.5 and 2.5 A and 3 motors",
        "between 1.5 and 2.5 A, 3 at the start",
        "between 1.5 and 2.5 A, and between 3 and 4 A",
        "between 1.5 A and 2.5 A",
    ],
)
def test_the_first_end_of_a_typed_range_carries_the_unit_of_the_last(typed: str) -> None:
    assert _against(RANGE, typed) == ()
    # Each end is an end, and of this range only.
    for other in (
        "It draws at least 1.5 A",
        "It draws at most 1.5 A",
        "It draws at most 2.5 A",
        "It draws 1.5 A",
        "It draws 2.5 A",
        "It draws between 2.5 A and 1.5 A",
        "It draws between 1.5 mA and 2.5 A",
        "It draws between 1.5 mA and 2.5 mA",
        "It draws between 1.5 V and 2.5 V",
        "It draws not between 1.5 A and 2.5 A",
    ):
        assert len(_against(other, typed)) == 1, other


@pytest.mark.parametrize(
    "typed",
    [
        "between 1,5 -2,5 A",
        "between 1.5 -2.5 A",
        "between 1.5 \u20132.5 A",
        "between 1.5 \u22122.5 A",
        "between 1.5--2.5 A",
        "between pins 1.5 and 2.5 A",
        "between about 1.5 and 2.5 A",
        "from 1.5 to 2.5 A",
        "1.5-2.5 A",
        "1.5 and 2.5 A",
        "between 1.5, 2 and 2.5 A",
        "between 1.5 and 2.5",
        "between 1.5 or 2.5 A",
        "between 1.5 mA and 2.5 A",
        "between 1.5 and 2.5 A and 3 A",
        "between 1.5-2.5 A and 3-4 A",
        "between 1.5 to 2.5 A to 3 A",
        "between 1,5 and 2,5 A or 3 A",
        "mellom 1,5 og 2,5 A eller 3 A",
        "between 1.5 and 2.5 A or about 3 A",
        "between 1.5 and 2.5 A or 3",
        "between 1.5 and 2.5 A and 3 at the start",
        "between 1.5 and 2.5 A or 3 or 4",
        "between 1.5 and 2.5 A and/or 3 A",
        "between 1.5 and 2.5 A / 3 A",
        "between 1.5 and 2.5 A/3 A",
        "between 1.5 and 2.5 A plus 3 A",
        "between 2.5 and 1.5 A",
        "imellom 1.5 og 2.5 A",
        "not between 1.5 and 2.5 A",
        "between 1.5 and 2.5 A is not allowed",
        "at least 1.5 and 2.5 A",
        "at least 1.5 A",
    ],
)
def test_what_is_no_plain_range_with_one_unit_carries_nothing(typed: str) -> None:
    problems = _against(RANGE, typed)
    assert len(problems) == 1
    assert "1.5 A" in problems[0]


def test_the_first_end_is_held_together_with_the_last_of_its_own_range() -> None:
    typed = "between 1 and 2 A when idle, between 3 and 4 A when it turns"
    assert _against("It draws between 1 A and 2 A", typed) == ()
    assert _against("It draws between 3 A and 4 A", typed) == ()
    assert len(_against("It draws between 1 A and 4 A", typed)) == 1
    assert len(_against("It draws between 3 A and 2 A", typed)) == 1


def test_a_dash_with_a_space_before_it_only_is_asked_about() -> None:
    (problem,) = _against(RANGE, "between 1,5 -2,5 A")
    assert "it writes 1,5 with a comma" in problem


@pytest.mark.parametrize(
    "typed",
    ["mellom 1 200 og 1 500 rpm", "between 1200 and 1500 rpm", "mellom 1 200-1 500 rpm"],
)
def test_a_whole_range_is_held_with_and_without_the_unit_at_its_first_number(typed: str) -> None:
    assert _against("It turns at between 1200 and 1500 rpm", typed) == ()
    assert _against("It turns at between 1200 rpm and 1500 rpm", typed) == ()
    assert len(_against("It turns at between 1500 rpm and 1200 rpm", typed)) == 1
    assert len(_against("It turns at between 1200 V and 1500 rpm", typed)) == 1


def test_the_first_number_of_a_list_joined_by_to_is_asked_about() -> None:
    first = figures("between 1,5 to 2,5 A to 3,5 A", spoken=True)[0]
    assert (first.number, first.lent) == ("1,5", "")


def test_a_brief_s_own_range_carries_no_unit_to_its_first_number() -> None:
    assert len(brief_problems(_brief("It draws between 1.5 and 2.5 A"))) == 1
    assert [one.lent for one in figures("between 1.5 and 2.5 A")] == ["", ""]
    assert [one.lent for one in figures("between 1.5 and 2.5 A", spoken=True)] == ["A", ""]


# ------------------------------------------------------- a limit that is not always a limit

AT_MOST = ("at most", "no more than", "not more than", "maximum", "or less")
AT_LEAST = ("at least", "no less than", "not less than", "minimum", "or more")


def _criteria(phrases: tuple[str, ...]) -> list[str]:
    return [
        f"It takes 5 A {phrase}" if phrase.startswith("or ") else f"It takes {phrase} 5 A"
        for phrase in phrases
    ]


@pytest.mark.parametrize(
    ("typed", "why"),
    [
        ("At most 5 A for more than 2 s", "for a time"),
        ("At most 5 A, for more than 2 s", "for a time"),
        ("At most 5 A, but for 2 s it may be more", "for a time"),
        ("At most 5 A at 12 V for more than 2 s", "for a time"),
        ("For more than 2 s it draws at most 5 A", "for a time"),
        ("For more than 2 s, it draws at most 5 A", "for a time"),
        ("When warm for 2 h it draws at most 5 A", "for a time"),
        ("The maximum for a moment is 5 A", "for a moment"),
        ("max 5 A for a while", "for a while"),
        ("At most 5 A for very long", "for very long"),
        ("No more than 5 A more than 3 times", "for a time"),
        ("At most 5 A on average", "on average"),
        ("At most 5 A at 12 V on average", "on average"),
        ("5 A maximum on average", "on average"),
        ("5 A max. on average", "on average"),
        ("5 A max. at 12 V?", "a question"),
        ("On average it draws at most 5 A", "on average"),
        ("It draws at most 5 A as a rule", "as a rule"),
        ("As a rule, it draws at most 5 A", "as a rule"),
        ("Not more than 5 A except at the start", "except"),
        ("At most 5 A, except 3 A motors", "except"),
        ("At most 5 A, but briefly 7 A", "briefly"),
        ("At most 5 A, usually 2 h", "usually"),
        ("At most 5 A, usually 6 A", "usually"),
        ("At most 5 A, usually 3 Ah", "usually"),
        ("At most 5 A usually 3 A", "usually"),
        ("Usually 3 A at most 5 A", "usually"),
        ("It is usually at most 5 A", "usually"),
        ("The maximum is usually 5 A", "usually"),
        ("Usually it runs indoors and draws at most 5 A", "usually"),
        ("Usually at 12 V it draws at most 5 A", "usually"),
        ("Why at most 5 A", "why"),
        ("about 5 A at most", "only about right"),
        ("~5 A max", "only about right"),
        ("It draws max about 5 A", "only about right"),
        ("The maximum is roughly 5 A", "only about right"),
        ("It draws roughly at most 5 A", "only about right"),
        ("It draws roughly not more than 5 A", "only about right"),
        ("Den trekker omtrent ikke mer enn 5 A", "only about right"),
        ("At most 5 A?", "a question"),
        ("At most 5 A at 12 V?", "a question"),
        ("Is it 5 A at most?", "a question"),
        ("It must not draw much more than 5 A", "much"),
        ("It must not normally draw more than 5 A", "normally"),
        ("It need not draw more than 5 A", "need not"),
        ("It needn't draw more than 5 A", "need not"),
        ("It is not significantly more than 5 A", "significantly"),
        ("It must not draw more than 5 A by much", "by much"),
        ("I need it for 2 s at most 5 A", "for a time"),
        ("For a while at most 5 A", "for a while"),
        ("I 2 timer trekker den høyst 5 A", "for a time"),
        ("At most 5 A, unless it is cold", "unless"),
        ("høyst 5 A i snitt", "snitt"),
        ("høyst 5 A i en time", "i en time"),
        ("høyst 5 A i mer enn 2 s", "for a time"),
        ("høyst 5 A i noen sekunder", "i noen sekunder"),
        ("ikke mer enn 5 A i 2 s", "for a time"),
        ("ikke mer enn omtrent 5 A", "only about right"),
        ("Den trekker maks 5 A, bortsett fra ved start", "bortsett"),
        ("I gjennomsnitt høyst 5 A", "gjennomsnitt"),
        ("At most 5 A, but only for 2 s", "for a time"),
        ("At most 5 A but only for 2 s", "for a time"),
        ("At most 5 A, and only for 2 s", "for a time"),
        ("At most 5 A and only for 2 s", "for a time"),
        ("At most 5 A, just for 2 s", "for a time"),
        ("At most 5 A, though only for 2 s", "for a time"),
        ("maks 5 A, men bare i 2 sekunder", "for a time"),
        ("At most 5 A for both motors for 2 s", "for a time"),
        ("At most 5 A for the first 2 s", "for a time"),
        ("At most 5 A for the motor running 2 s", "for a time"),
        ("At most 5 A for the first seconds", "for the first seconds"),
        ("At most 5 A for the first minute", "for the first minute"),
        ("At most 5 A for a second after the start", "for a second"),
        ("At most 5 A during the start-up period", "during the start-up period"),
        ("At most 5 A for the initial seconds", "for the initial seconds"),
        ("At most 5 A for a long time", "for a long time"),
        ("At most 5 A for at most a minute", "for at most a minute"),
        ("At most 5 A during the day", "during the day"),
        ("For very long it must draw at most 5 A", "for very long"),
        ("høyst 5 A i flere timer", "i flere timer"),
        ("At most 5 A, not without exceptions", "exceptions"),
        ("At most 5 A, no exceptions other than at the start", "other than"),
        ("At most 5 A, but not briefly", "briefly"),
        ("At most 5 A without brief peaks", "brief peaks"),
        ("It must not normally draw more than 5 A, no exceptions", "normally"),
        ("It usually draws, when cold and wet, at most 5 A", "usually"),
        ("At most, say, 5 A or max say 5 A", "only about right"),
    ],
)
def test_an_older_phrase_said_loosely_is_no_limit_and_the_person_is_told_what_to_say(
    typed: str, why: str
) -> None:
    phrases = [*AT_MOST, "not exceed", "ikke mer enn"]
    held_by_words = _criteria(tuple(phrases))
    for criterion in held_by_words:
        problems = _against(criterion, typed)
        assert len(problems) == 1, criterion
    told = [one for c in held_by_words for one in _against(c, typed) if "plain words" in one]
    assert told
    for problem in told:
        assert "does not hold" not in problem
        assert f"({why}" in problem or f", {why}" in problem
        assert "ask the person to say" in problem


@pytest.mark.parametrize(
    "typed",
    ["At least 5 A for 2 s", "5 A minimum?", "about 5 A at least", "minst 5 A i snitt"],
)
def test_the_other_row_is_held_to_the_same(typed: str) -> None:
    for criterion in _criteria(AT_LEAST):
        assert len(_against(criterion, typed)) == 1, criterion


@pytest.mark.parametrize(
    "typed",
    [
        "at most 5 A at 12 V",
        "It must draw at most 5 A at any time",
        "It runs for 2 h and draws at most 5 A",
        "Run for 2 h, at most 5 A, at most 2 kg",
        "At most 5 A, run for 2 h and stay quiet",
        "At most 5 A and it must run for 2 h",
        "At most 5 A. Usually it is off. Is that clear?",
        "It usually stands still and draws at most 5 A",
        "At most 5 A, and it is usually off",
        "5 A max. Usually it is off. Is that clear?",
        "Usually 3 A max. It draws at most 5 A",
        "For 2 h it runs at 3 V min. Then at most 5 A",
        "At most 5 A, on average 2 A",
        "At most 5 A, ideally 2,5 A",
        "At most 5 A but it is usually 3 A",
        "At most 5 A, I want it to run for 2 h",
        "I want each time at most 5 A",
        "Usually 3 A, at most 5 A",
        "The average current must be at most 5 A",
        "The average must be at most 5 A",
        "Gjennomsnittsstrømmen må være høyst 5 A",
        "That is why it must draw at most 5 A",
        "It must not supply more than 5 A",
        "It does not apply more than 5 A",
        "It must not draw more than 5 A by the door",
        "That is the reason why they need at most 5 A",
        "At most 5 A, and the lamp is usually off",
        "At most 5 A og den er vanligvis av",
        "They need no more than 5 A",
        "The motors need at most 5 A",
        "They need not more than 5 A",
        "At most 5 A by the way",
        "max 5 A supply",
        "The maximum is exactly 5 A",
        "The maximum current is 5 A",
        "ikke mer enn 5 A",
        "høyst 5 A ved 12 V",
        "At most 5 A, no exceptions",
        "At most 5 A without exception",
        "At most 5 A without any exceptions",
        "maks 5 A, uten unntak",
        "At most 5 A, not even briefly",
        "At most 5 A, no brief peaks",
        "At most 5 A for both motors at the same time",
        "At most 5 A for every motor at any time",
        "At most 5 A for the timer",
        "At most 5 A for the motor timer",
        "At most 5 A for the period sensor",
        "At most 5 A for a timer",
        "At most 5 A for the hour hand",
        "At most 5 A for long life",
        "At most 5 A for longer battery life",
        "At most 5 A for a long-life battery",
        "At most 5 A, for the first time",
        "At most 5 A for the day sensor",
        "At most 5 A for a second motor",
        "At most 5 A, and for 2 h it must run",
        "The rules say at most 5 A",
        "I would say at most 5 A",
        "The guard has slots around at least 5 A",
        "The data is about at least 5 A",
    ],
)
def test_a_plain_limit_holds_as_before(typed: str) -> None:
    (figure,) = [one for one in figures(typed, spoken=True) if one.number == "5"]
    assert figure.hedges == ()
    assert _against(f"It draws {figure.bound} 5 A".replace("not mer", "ikke mer"), typed) == ()


@pytest.mark.parametrize(
    ("criterion", "typed"),
    [
        ("The average current is at most 1 A", "the average current must be at most 1 A"),
        ("It stops in at most 5 s", "at most 5 s"),
        ("It rests for at most 10 minutes", "for at most 10 minutes"),
        ("It runs for at least 2 h", "it must run for at least 2 h"),
        ("It runs at least 30 minutes", "at least 30 minutes on one charge"),
        ("It runs for at least 2 h", "I want a run time of at least 2 h"),
        ("It runs for at least 2 h", "for a run time of at least 2 h"),
        ("It rests for at most 10 minutes", "It rests over a time of at most 10 minutes"),
        ("It runs for at least 2 h", "at least 2 h, normally 3 h"),
        ("It turns at maximum 1200 rpm", "maks 1 200 rpm, vanligvis 900 rpm"),
        ("It weighs at most 2 kg", "It must hold for 10 s, and weigh at most 2 kg"),
    ],
)
def test_a_time_that_is_the_figure_itself_or_is_said_of_another_thing_loosens_nothing(
    criterion: str, typed: str
) -> None:
    assert _against(criterion, typed) == ()


def test_a_criterion_that_says_the_same_loosening_is_held_as_before() -> None:
    assert (
        _against("It holds at least 5 kg for at least 10 s", "at least 5 kg for at least 10 s")
        == ()
    )
    assert _against("Den holder minst 5 kg for 10 s", "minst 5 kg i 10 s") == ()
    assert _against("It draws at most 5 A on average", "at most 5 A on average") == ()
    # In another language, or in another word for the same.
    for typed, same in (
        ("maks 5 A i snitt", "on average"),
        ("maks 5 A i gjennomsnitt", "averaged"),
        ("høyst 5 A, unntatt ved oppstart", "except when starting"),
        ("høyst 5 A, bortsett fra ved oppstart", "apart from the start"),
        ("Den trekker normalt høyst 5 A", "as a rule"),
    ):
        assert _against(f"It draws at most 5 A {same}", typed) == (), typed
    assert len(_against("It draws at most 5 A as a rule", "maks 5 A i snitt")) == 1
    assert len(_against("It draws at most 5 A on average", "høyst 5 A, unntatt ved start")) == 1
    # What the criterion leaves out is asked about, and so is another loosening than it says.
    assert len(_against("It draws at most 5 A on average", "at most 5 A for 2 s on average")) == 1
    assert len(_against("It draws at most 5 A on average", "at most 5 A as a rule")) == 1
    assert len(_against("It holds at least 5 kg for 9 s", "at least 5 kg for 10 s")) == 1


def test_a_plain_message_beside_a_loose_one_holds_and_a_range_is_not_held_to_this() -> None:
    assert _against("It draws at most 5 A", "At most 5 A? Yes. At most 5 A.") == ()
    assert _against("It draws between 1 A and 2 A", "between 1 A and 2 A on average") == ()
    assert _against("It draws at most 5 A to 7 A", "at most 5 A to 7 A?") == ()
    assert _against("It must not exceed 5 A", "It must not exceed 5 A on average") == ()


def test_a_refusal_names_a_few_of_the_words_that_loosen_a_limit() -> None:
    typed = "Usually, maybe, about 5 A at most, in general, on average?"
    (problem,) = _against("It draws at most 5 A", typed)
    assert "(only about right, a question, usually)" in problem


def test_a_refusal_names_the_same_words_whichever_way_the_figure_is_said_first() -> None:
    for typed in ("At most 5 A? At most 5 A on average.", "At most 5 A on average. At most 5 A?"):
        (problem,) = _against("It draws at most 5 A", typed)
        assert "(a question)" in problem


def test_a_figure_whose_words_are_not_clear_is_told_of_once() -> None:
    problems = _against("A draw of more than 5 A is not allowed", "It draws 6 A")
    assert len(problems) == 1
    assert "more than one way" in problems[0]


@pytest.mark.parametrize(
    ("typed", "why"),
    [
        ("at most about 5 A", "words between the limit and its figure"),
        ("at most ~5 A", "words between the limit and its figure"),
        ("at most the usual 5 A", "words between the limit and its figure"),
        ("max about 5 A", "only about right"),
    ],
)
def test_a_word_between_a_limit_and_its_figure_is_told_of(typed: str, why: str) -> None:
    (problem,) = _against("It draws at most 5 A", typed)
    assert "does not hold" not in problem
    assert f"({why})" in problem
    for other in ("at most 6 A", "at most 5 V", "at least 5 A", "5 A"):
        (problem,) = _against(f"It draws {other}", typed)
        assert "does not hold" in problem, other


def test_a_figure_that_is_missing_is_still_said_to_be_missing() -> None:
    (problem,) = _against("It draws at most 6 A", "At most 5 A on average")
    assert "does not hold with that unit and that bound" in problem
    (problem,) = _against("It draws at least 5 A", "At most 5 A on average")
    assert "does not hold with that unit and that bound" in problem


@pytest.mark.parametrize(
    "text",
    [
        "between 1 and 2 A and " * 5_000,
        "between 1 and 2 A and 3 and 4 and " * 4_000 + "5 V",
        "between 1,5" + " " * 60_000 + "- 2,5 A",
        "at most 5 A usually " * 2_000,
        "at most 5 A for " * 2_000,
        "at most 5 A for " + "the " * 20_000,
        "at most 5 A for both the " * 2_000,
        "at most 5 A " + "usually " * 10_000,
        "usually " * 10_000 + "at most 5 A",
        "must not " + "much " * 20_000 + "draw more than 5 A",
        "at most 5 A, usually " + "x " * 30_000,
    ],
)
def test_a_text_written_to_be_slow_is_read_at_a_cost_near_its_length(text: str) -> None:
    started = time.perf_counter()
    assert figures(text, spoken=True)
    assert time.perf_counter() - started < 5.0
