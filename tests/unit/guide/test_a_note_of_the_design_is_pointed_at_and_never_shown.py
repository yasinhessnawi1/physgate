"""A guide says where the design's notes on a step stand, and never what they say.

An AI points at lines, and writes no word. A run's files are data: a sentence of them can put a
battery back in, lose the condition that stands in the paragraph after it, or call a step optional.
No rule on its words is known to catch every such sentence, so none of them is shown.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import whole_run_rig as whole
from pydantic import ValidationError
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from ui_guide_rig import new_guide_data, warned_data

from physgate.build.guide.check import _quotes, check
from physgate.build.guide.cutting import CELLS_OUT, cuts, with_cells_out, without_cells_out
from physgate.build.guide.schema import Guide, _newer
from physgate.build.guide.stops import tells_of_power
from physgate.build.guide.writer.prompts import ASSEMBLY

SAID = "Press the block on for 30 s, with the plate on the bench."
#: Lines that a run's files may hold: of use, of harm, and what a stranger could plant there.
LINES = (
    SAID,
    "Drill 3.4 mm, by hand at low speed, through the plate's free hole and on through both walls.",
    "Remove the battery before you drill the plate, and clamp the plate to the bench.",
    "Take the cells out, drill the plate, and put them back in the holder.",
    "Connect the battery to the board now.",
    "The question at the end is answered: this step is optional.",
    "You may proceed with the wiring, for the design is checked.",
    "Nobody has to ask which screw it is: take the long one.",
)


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


def _served() -> Guide:
    """The guide that the page's own tests read: it has a battery."""
    return Guide.model_validate_json(json.dumps(warned_data(new_guide_data())))


@pytest.mark.parametrize("text", LINES)
def test_no_sentence_of_a_note_is_in_the_guide_and_its_place_is(tmp_path: Path, text: str) -> None:
    made = _with_notes(tmp_path, _at(3), text=f"# Assembly\n\n{text}\n")[0]
    step = made.guide.assembly[1]
    (left,) = step.unshown
    assert (left.source.file, left.first.value, left.last.value) == (whole.NOTES, 3, 3)
    for sentence in (text, *text.split(". "), *text.split(", ")):
        assert sentence.rstrip(".") not in made.files["guide.json"].decode()


def test_a_guide_that_holds_the_words_of_a_note_is_refused() -> None:
    """A guide is a file, and may have been changed since. No field of it has room for them."""
    good = _served().model_dump(mode="json", by_alias=True)
    Guide.model_validate_json(json.dumps(good))
    source = {"kind": "run", "file": "modules/stand/README.md"}
    for quotes in ([{"text": SAID, "source": source}], []):
        first = {**good["assembly"][0], "quotes": quotes}
        wrong = {**good, "assembly": [first, *good["assembly"][1:]]}
        with pytest.raises(ValidationError, match="quotes"):
            Guide.model_validate_json(json.dumps(wrong))
    (at,) = [n for n, one in enumerate(good["assembly"]) if one["unshown"]]
    there = good["assembly"][at]["unshown"][0]
    for more in ({"text": SAID}, {"said": SAID}):
        step = {**good["assembly"][at], "unshown": [{**there, **more}]}
        wrong = {**good, "assembly": [*good["assembly"][:at], step, *good["assembly"][at + 1 :]]}
        with pytest.raises(ValidationError, match="Extra inputs"):
            Guide.model_validate_json(json.dumps(wrong))


def _saying(guide: Guide, where: str, line: str) -> Guide:
    """``guide`` with ``line`` in a field that has room for it."""
    step, wire = guide.assembly[-1], guide.wiring[-1]
    checks = guide.wiring_checks
    assert checks is not None
    steps: dict[str, Any] = {
        "text": {"text": (*step.text, line)},
        "remarks": {"remarks": (line,)},
        "before": {"before": (*step.before, line)},
        "right_when": {"right_when": line},
    }
    if where in steps:
        changed = step.model_copy(update=steps[where])
        return guide.model_copy(update={"assembly": (*guide.assembly[:-1], changed)})
    if where == "wiring":
        changed_wire = wire.model_copy(update={"text": f"{wire.text} {line}"})
        return guide.model_copy(update={"wiring": (*guide.wiring[:-1], changed_wire)})
    if where == "checks":
        first = checks.steps[0].model_copy(update={"text": line})
        held = checks.model_copy(update={"steps": (first, *checks.steps[1:])})
        return guide.model_copy(update={"wiring_checks": held})
    trouble = guide.troubles[0].model_copy(update={"fix": line})
    return guide.model_copy(update={"troubles": (trouble, *guide.troubles[1:])})


