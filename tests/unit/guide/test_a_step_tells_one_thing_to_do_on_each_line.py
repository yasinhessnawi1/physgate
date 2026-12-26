"""A reader with parts in both hands does one thing, looks up, and finds the next line.

The cart is that of :mod:`test_the_design_says_which_screw_holds_what_and_an_ai_only_when`.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
import whole_run_rig as whole
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _good as _lamp
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _good, _judged

from physgate.build.guide import power
from physgate.build.guide.schema import MOST_LINES
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import Action, Bench, Making, in_words, made

#: A line has the thing to do and at most one more sentence, on how it is done or why.
MOST_SENTENCES = 2


def _sentences(line: str) -> int:
    return len(re.findall(r"[.?!](?= [A-Z]|$)", line))


def _steps(**given: Any) -> list[Any]:  # noqa: ANN401
    steps, why, _ = _judged(_good(), **given)
    assert why == []
    return list(steps)


def test_no_line_of_a_step_does_more_than_one_thing() -> None:
    rows = {"short": "short screw M3x6, motor plate", "long": "long screw M3x16, lid to deck"}
    for step in _steps(rows=rows):
        for line in step.text:
            assert _sentences(line) <= MOST_SENTENCES, line


def test_a_joint_is_made_hand_by_hand_in_the_order_it_is_done() -> None:
    lid = _steps()[3].text
    order = [
        "Set the lid on the deck.",
        "Take the 2 screws M3 × 16 and the 2 lock nuts M3. They fasten the lid to the deck.",
        "Put each screw through its hole, as the picture shows.",
        "Turn a nut onto each screw with your fingers.",
        # A lock nut grips the screw: fingers do not turn it all the way.
        "Hold the nut with the 5.5 mm spanner, and turn the screw with the 2.5 mm hex key until "
        "the nut just touches.",
        "Turn each nut back a quarter turn.",
    ]
    assert [next(n for n, line in enumerate(lid) if line.startswith(one)) for one in order] == [
        0, 1, 2, 3, 4, 5,
    ]  # fmt: skip


def test_the_key_a_screw_takes_is_named_where_it_is_turned() -> None:
    held = " ".join(_steps()[1].text)
    assert "with the 2 mm hex key" in held
    hub = " ".join(_steps()[2].text)
    assert "with the 1.5 mm hex key" in hub


def test_tape_goes_on_before_the_part_goes_down() -> None:
    board = _steps()[4].text
    assert [line.split(" ")[0] for line in board] == ["Stick", "Peel", "Set"]
    assert board[2] == (
        "Set the board on the lid, as the picture shows, and press it down for a moment."
    )


def test_what_is_nothing_to_do_has_no_number() -> None:
    building = cart._building()
    parts = {one.id: one for one in (*cart.PARTS, cart._part("shim", "fastener", "washer"))}
    held = replace(cart._held(), small={"shim": ("a", 2)}, both_ends=True)
    coming = {name: name[:-2] for name in building.resolved.solids}
    bench = Bench(parts, building.resolved.solids, coming, {}, held, set())
    joint = next(one for one in held.joints if one.screw == "short_1")
    unsaid = made(Making((replace(joint, label="a"),)), bench)
    assert any("do not say where in the joint they lie" in one for one in unsaid.remarks)
    assert not any("do not say" in one for one in unsaid.lines)


def test_a_long_step_keeps_every_line_and_one_past_reading_is_sent_back() -> None:
    assert fixed.within(["a"] * MOST_LINES) == ("a",) * MOST_LINES
    for much in (["a"] * (MOST_LINES + 1), ["a" * 1201]):
        with pytest.raises(fixed.TooMuchError):
            fixed.within(much)


def test_what_a_joint_holds_is_held_in_its_place_before_the_screw_goes_in() -> None:
    building = cart._building()
    parts = {one.id: one for one in cart.PARTS}
    coming = {name: name[:-2] for name in building.resolved.solids}
    bench = Bench(parts, building.resolved.solids, coming, {}, cart._held(), set())
    long = tuple(one for one in bench.held.joints if one.screw.startswith("long"))
    alone = in_words([Making(long)], bench)[0].lines
    hold = "Hold the lid against the deck, as the picture shows, so that their holes meet."
    assert alone.index(hold) + 1 == alone.index(
        "Put each screw through its hole, as the picture shows."
    )
    # An action of the step that puts it there has said so already.
    placed = Action(do="set_on", part="lid", to=("deck",))
    after = in_words([placed, Making(long)], bench)
    assert [one.lines[0] for one in after][0] == "Set the lid on the deck."
    assert not any("so that their holes meet" in line for one in after for line in one.lines)


def test_the_meter_is_set_once_and_each_check_after_it_is_one_thing(tmp_path: Path) -> None:
    guide = whole.settled(_attempt(tmp_path, *_lamp().values())[0].guide)
    held = power.checks(guide)
    assert held is not None
    (at,) = [
        n for n, one in enumerate(held.steps) if one.title == "Set the multimeter to its sound"
    ]
    shorts = [one for one in held.steps if one.title.startswith("Listen for a short between")]
    assert shorts
    # Between the two stands that the battery is out, and nothing else.
    assert held.steps[at + 1].title == "See that nothing gives power"
    assert held.steps[at + 2] == shorts[0]
    # What a joint that waits has to do with a check is said before it, and is no second thing.
    said = [re.sub(r"^Do this check once [^.]*\. ", "", one.text) for one in shorts]
    said = [one.removesuffix(power.LEAVE_BARE) for one in said]
    assert all("COM" not in one and _sentences(one) == 1 for one in said)


def test_the_first_power_up_is_told_in_short_steps(tmp_path: Path) -> None:
    guide = whole.battery_known(whole.settled(_attempt(tmp_path, *_lamp().values())[0].guide))
    guide = whole.measured_at_the_board(guide)
    held = power.tests(guide.model_copy(update={"unwired": ()}))
    assert held is not None
    titles = [one.title for one in held.steps]
    order = [
        "Set the multimeter to voltage", "See that plus meets plus", "Hold the robot up",
        "Connect the battery, last of all",
    ]  # fmt: skip
    assert [one for one in titles if one in order] == order
    assert all(_sentences(one.text) <= 4 for one in held.steps), [
        one.text for one in held.steps if _sentences(one.text) > 4
    ]
    # A warning stands above what is right, so it says itself what it warns of.
    assert not [one.warning for one in held.steps if (one.warning or "").startswith("If it does")]
