"""What a person writes the Norwegian way is read, and two phrases of one limit are one limit.

Two things a message may do that a brief may not, or that differ from the brief's own words. It
may write a decimal with a comma and set thousands apart with a space, where a unit right behind
tells what is meant. And it may say a limit in another phrase of the same closed row: "høyst"
for "at most", never "less than". Every other writing is asked about or compared by its words.
"""

from __future__ import annotations

import time

import pytest

from physgate.briefs.check import brief_problems, figures, intake_problems
from physgate.briefs.wording import SAME_LIMIT


def _brief(criterion: str, source: str = "stated by Ada in intake i-1, turn 2") -> str:
    return f"# T\n\n## Context\n\nWords.\n\n## Acceptance criteria\n\n1. {criterion} [{source}].\n"


def _against(criterion: str, message: str) -> tuple[str, ...]:
    """Every problem of a brief whose one criterion cites only ``message``."""
    text = _brief(criterion)
    return brief_problems(text) + intake_problems(
        text, operator="Ada", intake_id="i-1", messages={2: message}, quoted={2}
    )


# ----------------------------------------------------------------------------------- numbers

READ = [
    ("0,5 A", "0.5 A"),
    ("0,5A", "0.5 A"),
    ("0,5 A!", "0.5 A"),
    ("12,25 mm", "12.25 mm"),
    ("1,2345 mm", "1.2345 mm"),
    ("1200,5 rpm", "1200.5 rpm"),
    ("-0,5 °C", "-0.5 °C"),
    ("\u22120,5 °C", "-0.5 °C"),
    ("+0,5 °C", "0.5 °C"),
    ("1 200 rpm", "1200 rpm"),
    ("1\u00a0200 rpm", "1200 rpm"),
    ("1\u2009200 rpm", "1200 rpm"),
    ("1\u202f200 rpm", "1200 rpm"),
    ("12 000 rpm", "12000 rpm"),
    ("1 200 000 Pa", "1200000 Pa"),
    ("-1 200 rpm", "-1200 rpm"),
    ("1 200,5 rpm", "1200.5 rpm"),
    ("1 200,25 rpm", "1200.25 rpm"),
    ("1 200.5 rpm", "1200.5 rpm"),
    ("1\u00a0200.25 rpm", "1200.25 rpm"),
    ("-1 200.5 rpm", "-1200.5 rpm"),
    ("1 200 000.5 Pa", "1200000.5 Pa"),
]


@pytest.mark.parametrize(("typed", "written"), READ)
def test_a_number_typed_the_norwegian_way_is_the_number_the_brief_writes(
    typed: str, written: str
) -> None:
    assert _against(f"It is at most {written}", f"It is at most {typed}") == ()
    # Another value of the same digits is still another value.
    other = written.replace(written.lstrip("-")[0], "7", 1)
    assert len(_against(f"It is at most {other}", f"It is at most {typed}")) == 1
    # In a brief it is refused as before, with the way to write it.
    if typed.lstrip("+-\u2212")[:-1] != written.lstrip("-")[:-1]:
        problems = brief_problems(_brief(f"It is at most {typed}", "lamp note, p. 2"))
        assert any("writes a number (" in one for one in problems)


