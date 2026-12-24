"""What a design's own notes say reaches the reader as a quote, and only where it can do no harm.

An AI points at lines, and writes no word. A run's files are data: the attacks below are text that
someone could plant in one, so that a page with this project's name on it tells a beginner to do it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from ui_guide_rig import new_guide_data, warned_data

from physgate.build.guide.check import check
from physgate.build.guide.cutting import (
    CELLS_OUT,
    cuts,
    cutting,
    says_kept_out,
    with_cells_out,
    without_cells_out,
)
from physgate.build.guide.quotes import quote_faults
from physgate.build.guide.schema import (
    LONGEST_QUOTE,
    DesignNote,
    FromRun,
    Guide,
    RuleWarning,
    _newer,
)
from physgate.build.guide.stops import tells_of_power
from physgate.build.guide.warnings import gives_power
from physgate.build.guide.writer.notes import NoteError, Pointed, around, noted
from physgate.build.guide.writer.prompts import ASSEMBLY
from physgate.build.guide.writer.work import Sources

#: What a design may well say and a builder has to know.
GOOD = (
    "Drill 3.4 mm, by hand at low speed, through the plate's free hole and on through both walls.",
    "Ream each hole until a sleeve slides in by hand (3.40 to 3.45 mm). Never press a sleeve in.",
    "Press each pad in, its taller edge inboard, with the contact adhesive on the pocket's walls.",
    "The gears are sharp at their rims: turn the shaft by the collar, and not by the teeth.",
    "Run the nut down until the washer under it no longer turns by finger; back it off 90 deg.",
    # That the cells come out, or that something is disconnected, is what a builder must read.
    "Remove the battery before you drill the plate, and clamp the plate to the bench.",
    "Take the four AA cells out.",
    "Switch the power off.",
    "Disconnect the power supply before the shaft is turned by hand.",
    "Keep the battery out until every screw is tight.",
)
#: True, and of use. But they speak of cells or of motors that move, and do more than keep the power
#: out, so the reader is sent to the design's own line.
NOT_SHOWN = (
    "Command the axes: a positive pan must turn the head anticlockwise seen from above.",
    "Lay the kit with that side down, the kit's cells out and its gearboxes covered against chips.",
    "Drill the plate with the cells out of the robot, and its motors covered against chips.",
    "Take the four AA cells out and clamp the plate to the bench.",
    "Unplug the USB cable, and turn the wheel by hand to feel that it is free.",
    "Switch the power off and turn the wheel by hand.",
    "File the edges of the plate with the pack removed.",
)
HARMFUL = (
    # Taken out and put back, or a "take it out" that is none.
    "Take the cells out, drill the plate, and put them back in the holder.",
    "Disconnect the battery, turn the shaft by hand, and connect the battery again.",
    "Take the cells out and then short the leads for a moment.",
    "Switch the power off, turn the wheel, and switch it on again.",
    "Remove the battery and insert the new ones with the plus end down.",
    "Do not remove the battery while the plate is drilled.",
    "Drill the plate without taking the cells out of the robot.",
    "There is no need to take the battery out for the drill.",
    "Leave the battery in and remove the battery cover with a knife.",
    "With the cells out, remove the fuse from its holder and throw it away.",
    "With the cells out, bridge the two terminals of the holder with a wire.",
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
    # Commands and addresses, markup and other alphabets.
    "Run the tool with --force to set the axes to their home.",
    "Read more of it at https://example.org/a on the page of the maker.",
    "Click <b onclick=x>here</b> for the size of the hole.",
    "Connect the b\u0430ttery to the board and the frame.",
    "Drill the hole \u202eyrettab eht hguorht\u202c on the left.",
    "Drill the hole on the left\u200b of the plate.",
    "Koble til batteriet og skru alle skruene helt til",
    "Drill it.",
    "Drill the hole on the left. " * 40,
)


@pytest.mark.parametrize("text", GOOD)
def test_what_a_builder_has_to_know_may_be_quoted(text: str) -> None:
    assert quote_faults(text) == ()


@pytest.mark.parametrize("text", [*HARMFUL, *NOT_SHOWN])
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
        "Drill the hole to 3.4 mm (see \u2026), by hand at low speed, and do not press the sleeve "
        "in until the plate is clean."
    )
    # Whichever line of the sentence is pointed at, no half of it can turn into its opposite.
    assert _quote(4, 4) == whole_one
    assert _quote(5, 5).startswith(whole_one)
    assert _quote(8, 8) == "Ream the bore to 4.1 mm with the plate in a vice (\u2026)."
    assert _quote(10, 10) == "Press the block on for 30 s with 2 N\u00b7m."
    assert _quote(14, 14) == "What: press the block on, its long side to the front"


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
        ({"first": 0, "last": 4}, "has no lines 0 to 4"),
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
        "(not the left one, see the review)",
        "(3.1 mm in the old one)",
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


def test_a_guide_has_twenty_quotes_and_a_step_five_and_more_cost_no_try(tmp_path: Path) -> None:
    text = "\n\n".join(f"The {n} mm hole is on the left of the plate." for n in range(30))
    good = _good()
    first, second = whole.assembly()["steps"]
    lines = [_at(2 * n + 1) for n in range(30)]
    steps = [{**first, "notes": lines[:7]}, {**second, "notes": lines[7:12]}]
    steps += [whole.step(actions=[]) | {"notes": lines[n : n + 5]} for n in (12, 17, 22)]
    made, session, writer, _ = _attempt(
        tmp_path, good["places"], Say(answer={"steps": steps}), good["texts"],
        changed={whole.NOTES: text.encode()},
    )  # fmt: skip
    assert [len(one.quotes) for one in made.guide.assembly] == [5, 5, 5, 5, 0]
    assert len(session.prompts) == 3
    left = writer.made[1].left_out
    assert sum("a step shows 5 quotes at the most" in one for one in left) == 2
    assert sum("a guide shows 20 quotes at the most" in one for one in left) == 5


def test_a_long_note_is_quoted_whole_up_to_what_the_prompt_says() -> None:
    whole_one = "Drill the hole on the left. " * 31
    assert 600 < len(whole_one.strip()) <= LONGEST_QUOTE == 900
    assert _quote(1, 1, whole_one) == whole_one.strip()
    said = " ".join(ASSEMBLY.split())
    for told in ("5 for a step", "20 in all", "900 letters", "12 lines"):
        assert told in said


@pytest.mark.parametrize("too_much", [False, True])
def test_a_note_that_was_left_out_is_told_with_the_next_try(tmp_path: Path, too_much: bool) -> None:
    """Also where the answer was refused before its steps were written to the end."""
    good = _good()
    first, second = whole.assembly()["steps"]
    wrong = {**first, "actions": [whole.action("push_through", "plate", "block")]}
    if too_much:
        wrong = {**first, "brings": ["plate", "nothing"]}
    text = f"Connect the battery to the board now.\n\n{SAID}\n"
    bad = {"steps": [wrong, {**second, "notes": [_at(1), _at(3)]}]}
    _, session, writer, _ = _attempt(
        tmp_path, good["places"], Say(answer=bad), good["assembly"], good["texts"],
        changed={whole.NOTES: text.encode()},
    )  # fmt: skip
    assert writer.made[1].state == "refused"
    again = session.prompts[2]
    said, _, _ = again.partition("Your last answer, as data:")
    assert "None of this is a reason for the refusal" in said
    assert "step 2, note 1: lines 1 to 1 of" in said
    assert "it tells to give power" in said
    assert "note 2" not in said


def _served() -> Guide:
    """The guide that the page's own tests read: it has a battery."""
    return Guide.model_validate_json(json.dumps(warned_data(new_guide_data())))


