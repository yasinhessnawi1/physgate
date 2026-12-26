"""A loose fuse has two ends and no legs, and goes into a holder: without one its joints wait.

A guide spoke of the legs of a glass fuse, told its reader to join wires to them and to solder
nothing to the fuse, and never said that the design lists nothing for the fuse to go into.
"""

from __future__ import annotations

from pathlib import Path

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from guide_writer_rig import only
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _part
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import GIVES, PACK, XT60
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import _guide as _strong

from physgate.build.guide import check, power
from physgate.build.guide.power import NO_HOLDER_YET, NO_SOLDER
from physgate.build.guide.said import pin_said
from physgate.build.guide.schema import Drawn, Guide
from physgate.build.guide.source import PERSON_TITLE
from physgate.build.guide.stops import bare_fuses, is_question, questions
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.joints import Held

RECORD = ".physgate/find/electrical.fuse.json"


def _of(tmp_path: Path, said: str) -> Guide:
    """The lamp with a fuse that has a picture of its own: a cartridge of 5 x 20 mm."""
    rated = rig.rated(rated_current=(1.5, "A"), interrupting_rating_dc=(1000, "A"))
    offer = rig.offer("TCC-1.5A", said, maker="Optifuse", ratings=rated)
    can = "Aluminium electrolytic 330 uF 16 V, 8 x 11.5 mm"
    capacitor = rig.offer("UVR1C331MPD", can, maker="Nichicon")
    changed: dict[str, bytes | None] = {
        rig.NETLIST: rig.LAMP.replace("Maker FUSE-2A (fast)", "TCC-1.5A")
        .replace('"2 A"', '"1.5 A"')
        .replace('"CAP-100"', '"UVR1C331MPD"')
        .encode(),
        ".physgate/find/electrical.cap.json": rig.record("electrical.cap", capacitor),
        RECORD: rig.record("electrical.fuse", offer),
        # Nothing but the holder is open of this fuse: it is strong enough for the pack.
        PACK: rig.record(
            "electrical.pack", rig.offer("PACK-7V4", XT60, ratings=rig.rated(**GIVES))
        ),
    }
    places = whole.places()
    (fuse,) = [one for one in places["bought"] if one["part"] == "FUSE-2A"]
    fuse["part"] = "TCC-1.5A"
    for one in places["bought"]:
        one["part"] = "UVR1C331MPD" if one["part"] == "CAP-100" else one["part"]
    script = (Say(answer=places), *list(_good().values())[1:])
    return _attempt(tmp_path, *script, changed=changed)[0].guide


@pytest.fixture(name="guide")
def _guide(tmp_path: Path) -> Guide:
    return _of(tmp_path, "Fuse 1.5 A ceramic 5x20 mm")


def _fuse(guide: Guide) -> str:
    (name,) = bare_fuses(guide.parts)
    return name


def _with_holder(guide: Guide, drawing: str = "fuse_holder") -> Guide:
    holder = next(one for one in guide.parts if one.id == _fuse(guide)).model_copy(
        update={"id": "holder", "name": "Holder", "drawn": only(Drawn, name=drawing, sizes={})}
    )
    return guide.model_copy(update={"parts": (*guide.parts, holder)})


def test_which_fuse_has_no_holder_is_read_from_the_lists() -> None:
    fuse = _part("f", "bought", "cartridge_fuse", category="fuse", name="Fuse for a fuse holder")
    # What a fuse is called holds nothing.
    assert bare_fuses([fuse]) == {"f"}
    for drawing in ("fuse_holder", "fuse_clip"):
        assert bare_fuses([fuse, _part("h", "bought", drawing)]) == frozenset()
    assert bare_fuses([fuse, _part("h", "bought", name="Inline fuse holder")]) == frozenset()
    assert bare_fuses([fuse, _part("h", "bought", name="Battery holder")]) == {"f"}
    assert bare_fuses([_part("f", "bought", "pigtail_fuse", category="fuse")]) == frozenset()


def test_a_loose_fuse_has_ends_and_no_legs(guide: Guide) -> None:
    said = [
        *(line.text or "" for line in guide.wiring),
        *(step.text for step in guide.wiring_checks.steps),  # type: ignore[union-attr]
        *(wire.start for line in guide.wiring for wire in line.wires),
        *(wire.end for line in guide.wiring for wire in line.wires),
    ]
    ends = [one for one in said if "end 1" in one or "end 2" in one]
    assert ends
    assert not any("leg 1 of the fuse" in one or "leg 2 of the fuse" in one for one in said)
    for line in guide.wiring:
        for part, pins in (
            (line.left_part, [one.start for one in line.wires]),
            (line.right_part, [one.end for one in line.wires]),
        ):
            if part == _fuse(guide):
                assert all(one.startswith("end ") for one in pins)
    assert pin_said("end 1") == "end 1"


def test_the_design_gets_an_open_point_for_the_holder(tmp_path: Path, guide: Guide) -> None:
    # Behind nothing but the stop for the person who looks first.
    ours = [one.title.startswith("Fuse holder") for one in guide.open_points[:3]]
    assert ours == [False, True, False]
    assert guide.open_points[0].title == PERSON_TITLE
    point = guide.open_points[1]
    assert "The design lists no holder." in point.text
    assert "speaks of a holder" not in point.text
    assert point.source.kind == "run"
    (tmp_path / "other").mkdir()
    other = _of(tmp_path / "other", "Fuse 1.5 A ceramic 5x20 mm, in an inline 5x20 mm holder")
    (point,) = [one for one in other.open_points if one.title.startswith("Fuse holder")]
    assert "Its record speaks of a holder" in point.text


