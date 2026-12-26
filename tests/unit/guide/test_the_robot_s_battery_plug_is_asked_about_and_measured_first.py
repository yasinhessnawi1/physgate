"""The robot's battery plug has to go into the battery's, and is measured before it ever does.

A design named the XT60 half with two holes for a robot whose LiPo pack has the half with two holes
as well, and only a person saw it. A pack with any other plug was asked about by nobody. Its fuse
was recorded for alternating current alone. And a bridge of solder in that plug lies before the
fuse, where no check with the meter looked.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from guide_writer_rig import only
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _part
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import check, plugs, power
from physgate.build.guide.schema import (
    BatteryPlug,
    Count,
    DoStep,
    Drawn,
    Figure,
    Guide,
    Part,
    Resistance,
    Safety,
)
from physgate.build.guide.source import PERSON_TITLE
from physgate.build.guide.stops import questions, tells_of_power
from physgate.build.guide.writer.catalogue import CATALOGUE

PACK = ".physgate/find/electrical.pack.json"
LIPO = "Two-cell LiPo pack, 7.4 V"
XT60_OF_PINS = f"{LIPO}, AMASS XT60-M plug"
FUSE = ".physgate/find/electrical.fuse.json"
PLUG = ".physgate/find/electrical.plug.json"
XT60 = "Two-cell LiPo pack, 7.4 V, AMASS XT60-F plug"
STRONG = {"rated_current": (2, "A"), "interrupting_rating_dc": (1000, "A")}
GIVES = {"nominal_voltage": (7.4, "V"), "short_circuit_current": (300, "A")}


def _netlist(number: str | None, value: str) -> bytes:
    """The lamp's wiring with a plug on the battery's own two lines."""
    said = rig.LAMP.replace(
        "  )\n  (nets\n", rig.comp("J1", value, "Connector:Conn_01x02", number) + "  )\n  (nets\n"
    )
    for name, pin in (("/PACK", "1"), ("GND", "2")):
        at = f'(name "{name}")'
        assert said.count(at) == 1
        said = said.replace(at, f'{at}\n      (node (ref "J1") (pin "{pin}") (pintype "passive"))')
    return said.encode()


def _guide(
    tmp_path: Path,
    number: str | None = "XT60-M",
    *,
    value: str = "XT60",
    pack: str = XT60,
    gives: Mapping[str, tuple[float, str]] = GIVES,
    fuse: Mapping[str, tuple[float, str]] = STRONG,
    listed: tuple[str, ...] | None = None,
    joined: bool = True,
    also: Mapping[str, bytes] | None = None,
    fuse_number: str = "FUSE-2A",
) -> Guide:
    """The lamp with an XT60 half of ``number`` on the robot's side, or with none."""
    numbers = listed if listed is not None else () if number is None else (number,)
    changed: dict[str, bytes | None] = {
        PACK: rig.record(
            "electrical.pack", rig.offer("PACK-7V4", pack, ratings=rig.rated(**gives))
        ),
        FUSE: rig.record(
            "electrical.fuse", rig.offer("FUSE-2A", "Fuse 2 A", ratings=rig.rated(**fuse))
        ),
    }
    if joined:
        changed[rig.NETLIST] = _netlist(number, value)
    if numbers:
        offers = [rig.offer(one, "XT60 connector", maker="AMASS") for one in numbers]
        changed[PLUG] = rig.record("electrical.plug", *offers)
    changed.update(also or {})
    places = whole.places()
    for one in places["bought"]:
        if one["part"] == "FUSE-2A":
            one["part"] = fuse_number
    places["bought"] += [{"id": "half", "part": one} for one in numbers[:1]]
    script = (Say(answer=places), *list(_good().values())[1:])
    return _attempt(tmp_path, *script, changed=changed)[0].guide


def _asks(guide: Guide, title: str) -> str:
    return " ".join(one.text for one in guide.open_points if one.title == title)


def _titles(guide: Guide) -> list[str]:
    assert guide.wiring_checks is not None
    return [one.title for one in guide.wiring_checks.steps]


