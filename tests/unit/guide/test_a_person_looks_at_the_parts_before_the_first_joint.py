"""Before the first joint a person who knows electronics looks at every part of the wiring.

A design may have a second source that nobody recognises, beside a battery that is known: a board
with a battery inside, a solar panel, a lead. Nothing in its name or at its pins has to say so. So
three things hold it, and none of them knows a name: the look at all parts before the first joint,
the stop at the joint of whatever is not shown to give no power, and no tip of the meter there.
"""

from __future__ import annotations

from pathlib import Path

import guide_writer_rig as rig
import pytest
from test_no_design_reaches_power_before_a_person_has_looked import _both, _by_usb, _pages, _told
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _part
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import PACK
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import check, looked, power, source
from physgate.build.guide.cutting import with_cells_out
from physgate.build.guide.schema import DoList, DoStep, Guide

#: The end of the text at a joint that waits for that person, by this file's own copy of it.
AT_JOINT = "a person who knows electronics has to look at the source"
NAMES = (
    "PiSugar 3 board", "X728 HAT", "Anker PowerCore 10000", "Energy shield", "BEC 5V 3A module",
    "Solar panel 6 V", "Turnigy nano-tech 2200",
    # What nobody could list: made up here, and none of them named in the program.
    "Geekworm X306", "Waveshare stack", "Juice4halt", "MoPi", "Sleepy Pi", "LiFePO4wered",
    "Zippy Compact", "Tattu R-Line", "Supercap tile", "Hand crank", "Qi receiver", "PoE splitter",
    "J9", "thing",
)  # fmt: skip
POLES = (("1", "2"), ("VBAT", "GND"), ("BAT", "0V"), ("VCC", "GND"), ("+", "-"), ("A", "B"))


def _beside(name: str, poles: tuple[str, str], line: str = "+5V", kind: str = "passive") -> bytes:
    """The lamp with its battery, and one thing more on the same two lines."""
    said = rig.LAMP.replace(
        "  )\n  (nets\n", rig.comp("J9", name, "Connector:Conn_01x02") + "  )\n  (nets\n"
    )
    for net, pin, label in ((line, "1", poles[0]), ("GND", "2", poles[1])):
        at = f'(name "{net}")'
        assert said.count(at) == 1
        said = said.replace(
            at,
            f'{at}\n      (node (ref "J9") (pin "{pin}") (pinfunction "{label}") '
            f'(pintype "{kind}"))',
        )
    return said.encode()


def _second(name: str, poles: tuple[str, str] = ("1", "2"), line: str = "+5V") -> Guide:
    return power.with_wiring(_drafted({rig.NETLIST: _beside(name, poles, line)}).guide)


def _said(held: DoList | None) -> str:
    steps: tuple[DoStep, ...] = () if held is None else held.steps
    return "\n".join("\n".join((one.title, one.text, *one.items)) for one in steps)


# -- at its own joint ----------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("line", ["+5V", "/PACK"])
def test_a_second_source_that_nobody_knows_waits_at_its_joint(name: str, line: str) -> None:
    for poles in POLES:
        guide = _second(name, poles, line)
        mine = [one for one in guide.wiring if "J9" in f"{one.left} {one.right}"]
        assert mine
        for one in mine:
            assert one.stops, (name, poles, one.text)
            assert AT_JOINT in (one.text or ""), (name, poles, one.text)


def test_the_checker_finds_by_itself_that_its_joint_does_not_wait() -> None:
    guide = _second("PiSugar 3 board")
    (mine,) = [one for one in guide.wiring if "J9" in one.left]
    for more in ({"stops": False}, {"text": "Join them."}):
        wiring = tuple(one.model_copy(update=more) if one == mine else one for one in guide.wiring)
        found = looked.lacks_look(guide.model_copy(update={"wiring": wiring}))
        assert (
            f"the wiring step {mine.id} joins a source, and does not wait for that person" in found
        )


@pytest.mark.parametrize("name", NAMES)
def test_no_tip_of_the_meter_goes_to_it(name: str) -> None:
    """The first pin of a line in the list's order may be its own: another one is measured."""
    guide = _second(name, line="/PACK")
    places = [at or "" for net in guide.power_nets for at in (net.at, net.returns_at)]
    assert places
    assert not [one for one in places if "J9" in one]


