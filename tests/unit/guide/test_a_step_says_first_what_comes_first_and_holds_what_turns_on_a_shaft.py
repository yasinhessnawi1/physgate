"""What comes before a step stands before it, and what the guide cannot do it does not quote.

A reader with the parts in hand was told to widen holes after the parts were together, to do so for
sleeves that the same page said nobody can buy, and to turn a screw as tight as the same page said
is too much. The collars of a shaft were pushed on and never made fast.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
from test_a_quote_of_the_design_never_harms_and_never_clears_a_stop import _at, _served, _with_notes
from test_an_ai_picks_what_a_step_says_and_never_writes_it import _part

from physgate.build.guide import check
from physgate.build.guide.cutting import comes_before
from physgate.build.guide.schema import DesignNote, FromRun
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.joints import Held
from physgate.build.guide.writer.notes import NoteError, Pointed
from physgate.build.guide.writer.sections import read
from physgate.build.guide.writer.steps import Assembly, Ordered, Step
from physgate.build.guide.writer.tables import Torque

# -- before you start ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "before"),
    [
        ("Before step 1, widen each hole of the plate to 3.4 mm.", True),
        ("Clean each face of the plate before you start.", True),
        ("Drill the 3.4 mm holes after printing, because holes print undersized.", True),
        ("Drill the hole of the plate to 3.4 mm by hand, at low speed.", True),
        ("Drill the hole through both once they are in place.", False),
        ("Trim the strap after it is tight.", False),
        ("Press the block on for 30 s.", False),
        ("Set the gap before tightening the screw.", False),
    ],
)
def test_work_before_the_assembly_is_told_from_the_rest(text: str, before: bool) -> None:
    assert comes_before(text) is before


def test_a_quote_on_work_before_the_assembly_is_marked_as_that(tmp_path: Path) -> None:
    text = "Before step 1, clean the face of the plate.\n\nPress the block on for 30 s."
    guide = _with_notes(tmp_path, _at(1), _at(3), text=text)[0].guide
    assert [one.before for one in guide.assembly[1].quotes] == [True, False]


@pytest.mark.parametrize("before", [True, False])
def test_the_checker_refuses_a_quote_in_the_wrong_place(before: bool) -> None:
    good = _served()
    text = "Before you start, clean the plate." if not before else "Press the block on for 30 s."
    quote = DesignNote(source=FromRun(kind="run", file="a.md"), text=text, before=before)
    step = good.assembly[0].model_copy(update={"quotes": (quote,)})
    wrong = good.model_copy(update={"assembly": (step, *good.assembly[1:])})
    assert any("work before the assembly" in one for one in check._quoted(wrong))
    right = step.model_copy(update={"quotes": (quote.model_copy(update={"before": not before}),)})
    fine = good.model_copy(update={"assembly": (right, *good.assembly[1:])})
    assert not any("work before the assembly" in one for one in check._quoted(fine))


# -- what nobody can do --------------------------------------------------------------------------


def _without_sleeves(torque: Torque | None = None) -> Any:  # noqa: ANN401
    """The cart, whose screws count on a sleeve that no list has."""
    building = cart._building()
    held = building._held
    joints = tuple(replace(one, lacks="sleeve", torque=torque) for one in held.joints)
    building.__dict__["_held"] = replace(held, joints=joints)
    return building


@pytest.mark.parametrize(
    "text",
    [
        "Ream each hole until a sleeve slides in by hand.",
        "Each sleeve is cut to the thickness of the plate.",
        "Drill the holes after printing. Widen those of the frame for the sleeves.",
    ],
)
def test_no_hole_is_widened_for_a_sleeve_that_nobody_can_get(text: str) -> None:
    with pytest.raises(NoteError, match="for a sleeve"):
        _without_sleeves()._possible(text)
    cart._building()._possible(text)


def test_what_drills_for_nothing_missing_may_be_quoted() -> None:
    _without_sleeves()._possible("Drill the holes to 3.4 mm after printing.")
    _without_sleeves()._possible("Put a sleeve through the plate, and then the screw.")


@pytest.mark.parametrize("torque", ["0.1 N\u00b7m", "0.1 N m", "0.1 N*m", "10 Ncm", "0.1 Nm"])
def test_a_torque_the_guide_calls_too_much_is_not_quoted_beside_that(torque: str) -> None:
    text = f"Turn each screw to {torque} above that."
    known = Torque(value=0.1, above=True)
    with pytest.raises(NoteError, match="states a torque"):
        _without_sleeves(known)._possible(text)
    _without_sleeves()._possible(text)
    _without_sleeves(known)._possible("Turn it by 90 deg, in 5 mm of room.")


def test_a_step_says_what_to_do_about_the_holes(tmp_path: Path) -> None:
    said = fixed.not_for("sleeve")
    assert "change no hole for them until then" in said
    building = _without_sleeves()
    building.sources = SimpleNamespace(lines=lambda _: ["Ream each hole until a sleeve goes in."])
    building.__dict__["quotable"] = frozenset({"a.md"})
    notes = [Pointed(file="a.md", first=1, last=1)]
    assert building._for_nothing(notes) == ["sleeve"]
    building.sources = SimpleNamespace(lines=lambda _: ["Put a sleeve in each hole."])
    assert building._for_nothing(notes) == []


def test_a_note_on_work_for_what_is_missed_stands_where_it_is_missed_first() -> None:
    """And one of which nothing says what it is about stays where the answer has it."""
    building = _without_sleeves()
    lines = ["Ream each hole until a sleeve goes in.", "Clean the plate."]
    building.sources = SimpleNamespace(lines=lambda _: lines)
    building.__dict__["quotable"] = frozenset({"a.md"})
    ream, clean = (Pointed(file="a.md", first=n, last=n) for n in (1, 2))
    steps = [Step(brings=("frame",), notes=(ream, clean)), Step(brings=("lid",)),
             Step(brings=("tray",), notes=(ream,))]  # fmt: skip
    for missed, notes in (
        ({"sleeve": 2}, [(clean,), (ream,), (ream,)]),
        ({"sleeve": 1}, [(ream, clean), (), (ream,)]),
        ({}, [(ream, clean), (), (ream,)]),
    ):
        assert [one.notes for one in building._where_it_is_done(steps, missed)] == notes
    # None of them is a quote, so a step that already has as many as it shows takes them too.
    full = (clean,) * 5
    steps = [Step(brings=("frame",), notes=(ream,)), Step(brings=("lid",), notes=full)]
    moved = building._where_it_is_done(steps, {"sleeve": 2})
    assert [one.notes for one in moved] == [(), (*full, ream)]


def test_the_page_has_the_pointer_and_the_question_at_the_step_that_misses_the_part() -> None:
    building = _without_sleeves()
    rest, ream = building.sources, ["Ream each hole until a sleeve goes in."]
    building.sources = SimpleNamespace(
        lines=lambda name: ream if name == "a.md" else rest.lines(name), work=rest.work
    )
    building.__dict__["quotable"] = frozenset({"a.md"})
    steps = cart._good()
    steps[0]["notes"] = [{"file": "a.md", "first": 1, "last": 1}]
    answer, why = read(Assembly, {"steps": steps})
    assert answer is not None, why
    answer = building._without_later(answer)
    brings, told, _ = building.brings(answer.steps)
    _, done, _, _ = building.steps(Ordered(answer, brings, told))
    asks = fixed.not_for("sleeve")
    # The first step lays the motor down, and the second fastens the deck to it.
    assert [n for n, one in enumerate(done) if one.unshown] == [1]
    assert [n for n, one in enumerate(done) if asks in one.remarks] == [1]


# -- what a set screw holds ----------------------------------------------------------------------


def _words(clamped: dict[str, bool]) -> Any:  # noqa: ANN401
    parts = {
        "collar": _part("collar", "shaft_collar", name="Shaft collar, 3 mm"),
        "gear": _part("gear", "miter_gear_20", name="Miter gear, module 1"),
    }
    coming = {"collar_1": "collar", "collar_2": "collar", "gear_1": "gear"}
    return fixed.step_words(parts, coming, [], [], Held(), clamped=clamped)


def test_a_part_with_a_set_screw_is_made_fast_in_words() -> None:
    said = _words({"collar_1": True, "collar_2": True, "gear_1": True})
    assert sum("set screw" in one for one in said.text) == 2
    find, turn = said.text[-2:]
    assert "small set screw in the side of each of the 2 shaft collars" in find
    assert "miter gear" in find
    assert "flat side, the screw must face it" in find
    assert "until the part no longer slides" in turn
    assert "Do not force the key" in turn
    assert not said.stops
    assert "slides on its shaft" in said.right_when
    assert "Small hex keys" in said.tools


def test_a_part_that_nothing_is_known_to_hold_on_its_shaft_stops_the_step() -> None:
    said = _words({"collar_1": True, "collar_2": True, "gear_1": False})
    assert said.stops
    assert "how the miter gear is held on the shaft" in said.text[-1]
    assert sum("set screw" in one for one in said.text) == 2


@pytest.mark.parametrize(
    ("drawn", "holds"),
    [
        ("shaft_collar", True), ("miter_gear_20", True), ("spur_gear", True), ("gear", True),
        ("pulley_gt2", True), ("coupling", True), ("gearmotor_25d", False),
        ("micro_gearmotor", False), ("wheel", False),
    ],
)  # fmt: skip
def test_which_parts_a_set_screw_holds_is_known_by_their_drawing(drawn: str, holds: bool) -> None:
    assert (fixed.HELD_BY_SET_SCREW.fullmatch(drawn) is not None) is holds


def _clamped(why: str, *, joined: bool = False) -> dict[str, bool]:
    """What the cart's hub is held by, were it a shaft collar that a shop has with these words."""
    building = cart._building()
    parts = tuple(
        SimpleNamespace(id=one.id, role=one.role, drawn=SimpleNamespace(name="shaft_collar"))
        if one.id == "hub"
        else SimpleNamespace(id=one.id, role=one.role, drawn=None)
        for one in cart.PARTS
    )
    gives = [SimpleNamespace(part="hub")]
    shopping = [SimpleNamespace(name="Shaft collar", why=why, gives=gives)]
    building.draft = SimpleNamespace(  # type: ignore[assignment]
        guide=SimpleNamespace(parts=parts, shopping=shopping, wiring=(), unplaced=())
    )
    if not joined:
        building.__dict__["_held"] = Held()
    return {name: known for name, known in building._clamped.items() if name.startswith("hub")}