ASKED = [
    ("1,500 rpm", "1.500 rpm", "with a comma"),
    ("1,500 rpm", "1500 rpm", "with a comma"),
    ("1 200,500 rpm", "1200.500 rpm", "with a comma"),
    ("0,5", "0.5 (dimensionless)", "with a comma"),
    ("pins 1,2 and 4", "1.2 (dimensionless)", "with a comma"),
    ("0,5 or so", "0.5 (dimensionless)", "with a comma"),
    ("1 200", "1200 (dimensionless)", "with its digits set apart"),
    ("1 200 of them", "1200 (dimensionless)", "with its digits set apart"),
    ("1'200 rpm", "1200 rpm", "with its digits set apart"),
    ("1\u2019200 rpm", "1200 rpm", "with its digits set apart"),
    ("1_200 rpm", "1200 rpm", "with its digits set apart"),
    ("1 200'300 rpm", "1200300 rpm", "with its digits set apart"),
    ("1,200.5 rpm", "1200.5 rpm", "with a comma"),
    ("1.200,5 rpm", "1200.5 rpm", "with a comma"),
    ("1 200.500 rpm", "1200.500 rpm", "with its digits set apart"),
    ("1 200.5", "1200.5 (dimensionless)", "with its digits set apart"),
    ("0 200.5 rpm", "200.5 rpm", "with its digits set apart"),
    ("1'200.5 rpm", "1200.5 rpm", "with its digits set apart"),
    ("1_200.5 rpm", "1200.5 rpm", "with its digits set apart"),
    ("pin 1 200.5 mm", "1200.5 mm", "with its digits set apart"),
    ("1,2,3 mm", "1.23 mm", "with a comma"),
    (",5 A", "0.5 A", "with a comma"),
    ("0 200 rpm", "200 rpm", "with its digits set apart"),
    ("0 200 rpm", "0200 rpm", "with its digits set apart"),
    ("012 200 rpm", "012200 rpm", "with its digits set apart"),
    ("0,5e3 g", "0.5 g", "with a comma"),
    ("0,5 × 10³ g", "500 g", "with a comma"),
    ("12,500 ± 0.5 mm", "12.500 ± 0.5 mm", "with a comma"),
    ("12,5 ± 0,500 mm", "12.5 ± 0.500 mm", "with a comma"),
    ("1'200 ± 50 mm", "1200 ± 50 mm", "with its digits set apart"),
    ("0 200 ± 50 mm", "200 ± 50 mm", "with its digits set apart"),
    ("pin 3 100 ± 5 mm", "3100 ± 5 mm", "with its digits set apart"),
    ("12,5 or so ± 0.5 mm", "12.5 ± 0.5 mm", "with a comma"),
    ("12,5 omtrent ± 0.5 mm", "12.5 ± 0.5 mm", "with a comma"),
    ("12,5 ± 0.5", "12.5 ± 0.5 (dimensionless)", "with a comma"),
]


@pytest.mark.parametrize(("typed", "written", "how"), ASKED)
def test_a_number_that_can_be_read_in_two_ways_is_still_asked_about(
    typed: str, written: str, how: str
) -> None:
    problems = _against(f"It is {written}", f"It is {typed}")

    assert len(problems) == 1 and "which the cited message does not hold" in problems[0]
    assert "ask the person to say it again: it writes " in problems[0] and how in problems[0]


NAMED = [
    "pin 3 100 mm",
    "pins 3 100 mm",
    "Pin no. 3 100 mm",
    "pin #3 100 mm",
    "pins 1, 2 and 3 100 mm",
    "pins 1-3 100 mm",
    "channel 3 100 mm",
    "motor 3 100 mm",
    "part number 3 100 mm",
    "pinne 3 100 mm",
    "pinnene 2 og 3 100 mm",
    "servokanal 3 100 mm",
    "kanal nr. 3 100 mm",
    "nr 3 100 mm",
]
#: Every word that names a numbered thing, and one form of each Norwegian ending.
NAMING = (
    "pin gpio channel ch port slot terminal motor servo sensor wheel leg joint axis part item "
    "board module step stage phase figure fig table section chapter page sheet line row column "
    "version revision rev type model class level layer variant option requirement point test case "
    "cell hole input output number no nr id ben ledd del spor side ark rad lag krav hull kl pins "
    "classes pinne kanal hjul akse kort modul trinn steg fase figur tabell kapittel avsnitt linje "
    "kolonne versjon modell klasse nivå alternativ punkt nummer klemme inngang utgang kanalen "
    "kanaler kanalene hjulet servokanal"
)


@pytest.mark.parametrize("message", NAMED)
def test_a_group_behind_a_word_that_names_a_numbered_thing_is_asked_about(message: str) -> None:
    problems = _against("It is 3100 mm", message)

    assert len(problems) == 1 and "it writes 3 100 with its digits set apart" in problems[0]


@pytest.mark.parametrize("word", NAMING.split())
def test_every_word_that_names_a_numbered_thing_keeps_its_number(word: str) -> None:
    assert len(_against("It is 3100 mm", f"{word} 3 100 mm")) == 1