def test_the_step_that_brings_it_stops_and_asks_which_holder(guide: Guide) -> None:
    asking = [one for one in guide.assembly if any("which holder" in line for line in one.text)]
    assert len(asking) == 1
    step = asking[0]
    assert step.stops
    asked = next(line for line in step.text if "which holder" in line)
    assert is_question(asked)
    assert "and where that is fixed" in asked
    assert NO_SOLDER in asked
    assert not any("into the" in line and "fuse" in line for line in step.text)
    assert any("holder" in one for one in questions(guide))


def test_one_that_has_a_place_stops_its_step_too() -> None:
    fuse = _part("f", "bought", "cartridge_fuse", category="fuse", name="Fuse")
    said = fixed.step_words({"f": fuse}, {"f1": "f"}, (), [], Held(), bare={"f"})
    assert said.stops
    assert "which holder to get for the fuse, before you go on" in said.text[0]
    assert not fixed.step_words({"f": fuse}, {"f1": "f"}, (), [], Held()).stops


def test_a_step_that_brings_no_more_than_the_fuse_is_named_for_its_question() -> None:
    fuse = _part("f", "bought", "cartridge_fuse", category="fuse", name="Fuse")
    pack = _part("p", "bought", name="Clamp")
    alone = fixed.step_words({"f": fuse}, {}, (), [fuse], Held(), bare={"f"})
    assert alone.title == "Ask which holder to get for the fuse"
    both = fixed.step_words({"f": fuse, "p": pack}, {}, (), [fuse, pack], Held(), bare={"f"})
    assert both.title.startswith("Ask where to put ")


def test_the_joints_to_it_wait_for_a_holder(guide: Guide) -> None:
    name = _fuse(guide)
    joints = [one for one in guide.wiring if name in (one.left_part, one.right_part)]
    assert joints
    battery = {one.id for one in guide.parts if one.safety and "battery" in one.safety.category}
    for one in joints:
        assert one.stops
        assert "Do not make this joint" in (one.text or "")
        if not battery & {one.left_part, one.right_part}:
            assert (one.text or "").startswith(NO_HOLDER_YET)
            assert "Once you have a holder, join end" in (one.text or "")
    # It is asked again of what was written already, and says the same.
    again = power.with_wiring(power.with_wiring(guide))
    assert again.wiring == guide.wiring
    # With a holder they are joints as all others.
    held = power.with_wiring(_with_holder(guide))
    for one in held.wiring:
        if name in (one.left_part, one.right_part) and not battery & {
            one.left_part,
            one.right_part,
        }:
            assert "The wires go to its holder." in (one.text or "")
            assert NO_HOLDER_YET not in (one.text or "")


def test_a_joint_to_a_fuse_is_marked_as_one_that_waits_and_no_other_is(tmp_path: Path) -> None:
    """Of the words alone: here no rule of the checker has been asked yet."""
    lamp = _strong(tmp_path)
    fuse = next(one for one in lamp.parts if one.safety and one.safety.category == "fuse")
    loose = fuse.model_copy(update={"drawn": only(Drawn, name="cartridge_fuse", sizes={})})
    parts = tuple(loose if one.id == fuse.id else one for one in lamp.parts)
    leads = fuse.model_copy(update={"drawn": only(Drawn, name="pigtail_fuse", sizes={})})
    known = tuple(leads if one.id == fuse.id else one for one in lamp.parts)
    soldered = power.with_wiring(lamp.model_copy(update={"parts": known}))
    before = {one.id: one.stops for one in soldered.wiring}
    after = power.with_wiring(lamp.model_copy(update={"parts": parts})).wiring
    waits = {one.id for one in after if one.stops and not before[one.id]}
    assert waits == {
        one.id for one in after if fuse.id in (one.left_part, one.right_part) and not before[one.id]
    }
    assert waits


def test_the_checks_with_the_meter_wait_for_the_holder_and_use_another_end(guide: Guide) -> None:
    assert guide.wiring_checks is not None
    titles = [one.title for one in guide.wiring_checks.steps]
    look = next(n for n, one in enumerate(titles) if one.startswith("Look at the fuse"))
    said = guide.wiring_checks.steps[look]
    assert "once you have that holder" in said.text
    assert "see that the fuse is in its place" not in said.text
    assert look < titles.index("Set the multimeter to its sound")
    # Its second end is on a line that has other pins, so no tip is held on the fuse there.
    (net,) = [one for one in guide.power_nets if one.name == "+5V"]
    assert "fuse" not in (net.at or "")
    held = power.checks(_with_holder(guide))
    assert held is not None
    assert "see that the fuse is in its place" in held.steps[look].text


def test_the_checker_refuses_a_guide_that_forgets_the_holder(guide: Guide) -> None:
    assert check._stops(guide) == []
    name = _fuse(guide)
    wiring = tuple(
        one.model_copy(update={"stops": False}) if name in (one.left_part, one.right_part) else one
        for one in guide.wiring
    )
    wrong = " ".join(check._stops(guide.model_copy(update={"wiring": wiring})))
    assert "joins a loose fuse that has no holder, and does not say that it waits" in wrong
    first = guide.instances[0]
    comes = first.model_copy(update={"id": "fuse_1", "part": name})
    move = guide.assembly[0].arrivals[0].model_copy(update={"instances": ("fuse_1",)})
    step = guide.assembly[0].model_copy(
        update={"arrivals": (move,), "text": ("Lay it down.",), "stops": False}
    )
    placed = guide.model_copy(
        update={"instances": (*guide.instances, comes), "unplaced": (), "assembly": (step,)}
    )
    assert f"the design lists no holder for {name}" in " ".join(check._stops(placed))
