"""What a reader who builds stumbled on in two whole guides, each held where it is written."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import whole_run_rig as whole
from guide_writer_rig import only
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _good, _judged, _part
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import _guide
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import power
from physgate.build.guide.schema import AssemblyStep, Guide, WiringStep
from physgate.build.guide.stops import questions
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import Told
from physgate.build.guide.writer.attempt import PROGRAM
from physgate.build.guide.writer.joints import Held
from physgate.build.guide.writer.sections import Building

# -- the steps -----------------------------------------------------------------------------------


def test_the_shaft_is_looked_at_before_anything_goes_onto_it() -> None:
    steps, _, _ = _judged(_good())
    text = next(one.text for one in steps if any("set screw" in line for line in one.text))
    look = next(n for n, one in enumerate(text) if one.startswith("Look at the shaft"))
    push = next(n for n, one in enumerate(text) if one.startswith("Push the hub onto"))
    tighten = next(n for n, one in enumerate(text) if one.startswith("Turn the set screw"))
    assert look < push < tighten
    assert "has to face that side as it goes on" in text[look]
    # Once it is on, the shaft is in the dark: what is left to see is that the hole meets the flat.
    assert sum("Look at the shaft" in one for one in text) == 1
    assert any(one.startswith("See that the hole for the set screw faces") for one in text)


def test_a_part_that_others_are_held_against_is_put_down_itself() -> None:
    parts = {one: _part(one, "bought", "lever_switch") for one in ("support", "shim", "bar")}

    def lines(*did: Told) -> tuple[str, ...]:
        coming = {f"{one}_1": one for one in ("support", "shim")}
        return fixed.step_words(parts, coming, did, (), Held()).text

    under = Told(
        "", ("Hold the shim under the support.",), "", frozenset({"shim_1", "support_1"}), (),
        do="hold_under", to=frozenset({"support_1"}),
    )  # fmt: skip
    said = "Now put the support, with what you hold against it, in place, as the picture shows."
    assert lines(under) == ("Hold the shim under the support.", said)
    laid = Told("", ("Lay the support on the table.",), "", frozenset({"support_1"}), (),
                do="lay_down")  # fmt: skip
    assert said not in lines(laid, under)
    # What a shaft goes through is on the shaft, and is held against nothing.
    through = Told(
        "", ("Push the shim through the support.",), "", frozenset({"shim_1", "support_1"}), (),
        do="push_through", to=frozenset({"support_1"}),
    )  # fmt: skip
    assert said not in lines(through)


def test_a_step_says_that_its_parts_are_more_of_what_a_step_before_it_had() -> None:
    parts = tuple(
        _part(own, role, name=name)
        for own, role, name in (
            ("shim", "made", "Rail shim"), ("one", "bought", "Lever switch"),
            ("two", "bought", "Lever switch"), ("bolt", "fastener", "Screw M3"),
        )
    )  # fmt: skip
    placed = (("a", "shim"), ("b", "shim"), ("c", "shim"), ("d", "one"), ("e", "two"),
              ("f", "bolt"), ("g", "bolt"))  # fmt: skip
    building: Any = object.__new__(Building)
    building.draft = SimpleNamespace(guide=only(Guide, parts=parts))
    building.resolved = SimpleNamespace(
        instances=[SimpleNamespace(id=one, part=kind) for one, kind in placed]
    )
    steps = [only(AssemblyStep, title=title, remarks=()) for title in ("First", "Second")]
    brings = [["a", "d", "f"], ["b", "c", "e", "g"]]
    first, second = building._more_of(steps, steps, brings)
    assert first.remarks == ()
    assert second.remarks == (
        "The 2 rail shims and the lever switch of this step are not what you put in place in step "
        "1: they are more of the same kind.",
    )
    # Titles that tell the left one from the right one have said it already.
    apart = [one.model_copy(update={"title": f"{one.title}, left"}) for one in steps]
    assert all(one.remarks == () for one in building._more_of(steps, apart, brings))


# -- the pictures of the wiring ------------------------------------------------------------------


def _with_plug(guide: Guide) -> tuple[Guide, WiringStep, WiringStep]:
    part = next(one for one in guide.wiring if one.right == "The shared joints")
    part = part.model_copy(update={"left": "Distance sensor, Sharp (U4)"})
    plug = part.model_copy(
        update={"id": "wire_j2", "left": "Plug for the distance sensor, Sharp (J2)",
                "left_part": None}
    )  # fmt: skip
    return guide.model_copy(update={"wiring": (plug, part)}), plug, part


def test_a_part_and_the_plug_that_is_there_for_it_are_joined_once() -> None:
    guide, plug, part = _with_plug(_drafted().guide)
    assert "Make these joints once, not twice" in power.wiring_words(guide, plug)
    assert "part of picture 2" in power.wiring_words(guide, plug)
    said = power.wiring_words(guide, part)
    assert "Picture 1 shows the plug that is there for this part" in said
    assert "leave this picture out if the wires of the part end in that plug" in said
    # Another part on the same lines is no plug of it, and nor is one on other lines.
    other = plug.model_copy(update={"left": "Plug for the motor (J2)"})
    guide = guide.model_copy(update={"wiring": (other, part)})
    assert "once, not twice" not in power.wiring_words(guide, part)
    wires = tuple(one.model_copy(update={"end": "/ELSE"}) for one in plug.wires)
    guide = guide.model_copy(update={"wiring": (plug.model_copy(update={"wires": wires}), part)})
    assert "once, not twice" not in power.wiring_words(guide, part)


# -- the checks ----------------------------------------------------------------------------------


def _pictures(guide: Guide) -> list[int]:
    return [n for n, one in enumerate(guide.wiring, start=1) if one.stops]


@pytest.mark.parametrize("number", ["XT60-F", "XT60-M"])
def test_no_check_counts_on_a_joint_that_has_to_wait(tmp_path: Path, number: str) -> None:
    guide = _guide(tmp_path, number)
    waits = _pictures(guide)
    assert waits
    assert guide.wiring_checks is not None
    compare = guide.wiring_checks.steps[0]
    said = re.search(r"Leave out pictures? ([\d, and]+):", compare.text)
    assert said is not None, compare.text
    assert [int(one) for one in re.findall(r"\d+", said[1])] == waits
    assert (compare.right_when or "").startswith("Each wire that you have joined goes")


def test_a_check_with_a_tip_at_a_joint_that_waits_waits_too(tmp_path: Path) -> None:
    guide = _guide(tmp_path)
    at = next(n for n, one in enumerate(guide.wiring, start=1) if "(U1)" in one.left)
    board = guide.wiring[at - 1]
    assert board.stops
    pin = f"\u201c{board.wires[0].start}\u201d of the {board.left}"

    def check(place: str) -> str:
        nets = tuple(one.model_copy(update={"at": place}) for one in guide.power_nets)
        held = power.checks(guide.model_copy(update={"power_nets": nets}))
        assert held is not None
        return next(one.text for one in held.steps if one.title.startswith("Listen for a short b"))

    assert check(pin).startswith(f"Do this check once the joints of picture {at} are made. ")
    assert check("\u201c5V\u201d of the arduino (U7)").startswith("Hold one tip on")


def test_what_waited_for_that_person_is_seen_to_before_the_power(tmp_path: Path) -> None:
    guide = power.with_wiring(whole.settled(_guide(tmp_path)))
    # Nothing but its words says what the lamp's board is, and its capacitor.
    says = "The design does not show whether something here gives the robot its power."
    wait = [n for n, one in enumerate(guide.wiring, start=1) if says in (one.text or "")]
    assert len(wait) > 1
    said = f"pictures {', '.join(map(str, wait[:-1]))} and {wait[-1]}"
    assert guide.wiring_checks is not None
    off = next(one for one in guide.wiring_checks.steps if one.title == power.OFF_TITLE)
    assert f"The joints of {said} wait for the person" in off.text
    assert "do all of these checks again" in off.text
    first = power.tests(guide)
    assert first is not None
    titles = [one.title for one in first.steps]
    assert "See that nothing is left to join but the power" in titles
    seen = titles.index("See that nothing is left to join but the power")
    assert f"{said} had to wait" in first.steps[seen].text
    assert seen < titles.index("Connect the battery, last of all")


def test_each_page_says_who_answers_and_who_looks(tmp_path: Path) -> None:
    guide = _guide(tmp_path, "XT60-F")
    assert questions(guide)
    page = power.program(guide, PROGRAM, own_way=False)[-1]
    tests = power.tests(guide)
    assert tests is not None
    for held in (page, tests):
        ask, look = held.steps[-2:]
        assert ask.stops
        assert look.stops
        assert "someone who knows the design answers" in ask.text
        assert "a person who knows electronics looks at the robot itself" in ask.text
        first = ask.text.index("someone who knows the design answers")
        assert first < ask.text.index("a person who knows electronics looks at the robot itself")
        assert "the stop after this one" in ask.text
        assert "until someone who knows the design has answered" not in ask.text