@pytest.mark.parametrize(
    "message", ["The shaft is 3 100 mm", "pin 4, the shaft 3 100 mm", "the pin is 3 100 mm"]
)
def test_a_group_behind_any_other_word_is_one_number(message: str) -> None:
    assert _against("It is 3100 mm", message) == ()


def test_a_decimal_behind_a_word_that_names_a_numbered_thing_is_one_number() -> None:
    assert _against("It draws 0.5 A", "motor 0,5 A") == ()
    assert _against("It is 1.2 mm", "the pins 1,2 mm apart") == ()


def test_trailing_zeros_are_compared_as_they_are_for_a_point() -> None:
    for typed in ("0,50 A", "0.50 A"):
        assert _against("It draws 0.50 A", f"It draws {typed}") == ()
        assert len(_against("It draws 0.5 A", f"It draws {typed}")) == 1


def test_both_sides_of_a_pair_are_read_the_norwegian_way() -> None:
    assert _against("It is 12.5 ± 0.5 mm", "Den er 12,5 mm ± 0,5 mm") == ()
    assert len(_against("It is 12.5 ± 0.5 mm", "Den er 12,5 mm ± 0,25 mm")) == 1
    assert _against("It turns at 1200 ± 50 rpm", "1 200 rpm ± 50 rpm") == ()


def test_a_question_about_the_words_shows_the_number_as_the_person_wrote_it() -> None:
    (problem,) = _against("It draws 0.5 A", "More than 0,5 A is not allowed")

    assert problem.endswith("its words around 0,5 can be read in more than one way")


def test_a_brief_s_own_number_is_never_read_the_norwegian_way() -> None:
    assert [one.number for one in figures("at most 0,5 A and 1 200 rpm")] == ["0,5", "1 200"]
    spoken = figures("at most 0,5 A and 1 200 rpm", spoken=True)
    assert [(one.number, one.written) for one in spoken] == [("0.5", "0,5"), ("1200", "1 200")]


@pytest.mark.parametrize(
    "text",
    [
        "pins " + "1, " * 20_000 + "3 100 mm",
        "pin 3 100 mm " * 5_000,
        "0,5 A " * 10_000,
        "1 200 " * 20_000 + "rpm",
        "not " * 15_000 + "more than 0,5 A",
        "at least max 5 A " * 8_000,
        "at least " * 15_000 + "max 5 A",
        "max 5 A " + "the limit is " * 10_000,
    ],
)
def test_a_message_written_to_be_slow_is_read_at_a_cost_near_its_length(text: str) -> None:
    started = time.perf_counter()
    assert figures(text, spoken=True)
    assert time.perf_counter() - started < 5.0


# ------------------------------------------------------------------------------------ limits

