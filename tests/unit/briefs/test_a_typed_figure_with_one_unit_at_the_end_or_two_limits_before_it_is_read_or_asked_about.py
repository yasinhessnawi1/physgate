"""One unit at the end serves both numbers, a limit may stand behind its figure, and two are asked.

What a person types is read a little further than what a brief writes: the first number of a pair
or of a range after "between" is read by the unit at the end, and "or less" and "not exceed" set
the limit "at most" does. Two limits before one figure that are not the same are asked about, and
only there: a brief's own words are read as they were.
"""

from __future__ import annotations

import time

import pytest

from physgate.briefs.check import brief_problems, figures, intake_problems


def _brief(criterion: str, source: str = "stated by Ada in intake i-1, turn 2") -> str:
    return f"# T\n\n## Context\n\nWords.\n\n## Acceptance criteria\n\n1. {criterion} [{source}].\n"


def _against(criterion: str, message: str) -> tuple[str, ...]:
    """Every problem of a brief whose one criterion cites only ``message``."""
    text = _brief(criterion)
    return brief_problems(text) + intake_problems(
        text, operator="Ada", intake_id="i-1", messages={2: message}, quoted={2}
    )


def _numbers(message: str) -> list[str]:
    return [one.number for one in figures(message, spoken=True)]


# ------------------------------------------------------------------------ one unit at the end


@pytest.mark.parametrize(
    ("typed", "written"),
    [
        ("12,5 ± 0,5 mm", "12.5 ± 0.5 mm"),
        ("12,5±0,5 mm", "12.5 ± 0.5 mm"),
        ("12,5 ± 0.5 mm", "12.5 ± 0.5 mm"),
        ("-12,5 ± 0,5 °C", "-12.5 ± 0.5 °C"),
        ("1 200 ± 50 rpm", "1200 ± 50 rpm"),
        ("1 200,5 ± 0,5 rpm", "1200.5 ± 0.5 rpm"),
        ("1 200.5 ± 0.5 rpm", "1200.5 ± 0.5 rpm"),
    ],
)
def test_the_first_number_of_a_pair_is_read_by_the_unit_at_its_end(
    typed: str, written: str
) -> None:
    assert _against(f"It is {written}", f"It is {typed}") == ()
    other = written.replace("± ", "± 7")
    assert len(_against(f"It is {other}", f"It is {typed}")) == 1
    assert any("writes a number (" in one for one in brief_problems(_brief(f"It is {typed}")))


@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("between 1,5 and 2,5 A", ["1.5", "2.5"]),
        ("Between 1,5 and 2,5 A", ["1.5", "2.5"]),
        ("mellom 1,5 og 2,5 A", ["1.5", "2.5"]),
        ("Den trekker mellom 1,5 og 2 A.", ["1.5", "2"]),
        ("between -1,5 and 2,5 °C", ["-1.5", "2.5"]),
        ("between 1 200 and 1 500 rpm", ["1200", "1500"]),
        ("mellom 1 200,5 og 1 500 rpm", ["1200.5", "1500"]),
        ("mellom 1 200.5 og 1 500 rpm", ["1200.5", "1500"]),
        # As before: a list, a range without its word right before it, or no unit at the end.
        ("Between pins 1,2 and 3,5 V", ["1,2", "3.5"]),
        ("mellom pinnene 1,2 og 3,5 V", ["1,2", "3.5"]),
        ("pins 1,2 to 3,5 V", ["1,2", "3.5"]),
        ("pins 1,2 and 3,5 V", ["1,2", "3.5"]),
        ("1,5 and 2,5 A", ["1,5", "2.5"]),
        ("from 1,5 to 2,5 A", ["1,5", "2.5"]),
        ("fra 1 200 til 1 500 rpm", ["1 200", "1500"]),
        ("between 1,5 to 2,5 A", ["1.5", "2.5"]),
        ("between about 1,5 and 2,5 A", ["1,5", "2.5"]),
        ("in between: 1,5 and 2,5 A", ["1,5", "2.5"]),
        ("betweenness 1,5 and 2,5 A", ["1,5", "2.5"]),
        ("imellom 1,5 og 2,5 A", ["1,5", "2.5"]),
        ("between 1,5 and 2,5", ["1,5", "2,5"]),
        ("between 1,5, 2 and 3 A", ["1,5", "2", "3"]),
        ("between 1,5 or 2,5 A", ["1,5", "2.5"]),
        ("between 1,500 and 2,5 A", ["1,500", "2.5"]),
        ("between 1,2,3 and 4 A", ["1,2,3", "4"]),
        ("between 1'200 and 1 500 rpm", ["1'200", "1500"]),
        ("mellom 0 200 og 1 500 rpm", ["0 200", "1500"]),
    ],
)
def test_the_first_number_of_a_range_is_read_by_the_unit_at_its_end_only_after_between(
    typed: str, read: list[str]
) -> None:
    assert _numbers(typed) == read
    # In a brief no comma and no space is read.
    assert [one.number for one in figures(typed)] == [
        one.written for one in figures(typed, spoken=True)
    ]


