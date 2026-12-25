"""The fixed sentences on power, and the order they stand in, for the designs a run can give."""

from __future__ import annotations

from typing import Any

import pytest
import whole_run_rig as whole
from guide_writer_rig import only
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good

from physgate.build.guide.schema import Drawn, Figure, Guide, Part, Safety
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.facts import Collected, Judged, Offer, ShoppingFact
from physgate.build.guide.writer.facts import Figure as Rating
from physgate.build.guide.writer.places import with_holders_rated


@pytest.fixture(name="guide")
def _guide(tmp_path: Any) -> Guide:  # noqa: ANN401
    return whole.settled(_attempt(tmp_path, *_good().values())[0].guide)


def _with(guide: Guide, category: Any, unit: str = "V") -> Guide:  # noqa: ANN401
    """``guide`` with its battery of this category, and all of the power stated."""
    safety = Safety(
        category=category,
        rating=Figure(value=7.4, unit=unit),
        can_give=Figure(value=20.0, unit="A") if "battery" in category else None,
    )
    parts = tuple(
        one.model_copy(update={"safety": safety})
        if one.safety is not None and one.safety.category in ("battery", "lithium_battery")
        else one
        for one in guide.parts
    )
    return guide.model_copy(update={"parts": parts, "unwired": ()})


def _titles(guide: Guide) -> list[str]:
    held = fixed.tests(guide)
    assert held is not None
    return [one.title for one in held.steps]


def test_plus_is_found_with_a_meter_before_the_battery_goes_in_and_it_goes_in_last(
    guide: Guide,
) -> None:
    titles = _titles(_with(guide, "lithium_battery"))
    order = [
        "Find plus and minus of the battery", "See that plus meets plus",
        "Connect the battery, last of all", "Disconnect it again",
    ]  # fmt: skip
    assert [one for one in titles if one in order] == order


def test_the_meter_is_plugged_for_volts_before_it_touches_a_battery(guide: Guide) -> None:
    held = fixed.tests(_with(guide, "lithium_battery"))
    assert held is not None
    first = next(one for one in held.steps if one.title.startswith("Find plus"))
    before = held.steps[held.steps.index(first) - 1]
    assert "never in one marked A" in before.text
    assert "direct voltage" in before.text
    assert "about 7.4 V" in (first.right_when or "")
    assert "cells are loose" not in first.text


def test_loose_cells_go_into_their_holder_only_when_they_are_measured(guide: Guide) -> None:
    loose = _with(guide, "battery")
    held = fixed.tests(loose)
    assert held is not None
    (told,) = (one for one in held.steps if "into their holder" in one.text)
    assert told.title == "Find plus and minus of the battery"
    burns = next(one for one in fixed.notes(loose) if one.title == "Batteries can burn you")
    assert "out of their holder until the guide says so" in burns.text


def test_a_failing_battery_is_left_alone_and_the_fire_service_called(guide: Guide) -> None:
    lithium = _with(guide, "lithium_battery")
    assert all("fire service" in text for text in (
        next(one.text for one in fixed.notes(lithium) if "greatest danger" in one.title),
        next(one.fix for one in fixed.troubles(lithium) if "gets hot" in one.see),
    ))  # fmt: skip


def test_nobody_is_told_to_connect_a_power_the_design_does_not_state(guide: Guide) -> None:
    lacks = guide.model_copy(update={"unwired": (guide.parts[0].id,)})
    titles = _titles(lacks)
    assert "Stop here: do not connect the power" in titles
    assert not any(one.startswith(("Connect", "Switch it on", "Measure")) for one in titles)


def test_nobody_is_told_to_turn_a_motor_s_shaft_by_hand(guide: Guide) -> None:
    motor = guide.parts[0].model_copy(update={"safety": Safety(category="motor")})
    held = fixed.tests(guide.model_copy(update={"parts": (motor, *guide.parts[1:])}))
    assert held is not None
    assert held.steps[0].title == "Look at what will move"
    assert "Do not turn it by hand" in held.steps[0].text


def _fuse(name: str, rating: float | None, over: bool = False) -> ShoppingFact:
    rated = None if rating is None else Rating(value=rating, unit="A")
    judged = only(
        Judged, category="fuse", rating=rated, over=(rated,) if over else (), plus=None, minus=None
    )
    return only(ShoppingFact, part_number=name, offers=(only(Offer, part=name),), safety=judged)


