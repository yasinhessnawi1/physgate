"""A source has the rules of a battery whatever it is called, and two records that disagree ask.

A module of 7.4 V with an XT60 plug, drawn as a plain connector, got no plug, no fuse, no word on
its leads and none on a fire. A pack was said to fit though a second record gave it another plug. A
line that a board switches was in no check. A tip of the meter went into the plug of a battery.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from guide_writer_rig import only
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _part
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import (
    FUSE,
    GIVES,
    LIPO,
    PACK,
    PLUG,
    STRONG,
    XT60,
    _asks,
    _guide,
    _netlist,
    _titles,
)
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import check, plugs, power, source
from physgate.build.guide.cutting import CELLS_OUT, nothing_joined, with_cells_out
from physgate.build.guide.schema import (
    AssemblyStep,
    Count,
    Figure,
    Guide,
    Safety,
    Unplaced,
    Volts,
)
from physgate.build.guide.stops import questions
from physgate.build.guide.warnings import faults, required, warned
from physgate.build.guide.writer import battery, netlist
from physgate.build.guide.writer.names import is_plain
from physgate.build.guide.writer.netlist import sign_of
from physgate.build.guide.writer.safety import judge

XT30_SOLD = rig.record("electrical.plug", rig.offer("XT60-M", "XT30 plug", maker="AMASS"))
DRAWN = rig.comp("BT1", "pack", "Device:Battery", "PACK-7V4")


def _as_a_plug(*, value: str = "pack", labels: tuple[str | None, str | None] = ("+", "-")) -> bytes:
    """The lamp's wiring with its source drawn as a plain connector."""
    said = _netlist("XT60-M", "XT60").decode()
    assert DRAWN in said
    said = said.replace(DRAWN, rig.comp("BT1", value, "Connector:Conn_01x02", "PACK-7V4"))
    for old, new in zip(("+", "-"), labels, strict=True):
        at = f' (pinfunction "{old}")'
        assert said.count(at) == 1
        said = said.replace(at, "" if new is None else f' (pinfunction "\0{new}")')
    return said.replace("\0", "").encode()


def _fed_by(tmp_path: Path, said: str, volts: float = 7.4) -> Guide:
    """The lamp fed by something that a shop calls ``said``."""
    return _guide(
        tmp_path, pack=said, gives={"output_voltage": (volts, "V")},
        fuse={"rated_current": (2, "A")}, also={rig.NETLIST: _as_a_plug()},
    )  # fmt: skip


# -- every source has what a battery has ---------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        "UPS power module 7.4 V, AMASS XT60-F plug",
        "Portable power supply 7.4 V",
        "Portable supply 7.4 V, adapter",
        "UPS board for Raspberry Pi",
        "Energy brick 7.4 V",
        "Power board",
        "Akku 2S",
        "Charger board 7.4 V",
    ],
)
def test_a_source_that_is_not_shown_to_be_usb_has_the_rules_of_a_battery(
    tmp_path: Path, said: str
) -> None:
    guide = _fed_by(tmp_path, said)
    (pack,) = [one for one in guide.parts if source.is_battery(one)]
    titles = {one.title for one in guide.open_points}
    assert {plugs.PLUG_TITLE, plugs.FUSE_TITLE} <= titles
    (joint,) = [one for one in guide.wiring if one.left_part == pack.id]
    assert joint.stops
    assert plugs.LEADS in (joint.text or "")
    assert source.PERSON_AT_JOINT in (joint.text or "")
    said_of = [one.text for held in required(guide).values() for one in held]
    assert any("battery" in one and "swollen, damaged or hot" in one for one in said_of)
    assert any(one.startswith(f"Keep {pack.name} out of the robot") for one in said_of)
    assert any(power.BATTERY_FIRE in one.fix for one in guide.troubles)
    assert any("greatest danger" in one.title for one in guide.notes)
    assert check._stops(guide) == []