def test_the_writer_says_all_of_it_by_itself_and_not_because_a_checker_refused_it() -> None:
    """Of the draft alone: no rule of the checker has been asked yet."""
    changed: dict[str, bytes | None] = {
        PACK: rig.record("electrical.pack", rig.offer("PACK-7V4", XT60)),
        rig.NETLIST: _netlist("XT60-F", "XT60"),
        PLUG: rig.record("electrical.plug", rig.offer("XT60-F", "XT60 connector", maker="AMASS")),
        FUSE: rig.record("electrical.fuse", rig.offer("FUSE-2A", "Fuse 2 A")),
    }
    guide = _with_switch(_drafted(changed).guide)
    assert plugs.HOLD in _asks(guide, plugs.PLUG_TITLE)
    assert "does not record how much direct current" in _asks(guide, plugs.FUSE_TITLE)
    ours = [one for one in guide.wiring if plugs.of_the_plug(guide, one)]
    assert [{wire.start: wire.end for wire in one.wires} for one in ours] == [
        {"contact marked +": "/PACK", "contact marked \u2212": "GND"}
    ]
    steps = plugs.plug_steps(guide)
    assert steps
    assert all(one.stops and (one.text or "").startswith(plugs.PLUG_YET) for one in steps)
    assert _titles(guide).count(FIRST) == 1
    # Asked again of what it wrote, it says the same: a joint that waits gives no power.
    assert power.with_wiring(guide).wiring == guide.wiring


# -- the two plugs -------------------------------------------------------------------------------


@pytest.mark.parametrize("number", ["XT60-F", "XT60H-F"])
def test_a_robot_s_half_with_holes_like_the_battery_s_stops_the_battery(
    tmp_path: Path, number: str
) -> None:
    guide = _guide(tmp_path, number)
    assert plugs.joined(guide) == "same"
    said = _asks(guide, plugs.PLUG_TITLE)
    assert "If both have holes, or both have pins, they do not fit." in said
    assert "Never cut or strip the battery's own wires." in said
    assert f"{number} with two holes" in said
    assert "do not push one into the other" in said
    assert any("may be the same half of a pair" in one for one in questions(guide))
    # The battery is not plugged in on any page, though every step of the assembly holds.
    held = power.tests(whole.settled(guide))
    assert held is not None
    assert "may be the same half of a pair" in whole.why_it_stops(held)
    assert not any(one.title.startswith("Connect the battery") for one in held.steps)


@pytest.mark.parametrize("number", ["XT60-M", "XT60H-M"])
def test_a_robot_s_half_with_pins_goes_into_the_battery_s_and_nothing_is_asked(
    tmp_path: Path, number: str
) -> None:
    guide = _guide(tmp_path, number)
    assert plugs.joined(guide) == "fit"
    assert _asks(guide, plugs.PLUG_TITLE) == ""
    assert not plugs.plug_waits(guide)
    settled = whole.settled(guide)
    assert questions(settled) == ()
    held = power.tests(settled)
    assert held is not None
    assert any(one.title.startswith("Connect the battery") for one in held.steps)


@pytest.mark.parametrize(
    ("given", "says"),
    [
        ({"number": "AMASS XT60-M or XT60-F", "listed": ()}, "does not say which it gets"),
        ({"number": None, "listed": ("XT60-M", "XT60-F")}, "does not say which it gets"),
        ({"number": "PRT-10474"}, "does not say which half of a plug the robot gets"),
        ({"number": "XT60PW-M"}, "does not say which half of a plug the robot gets"),
        ({"number": None}, "does not say which half of a plug the robot gets"),
        ({"number": None, "joined": False}, "The design lists no plug for the robot"),
        ({"number": "XT60-M", "pack": LIPO}, "which plug the battery has"),
        # The name of the plug is of both halves, and no word for one of them decides it.
        ({"number": "XT60-M", "pack": f"{LIPO}, XT60 plug"}, "which plug the battery has"),
        ({"number": "XT60-M", "pack": f"{LIPO}, XT60-F plug"}, "which plug the battery has"),
        ({"number": "XT60-M", "pack": f"{LIPO}, XT60 plug with two pins"}, "which plug the"),
        ({"number": "XT60-M", "pack": f"{LIPO}, for an AMASS XT60-F plug"}, "which plug the"),
        ({"number": "XT60-M", "pack": f"{LIPO}, AMASS XT60-F plug, cut off"}, "which plug the"),
        ({"number": "XT60-M", "pack": f"{LIPO}, AMASS XT60-F plug (spare)"}, "which plug the"),
        ({"number": "XT60-M", "pack": f"{LIPO}, no leads, AMASS XT60-F plug"}, "which plug the"),
        (
            {"number": "XT60-M", "pack": f"{LIPO}, AMASS XT60-F plug, goes to AMASS XT60-M"},
            "which plug the battery has",
        ),
        # Half a record is none, whatever the plug is called.
        *(
            ({"number": None, "joined": False, "pack": f"{LIPO}, {plug}"}, "which plug the")
            for plug in ("XT30 plug", "XT90", "Deans T", "XT 60", "balance lead only", "no plug")
        ),
        ({"number": "XT30U-F", "value": "XT30", "pack": f"{LIPO}, XT30 plug"}, "which plug the"),
    ],
)
def test_where_the_records_do_not_tell_the_guide_asks_and_the_battery_waits(
    tmp_path: Path, given: dict[str, object], says: str
) -> None:
    guide = _guide(tmp_path, **given)  # type: ignore[arg-type]
    assert plugs.plug_waits(guide)
    said = _asks(guide, plugs.PLUG_TITLE)
    assert said.startswith(plugs.HOLD)
    assert plugs.LEADS in said
    assert says in said
    asked = questions(whole.settled(guide))
    assert any("the battery's plug and the robot's" in one for one in asked)
    held = power.tests(whole.settled(guide))
    assert held is not None
    assert held.steps[-1].stops
    assert not any(one.title.startswith("Connect the battery") for one in held.steps)
    assert _titles(guide).count(FIRST) == 1


