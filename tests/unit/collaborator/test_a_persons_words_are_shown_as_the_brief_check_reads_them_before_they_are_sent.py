"""With ``--read-back`` a person's words are shown as the brief's check reads them, then sent.

The brief's check holds a brief to the figures it reads in the person's message, and it does not
read everything a person can say: a minus, a decimal comma, half of a unit in two words. So the
words are held back, shown with each number as it is read, and sent only by the person's
``/send``. Every row runs the real command over the stand-in binary of the rig.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest
from collaborator_rig import (
    BRIEF_SHA256,
    FIRST_MESSAGE,
    SECOND_MESSAGE,
    THIRD_MESSAGE,
    Held,
    answers,
    ask,
    hold,
    propose,
    stream,
)

from physgate.briefs.check import figure_places, figures
from physgate.collaborator.cli import add_parser
from physgate.collaborator.read_back import shown_back
from physgate.collaborator.record import MAX_MESSAGE

LOOK = "[look again]"


def _messages(held: Held) -> list[object]:
    return [line.arguments["text"] for line in held.lines if line.action == "message"]


# ------------------------------------------------------------------------- what is shown


def test_every_number_is_shown_in_its_words_as_the_brief_check_reads_it() -> None:
    assert shown_back("It must draw at most 0,5 A from a 5 V supply.") == (
        "[you said] It must draw at most 0,5 A from a 5 V supply.",
        '[value 1] "It must draw at most >0<,5 A from a 5 V supply." is read as: '
        "limit at most, number 0, unit none",
        '[value 2] "It must draw at most 0,>5< A from a 5 V supply." is read as: '
        "limit none, number 5, unit A",
        '[value 3] "at most 0,5 A from a >5< V supply." is read as: limit none, number 5, unit V',
        "[look again] a comma stands between digits: write 0.5 or 1200, no comma",
    )
    assert shown_back("I want a small lamp with one dimmer.") == (
        "[you said] I want a small lamp with one dimmer.",
        "[no value] no number is read in these words",
    )


@pytest.mark.parametrize(
    ("said", "warned"),
    [
        ("at most 0,5 A", "a comma stands"),
        ("1,200 mAh", "a comma stands"),
        ("1 500 mAh", "stands inside a number"),
        ("1'500 mAh", "stands inside a number"),
        ("at most .5 A", "begins with a point"),
        ("at most zero point five amps", "written in words"),
        ("zero point 5 amps", "written in words"),
        ("twenty five of them", "written in words"),
        ("half a volt", "written in words"),
        ("at least -10 °C", "a minus is not read"),
        ("minus 10 degrees Celsius", "a minus is not read"),
        ("10 degrees below zero", "a minus is not read"),
        ("minus 10 degrees Celsius", "only the first word of a unit"),
        ("200 milliamp hours", "only the first word of a unit"),
        ("3 newton metres", "only the first word of a unit"),
        ("3 newton millimetres", "only the first word of a unit"),
        ("0.5 m A", "only the first word of a unit"),
        ("15 A at most", "a limit is not read"),
        ("15 A or less", "a limit is not read"),
        ("maximum 15 A", "a limit is not read"),
        ("under 2 kg", "a limit is not read"),
        ("no higher than 40 °C", "a limit is not read"),
        ("at most about 5 A", "a limit is not read"),
        ("≤ 5 A", "a limit is not read"),
        ("the maximum current is 5 A", "a limit is not read"),
        ("smaller than 100 mm", "a limit is not read"),
        ("lighter than 2 kg", "a limit is not read"),
        ("not longer than 30 mm", "a limit is not read"),
        ("no worse than 0.1 mm", "a limit is not read"),
        ("not exceeding 5 A", "a limit is not read"),
        ("it can never exceed 5 A", "a limit is not read"),
        ("up to and including 5 A", "a limit is not read"),
        ("5 mm or shorter", "a limit is not read"),
        ("0.1 mm or better", "a limit is not read"),
        ("5 A, at most", "a limit is not read"),
        ("10 screws or fewer", "a limit is not read"),
        ("It cannot draw more than 0.5 A.", "the wrong way round"),
        ("It must not weigh more than 2 kg", "the wrong way round"),
        ("it mustn't draw more than 5 A", "the wrong way round"),
        ("no greater than 5 A", "the wrong way round"),
        ("not less than 5 A", "the wrong way round"),
        ("nothing may come within 5 mm", "the wrong way round"),
        ("The servo gives 1.8 kg cm", "only the first word of a unit"),
        ("5 ounce inches", "only the first word of a unit"),
        ("5 pound feet", "only the first word of a unit"),
        ("5 kg force", "only the first word of a unit"),
        ("5 mm2", "a unit is not read whole"),
        ("5 mm^2", "a unit is not read whole"),
        ("2 Nm", "a unit is not read whole"),
        ("200 mah", "a unit is not read whole"),
        ("5 kg-cm", "a unit is not read whole"),
        ("5 amp-hours", "a unit is not read whole"),
        ("a 12-volt supply", "a unit is not read whole"),
        ("5 Volts", "a unit is not read whole"),
        ("5 milli amps", "a unit is not read whole"),
        ("5 square millimetres", "a unit is not read whole"),
        ("[-10 °C]", "a minus is not read"),
        ("temperature:-10 °C", "a minus is not read"),
        ("+5/-10 %", "a minus is not read"),
        ("sub zero", "a minus is not read"),
        ("5 degrees under zero", "a minus is not read"),
        ("1/2 A", "a fraction is not read"),
        ("½ A", "a fraction is not read"),
        ("it draws 5 point 5 watts", "written in words"),
        ("a quarter of an amp", "written in words"),
        ("a dozen volts", "written in words"),
    ],
)
def test_what_the_brief_check_does_not_read_is_named(said: str, warned: str) -> None:
    assert [line for line in shown_back(said) if line.startswith(LOOK) and warned in line]


@pytest.mark.parametrize(
    "said",
    [
        "at most 0.5 A",
        "It must draw at most 0.5 A from a 5 V supply.",
        "12 ± 0.1 mm",
        "criterion 2 needs 2 V",
        "a small lamp with one dimmer",
        "at one point it may stop",
        "one 5 V supply",
        "it runs on 5 V or 12 V",
        "a 5-10 V supply",
        "one hand can turn it",
        "holes at 10 20 30 mm",
        "a shelf above the desk in my small study has 5 V",
        "The shelf under my desk has 5 V",
        "powered over USB at 5 V",
        "after 5 min 30 s",
        "it takes 5 V, at most 2 A",
        "use 5 V rather than 12 V",
        "no more than 5 A",
        "no less than 5 A",
        "it must not exceed 5 A",
        "it has no fan and draws more than 5 A",
        "6 AA cells",
        "an 8-bit controller",
        "pin 21/PF5 is free",
        "a 4-pin plug and a 3-D print",
        "5 square plates",
        "four 5 mm feet",
        "a 5 N force",
        "2 N*m",
        "5 mm² of copper",
        "a dozen screws",
        "it runs 24/7",
    ],
)
def test_words_the_brief_check_reads_whole_give_no_warning(said: str) -> None:
    assert [line for line in shown_back(said) if line.startswith(LOOK)] == []


def test_a_sign_that_joins_two_numbers_is_no_minus() -> None:
    warned = [line for line in shown_back("10%-20% of it") if line.startswith(LOOK)]

    assert len(warned) == 1 and "a unit is not read whole" in warned[0], "the first % is not read"


def test_a_place_is_given_for_every_figure_and_no_other() -> None:
    said = "criterion 2 needs 2 V and 12 ± 0.1 mm"
    places = figure_places(said)

    assert [said[start:end] for start, end in places] == [one.number for one in figures(said)]
    assert places[0] == (18, 19), "the criterion's own number is no figure"


# ------------------------------------------------------------------------- hold, send, drop


def test_nothing_is_recorded_or_sent_until_the_person_sends_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    halves = ["It must draw at most 0.5 A", "  from a 5 V supply. "]
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    unsent = hold(tmp_path / "a", monkeypatch, capsys, [*halves, "/end"], read_back=True)
    assert unsent.binary.spawns == []
    assert [line.action for line in unsent.lines] == ["open", "end", "end"]

    sent = hold(
        tmp_path / "b",
        monkeypatch,
        capsys,
        [*halves, "/send", "/end"],
        stream(ask()),
        read_back=True,
    )
    assert len(sent.binary.spawns) == 1
    assert _messages(sent) == [SECOND_MESSAGE]
    for shown in shown_back(SECOND_MESSAGE):
        assert shown in sent.said
    assert sent.said.count(
        "[not sent] /send sends exactly these words, /again drops them, another line adds to them"
    ) == len(halves)


@pytest.mark.parametrize(
    ("typed", "told"),
    [
        (f"/confirm {BRIEF_SHA256}", "[not recorded, not sent] words are waiting"),
        (f"/start {BRIEF_SHA256}", "[not recorded, not sent] words are waiting"),
        ("/end", "[dropped, not sent]"),
        (None, "[dropped, not sent]"),
        ("/again", "[dropped, not sent]"),
        ("   ", "[not sent] /send sends exactly these words"),
        ("/send now", "[not recorded, not sent] the commands are"),
        ("/again now", "[not recorded, not sent] the commands are"),
    ],
)
def test_waiting_words_are_never_sent_by_anything_but_send(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    typed: str | None,
    told: str,
) -> None:
    given = [FIRST_MESSAGE] if typed is None else [FIRST_MESSAGE, typed]
    held = hold(tmp_path, monkeypatch, capsys, given, read_back=True)

    assert held.code == 0
    assert held.binary.spawns == []
    assert {line.action for line in held.lines} == {"open", "end"}
    assert [line for line in held.said if line.startswith(told)]


def test_words_dropped_by_again_are_in_no_later_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    typed = [FIRST_MESSAGE, "/again", SECOND_MESSAGE, "/send"]
    held = hold(tmp_path, monkeypatch, capsys, typed, stream(ask()), read_back=True)

    assert _messages(held) == [SECOND_MESSAGE]


def test_a_proposal_is_confirmed_once_no_words_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    confirm = f"/confirm {BRIEF_SHA256}"
    typed = [FIRST_MESSAGE, "/send", SECOND_MESSAGE, "/send", THIRD_MESSAGE, "/send"]
    typed += ["One more thing.", confirm, "/again", confirm]
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        typed,
        stream(ask()),
        stream(ask()),
        stream(propose()),
        read_back=True,
    )

    assert [line.action for line in held.lines].count("confirm") == 1
    assert (held.lines[-2].action, held.lines[-2].outcome) == ("freeze", "carried_out")


def test_words_over_the_limit_together_are_not_added_and_the_earlier_ones_stay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    first = "x" * (MAX_MESSAGE - 5)
    typed = [first, "y" * 5, "/send", first, "y" * 4, "/send"]
    held = hold(tmp_path, monkeypatch, capsys, typed, stream(ask()), stream(ask()), read_back=True)

    assert _messages(held) == [first, f"{first} yyyy"]
    assert [line for line in held.said if line.startswith("[not added]")] == [
        "[not added] the words together are over 4000 characters: /send or /again"
    ]


def test_a_refused_line_leaves_the_waiting_words_as_they_were(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    typed = [FIRST_MESSAGE, "turn\u202eed", "/send"]
    held = hold(tmp_path, monkeypatch, capsys, typed, stream(ask()), read_back=True)

    assert _messages(held) == [FIRST_MESSAGE]


def test_send_with_no_words_waiting_does_nothing_and_never_sends_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    typed = ["/send", "/again", FIRST_MESSAGE, "/send", "/send"]
    held = hold(tmp_path, monkeypatch, capsys, typed, stream(ask()), read_back=True)

    assert _messages(held) == [FIRST_MESSAGE]
    assert held.said.count("[not sent] no words are waiting") == 3


# ------------------------------------------------------------------- with the flag and without


def test_the_record_says_the_flag_was_given_and_nothing_of_it_without(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    given = hold(tmp_path / "a", monkeypatch, capsys, ["/end"], read_back=True)
    absent = hold(tmp_path / "b", monkeypatch, capsys, ["/send", "/again"])

    opened = dict(given.lines[0].arguments)
    assert (
        opened.pop("read_back", None) == "each message shown with its values and sent by the person"
    )
    assert opened == absent.lines[0].arguments
    assert "/send" in given.said[0] and "/again" in given.said[0]
    # Without it the two are unknown commands, answered in the words an unknown one always was.
    unknown = "[not recorded, not sent] the commands are /confirm, /start and /end"
    assert absent.said[1:] == [unknown, unknown]
    assert "/send" not in absent.said[0]


def test_the_model_is_sent_the_same_bytes_with_the_flag_as_without(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    words = [FIRST_MESSAGE, SECOND_MESSAGE]
    plain = hold(tmp_path / "a", monkeypatch, capsys, words, *answers()[:2])
    typed = [line for one in words for line in (one, "/send")]
    shown = hold(tmp_path / "b", monkeypatch, capsys, typed, *answers()[:2], read_back=True)

    assert len(plain.binary.prompts) == 2
    assert shown.binary.prompts == plain.binary.prompts


def test_the_command_takes_the_flag_and_is_without_it_unless_it_is_given() -> None:
    parser = argparse.ArgumentParser()
    add_parser(parser.add_subparsers())
    given = ["collaborate", "intake", "--operator", "Ada", "--out", "a", "--params", "p"]

    assert parser.parse_args(given).read_back is False
    assert parser.parse_args([*given, "--read-back"]).read_back is True
