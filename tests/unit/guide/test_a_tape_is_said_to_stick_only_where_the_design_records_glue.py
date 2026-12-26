"""A step says how a tape stays where it is put, or asks: it never leaves that out.

A guide had its reader hold three pieces of PTFE tape under a plate, and never said how they stay
there. The design's record gives that tape an adhesive. Another tape of PTFE has none.
"""

from __future__ import annotations

import copy
from pathlib import Path

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _part

from physgate.build.guide.schema import AssemblyStep
from physgate.build.guide.stops import is_question
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import STUCK
from physgate.build.guide.writer.joints import Held, Joint
from physgate.build.guide.writer.sections import sticks_by_itself


@pytest.mark.parametrize(
    "said",
    [
        "PTFE film tape with silicone adhesive, 0.25 mm",
        "self-adhesive PTFE pad that slides on the base plate",
        "Double-sided foam tape",
        "Adhesive-backed strip",
        "Foam pads with an acrylic adhesive",
        "Adhesive tape 10 mm",
    ],
)
def test_a_record_that_gives_a_tape_glue_is_read(said: str) -> None:
    assert sticks_by_itself(said)


@pytest.mark.parametrize(
    "said",
    [
        "PTFE tape, as 8 x 8 mm pads",
        "Thread seal tape",
        "PTFE film, non-adhesive tape",
        "Tape without a silicone adhesive",
        "Foam tape, adhesive-free",
        "Not a self-adhesive tape",
        "PTFE sheet, bond it on with silicone adhesive",
    ],
)
def test_a_tape_is_not_taken_to_stick_by_its_name(said: str) -> None:
    assert not sticks_by_itself(said)


GLUED = "PTFE film tape with silicone adhesive, cut as 8 x 8 mm pads to 1.0 mm total"
PLAIN = "PTFE film tape, cut as 8 x 8 mm pads to 1.0 mm total"


def _step(tmp_path: Path, said: str, *, placed: bool = True) -> AssemblyStep:
    """The step of the lamp that brings a tape, where the design's record of it is ``said``."""
    places = copy.deepcopy(whole.places())
    (block,) = [one for one in places["bought"] if one["id"] == "block"]
    block["part"] = "5490"
    changed: dict[str, bytes | None] = {
        whole.SPOTS: b"what,x,y,z\nfoam block,5,5,2.5\n",
        "modules/mechanical/find/mechanical.pads.json": rig.record(
            "mechanical.pads", rig.offer("5490", said, maker="3M")
        ),
    }
    actions = [whole.action("set_on", "block", "plate")] if placed else []
    answer = whole.assembly(
        whole.step("plate", actions=[whole.action("lay_down", "plate")]),
        whole.step("block", actions=actions),
    )
    script = (Say(answer=places), Say(answer=answer), *list(_good().values())[2:])
    guide = _attempt(tmp_path, *script, changed=changed)[0].guide
    (step,) = [one for one in guide.assembly if any("block_1" in a.instances for a in one.arrivals)]
    return step


def test_a_tape_with_glue_of_its_own_is_stuck_on(tmp_path: Path) -> None:
    step = _step(tmp_path, GLUED)
    text = list(step.text)
    (put,) = [at for at, one in enumerate(text) if one.startswith("Set the PTFE tape")]
    assert text[put - 1] == (
        "By the design\u2019s record the PTFE tape has glue of its own. Peel off the "
        "backing first, if there is one."
    )
    assert text[put + 1] == "Press it on there with the sticky side for a moment, so that it stays."
    assert STUCK in (step.right_when or "")
    assert not any("stays in place" in one for one in text)


def test_a_tape_of_which_no_glue_is_recorded_stops_the_step_with_a_question(tmp_path: Path) -> None:
    step = _step(tmp_path, PLAIN)
    assert step.stops
    assert is_question(step.text[0])
    asked = [one for one in step.text if "how the PTFE tape stays in place" in one]
    assert len(asked) == 1
    assert "does not record whether it has glue of its own" in asked[0]
    assert not any("sticky side" in one or "backing" in one for one in step.text)
    assert STUCK not in (step.right_when or "")


def test_a_tape_with_glue_that_no_action_places_is_asked_about(tmp_path: Path) -> None:
    step = _step(tmp_path, GLUED, placed=False)
    assert step.stops
    assert any("what the PTFE tape sticks to" in one for one in step.text)
    assert STUCK not in (step.right_when or "")


def test_several_pieces_are_spoken_of_as_several() -> None:
    tape = _part("t", "bought", "foam_tape", name="PTFE tape")
    coming = {"t1": "t", "t2": "t"}
    said = fixed.step_words({"t": tape}, coming, (), [], Held(), tapes={"t": False})
    (asked,) = [one for one in said.text if "PTFE tape stay in place" in one]
    assert "whether they have glue of their own" in asked


def test_a_tape_that_is_glued_or_screwed_in_between_needs_no_glue_of_its_own() -> None:
    tape = _part("t", "bought", "foam_tape", name="PTFE tape")
    parts = {"t": tape}
    clamped = Held(joints=(Joint("s1", (), ("a1", "t1", "b1"), "metal"),))
    assert not fixed.step_words(parts, {"t1": "t"}, (), [], clamped, tapes={"t": False}).stops
    assert not fixed.step_words(parts, {"t1": "t"}, (), [], Held()).stops
    assert fixed.step_words(parts, {"t1": "t"}, (), [], Held(), tapes={"t": False}).stops
