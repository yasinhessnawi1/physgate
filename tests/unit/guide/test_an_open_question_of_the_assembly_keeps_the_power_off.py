"""Where one step of the assembly stops, no page tells its reader to give the robot any power."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import whole_run_rig as whole
from scripted_session import SETTINGS, Clock, Say, ScriptedSession
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import (
    NONE,
    _attempt,
    _good,
)
from test_no_page_promises_power_that_another_page_stops import _live, _written
from test_what_a_fit_check_found_stands_at_the_step_it_concerns import _clash, _report
from test_what_a_fit_check_found_stands_at_the_step_it_concerns import _written as _report_in
from ui_guide_rig import new_guide_data

from physgate.build.guide import check, power
from physgate.build.guide.schema import FoundAfter, FromFitCheck, Guide, Unplaced
from physgate.build.guide.source import EARLY_IN_STEP
from physgate.build.guide.stops import FOUND_SAYS, tells_of_power
from physgate.build.guide.warnings import connects, gives_power, warned
from physgate.build.guide.writer.attempt import attempt
from physgate.build.guide.writer.call import Writer, limits, open_work
from physgate.build.guide.writer.fit_report import read_report

FOUND = FromFitCheck(kind="found_after_the_run_by_a_fit_check")
QUESTION = "Stop here. Ask someone who knows the design what the pin holds, before you go on: why."


@pytest.fixture(name="guide")
def _guide(tmp_path: Path) -> Guide:
    return power.with_wiring(
        whole.battery_known(whole.settled(_attempt(tmp_path, *_good().values())[0].guide))
    )


def _first(guide: Guide, **changed: Any) -> Guide:  # noqa: ANN401
    step = guide.assembly[0].model_copy(update=changed)
    return guide.model_copy(update={"assembly": (step, *guide.assembly[1:])})


def _asking(guide: Guide) -> Guide:
    return _first(guide, stops=True, link=None, text=(QUESTION, *guide.assembly[0].text))


def test_a_step_that_stops_also_stops_the_cable_and_every_step_with_power(guide: Guide) -> None:
    assert not any(one.stops for one in guide.assembly)
    held = _written(_asking(guide), told=True)
    for one in (*held.program, *held.tests):
        assert one.steps[-1].stops
        assert one.steps[-1].title.startswith("Stop here")
        assert "Step 1 of Assemble stops with a question." in whole.why_it_stops(one)
    words = " ".join(step.text for one in (*held.program, *held.tests) for step in one.steps)
    for never in ("Connect the board to the computer", "Send it", "push the plug", "Upload"):
        assert never not in words
    assert not connects(held)
    assert held.wiring_checks is not None
    assert "does not have the steps that must come" in held.wiring_checks.steps[-2].text
    assert _live(held)
    assert all((one.text or "").startswith("Do not make this joint.") for one in _live(held))


def test_each_page_that_gives_power_asks_for_itself_if_a_step_stops() -> None:
    """On a guide that no writer made, so that no later check can hide a page that forgot."""
    data = new_guide_data()
    data["assembly"][0].update(stops=True, link=None, text=[QUESTION])
    guide = _written(Guide.model_validate_json(json.dumps(data)), told=True)
    ends = {one.id: one.steps[-1].stops for one in (*guide.program, *guide.tests)}
    assert ends == {"program_1": True, "test_1": True}


def test_the_guide_does_not_say_that_the_design_leaves_out_what_it_does_not(guide: Guide) -> None:
    held = _written(_asking(guide), told=True)
    for one in (*held.program, *held.tests):
        assert "leaves out" not in whole.why_it_stops(one)
        assert "The design does not say" not in whole.why_it_stops(one)


def test_the_checker_refuses_power_beside_an_open_question(guide: Guide) -> None:
    whole_ = _written(guide, told=True)
    asking = _asking(whole_)
    found = check._stops(asking)
    assert [one for one in found if "the list program_1" in one]
    assert [one for one in found if "the list test_1" in one]
    assert check._stops(_written(_asking(guide), told=True)) == []
    assert check._stops(whole_) == []


def _left_out(guide: Guide) -> Guide:
    pin = guide.parts[0].id
    lost = Unplaced(source=guide.parts[0].source, part=pin, count=None, why="No record.",
                    step=guide.assembly[0].id)  # fmt: skip
    return guide.model_copy(update={"unplaced": (*guide.unplaced, lost)})


def _hit(guide: Guide, what: Any, step: str | None) -> Guide:  # noqa: ANN401
    text = " ".join(("So.", *FOUND_SAYS.get(what, ())))
    one = FoundAfter(what=what, title="A pin cuts into a plate", text=text, source=FOUND, step=step)
    return guide.model_copy(update={"found_after": (one,)})


@pytest.mark.parametrize("why", ["left out", "clash", "held_by_nothing", "asks", "asks beside"])
def test_the_checker_holds_that_a_step_with_an_open_question_stops(guide: Guide, why: str) -> None:
    first = guide.assembly[0]
    open_ = {
        "left out": _left_out(guide),
        "asks": _first(guide, text=(QUESTION,)),
        "asks beside": _first(guide, remarks=(QUESTION,)),
    }.get(why) or _hit(guide, why, first.id)
    found = check._stops(open_)
    assert any(f"the step {first.id} does not stop" in one for one in found), found


@pytest.mark.parametrize("what", ["gears", "long", "misfit", "not_decided", "not_placed"])
def test_what_a_check_found_that_is_no_clash_stops_nobody(guide: Guide, what: str) -> None:
    assert check._stops(_hit(guide, what, guide.assembly[0].id)) == []


def test_a_clash_no_step_is_known_for_keeps_the_power_off_too(guide: Guide) -> None:
    found = check._stops(_hit(_written(guide, told=True), "clash", None))
    assert any("the list program_1" in one for one in found)
    held = _written(_hit(guide, "clash", None), told=True)
    assert held.program[0].steps[-1].stops
    assert "the page Overview says which" in whole.why_it_stops(held.program[0])


def test_a_part_without_a_place_that_no_step_tells_of_is_refused(guide: Guide) -> None:
    (lost,) = [_left_out(guide).unplaced[-1].model_copy(update={"step": None})]
    found = check._stops(guide.model_copy(update={"unplaced": (lost,)}))
    assert any(f"{lost.part} has no recorded place, and no step says so" in one for one in found)


def test_a_clash_of_the_fit_check_reaches_the_step_and_the_power(tmp_path: Path) -> None:
    """The report is read before the pages of the power are written, and not after them."""
    fit = read_report(_report_in(tmp_path, _report(_clash("plate", "pin", (0.0, 0.0, 0.0)))))
    folder = tmp_path / "work" / "lamp-guide"
    folder.parent.mkdir()
    open_work(folder)
    clock = Clock()
    session = ScriptedSession(clock, *_good().values())
    writer = Writer(folder, session, SETTINGS, limits(100_000), 7, NONE, clock)
    log = whole.log_of(tmp_path / "made", finished=True)
    guide = attempt(whole.work(None), log, writer, lambda _: None, fit).guide
    (found,) = guide.found_after
    assert found.what == "clash"
    assert "before you go on" in found.text
    stops = [one for one in guide.assembly if one.id == found.step] or list(guide.assembly[:0])
    assert all(one.stops and one.link is None for one in stops)
    assert any(gives_power(one) for one in guide.parts)
    assert guide.program[0].steps[-1].stops
    assert guide.tests[0].steps[-1].stops


def test_a_stop_has_no_way_on_beside_it(guide: Guide) -> None:
    linked = _first(guide, stops=True, link="wire", text=(QUESTION,))
    assert any("has a way on beside it" in one for one in check._stops(warned(linked)))


def _without_steps(guide: Guide) -> Guide:
    """``guide`` with its assembly left out, as where no order of the steps passed the rules."""
    return guide.model_copy(
        update={"assembly": (), "instances": (), "fits": (), "cables": (), "front": None}
    )


def test_a_guide_without_its_assembly_gives_no_cable_and_no_power(guide: Guide) -> None:
    held = _written(_without_steps(guide), told=True)
    assert held.program
    assert held.tests
    for one in (*held.program, *held.tests):
        assert one.steps[-1].title.startswith("Stop here")
        assert "This guide has no assembly steps" in whole.why_it_stops(one)
    words = " ".join(step.text for one in (*held.program, *held.tests) for step in one.steps)
    for never in ("Connect the board to the computer", "push the plug", "Upload"):
        assert never not in words
    assert check._stops(held) == []


def test_the_checker_refuses_power_in_a_guide_without_its_assembly(guide: Guide) -> None:
    found = check._stops(_without_steps(_written(guide, told=True)))
    assert any("the list program_2 leads to power" in one for one in found)
    assert any("the list test_1 leads to power" in one for one in found)


def test_an_answer_with_no_step_of_use_ends_in_a_guide_without_an_assembly(tmp_path: Path) -> None:
    refused = [whole.assembly(whole.step("nothing_like_it"))] * 3
    answers = [Say(answer=one) for one in (whole.places(), *refused, whole.texts())]
    guide = _attempt(tmp_path, *answers)[0].guide
    assert [one.section for one in guide.missing] == ["assembly"]
    assert guide.program[0].steps[-1].stops
    assert guide.tests[0].steps[-1].stops


POWER = (
    "Connect the battery and switch on.",
    "Do not wait, connect the battery.",
    "The battery is connected now, so switch the robot on.",
    "Connect the board to the computer with its USB cable.",
    "Put the cells into the holder.",
    "Plug the USB cable into the board.",
    "Press the button that is called Upload.",
    "Turn it on.",
    # A board has power from a cable, and nobody who looks for a fault thinks of that.
    "Try another cable.",
    "Use another charger, and wait.",
    "Try another USB cable, and then another socket of the computer.",
    "Try the cable, and then another port.",
    "Fit a new cable.",
    "Connect the board again.",
    "Look at each joint, and then connect the robot again.",
    "Take the cable out and connect it again.",
    "Reconnect the leads.",
)
NO_POWER = (
    "Stop here: connect no power.",
    "Do not connect the battery until someone who knows the design has answered that.",
    "Connect nothing to the power switch yet: those wires come later in this guide.",
    "Push the battery tray into the frame.",
    "Leave the battery out, and let no metal touch its ends.",
    "Turn each screw with the 2 mm hex key.",
    "Turn a nut onto each screw with your fingers.",
    "The computer's cable gives the board power.",
    "Join “battery” on the left to “USB” on the right.",
    "Do not try another cable yet.",
    "Disconnect the board, and leave it so.",
    "Connect nothing to the board yet.",
    "Lay another shim ring round each hole.",
    "Put another washer over the end of each screw.",
    "Solder only while nothing has power, and never on a battery itself.",
)


@pytest.mark.parametrize("line", POWER)
def test_words_that_give_power_are_known(line: str) -> None:
    assert tells_of_power(line)


@pytest.mark.parametrize("line", NO_POWER)
def test_words_that_keep_the_power_off_are_no_such_words(line: str) -> None:
    assert not tells_of_power(line)


def test_the_page_of_the_wiring_says_first_when_nobody_solders(guide: Guide) -> None:
    said = "Solder only while nothing has power, and never on a battery itself."
    assert guide.wiring
    tube = "Put a piece of heat-shrink tube on each wire before you solder it: afterwards"
    assert (guide.wiring_warning or "").startswith(f"{said} {tube}")
    assert check._stops(guide) == []
    for wrong in (None, "Take care.", f"Take care. {said}"):
        found = check._stops(guide.model_copy(update={"wiring_warning": wrong}))
        assert any("before its first joint" in one for one in found)
    more = guide.model_copy(update={"wiring_warning": f"{said} Connect the battery now."})
    assert any("wiring_warning tells its reader to give power" in one for one in check._stops(more))
    # A design whose list leaves a part of the power out has joints too, and one with none has not.
    out = guide.model_copy(update={"wiring": (), "wiring_warning": None, "joints": None})
    left = out.model_copy(update={"unwired": (guide.parts[0].id,)})
    assert (power.with_wiring(left).wiring_warning or "").startswith(said)
    plugged = left.model_copy(update={"joints": "plugged"})
    assert power.with_wiring(plugged).wiring_warning == said, "no tube where nothing is soldered"
    assert power.with_wiring(out).wiring_warning is None
    assert not any("before its first joint" in one for one in check._stops(out))
    assert any("before its first joint" in one for one in check._stops(left))


@pytest.mark.parametrize("wrong", [("{join}",), ("{join}", "{said}"), ("{join} {said}",)])
def test_a_step_that_joins_wires_says_first_when_nobody_solders(
    guide: Guide, wrong: tuple[str, ...]
) -> None:
    """The steps come before the page of the wiring, so such a step has the first joints of all."""
    said = "Solder only while nothing has power, and never on a battery itself."
    join = "Join these wires as pictures 2 and 3 of the wiring show."
    first = guide.assembly[0]

    def found(*text: str) -> list[str]:
        # That a person looks at the parts before it is held by a rule of its own.
        before = (*first.before, EARLY_IN_STEP)
        step = first.model_copy(update={"text": text, "before": before})
        changed = guide.model_copy(update={"assembly": (step, *guide.assembly[1:])})
        return [one for one in check._stops(changed) if "joins wires" in one]

    assert found("Lay it on the table.") == []
    assert found(f"{said} {join}") == []
    assert found(said, join) == []
    assert len(found(*(one.format(join=join, said=said) for one in wrong))) == 1


@pytest.mark.parametrize("where", ["tests", "program"])
def test_a_line_that_gives_power_and_shows_nothing_is_refused(guide: Guide, where: str) -> None:
    held = _written(_asking(guide), told=True)
    (one,) = getattr(held, where)
    first = one.steps[0].model_copy(update={"text": POWER[0], "shows": (), "stops": False})
    edited = one.model_copy(update={"steps": (first, *one.steps[1:])})
    found = check._stops(held.model_copy(update={where: (edited,)}))
    assert any("tells its reader to give power" in line for line in found), found


def test_a_line_of_the_assembly_that_gives_power_beside_a_question_is_refused(guide: Guide) -> None:
    held = _written(_asking(guide), told=True)
    edited = _first(held, text=(POWER[0], *held.assembly[0].text))
    assert any("step_1, text tells its reader to give power" in one
               for one in check._stops(edited))  # fmt: skip


def test_a_check_of_the_wiring_never_gives_power(guide: Guide) -> None:
    held = _written(guide, told=True)
    assert check._stops(held) == []
    checks = held.wiring_checks
    assert checks is not None
    first = checks.steps[0].model_copy(update={"text": POWER[0]})
    edited = checks.model_copy(update={"steps": (first, *checks.steps[1:])})
    found = check._stops(held.model_copy(update={"wiring_checks": edited}))
    assert any("tells its reader to give power" in one for one in found)


def test_a_question_is_known_in_whatever_letters_it_is_written(guide: Guide) -> None:
    low = _first(guide, text=(QUESTION.lower(),))
    assert any("does not stop" in one for one in check._stops(low))
