"""The robot's battery plug has to go into the battery's, and is measured before it ever does.

A design named the XT60 half with two holes for a robot whose LiPo pack has the half with two holes
as well, and only a person saw it. Its fuse was recorded for alternating current alone. And a
bridge of solder in that plug lies before the fuse, where no check with the meter looked.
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

from physgate.build.guide import check, plugs
from physgate.build.guide.schema import (
    BatteryPlug,
    Drawn,
    Figure,
    Guide,
    OpenPoint,
    Safety,
    WiringStep,
)
from physgate.build.guide.stops import questions, tells_of_power
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.battery import ENDINGS
from physgate.build.guide.writer.catalogue import CATALOGUE

PACK = ".physgate/find/electrical.pack.json"
FUSE = ".physgate/find/electrical.fuse.json"
PLUG = ".physgate/find/electrical.plug.json"
XT60 = "Two-cell LiPo pack, 7.4 V, XT60 plug"
STRONG = {"rated_current": (2, "A"), "interrupting_rating_dc": (1000, "A")}
GIVES = {"nominal_voltage": (7.4, "V"), "max_continuous_discharge_current": (20, "A")}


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
    assert "does not record how much current" in _asks(guide, plugs.FUSE_TITLE)
    steps = plugs.plug_steps(guide)
    assert steps
    assert all(one.stops and (one.text or "").startswith(plugs.PLUG_YET) for one in steps)
    titles = _titles(guide)
    assert {FIRST, AGAIN} <= set(titles)
    assert titles.index(FIRST) + 1 == titles.index(AGAIN)


# -- the two plugs -------------------------------------------------------------------------------


@pytest.mark.parametrize("number", ["XT60-F", "XT60H-F"])
def test_a_robot_s_half_with_holes_like_the_battery_s_stops_the_battery(
    tmp_path: Path, number: str
) -> None:
    guide = _guide(tmp_path, number)
    assert guide.battery_plug is not None
    assert guide.battery_plug.halves == "same"
    said = _asks(guide, plugs.PLUG_TITLE)
    assert said.startswith(
        "Hold the two plugs together. Both have holes, or both have pins: they do not fit."
    )
    assert f"{number} with two holes" in said
    assert "do not push one into the other" in said
    assert any("may be the same half of a pair" in one for one in questions(guide))
    # The battery is not plugged in on any page, though every step of the assembly holds.
    held = fixed.tests(whole.settled(guide))
    assert held is not None
    assert held.steps[-1].stops
    assert "may be the same half of a pair" in held.steps[-1].text
    assert not any(one.title.startswith("Connect the battery") for one in held.steps)


@pytest.mark.parametrize("number", ["XT60-M", "XT60H-M"])
def test_a_robot_s_half_with_pins_goes_into_the_battery_s_and_nothing_is_asked(
    tmp_path: Path, number: str
) -> None:
    guide = _guide(tmp_path, number)
    assert guide.battery_plug is not None
    assert guide.battery_plug.halves == "fit"
    assert _asks(guide, plugs.PLUG_TITLE) == ""
    assert not plugs.plug_waits(guide)
    settled = whole.settled(guide)
    assert questions(settled) == ()
    held = fixed.tests(settled)
    assert held is not None
    assert any(one.title.startswith("Connect the battery") for one in held.steps)


@pytest.mark.parametrize(
    ("given", "says"),
    [
        ({"number": "AMASS XT60-M or XT60-F", "listed": ()}, "does not say which it gets"),
        ({"number": None, "listed": ("XT60-M", "XT60-F")}, "does not say which it gets"),
        ({"number": "PRT-10474"}, "does not say which half of the pair the robot gets"),
        ({"number": "XT60PW-M"}, "does not say which half of the pair the robot gets"),
        ({"number": None}, "does not say which half of the pair the robot gets"),
        ({"number": None, "joined": False}, "the design lists no plug for the robot"),
        ({"number": "XT60-F", "pack": "Two-cell LiPo pack, 7.4 V"}, "which plug the battery has"),
        ({"number": "XT60-M", "pack": "Two-cell LiPo pack, 7.4 V"}, "which plug the battery has"),
    ],
)
def test_where_the_records_do_not_tell_the_guide_asks_and_the_battery_waits(
    tmp_path: Path, given: dict[str, object], says: str
) -> None:
    guide = _guide(tmp_path, **given)  # type: ignore[arg-type]
    assert guide.battery_plug is not None
    assert guide.battery_plug.halves == "not_told"
    said = _asks(guide, plugs.PLUG_TITLE)
    assert said.startswith(plugs.HOLD)
    assert says in said
    assert any("does not say whether the battery's plug" in one for one in questions(guide))


def test_words_for_a_half_decide_nothing_for_shops_use_them_both_ways(tmp_path: Path) -> None:
    guide = _guide(tmp_path, "XT60-F", value="XT60 male", pack=f"{XT60}, male lead")
    assert guide.battery_plug is not None
    assert guide.battery_plug.halves == "same"


def test_a_fuse_whose_record_names_the_plug_is_not_taken_for_it(tmp_path: Path) -> None:
    named = {FUSE: rig.record(
        "electrical.fuse",
        rig.offer("FUSE-2A", "Fuse 2 A, for a lead with an XT60", ratings=rig.rated(**STRONG)),
    )}  # fmt: skip
    guide = _guide(tmp_path, "XT60-M", also=named)
    assert guide.battery_plug is not None
    assert guide.battery_plug.halves == "fit"
    assert "XT60" in (guide.battery_plug.name or "")


def test_a_battery_with_another_plug_is_not_asked_about(tmp_path: Path) -> None:
    guide = _guide(tmp_path, None, value="JST lead", pack="Two-cell LiPo pack, 7.4 V")
    assert guide.battery_plug is not None
    assert guide.battery_plug.halves is None
    assert _asks(guide, plugs.PLUG_TITLE) == ""
    (tmp_path / "plain").mkdir()
    lamp = _attempt(tmp_path / "plain", *_good().values())[0].guide
    assert lamp.battery_plug is None


def test_nobody_solders_the_robot_s_plug_before_it_is_known_to_be_the_right_one(
    tmp_path: Path,
) -> None:
    guide = _guide(tmp_path, "XT60-F")
    steps = plugs.plug_steps(guide)
    assert steps
    for one in steps:
        assert one.stops
        assert (one.text or "").startswith(plugs.PLUG_YET)
        assert "Once you have the right plug, join" in (one.text or "")
    others = [one for one in guide.wiring if one not in steps]
    assert not any(plugs.HOLD in (one.text or "") for one in others)
    # It is asked again of what was written already, and says the same.
    assert fixed.with_wiring(fixed.with_wiring(guide)).wiring == guide.wiring
    (tmp_path / "right").mkdir()
    right = _guide(tmp_path / "right", "XT60-M")
    assert not any(one.stops for one in plugs.plug_steps(right))


def test_the_words_at_the_battery_s_own_picture_do_not_say_that_the_plugs_go_together() -> None:
    parts = (
        _part("pack", "bought", "lipo_2s_xt60", category="lithium_battery", name="Pack"),
        _part("half", "bought", "xt60_holes", name="Plug"),
    )
    step = only(
        WiringStep, id="w", left="Pack (BT1)", right="The shared joints", left_part="pack",
        right_part=None, wires=(), text=None, stops=True,
    )  # fmt: skip
    for halves, sure in (("fit", True), ("same", False), ("not_told", False)):
        guide = only(
            Guide, parts=parts, wiring=(step,), assembly=(), unwired=(), power_nets=(),
            found_after=(), shopping=(),
            battery_plug=only(BatteryPlug, name="Plug (J1)", halves=halves),
        )  # fmt: skip
        said = fixed.wiring_words(guide, step)
        assert ("that plug goes into the robot's own" in said) is sure
        assert "Never cut the plug off" in said


def test_the_endings_and_the_pictures_agree() -> None:
    known = {n: e for (by, n), e in CATALOGUE.items() if by == "amass" and n.startswith("XT60")}
    assert set(known) == set(ENDINGS)
    for number, contacts in ENDINGS.items():
        assert known[number].drawing == {"holes": "xt60_holes", "pins": "xt60_socket"}[contacts]


# -- the fuse ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fuse", "gives", "says"),
    [
        (
            {"rated_current": (2, "A")},
            GIVES,
            "does not record how much current the fuse 2 A can cut",
        ),
        (
            {"rated_current": (2, "A"), "interrupting_current_125vac": (10000, "A")},
            GIVES,
            "for alternating current only",
        ),
        (
            {"rated_current": (2, "A"), "breaking_capacity": (15, "A")},
            GIVES,
            "can cut off 15 A, and that the battery can give 20 A",
        ),
        (
            {**STRONG, "breaking_capacity_dc": (10, "A")},
            GIVES,
            "can cut off 10 A, and that the battery can give 20 A",
        ),
        (STRONG, {"nominal_voltage": (7.4, "V")}, "not how much the battery can give"),
        (
            STRONG,
            {"nominal_voltage": (7.4, "V"), "max_charge_current": (5, "A")},
            "not how much the battery can give",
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
    held = fixed.tests(whole.settled(guide))
    assert held is not None
    assert held.steps[-1].stops


@pytest.mark.parametrize(
    "fuse",
    [
        STRONG,
        {"rated_current": (2, "A"), "breaking_capacity": (1.5, "kA")},
        {"rated_current": (2, "A"), "breaking_capacity": (20, "A")},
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
        update={"safety": safe("battery", can_give=Figure(value=5.0, unit="A"))}
    )
    supply = pack.model_copy(update={"safety": safe("supply")})
    holder = fuse.model_copy(update={"id": "h", "drawn": only(Drawn, name="fuse_holder", sizes={})})
    assert plugs.weak_fuses([fuse, pack]) == (fuse,)
    assert plugs.weak_fuses([fuse, supply]) == ()
    # A holder breaks nothing: the fuse in it does.
    assert plugs.weak_fuses([holder, pack]) == ()
    # Of two packs the stronger counts, and one that nobody knows makes it unknown.
    strong = fuse.model_copy(update={"safety": safe("fuse", breaks=Figure(value=10.0, unit="A"))})
    bigger = pack.model_copy(
        update={"safety": safe("lithium_battery", can_give=Figure(value=50.0, unit="A"))}
    )
    unknown = pack.model_copy(update={"safety": safe("lithium_battery")})
    assert plugs.weak_fuses([strong, pack]) == ()
    assert plugs.weak_fuses([strong, pack, bigger]) == (strong,)
    assert plugs.weak_fuses([strong, pack, unknown]) == (strong,)


# -- the meter -----------------------------------------------------------------------------------

FIRST = "Listen for a short at the robot's own battery plug"
AGAIN = "Listen at the same plug again, with the switch the other way"


def _with_switch(guide: Guide) -> Guide:
    """``guide`` with a power switch, and its wiring's words and checks written for it."""
    board = guide.parts[0].model_copy(
        update={
            "id": "switch", "name": "Power switch", "safety": only(Safety, category="none"),
            "drawn": only(Drawn, name="slide_switch_board", sizes={}),
        }
    )  # fmt: skip
    return fixed.with_wiring(guide.model_copy(update={"parts": (*guide.parts, board)}))


