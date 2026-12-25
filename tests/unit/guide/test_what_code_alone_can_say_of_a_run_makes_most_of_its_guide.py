"""The guide before any AI is asked: parts, shopping, files, wires and open points from records.

The lamp stand of the rig, with a wiring list that can be made to name what no other record does.
"""

from __future__ import annotations

import guide_writer_rig as rig
import pytest

from physgate.build.guide.schema import FromLog, Guide, SafetyCategory
from physgate.build.guide.warnings import dangerous, faults, warned
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.draft import Draft, draft, without_steps
from physgate.build.guide.writer.places import resolve
from physgate.build.guide.writer.references import Bought, References

ONLY_WIRED = "Only the design's wiring list names it"


def _drafted(
    changed: dict[str, bytes | None] | None = None, bought: tuple[Bought, ...] = ()
) -> Draft:
    work = rig.work(changed)
    collected = collect(work, b"")
    return draft(work, collected, resolve(work, collected, References(bought=bought)))


def _wired(*parts: str, nets: str = "") -> dict[str, bytes | None]:
    """The rig's netlist with more components, and nets of theirs."""
    text = rig.LAMP.replace("  )\n  (nets\n", "".join(parts) + "  )\n  (nets\n" + nets)
    return {rig.NETLIST: text.encode()}


def _part(guide: Guide, words: str) -> tuple[str, SafetyCategory | None]:
    (one,) = [one for one in guide.parts if words in one.name]
    return one.id, None if one.safety is None else one.safety.category


# -- a part that only the wiring names -----------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "symbol", "category"),
    [
        ("LiPo 2S 450 mAh", "lib:Thing", "lithium_battery"),
        ("9 V", "Device:Battery", "lithium_battery"),
        ("5 V supply module", "lib:Thing", "supply"),
        ("Gearmotor 12 V", "Motor:Motor_DC", "motor"),
    ],
)
def test_a_danger_that_only_the_wiring_names_is_listed_bought_and_warned_of(
    value: str, symbol: str, category: str
) -> None:
    guide = _drafted(_wired(rig.comp("X9", value, symbol))).guide
    name, said = _part(guide, "X9)")
    assert said == category
    (left,) = [one for one in guide.unplaced if one.part == name]
    assert ONLY_WIRED in left.why
    assert left.count is not None
    assert left.count.value == 1
    (line,) = [one for one in guide.shopping if any(g.part == name for g in one.gives)]
    assert line.safety is not None
    held = warned(guide)
    said_there = [
        *next(one.rule_warnings for one in held.shopping if one.id == line.id),
        *held.wiring_rule_warnings,
        *held.rule_warnings,
    ]
    assert said_there


def test_mains_that_only_the_wiring_names_ends_every_step_that_powers_or_joins() -> None:
    changed = _wired(rig.comp("PS1", "Power module 230 VAC to 5 V", "lib:Thing"))
    guide = _drafted(changed).guide
    assert dangerous(guide)
    assert guide.wiring == ()
    assert guide.rails == ()
    assert guide.wiring_note is None
    held = warned(without_steps(guide))
    assert any(one.rule == "mains" for one in held.rule_warnings)
    assert faults(held) == []


def test_two_alike_that_only_the_wiring_names_are_one_line_of_two() -> None:
    changed = _wired(*(rig.comp(ref, "Gearmotor 6 V", "Motor:Motor_DC") for ref in ("M1", "M2")))
    guide = _drafted(changed).guide
    name, _ = _part(guide, "M1, M2)")
    (line,) = [one for one in guide.shopping if any(g.part == name for g in one.gives)]
    assert line.gives[0].count is not None
    assert line.gives[0].count.value == 2


def test_a_harmless_part_that_only_the_wiring_names_is_no_line_of_its_own() -> None:
    before = {one.id for one in _drafted().guide.parts}
    after = _drafted(_wired(rig.comp("R7", "4k7", "Device:R"))).guide
    assert {one.id for one in after.parts} == before


def test_a_component_without_a_number_is_the_shopping_line_its_words_describe() -> None:
    find = ".physgate/find/electrical.motor.json"
    offer = rig.offer("MOT-1", "Small gearmotor 6 V, 100:1, with a long shaft")
    changed = _wired(rig.comp("M1", "Gearmotor 6 V 100:1 small", "Motor:Motor_DC"))
    guide = _drafted(changed | {find: rig.record("electrical.motor", offer)}).guide
    assert not any("M1)" in one.name for one in guide.parts)


# -- what the wiring leaves out ------------------------------------------------------------------


def test_a_powered_part_the_wiring_leaves_out_is_named_in_the_note_and_the_list() -> None:
    find = ".physgate/find/electrical.motor.json"
    changed: dict[str, bytes | None] = {
        find: rig.record("electrical.motor", rig.offer("MOT-1", "Gearmotor 6 V"))
    }
    guide = _drafted(changed).guide
    name, _ = _part(guide, "Gearmotor")
    assert guide.unwired == (name,)
    assert guide.wiring_note is not None
    assert "covers only these" in guide.wiring_note
    assert "Gearmotor" in guide.wiring_note.partition("does not say how to connect")[2]
    assert any(one.rule == "wiring_missing" for one in warned(guide).wiring_rule_warnings)