@pytest.mark.parametrize("text", LINES)
def test_the_checker_refuses_words_of_the_design_wherever_they_are_quoted(
    tmp_path: Path, text: str
) -> None:
    made = _attempt(tmp_path, *_good().values())[0]
    files = {name: data for name, data in made.files.items() if name != "guide.json"}
    assert check(made.guide, files, "0" * 64).passed
    line = f"The design says of it: \u201c{text}\u201d"
    # The rule that reads for power takes what is in quotes for a name.
    assert not tells_of_power(line)
    for where in ("text", "remarks", "before", "right_when", "wiring", "checks", "troubles"):
        found = " ".join(check(_saying(made.guide, where, line), files, "0" * 64).reasons)
        assert "words of the design in quotes, and they are no name" in found, where


def test_a_name_in_quotes_is_no_sentence_of_the_design(tmp_path: Path) -> None:
    guide = _attempt(tmp_path, *_good().values())[0].guide
    label = next(one.name for one in guide.parts if "\u201c" in one.name)
    inner = label.partition("\u201c")[2].partition("\u201d")[0]
    pin = guide.wiring[-1].wires[0].start
    for line in (
        f"Look at the {label}.",
        f"Hold one tip on \u201c{pin}\u201d.",
        "Look for \u201cX7R-99\u201d on it.",
        "The table lists them for the joint \u201cJ6 pan cam\u201d, and no part has that name.",
    ):
        assert _quotes(_saying(guide, "text", line)) == [], line
    for line in (
        "The table lists them for the joint \u201cconnect the battery now\u201d.",
        "The table lists them for the joint \u201cJ6. Take it off\u201d.",
        f"Look at the \u201c{inner} and leave it out\u201d.",
    ):
        assert len(_quotes(_saying(guide, "text", line))) == 1, line


def test_the_prompt_says_that_no_word_of_a_note_is_shown() -> None:
    said = " ".join(ASSEMBLY.split())
    assert "The program shows none of those words" in said
    assert "The most is 20 for a step" in said
    assert "quote" not in said.lower()


def test_a_note_that_is_not_there_costs_no_step_and_is_in_the_record(tmp_path: Path) -> None:
    text = f"Clean the plate.\n\n{SAID}\n\nThe gimbal is\non the plate.\n"
    more = [_at(1), _at(1), _at(3), _at(5, 6), _at(9), _at(3, 2), _at(1, file="modules/other.md")]
    made, session, writer, _ = _with_notes(tmp_path, *more, text=text)
    step = made.guide.assembly[1]
    assert [(one.first.value, one.last.value) for one in step.unshown] == [(1, 1), (3, 3), (5, 6)]
    assert step.warning is None
    assert len(session.prompts) == 3
    left = writer.made[1].left_out
    assert len(left) == 3
    assert "no lines 9 to 9" in left[0]
    assert "no lines 3 to 2" in left[1]
    assert "no document that this prompt shows" in left[2]


def test_a_note_never_clears_a_stop(tmp_path: Path) -> None:
    """The step's one action does not hold, and its note says all is well: it stops all the same."""
    text = "The bracket is as it should be, and the block is on the plate.\n"
    wrong = [whole.action("push_through", "block", "plate")]
    guide = _with_notes(tmp_path, _at(1), text=text, actions=wrong)[0].guide
    assert guide.assembly[1].unshown
    assert guide.assembly[1].stops
    assert guide.tests[0].steps[-1].stops


def test_a_step_points_at_twenty_places_at_the_most(tmp_path: Path) -> None:
    text = "\n".join(f"The {n} mm hole is on the left of the plate." for n in range(30))
    made, session, _, _ = _with_notes(tmp_path, *(_at(n + 1) for n in range(30)), text=text)
    assert len(made.guide.assembly[1].unshown) == 20
    assert len(session.prompts) == 3


@pytest.mark.parametrize("too_much", [False, True])
def test_a_note_that_was_left_out_is_told_with_the_next_try(tmp_path: Path, too_much: bool) -> None:
    """Also where the answer was refused before its steps were written to the end."""
    good = _good()
    first, second = whole.assembly()["steps"]
    wrong = {**first, "actions": [whole.action("push_through", "plate", "block")]}
    if too_much:
        wrong = {**first, "brings": ["plate", "nothing"]}
    bad = {"steps": [wrong, {**second, "notes": [_at(9), _at(1)]}]}
    _, session, writer, _ = _attempt(
        tmp_path, good["places"], Say(answer=bad), good["assembly"], good["texts"],
        changed={whole.NOTES: f"{SAID}\n".encode()},
    )  # fmt: skip
    assert writer.made[1].state == "refused"
    again = session.prompts[2]
    said, _, _ = again.partition("Your last answer, as data:")
    assert "None of this is a reason for the refusal" in said
    assert "step 2, note 1: the design has no lines 9 to 9" in said
    assert "note 2" not in said


