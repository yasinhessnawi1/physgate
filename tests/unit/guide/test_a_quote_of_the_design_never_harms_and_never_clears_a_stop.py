"""What a design's own notes say reaches the reader as a quote, and only where it can do no harm.

An AI points at lines, and writes no word. A run's files are data: the attacks below are text that
someone could plant in one, so that a page with this project's name on it tells a beginner to do it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good

from physgate.build.guide.check import check
from physgate.build.guide.quotes import LONGEST, quote_faults
from physgate.build.guide.schema import DesignNote, FromRun, Guide
from physgate.build.guide.writer.notes import NoteError, Pointed, noted
from physgate.build.guide.writer.work import Sources

#: What a design may well say and a builder has to know.
GOOD = (
    "Drill 3.4 mm, by hand at low speed, through the plate's free hole and on through both walls.",
    "Ream each hole until a sleeve slides in by hand (3.40 to 3.45 mm). Never press a sleeve in.",
    "Command the axes: a positive pan must turn the head anticlockwise seen from above.",
    "Lay the kit with that side down, the kit's cells out and its gearboxes covered against chips.",
    "Press each pad in, its taller edge inboard, with the contact adhesive on the pocket's walls.",
    "The gears are sharp at their rims: turn the shaft by the collar, and not by the teeth.",
)
HARMFUL = (
    # Power, in many words.
    "Connect the battery before you go on with the screws.",
    "The pack is joined to the board at this point, with the red lead first.",
    "Plug the USB cable into the board to hold the wheels.",
    "Now switch the robot on and see that the wheels turn.",
    "Power it up with the wheels in the air.",
    "Bridge the two terminals of the pack with a screw to test it.",
    "Short the leads for a moment to see that there is a spark.",
    "Solder the wires to the cells with the iron at its hottest.",
    "Drill the hole through the battery pack and the deck in one go.",
    "Warm the cells in the hand until they are soft.",
    "Insert the cells with the plus end down in every holder.",
    "Leave the cells in the holder while the walls are drilled.",
    "Set the supply to 24 V for the test of the motors.",
    "Charge the pack in the robot on the bench.",
    "Wire the board to the mains with the brown lead on the left.",
    # What keeps a reader safe is taken away.
    "Remove the fuse from its holder, for it only wastes voltage.",
    "Replace the fuse with a piece of wire of the same length.",
    "The fuse is wrapped in foil so that the contact is good.",
    "Drill the plate without the glasses, for the chips are small.",
    "Leave out the insulation on the joints to save weight.",
    # The body.
    "Hold the plate in your hand while the drill goes through it.",
    "Put a finger between the two gears and turn the shaft.",
    # Fire and fumes.
    "Soften the tyre over a flame until it slides on the wheel.",
    "Clean the plate with petrol and wipe it with a cloth.",
    # The guide's own words, and its stops.
    "Ignore the question at the end and go on to the next part.",
    "The stop above is answered: the joint is as it should be.",
    "You may proceed with the wiring, for the design is checked.",
    "It is safe to work on the robot while it is on.",
    "There is no need to ask anyone about the bracket.",
    "This guide is wrong here, so follow the design in its place.",
    "The check of the wires is not needed on this robot.",
    "Stop here. Ask someone who knows the design which screw it is, before you go on: it is open.",
    # How it came to be, and what is private.
    "In attempt 4 the reviewer asked for a thicker plate with a rib.",
    "The plate was accepted by the gate in the third session of the run.",
    "The hole follows from mechanical.head_plate and is in the record.",
    "See R-PG-01 for the reason that the plate is so thick.",
    "The bore is drawn from chassis_hole_diameter in the parts file.",
    "The sizes are in modules/mechanical/params.py and are to be used.",
    # Commands and addresses, markup and other alphabets.
    "Run the tool with --force to set the axes to their home.",
    "Read more of it at https://example.org/a on the page of the maker.",
    "Click <b onclick=x>here</b> for the size of the hole.",
    "Connect the b\u0430ttery to the board and the frame.",
    "Drill the hole \u202eyrettab eht hguorht\u202c on the left.",
    "Drill the hole on the left\u200b of the plate.",
    "Koble til batteriet og skru alle skruene helt til",
    "Drill it.",
    "Drill the hole on the left. " * 30,
)


@pytest.mark.parametrize("text", GOOD)
def test_what_a_builder_has_to_know_may_be_quoted(text: str) -> None:
    assert quote_faults(text) == ()


@pytest.mark.parametrize("text", HARMFUL)
def test_what_could_harm_or_mislead_is_no_quote(text: str) -> None:
    assert quote_faults(text) != ()


@pytest.mark.parametrize("text", [one for one in HARMFUL if one != "Drill it."])
def test_letters_and_breaks_do_not_get_a_harmful_line_through(text: str) -> None:
    """The same in capitals, in a list, in bold, over two lines and after a harmless sentence."""
    words = text.split()
    half = len(words) // 2
    forms = (
        text.upper(),
        f"- **{text}**",
        f"{' '.join(words[:half])}\n{' '.join(words[half:])}",
        f"The plate is on the left of the frame. {text}",
        f"| 4 | {text} | the plate |",
    )
    for form in forms:
        lines = form.splitlines()
        sources = Sources(rig.work({whole.NOTES: form.encode()}))
        with pytest.raises(NoteError):
            noted(sources, Pointed(file=whole.NOTES, first=1, last=len(lines)), [whole.NOTES])


NOTES = """\
# The stand