def test_the_first_number_of_a_range_is_shown_without_the_unit_at_its_end() -> None:
    first, last = figures("between 1,5 and 2,5 A", spoken=True)
    point, _ = figures("between 1.5 and 2.5 A", spoken=True)

    assert (first.stated, first.held, first.said) == (point.stated, point.held, point.said)
    assert (first.unit, first.written, last.unit) == ("", "1,5", "A")
    assert _against("It turns at between 1200 and 1500 rpm", "between 1 200 and 1 500 rpm") == ()
    assert len(_against("It turns at 1200 rpm", "between 1 200 and 1 500 rpm")) == 1


# ------------------------------------------------------------------ more phrases of one limit

NO_LIMIT = (
    ("about 5 A or less", "or less"),
    ("It draws only 5 A or less", "or less"),
    ("It draws ~5 A or less", "or less"),
    ("It draws almost 5 A or less", "or less"),
    ("Den trekker omtrent 5 A eller mindre", "eller mindre"),
    ("Den trekker cirka 5 A eller mer", "eller mer"),
    ("roughly 5 A or more", "or more"),
    ("It draws 5 A or less often", "or less"),
    ("It has 5 A or more motors", "or more"),
    ("Is it 5 A or less?", "or less"),
    ("5 A or more at 12 V?", "or more"),
    ("Er den 5 A eller mer?!", "eller mer"),
    ("It is usually 5 A or less", "or less"),
    ("It is seldom 5 A or less", "or less"),
    ("5 A or less or more", "or less"),
    ("It must not exceed 5 A by much", "not exceed"),
    ("It must not exceed 5 A (by much)", "not exceed"),
    ("It must not exceed 5 A by 2 A", "not exceed"),
    ("It must not exceed 5 A at the start by much", "not exceed"),
    ("It must not exceed 5 A at the start by 2 A", "not exceed"),
    ("It must not exceed 5 A for long", "not exceed"),
    ("It must not exceed 5 A often", "not exceed"),
    ("It must not exceed 5 A significantly", "not exceed"),
    ("It must not exceed about 5 A", "not exceed …"),
    ("It need not exceed 5 A", "not exceed"),
    ("It might not exceed 5 A", "not exceed"),
    ("It normally does not exceed 5 A", "not exceed"),
    ("Why not exceed 5 A", "not exceed"),
    ("Must it not exceed 5 A?", "not exceed"),
    ("It must not exceed 5 A, right?", "not exceed"),
    ("It must not normally exceed 5 A", "not exceed …"),
    ("It must never exceed 5 A", "not exceed …"),
    ("It does not need to exceed 5 A", "not exceed …"),
    ("It is preferably 5 A or less", "or less"),
)
#: A limit that holds for a time only, mostly, or but for something: in words that stand anywhere
#: in the figure's sentence.
NOT_ALWAYS = (
    ("It must not exceed 5 A for more than 2 s", "not exceed"),
    ("It must not exceed 5 A, for more than 2 s", "not exceed"),
    ("It must not exceed 5 A for longer than 2 s", "not exceed"),
    ("It should not exceed 5 A for over 2 s", "not exceed"),
    ("It must not exceed 5 A for 2 s", "not exceed"),
    ("It must not exceed 5 A for more than two seconds", "not exceed"),
    ("It must not exceed 5 A at 12 V for more than 2 s", "not exceed"),
    ("It must not exceed 5 A for very long", "not exceed"),
    ("It must not exceed 5 A for a while", "not exceed"),
    ("It must not exceed 5 A more than 3 times", "not exceed"),
    ("It must not exceed 5 A more than once", "not exceed"),
    ("It must not exceed 5 A longer than 2 s", "not exceed"),
    ("For more than 2 s, it must not exceed 5 A", "not exceed"),
    ("When warm for 2 h it must not exceed 5 A", "not exceed"),
    ("It must not exceed 5 A except briefly", "not exceed"),
    ("It must not exceed 5 A, except at the start", "not exceed"),
    ("It must not exceed 5 A apart from at the start", "not exceed"),
    ("It must not exceed 5 A, but briefly it may", "not exceed"),
    ("It must not exceed 5 A but for brief peaks", "not exceed"),
    ("It must not exceed 5 A most of the time", "not exceed"),
    ("It must not exceed 5 A on average", "not exceed"),
    ("It must not exceed 5 A average", "not exceed"),
    ("It must not exceed 5 A average at 12 V", "not exceed"),
    ("It must not exceed 5 A averaged over the day", "not exceed"),
    ("It must not exceed 5 A in general", "not exceed"),
    ("It must not exceed 5 A as a rule", "not exceed"),
    ("It must not exceed 5 A in most cases", "not exceed"),
    ("It must not exceed 5 A at 12 V on average", "not exceed"),
    ("It must not exceed 5 A at 12 V by much", "not exceed"),
    ("On average it must not exceed 5 A", "not exceed"),
    ("Usually at 12 V it must not exceed 5 A", "not exceed"),
    ("It draws 5 A or less for most of the time", "or less"),
    ("It draws 5 A or less, usually", "or less"),
    ("It draws 5 A or less for more than 2 s", "or less"),
    ("As a rule it draws 5 A or less", "or less"),
    ("In most cases it gives 5 A or more", "or more"),
    ("It gives 5 A or more on average", "or more"),
    ("Den trekker 5 A eller mindre i snitt", "eller mindre"),
    ("Den trekker 5 A eller mindre i mer enn 2 s", "eller mindre"),
    ("Den trekker 5 A eller mindre, bortsett fra ved start", "eller mindre"),
    ("Stort sett trekker den 5 A eller mindre", "eller mindre"),
    ("Den gir 5 A eller mer i de fleste tilfeller", "eller mer"),
)