def test_a_wiring_that_joins_every_electric_part_needs_no_note() -> None:
    guide = _drafted().guide
    assert guide.unwired == ()
    assert guide.wiring_note is None


def test_a_design_with_no_wiring_list_says_so() -> None:
    guide = _drafted({rig.NETLIST: None}).guide
    assert guide.wiring == ()
    assert guide.wiring_note is not None
    assert "has no wiring list" in guide.wiring_note


# -- the wires -----------------------------------------------------------------------------------


def test_every_joined_pin_is_in_one_wire_and_the_battery_comes_last() -> None:
    guide = _drafted().guide
    ends = [(step.left, wire.start, wire.end) for step in guide.wiring for wire in step.wires]
    assert len(ends) == 7
    assert "(BT1)" in guide.wiring[-1].left + guide.wiring[-1].right
    assert {(one.name, one.colour) for one in guide.rails} == {
        ("+5V", "orange_wire"),
        ("GND", "black_wire"),
    }
    cap = next(one for one in guide.wiring if "(C1)" in one.left)
    assert {(one.start, one.end) for one in cap.wires} == {
        ("plus leg", "+5V"),
        ("minus leg", "GND"),
    }


def test_a_battery_named_first_in_the_wiring_list_is_still_joined_last() -> None:
    nets: dict[str, bytes | None] = {
        rig.NETLIST: (
            '(export (version "E")\n  (components\n'
            + rig.comp("BT1", "pack", "Device:Battery", "PACK-7V4")
            + rig.comp("F1", "2 A", "Device:Fuse", "Maker FUSE-2A (fast)")
            + rig.comp("R1", "10k", "Device:R")
            + rig.comp("R2", "10k", "Device:R")
            + "  )\n  (nets\n"
            + rig.net("/PACK", ("BT1", "1", "+", "passive"), ("F1", "1", None, "passive"))
            + rig.net("/SENSE", ("R1", "1", None, "passive"), ("R2", "1", None, "passive"))
            + "  ))\n"
        ).encode()
    }
    first, last = _drafted(nets).guide.wiring
    assert "(R1)" in first.title
    assert "(BT1)" in last.title


def test_the_battery_s_own_net_is_checked_though_no_pin_on_it_says_it_feeds() -> None:
    nets = {
        one.name: (one.returns, one.volts and one.volts.value)
        for one in _drafted().guide.power_nets
    }
    assert nets == {"/PACK": ("GND", 7.4), "+5V": ("GND", 5.0)}


def test_a_feeding_net_with_no_way_back_is_an_open_point() -> None:
    # Nor does the battery say which of its two ends is which: its minus would tell the line back.
    text = rig.LAMP.replace('"GND"', '"BACK"')
    for end in ("+", "-"):
        text = text.replace(f' (pinfunction "{end}")', "")
    guide = _drafted({rig.NETLIST: text.encode()}).guide
    assert guide.power_nets == ()
    assert any("no net that power returns by" in one.text for one in guide.open_points)


# -- what to get and to make ---------------------------------------------------------------------


def test_every_part_that_is_bought_is_on_one_line_and_every_piece_has_its_file() -> None:
    made = _drafted()
    guide = made.guide
    given = [one.part for item in guide.shopping for one in item.gives]
    assert sorted(given) == sorted(
        one.id for one in guide.parts if one.role in ("bought", "fastener")
    )
    assert {one.file for one in guide.files} == set(made.files)


def test_a_shopping_line_says_where_its_record_is_and_what_else_that_offers() -> None:
    guide = _drafted().guide
    (line,) = [one for one in guide.shopping if "FUSE-2A" in one.name]
    assert line.why == (
        "The design uses it. Its own record of it is in the file "
        ".physgate/find/electrical.fuse.json, line 7."
    )
    assert line.note is not None
    assert "2026-01-05" in line.note
    assert "CLIP-1" in line.note


def test_a_battery_brings_its_charger_and_a_printed_part_its_printer() -> None:
    supplies = {two for one in _drafted().guide.shopping for two in one.supplies}
    assert {"battery_charger", "battery_bag", "multimeter", "filament"} <= supplies


# -- what is left open ---------------------------------------------------------------------------


def test_alike_gaps_are_one_open_point_with_its_file() -> None:
    guide = _drafted().guide
    texts = [one.text.partition(" This is about")[0] for one in guide.open_points]
    assert len(texts) == len(set(texts))
    assert all(isinstance(one.source, FromLog) or one.source.file for one in guide.open_points)
    # An empty log is a run that did not finish, and its state is not this module's to change.
    assert guide.run is not None
    assert guide.run.state == "unfinished"