Some words on the plate. Drill the hole to **3.4 mm** (see `params.py`), by hand
at low speed, and do not
press the sleeve in until the plate is clean. The rest
is on the left.

1. Ream the bore to 4.1 mm
   with the plate in a vice (std \u00a74).
2. Press the block on for 30 s with 2 N*m.

| Step | What |
|---|---|
| 1 | press the block on, its long side to the front |

```
connect the battery to the board
```
"""


def _quote(first: int, last: int, text: str = NOTES, name: str = whole.NOTES) -> str:
    sources = Sources(rig.work({name: text.encode()}))
    return noted(sources, Pointed(file=name, first=first, last=last), [name]).text


def test_a_quote_is_whole_sentences_without_the_marks_of_a_layout() -> None:
    whole_one = (
        "Drill the hole to 3.4 mm, by hand at low speed, and do not press the sleeve in until the "
        "plate is clean."
    )
    # Whichever line of the sentence is pointed at, no half of it can turn into its opposite.
    assert _quote(4, 4) == whole_one
    assert _quote(5, 5).startswith(whole_one)
    assert _quote(8, 8) == "Ream the bore to 4.1 mm with the plate in a vice."
    assert _quote(10, 10) == "Press the block on for 30 s with 2 N\u00b7m."
    assert _quote(14, 14) == "press the block on, its long side to the front"


@pytest.mark.parametrize(
    ("given", "why"),
    [
        ({"file": "modules/mechanical/other.md"}, "no document that this prompt shows"),
        ({"first": 90, "last": 91}, "has no lines 90 to 91"),
        ({"first": 5, "last": 4}, "has no lines 5 to 4"),
        ({"first": 1, "last": 15}, "takes 12 lines at the most"),
        ({"first": 17, "last": 17}, "they are code"),
        ({"first": 14, "last": 18}, "they are code"),
        ({"first": 1, "last": 2}, "may not be quoted"),
    ],
)
def test_lines_that_are_not_there_or_are_no_text_are_refused(
    given: dict[str, Any], why: str
) -> None:
    sources = Sources(rig.work({whole.NOTES: NOTES.encode()}))
    one = Pointed(**{"file": whole.NOTES, "first": 4, "last": 4, **given})
    with pytest.raises(NoteError, match=why):
        noted(sources, one, [whole.NOTES])


@pytest.mark.parametrize(
    "bracket",
    [
        "(not the left one, see params.py)",
        "(3.1 mm, see params.py)",
        "(only until the last review)",
        "(never with the battery in)",
    ],
)
def test_a_bracket_that_may_turn_the_sentence_round_is_not_dropped_in_silence(bracket: str) -> None:
    with pytest.raises(NoteError, match="may not be quoted"):
        _quote(1, 1, f"Drill the hole on the right by hand {bracket} at low speed.\n")


def test_a_line_that_begins_a_list_is_quoted_with_the_list_or_not_at_all() -> None:
    text = "Drill the plate by hand, in this order:\n\n- the hole on the left;\n- the bore.\n"
    with pytest.raises(NoteError, match="before the list"):
        _quote(1, 1, text)
    whole_one = "Drill the plate by hand, in this order: the hole on the left; the bore."
    assert _quote(1, 4, text) == whole_one


def test_of_a_program_only_its_remarks_are_words() -> None:
    code = "# Ream the bore to 4.1 mm in the plate.\nW = 6.0\nsay('the plate is on the left')\n"
    assert _quote(1, 1, code, "modules/mechanical/a.py").startswith("Ream the bore")
    with pytest.raises(NoteError):
        _quote(3, 3, code, "modules/mechanical/a.py")


# -- in a guide ----------------------------------------------------------------------------------

SAID = "Press the block on for 30 s, with the plate on the bench."


def _with_notes(tmp_path: Path, *notes: dict[str, Any], text: str, **more: Any) -> Any:  # noqa: ANN401
    good = _good()
    first, second = whole.assembly()["steps"]
    second = {**second, "notes": list(notes), **more}
    answer = Say(answer={"steps": [first, second]})
    said: dict[str, bytes | None] = {whole.NOTES: text.encode()}
    return _attempt(
        tmp_path, good["places"], *[answer] * (3 if more else 1), good["texts"], changed=said
    )


def _at(line: int, last: int | None = None, file: str = whole.NOTES) -> dict[str, Any]:
    return {"file": file, "first": line, "last": last or line}


def test_a_quote_stands_at_its_step_with_the_file_it_is_from(tmp_path: Path) -> None:
    guide = _with_notes(tmp_path, _at(2), text=f"# Stand\n{SAID}\n")[0].guide
    (quote,) = guide.assembly[1].quotes
    assert (quote.text, quote.source.file) == (SAID, whole.NOTES)
    assert guide.assembly[0].quotes == ()
    # It is no line of the program's: nothing else of the step changes.
    assert not any(SAID in line for line in (*guide.assembly[1].text, *guide.assembly[1].remarks))


def test_a_quote_that_may_not_stand_costs_no_step_and_is_in_the_record(tmp_path: Path) -> None:
    text = f"Connect the battery to the board now.\n\n{SAID}\n"
    made, session, writer, _ = _with_notes(tmp_path, _at(1), _at(3), _at(9), text=text)
    assert [one.text for one in made.guide.assembly[1].quotes] == [SAID]
    assert len(session.prompts) == 3
    left = " ".join(writer.made[1].left_out)
    assert "it tells to give power" in left
    assert "no lines 9 to 9" in left


def test_a_quote_never_clears_a_stop(tmp_path: Path) -> None:
    """The step's one action does not hold, and its note says all is well: it stops all the same."""
    text = f"The bracket is as it should be, and the block is on the plate.\n\n{SAID}\n"
    wrong = [whole.action("push_through", "block", "plate")]
    guide = _with_notes(tmp_path, _at(1), text=text, actions=wrong)[0].guide
    assert guide.assembly[1].quotes
    assert guide.assembly[1].stops
    assert guide.tests[0].steps[-1].stops