#: Each row as people write it: the phrase, and how it stands around a figure.
AT_MOST = (
    "It draws at most 5 A",
    "It draws no more than 5 A",
    "It draws not more than 5 A",
    "It must not draw more than 5 A",
    "It draws maximum 5 A",
    "It draws max 5 A",
    "It draws max. 5 A",
    "It draws ≤ 5 A",
    "It draws <= 5 A",
    "Den trekker høyst 5 A",
    "Den trekker maks 5 A",
    "Den trekker maksimalt 5 A",
    "Den trekker ikke mer enn 5 A",
    "Den skal ikke trekke mer enn 5 A",
    "It draws 5 A at most",
    "The maximum current is 5 A",
    "It draws 5 A or less",
    "It draws 5 A, or less",
    "Den trekker 5 A eller mindre",
    "It must not exceed 5 A",
)
AT_LEAST = (
    "It draws at least 5 A",
    "It draws no less than 5 A",
    "It draws not less than 5 A",
    "It must not draw less than 5 A",
    "It draws minimum 5 A",
    "It draws min 5 A",
    "It draws min. 5 A",
    "It draws ≥ 5 A",
    "It draws >= 5 A",
    "Den trekker minst 5 A",
    "Den trekker minimalt 5 A",
    "Den trekker ikke mindre enn 5 A",
    "Den skal ikke trekke mindre enn 5 A",
    "It draws 5 A at least",
    "The minimum current is 5 A",
    "It draws 5 A or more",
    "It draws 5 A, or more",
    "Den trekker 5 A eller mer",
)
#: Limits near a row that are in neither.
IN_NO_ROW = (
    "It draws 5 A",
    "It draws less than 5 A",
    "It draws more than 5 A",
    "It draws below 5 A",
    "It draws under 5 A",
    "It draws < 5 A",
    "It draws above 5 A",
    "It draws over 5 A",
    "It draws > 5 A",
    "It draws up to 5 A",
    "It draws within 5 A",
    "It must never exceed 5 A",
    "It must not normally exceed 5 A",
    "It exceeds 5 A",
    "It must exceed 5 A",
    "It draws not above 5 A",
    "It draws not below 5 A",
    "It draws not at most 5 A",
    "It draws not at least 5 A",
    "It draws not maximum 5 A",
    "It draws at most about 5 A",
    "It draws at least about 5 A",
    "It draws not more than about 5 A",
    "It draws at most ±5 A",
    "It draws from at most 5 A to 7 A",
    "It draws not 5 A or less",
    "It must not draw 5 A or more",
    "Den trekker ikke 5 A eller mindre",
    "It draws less than 5 A or less",
    "It draws more than 5 A or less",
    "It draws more than 5 A or more",
    "It draws 5 A or lower",
    "Den trekker mindre enn 5 A",
    "Den trekker mer enn 5 A",
    "Den trekker opptil 5 A",
    "Den trekker ikke minst 5 A",
    "Den trekker ikke høyst 5 A",
)
#: A row's words with another word among them that leaves another limit, or that stand loose.
#: Compared by their words as before, and in no row.
LOOSENED = (
    "It draws not much more than 5 A",
    "It does not only draw more than 5 A",
    "It does not necessarily draw less than 5 A",
    "Den trekker ikke mer enn omtrent 5 A",
    "Den tåler ikke mer enn en 5 A sikring",
    "Den trekker ikke bare mer enn 5 A",
    "Den trekker ikke mye mindre enn 5 A",
    "Mer enn vanlig er ikke 5 A",
    "Den trekker ikke 5 A mer enn vanlig",
)


@pytest.mark.parametrize("criterion", AT_MOST)
def test_each_way_to_say_at_most_holds_the_others_and_nothing_else(criterion: str) -> None:
    assert [one for one in AT_MOST if _against(criterion, one)] == []
    for other in (*AT_LEAST, *IN_NO_ROW):
        assert len(_against(criterion, other)) == 1, other
        assert len(_against(other, criterion)) >= 1, other


@pytest.mark.parametrize("criterion", AT_LEAST)
def test_each_way_to_say_at_least_holds_the_others_and_nothing_else(criterion: str) -> None:
    assert [one for one in AT_LEAST if _against(criterion, one)] == []
    for other in (*AT_MOST, *IN_NO_ROW):
        assert len(_against(criterion, other)) == 1, other
        assert len(_against(other, criterion)) >= 1, other


@pytest.mark.parametrize("said", LOOSENED)
def test_a_phrase_with_another_word_in_it_is_in_no_row(said: str) -> None:
    for phrase in ("at most", "maximum", "no more than", "at least", "minimum", "no less than"):
        assert len(_against(f"It draws {phrase} 5 A", said)) == 1, phrase
        assert len(_against(said, f"It draws {phrase} 5 A")) == 1, phrase