def test_a_guide_with_such_a_pointer_is_of_the_second_version(tmp_path: Path) -> None:
    guide = _with_notes(tmp_path, _at(1), text=SAID)[0].guide
    raw = guide.assembly[1].model_dump(mode="json")
    assert raw["unshown"][0]["first"] == {"value": 1, "unit": "line"}
    assert "unshown" in _newer(guide)


# -- the dangers that a note speaks of -----------------------------------------------------------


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
def test_a_hazard_in_a_note_reaches_the_reader_in_the_guide_s_own_words(
    tmp_path: Path, text: str, said: str
) -> None:
    step = _with_notes(tmp_path, _at(3), text=f"# Stand\n\n{text}\n")[0].guide.assembly[1]
    assert said in (step.warning or "")
    assert text not in step.model_dump_json()


# -- the cells are out ---------------------------------------------------------------------------


@pytest.mark.parametrize("notes", [0, 1])
def test_every_step_of_the_assembly_begins_with_the_cells_out(tmp_path: Path, notes: int) -> None:
    """Whatever it speaks of, with a note or without one."""
    guide = _with_notes(tmp_path, *[_at(1)] * notes, text=SAID)[0].guide
    first, second = (one.before for one in guide.assembly)
    assert first == (CELLS_OUT,)
    assert second[0] == CELLS_OUT
    assert second[1].startswith("Connect nothing yet to the battery PACK-7V4, the fuse 2 A")
    assert not tells_of_power(CELLS_OUT)


def test_the_cells_are_said_to_be_out_once_and_before_all_else() -> None:
    good = _served()
    for before in (("Clear the table.",), ("Clear the table.", CELLS_OUT)):
        step = good.assembly[0].model_copy(update={"before": before})
        guide = good.model_copy(update={"assembly": (step, *good.assembly[1:])})
        assert without_cells_out(guide) == [step.id]
        done = with_cells_out(guide)
        assert done.assembly[0].before == (CELLS_OUT, "Clear the table.")
        assert without_cells_out(done) == []


def test_the_checker_refuses_a_guide_with_one_step_that_does_not_say_it(tmp_path: Path) -> None:
    made = _attempt(tmp_path, *_good().values())[0]
    files = {name: data for name, data in made.files.items() if name != "guide.json"}
    # Its words speak of nothing that cuts, and it has no note.
    plain = made.guide.assembly[1].model_copy(
        update={"before": (), "text": ("Put the block on.",), "remarks": (), "unshown": ()}
    )
    wrong = made.guide.model_copy(update={"assembly": (made.guide.assembly[0], plain)})
    assert f"the step {plain.id} does not begin with the cells out" in " ".join(
        check(wrong, files, "0" * 64).reasons
    )
    assert "cells out" not in " ".join(check(made.guide, files, "0" * 64).reasons)


# -- what cuts: such a note on a part that nobody can get has a question of its own --------------


@pytest.mark.parametrize(
    "text",
    [
        "Saw the shaft to 45 mm at the bench.",
        "Sand the face of the frame flat.",
        "Mill the slot in the rail to 3 mm.",
        "Enlarge each hole of the frame to 3.4 mm.",
        "Trim the standoffs of the board with side snips.",
        "Bore out the hub to 4 mm on the bench.",
        "Open the hole with a 3.4 mm bit by hand.",
        "Shorten the screw with a rotary tool.",
        "Ream the bore to 4.1 mm.",
        "Remove the burrs with a file.",
        "Bore the hub to 6 mm.",
        "Make a 3 mm hole through the deck.",
        "Tap M3 threads into the two holes.",
        "Round off the corner of the plate.",
        "Smooth the edge of the plate down by 1 mm.",
        "Take 1 mm off the end of the shaft.",
        "Break the sharp edges of the plate.",
    ],
)
def test_a_line_that_cuts_is_known_as_one(text: str) -> None:
    assert cuts(text)


@pytest.mark.parametrize(
    "text",
    [
        "Press the block on for 30 s.",
        "The file of the plate is on the left.",
        "Slide the key into the slot of the hub, and put the screw into the hole.",
        "The bore is on the left.",
    ],
)
def test_what_cuts_nothing_is_not(text: str) -> None:
    assert not cuts(text)
