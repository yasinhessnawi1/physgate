"""The collector's facts of a run: its wiring, what to buy, what was made, and where each is read.

Held here: every fact names a file, a line that holds it and the digest of the bytes; what a run
did not record is listed as not recorded, never filled in; a part's danger is known from its
symbol before its words, and one nobody can name has no category; and no Python of a run is run.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import guide_writer_rig as rig
import pytest

from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.facts import (
    Collected,
    Figure,
    Pieces,
    Place,
    ShoppingFact,
    WiredJudged,
)
from physgate.build.guide.writer.literals import NOT_STATED, Literals, Stated
from physgate.build.guide.writer.made import pieces_of, placed_of
from physgate.build.guide.writer.netlist import colour_of, label_of, volts_of, wiring_of
from physgate.build.guide.writer.safety import EXCEPTIONS, by_words, judge
from physgate.build.guide.writer.work import Work, WorkError, committed, held


def _facts(work: Work) -> Collected:
    return collect(work, b"")


def _buy(facts: Collected, number: str) -> ShoppingFact:
    (found,) = [one for one in facts.shopping if one.part_number == number]
    return found


def _line(work: Work, place: Place) -> str:
    assert place.line is not None
    data = work.read(place.file)
    assert place.sha256 == hashlib.sha256(data).hexdigest()
    return data.decode().splitlines()[place.line.value - 1]


# -- wiring --------------------------------------------------------------------------------------


def test_a_net_of_two_pins_is_a_wire_and_one_of_more_is_a_joint() -> None:
    wiring = wiring_of(rig.work(), rig.NETLIST)
    forms = {one.name: one.form for one in wiring.nets}
    assert forms == {
        "/PACK": "wire",
        "+5V": "joint",
        "GND": "joint",
        "unconnected-(U1-Pad3)": "open",
    }


def test_each_component_net_and_pin_names_the_line_it_stands_in() -> None:
    work = rig.work()
    wiring = wiring_of(work, rig.NETLIST)
    for part in wiring.parts:
        assert f'(ref "{part.ref}")' in _line(work, part.place)
    for net in wiring.nets:
        assert f'(name "{net.name}")' in _line(work, net.place)
        for pin in net.pins:
            assert f'(ref "{pin.ref}") (pin "{pin.pin}")' in _line(work, pin.place)


def test_a_net_feeds_where_power_is_taken_and_is_no_return() -> None:
    nets = {one.name: one for one in wiring_of(rig.work(), rig.NETLIST).nets}
    assert [name for name, one in nets.items() if one.feeds] == ["+5V"]
    assert nets["+5V"].volts == Figure(value=5.0, unit="V")
    assert nets["/PACK"].volts is None


def test_a_net_s_name_states_a_voltage_only_in_the_form_a_power_net_is_named() -> None:
    assert volts_of("+3V3") == Figure(value=3.3, unit="V")
    assert volts_of("/VREG_5V") == Figure(value=5.0, unit="V")
    assert volts_of("/VBAT") is None
    assert volts_of("/SENSE_5V_OK") is None


def test_a_pin_s_name_is_given_without_what_kicad_adds() -> None:
    assert label_of("VIN_1", "1") == "VIN"
    assert label_of("Pin_1", "1") is None
    assert label_of("Pin_1_1", "1") is None
    assert label_of(None, "1") is None
    assert colour_of("GND_BLACK") == "black_wire"
    assert colour_of("RED_OR_BLACK") is None


def test_a_netlist_that_wires_a_part_it_does_not_list_is_refused() -> None:
    missing = rig.LAMP.replace(rig.comp("U1", "lamp board", "lamp:Board", "LAMP-1"), "")
    with pytest.raises(WorkError, match="does not list"):
        wiring_of(rig.work({rig.NETLIST: missing.encode()}), rig.NETLIST)


def test_a_netlist_that_cannot_be_read_is_a_gap_and_the_rest_is_still_collected() -> None:
    facts = _facts(rig.work({rig.NETLIST: b"(export (version"}))
    assert facts.wiring == ()
    (gap,) = [one for one in facts.gaps if one.about == rig.NETLIST]
    assert gap.kind == "unreadable"
    assert [one.file for one in gap.places] == [rig.NETLIST]
    assert facts.shopping
    assert facts.made


# -- shopping ------------------------------------------------------------------------------------


def test_records_in_both_places_are_read_and_made_quotes_are_not_bought() -> None:
    facts = _facts(rig.work())
    assert [one.part_number for one in facts.shopping] == [
        "CAP-100",
        "CLIP-1",
        "FUSE-2A",
        "PACK-7V4",
        "PACK-ALT",
        "PLA-1",
        "SCREW-M3",
    ]


def test_an_offer_names_the_line_of_its_part_number() -> None:
    work = rig.work()
    for one in _facts(work).shopping:
        for offer in one.offers:
            assert f'"{one.part_number}"' in _line(work, offer.place)


def test_the_wiring_says_which_candidate_is_meant_and_how_many() -> None:
    facts = _facts(rig.work())
    pack, other = _buy(facts, "PACK-7V4"), _buy(facts, "PACK-ALT")
    assert (pack.standing, pack.refs) == ("wired", ("BT1",))
    assert pack.count is not None
    assert pack.count.value == 1
    assert (other.standing, other.count) == ("other", None)
    # The wiring writes a maker before this number and a note after it.
    assert _buy(facts, "FUSE-2A").refs == ("F1",)
    assert _buy(facts, "SCREW-M3").standing == "counted"


def test_one_part_number_in_two_records_is_one_line_with_both_offers() -> None:
    again = rig.record("mechanical.stand_screw", rig.offer("SCREW-M3", "Cap screw M3 x 8"))
    facts = _facts(rig.work({".physgate/find/mechanical.stand_screw.json": again}))
    screw = _buy(facts, "SCREW-M3")
    assert {one.node for one in screw.offers} == {"mechanical.screw", "mechanical.stand_screw"}


@pytest.mark.parametrize(
    ("makers", "kept"),
    [
        (("Accu", "ACCU Ltd"), 1),
        (("Accu Ltd.", "accu"), 1),
        (("AMASS", "Changzhou Amass Electronics"), 1),
        (("Sharp", "Sharp/Socle"), 1),
        (("Accu", "Bossard"), 2),
        (("Ltd", "Accu"), 2),
    ],
)
def test_one_part_number_is_one_line_however_its_maker_is_spelt(
    makers: tuple[str, str], kept: int
) -> None:
    needed = rig.rated(quantity_needed=(4, "1"))
    files: dict[str, bytes | None] = {
        f".physgate/find/mechanical.{name}.json": rig.record(
            f"mechanical.{name}", rig.offer("THING-9", "Thing", maker=maker, ratings=needed)
        )
        for name, maker in zip(("one", "two"), makers, strict=True)
    }
    facts = _facts(rig.work(files))
    (line,) = [one for one in facts.shopping if one.part_number == "THING-9"]
    assert len(line.makers) == kept
    assert len(line.offers) == 2
    assert line.count == Pieces(value=4, unit="piece")
    gaps = [one.kind for one in facts.gaps if one.about == "THING-9"]
    assert gaps == ["conflict"] * (kept - 1)


def test_what_the_run_does_not_say_of_a_part_is_listed() -> None:
    facts = _facts(rig.work())
    said = {one.about: one.text for one in facts.gaps}
    assert said["R1"] == "the wiring gives it no part number"
    assert said["U1"] == "no find record names its part number LAMP-1"
    assert said["PLA-1"] == "the run does not record how many are needed"


def test_a_count_two_records_disagree_on_is_a_conflict_and_no_count() -> None:
    again = rig.record(
        "mechanical.more",
        rig.offer("SCREW-M3", "Cap screw", ratings=rig.rated(quantity_needed=(6, "1"))),
    )
    facts = _facts(rig.work({".physgate/find/mechanical.more.json": again}))
    assert _buy(facts, "SCREW-M3").count is None
    (gap,) = [one for one in facts.gaps if one.about == "SCREW-M3"]
    assert (gap.kind, gap.text) == ("conflict", "the run says 4 and 6 of it are needed")


def test_a_record_of_several_candidates_none_wired_says_so() -> None:
    two = rig.record("mechanical.ring", rig.offer("RING-A", "Ring"), rig.offer("RING-B", "Ring"))
    facts = _facts(rig.work({".physgate/find/mechanical.ring.json": two}))
    (gap,) = [one for one in facts.gaps if one.about == "mechanical.ring"]
    assert "does not say which was chosen" in gap.text
    assert [_buy(facts, n).standing for n in ("RING-A", "RING-B")] == ["first", "other"]


@pytest.mark.parametrize(
    ("said", "standing"),
    [
        ("Locknut of another shop; same use, 4 needed", "other"),
        ("Alternative: locknut, 4 needed", "other"),
        ("Locknut, equivalent, 4 needed", "other"),
        ("Washer for the locknut, 4 needed", "counted"),
    ],
)
def test_what_does_the_work_of_the_first_offer_is_no_part_beside_it(
    said: str, standing: str
) -> None:
    """Both offers may count how many are needed: the build takes one of the two."""
    needed = rig.rated(quantity_needed=(4, "1"))
    two = rig.record(
        "mechanical.nut",
        rig.offer("NUT-A", "Locknut, 4 needed", ratings=needed),
        rig.offer("NUT-B", said, ratings=needed),
    )
    facts = _facts(rig.work({".physgate/find/mechanical.nut.json": two}))
    assert [_buy(facts, n).standing for n in ("NUT-A", "NUT-B")] == ["counted", standing]
    (gap,) = [one for one in facts.gaps if one.about == "mechanical.nut"]
    assert ("does not say if one replaces the other" in gap.text) == (standing == "counted")


def test_a_find_record_that_cannot_be_read_is_a_gap() -> None:
    name = ".physgate/find/electrical.cap.json"
    facts = _facts(rig.work({name: b"{}"}))
    assert name in [one.about for one in facts.gaps if one.kind == "unreadable"]


# -- made pieces ---------------------------------------------------------------------------------


def test_a_made_piece_carries_its_files_and_how_it_is_made() -> None:
    made = {one.name: one for one in _facts(rig.work()).made}
    assert sorted(made) == ["foot", "stand"]
    assert made["foot"].how == "printed"
    assert made["stand"].how == "made"
    assert [one.part for one in made["stand"].quotes] == [
        "Stand, laser cut and bent",
        "6061 aluminium sheet 1.5 mm",
    ]
    assert [one.file for one in made["foot"].exports] == ["modules/mechanical/exports/foot.step"]


def test_an_export_that_is_not_the_file_its_record_measured_is_left_out_and_said() -> None:
    work = rig.work({"modules/mechanical/exports/foot.step": rig.STEP + b"x"})
    made, gaps = pieces_of(work)
    assert [one.exports for one in made if one.name == "foot"] == [()]
    assert [one.about for one in gaps] == ["modules/mechanical/foot.result.json"]


def test_a_row_is_placed_by_the_digest_of_the_shape_and_not_by_its_name() -> None:
    work = rig.work()
    made, _ = pieces_of(work)
    rows = placed_of(work, made)
    assert [(one.piece, one.cells["item"]) for one in rows] == [
        ("foot", "foot_a"),
        ("foot", "foot_b"),
        ("stand", "stand"),
    ]
    assert "foot_b" in _line(work, rows[1].place)


def test_a_made_piece_no_table_places_is_said() -> None:
    facts = _facts(rig.work(without=["modules/mechanical/where.tsv"]))
    said = [one.about for one in facts.gaps if "no table of the run places it" in one.text]
    assert said == ["foot", "stand"]
    assert not [one for one in _facts(rig.work()).gaps if "no table" in one.text]


def test_a_file_too_large_to_read_is_a_gap_and_does_not_stop_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    whole = rig.work()
    largest = max(len(whole.read(name)) for name in whole.names)
    monkeypatch.setattr("physgate.build.guide.writer.work.MAX_FILE_BYTES", largest)
    big = b" " * (largest + 1)
    names = [
        rig.NETLIST,
        ".physgate/find/electrical.cap.json",
        "modules/mechanical/foot.result.json",
        "modules/mechanical/exports/stand.step",
    ]
    facts = _facts(rig.work(dict.fromkeys(names, big)))
    said = {one.about for one in facts.gaps if one.kind == "unreadable"}
    assert said >= {*names[:3], "modules/mechanical/stand.result.json"}
    assert [(one.name, one.exports) for one in facts.made] == [("stand", ())]


# -- safety --------------------------------------------------------------------------------------


def test_the_parts_of_the_run_get_the_category_their_warning_is_chosen_by() -> None:
    facts = _facts(rig.work())
    pack = _buy(facts, "PACK-7V4").safety
    assert (pack.category, pack.rating) == ("lithium_battery", Figure(value=7.4, unit="V"))
    fuse = _buy(facts, "FUSE-2A").safety
    assert (fuse.category, fuse.rating) == ("fuse", Figure(value=2, unit="A"))
    cap = _buy(facts, "CAP-100").safety
    assert (cap.category, cap.plus, cap.minus) == ("polarised_capacitor", "+5V", "GND")


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("Li-ion 18650 cell", "lithium_battery"),
        ("Rechargeable NiMH AA Battery: 1.2 V", "battery"),
        ("230 V AC power supply", "mains"),
        ("Metal Gearmotor 25D with encoder", "motor"),
        ("Dual Motor Driver Carrier", "none"),
        ("PLA filament for the battery tray", "none"),
        ("Fuse clip for 5 mm fuses", "none"),
        ("Glow discharge tube", None),
        ("Li-Polymer battery pack", "lithium_battery"),
        ("Li\u2011Po pack", "lithium_battery"),
        ("Li\u00a0Ion pack", "lithium_battery"),
        ("INR18650-30Q cell", "lithium_battery"),
        ("Coin cell CR2032", "lithium_battery"),
        ("Resistor 218650 ohm", "none"),
        ("Hi-Link HLK-PM01 AC-DC power module", "mains"),
        ("Bench supply, input 100\u2013240 V", "mains"),
        ("230V power supply module", "mains"),
        ("Power supply 12 V DC, input 100-240V AC", "mains"),
        ("12 V 5 A DC power supply", "supply"),
        ("DC-DC converter module, 24 V to 5 V", "supply"),
        ("Fuse 2 A slow, 230 V", "fuse"),
        ("Motor 230 rpm", "motor"),
        ("Charging module, for one lithium cell", "lithium_battery"),
        ("Protection module, for one lithium cell", "lithium_battery"),
        ("Display module, 230 V mains input", "mains"),
        ("Glow discharge tube, 230 V", "mains"),
        ("Camera module", "none"),
        ("Tantalum capacitor 100 V", "polarised_capacitor"),
        ("115 VAC lamp", "mains"),
        ("Chip resistor CR1206 10k", "none"),
        ("Load cell 5 kg", "none"),
        # A harmless word first never cancels a grave one after it.
        ("Motor driver, 230 V AC input", "mains"),
        ("Socket, 230 V", "mains"),
        ("Plug, mains, Schuko", "mains"),
        ("Switch, rocker, 230 V", "mains"),
        ("Screw terminal, 400 V", "mains"),
        ("Cable, household current", "mains"),
        ("Heater plate, 0.23 kV", "mains"),
        ("Lamp 60 V", "mains"),
        ("Motor 90 V DC", "motor"),
        ("Sensor kit with LiPo battery", "lithium_battery"),
        ("Arduino kit with 9 V battery", "battery"),
        ("Connector board; one 18650 holder", "lithium_battery"),
        ("Switch with 3S1P pack", "battery"),
        ("Header kit, 2200 mAh", "battery"),
        ("USB power bank", "lithium_battery"),
        ("Wheel with gearmotor", "motor"),
        ("Glow discharge tube, fuse in the lead", "fuse"),
        # The exceptions, each beside a grave word that it does not cancel.
        ("Motor bracket", "none"),
        ("Motor bracket kit, one motor", "motor"),
        ("Battery strap", "none"),
        ("Battery strap and battery", "battery"),
        ("Fuse clip for 5 mm fuses, one fuse", "fuse"),
        ("Load cell, with coin cell", "battery"),
        ("Level shifter board", "none"),
        ("Level converter board, 230 V", "mains"),
        ("Charging cable", "none"),
        ("Charging cable and charger", "supply"),
        ("Arduino Micro, 5 V, NCP1117 regulator from VIN", "none"),
        ("Arduino Micro, regulator, wall plug", "mains"),
        ("Regulator 5 V", "supply"),
        ("Sensor, with 5 V regulator", "supply"),
        ("Ceramic capacitor 100 nF 250 V", "none"),
        ("Ceramic capacitor 250 V, on the mains", "mains"),
        ("Fuse 1.5 A, 250 VAC / 32 VDC", "fuse"),
        ("Fuse 1.5 A, mains inlet", "mains"),
        ("Snap-action switch, 5 A 250 VAC", "none"),
        ("Connector, 3-pin, rated 500 V", "none"),
        ("Connector, 3-pin, 500 V", "mains"),
        ("Sensor board, isolation 1500 V", "none"),
        ("Brushless motor 2300 KV", "motor"),
        ("Lamp 2 kV", "mains"),
        ("Fuse 5 A for the battery", "fuse"),
        ("Fuse 5 A for the battery, and a battery", "battery"),
        ("Screw, holds the gearbox face plate", "none"),
    ],
)
def test_a_part_s_own_words_give_its_category_or_none_at_all(
    text: str, category: str | None
) -> None:
    assert by_words(text) == category


def test_every_exception_says_why_and_takes_only_its_own_words() -> None:
    assert len({one.name for one in EXCEPTIONS}) == len(EXCEPTIONS)
    assert all(one.why for one in EXCEPTIONS)


def _volts(name: str, value: float, unit: str = "V") -> dict[str, tuple[Figure, ...]]:
    return {name: (Figure(value=value, unit=unit),)}


@pytest.mark.parametrize(
    ("text", "stated", "category"),
    [
        ("Motor driver", _volts("input_voltage", 230), "mains"),
        ("Sensor", _volts("supply_voltage_max", 0.24, "kV"), "mains"),
        ("Glow tube", _volts("rated_voltage", 110), "mains"),
        ("Fuse 2 A", _volts("input_voltage", 230), "mains"),
        ("Power supply 24 V", _volts("input_voltage_dc", 110), "supply"),
        ("Power supply 24 V", _volts("input_voltage_dc", 130), "mains"),
        # What a part stands is not what it is joined to.
        ("Fuse 2 A", _volts("rated_voltage_ac", 250), "fuse"),
        ("XT60 female connector", _volts("rated_voltage", 500), "none"),
        ("Sensor", _volts("withstand_voltage_dc", 500), "none"),
        ("Pack", _volts("capacity", 2200, "mA*h"), "lithium_battery"),
        ("Pack", _volts("cells_in_series", 2, "1"), "lithium_battery"),
    ],
)
def test_a_rating_says_what_a_part_is_as_much_as_its_words(
    text: str, stated: dict[str, tuple[Figure, ...]], category: str
) -> None:
    assert judge(text, stated).category == category


def test_any_one_record_is_enough_for_the_graver_category() -> None:
    parts = {one.ref: one for one in wiring_of(rig.work(), rig.NETLIST).parts}
    assert judge("Socket", {}, also=("Socket, 230 V",)).category == "mains"
    assert judge("Module", {}, number="HLK-PM01").category == "mains"
    drawn = parts["C1"].model_copy(update={"description": "mains filter"})
    assert judge("Electrolytic", {}, (drawn,)).category == "mains"
    # A symbol of a fuse does not make a pack one.
    assert judge("Pack 3S 2200 mAh", {}, (parts["F1"],)).category == "lithium_battery"


def test_the_symbol_is_believed_before_harmless_words_and_never_makes_a_danger_harmless() -> None:
    parts = {one.ref: one for one in wiring_of(rig.work(), rig.NETLIST).parts}
    assert judge("Plain board", {}, (parts["F1"],)).category == "fuse"
    assert judge("Lithium pack", {}, (parts["BT1"],)).category == "lithium_battery"
    assert judge("Glow plug battery, NiMH", {}, (parts["R1"],)).category == "battery"


@pytest.mark.parametrize(
    ("text", "also", "category"),
    [
        ("Battery pack 2S 2200 mAh", (), "lithium_battery"),
        ("Battery pack, 2S LiPo", (), "lithium_battery"),
        ("Battery pack", ("2S Li-ion 7.4 V",), "lithium_battery"),
        ("Battery pack, 5 x AA NiMH", (), "battery"),
        ("Battery pack", ("NiMH 6 V",), "battery"),
        ("NiMH battery pack", ("LiPo 7.4 V",), "lithium_battery"),
        ("Battery pack, nickel plated contacts", (), "lithium_battery"),
        ("3S 2200 mAh pack", (), "lithium_battery"),
        ("Battery in SLA printed case", (), "lithium_battery"),
        ("Battery (not alkaline)", (), "lithium_battery"),
        ("Battery, replaces the old alkaline ones", (), "lithium_battery"),
        ("12 V SLA battery", (), "battery"),
        ("NiMH battery 7.4 V", (), "lithium_battery"),
    ],
)
def test_a_battery_is_lithium_unless_its_whole_record_says_what_else_it_is(
    text: str, also: tuple[str, ...], category: str
) -> None:
    judged = judge(text, {}, also=also)
    assert judged.category == category


def test_a_lithium_cell_is_known_by_its_part_number_alone() -> None:
    assert judge("Rechargeable, 3.6 V", {}, number="INR18650-30Q").category == "lithium_battery"
    assert judge("Glow tube", {}, number="21700").category is None


def _component(facts: Collected, ref: str) -> WiredJudged:
    (found,) = [one for one in facts.components if one.ref == ref]
    return found


def test_every_wired_component_is_judged_with_or_without_a_find_record() -> None:
    bare = rig.LAMP.replace(
        "  )\n  (nets\n",
        rig.comp("BT2", "INR18650 cell", "lamp:Cell")
        + rig.comp("PS1", "HLK-PM01", "Converter_ACDC:HLK-PM01")
        + rig.comp("X1", "thing", "lamp:Thing")
        + "  )\n  (nets\n",
    )
    work = rig.work({rig.NETLIST: bare.encode()})
    facts = _facts(work)
    assert [one.ref for one in facts.components] == [
        "BT1",
        "F1",
        "C1",
        "U1",
        "R1",
        "BT2",
        "PS1",
        "X1",
    ]
    said = {one.ref: one.safety.category for one in facts.components}
    assert said["BT2"] == "lithium_battery"
    assert said["PS1"] == "mains"
    assert said["X1"] is None
    pack = _component(facts, "BT1")
    assert (pack.part_number, pack.safety.rating) == ("PACK-7V4", Figure(value=7.4, unit="V"))
    assert '(ref "BT2")' in _line(work, _component(facts, "BT2").place)


def test_a_component_s_polarity_is_its_own() -> None:
    cap = _component(_facts(rig.work()), "C1").safety
    assert (cap.category, cap.plus, cap.minus) == ("polarised_capacitor", "+5V", "GND")


@pytest.mark.parametrize("name", ["electrical.also", "electrical.zz"])
def test_a_rating_two_records_disagree_on_is_a_conflict_and_no_rating(name: str) -> None:
    again = rig.record(
        name, rig.offer("FUSE-2A", "Fuse 2 A", ratings=rig.rated(rated_current=(3, "A")))
    )
    facts = _facts(rig.work({f".physgate/find/{name}.json": again}))
    assert _buy(facts, "FUSE-2A").safety.rating is None
    assert _component(facts, "F1").safety.rating is None
    (gap,) = [one for one in facts.gaps if one.about == "FUSE-2A"]
    assert gap.kind == "conflict"
    assert "rated_current" in gap.text
    assert "2 A and 3 A" in gap.text
    assert len(gap.places) == 2


def test_a_record_that_calls_a_fuse_s_current_two_things_gives_no_rating() -> None:
    ratings = rig.rated(rated_current=(2, "A"), current_rating=(4, "A"))
    one = rig.record("electrical.fuse", rig.offer("FUSE-2A", "Fuse 2 A", ratings=ratings))
    facts = _facts(rig.work({".physgate/find/electrical.fuse.json": one}))
    assert _buy(facts, "FUSE-2A").safety.rating is None
    assert [g.kind for g in facts.gaps if g.about == "FUSE-2A"] == ["conflict"]


def test_a_rating_in_milliamperes_is_the_same_rating_in_amperes() -> None:
    ratings = {"rated_current": (Figure(value=800, unit="mA"),)}
    assert judge("Fuse 800 mA", ratings).rating == Figure(value=0.8, unit="A")
    assert judge("Fuse", {"rated_current": (Figure(value=8, unit="K"),)}).rating is None


@pytest.mark.parametrize(
    ("value", "text", "rated", "rating", "over"),
    [
        ("Fuse 2 A", "Fuse, slow", 5, None, (2, 5)),
        ("Fuse", "Fuse 2 A", 5, None, (2, 5)),
        ("Fuse 2A", "Fuse 2 A in a holder (10 A)", 2, 2, ()),
        ("Fuse", "Fuse 2 A in a holder (10 A)", None, None, ()),
        ("2 A", "Fuse", None, 2, ()),
        ("500 mA", "Fuse", 0.5, 0.5, ()),
    ],
)
def test_every_source_of_a_rating_counts_and_none_is_stated_where_they_disagree(
    value: str, text: str, rated: float | None, rating: float | None, over: tuple[float, ...]
) -> None:
    parts = {one.ref: one for one in wiring_of(rig.work(), rig.NETLIST).parts}
    wired = parts["F1"].model_copy(update={"value": value, "description": None})
    stated = {} if rated is None else {"rated_current": (Figure(value=rated, unit="A"),)}
    judged = judge(text, stated, (wired,))
    assert judged.category == "fuse"
    assert (None if judged.rating is None else judged.rating.value) == rating
    assert tuple(one.value for one in judged.over) == over


def test_a_component_without_a_record_whose_own_words_disagree_is_an_open_point() -> None:
    bare = rig.LAMP.replace(
        '(value "2 A")', '(value "2 A")\n      (description "fuse 5 A")'
    ).replace("Maker FUSE-2A (fast)", "UNKNOWN")
    facts = _facts(rig.work({rig.NETLIST: bare.encode()}))
    fuse = _component(facts, "F1").safety
    assert (fuse.category, fuse.rating) == ("fuse", None)
    assert "2 A and 5 A" in " ".join(g.text for g in facts.gaps if g.about == "F1")


def test_a_netlist_that_says_another_rating_than_the_record_is_an_open_point() -> None:
    one = rig.record(
        "electrical.fuse",
        rig.offer("FUSE-2A", "Fuse, slow", ratings=rig.rated(rated_current=(5, "A"))),
    )
    facts = _facts(rig.work({".physgate/find/electrical.fuse.json": one}))
    assert _buy(facts, "FUSE-2A").safety.rating is None
    (gap,) = [g for g in facts.gaps if g.about == "FUSE-2A"]
    assert gap.kind == "conflict"
    assert "2 A and 5 A" in gap.text


def test_a_fuse_holder_s_current_is_never_the_fuse_s() -> None:
    held = judge("Inline fuse holder 5x20", {"rated_current": (Figure(value=10, unit="A"),)})
    assert (held.category, held.rating) == ("fuse", None)
    assert "holder" in held.why


def test_a_key_written_with_an_escape_is_a_gap_and_its_part_is_kept() -> None:
    name = ".physgate/find/electrical.pack.json"
    data = rig.files()[name].replace(b'"part_number"', b'"part_\\u006eumber"', 1)
    facts = _facts(rig.work({name: data}))
    assert _buy(facts, "PACK-7V4").safety.category == "lithium_battery"
    assert _buy(facts, "PACK-7V4").offers[0].place.line is None
    (gap,) = [one for one in facts.gaps if one.about == name]
    assert gap.kind == "unreadable"


def test_a_rating_named_as_the_part_number_does_not_move_its_line() -> None:
    name = ".physgate/find/electrical.fuse.json"
    ratings = rig.rated(part_number=(7, "1"), rated_current=(2, "A"))
    one = rig.record("electrical.fuse", rig.offer("FUSE-2A", "Fuse 2 A", ratings=ratings))
    facts = _facts(rig.work({name: one}))
    assert _buy(facts, "FUSE-2A").offers[0].place.line is None
    assert [g.kind for g in facts.gaps if g.about == name] == ["unreadable"]


@pytest.mark.parametrize("count", [-1, 2.5])
def test_a_count_that_is_none_is_a_gap(count: float) -> None:
    name = "modules/mechanical/find/mechanical.screw.json"
    one = rig.record(
        "mechanical.screw",
        rig.offer("SCREW-M3", "Cap screw", ratings=rig.rated(quantity_needed=(count, "1"))),
    )
    facts = _facts(rig.work({name: one}))
    assert _buy(facts, "SCREW-M3").count is None
    (gap,) = [g for g in facts.gaps if g.about == "SCREW-M3"]
    assert f"{count}" in gap.text


# -- reading the work ----------------------------------------------------------------------------


def test_the_work_is_the_commit_s_bytes_and_not_the_folder_s(tmp_path: Path) -> None:
    def git(*args: str) -> str:
        who = ("-c", "user.name=a", "-c", "user.email=a@example.invalid")
        ran = subprocess.run(
            ["git", *who, *args], cwd=tmp_path, check=True, capture_output=True, text=True
        )
        return ran.stdout.strip()

    git("init", "-q")
    (tmp_path / "a.txt").write_text("committed\n")
    (tmp_path / "link").symlink_to("a.txt")
    git("add", "a.txt", "link")
    git("commit", "-q", "-m", "one")
    head = git("rev-parse", "HEAD")
    (tmp_path / "a.txt").write_text("changed later\n")
    work = committed(tmp_path, head)
    assert work.names == ("a.txt",)
    assert work.read("a.txt") == b"committed\n"
    with pytest.raises(WorkError, match="no file"):
        work.read("link")
    with pytest.raises(WorkError, match="full id"):
        committed(tmp_path, "HEAD")


def test_a_run_s_python_is_read_and_never_run(tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    text = (
        f"import pathlib\npathlib.Path({str(ran)!r}).write_text('x')\n"
        "WIDTH = 4\nTWICE = 1\nTWICE = 2\n"
        "PLACES = [\n    ('foot', WIDTH, -2.5),\n    ('stand', WIDTH * 2, make()),\n"
        "    ('twice', TWICE),\n]\n"
    )
    said = Literals(text.encode(), "places.py")
    assert not ran.exists()
    width = said.value("WIDTH")
    assert width is not None
    assert (width.value, width.line) == (4, 3)
    assert said.value("TWICE") is None
    assert [(one.value, one.line) for one in said.rows("PLACES")] == [
        (("foot", 4, -2.5), 7),
        (("stand", NOT_STATED, NOT_STATED), 8),
        (("twice", NOT_STATED), 9),
    ]


def test_lists_that_name_each_other_are_read_to_a_limit() -> None:
    lines = ["a0 = [1, 1, 1, 1, 1, 1, 1, 1, 1, 1]"]
    lines += [f"a{n} = [{', '.join([f'a{n - 1}'] * 10)}]" for n in range(1, 12)]
    assert Literals("\n".join(lines).encode(), "wide.py").value("a11") is not None


_ROWS = "P = [('a', 1), ('b', 2)]\nN = 3\n"


@pytest.mark.parametrize(
    "after",
    [
        "P[0] = 9",
        "P.append(2)",
        "del P[0]",
        "P[1] += 1",
        "P += [2]",
        "P[:] = []",
        "for P[0] in (1, 2):\n    pass",
        "Q = P\nQ.append(2)",
        "Q = P[:]",
        "Q = [P]\nQ[0].append(2)",
        "Q = {}\nQ['a'] = P\nQ['a'].append(2)",
        "(P if N else [])[0].append(2)",
        "(Q := P).append(2)",
        "add = P.append\nadd(2)",
        "add = getattr(P, 'append')",
        "import json\njson.other(rows=P)",
        "import random\nrandom.shuffle(P)",
        "import operator\noperator.setitem(P, 0, 1)",
        "def f(held):\n    held.append(2)\nf(P)",
        "def f(held=P):\n    held.append(2)\nf()",
        "def f():\n    P.append(2)",
        "def f():\n    return P\nf().append(2)",
        "def f():\n    yield P",
        "f = lambda: P\nf().append(2)",
        "class A:\n    rows = P\nA.rows.append(2)",
        "list(map(change, [P]))",
        "list(map(P.append, [2]))",
        "def len(held):\n    held.append(2)\nlen(P)",
        "def f(len):\n    len(P)",
        "import other\nother.rows = P",
        "import sys\nsys.modules[__name__].P.append(2)",
        "import sys as s\ns.modules[__name__].P.append(2)",
        "from sys import modules\nmodules[__name__].P.append(2)",
        "import sys\ngetattr(sys, 'modules')[__name__].P.append(2)",
        "import sys\nsys._getframe().f_globals['P'].append(2)",
        "import importlib\nimportlib.import_module('p').P.append(2)",
        "import p\np.P.append(2)",
        "from . import p\np.P.append(2)",
        "import __main__\n__main__.P.append(2)",
        "exec('P.append(2)')",
        "eval('P.append(2)')",
        "run = exec\nrun('P.append(2)')",
        "import builtins\nbuiltins.exec('P.append(2)')",
        "globals()['P'] = 3",
        "vars()['P'] = 3",
        "f.__globals__['P'].append(2)",
        "from m import *",
        "try:\n    pass\nexcept OSError as P:\n    pass",
        "match 3:\n    case P:\n        pass",
    ],
)
def test_a_list_with_any_use_that_may_change_it_is_not_readable(after: str) -> None:
    said = Literals(f"{_ROWS}{after}\n".encode(), "p.py")
    assert said.value("P") is None
    assert said.rows("P") == ()
    assert said.changed("P")


@pytest.mark.parametrize("held", ["[[1], 2]", "[([1], 2)]", "{'a': [1]}", "[*OTHER]", "{**OTHER}"])
def test_a_list_that_holds_another_one_is_not_readable(held: str) -> None:
    # Whoever is handed an entry could change it, so no use of the outer list proves anything.
    said = Literals(f"OTHER = []\nP = {held}\n".encode(), "p.py")
    assert said.changed("P") or said.rows("P") == (Stated(NOT_STATED, 2),)


@pytest.mark.parametrize(
    "after",
    [
        "print(len(P))",
        "for name, _ in P:\n    print(name)",
        "OTHER = [a for a, _ in P]\nOTHER.append(N)",
        "def f():\n    held = sorted(P)\n    held.append(P[0])\n    return held",
        "ANY = ('a', 1) in P",
        "import sys\nprint(sys.argv)",
    ],
)
def test_a_list_that_is_only_read_stays_readable(after: str) -> None:
    said = Literals(f"{_ROWS}{after}\n".encode(), "p.py")
    assert [one.value for one in said.rows("P")] == [("a", 1), ("b", 2)]
    assert not said.changed("P")
    held = said.value("N")
    assert held is not None
    assert held.value == 3
    assert not said.changed("NOT_THERE")


def _beside(other: str) -> Literals:
    work = held("0" * 40, {"m/p.py": _ROWS.encode(), "m/other.py": other.encode()})
    return Literals(_ROWS.encode(), "m/p.py", work)


@pytest.mark.parametrize(
    "other",
    [
        "from p import P\nP.append(3)",
        "from m.p import P as Q\nQ[0] = 9",
        "from .p import P\ndef f():\n    return P",
        "import p\np.P.append(3)",
        "from m import p\np.P[0] = 9",
        "import p\np.P = []",
        "import p as q\ndel q.P",
        "import p\nchange(p.P)",
        "from p import *\nP.append(3)",
        "import p\nsetattr(p, 'P', [])",
        "import p\nvars(p)['P'] = []",
        "import p\ngetattr(p, 'P').append(3)",
        "import p\ngetattr(p, a + b).append(3)",
        "x = __import__(name)\nx.P.append(3)",
        "import importlib\nx = importlib.import_module(name)\nx.P = []",
        "from importlib import import_module\nsetattr(import_module(name), 'P', [])",
        "x = __import__('p')\nx.P = []",
        "import p\nimport importlib.util",
        "import p\nfrom importlib import import_module as take",
        "import p\ntake = __import__\ntake('p')",
        "import p\nimport importlib as i",
    ],
)
def test_a_list_another_file_of_the_run_may_change_is_not_readable(other: str) -> None:
    assert _beside(other).changed("P")


def test_a_list_changed_under_a_name_handed_on_by_a_third_file_is_not_readable() -> None:
    files = {
        "p.py": _ROWS, "b.py": "from p import P as Q\n", "c.py": "from b import Q\nQ.append(3)\n",
    }  # fmt: skip
    work = held("0" * 40, {name: text.encode() for name, text in files.items()})
    assert Literals(_ROWS.encode(), "p.py", work).changed("P")


def test_a_value_other_files_only_read_or_never_name_stays_readable() -> None:
    other = "import p\nfrom p import P, N\nfor a, _ in P:\n    print(a, p.P[0], p.N)\n"
    said = _beside(other + "class A:\n    def f(self):\n        self.M = 3\n")
    assert len(said.rows("P")) == 2
    assert said.value("N") is not None
    assert _beside("import p\np.N = 4\n").changed("N")
    # A file taken by a name that is worked out is only taken, until something is given anew.
    taken = (
        "import p\nimport importlib\n__import__(a).build()\nimportlib.import_module(b).build()\n"
    )
    assert len(_beside(taken).rows("P")) == 2
    assert _beside(taken + "getattr(args, 'M')\n").value("N") is not None
    assert _beside(taken + "x.N = 4\n").changed("N")
    # A file that is not Python runs nowhere.
    assert not _beside("def (").changed("P")


_SETS = "import sys\nimport params as q\nsetattr(q, 'P', [])\n"


@pytest.mark.parametrize(
    ("chain", "beside", "changed"),
    [
        # Two folders have a params.py, and the file looks for its own in the other one.
        ("sys.path.insert(0, '../control')\n", "", False),
        # It names this one's folder too, itself or by a file beside it, or by a full name.
        ("sys.path.insert(0, 'control')\nsys.path.append('mech')\n", "", True),
        ("sys.path.insert(0, 'control')\n", "import sys\nsys.path.insert(0, 'x/mech')\n", True),
        ("sys.path.insert(0, 'control')\nfrom mech import params\n", "", True),
        # Nothing says which of the two it means.
        ("", "", True),
    ],
)
def test_a_file_that_changes_another_folder_s_file_of_the_same_name_leaves_this_one_readable(
    chain: str, beside: str, *, changed: bool
) -> None:
    files = {
        "mech/params.py": _ROWS, "control/params.py": _ROWS, "all/chain.py": _SETS + chain,
        "all/common.py": beside,
    }  # fmt: skip
    work = held("0" * 40, {name: text.encode() for name, text in files.items()})
    assert Literals(_ROWS.encode(), "mech/params.py", work).changed("P") is changed
    assert Literals(_ROWS.encode(), "control/params.py", work).changed("P")


def test_a_file_that_is_no_python_is_refused() -> None:
    with pytest.raises(WorkError, match="is not Python"):
        Literals(b"def (", "bad.py")