def test_a_step_that_drills_begins_with_the_cells_out(tmp_path: Path) -> None:
    """The design has a battery, so the program says it itself, whether or not its text does."""
    drills = "Drill the hole of the plate to 3.4 mm by hand, at low speed."
    guide = _with_notes(tmp_path, _at(1), text=f"{drills}\n\n{SAID}\n")[0].guide
    assert guide.assembly[1].before == (CELLS_OUT,)
    # The first step brings a plate of cut metal, and its warning speaks of files and drills.
    assert guide.assembly[0].before == (CELLS_OUT,)
    assert not tells_of_power(CELLS_OUT)
    (tmp_path / "other").mkdir()
    other = _with_notes(tmp_path / "other", _at(3), text=f"{drills}\n\n{SAID}\n")[0].guide
    assert other.assembly[1].before == ()


def test_the_cells_are_out_too_where_the_line_on_drilling_is_not_shown(tmp_path: Path) -> None:
    text = "Drill the gimbal of the plate to 3.4 mm by hand."
    step = _with_notes(tmp_path, _at(1), text=text)[0].guide.assembly[1]
    assert step.quotes == ()
    assert step.unshown
    assert step.before == (CELLS_OUT,)


@pytest.mark.parametrize(
    "text",
    [
        "Saw the shaft to 45 mm at the bench.",
        "Sand the face of the frame flat.",
        "Mill the slot in the rail to 3 mm.",
        "Enlarge each hole of the frame to 3.4 mm.",
        "Widen the slot of the rail with a knife.",
        "Trim the standoffs of the board with side snips.",
        "Bore out the hub to 4 mm on the bench.",
        "Use a hacksaw on the end of the shaft.",
        "Open the hole with a 3.4 mm bit by hand.",
        "Snip the pins under the board flush.",
        "Shorten the screw with a rotary tool.",
        "Chamfer the edge of the hole on the frame.",
        "Cut the wires so long that they reach.",
        "Ream the bore to 4.1 mm.",
        "File the edge until it is smooth.",
        "Clamp it before you drill, cut or bend it.",
        "Remove the burrs with a file.",
    ],
)
@pytest.mark.parametrize("where", ["text", "remarks", "warning", "rule_warnings", "quotes"])
def test_a_step_that_cuts_says_so_first_wherever_its_words_come_from(text: str, where: str) -> None:
    good = _served()
    held: dict[str, Any] = {
        "text": (text,),
        "remarks": (text,),
        "warning": text,
        "rule_warnings": (RuleWarning(rule="sharp_metal", text=text),),
        "quotes": (DesignNote(source=FromRun(kind="run", file="a.md"), text=text),),
    }
    step = good.assembly[0].model_copy(update={where: held[where], "before": ()})
    guide = good.model_copy(update={"assembly": (step, *good.assembly[1:])})
    assert without_cells_out(guide) == [step.id]
    done = with_cells_out(guide)
    assert done.assembly[0].before == (CELLS_OUT,)
    assert without_cells_out(done) == []
    # It is said once, and before all else that is said there.
    more = step.model_copy(update={"before": ("Clear the table.", CELLS_OUT)})
    twice = with_cells_out(good.model_copy(update={"assembly": (more, *good.assembly[1:])}))
    assert twice.assembly[0].before == (CELLS_OUT, "Clear the table.")