@pytest.mark.parametrize("value", ["XT60", "JST lead"])
def test_the_meter_listens_at_the_robot_s_own_battery_plug_and_again_with_the_switch_on(
    tmp_path: Path, value: str
) -> None:
    plain = _guide(tmp_path, "XT60-M" if value == "XT60" else None, value=value)
    assert _titles(plain).count(FIRST) == 1
    assert AGAIN not in _titles(plain), "it has no switch that the guide knows"
    guide = _with_switch(plain)
    titles = _titles(guide)
    assert titles.index(FIRST) + 1 == titles.index(AGAIN)
    assert titles.index("Set the multimeter to its sound") < titles.index(FIRST)
    assert titles.index(AGAIN) < titles.index("Leave the battery out")
    assert guide.wiring_checks is not None
    first, again = guide.wiring_checks.steps[titles.index(FIRST) :][:2]
    assert guide.battery_plug is not None
    assert f"\u201c{guide.battery_plug.name}\u201d" in first.text
    for part in (
        "the battery is unplugged", "the fuse is in", "power switch is off",
        "red tip on the plus contact", "black tip on its minus contact", "comes after this plug",
    ):  # fmt: skip
        assert part in first.text
    assert "still unplugged" in again.text
    assert plugs.DEAD_SWITCH in again.text
    assert again.text.endswith("Then put the switch back to off.")
    for one in (first, again):
        assert (one.right_when or "").startswith("The multimeter is silent.")
        assert "never plug the battery in" in (one.warning or "")
    assert "between the two contacts" in (first.warning or "")
    assert "behind the switch" in (again.warning or "")


