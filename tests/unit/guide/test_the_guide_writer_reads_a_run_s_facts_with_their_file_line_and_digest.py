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
from physgate.build.guide.writer.facts import Collected, Figure, Place, ShoppingFact
from physgate.build.guide.writer.literals import NOT_STATED, Literals
from physgate.build.guide.writer.made import pieces_of, placed_of
from physgate.build.guide.writer.netlist import colour_of, label_of, volts_of, wiring_of
from physgate.build.guide.writer.safety import by_words, judge
from physgate.build.guide.writer.work import Work, WorkError, committed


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
    ],
)
def test_a_part_s_own_words_give_its_category_or_none_at_all(
    text: str, category: str | None
) -> None:
    assert by_words(text) == category


def test_the_symbol_is_believed_before_harmless_words_and_never_makes_a_danger_harmless() -> None:
    parts = {one.ref: one for one in wiring_of(rig.work(), rig.NETLIST).parts}
    assert judge("Plain board", {}, (parts["F1"],)).category == "fuse"
    assert judge("Lithium pack", {}, (parts["BT1"],)).category == "lithium_battery"
    assert judge("Glow plug battery", {}, (parts["R1"],)).category == "battery"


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


def test_a_file_that_is_no_python_is_refused() -> None:
    with pytest.raises(WorkError, match="is not Python"):
        Literals(b"def (", "bad.py")