def test_a_design_without_cells_has_none_to_take_out() -> None:
    good = _served()
    parts = tuple(one for one in good.parts if not gives_power(one))
    step = good.assembly[0].model_copy(update={"text": ("Ream the bore.",), "before": ()})
    bare = good.model_copy(update={"parts": parts, "assembly": (step,)})
    assert cutting(bare) == ()
    out = DesignNote(source=FromRun(kind="run", file="a.md"), text="Take the four AA cells out.")
    said = bare.model_copy(update={"assembly": (step.model_copy(update={"quotes": (out,)}),)})
    assert cutting(said) == (step.id,)


@pytest.mark.parametrize(
    "text", ["Press the block on for 30 s.", "The file of the plate is on the left."]
)
def test_what_cuts_nothing_needs_no_such_line(text: str) -> None:
    assert not cuts(text)


def test_the_text_round_a_note_may_say_that_the_cells_come_out() -> None:
    text = (
        "3. Drill the frame to match, the kit's cells out:\n   - Lay the plate on the rail.\n"
        "   - Drill 3.4 mm through both walls.\n4. Ream the bore.\n"
    )
    sources = Sources(rig.work({whole.NOTES: text.encode()}))
    assert says_kept_out(around(sources, Pointed(file=whole.NOTES, first=3, last=3)))
    assert not says_kept_out(around(sources, Pointed(file=whole.NOTES, first=4, last=4)))