def test_the_one_line_that_puts_the_switch_on_gives_no_power_and_no_other_is_let_by() -> None:
    assert not tells_of_power(plugs.DEAD_SWITCH)
    assert tells_of_power(plugs.DEAD_SWITCH.replace("for this check alone", "and wait"))
    assert tells_of_power(f"{plugs.DEAD_SWITCH} Connect the battery.")


def test_a_plug_that_is_in_no_picture_is_measured_all_the_same(tmp_path: Path) -> None:
    guide = _guide(tmp_path, None, joined=False)
    assert guide.battery_plug is not None
    assert guide.battery_plug.name is None
    assert _titles(guide).count(FIRST) == 1
    assert guide.wiring_checks is not None
    said = guide.wiring_checks.steps[_titles(guide).index(FIRST)].text
    assert said.startswith("Do this check once you have the right plug and its joints are made.")
    # Without a line to check, the multimeter is still set to its sound first.
    alone = fixed.with_wiring(guide.model_copy(update={"power_nets": ()}))
    assert "Set the multimeter to its sound" in _titles(alone)
    assert _titles(alone).index("Set the multimeter to its sound") < _titles(alone).index(FIRST)
    assert alone.battery_plug is not None
    named = BatteryPlug(name="Plug (J9)", halves="fit")
    assert "names a battery plug that no picture of the wiring has" in _faults(
        guide.model_copy(update={"battery_plug": named})
    )


