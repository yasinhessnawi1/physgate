"""How deep a hole is, how wide a gap, where a strap goes: said only where a table of the run is.

The cart of :mod:`test_the_design_says_which_screw_holds_what_and_an_ai_only_when` is built here,
with rows added to its tables.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import guide_writer_rig as rig
import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
import whole_run_rig as whole
from guide_writer_rig import only
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _good as _lamp

from physgate.build.guide import power
from physgate.build.guide.schema import Drawn, Guide, Safety, Wire
from physgate.build.guide.source import AFTER_YES_INTRO
from physgate.build.guide.stops import is_question
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import Bench, Making, alike, made, sticking
from physgate.build.guide.writer.joints import Held
from physgate.build.guide.writer.places import WHICH_WAY
from physgate.build.guide.writer.tables import (
    Torque,
    deep_behind,
    gap_between,
    kept_from_squeezing,
    slots_of,
    strap_of,
    strapped,
    taller_inside,
    tightened,
)
from physgate.build.guide.writer.work import Sources

DEEP = (
    "| 9 | Reach = 6 mm length - (shim 0.5) = 5.50 mm into the hole, against 8 mm: margin | met |"
)
GAPS = "| Pair | Shortest distance | Note |\n|---|---|---|\n| hub rim to deck | 0.5 mm | seen |\n"


def _held(more: str) -> tuple[Held, Bench]:
    # The hub stands 0.5 mm off the end of the deck.
    building = cart._building(f"{cart.SAID}\n{more}\n", more={"hub_1": (0, 35.5, -12)})
    coming = {name: name[:-2] for name in building.resolved.solids}
    parts = {one.id: one for one in building.resolved.parts}
    return building.held, Bench(
        parts, building.resolved.solids, coming, {}, building.held, set()
    )  # fmt: skip


def _told(more: str, screw: str) -> Any:  # noqa: ANN401
    held, bench = _held(more)
    return made(Making(tuple(one for one in held.joints if one.screw.startswith(screw))), bench)


# -- how long a screw may be ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("row", "deep"),
    [
        (DEEP, 8.0),
        (DEEP.replace("against 8 mm", "against 8.5 mm"), 8.5),
        # Of another screw, not settled, or no row of a table.
        (DEEP.replace("6 mm length", "10 mm length"), None),
        (DEEP.replace("met |", "met |\n") + DEEP.replace("against 8", "against 9"), None),
        (DEEP.replace("mm: margin", "mm if drilled: margin"), None),
        (DEEP.strip("|").replace("|", ","), None),
    ],
)
def test_the_depth_behind_a_screw_is_the_one_a_table_gives(row: str, deep: float | None) -> None:
    assert deep_behind(cart._rows(f"{row}\n"), "6") == deep


def test_a_joint_warns_of_a_longer_screw_only_where_the_depth_is_recorded() -> None:
    known = [one for one in _told(DEEP, "short").remarks if "longer" in one]
    assert known == [
        "Use no longer screws here, even if they fit: the design records that the hole behind "
        "them is 8 mm deep."
    ]
    assert not any("longer" in one for one in _told("", "short").remarks)
    # The depth is that of the thread in the metal, and no other joint's.
    assert not any("longer" in one for one in _told(DEEP, "long").remarks)


# -- the gap beside a wheel ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "gap"),
    [
        (GAPS, 0.5),
        (GAPS.replace("hub rim to deck", "deck to hub rim"), 0.5),
        (GAPS.replace("Shortest distance", "Cost"), None),
        (GAPS.replace("0.5 mm", "0.5 to 1 mm"), None),
        (GAPS.replace("0.5 mm", "none"), None),
        (GAPS.replace("deck", "lid"), None),
        ("The hub rim to deck gap is 0.5 mm.\n", None),
    ],
)
def test_a_gap_is_read_from_a_table_whose_head_says_that_it_is_one(
    said: str, gap: float | None
) -> None:
    assert gap_between(cart._rows(said), "Hub", "Deck") == gap


def test_what_slides_on_a_shaft_is_set_at_its_recorded_gap_before_the_screw_is_tight() -> None:
    lines = _told(GAPS, "grub").lines
    (at,) = [n for n, one in enumerate(lines) if "0.5 mm" in one]
    assert lines[at] == "Leave a gap of 0.5 mm between the hub and the deck."
    assert at < next(n for n, one in enumerate(lines) if "touches the shaft" in one)
    assert not any("gap" in one for one in _told("", "grub").lines)


def test_a_gap_that_the_places_of_the_parts_do_not_have_is_not_asked_for() -> None:
    assert not any("gap" in one for one in _told(GAPS.replace("0.5", "1.5"), "grub").lines)


def test_a_washer_of_another_height_measures_no_gap() -> None:
    held, bench = _held(GAPS)
    shim = cart._part("shim", "fastener", "washer", name="Washer, height 0.8 mm, outer 6 mm")
    grub = tuple(one for one in held.joints if one.screw == "grub_1")
    lines = made(Making(grub), replace(bench, parts={**bench.parts, "shim": shim})).lines
    assert "Leave a gap of 0.5 mm between the hub and the deck." in lines
    assert not any("washer" in one or "Take out" in one for one in lines)


@pytest.mark.parametrize(
    "other",
    [
        {"back": 90}, {"deep": 8.0}, {"torque": Torque(0.1, above=False)}, {"lacks": "sleeve"},
        {"past": True},
    ],
)  # fmt: skip
def test_joints_that_are_made_in_another_way_are_told_apart(other: dict[str, Any]) -> None:
    held, bench = _held("")
    (one, *_) = held.joints
    assert len(alike([one, one], bench)) == 1
    assert [len(each.joints) for each in alike([one, replace(one, **other)], bench)] == [1, 1]


def test_a_washer_of_that_height_measures_the_gap() -> None:
    held, bench = _held(GAPS)
    shim = cart._part("shim", "fastener", "washer", name="Washer, height 0.5 mm, outer 6 mm")
    parts = {**bench.parts, "shim": shim}
    grub = tuple(one for one in held.joints if one.screw == "grub_1")
    lines = made(Making(grub), replace(bench, parts=parts)).lines
    (line,) = [one for one in lines if "between them" in one]
    assert "washer" in line
    assert "0.5 mm thick" in line
    assert lines[-1] == "Take out what you measured with: nothing may be left in the gap."


# -- what a missing piece is for -----------------------------------------------------------------


def test_what_a_missing_piece_is_for_is_said_where_a_table_says_it() -> None:
    row = "| plastic to its sleeve, J1 | 0.1 mm | the plastic is unclamped by design |\n"
    assert kept_from_squeezing(cart._rows(row), "sleeve")
    assert not kept_from_squeezing(cart._rows(row), "bushing")
    assert not kept_from_squeezing(
        cart._rows(row.replace("is unclamped", "is not unclamped")), "sleeve"
    )
    purpose = "Without it a screw squeezes the plastic"
    assert purpose in fixed.lacking("sleeve", None, keeps=True)
    assert purpose not in fixed.lacking("sleeve", None, keeps=False)
    for at in (None, 1):
        assert is_question(fixed.lacking("sleeve", at, keeps=True, count=2))
    assert "the 2 sleeves" in fixed.lacking("sleeve", None, keeps=True, count=2)


# -- the battery ---------------------------------------------------------------------------------

TRAY = "| `lid` | pocket, two strap slots per long wall, a 24 mm lead slot in the +y end wall | 1 |"


def test_a_strap_and_its_slots_are_read_from_cells_of_their_own() -> None:
    assert strapped(cart._rows("| 7 | electronics, pack | foam tape; the pack by its strap |\n"))
    assert not strapped(cart._rows("| 7 | pack | never the pack by its strap |\n"))
    assert not strapped(cart._rows("The pack by its strap.\n"))
    assert slots_of(cart._rows(TRAY + "\n"), "Lid") == (True, True)
    assert slots_of(cart._rows(TRAY + "\n"), "Deck") == (False, False)
    assert slots_of(cart._rows(TRAY.replace("two strap", "no strap") + "\n"), "Lid") == (
        False,
        False,
    )


# -- which way round -----------------------------------------------------------------------------


def test_a_foot_whose_taller_edge_a_table_places_is_said_to_go_that_way() -> None:
    row = "| 8 | foam pads | press each pad in, its taller edge inboard | no tool |\n"
    assert taller_inside(cart._rows(row), ["Foam pad front"])
    assert not taller_inside(cart._rows(row), ["Lid"])
    foot = cart._part("lid", "bought", "foam_pad", name="Foam foot")
    glue = {"lid": "contact adhesive"}
    told = fixed.step_words(
        {"lid": foot}, {"l1": "lid"}, (), [], Held(glue=glue, inside=frozenset({"lid"}))
    )
    edge = "Turn it so that its taller edge points to the middle of the robot."
    assert told.text.index(edge) < next(
        n for n, one in enumerate(told.text) if one.startswith("Put the foam foot in")
    )
    assert edge not in fixed.step_words({"lid": foot}, {"l1": "lid"}, (), [], Held(glue=glue)).text


def test_what_the_text_settles_is_not_said_to_be_open_beside_its_part() -> None:
    steps = cart._good()
    _, why, building = cart._judged(steps)
    assert why == []
    guide = SimpleNamespace(**vars(building.draft.guide))
    guide.instances = tuple(
        SimpleNamespace(id=one, unsure=WHICH_WAY) for one in ("grub_1", "pack_1")
    )
    building.draft = SimpleNamespace(guide=guide, said={})  # type: ignore[assignment]
    assert building.settled() == {"grub_1"}


# -- before the first power ----------------------------------------------------------------------


@pytest.fixture(name="guide")
def _guide(tmp_path: Path) -> Guide:
    return whole.battery_known(whole.settled(_attempt(tmp_path, *_lamp().values())[0].guide))


def _socketed(guide: Guide, minus: str) -> Guide:
    """The lamp with an XT60 socket on its supply, whose pin 2 is joined to ``minus``."""
    (battery,) = (one for one in guide.parts if one.id == "p0")
    socket = battery.model_copy(
        update={
            "id": "socket", "name": "XT60 socket",
            "drawn": only(Drawn, name="xt60_socket", sizes={}),
            "safety": only(Safety, category="none", rating=None, polarity=None),
        }
    )  # fmt: skip
    joint = next(one for one in guide.wiring if one.right_part is None)
    wires = (
        Wire(start="contact marked +", end="+5V", colour="red_wire"),
        Wire(start="contact marked −", end=minus, colour="black_wire"),
    )
    made_ = joint.model_copy(
        update={"id": "socket", "left": "Plug (J1)", "left_part": "socket", "wires": wires}
    )
    return guide.model_copy(
        update={"parts": (*guide.parts, socket), "wiring": (*guide.wiring, made_)}
    )


def test_the_meter_finds_that_minus_of_the_socket_reaches_the_shared_minus(guide: Guide) -> None:
    def titles(of: Guide) -> list[str]:
        held = power.checks(of)
        assert held is not None
        return [one.title for one in held.steps]

    title = "Hear that minus of the plug reaches “GND”"
    held = power.checks(_socketed(guide, "GND"))
    assert held is not None
    (step,) = [one for one in held.steps if one.title == title]
    assert "marked −" in step.text
    assert "sounds" in (step.right_when or "")
    assert "the battery would go in the wrong way round" in (step.warning or "")
    assert titles(_socketed(guide, "GND")).index(title) > titles(guide).index(
        "Set the multimeter to its sound"
    )
    # Without a socket, or with one the wiring does not lead there, there is nothing to hear.
    assert title not in titles(guide)
    assert title not in titles(_socketed(guide, "ELSEWHERE"))


def test_the_tests_say_in_one_line_that_they_end_before_the_robot_moves(guide: Guide) -> None:
    still = power.tests(guide)
    assert still is not None
    assert still.intro == AFTER_YES_INTRO, "nothing of it moves"
    board = guide.parts[0]
    motor = board.model_copy(update={"id": "motor", "safety": only(Safety, category="motor")})
    held = power.tests(guide.model_copy(update={"parts": (*guide.parts, motor)}))
    assert held is not None
    assert held.intro == (
        f"{AFTER_YES_INTRO} "
        "Nobody has checked which way its motors turn. They may turn the other way than its "
        "program expects. "
        "This guide ends before the robot moves by itself: the design gives no steps for that."
    )
    # Only what has wheels is told that it does not drive yet.
    wheel = board.model_copy(update={"id": "wheel", "name": "Wheel"})
    rolls = power.tests(guide.model_copy(update={"parts": (*guide.parts, motor, wheel)}))
    assert rolls is not None
    assert rolls.intro is not None
    assert rolls.intro.endswith(
        "This guide ends before the robot moves by itself, such as the first balancing or driving: "
        "the design gives no steps for that."
    )


# -- the words of a step and of a picture --------------------------------------------------------


def test_each_voltage_is_measured_in_a_step_of_its_own(guide: Guide) -> None:
    """With the power on, one line asks for one measurement."""
    (net, *_) = guide.power_nets
    volts = net.volts
    assert volts is not None
    places = {"at": "“5V” of the lamp board (U1)", "returns_at": "“GND” of the lamp board (U1)"}
    net = net.model_copy(update={"name": "+5V", **places})
    pack = net.model_copy(update={"name": "+3V3", "volts": volts.model_copy(update={"value": 3.3})})
    listed = power.tests(guide.model_copy(update={"power_nets": (net, pack)}))
    assert listed is not None
    said = {
        one.title: one.right_when or ""
        for one in listed.steps
        if one.title.startswith("Measure the supply")
    }
    assert list(said) == [f"Measure the supply “{net.name}”", "Measure the supply “+3V3”"]
    assert "3.3 V" not in said[f"Measure the supply “{net.name}”"]
    assert "shows about 3.3 V" in said["Measure the supply “+3V3”"]


def test_what_there_is_to_ask_comes_before_what_there_is_to_do() -> None:
    parts = {
        "lid": cart._part("lid", "printed"),
        "short": cart._part("short", "fastener", "screw_button", name="Screw M3 × 6"),
        "pack": cart._part("pack", "bought", category="lithium_battery"),
    }
    said = fixed.step_words(parts, {"l1": "lid"}, (), [parts["short"], parts["pack"]], Held())
    asks = [is_question(one) for one in said.text]
    assert asks == sorted(asks, reverse=True)
    assert asks.count(True) == 2  # noqa: PLR2004
    # The first of them stops the reader, and the next one only asks.
    assert [one.startswith("Stop here. Ask") for one in said.text[:2]] == [True, False]
    assert said.text[1].startswith("Ask someone who knows the design")


def test_a_fuse_that_is_in_its_holder_is_not_laid_aside_a_second_time() -> None:
    parts = [
        cart._part("fuse", "bought", "cartridge_fuse", category="fuse"),
        cart._part("holder", "bought", "fuse_holder", category="fuse"),
    ]
    held = Held()
    said = fixed.step_words({one.id: one for one in parts}, {}, (), parts, held, {"fuse", "holder"})
    assert list(said.text) == [
        "Put the fuse into the holder.",
        "Lay the holder aside. It goes in with the wires.",
    ]


def test_what_is_stuck_on_is_spoken_of_as_one_or_as_several_in_each_line() -> None:
    lines = sticking("foam tape", "the board and the 2 feet", [("Put a", True), ("Put b", False)])
    assert lines[-2].endswith("press them down for a moment.")
    assert lines[-1].endswith("press it down for a moment.")


def test_pins_of_one_name_are_told_together_and_a_part_s_own_wire_needs_no_other(
    guide: Guide,
) -> None:
    joint = next(one for one in guide.wiring if one.right_part is None)
    ground = ("GND", "black_wire")
    wires = [ground, ground, ("red wire", "red_wire"), ("A", "red_wire")]
    step = joint.model_copy(
        update={"wires": tuple(Wire(start=a, end="N", colour=c) for a, c in wires)}  # type: ignore[arg-type]
    )
    said = power._wires(step)
    end = power._end(step, "N")
    assert said == (
        f"both pins “GND” to {end} with a black wire each; the red wire to {end}; "
        f"“A” to {end} with a red wire"
    )


# -- what to get ---------------------------------------------------------------------------------


def test_what_a_step_works_with_is_on_the_shopping_list(guide: Guide) -> None:
    first = guide.assembly[0]
    tools = ("Hex key 2.5 mm", "Spanner 5.5 mm", "Double-sided foam tape", "Contact adhesive")
    guide = guide.model_copy(
        update={"assembly": (first.model_copy(update={"tools": tools}), *guide.assembly[1:])}
    )
    said = {one.name: (one.why, one.supplies) for one in fixed.to_get(guide)}
    assert said["Spanners"] == ("To hold the nuts: 5.5 mm.", ("spanner",))
    assert said["Double-sided foam tape"] == ("For step 1 of Assemble.", ("tape",))
    assert said["Contact adhesive"] == ("For step 1 of Assemble.", ("contact_glue",))
    assert "Heat-shrink tube or insulating tape" in said
    keys = guide.shopping[0].model_copy(update={"name": fixed.HEX_KEYS})
    listed = fixed.to_get(guide.model_copy(update={"shopping": (keys,)}))
    assert [one.why for one in listed if one.name == fixed.HEX_KEYS] == ["For the screws: 2.5 mm."]
    # What is on the list already is not put there twice.
    again = guide.model_copy(update={"shopping": fixed.to_get(guide)})
    assert fixed.to_get(again) == fixed.to_get(guide)


def test_a_strap_that_no_list_has_is_an_open_point() -> None:
    def titles(said: str) -> list[str]:
        return [title for title, *_ in cart._building(said).held.open]

    assert "No strap to buy" in titles(cart.SAID)
    assert "No strap to buy" not in titles(cart.SAID.replace("; the pack by its strap", ""))


# -- how tight a screw is turned -----------------------------------------------------------------

TIGHT = "| Tightening torque, above running | {} | this module's choice |"
CODED = "| M3x16 | 2 | lid to deck (4, J2), tray to frame (2, J3) |\n"


@pytest.mark.parametrize(
    ("cell", "deck", "of_set"),
    [
        ("lid to deck: 0.4 N*m", 0.4, None),
        ("J1 to J4: 0.1 N*m, on metal; hub set screw 0.2 N\u00b7m", 0.1, 0.2),
        ("J3: 0.1 N*m", None, None),
        ("J1, J2: 40 cN*m", 0.4, None),
        ("J2: 0.1 N*m; J2: 0.2 N*m", None, None),
        ("J2: never 0.1 N*m", None, None),
        ("set screws 0.3 N m", None, 0.3),
        ("J2: about 0.1 N", None, None),
    ],
)
def test_a_torque_is_read_only_for_the_joint_the_row_names(
    cell: str, deck: float | None, of_set: float | None
) -> None:
    rows = cart._rows(CODED + "\n" + TIGHT.format(cell) + "\n")
    found = tightened(rows, "lid to deck", is_set=False)
    assert (None if found is None else found.value) == deck
    assert found is None or found.above
    found = tightened(rows, "", is_set=True)
    assert (None if found is None else found.value) == of_set


def test_a_torque_of_another_table_is_no_tightening() -> None:
    rows = cart._rows("| Stall torque | lid to deck: 0.4 N*m | motor |\n")
    assert tightened(rows, "lid to deck", is_set=False) is None


def _joint(form: str, **changed: Any) -> Any:  # noqa: ANN401
    held, bench = _held("")
    one = next(one for one in held.joints if one.form == form)
    return made(Making((replace(one, **{"back": None, **changed}),)), bench)


@pytest.mark.parametrize("form", ["nut", "metal"])
def test_without_a_torque_a_screw_stops_as_its_head_touches(form: str) -> None:
    said = _joint(form)
    (line,) = [one for one in said.lines if "Then stop" in one]
    assert "until its head" in line
    assert "touch" in line
    assert "squeezes nothing" in said.right_when
    assert "wobbles" not in said.right_when
    for text in (*said.lines, *said.remarks, said.right_when):
        assert "no longer turns easily" not in text


def test_a_set_screw_without_a_torque_is_turned_until_what_it_holds_stops_sliding() -> None:
    lines = _joint("set").lines
    assert lines[-2].endswith("until its end touches the shaft. Then stop.")
    assert lines[-1].startswith("Pull the hub lightly. If it slides on the shaft, turn")
    known = _joint("set", torque=Torque(value=0.1, above=True)).lines
    assert not any("Pull the hub" in one for one in known)


def test_a_recorded_torque_is_said_with_its_unit_and_in_plain_words() -> None:
    big = _joint("set", torque=Torque(value=1.0, above=False))
    assert any("4 cm from the screw, as hard as 2.5 kg weighs" in one for one in big.remarks)
    assert any("tighten it with 1 N\u00b7m, as the design" in one for one in big.lines)
    assert not any("more" in one for one in big.remarks)


@pytest.mark.parametrize("form", ["set", "nut"])
def test_a_torque_above_what_a_screw_takes_is_felt_for_first_and_added(form: str) -> None:
    """The line and what stands beside it say the same: so much more, and never so much in all."""
    said = _joint(form, torque=Torque(value=0.1, above=True))
    ((at, line),) = [(n, one) for n, one in enumerate(said.lines) if "N\u00b7m" in one]
    assert line.endswith(". Then tighten it by 0.1 N\u00b7m more than that, as the design states.")
    # Whoever reads of it after the screw has touched has nothing left to feel.
    which = "the set screw" if form == "set" else "each screw"
    assert said.lines[at - 1] == (
        f"As you do the next line, feel how hard {which} turns while it still turns freely."
    )
    (plain,) = [one for one in said.remarks if "Without such a tool" in one]
    assert "still turns freely, and add 0.1 N\u00b7m to that" in plain
    felt, _, then = plain.partition("Once it touches, ")
    assert "read what the screw takes while it still turns freely" in felt
    assert "4 cm from the screw, and feel how hard you press while it still turns freely" in felt
    assert then.startswith("press harder by as much as 250 g weighs")
    assert then.endswith("until it shows 250 g more.")
    # 250 g at 4 cm is 0.1 N m, and nowhere is the reader to stop at that weight alone.
    assert "as hard as 250 g" not in plain


def test_what_there_is_to_feel_stands_right_before_the_line_that_needs_it() -> None:
    """Also where a gap is set first: between the two lines nothing may come."""
    held, _ = _held(GAPS)
    (gap,) = {one.gap for one in held.joints if one.gap is not None}
    lines = _joint("set", torque=Torque(value=0.1, above=True), gap=gap).lines
    assert any(one.startswith("Leave a gap of 0.5 mm") for one in lines)
    (at,) = [n for n, one in enumerate(lines) if one.startswith("As you do the next line")]
    assert "Then tighten it by" in lines[at + 1]


def test_a_torque_that_counts_on_a_missing_sleeve_is_not_given_to_the_plastic() -> None:
    said = _joint("nut", torque=Torque(value=0.1, above=True), lacks="sleeve")
    assert not any("N\u00b7m" in one for one in said.lines)
    # The line is right for the case that was asked about, and the figure is part of the question.
    (turns,) = [one for one in said.lines if "Then stop" in one]
    assert turns.endswith("Then stop, and go on only as far as the person you asked has said.")
    assert not said.remarks
    assert said.lacks_torque == 0.1  # noqa: PLR2004
    for at in (None, 1):
        asks = fixed.lacking("sleeve", at, keeps=True, count=2, torque=[0.1, 0.1])
        assert is_question(asks)
        assert "and how tight these screws may then be" in asks
        assert "turns them with 0.1 N\u00b7m and counts on the sleeve to take it" in asks
        assert "without one that is too much" in asks
    assert "N\u00b7m" not in fixed.lacking("sleeve", None, keeps=True, count=2)


def test_joints_of_two_torques_are_told_apart() -> None:
    held, bench = _held("")
    first, second = [one for one in held.joints if one.form == "nut"]
    torque = Torque(value=0.1, above=True)
    assert len(alike([first, second], bench)) == 1
    assert len(alike([replace(first, torque=torque), second], bench)) == 2


# -- the strap to buy ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "strap"),
    [
        ("The pack is held by a 20 mm hook-and-loop strap through the slots.\n",
         "Hook-and-loop strap, 20 mm wide"),
        ("A 20 mm hook and loop strap. It is not a 25 mm hook-and-loop strap.\n",
         "Hook-and-loop strap, 20 mm wide"),
        ("A 20 mm hook-and-loop strap, or a 25 mm hook-and-loop strap.\n", None),
        ("A strap of 20 mm.\n", None),
    ],
)  # fmt: skip
def test_a_strap_is_known_where_the_design_says_its_kind_and_its_width(
    said: str, strap: str | None
) -> None:
    found = strap_of(Sources(rig.work({cart.TABLE: said.encode()})))
    assert (None if found is None else found[0]) == strap


def test_a_known_strap_is_on_the_shopping_list_once(tmp_path: Path) -> None:
    guide = _attempt(tmp_path, *_lamp().values())[0].guide
    name = "Hook-and-loop strap, 20 mm wide"
    (line,) = [one for one in fixed.to_get(guide, Held(strap=name)) if one.name == name]
    assert "hold the battery" in line.why
    assert not [one for one in fixed.to_get(guide) if "strap" in one.name]


def test_glue_is_used_where_there_is_fresh_air() -> None:
    glue = sticking("contact adhesive", "the pad", [("Put it on", False)])
    assert any("fresh air" in one for one in glue)
    assert not any("fresh air" in one for one in sticking("foam tape", "it", [("Put it", False)]))