def test_a_supply_is_warned_of_as_what_may_have_a_battery_in_it(tmp_path: Path) -> None:
    guide = _fed_by(tmp_path, "Portable supply 7.4 V, adapter")
    (pack,) = [one for one in guide.parts if source.is_battery(one)]
    assert pack.safety is not None
    assert pack.safety.category == "supply"
    said = [one.text for held in required(guide).values() for one in held]
    assert any("does not show that" in one and "has no battery in it" in one for one in said)
    bare = warned(guide).model_copy(update={"assembly": guide.assembly})
    rows = tuple(one.model_copy(update={"rule_warnings": ()}) for one in bare.shopping)
    assert "lacks the warning lithium_battery" in " ".join(
        faults(bare.model_copy(update={"shopping": rows}))
    )


def test_the_plug_of_a_supply_is_found_by_the_lines_it_is_on(tmp_path: Path) -> None:
    """Nothing in its name says that the robot's own plug is there for it."""
    said = _netlist(None, "JST lead").decode()
    said = said.replace(DRAWN, rig.comp("BT1", "pack", "Connector:Conn_01x02", "PACK-7V4"))
    guide = _guide(
        tmp_path, None, pack="Portable supply 7.4 V", gives={"output_voltage": (7.4, "V")},
        also={rig.NETLIST: said.encode()},
    )  # fmt: skip
    assert guide.battery_plug is not None
    assert guide.battery_plug.name == "Robot-side plug, still an open question (J1)"
    (step,) = [one for one in guide.wiring if plugs.of_the_plug(guide, one)]
    assert step.stops
    assert (step.text or "").startswith(plugs.PLUG_YET)


@pytest.mark.parametrize(
    ("name", "battery"),
    [
        ("Converter D24V5F5", False), ("5 V regulator (U9)", False), ("Power source (PS1)", True),
        ("USB wall charger (PS1)", False), ("USB wall charger 2 (PS1)", True),
        ("Battery pack with converter", True), ("UPS converter", True),
    ],
)  # fmt: skip
def test_only_a_converter_and_usb_are_no_battery(name: str, battery: bool) -> None:  # noqa: FBT001
    part = _part("x", "bought", name=name).model_copy(
        update={"safety": Safety(category="supply", rating=Figure(value=5.0, unit="V"))}
    )
    assert source.is_battery(part) is battery


def test_a_board_with_two_poles_of_its_own_is_a_source_whatever_harmless_word_it_has() -> None:
    def judged(kind: str, symbol: str = "Connector:Conn_01x02") -> str | None:
        nets = rig.net("/A", ("X9", "1", "+", kind), ("U1", "9", None, "passive"))
        nets += rig.net("/B", ("X9", "2", "-", "passive"), ("U1", "8", None, "passive"))
        said = rig.LAMP.replace(
            "  )\n  (nets\n", rig.comp("X9", "Board", symbol) + "  )\n  (nets\n"
        )
        said = said[: -len("  ))\n")] + nets + "  ))\n"
        guide = _drafted({rig.NETLIST: said.encode()}).guide
        found = [one.safety for one in guide.parts if "(X9)" in one.name]
        return found[0].category if found and found[0] else None

    assert judged("passive") == "supply"
    # One that takes power says so at its pins, and a resistor or a lamp gives none.
    assert judged("power_in") is None
    assert judged("passive", "Device:Speaker") is None


def test_a_sensor_with_pull_ups_is_no_source() -> None:
    """The letters of a UPS stand at the end of many a word."""
    for said, kind in (
        ("Sensor board, 10k pull-ups on SDA and SCL", "none"), ("Sensor board, pull ups", "none"),
        ("UPS board", "lithium_battery"), ("Board (UPS)", "lithium_battery"),
    ):  # fmt: skip
        assert judge(said, {}).category == kind, said


def test_the_plug_of_a_source_is_in_no_name_that_a_sentence_has() -> None:
    battery_ = Safety(category="lithium_battery")
    assert not is_plain("LiPo battery with plug", battery_)
    assert is_plain("Motor plug", Safety(category="none"))