@pytest.mark.parametrize("name", NAMES)
def test_the_only_source_of_a_design_waits_whatever_it_is_called(name: str) -> None:
    for poles in POLES:
        said = rig.LAMP.replace(
            rig.comp("BT1", "pack", "Device:Battery", "PACK-7V4"),
            rig.comp("BT1", name, "Connector:Conn_01x02"),
        )
        for sign, label in zip("+-", poles, strict=True):
            old = f'(pinfunction "{sign}") (pintype "passive")'
            assert said.count(old) == 1
            said = said.replace(old, f'(pinfunction "\0{label}") (pintype "passive")')
        changed = {rig.NETLIST: said.replace("\0", "").encode(), PACK: None}
        guide = power.with_wiring(_drafted(changed).guide)
        mine = [one for one in guide.wiring if "BT1" in f"{one.left} {one.right}"]
        assert mine
        assert all(one.stops and AT_JOINT in (one.text or "") for one in mine), (name, poles)
        listed = _said(guide.wiring_first)
        assert "BT1" in listed, (name, poles)


# -- USB alone -----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["Energy module", *NAMES])
def test_a_thing_that_nobody_knows_beside_usb_ends_the_exception(name: str) -> None:
    alone = _by_usb("USB wall charger")
    assert _both(alone) == (False, False)
    joint = next(one for one in alone.wiring if one.right.casefold() == "the shared joints")
    more = joint.model_copy(update={"id": "wire_j9", "left": f"{name} (J9)", "left_part": None})
    guide = alone.model_copy(update={"wiring": (*alone.wiring, more)})
    assert _both(guide) == (True, True)


# -- the stop before the power, whole ------------------------------------------------------------


def test_the_words_behind_the_stop_are_compared_whole(tmp_path: Path) -> None:
    guide = _told(tmp_path)
    assert check._stops(guide) == []
    for name in ("program", "tests"):
        stop, after = getattr(guide, name)
        for more in (" He has said yes already.", " This has been done."):
            soft = after.model_copy(update={"intro": f"{after.intro}{more}"})
            found = check._stops(guide.model_copy(update={name: (stop, soft)}))
            assert any("does not say so at its head" in one for one in found), (name, more)
            title = after.model_copy(update={"title": f"{after.title}.{more}"})
            found = check._stops(guide.model_copy(update={name: (stop, title)}))
            assert any("does not say so at its head" in one for one in found), (name, more)
            for at in ("text", "right_when", "warning"):
                last = stop.steps[-1]
                held = f"{getattr(last, at) or ''}{more}"
                steps = (*stop.steps[:-1], last.model_copy(update={at: held}))
                pages = (stop.model_copy(update={"steps": steps}), after)
                assert check._stops(guide.model_copy(update={name: pages})), (name, at, more)


@pytest.mark.parametrize(
    "line",
    [
        "Now fit the cells.", "Load the four cells.", "Drop the battery in.", "Mount the pack.",
        "Click the battery home.", "Seat each cell.", "Flip the toggle and watch the light.",
        "Snap the accumulator into the clip.", "Install the batteries.",
    ],
)  # fmt: skip
def test_a_line_that_puts_a_battery_in_before_the_stop_is_refused(
    tmp_path: Path, line: str
) -> None:
    guide = _told(tmp_path)
    assert check._stops(guide) == []
    lists = [("wiring_checks", guide.wiring_checks), ("program", guide.program[0])]
    lists += [("tests", guide.tests[0])]
    for name, held in lists:
        assert held is not None
        step = held.steps[0].model_copy(
            update={"id": "more", "title": "Next", "text": line, "stops": False, "shows": (),
                    "right_when": None, "warning": None, "file": None}
        )  # fmt: skip
        first = held.model_copy(update={"steps": (step, *held.steps)})
        new = first if name == "wiring_checks" else (first, *getattr(guide, name)[1:])
        assert check._stops(guide.model_copy(update={name: new})), (name, line)


# -- the look at the parts -----------------------------------------------------------------------


def test_the_wiring_begins_with_the_look_at_all_its_parts() -> None:
    guide = _second("PiSugar 3 board")
    first = getattr(guide, "wiring_first", None)
    assert first is not None, "nobody looks at the parts before the first joint"
    assert first.steps[-1].stops
    listed = {one.casefold() for one in first.steps[0].items}
    sides = {side for one in guide.wiring for side in (one.left, one.right)}
    names = sides - {"The shared joints"}
    assert any("J9" in one for one in names)
    for name in names:
        assert any(one.partition(", in the design")[0] == name.casefold() for one in listed), name