@pytest.mark.parametrize(
    ("fuses", "rated"),
    [
        ((_fuse("Fuse", 1.5),), 1.5),
        ((_fuse("Fuse", 1.5), _fuse("Spare fuse", 2.0)), None),
        ((_fuse("Fuse", 1.5), _fuse("Other", 1.5, over=True)), None),
        ((), None),
    ],
)
def test_a_fuse_holder_is_rated_as_the_one_fuse_that_goes_into_it(
    fuses: tuple[ShoppingFact, ...], rated: float | None
) -> None:
    holder, fuse = (
        only(Part, 
            id=name, name=name, drawn=only(Drawn, name=name),
            safety=Safety(category="fuse"),
        )
        for name in ("fuse_holder", "cartridge_fuse")
    )  # fmt: skip
    collected = only(Collected, components=(), shopping=fuses)
    first, second = with_holders_rated([holder, fuse], collected)
    assert first.safety is not None
    assert (None if first.safety.rating is None else first.safety.rating.value) == rated
    assert second == fuse


def test_a_battery_with_a_plug_is_plugged_in_and_its_wires_are_never_cut(guide: Guide) -> None:
    held = _with(guide, "lithium_battery")
    named = {"battery": "lipo_2s_xt60"}
    parts = [
        one.model_copy(update={"drawn": only(Drawn, name=named["battery"], sizes={})})
        if one.safety is not None and one.safety.category == "lithium_battery"
        else one
        for one in held.parts
    ]
    socket = parts[0].model_copy(
        update={"id": "socket", "drawn": only(Drawn, name="xt60_socket", sizes={})}
    )
    plugged = held.model_copy(update={"parts": (*parts, socket)})
    for one, wanted in ((held, False), (plugged, True)):
        steps = fixed.tests(one)
        assert steps is not None
        joins = next(s.text for s in steps.steps if s.title.startswith("Connect the battery"))
        assert ("push the plug of the battery into the robot's own" in joins) is wanted
        assert ("make the joints of" in joins) is not wanted
        finds = next(s.text for s in steps.steps if s.title.startswith("Find plus"))
        assert ("the two metal contacts in its plug" in finds) is wanted
        live = [fixed.wiring_words(one, w) for w in one.wiring if fixed._live(one, w)]
        assert live
        assert all(("Never cut the plug off" in text) is wanted for text in live)
        assert not any("Join " in text for text in live), "two orders that clash"
        assert all(("What goes together then" in text) is not wanted for text in live)


def test_the_fuse_is_looked_at_once_and_its_holder_only_where_no_fuse_is_named(
    guide: Guide,
) -> None:
    rated = Safety(category="fuse", rating=Figure(value=1.5, unit="A"))
    holder, fuse = (
        guide.parts[0].model_copy(update={
            "id": name, "name": name.replace("_", " ").capitalize(), "safety": rated,
            "drawn": only(Drawn, name=name, sizes={}),
        })
        for name in ("fuse_holder", "cartridge_fuse")
    )  # fmt: skip
    for parts, wanted in (([holder, fuse], ["cartridge fuse"]), ([holder], ["fuse holder"])):
        checks = fixed.checks(
            guide.model_copy(update={"parts": tuple(parts), "wiring": guide.wiring})
        )
        assert checks is not None
        looked = [one.title for one in checks.steps if "fuse" in one.title.lower()]
        assert looked == [f"Look at the {one}" for one in wanted]


def test_nobody_is_told_to_solder_on_a_loose_fuse(guide: Guide) -> None:
    fuse = next(one.id for one in guide.parts if one.safety and one.safety.category == "fuse")

    def told(drawing: str, holder: str | None = "fuse_holder") -> list[str]:
        parts = tuple(
            one.model_copy(update={"drawn": only(Drawn, name=drawing, sizes={})})
            if one.id == fuse
            else one
            for one in guide.parts
        )
        if holder is not None:
            its = only(Drawn, name=holder, sizes={})
            parts += (parts[0].model_copy(update={"id": "its_holder", "drawn": its}),)
        changed = guide.model_copy(update={"parts": parts})
        return [
            fixed.wiring_words(changed, one)
            for one in guide.wiring
            if fuse in (one.left_part, one.right_part)
        ]

    for holder in ("fuse_holder", "fuse_clip", None):
        loose = told("cartridge_fuse", holder)
        assert loose
        for said in loose:
            if holder is None and "what gives the robot its power" in said:
                # Nobody makes that joint, so nothing more is said of it.
                continue
            assert "Solder nothing to the fuse itself." in said
            # A holder that the design does not have is not spoken of as if it were there.
            assert ("the design lists none to get" in said) is (holder is None)
            assert ("Once you have a holder, join" in said) is (holder is None)
    # One with wires of its own has no holder, and a holder is no fuse.
    for own in ("pigtail_fuse", "fuse_holder"):
        assert not any("Solder nothing" in said for said in told(own))