def test_a_battery_is_never_taken_for_the_robot_s_own_plug(tmp_path: Path) -> None:
    """Drawn as anything and without a number, it is still what a shop sells as the battery."""
    said = _as_a_plug(value="AMASS XT60-F plug").decode()
    said = said.replace('(fields (field (name "MPN") "PACK-7V4"))', "")
    guide = _drafted({
        rig.NETLIST: said.replace("Connector:Conn_01x02", "Device:R").encode(),
        PACK: rig.record("electrical.pack", rig.offer("PACK-7V4", "AMASS XT60-F plug LiPo")),
    }).guide  # fmt: skip
    for one in guide.parts:
        assert not (source.is_battery(one) and one.name == plugs.OPEN_PLUG)


def test_the_line_back_is_known_by_the_minus_of_the_battery_where_its_name_says_nothing(
    tmp_path: Path,
) -> None:
    said = _netlist("XT60-M", "XT60").decode().replace('(name "GND")', '(name "/PACK_NEGATIVE")')
    # Of the writer alone first: no checker has been asked.
    alone = _drafted({rig.NETLIST: said.encode()}).guide
    assert {one.returns for one in alone.power_nets} == {"/PACK_NEGATIVE"}
    guide = _guide(tmp_path, also={rig.NETLIST: said.encode()})
    assert {one.returns for one in guide.power_nets} == {"/PACK_NEGATIVE"}
    colours = {wire.end: wire.colour for one in guide.wiring for wire in one.wires}
    assert colours["/PACK_NEGATIVE"] == "black_wire"
    assert colours["/PACK"] == "red_wire"


# -- a picture of what nobody judged -------------------------------------------------------------


def test_where_no_source_is_known_each_thing_that_nothing_tells_of_waits(tmp_path: Path) -> None:
    guide = _guide(tmp_path)
    hidden = tuple(
        one.model_copy(update={"safety": Safety(category="none")})
        if source.is_battery(one)
        else one
        for one in guide.parts
    )
    untold = tuple(one.model_copy(update={"text": None, "stops": False}) for one in guide.wiring)
    blind = power.with_wiring(
        guide.model_copy(update={"parts": hidden, "battery_plug": None, "wiring": untold})
    )
    (pack,) = [one for one in blind.wiring if "(BT1)" in one.left]
    assert pack.stops
    assert (pack.text or "").startswith(power.MAY_GIVE)
    assert source.PERSON_AT_JOINT in (pack.text or "")
    # Nobody knows the board either, and what has a picture of its own is known.
    waits = {one.left for one in blind.wiring if (one.text or "").startswith(power.MAY_GIVE)}
    assert any("(U1)" in one for one in waits)
    assert not any("(J1)" in one for one in waits)
    open_ = tuple(one.model_copy(update={"stops": False, "text": "Join."}) for one in blind.wiring)
    found = " ".join(check._stops(blind.model_copy(update={"wiring": open_})))
    assert "joins what may be a source of power, and does not say that it waits" in found
    assert "joins a source, and does not wait for that person" in found


# -- records that disagree -----------------------------------------------------------------------


def _pack(*texts: str, number: str = "PACK-7V4") -> dict[str, bytes]:
    offers = [rig.offer(number, one, ratings=rig.rated(**GIVES)) for one in texts]
    return {PACK: rig.record("electrical.pack", *offers)}


@pytest.mark.parametrize(
    ("pack", "also", "names"),
    [
        (f"{LIPO}, XT30 plug, AMASS XT60-F plug", {}, ("XT30", "XT60-F")),
        (XT60, _pack(XT60, f"{LIPO}, Deans plug"), ("Deans", "XT60-F")),
        (XT60, _pack(XT60, LIPO), ()),
        (XT60, {rig.NETLIST: _as_a_plug(value="LiPo XT30")}, ("XT30", "XT60-F")),
        (f"{LIPO} Deans T lead, adapter AMASS XT60-F plug", {}, ("Deans", "XT60-F")),
        (f"{LIPO}, charge lead by Zork, AMASS XT60-F plug", {}, ()),
        (f"{LIPO}, AMASS XT60-FW plug", {}, ()),
    ],
)
def test_two_records_of_the_battery_that_disagree_are_asked_about_and_both_are_named(
    tmp_path: Path, pack: str, also: dict[str, bytes], names: tuple[str, ...]
) -> None:
    guide = _guide(tmp_path, pack=pack, also=also)
    assert plugs.joined(guide) == "not_told"
    said = _asks(guide, plugs.PLUG_TITLE)
    if names:
        assert "records of the battery do not agree on its plug: they name" in said
    for one in names:
        assert one in said
    assert "Zork" not in said