@pytest.mark.parametrize(
    "pack", [f"{XT60_OF_PINS}", "Two-cell LiPo pack, 7.4 V, with an AMASS XT60H-M connector"]
)
def test_two_halves_with_pins_are_the_same_half(tmp_path: Path, pack: str) -> None:
    guide = _guide(tmp_path, "XT60-M", pack=pack)
    assert plugs.joined(guide) == "same"
    assert "with two pins. For the robot the design names XT60-M with two pins" in _asks(
        guide, plugs.PLUG_TITLE
    )


def test_a_number_of_another_maker_is_no_half_that_anyone_knows(tmp_path: Path) -> None:
    other = {PLUG: rig.record("electrical.plug", rig.offer("XT60-M", "XT60 connector"))}
    guide = _guide(tmp_path, "XT60-M", also=other)
    assert plugs.joined(guide) == "not_told"


def test_two_batteries_are_never_known_to_go_together_with_one_plug(tmp_path: Path) -> None:
    guide = _guide(tmp_path)
    assert plugs.joined(guide) == "fit"
    (pack,) = [one for one in guide.parts if one.safety and "battery" in one.safety.category]
    for more in (
        (pack.model_copy(update={"id": "second"}),),
        (pack.model_copy(update={"id": "third", "count": None}),),
    ):
        two = guide.model_copy(update={"parts": (*guide.parts, *more)})
        assert plugs.joined(two) == "not_told"
        assert plugs.weak_fuses(two.parts)
    many = pack.model_copy(update={"count": Count(value=2, unit="piece")})
    held = guide.model_copy(
        update={"parts": tuple(many if one == pack else one for one in guide.parts)}
    )
    assert plugs.joined(held) == "not_told"


def test_words_for_a_half_decide_nothing_for_shops_use_them_both_ways(
    tmp_path: Path,
) -> None:
    guide = _guide(tmp_path, "XT60-F", value="XT60 male", pack=f"{XT60}, male lead")
    assert plugs.joined(guide) == "same"


def test_a_fuse_whose_record_names_the_plug_is_not_taken_for_it(tmp_path: Path) -> None:
    named = {FUSE: rig.record(
        "electrical.fuse",
        rig.offer("FUSE-2A", "Fuse 2 A, for a lead with an XT60", ratings=rig.rated(**STRONG)),
    )}  # fmt: skip
    guide = _guide(tmp_path, "XT60-M", also=named)
    assert guide.battery_plug is not None
    assert plugs.joined(guide) == "fit"
    assert "XT60" in (guide.battery_plug.name or "")


def _holding(guide: Guide) -> Guide:
    """``guide`` with something for its cells to lie in."""
    holder = _part("box", "bought", name="Battery holder")
    return power.with_wiring(guide.model_copy(update={"parts": (*guide.parts, holder)}))


def test_cells_in_a_holder_have_no_plug_to_ask_about_and_a_pack_of_them_has(
    tmp_path: Path,
) -> None:
    guide = _guide(tmp_path)

    def held(category: str, drawing: str | None) -> Guide:
        def changed(one: Part) -> Part:
            if one.safety is None or "battery" not in one.safety.category:
                return one
            drawn = None if drawing is None else only(Drawn, name=drawing, sizes={})
            safety = one.safety.model_copy(update={"category": category})
            return one.model_copy(update={"safety": safety, "drawn": drawn})

        parts = tuple(map(changed, guide.parts))
        return power.with_wiring(guide.model_copy(update={"parts": parts, "battery_plug": None}))

    cells = _holding(held("battery", "round_cell"))
    assert plugs.joined(cells) == "cells"
    assert plugs.LEADS not in " ".join(one.text or "" for one in cells.wiring)
    assert CELLS in _titles(cells)
    # Round cells of lithium may be a pack, and what has no picture may be anything.
    for other in (held("lithium_battery", "round_cell"), held("battery", None)):
        assert plugs.joined(other) == "not_told"
        assert FIRST in _titles(other)