@pytest.mark.parametrize(("said", "read"), NO_LIMIT + NOT_ALWAYS)
def test_a_new_phrase_that_is_loosened_or_asked_is_in_no_row(said: str, read: str) -> None:
    figure = next(one for one in figures(said, spoken=True) if one.unit == "A")
    assert (figure.bound, figure.limit, figure.clear) == (read, "", True)
    for phrase in ("at most", "maximum", "no more than", "at least", "minimum", "no less than"):
        assert len(_against(f"It draws {phrase} 5 A", said)) == 1, phrase


@pytest.mark.parametrize(
    "said",
    [
        "It must not exceed 5 A at any time",
        "It does not exceed 5 A when powered by USB",
        "The supply must not exceed 5 A",
        "It must not exceed 5 A. Is that clear?",
        "It must draw 5 A or less from a 12 V supply",
        "Keep it quiet, and 5 A or less.",
        "It needs 5 A or less",
        "It could be only one motor. 5 A or less",
        "It is usually off. It must not exceed 5 A. It runs for 2 h on average.",
        "It must not exceed 5 A and must run for 2 h",
        "It runs for 2 h, and it must not exceed 5 A",
        "It must draw 5 A or less, and run for more than 2 h",
        "It must not exceed 5 A for the motor at 12 V",
        "It must not exceed 5 A for the motor while it turns",
        "It must not exceed 5 A at more than 12 V",
        "Write in the brief that it must not exceed 5 A",
        "The average current must not exceed 5 A",
        "It must draw 5 A or less, the largest average supply current",
    ],
)
def test_a_new_phrase_said_plainly_is_at_most(said: str) -> None:
    for phrase in ("at most", "maximum", "no more than", "not more than"):
        assert _against(f"It draws {phrase} 5 A", said) == (), phrase