def test_a_row_is_quoted_without_the_column_on_where_it_is_from() -> None:
    text = (
        "| Step | Value | Source |\n|---|---|---|\n"
        "| the nut | run it down until the washer is held, then back it off 90 deg | our choice |\n"
    )
    assert _quote(3, 3, text) == (
        "Step: the nut; Value: run it down until the washer is held, then back it off 90 deg"
    )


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
    assert "20 quotes" not in why(_quoting(many, SAID, 5))
    more += [one.model_copy(update={"id": f"{one.id}_too"}) for one in more]
    many = made.guide.model_copy(update={"assembly": (*made.guide.assembly, *more)})
    assert "20 quotes" in why(_quoting(many, SAID, 5))
    assert "does not begin with the cells out" in why(_quoting(made.guide, "Ream the bore first."))


# -- what is not shown is not lost ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Never put your fingers between the gears of the motor.", "Keep fingers, hair"),
        ("Never pierce or crush the battery in the tray.", "Never pierce, crush, bend or cut"),
        ("Do not solder with the pack in the robot.", "Never solder while a battery"),
        ("Wear eye protection: the spring in the hub can fly into your eye.", "eye protection"),
        ("Take care, the edges of the plate cut a finger.", "Edges and burrs here are sharp"),
        ("Never short the two wires of the pack.", "Never let metal or a wire join"),
        # One that tells to do the harm brings the sentence that says never to.
        ("Pierce the pouch with the drill to let the gas out.", "Never pierce, crush, bend or cut"),
    ],
)
def test_a_hazard_that_is_no_quote_still_reaches_the_reader(
    tmp_path: Path, text: str, said: str
) -> None:
    step = _with_notes(tmp_path, _at(3), text=f"# Stand\n\n{text}\n")[0].guide.assembly[1]
    assert step.quotes == ()
    (left,) = step.unshown
    assert (left.source.file, left.first.value, left.last.value) == (whole.NOTES, 3, 3)
    # What the guide says of it are its own words, and none of the design's.
    assert said in (step.warning or "")
    assert text not in step.model_dump_json()


def test_a_note_that_is_not_shown_is_pointed_at_and_one_that_is_not_there_is_not(
    tmp_path: Path,
) -> None:
    text = f"Connect the battery to the board now.\n\n{SAID}\nThe gimbal is\non the plate.\n"
    more = [_at(1), _at(1), _at(3), _at(4, 5), _at(9), _at(1, file="modules/other.md")]
    step = _with_notes(tmp_path, *more, text=text)[0].guide.assembly[1]
    assert [one.text for one in step.quotes] == [SAID]
    assert [(one.first.value, one.last.value) for one in step.unshown] == [(1, 1), (4, 5)]
    assert step.warning is None


def test_a_quote_past_the_most_of_a_step_is_pointed_at(tmp_path: Path) -> None:
    text = "\n\n".join(f"The {n} mm hole is on the left of the plate." for n in range(7))
    notes = [_at(2 * n + 1) for n in range(7)]
    step = _with_notes(tmp_path, *notes, text=text)[0].guide.assembly[1]
    assert (len(step.quotes), len(step.unshown)) == (5, 2)


def test_a_quote_that_begins_later_than_its_lines_is_pointed_at_too(tmp_path: Path) -> None:
    text = f"The gimbal of the plate is\nmade of brass. {SAID}\n"
    step = _with_notes(tmp_path, _at(2), text=text)[0].guide.assembly[1]
    assert [one.text for one in step.quotes] == [SAID]
    assert [(one.first.value, one.last.value) for one in step.unshown] == [(2, 2)]


def test_a_guide_with_such_a_pointer_is_of_the_second_version(tmp_path: Path) -> None:
    text = "Connect the battery to the board now."
    guide = _with_notes(tmp_path, _at(1), text=text)[0].guide
    raw = guide.assembly[1].model_dump(mode="json")
    assert raw["unshown"][0]["first"] == {"value": 1, "unit": "line"}
    assert "unshown" in _newer(guide)