def test_nobody_solders_the_robot_s_plug_before_it_is_known_to_be_the_right_one(
    tmp_path: Path,
) -> None:
    guide = _guide(tmp_path, "XT60-F")
    steps = plugs.plug_steps(guide)
    assert steps
    for one in steps:
        assert one.stops
        assert (one.text or "").startswith(plugs.PLUG_YET)
        assert "Once that is settled, join" in (one.text or "")
    others = [one for one in guide.wiring if one not in steps]
    assert not any(plugs.PLUG_YET in (one.text or "") for one in others)
    # It is asked again of what was written already, and says the same.
    assert power.with_wiring(power.with_wiring(guide)).wiring == guide.wiring
    (tmp_path / "right").mkdir()
    right = _guide(tmp_path / "right", "XT60-M")
    # The plug is known. What waits still is the fuse, which only its words call one.
    waits = {one.id for one in plugs.plug_steps(right) if one.stops}
    assert waits <= {"wire_f1_joints"}


def test_what_lies_on_the_battery_s_own_line_waits_with_its_plug(tmp_path: Path) -> None:
    """The fuse is joined to that line too, and nobody knows yet what the line begins with.

    The board and the capacitor wait as well, but for another reason: nothing shows that they give
    no power.
    """
    guide = _guide(tmp_path, "XT60-F")
    named = {one.id for one in plugs.plug_steps(guide)}
    assert named == {"wire_j1_joints", "wire_f1_joints"}
    assert {one.id for one in guide.wiring if not one.stops} == set()
    # Beside the battery's own line, the plug's question is asked of nothing.
    others = [one for one in guide.wiring if one.id not in named]
    assert not any(plugs.PLUG_YET in (one.text or "") for one in others)


def test_nobody_is_told_to_do_anything_with_the_battery_s_own_wires(tmp_path: Path) -> None:
    for at, number in enumerate(("XT60-M", "XT60-F", None)):
        (tmp_path / str(at)).mkdir()
        guide = whole.settled(_guide(tmp_path / str(at), number))
        guide = power.with_wiring(guide)
        batteries = {one.id for one in guide.parts if one.safety and "bat" in one.safety.category}
        ours = [one for one in guide.wiring if one.left_part in batteries]
        assert ours
        for one in ours:
            assert plugs.LEADS in (one.text or "")
            assert ("that plug goes into the robot's own" in (one.text or "")) is (at == 0)
            assert "oin “" not in (one.text or "")
        held = power.tests(guide)
        assert held is not None
        said = " ".join(one.text for one in held.steps)
        for never in ("make the joints", "a clamp", "strip"):
            assert never not in said.replace("which makes the joints", "")


def test_a_contact_is_told_by_the_mark_on_the_part_and_not_by_its_number(tmp_path: Path) -> None:
    """KiCad's own drawing of the plug has minus on 1, and this design has plus there."""
    for at, turned in enumerate((False, True)):
        (tmp_path / str(at)).mkdir()
        net = _netlist("XT60-M", "XT60").decode()
        if turned:
            net = net.replace('(ref "J1") (pin "1")', '(ref "J1") (pin "9")')
            net = net.replace('(ref "J1") (pin "2")', '(ref "J1") (pin "1")')
            net = net.replace('(ref "J1") (pin "9")', '(ref "J1") (pin "2")')
        guide = _guide(tmp_path / str(at), also={rig.NETLIST: net.encode()})
        (step,) = [one for one in guide.wiring if plugs.of_the_plug(guide, one)]
        assert {one.start: one.end for one in step.wires} == {
            "contact marked +": "/PACK", "contact marked \u2212": "GND",
        }  # fmt: skip
        assert "Join the contact marked + to" in (step.text or "")
        assert _faults(guide) == ""
        swapped = tuple(
            one.model_copy(update={"end": {"/PACK": "GND", "GND": "/PACK"}[one.end]})
            for one in step.wires
        )
        plus, minus = step.wires
        bridged = (plus.model_copy(update={"end": "GND"}), minus)
        numbered = tuple(one.model_copy(update={"start": "1"}) for one in step.wires)
        for wires, why in (
            (swapped, "the wrong way round"),
            (bridged, "the wrong way round"),
            (numbered, "no mark"),
        ):
            changed = tuple(
                step.model_copy(update={"wires": wires}) if one == step else one
                for one in guide.wiring
            )
            assert why in _faults(guide.model_copy(update={"wiring": changed}))


