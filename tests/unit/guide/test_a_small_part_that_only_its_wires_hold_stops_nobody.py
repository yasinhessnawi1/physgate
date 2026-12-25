"""A resistor in a line has no place of its own, and is safe where its joints are covered."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from guide_writer_rig import only
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good

from physgate.build.guide import check, power
from physgate.build.guide.schema import RATED, Drawn, Figure, Guide, RatedPower, SafetyCategory
from physgate.build.guide.stops import is_washer, on_wires
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.joints import Held

CAPACITOR = "p2"
BY_WIRES = (
    "capacitor",
    "cartridge_fuse",
    "fuse_holder",
    "pigtail_fuse",
    "resistor",
    "xt60_holes",
    "xt60_socket",
)


@pytest.fixture(name="guide")
def _guide(tmp_path: Path) -> Guide:
    """The lamp, whose capacitor has both its legs in the wiring and no place."""
    return _attempt(tmp_path, *_good().values())[0].guide


def _with(guide: Guide, name: str, **changed: Any) -> Guide:  # noqa: ANN401
    parts = tuple(one.model_copy(update=changed) if one.id == name else one for one in guide.parts)
    return guide.model_copy(update={"parts": parts})


def _drawn(guide: Guide, kind: str, watt: float | None = 0.25) -> Guide:
    power = None if watt is None else RatedPower(value=watt, unit="W")
    drawn = only(Drawn, name=kind, sizes={}, power=power if kind == "resistor" else None)
    return _with(guide, CAPACITOR, drawn=drawn)


def _judged(guide: Guide, category: SafetyCategory) -> Guide:
    (part,) = (one for one in guide.parts if one.id == CAPACITOR)
    assert part.safety is not None
    unit = RATED.get(category)
    rating = None if unit is None else Figure(value=2, unit=unit)
    safety = part.safety.model_copy(
        update={"category": category, "rating": rating, "polarity": None}
    )
    return _with(guide, CAPACITOR, safety=safety)


def test_the_step_lays_it_aside_and_says_how_to_hold_it(guide: Guide) -> None:
    step = guide.assembly[1]
    (part,) = (one for one in guide.parts if one.id == CAPACITOR)
    aside = next(one for one in step.text if "aside" in one)
    assert "aluminium electrolytic 100 uF" in aside
    said = " ".join(step.remarks)
    for word in ("records no place", "a wheel, a moving part or bare metal", "cover every joint"):
        assert word in said
    asked = [one for one in step.text if "Stop here" in one]
    assert asked
    assert not any("electrolytic" in one for one in asked)
    alone = fixed.step_words({part.id: part}, {}, (), [part], Held(), {part.id})
    assert not alone.stops
    assert fixed.step_words({part.id: part}, {}, (), [part], Held()).stops


def test_the_pages_of_the_wires_come_back_to_it(guide: Guide) -> None:
    held = power.checks(guide)
    assert held is not None
    covered = "Cover the bare joints, and hold the small parts in place"
    assert covered in [one.title for one in held.steps]
    (told,) = (one for one in held.steps if one.title.endswith("hold the small parts in place"))
    assert "aluminium electrolytic 100 uF" in told.text
    assert "cannot reach a wheel, a moving part or bare metal" in told.text
    # A heat-shrink tube cannot go on after the solder, and what is covered after the checks may
    # touch something that no check finds.
    assert "Wrap insulating tape round every bare joint" in told.text
    assert "where you put it on the wire before you soldered" in told.text
    titles = [one.title for one in held.steps]
    assert titles.index(told.title) < titles.index("Set the multimeter to its sound")
    none = power.checks(guide.model_copy(update={"unplaced": ()}))
    assert none is not None
    assert not any(one.title == told.title for one in none.steps)


@pytest.mark.parametrize("kind", BY_WIRES)
def test_these_are_the_parts_that_wires_may_hold(guide: Guide, kind: str) -> None:
    safety = {"category": "none", "rating": None, "polarity": None}
    held = _drawn(guide, kind)
    (part,) = (one for one in held.parts if one.id == CAPACITOR)
    assert part.safety is not None
    plain = _with(held, CAPACITOR, safety=part.safety.model_copy(update=safety))
    # A bare fuse goes into a holder, and this design has none.
    assert (CAPACITOR in on_wires(plain)) is (kind != "cartridge_fuse")


@pytest.mark.parametrize("kind", ["slide_switch_board", "driver_board", "dc_motor", "lipo_2s_xt60"])
def test_a_part_that_must_be_fastened_to_work_is_none_of_them(guide: Guide, kind: str) -> None:
    held = _drawn(guide, kind)
    (part,) = (one for one in held.parts if one.id == CAPACITOR)
    assert part.safety is not None
    none = part.safety.model_copy(update={"category": "none", "polarity": None})
    assert CAPACITOR not in on_wires(_with(held, CAPACITOR, safety=none))


def _wires(guide: Guide, **changed: Any) -> Guide:  # noqa: ANN401
    wiring = tuple(
        one.model_copy(update=changed) if CAPACITOR in (one.left_part, one.right_part) else one
        for one in guide.wiring
    )
    return guide.model_copy(update={"wiring": wiring})


def _gaps(guide: Guide) -> dict[str, Guide]:
    (part,) = (one for one in guide.parts if one.id == CAPACITOR)
    (joint,) = (one for one in guide.wiring if one.left_part == CAPACITOR)
    assert part.safety is not None
    assert part.count is not None
    two = part.count.model_copy(update={"value": 2})
    return {
        "one leg": _wires(guide, wires=joint.wires[:1]),
        "no wire": _wires(guide, left_part=None),
        "left out of the wiring": guide.model_copy(update={"unwired": (CAPACITOR,)}),
        "no plus": _with(
            guide, CAPACITOR, safety=part.safety.model_copy(update={"polarity": None})
        ),
        "two of them": _with(guide, CAPACITOR, count=two),
        "no count": _with(guide, CAPACITOR, count=None),
    }


@pytest.mark.parametrize(
    "gap", ["one leg", "no wire", "left out of the wiring", "no plus", "two of them", "no count"]
)
def test_one_whose_wiring_has_a_gap_still_stops(guide: Guide, gap: str) -> None:
    assert CAPACITOR in on_wires(guide)
    held = _gaps(guide)[gap]
    assert CAPACITOR not in on_wires(held)
    only_it = tuple(one for one in held.unplaced if one.part == CAPACITOR)
    calm = held.assembly[1].model_copy(update={"text": ("Do it.",), "remarks": (), "stops": False})
    said = held.model_copy(update={"unplaced": only_it, "assembly": (held.assembly[0], calm)})
    assert any("does not stop" in one for one in check._stops(said))
    whole_ = said.model_copy(
        update={"parts": guide.parts, "wiring": guide.wiring, "unwired": guide.unwired}
    )
    assert check._stops(whole_) == []


def test_a_loose_fuse_goes_into_its_holder_and_both_wait_for_the_wires(guide: Guide) -> None:
    fuse = next(one for one in guide.parts if one.safety and one.safety.category == "fuse")
    one = fuse.model_copy(update={"drawn": only(Drawn, name="cartridge_fuse", sizes={})})
    holder = one.model_copy(
        update={
            "id": "holder", "name": "Fuse holder",
            "drawn": only(Drawn, name="fuse_holder", sizes={}),
        }
    )  # fmt: skip
    parts = tuple(one if part.id == fuse.id else part for part in guide.parts)
    held = guide.model_copy(update={"parts": (*parts, holder)})
    assert {fuse.id, "holder"} <= on_wires(held)
    assert fuse.id not in on_wires(held.model_copy(update={"parts": parts}))
    # How many holders there are is often in no list: a design with one fuse has one.
    unsaid = holder.model_copy(update={"count": None})
    counted = held.model_copy(update={"parts": (*held.parts[:-1], unsaid)})
    assert {fuse.id, "holder"} <= on_wires(counted)
    # It has the bare joints, so the checks before any power name it too.
    aside = guide.unplaced[0].model_copy(update={"part": "holder", "count": None})
    checked = power.checks(counted.model_copy(update={"unplaced": (*guide.unplaced, aside)}))
    assert checked is not None
    (told,) = (one for one in checked.steps if one.title.endswith("hold the small parts in place"))
    assert "the fuse holder" in told.text
    # A fuse nobody knows the rating of is one a reader has to ask about.
    assert fuse.safety is not None
    unrated = fuse.safety.model_copy(update={"rating": None})
    asked = one.model_copy(update={"safety": unrated})
    parts = tuple(asked if part.id == fuse.id else part for part in held.parts)
    assert fuse.id not in on_wires(held.model_copy(update={"parts": parts}))
    words = fixed.step_words({}, {}, (), [holder, one], Held(), {fuse.id, "holder"})
    assert words.text[0] == "Put the fuse 2 A glass into the fuse holder."
    assert not words.stops


@pytest.mark.parametrize("category", ["battery", "lithium_battery", "mains", "motor", "supply"])
@pytest.mark.parametrize("kind", BY_WIRES)
def test_a_source_or_a_motor_never_hangs_on_its_wires_whatever_it_is_drawn_as(
    guide: Guide, kind: str, category: SafetyCategory
) -> None:
    assert CAPACITOR not in on_wires(_judged(_drawn(guide, kind), category))


def test_a_board_hangs_on_no_wires_though_its_record_calls_it_a_capacitor(guide: Guide) -> None:
    assert CAPACITOR in on_wires(guide)
    assert CAPACITOR not in on_wires(_drawn(guide, "driver_board"))


@pytest.mark.parametrize(
    ("watt", "hangs"), [(0.25, True), (0.5, True), (0.6, False), (25, False), (None, False)]
)
def test_a_resistor_hangs_only_where_its_power_is_recorded_as_small(
    guide: Guide,
    watt: float | None,
    hangs: bool,  # noqa: FBT001
) -> None:
    held = _judged(_drawn(guide, "resistor", watt), "none")
    assert (CAPACITOR in on_wires(held)) is hangs


def test_a_washer_is_known_by_what_it_is_and_not_by_a_word_of_its_name(guide: Guide) -> None:
    (part,) = (one for one in guide.parts if one.id == CAPACITOR)
    named = part.model_copy(update={"name": "AA battery with shim contacts"})
    assert not is_washer(named)
    ring = only(Drawn, name="washer", sizes={})
    assert is_washer(part.model_copy(update={"name": "Ring", "drawn": ring}))