def test_the_older_phrases_keep_their_row_and_are_loosened_as_the_newer_ones_are() -> None:
    for said in (
        "At most 5 A?",
        "about 5 A at most",
        "It is usually at most 5 A",
        "It draws at most 5 A for more than 2 s",
        "On average it draws at most 5 A",
    ):
        (figure,) = [one for one in figures(said, spoken=True) if one.number == "5"]
        assert figure.limit == "at most" and figure.hedges, said
        assert len(_against("It draws no more than 5 A", said)) == 1, said


# ------------------------------------------------------------------ two limits before a figure

TWO_LIMITS = (
    "at least max 5 A",
    "It must handle at least maximum 5 A",
    "It must handle at least a maximum of 5 A",
    "at least about max 5 A",
    "above the maximum of 5 A",
    "above a maximum of 5 A",
    "below the maximum of 5 A",
    "It is above max 5 A",
    "It draws well above max 5 A",
    "beyond the maximum of 5 A",
    "outside the maximum of 5 A",
    "over the maximum of 5 A",
    "over the maximum current of 5 A",
    "Den trekker over maks 5 A",
    "above the rated maximum of 5 A",
    "above the absolute rated maximum current of 5 A",
    "no less than the maximum of 5 A",
    "not less than the maximum of 5 A",
    "ikke mindre enn maks 5 A",
    "more than the maximum of 5 A",
    "less than max 5 A",
    "mer enn maks 5 A",
    "It exceeds the maximum of 5 A",
    "It surpasses the maximum of 5 A",
    "Den overstiger maks 5 A",
    "Den overskrider maks 5 A",
    "> maks 5 A",
    ">= max 5 A",
    "minst maks 5 A",
    "minimum maximum 5 A",
    "It needs min max 5 A",
    "at least no more than 5 A",
    "at least not more than 5 A",
    "minst ikke mer enn 5 A",
    "at least at most 5 A",
    "at least at most maximum 5 A",
    "at least up to 5 A",
    "at most min 5 A",
    "at most the minimum of 5 A",
    "høyst minst 5 A",
    "maximum at least 5 A",
    "maximum more than 5 A",
    "at most no less than 5 A",
    "høyst ikke mindre enn 5 A",
    "no more than the minimum of 5 A",
    "It must not exceed the minimum of 5 A",
    "It must stay under the minimum of 5 A",
    "It is under the minimum of 5 A",
    "It keeps under max 5 A",
    "< min 5 A",
    "It needs 3 V, above the maximum of 5 A",
    "It needs 3 V, and at least max 5 A",
    "above max 5 A",
    "at or above the maximum of 5 A",
    "equal to or more than the maximum of 5 A",
    "at or below the minimum of 5 A",
    "at least at or below the maximum of 5 A",
    "It is below the maximum of 5 A",
)
ONE_LIMIT = (
    ("under load it draws max 5 A", "maximum"),
    ("Under load, max 5 A", "maximum"),
    ("under max 5 A", "maximum"),
    ("It runs under a maximum of 5 A", "maximum"),
    ("It runs hot under a maximum load of 5 A", "maximum"),
    ("It is under max 5 A load", "maximum"),
    ("min 3 A, max 5 A", "maximum"),
    ("min 3 A maks 5 A", "maximum"),
    ("3 A minimum max 5 A", "maximum"),
    ("3 A min. max. 5 A", "maximum"),
    ("3 A over the maximum of 5 A", "maximum"),
    ("3 A, at least max 5 A", "maximum"),
    ("maximum at most 5 A", "at most"),
    ("at least minimum 5 A", "minimum"),
    ("no more than the maximum of 5 A", "maximum"),
    ("at least, max 5 A", "maximum"),
    ("At least: max 5 A", "maximum"),
    ("It is at least safe and max 5 A", "maximum"),
    ("At least it draws max 5 A", "maximum"),
    ("The lamp above max 5 A", "maximum"),
    ("The label above the max 5 A fuse", "maximum"),
    ("It is outside max 5 A", "maximum"),
    ("Averaged over the maximum of 5 A", "maximum"),
    ("over the maximum period of 5 A", "maximum"),
    ("It ramps over a maximum of 5 A", "maximum"),
    ("up to a maximum of 5 A", "maximum"),
    ("It goes up to at least 5 A", "at least"),
    ("within at most 5 A", "at most"),
    ("at most up to 5 A", "up to"),
    ("It must stop within less than 5 A", "less than"),
    ("It must stop at least within 5 A", "within"),
    ("It must at least not exceed 5 A", "not exceed"),
    ("The maximum current is at least 5 A", "at least"),
    ("It has a maximum less than 5 A", "less than"),
    ("a maximum of at least 5 A", "at least"),
    ("It must not go above the maximum of 5 A", "not maximum"),
    ("It must never exceed the maximum of 5 A", "not maximum"),
    ("at least over 5 A", "above"),
    ("at least max 3 V and max 5 A", "maximum"),
    ("It is under a maximum of 5 A", "maximum"),
    ("It runs hot under the maximum of 5 A", "maximum"),
    # At a limit or on its near side is that limit, said twice.
    ("at or below the maximum of 5 A", "maximum"),
    ("It must be at or below the max 5 A", "maximum"),
    ("It must be at or below a maximum of 5 A", "maximum"),
    ("equal to or less than the maximum of 5 A", "maximum"),
    ("lik eller mindre enn maks 5 A", "maximum"),
    ("at or above the minimum of 5 A", "minimum"),
    ("equal to or more than the minimum of 5 A", "minimum"),
    # A comparison that names no side, and minutes.
    ("sooner than max 5 A", "maximum"),
    ("It is better than max 5 A", "maximum"),
    ("It is easier than the max 5 A", "maximum"),
    ("It must be at least better than 5 A", "better than"),
    ("It runs for some min max 5 A", "maximum"),
    ("Den går i noen min maks 5 A", "maximum"),
)