@pytest.mark.parametrize(
    ("value", "also"),
    [("XT30", {}), ("EC3 socket", {}), ("XT60-F", {}),
     ("XT60", {PLUG: XT30_SOLD})],
)  # fmt: skip
def test_a_robot_s_plug_called_two_things_is_asked_about_and_both_are_named(
    tmp_path: Path, value: str, also: dict[str, bytes]
) -> None:
    guide = _guide(tmp_path, value=value, also=also)
    assert plugs.joined(guide) == "not_told"
    said = _asks(guide, plugs.PLUG_TITLE)
    assert "For the robot's plug the design's records do not agree: they name XT60-M and" in said
    assert (value.split()[0] if not also else "XT30") in said


def test_records_that_agree_ask_nothing(tmp_path: Path) -> None:
    for at, (pack, also) in enumerate(
        ((XT60, {}), (XT60, _pack(XT60, XT60)), ("LiPo 2S 2200 mAh 25C, AMASS XT60-F plug", {}))
    ):
        (tmp_path / str(at)).mkdir()
        guide = _guide(tmp_path / str(at), pack=pack, also=also)
        assert plugs.joined(guide) == "fit", pack


@pytest.mark.parametrize(
    ("fuse", "gives"),
    [
        (STRONG, {**GIVES, "peak_short_circuit_current": (2000, "A")}),
        ({**STRONG, "interrupting_rating_32vdc": (50, "A")}, GIVES),
    ],
)
def test_two_figures_for_the_fuse_or_the_battery_that_disagree_are_a_question(
    tmp_path: Path, fuse: Mapping[str, tuple[float, str]], gives: Mapping[str, tuple[float, str]]
) -> None:
    guide = _guide(tmp_path, fuse=fuse, gives=gives)
    assert _asks(guide, plugs.FUSE_TITLE)
    assert any("cut off what the battery gives" in one for one in questions(guide))


def test_a_fuse_that_is_asked_about_is_fitted_by_nobody_yet(tmp_path: Path) -> None:
    guide = _guide(tmp_path, fuse={"rated_current": (2, "A")})
    fuse = next(one for one in guide.parts if one.safety and one.safety.category == "fuse")
    said = [one.text for held in required(guide).values() for one in held if one.rule == "fuse"]
    assert said
    assert all(one.startswith(f"Do not fit {fuse.name} yet") for one in said)
    assert all("2 A" in one and "never bridge it" in one for one in said)
    joints = [one for one in guide.wiring if one.left_part == fuse.id]
    assert joints
    for one in joints:
        assert one.stops
        # No record shows that it is a fuse, so the person who looks at the parts comes first.
        assert power.FUSE_YET.removeprefix("Do not make this joint yet. ") in (one.text or "")
    assert guide.wiring_checks is not None
    (look,) = [one for one in guide.wiring_checks.steps if one.title.startswith("Look at the fuse")]
    assert "It is not fitted yet" in look.text
    # Once its records settle it, it is fitted.
    (tmp_path / "strong").mkdir()
    strong = _guide(tmp_path / "strong")
    said = [one.text for held in required(strong).values() for one in held if one.rule == "fuse"]
    assert all(one.startswith(f"Fit {fuse.name} with the rating") for one in said)


# -- the ends of a source, and the lines behind it -----------------------------------------------


@pytest.mark.parametrize(
    "labels", [("+", "-"), ("VBAT", "GND"), ("BAT", "0V"), ("BAT+", "BAT-"), (None, None)]
)
def test_the_line_from_the_battery_to_its_fuse_has_a_check_whatever_its_pins_are_called(
    tmp_path: Path, labels: tuple[str | None, str | None]
) -> None:
    said = _as_a_plug(labels=labels).decode().replace("Connector:Conn_01x02", "Device:Battery")
    guide = _guide(tmp_path, also={rig.NETLIST: said.encode()})
    assert "/PACK" in {one.name for one in guide.power_nets}
    assert "Listen for a short between “/PACK” and “GND”" in _titles(guide)
    (step,) = [one for one in guide.wiring if plugs.of_the_plug(guide, one)]
    assert {one.start: one.end for one in step.wires} == {
        "contact marked +": "/PACK", "contact marked −": "GND",
    }  # fmt: skip