#: A bound with another limit's word outside it: the words read are the bound's alone, as before,
#: but the limit meant may be the other way, so it is in no row.
TURNED_BY_ANOTHER = (
    ("at least max 5 A", "maximum"),
    ("It must handle at least maximum 5 A", "maximum"),
    ("It must handle more than the maximum of 5 A", "maximum"),
    ("no less than the maximum of 5 A", "maximum"),
    ("no less than the rated maximum of 5 A", "maximum"),
    ("above the maximum of 5 A", "maximum"),
    ("over the maximum current of 5 A", "maximum"),
    ("beyond the maximum of 5 A", "maximum"),
    ("It exceeds the maximum of 5 A", "maximum"),
    ("It surpasses the maximum of 5 A", "maximum"),
    ("up to the maximum of 5 A", "maximum"),
    ("Den overstiger maks 5 A", "maximum"),
    ("Den overskrider maks 5 A", "maximum"),
    ("minst maks 5 A", "maximum"),
    ("mer enn maks 5 A", "maximum"),
    ("> maks 5 A", "maximum"),
    (">= maks 5 A", "maximum"),
    ("Den er utenfor maks 5 A", "maximum"),
    ("Den trekker sjelden maks 5 A", "maximum"),
    ("It seldom draws max 5 A", "maximum"),
    ("It is above the usual 5 A maximum", "above maximum"),
    ("It is over the usual 5 A maximum", "maximum"),
    ("The maximum is over the usual 5 A", "maximum"),
    ("It is above the 2 h rated maximum of 5 A", "maximum"),
    ("At least, say, max 5 A", "maximum"),
    ("5 A maximum or more", "maximum"),
    ("5 A maximum, or more", "maximum"),
    ("Max 5 A must be exceeded", "maximum"),
    ("Maks 5 A skal overskrides", "maximum"),
    ("From max 5 A upwards", "maximum"),
    ("Fra maks 5 A og oppover", "maximum og oppover"),
    ("at least no more than 5 A", "no more than"),
    ("at least not more than 5 A", "not more than"),
    ("minst ikke mer enn 5 A", "not mer enn"),
    ("at least at most 5 A", "at most"),
    ("no more than the minimum of 5 A", "minimum"),
    ("at most min 5 A", "minimum"),
    ("below minimum 5 A", "minimum"),
    ("mindre enn minimum 5 A", "minimum"),
    ("It must stay under the minimum of 5 A", "minimum"),
    ("It stays beneath the minimum of 5 A", "minimum"),
    ("It stays within the minimum of 5 A", "minimum"),
    ("< min 5 A", "minimum"),
    ("høyst minst 5 A", "minimum"),
    ("opptil minst 5 A", "minimum"),
    ("5 A minimum or less", "minimum"),
    ("From min 5 A downwards", "minimum"),
    ("at most no less than 5 A", "no less than"),
    ("høyst ikke mindre enn 5 A", "not mindre enn"),
)


@pytest.mark.parametrize(("said", "read"), TURNED_BY_ANOTHER)
def test_a_bound_with_another_limit_s_word_outside_it_is_in_no_row(said: str, read: str) -> None:
    (figure,) = [one for one in figures(said, spoken=True) if one.unit == "A"]
    assert (figure.bound, figure.limit) == (read, "")
    for phrase in ("at most", "no more than", "maximum", "at least", "no less than", "minimum"):
        # Its own words hold it as they did before there was a table.
        if phrase != read:
            assert len(_against(f"It draws {phrase} 5 A", said)) == 1, phrase
            assert len(_against(said, f"It draws {phrase} 5 A")) >= 1, phrase


@pytest.mark.parametrize(
    "said",
    [
        "The maximum current is at most 5 A",
        "Grense: maks 5 A",
        "The limit is max 5 A",
        "no more than the maximum of 5 A",
        "It draws at least 3 A and at most 5 A",
        "It needs more than 3 V. Max 5 A",
        "It draws a maximum of 5 A",
        "It draws max 5 A at above 20 °C",
        "It draws max 5 A under load",
        "It draws max 5 A above the deck",
        "It draws max 5 A at more than 20 °C",
        "It draws max 5 A and is at least safe",
        "It needs more than 3 V. At 20 °C it draws max 5 A",
    ],
)
def test_a_word_of_the_same_limit_or_of_another_figure_turns_nothing(said: str) -> None:
    for phrase in ("at most", "no more than", "maximum"):
        assert _against(f"It draws {phrase} 5 A", said) == (), phrase


#: Every word that may stand between a bound and its figure and says how near it is, and those
#: that leave the limit what it is.
SOFTENING = (
    "about around approximately approx roughly some exactly say only just circa ca omtrent rundt "
    "cirka"
)
EXACT = ("exactly", "only", "just")