@pytest.mark.parametrize("said", TWO_LIMITS)
def test_two_limits_before_one_figure_are_asked_about(said: str) -> None:
    figure = next(one for one in figures(said, spoken=True) if one.unit == "A")
    assert not figure.clear
    (problem,) = _against(f"It draws {figure.bound.replace(' …', '')} 5 A", said)
    assert problem.endswith("its words around 5 can be read in more than one way")
    # In a brief the nearest limit is read, as before.
    assert all(one.clear for one in figures(said))


@pytest.mark.parametrize(("said", "read"), ONE_LIMIT)
def test_one_limit_and_a_word_that_may_not_bound_it_are_read_as_before(
    said: str, read: str
) -> None:
    figure = [one for one in figures(said, spoken=True) if one.unit == "A"][-1]
    assert (figure.bound, figure.clear) == (read, True)
    assert figure.stated == [one for one in figures(said) if one.unit == "A"][-1].stated


def test_a_brief_s_own_two_limits_are_held_by_what_held_them() -> None:
    assert _against("It must handle at least max 5 A", "max 5 A") == ()


@pytest.mark.parametrize(
    "text",
    [
        "at least " * 15_000 + "max 5 A",
        "max " * 30_000 + "5 A",
        "above the maximum of 5 A " * 5_000,
        "at least the " * 10_000 + "max 5 A",
        "between " * 15_000 + "1,5 and 2,5 A",
        "between 1,5 and 2,5 A " * 5_000,
        "5 A or less " * 10_000,
        "must not exceed 5 A by " * 5_000,
        "must not exceed 5 A " + "by " * 30_000,
        "must not exceed 5 A" + " " * 60_000 + "x",
        "maximum " + "of " * 30_000 + "5 A",
        "need" + " " * 60_000 + "not exceed 5 A",
        "must not exceed 5 A for " * 3_000,
        "must not exceed 5 A " + "for " * 30_000,
        "for " * 30_000 + "must not exceed 5 A",
        "at or below the " * 8_000 + "max 5 A",
    ],
)
def test_a_text_written_to_be_slow_is_read_at_a_cost_near_its_length(text: str) -> None:
    started = time.perf_counter()
    assert figures(text, spoken=True)
    assert time.perf_counter() - started < 5.0