def test_a_pin_that_nothing_tells_of_is_no_plus_and_its_line_is_checked_all_the_same() -> None:
    said = _as_a_plug(labels=(None, None)).decode().replace('(name "GND")', '(name "/LOW")')
    guide = _drafted({rig.NETLIST: said.encode()}).guide
    marks = [wire.start for one in guide.wiring for wire in one.wires if "contact" in wire.start]
    assert not any("marked" in one for one in marks), "nobody knows which of the two it is"
    asked = " ".join((*plugs.unmeasured(guide), *(one.name for one in guide.power_nets)))
    assert "/PACK" in asked
    assert "/LOW" in asked


def test_a_pin_of_a_source_is_plus_or_minus_by_its_name_then_by_its_line() -> None:
    def signs(first: str | None, second: str | None, line: str = "/B") -> list[str | None]:
        nets = rig.net("/A", ("BT1", "1", first, "passive"), ("F1", "1", None, "passive"))
        nets += rig.net(line, ("BT1", "2", second, "passive"), ("C1", "2", None, "passive"))
        parts = rig.LAMP[: rig.LAMP.index("  (nets\n")]
        held = netlist.wiring_of(
            rig.work({rig.NETLIST: f"{parts}  (nets\n{nets}  ))\n".encode()}), rig.NETLIST
        ).nets
        pins = [pin for one in held for pin in one.pins if pin.ref == "BT1"]
        return [sign_of(one, held) for one in pins]

    assert signs("+", "-") == ["+", "-"]
    assert signs("VBAT", "NEG") == ["+", "-"]
    assert signs(None, None, "GND") == ["+", "-"]
    assert signs("BAT", None) == [None, None]
    assert signs("−", "RED") == ["-", "+"]


@pytest.mark.parametrize("kind", ["passive", "power_out", "unspecified", "output"])
def test_a_line_that_a_board_switches_has_a_check(tmp_path: Path, kind: str) -> None:
    said = _netlist("XT60-M", "XT60").decode()
    said = said.replace(
        "  )\n  (nets\n", rig.comp("J2", "lamp out", "Connector:Conn_01x02") + "  )\n  (nets\n"
    )
    nets = rig.net("/SWITCHED", ("U1", "4", "VSW", kind), ("J2", "1", None, "passive"))
    guide = _guide(
        tmp_path, also={rig.NETLIST: (said[: -len("  ))\n")] + nets + "  ))\n").encode()}
    )
    assert "Listen for a short between “/SWITCHED” and “GND”" in _titles(guide)


def test_a_line_that_carries_a_signal_has_none(tmp_path: Path) -> None:
    said = _netlist("XT60-M", "XT60").decode()
    said = said.replace("  )\n  (nets\n", rig.comp("U2", "Sensor", "lib:Sensor") + "  )\n  (nets\n")
    nets = rig.net("/DATA", ("U1", "4", "SDA", "bidirectional"), ("U2", "1", "SDA", "input"))
    nets += rig.net("/ECHO", ("U1", "5", "OUT", "output"), ("U2", "2", "IN", "input"))
    guide = _guide(
        tmp_path, also={rig.NETLIST: (said[: -len("  ))\n")] + nets + "  ))\n").encode()}
    )
    said_ = " ".join(_titles(guide))
    assert "/DATA" not in said_
    assert "/ECHO" not in said_