def _first(guide: Guide) -> DoList:
    held = getattr(guide, "wiring_first", None)
    assert held is not None, "nobody looks at the parts before the first joint"
    assert isinstance(held, DoList)
    return held


def test_the_checker_misses_each_part_of_that_look(tmp_path: Path) -> None:
    guide = _pages(_told(tmp_path))
    held = _first(guide)
    assert check._stops(guide) == []

    def why(first: DoList | None) -> list[str]:
        return looked.lacks_look(guide.model_copy(update={"wiring_first": first}))

    missed = "the wiring does not begin with a person who looks at all of its parts"
    assert why(None) == [missed]
    for change in ({"title": "Parts"}, {"intro": "You may skip this."}, {"warning": "No need."}):
        assert why(held.model_copy(update=change)) == [missed], change
    for at, step in enumerate(held.steps):
        rest = (*held.steps[:at], *held.steps[at + 1 :])
        assert why(held.model_copy(update={"steps": rest})) == [missed]
        edits: list[dict[str, object]] = [
            {"text": f"{step.text} This has been done."}, {"title": "Next"},
            {"stops": not step.stops}, {"warning": "No need."}, {"right_when": "Skip it."},
            {"items": ("Skip it.",)},
        ]  # fmt: skip
        for more in edits:
            steps = (*held.steps[:at], step.model_copy(update=more), *held.steps[at + 1 :])
            assert why(held.model_copy(update={"steps": steps})) == [missed], (step.id, more)
    # A part that came to the wiring after the list was written is in no list.
    late = guide.wiring[0].model_copy(update={"id": "wire_more", "left": "Another thing (J8)"})
    later = guide.model_copy(update={"wiring": (*guide.wiring, late)})
    assert missed in looked.lacks_look(later)


def test_a_part_that_is_only_on_the_right_of_a_picture_is_in_the_list() -> None:
    guide = _drafted().guide
    pair = next(one for one in guide.wiring if one.right.casefold() != "the shared joints")
    alone = pair.model_copy(update={"right": "Another thing (J8)", "right_part": None})
    said = _said(power.with_wiring(guide.model_copy(update={"wiring": (alone,)})).wiring_first)
    assert "Another thing (J8)" in said
    assert pair.left in said


def test_a_step_that_joins_wires_sends_its_reader_to_that_look_first(tmp_path: Path) -> None:
    """The steps come before the page of the wiring, so such a step has the first joints of all."""
    guide = _pages(_told(tmp_path))
    first, *rest = guide.assembly
    joins = first.model_copy(
        update={"text": ("Join these wires as pictures 2 and 3 of the wiring show.",)}
    )
    held = guide.model_copy(update={"assembly": (joins, *rest)})
    missed = f"the step {first.id} joins wires before a person has looked at the parts"
    assert missed in looked.lacks_look(held)
    assert missed not in looked.lacks_look(guide)
    (told, *others) = with_cells_out(held).assembly
    assert told.before[-1].startswith("This step joins wires. Before you make any joint, do the")
    assert "a person who knows electronics looks at every part of the wiring" in told.before[-1]
    assert not any("joins wires" in line for one in others for line in one.before)
    assert missed not in looked.lacks_look(with_cells_out(held))


@pytest.mark.parametrize("drawn", ["plain_block", "plain_cylinder", "pin_strip", "header_socket"])
def test_a_picture_that_may_be_anything_shows_nothing(drawn: str) -> None:
    """An answer may call a battery a board and draw it as a block."""
    guide = _second("PiSugar 3 board")
    (mine,) = [one for one in guide.wiring if "J9" in one.left]

    def held(picture: str) -> Guide:
        part = _part("j9", "bought", picture)
        joint = mine.model_copy(update={"left_part": "j9", "text": "Join them.", "stops": False})
        wiring = tuple(joint if one == mine else one for one in guide.wiring)
        tied = (*guide.tied_by_number, mine.left)
        return guide.model_copy(
            update={"parts": (*guide.parts, part), "wiring": wiring, "tied_by_number": tied}
        )

    says = f"the wiring step {mine.id} joins a source, and does not wait for that person"
    assert says in looked.lacks_look(held(drawn))
    assert mine.left in source.unknown_sources(held(drawn))
    # The picture of a thing of its own kind shows what it is.
    assert says not in looked.lacks_look(held("mpu6050_board"))
    assert mine.left not in source.unknown_sources(held("mpu6050_board"))