def _faults(guide: Guide) -> str:
    return " ".join(check._stops(guide))


def _without(guide: Guide, title: str) -> Guide:
    assert guide.wiring_checks is not None
    steps = tuple(one for one in guide.wiring_checks.steps if one.title != title)
    lists = guide.wiring_checks.model_copy(update={"steps": steps})
    return guide.model_copy(update={"wiring_checks": lists})


def test_the_checker_refuses_a_guide_without_the_check_at_the_plug(tmp_path: Path) -> None:
    guide = _with_switch(_guide(tmp_path))
    assert "word for word" not in _faults(guide)
    for title in (FIRST, AGAIN):
        assert f"lack this one, word for word: {title}" in _faults(_without(guide, title))
    bare = guide.model_copy(update={"wiring_checks": None})
    assert f"lack this one, word for word: {FIRST}" in _faults(bare)
    # Other words, the two in the other order, and one after the line that stops are none.
    assert guide.wiring_checks is not None
    steps = list(guide.wiring_checks.steps)
    at = _titles(guide).index(FIRST)

    def told(changed: list[object]) -> str:
        held = guide.wiring_checks.model_copy(update={"steps": tuple(changed)})  # type: ignore[union-attr]
        return _faults(guide.model_copy(update={"wiring_checks": held}))

    soft = steps[at].model_copy(update={"text": "Hold the tips there."})
    assert "word for word" in told([*steps[:at], soft, *steps[at + 1 :]])
    mild = steps[at].model_copy(update={"warning": None})
    assert "word for word" in told([*steps[:at], mild, *steps[at + 1 :]])
    assert "word for word" in told([*steps[:at], steps[at + 1], steps[at], *steps[at + 2 :]])
    assert "word for word" in told([*steps[:at], *steps[at + 1 :], steps[at]])
    assert "word for word" in told([*steps[:at], *steps[at + 2 :], *steps[at : at + 2]])


def test_the_checker_refuses_a_guide_that_does_not_ask_about_the_plug(tmp_path: Path) -> None:
    guide = _guide(tmp_path, "XT60-F")
    assert _faults(guide) == ""
    points = tuple(one for one in guide.open_points if one.title != plugs.PLUG_TITLE)
    assert "no open point says to hold" in _faults(guide.model_copy(update={"open_points": points}))
    empty = only(OpenPoint, title=plugs.PLUG_TITLE, text="Look at them.")
    assert "no open point says to hold" in _faults(
        guide.model_copy(update={"open_points": (*points, empty)})
    )
    wiring = tuple(
        one.model_copy(update={"stops": False}) if one in plugs.plug_steps(guide) else one
        for one in guide.wiring
    )
    assert "joins a plug that may be the wrong one, and does not wait" in _faults(
        guide.model_copy(update={"wiring": wiring})
    )


def test_a_picture_gives_the_lie_to_a_guide_that_is_sure_of_the_plug(tmp_path: Path) -> None:
    guide = _guide(tmp_path)
    assert _faults(guide) == ""

    def drawn(robot: str, plug: BatteryPlug | None) -> str:
        parts = (
            *guide.parts,
            _part("a", "bought", "lipo_2s_xt60", category="lithium_battery", name="A"),
            _part("b", "bought", robot, name="B"),
        )
        return _faults(guide.model_copy(update={"parts": parts, "battery_plug": plug}))

    assert "both plugs have holes, and the guide is sure" in drawn("xt60_holes", guide.battery_plug)
    assert "the guide is sure" not in drawn("xt60_socket", guide.battery_plug)
    assert "does not say what it goes into" in drawn("xt60_holes", None)
    assert "does not say what it goes into" in drawn("washer", None)
    unsaid = BatteryPlug(name="Plug (J1)", halves=None)
    assert "does not say whether the battery's plug fits" in drawn("xt60_holes", unsaid)
    half = (*guide.parts, _part("b", "bought", "xt60_socket", name="B"))
    lone = guide.model_copy(update={"parts": half, "battery_plug": None})
    assert "does not say what it goes into" in _faults(lone)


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
            for one in plugs.plug_checks(guide)
            for line in (one.title, one.text, one.right, one.warning)
        ]
    said += [plugs.PLUG_YET, fixed.KEEP_UNSURE_PLUG]
    assert not [one for one in said if tells_of_power(one)]
    assert not [one for one in said if "\u2014" in one or "\u2013" in one or ";" in one]