def test_the_signals_of_a_board_are_no_lines_that_power_reaches() -> None:
    """Power comes out of a motor driver at its outputs, and does not go back in there."""
    said = rig.LAMP.replace(
        "  )\n  (nets\n",
        rig.comp("U2", "Motor driver", "lib:Driver") + rig.comp("M1", "Motor", "Motor:Motor_DC")
        + "  )\n  (nets\n",
    ).replace(
        '(name "+5V")',
        '(name "+5V")\n      (node (ref "U2") (pin "9") (pinfunction "VM") (pintype "power_in"))',
    )  # fmt: skip
    nets = rig.net("/M_A", ("U2", "1", "AO1", "output"), ("M1", "1", None, "passive"))
    nets += rig.net("/M_B", ("U2", "2", "AO2", "output"), ("M1", "2", None, "passive"))
    nets += rig.net("/PWM", ("U2", "3", "PWM", "input"), ("U1", "5", "D5", "bidirectional"))
    guide = _drafted({rig.NETLIST: (said[: -len("  ))\n")] + nets + "  ))\n").encode()}).guide
    assert {"/M_A", "/M_B"} <= {one.name for one in guide.power_nets}
    assert plugs.unmeasured(guide) == ()


# -- the meter ------------------------------------------------------------------------------------


def test_no_tip_of_the_meter_goes_to_a_battery_that_may_be_connected(tmp_path: Path) -> None:
    """With the power on, only lines behind the fuse are measured, and away from the fuse."""
    guide = whole.settled(_guide(tmp_path))
    held = power.tests(guide)
    assert held is not None
    said = [f"{one.title} {one.text} {one.right_when} {one.warning}" for one in held.steps]
    tips = [one for one in said if re.search(r"\btips?\b", one)]
    assert tips
    for one in tips:
        for near in ("(J1)", "(F1)", "(BT1)", "“/PACK”", "end of the battery", "in its plug"):
            assert near not in one, one
    assert not any("ends of the battery" in one for one in said)
    # Before the fuse nothing is measured, not even at a pin of a board.
    pin, back = "“VBAT” of the lamp board (U1)", "“GND” of the lamp board (U1)"
    seven = Volts(value=7.4, unit="V")
    early = tuple(
        one.model_copy(update={"at": pin, "returns_at": back, "volts": seven})
        for one in guide.power_nets
    )
    assert "/PACK" in {one.name for one in early}
    held = power.tests(guide.model_copy(update={"power_nets": early}))
    assert held is not None
    titles = [one.title for one in held.steps if one.title.startswith("Measure the supply")]
    assert titles == ["Measure the supply “+5V”"]
    # A place at the fuse or without a name is as near, and then nobody measures.
    for at in ("end 1 of the fuse 2 A (F1)", "end 2 of the fuse 2 A (F1)", None):
        nets = tuple(one.model_copy(update={"at": at}) for one in guide.power_nets)
        left = power.tests(guide.model_copy(update={"power_nets": nets}))
        assert left is not None
        titles = [one.title for one in left.steps]
        assert not any(one.startswith("Measure the supply") for one in titles)
        assert "Leave the voltage to that person" in titles


def test_the_checks_stand_in_the_order_in_which_nothing_new_can_go_wrong(tmp_path: Path) -> None:
    guide = _guide(tmp_path)
    titles = _titles(guide)
    order = [
        "Look at the fuse 2 A", "Cover the bare joints, and hold the small parts in place",
        "Set the multimeter to its sound",
        "See that nothing gives power", "Listen for a short between “/PACK” and “GND”",
        "Listen for a short at the robot's own battery plug", source.PERSON_TITLE,
    ]  # fmt: skip
    assert [one for one in titles if one in order] == order
    assert titles[-1] == source.PERSON_TITLE


def test_a_place_that_is_covered_after_its_check_has_the_checks_done_again(tmp_path: Path) -> None:
    guide = whole.measured_at_the_board(_guide(tmp_path))
    again = "Cover the last bare places, and listen again"
    plain = power.checks(guide)
    assert plain is not None
    titles = [one.title for one in plain.steps]
    assert again not in titles, "each line has a pin of a board to measure at"
    leg = next(one for one in guide.wiring if "electrolytic" in one.left)
    at = f"the plus leg of the {leg.left[:1].lower()}{leg.left[1:]}"
    nets = tuple(
        one.model_copy(update={"at": at}) if one.name == "+5V" else one for one in guide.power_nets
    )
    held = power.checks(guide.model_copy(update={"power_nets": nets}))
    assert held is not None
    titles = [one.title for one in held.steps]
    assert titles[-3:] == [again, power.OFF_TITLE, source.PERSON_TITLE]
    listen = next(one for one in held.steps if "“+5V”" in one.title)
    assert listen.text.endswith(power.LEAVE_BARE)
    assert at in held.steps[-3].text