def test_no_tip_of_the_meter_goes_into_the_plug_once_the_battery_is_in_it(tmp_path: Path) -> None:
    guide = whole.measured_at_the_board(power.with_wiring(whole.settled(_guide(tmp_path))))
    for net in guide.power_nets:
        assert "(J1)" not in (net.returns_at or "")
    assert guide.wiring_checks is not None
    title = "Hear that minus of the plug reaches \u201cGND\u201d"
    (hears,) = [one for one in guide.wiring_checks.steps if one.title == title]
    assert power.PERSON_SAYS_WHERE in hears.text, "no other place is known to give no power"
    assert hears.text.count("the contact marked \u2212") == 1, "it is held against another place"

    def said(**at: str) -> str:
        nets = tuple(one.model_copy(update=at) for one in guide.power_nets)
        held = guide.model_copy(update={"power_nets": nets})
        checks, tests = power.checks(held), power.tests(held)
        assert checks is not None
        assert tests is not None
        return " | ".join(one.title for one in (*checks.steps, *tests.steps))

    assert guide.battery_plug is not None
    there = f"the contact marked + of the {guide.battery_plug.name}"
    assert title in said()
    assert "Measure the supply" in said()
    # Where a line is found nowhere else, it is measured without power alone.
    for held in (said(at=there), said(returns_at=there)):
        assert "Listen for a short between" in held
        assert "Measure the supply" not in held
        assert "Leave the voltage to that person" in held
    # Against itself the plug would always sound: the person shows the other place.
    assert title in said(returns_at=there)


def test_a_plug_that_may_be_the_wrong_one_is_called_an_open_question(tmp_path: Path) -> None:
    guide = _guide(tmp_path, "XT60-F")
    said = guide.model_dump_json()
    assert "XT60 plug with two holes (J1)" not in said
    assert guide.battery_plug is not None
    assert guide.battery_plug.name == "Robot-side plug, still an open question (J1)"
    (row,) = [one for one in guide.shopping if "XT60-F" in one.name]
    assert (row.note or "").startswith("Do not buy it before the open point")
    (tmp_path / "right").mkdir()
    right = _guide(tmp_path / "right")
    assert "open question" not in right.model_dump_json()


def test_the_endings_and_the_pictures_agree() -> None:
    known = {n: e for (by, n), e in CATALOGUE.items() if by == "amass" and n.startswith("XT60")}
    assert set(known) == set(plugs.ENDINGS)
    for number, contacts in plugs.ENDINGS.items():
        assert known[number].drawing == {"holes": "xt60_holes", "pins": "xt60_socket"}[contacts]


# -- the fuse ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fuse", "gives", "says"),
    [
        ({"rated_current": (2, "A")}, GIVES, "does not record how much direct current"),
        *(
            ({"rated_current": (2, "A"), name: (1000, "A")}, GIVES, "does not say that it is of")
            for name in (
                "interrupting_current_125vac",
                "breaking_capacity",
                "breaking_capacity_250v",
                "breaking_capacity_ac250v",
                "breaking_capacity_alternating_current",
                "interrupting_rating_rms",
                "breaking_capacity_ac_dc",
                "breaking_capacity_dc_ac",
            )
        ),
        ({"rated_current": (2, "A"), "non_breaking_current_dc": (1000, "A")}, GIVES, "of direct"),
        (
            {"rated_current": (2, "A"), "breaking_capacity_dc": (15, "A")},
            GIVES,
            "can cut off 15 A, and that the battery gives 300 A when its two lines touch",
        ),
        ({**STRONG, "breaking_capacity_dc": (10, "A")}, GIVES, "can cut off 10 A, and that the"),
        *(
            (STRONG, {"nominal_voltage": (7.4, "V"), **gives}, "the battery's short-circuit")
            for gives in (
                {},
                {"max_charge_current": (5, "A")},
                {"max_continuous_discharge_current": (20, "A")},
                {"burst_discharge_current": (90, "A")},
                {"self_discharge_current": (0.001, "A")},
                {"min_short_circuit_current": (20, "A")},
                {"short_circuit_current_protection": (20, "A")},
            )
        ),
    ],
)
def test_a_fuse_that_no_record_shows_to_be_strong_enough_is_a_person_s_to_check(
    tmp_path: Path,
    fuse: Mapping[str, tuple[float, str]],
    gives: Mapping[str, tuple[float, str]],
    says: str,
) -> None:
    guide = _guide(tmp_path, fuse=fuse, gives=gives)
    said = _asks(guide, plugs.FUSE_TITLE)
    assert says in said
    assert "Ask someone who works with electronics whether the fuse 2 A may be used" in said
    assert any("cut off what the battery gives" in one for one in questions(guide))
    held = power.tests(whole.settled(guide))
    assert held is not None
    assert held.steps[-1].stops