def test_what_a_part_is_held_by_is_read_from_the_design_s_own_records() -> None:
    assert _clamped("Set-screw shaft collar, 3 mm bore") == {"hub_1": True}
    assert _clamped("Shaft collar, 3 mm bore, with set screw") == {"hub_1": True}
    assert _clamped("Shaft collar, 3 mm bore, no set screw") == {"hub_1": False}
    assert _clamped("Shaft collar, 3 mm bore") == {"hub_1": False}
    # The set screw of a joint of the design goes into it: that joint has its own words.
    assert _clamped("Shaft collar, 3 mm bore", joined=True) == {}


# -- what others are held by -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("brings", "named", "asked"),
    [
        ((["deck_1"], ["hub_1"], ["lid_1"]), 2, 1),
        ((["deck_1"], ["lid_1"], ["hub_1"]), 1, 0),
        ((["deck_1"], ["board_1"], ["lid_1"]), 1, 0),
        ((["lid_1"], ["deck_1"], ["hub_1"]), 1, 0),
    ],
)
def test_a_part_without_a_place_is_asked_for_before_the_first_step_that_needs_it(
    brings: tuple[list[str], ...], named: int, asked: int
) -> None:
    building = cart._building()
    building.resolved.held_by.update({"lid": "kit"})
    given = Ordered(SimpleNamespace(steps=()), [*brings], {"kit": named, "strap": 2})  # type: ignore[arg-type]
    told = building._asked_first(given, {"kit": named, "strap": 2})
    assert told == {"kit": asked, "strap": 2}
