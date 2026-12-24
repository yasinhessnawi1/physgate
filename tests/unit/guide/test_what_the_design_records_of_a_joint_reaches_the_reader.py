"""How deep a hole is, how wide a gap, where a strap goes: said only where a table of the run is.

The cart of :mod:`test_the_design_says_which_screw_holds_what_and_an_ai_only_when` is built here,
with rows added to its tables.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
import whole_run_rig as whole
from guide_writer_rig import only
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _good as _lamp

from physgate.build.guide.schema import Drawn, Guide, Safety, Wire
from physgate.build.guide.stops import is_question
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import Bench, Making, made, sticking
from physgate.build.guide.writer.joints import Held
from physgate.build.guide.writer.places import WHICH_WAY
from physgate.build.guide.writer.tables import (
    deep_behind,
    gap_between,
    kept_from_squeezing,
    slots_of,
    strapped,
    taller_inside,
)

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
    (known,) = [one for one in _told(DEEP, "short").remarks if "longer" in one]
    assert known == (
        "Use no longer screws here, even if they fit: the design records that the hole behind "
        "them is 8 mm deep."
    )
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
    assert at < next(n for n, one in enumerate(lines) if "presses on the shaft" in one)
    assert not any("gap" in one for one in _told("", "grub").lines)


def test_a_gap_that_the_places_of_the_parts_do_not_have_is_not_asked_for() -> None:
    assert not any("gap" in one for one in _told(GAPS.replace("0.5", "1.5"), "grub").lines)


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
    purpose = "so that the screw does not squeeze the plastic"
    assert purpose in fixed.lacking("sleeve", None, keeps=True)
    assert purpose not in fixed.lacking("sleeve", None, keeps=False)
    assert "before you go on" not in fixed.lacking("sleeve", None, keeps=True)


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


def test_the_battery_is_put_in_over_its_strap_and_the_strap_closed_last() -> None:
    held, bench = _held(TRAY)
    said = fixed.step_words(bench.parts, {"pack_1": "pack"}, (), [], held)
    order = [
        "Pull a strap through the slots in the walls of the lid, and leave it open.",
        "Put the pack in its place, as the picture shows.",
        "Lead its wires out through the slot in the end wall of the lid.",
        "Close the strap over the pack, so that it cannot slide.",
        "Leave it unplugged, and let no metal touch its ends.",
    ]
    assert list(said.text) == order
    assert any("lists no strap to buy" in one for one in said.remarks)
    assert not said.stops
    bare = fixed.step_words(
        bench.parts,
        {"pack_1": "pack"},
        (),
        [],
        replace(held, strapped=False, slots=None, leads=None),
    )
    assert not any("strap" in one or "slot" in one for one in (*bare.text, *bare.remarks))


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
    building.draft = SimpleNamespace(guide=guide)  # type: ignore[assignment]
    assert building.settled() == {"grub_1"}


# -- before the first power ----------------------------------------------------------------------


@pytest.fixture(name="guide")
def _guide(tmp_path: Path) -> Guide:
    return whole.settled(_attempt(tmp_path, *_lamp().values())[0].guide)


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
        Wire(start="1", end="+5V", colour="red_wire"),
        Wire(start="2", end=minus, colour="black_wire"),
    )
    made_ = joint.model_copy(update={"id": "socket", "left_part": "socket", "wires": wires})
    return guide.model_copy(
        update={"parts": (*guide.parts, socket), "wiring": (*guide.wiring, made_)}
    )


def test_the_meter_finds_that_minus_of_the_socket_reaches_the_shared_minus(guide: Guide) -> None:
    def titles(of: Guide) -> list[str]:
        held = fixed.checks(of)
        assert held is not None
        return [one.title for one in held.steps]

    title = "Hear that minus of the socket reaches “GND”"
    held = fixed.checks(_socketed(guide, "GND"))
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
    still = fixed.tests(guide)
    assert still is not None
    assert still.intro is None, "nothing of it moves"
    board = guide.parts[0]
    motor = board.model_copy(update={"id": "motor", "safety": only(Safety, category="motor")})
    held = fixed.tests(guide.model_copy(update={"parts": (*guide.parts, motor)}))
    assert held is not None
    assert held.intro == (
        "This guide ends before the robot moves by itself: the design gives no steps for that."
    )
    # Only what has wheels is told that it does not drive yet.
    wheel = board.model_copy(update={"id": "wheel", "name": "Wheel"})
    rolls = fixed.tests(guide.model_copy(update={"parts": (*guide.parts, motor, wheel)}))
    assert rolls is not None
    assert rolls.intro == (
        "This guide ends before the robot moves by itself, such as the first balancing or driving: "
        "the design gives no steps for that."
    )


# -- the words of a step and of a picture --------------------------------------------------------


def test_each_voltage_is_measured_in_a_step_of_its_own(guide: Guide) -> None:
    """With the power on, one line asks for one measurement."""
    (net, *_) = guide.power_nets
    assert net.volts is not None
    pack = net.model_copy(
        update={"name": "PACK", "volts": net.volts.model_copy(update={"value": 3.3})}
    )
    listed = fixed.tests(guide.model_copy(update={"power_nets": (net, pack)}))
    assert listed is not None
    said = {
        one.title: one.right_when or ""
        for one in listed.steps
        if one.title.startswith("Measure the supply")
    }
    assert list(said) == [f"Measure the supply “{net.name}”", "Measure the supply “PACK”"]
    assert "3.3 V" not in said[f"Measure the supply “{net.name}”"]
    assert "shows about 3.3 V" in said["Measure the supply “PACK”"]


def test_what_there_is_to_do_comes_before_what_there_is_to_ask() -> None:
    parts = {
        "lid": cart._part("lid", "printed"),
        "short": cart._part("short", "fastener", "screw_button", name="Screw M3 × 6"),
        "pack": cart._part("pack", "bought", category="lithium_battery"),
    }
    said = fixed.step_words(parts, {"l1": "lid"}, (), [parts["short"], parts["pack"]], Held())
    asks = [is_question(one) for one in said.text]
    assert asks == sorted(asks)
    assert asks.count(True) == 2  # noqa: PLR2004
    assert "Connect nothing to the pack." in said.text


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
    said = fixed._wires(step)
    end = fixed._end(step, "N")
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