@pytest.mark.parametrize(
    "fuse",
    [
        STRONG,
        {"rated_current": (2, "A"), "breaking_capacity_dc": (1.5, "kA")},
        {"rated_current": (2, "A"), "dc_breaking_capacity": (300, "A")},
        {**STRONG, "breaking_capacity_ac": (35, "A")},
    ],
)
def test_a_fuse_that_its_record_shows_to_be_strong_enough_asks_nothing(
    tmp_path: Path, fuse: Mapping[str, tuple[float, str]]
) -> None:
    guide = _guide(tmp_path, fuse=fuse)
    assert _asks(guide, plugs.FUSE_TITLE) == ""
    assert questions(whole.settled(guide)) == ()


def test_only_a_fuse_of_a_design_with_a_battery_is_asked_about() -> None:
    def safe(category: str, **more: object) -> Safety:
        return only(Safety, category=category, **{"breaks": None, "can_give": None, **more})

    fuse = _part("f", "bought", name="Fuse").model_copy(update={"safety": safe("fuse")})
    pack = _part("p", "bought", name="Pack").model_copy(
        update={
            "safety": safe("battery", can_give=Figure(value=5.0, unit="A")),
            "count": Count(value=1, unit="piece"),
        }
    )
    supply = pack.model_copy(update={"safety": safe("supply")})
    holder = fuse.model_copy(update={"id": "h", "drawn": only(Drawn, name="fuse_holder", sizes={})})
    assert plugs.weak_fuses([fuse, pack]) == (fuse,)
    # A supply that nobody has shown to be none is held to be a battery, and one by USB is not.
    assert plugs.weak_fuses([fuse, supply]) == (fuse,)
    usb = supply.model_copy(
        update={
            "name": "USB wall charger",
            "safety": safe("supply", rating=Figure(value=5.0, unit="V")),
        }
    )
    assert plugs.weak_fuses([fuse, usb]) == ()
    # A holder breaks nothing: the fuse in it does.
    assert plugs.weak_fuses([holder, pack]) == ()
    # What two packs give together is in no record, and neither is what an unknown one does.
    strong = fuse.model_copy(update={"safety": safe("fuse", breaks=Figure(value=10.0, unit="A"))})
    unknown = pack.model_copy(update={"safety": safe("lithium_battery")})
    assert plugs.weak_fuses([strong, pack]) == ()
    assert plugs.weak_fuses([strong, unknown]) == (strong,)
    assert plugs.weak_fuses([strong, pack, pack]) == (strong,)


def test_a_pack_without_a_fuse_is_asked_about_and_so_is_a_fuse_that_nothing_joins(
    tmp_path: Path,
) -> None:
    guide = _guide(tmp_path)
    assert not plugs.lacks_fuse(guide)
    (fuse,) = [one for one in guide.parts if one.safety and one.safety.category == "fuse"]
    without = guide.model_copy(
        update={
            "parts": tuple(one for one in guide.parts if one is not fuse),
            "wiring": tuple(
                one for one in guide.wiring if fuse.id not in (one.left_part, one.right_part)
            ),
        }
    )
    loose = guide.model_copy(
        update={"wiring": tuple(one for one in guide.wiring if one.left_part != fuse.id)}
    )
    holder = fuse.model_copy(update={"drawn": only(Drawn, name="fuse_holder", sizes={})})
    empty = guide.model_copy(
        update={"parts": tuple(holder if one is fuse else one for one in guide.parts)}
    )
    for lacks in (without, loose, empty):
        assert any("does not put a fuse between" in one for one in questions(whole.settled(lacks)))
        # Without the fuse nothing else of the guide may speak of it either.
        left = lacks.model_copy(update={"unplaced": (), "shopping": ()})
        assert "says that nothing cuts the battery off" in _faults(left)


def test_what_is_joined_to_the_battery_before_its_fuse_is_asked_about(tmp_path: Path) -> None:
    guide = _guide(tmp_path)
    board = next(one for one in guide.wiring if one.id == "wire_c1_joints")
    before = board.model_copy(
        update={
            "id": "before",
            "wires": (board.wires[0].model_copy(update={"end": "/PACK"}),),
        }
    )
    held = guide.model_copy(update={"wiring": (*guide.wiring, before)})
    assert plugs.lacks_fuse(held)
    part = next(one for one in guide.parts if one.id == board.left_part)

    def through(ohm: float) -> bool:
        drawn = only(Drawn, name="resistor", resistance=Resistance(value=ohm, unit="ohm"))
        parts = tuple(
            one.model_copy(update={"drawn": drawn}) if one is part else one for one in guide.parts
        )
        return plugs.lacks_fuse(held.model_copy(update={"parts": parts}))

    # A measuring wire through a big resistor carries nothing, and a small one lets it all by.
    assert not through(20_000)
    assert through(10)