def test_cells_with_no_holder_in_the_design_are_asked_about(tmp_path: Path) -> None:
    guide = _guide(tmp_path)

    def cell(name: str | None) -> Guide:
        parts = tuple(
            one.model_copy(
                update={
                    "safety": Safety(category="battery", rating=Figure(value=1.2, unit="V")),
                    "drawn": _part("c", "bought", "round_cell").drawn,
                }
            )
            if source.is_battery(one)
            else one
            for one in guide.parts
        )
        more = () if name is None else (_part("box", "bought", name=name),)
        return guide.model_copy(update={"parts": (*parts, *more), "battery_plug": None})

    without = cell(None)
    assert plugs.lacks_cell_holder(without)
    assert any("which holder the cells go into" in one for one in questions(without))
    checks = power.checks(without)
    assert checks is not None
    named = [one for one in checks.steps if one.title == "Stop here: ask where the cells go"]
    assert len(named) == 1
    (asks,) = named
    assert asks.stops
    # Nothing to do stands behind a question: only the two stops that end the list.
    assert [one.title for one in checks.steps[-3:]] == [
        asks.title, power.OFF_TITLE, source.PERSON_TITLE,
    ]  # fmt: skip
    assert asks.text.startswith("Ask someone who knows the design which holder")
    assert not any("empty holder" in one.text for one in checks.steps)
    points = battery.points(without, None, {}, "a.net")
    assert plugs.NO_CELL_HOLDER_TITLE in {one.title for one in points}
    assert "asks for the holder of the cells" in " ".join(check._stops(without))
    for name in ("Battery holder", "Holder for 2 AA cells", "Battery box"):
        assert not plugs.lacks_cell_holder(cell(name)), name
    assert plugs.lacks_cell_holder(cell("Fuse holder"))


# -- a line of a step that stops -----------------------------------------------------------------


def test_every_step_that_brings_something_of_the_power_says_to_connect_nothing_to_it(
    tmp_path: Path,
) -> None:
    guide = _guide(tmp_path)
    ours = [one for one in guide.assembly if nothing_joined(guide, one)]
    assert ours
    for step in ours:
        said = step.before[1]
        assert said.startswith("Connect nothing yet to the battery PACK-7V4, the fuse 2 A")
        for before in (step.before[:1], (step.before[0], said.replace(" the fuse 2 A,", ""))):
            edited = tuple(
                one.model_copy(update={"before": before}) if one == step else one
                for one in guide.assembly
            )
            found = check._cells_out(guide.model_copy(update={"assembly": edited}))
            assert found == [
                f"the step {step.id} does not say to connect nothing to what it brings of the power"
            ]


def test_the_line_on_connecting_nothing_is_written_by_the_guide_s_own_parts() -> None:
    """Of the words alone: here no rule of the checker has been asked yet."""
    parts = (
        _part("pack", "bought", category="lithium_battery"), _part("lid", "printed"),
        _part("r", "bought", "resistor", name="Resistor"),
    )  # fmt: skip
    step = only(AssemblyStep, id="s", before=("Clear the table.",), arrivals=(), text=())
    left = tuple(
        only(Unplaced, part=name, step="s", count=Count(value=n, unit="piece"))
        for name, n in (("pack", 1), ("lid", 1), ("r", 2))
    )
    guide = only(Guide, parts=parts, instances=(), assembly=(step,), unplaced=left)
    (done,) = with_cells_out(guide).assembly
    assert done.before == (
        CELLS_OUT, "Connect nothing yet to the pack and the 2 resistors.", "Clear the table.",
    )  # fmt: skip
    # Said again of what was written already, it stands there once.
    (again,) = with_cells_out(guide.model_copy(update={"assembly": (done,)})).assembly
    assert again.before == done.before


def test_the_records_of_a_fuse_and_a_plug_are_there_to_be_read() -> None:
    """The names this file writes its records under are those the writer reads."""
    assert {FUSE, PACK, PLUG} <= {*rig.files(), PLUG}