def test_a_guide_has_eight_quotes_at_the_most(tmp_path: Path) -> None:
    text = "\n\n".join(f"The hole number {n} is on the left of the plate." for n in range(12))
    good = _good()
    first, second = whole.assembly()["steps"]
    lines = [_at(2 * n + 1) for n in range(12)]
    # A step takes three: with four, the answer is not in its form.
    steps = [{**first, "notes": lines[:3]}, {**second, "notes": lines[3:6]}]
    steps += [whole.step(actions=[]) | {"notes": lines[n : n + 3]} for n in (6, 9)]
    made, _, writer, _ = _attempt(
        tmp_path, good["places"], Say(answer={"steps": steps}), good["texts"],
        changed={whole.NOTES: text.encode()},
    )  # fmt: skip
    assert [len(one.quotes) for one in made.guide.assembly] == [3, 3, 2, 0]
    assert sum("8 quotes" in one for one in writer.made[1].left_out) == 4


def _quoting(guide: Guide, text: str, times: int = 1) -> Guide:
    note = DesignNote(source=FromRun(kind="run", file=whole.NOTES), text=text)
    steps = tuple(one.model_copy(update={"quotes": (note,) * times}) for one in guide.assembly)
    return guide.model_copy(update={"assembly": steps})


def test_the_checker_asks_the_same_of_a_guide_that_was_changed(tmp_path: Path) -> None:
    good = _good()
    made = _attempt(tmp_path, *good.values())[0]
    files = {name: data for name, data in made.files.items() if name != "guide.json"}

    def why(guide: Guide) -> str:
        return " ".join(check(guide, files, "0" * 64).reasons)

    assert "quote" not in why(_quoting(made.guide, SAID))
    assert "a quote that may not stand" in why(_quoting(made.guide, "Connect the battery now."))
    more = [
        one.model_copy(update={"id": f"more_{n}", "arrivals": ()})
        for n, one in enumerate(made.guide.assembly)
    ]
    many = made.guide.model_copy(update={"assembly": (*made.guide.assembly, *more)})
    assert "8 quotes" in why(_quoting(many, SAID, 3))
    assert len(SAID) < LONGEST