def test_lines_with_power_that_nothing_is_recorded_to_feed_are_asked_about(tmp_path: Path) -> None:
    guide = _guide(tmp_path)
    assert not plugs.lacks_source(guide)
    parts = tuple(one for one in guide.parts if not (one.safety and "bat" in one.safety.category))
    fed = guide.model_copy(update={"parts": parts, "battery_plug": None})
    assert any("does not say what gives it" in one for one in plugs.asked(fed))


# -- the meter -----------------------------------------------------------------------------------

FIRST = "Listen for a short at the robot's own battery plug"
CELLS = "Listen for a short where the holder of the cells is joined"


def _with_switch(guide: Guide) -> Guide:
    """``guide`` with a power switch, and its wiring's words and checks written for it."""
    board = guide.parts[0].model_copy(
        update={
            "id": "switch", "name": "Power switch", "safety": only(Safety, category="none"),
            "drawn": only(Drawn, name="slide_switch_board", sizes={}),
        }
    )  # fmt: skip
    return power.with_wiring(guide.model_copy(update={"parts": (*guide.parts, board)}))


@pytest.mark.parametrize("value", ["XT60", "JST lead"])
def test_the_meter_listens_at_the_robot_s_own_battery_plug_with_the_switch_off(
    tmp_path: Path, value: str
) -> None:
    guide = _with_switch(_guide(tmp_path, "XT60-M" if value == "XT60" else None, value=value))
    titles = _titles(guide)
    assert titles.count(FIRST) == 1
    assert titles.index("Set the multimeter to its sound") < titles.index(FIRST)
    assert titles.index(FIRST) < titles.index(PERSON_TITLE)
    assert guide.wiring_checks is not None
    first = guide.wiring_checks.steps[titles.index(FIRST)]
    assert guide.battery_plug is not None
    assert f"\u201c{guide.battery_plug.name}\u201d" in first.text
    marks = value == "XT60"
    for part in (
        "the battery is unplugged", "the fuse is in", "power switch is off",
        f"red tip on the {'contact marked +' if marks else 'plus contact'} of the robot's own",
        f"black tip on its {'contact marked \u2212' if marks else 'minus contact'}.",
        "comes after this plug",
    ):  # fmt: skip
        assert part in first.text
    assert (first.right_when or "").startswith("The multimeter is silent.")
    assert "never plug the battery in" in (first.warning or "")
    # A switch that a battery has to close stays open for a meter, so no check puts it on.
    said = " ".join(one.text for one in guide.wiring_checks.steps)
    assert "switch on" not in said
    assert "switch the other way" not in " ".join(titles)


def test_a_plug_that_is_in_no_picture_is_measured_all_the_same(tmp_path: Path) -> None:
    guide = _guide(tmp_path, None, joined=False)
    assert guide.battery_plug is not None
    assert guide.battery_plug.name is None
    assert _titles(guide).count(FIRST) == 1
    assert guide.wiring_checks is not None
    said = guide.wiring_checks.steps[_titles(guide).index(FIRST)].text
    assert said.startswith(plugs.ONCE_SETTLED)
    # Without a line to check, the multimeter is still set to its sound first.
    alone = power.with_wiring(guide.model_copy(update={"power_nets": ()}))
    assert "Set the multimeter to its sound" in _titles(alone)
    assert _titles(alone).index("Set the multimeter to its sound") < _titles(alone).index(FIRST)


def _faults(guide: Guide) -> str:
    return " ".join(check._stops(guide))


def _without(guide: Guide, title: str) -> Guide:
    assert guide.wiring_checks is not None
    steps = tuple(one for one in guide.wiring_checks.steps if one.title != title)
    lists = guide.wiring_checks.model_copy(update={"steps": steps})
    return guide.model_copy(update={"wiring_checks": lists})