@pytest.mark.parametrize("word", SOFTENING.split())
def test_a_word_between_a_bound_and_its_figure_keeps_it_out_of_the_row(word: str) -> None:
    for said in (f"It draws maximum {word} 5 A", f"The maximum current is {word} 5 A"):
        assert len(_against("It draws at most 5 A", said)) == 1, said
        assert len(_against(said, "It draws at most 5 A")) == 1, said
        # By its words it is the maximum, but not where a person says it of about 5 A.
        assert len(_against("It draws max 5 A", said)) == (word not in EXACT), said
        assert _against(said, said) == (), said
    assert len(_against("It draws at least 5 A", f"Den trekker minst {word} 5 A")) == 1


#: Every word that loosens a negation, and how each stands between it and its comparison.
LOOSENING = (
    "really much far lot many bit little just always often seldom way deal uncommon unusual rare "
    "mye langt stort særlig vesentlig betydelig litt noe bare kun alltid ofte sjelden sjeldent "
    "uvanlig nevneverdig nødvendigvis normalt vanligvis"
)


@pytest.mark.parametrize("word", LOOSENING.split())
def test_a_word_that_loosens_a_negation_keeps_it_out_of_the_row(word: str) -> None:
    for comparison, phrase in (("more than", "at most"), ("mindre enn", "at least")):
        said = f"It does not draw {word} {comparison} 5 A"
        assert len(_against(f"It draws {phrase} 5 A", said)) == 1


def test_only_a_word_behind_the_last_negation_loosens_it() -> None:
    said = "It is not much louder and does not draw more than 5 A"

    assert _against("It draws at most 5 A", said) == ()


def test_the_table_is_two_closed_rows() -> None:
    assert SAME_LIMIT == (
        ("at most", "no more than", "not more than", "maximum", "not mer enn")
        + ("or less", "eller mindre", "not exceed"),
        ("at least", "no less than", "not less than", "minimum", "not mindre enn")
        + ("or more", "eller mer"),
    )


@pytest.mark.parametrize("other", ["6 A", "5 mA", "-5 A"])
def test_one_limit_in_two_phrases_still_needs_the_same_number_and_unit(other: str) -> None:
    assert len(_against("It draws at most 5 A", f"Den trekker høyst {other}")) == 1


def test_one_limit_in_two_phrases_still_needs_the_same_pair() -> None:
    assert _against("It is at most 12 ± 0.5 mm", "Den er høyst 12 ± 0,5 mm") == ()
    assert len(_against("It is at most 12 ± 0.5 mm", "Den er høyst 12 ± 0,25 mm")) == 1
    assert len(_against("It is at most 12 mm", "Den er høyst 12 ± 0,5 mm")) == 1


def test_a_range_s_end_is_in_no_row() -> None:
    said = "It is at most 5 A to 7 A"

    assert _against(said, said) == ()
    assert len(_against(said, "Den er høyst 5 A til 7 A")) == 1


def test_what_its_own_words_held_before_they_still_hold() -> None:
    for said in (*IN_NO_ROW, *LOOSENED):
        assert _against(said, said) == (), said
    # Left out of the row for the word between, and still one with it by its words, where that
    # word does not say the figure is only about right.
    assert _against("Den trekker ikke mer enn 5 A", "Den trekker ikke mer enn de 5 A") == ()
    said = "Den trekker ikke mer enn omtrent 5 A"
    assert len(_against("Den trekker ikke mer enn 5 A", said)) == 1


def test_a_refusal_shows_the_limit_in_the_writer_s_words() -> None:
    (problem,) = _against("Den trekker ikke mer enn 5 A", "It draws at least 5 A")

    assert "states not mer enn 5 A, which" in problem and "at most" not in problem


def test_the_two_changes_hold_together() -> None:
    assert _against("It draws at most 0.5 A", "Den skal ikke trekke mer enn 0,5 A") == ()
    assert _against("It turns at no less than 1200 rpm", "minst 1 200 rpm") == ()
    assert len(_against("It draws at most 0.5 A", "Den skal trekke mer enn 0,5 A")) == 1