def test_the_checker_refuses_a_guide_without_the_check_at_the_plug(tmp_path: Path) -> None:
    guide = _guide(tmp_path)
    assert _faults(guide) == ""
    assert f"lack this one, word for word: {FIRST}" in _faults(_without(guide, FIRST))
    bare = guide.model_copy(update={"wiring_checks": None})
    assert f"lack this one, word for word: {FIRST}" in _faults(bare)
    # Other words, and one after the line that stops, are none.
    assert guide.wiring_checks is not None
    steps = list(guide.wiring_checks.steps)
    at = _titles(guide).index(FIRST)

    def told(changed: list[DoStep]) -> str:
        assert guide.wiring_checks is not None
        held = guide.wiring_checks.model_copy(update={"steps": tuple(changed)})
        return _faults(guide.model_copy(update={"wiring_checks": held}))

    soft = steps[at].model_copy(update={"text": "Hold the tips there."})
    assert "word for word" in told([*steps[:at], soft, *steps[at + 1 :]])
    mild = steps[at].model_copy(update={"warning": None})
    assert "word for word" in told([*steps[:at], mild, *steps[at + 1 :]])
    assert "word for word" in told([*steps[:at], *steps[at + 1 :], steps[at]])
    early = steps[0].model_copy(update={"id": "early", "title": "Stop here", "stops": True})
    assert "word for word" in told([early, *steps]), "nobody reads on after a stop"


def test_the_checker_refuses_a_guide_that_does_not_ask_about_the_plug(tmp_path: Path) -> None:
    guide = _guide(tmp_path, "XT60-F")
    assert _faults(guide) == ""
    points = tuple(one for one in guide.open_points if one.title != plugs.PLUG_TITLE)
    assert "no open point asks which plug" in _faults(
        guide.model_copy(update={"open_points": points})
    )
    empty = guide.open_points[0].model_copy(
        update={"title": plugs.PLUG_TITLE, "text": "Look at them."}
    )
    assert "no open point asks which plug" in _faults(
        guide.model_copy(update={"open_points": (*points, empty)})
    )
    wiring = tuple(
        one.model_copy(update={"stops": False}) if one in plugs.plug_steps(guide) else one
        for one in guide.wiring
    )
    assert "joins something on the battery's side, and does not say that it waits" in _faults(
        guide.model_copy(update={"wiring": wiring})
    )


def test_a_guide_is_never_believed_that_the_two_fit_without_both_numbers(tmp_path: Path) -> None:
    """Whether they fit is worked out again: a guide that only says so says nothing."""
    guide = _guide(tmp_path)
    assert _faults(guide) == ""

    def said(plug: BatteryPlug | None, *drawn: str) -> str:
        more = tuple(_part(f"d{n}", "bought", one, name="B") for n, one in enumerate(drawn))
        return _faults(
            guide.model_copy(update={"parts": (*guide.parts, *more), "battery_plug": plug})
        )

    fits = BatteryPlug(name="Plug (J1)", pack="XT60-F", robot="XT60-M")
    asks = "no open point asks which plug"
    for lacks in ({"pack": None}, {"robot": None}, {"name": None}, {"robot": "XT60H-F"}):
        assert asks in said(fits.model_copy(update=lacks))
    assert asks in said(None)
    # The parts alone say so too, whatever the shopping list has.
    assert plugs.joined_by(guide.parts, None) == "not_told"
    # A picture of the other half gives the lie to it.
    assert asks in said(guide.battery_plug, "xt60_holes")
    assert asks not in said(guide.battery_plug, "xt60_socket")


def test_the_checker_refuses_a_guide_that_does_not_ask_about_a_weak_fuse(tmp_path: Path) -> None:
    guide = _guide(tmp_path, fuse={"rated_current": (2, "A")})
    assert _faults(guide) == ""
    points = tuple(one for one in guide.open_points if one.title != plugs.FUSE_TITLE)
    assert "a person must check the fuse" in _faults(
        guide.model_copy(update={"open_points": points})
    )


def test_no_new_sentence_tells_of_power_or_has_a_dash_or_a_semicolon(tmp_path: Path) -> None:
    said: list[str] = []
    for at, (number, fuse) in enumerate(
        (n, f) for n in ("XT60-F", "XT60-M", None) for f in (STRONG, {"rated_current": (2, "A")})
    ):
        (tmp_path / str(at)).mkdir()
        guide = _with_switch(_guide(tmp_path / str(at), number, fuse=fuse))
        said += [one.text for one in guide.open_points if one.title in (
            plugs.PLUG_TITLE, plugs.FUSE_TITLE,
        )]  # fmt: skip
        said += plugs.asked(guide)
        said += [
            line
            for one in [plugs.plug_check(guide)]
            if one is not None
            for line in (one.title, one.text, one.right, one.warning)
        ]
    said += [plugs.PLUG_YET, power.KEEP_UNSURE_PLUG]
    assert not [one for one in said if tells_of_power(one)]
    assert not [one for one in said if "\u2014" in one or "\u2013" in one or ";" in one]
