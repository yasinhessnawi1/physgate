"""What a part is called shows nobody that it gives no power.

"Motor pack" may be a motor's battery, and "Fuse PiSugar" a battery board with a fuse. A part that
is a motor, a fuse, a capacitor or a switch by its words alone waits at its joint for the person who
looks at the parts, and no tip of the multimeter goes to it. What shows that it gives none is a
record: the part number of a known part, which gives it a picture of its own kind, or a file that
the run made it to.
"""

from __future__ import annotations

from typing import get_args

import guide_writer_rig as rig
import pytest
from test_a_person_looks_at_the_parts_before_the_first_joint import AT_JOINT, POLES, _beside
from test_no_design_reaches_power_before_a_person_has_looked import _both, _by_usb
from test_the_design_says_which_screw_holds_what_and_an_ai_only_when import _part
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import looked, power, source
from physgate.build.guide.schema import Drawing, Guide, Safety, SafetyCategory, WiringStep

#: Each is a motor, a fuse, a capacitor or a switch by a word of it, and gives power.
NAMES = (
    "Motor pack", "Hand crank generator motor", "Motor battery", "Wind turbine motor",
    "Motorised power brick", "Motor", "Servo PiSugar", "Fuse PiSugar", "Fuse protected bank",
    "Fuse", "Electrolytic bank 5 V", "Polarised capacitor module", "Metal plate", "Sheet X306",
    "Dynamo", "Switch PiSugar", "Sensor", "Resistor pack", "Arduino Micro",
)  # fmt: skip


def _second(name: str, poles: tuple[str, str] = ("1", "2"), line: str = "+5V") -> Guide:
    return power.with_wiring(_drafted({rig.NETLIST: _beside(name, poles, line)}).guide)


def _of(guide: Guide, ref: str) -> list[WiringStep]:
    mine = [one for one in guide.wiring if f"({ref})" in f"{one.left} {one.right}"]
    assert mine, ref
    return mine


def _places(guide: Guide) -> list[str]:
    return [at for net in guide.power_nets for at in (net.at, net.returns_at) if at is not None]


def _waits(one: WiringStep) -> bool:
    return one.stops and AT_JOINT in (one.text or "")


# -- by its words alone --------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("line", ["+5V", "/PACK"])
def test_a_part_known_by_its_words_alone_waits_and_is_not_measured(name: str, line: str) -> None:
    for poles in POLES:
        guide = _second(name, poles, line)
        assert all(map(_waits, _of(guide, "J9"))), (name, poles)
        assert not [one for one in _places(guide) if "J9" in one], (name, poles)
        assert looked.lacks_look(guide) == [], (name, poles)


@pytest.mark.parametrize("name", NAMES)
def test_the_checker_asks_for_the_same_by_a_rule_of_its_own(name: str) -> None:
    guide = _second(name)
    (mine,) = _of(guide, "J9")
    for more in ({"stops": False}, {"text": "Join them."}):
        wiring = tuple(one.model_copy(update=more) if one == mine else one for one in guide.wiring)
        assert (
            f"the wiring step {mine.id} joins a source, and does not wait for that person"
            in looked.lacks_look(guide.model_copy(update={"wiring": wiring}))
        )
    for where in ("at", "returns_at"):
        first, *rest = guide.power_nets
        tips = first.model_copy(update={where: f"\u201c2\u201d of {mine.left}"})
        assert (
            f"the check of the line {first.name} puts a tip where a person has to look first"
            in looked.lacks_look(guide.model_copy(update={"power_nets": (tips, *rest)}))
        ), where


def test_a_line_with_no_place_that_is_known_leaves_the_tip_to_that_person() -> None:
    """The lamp's battery line has a battery and a fuse without a number of a known part."""
    guide = _second("Motor pack", line="/PACK")
    (net,) = [one for one in guide.power_nets if one.name == "/PACK"]
    assert net.at is None
    assert guide.wiring_checks is not None
    (step,) = [one for one in guide.wiring_checks.steps if "\u201c/PACK\u201d" in one.title]
    assert "the person who knows electronics shows you" in step.text


# -- by a record ---------------------------------------------------------------------------------

KNOWN = (
    ("M7", "4864", "Pololu", "Gearmotor", (1.0, "g")),
    ("F7", "TCC-1.5A", "Optifuse", "Fuse 1.5 A, 5x20 mm", (1.0, "g")),
    ("C7", "UVR1C331MPD", "Nichicon", "Electrolytic 330 uF 16 V, 8 x 11.5 mm", (1.0, "g")),
    ("SW7", "2811", "Pololu", "Mini slide switch", (1.0, "g")),
)


def _known(ref: str, number: str | None, maker: str, part: str, value: str) -> Guide:
    said = rig.LAMP.replace(
        "  )\n  (nets\n", rig.comp(ref, value, "lib:Thing", number) + "  )\n  (nets\n"
    )
    for at, (line, label) in enumerate((("+5V", "A"), ("GND", "B")), start=1):
        old = f'(name "{line}")'
        said = said.replace(
            old,
            f'{old}\n      (node (ref "{ref}") (pin "{at}") (pinfunction "{label}") '
            '(pintype "passive"))',
        )
    offers = next(one[1] for one in KNOWN if one[0] == ref)
    found = rig.record("electrical.more", rig.offer(offers, part, maker=maker))
    return power.with_wiring(
        _drafted({rig.NETLIST: said.encode(), ".physgate/find/electrical.more.json": found}).guide
    )


@pytest.mark.parametrize(("ref", "number", "maker", "part", "_mass"), KNOWN)
def test_a_known_part_by_its_number_does_not_wait_for_that_person(
    ref: str, number: str, maker: str, part: str, _mass: object
) -> None:
    guide = _known(ref, number, maker, part, "thing")
    assert not any(AT_JOINT in (one.text or "") for one in _of(guide, ref))
    assert looked.lacks_look(guide) == []


@pytest.mark.parametrize(("ref", "number", "maker", "part", "_mass"), KNOWN)
def test_the_words_of_a_known_part_without_its_number_show_nothing(
    ref: str, number: str, maker: str, part: str, _mass: object
) -> None:
    """The wiring may call a battery board by nearly all the words of a known switch."""
    guide = _known(ref, None, maker, part, f"{part} {number}")
    (mine,) = _of(guide, ref)
    assert _waits(mine)
    assert not [one for one in _places(guide) if f"({ref})" in one]
    bare = mine.model_copy(update={"text": "Join them.", "stops": False})
    wiring = tuple(bare if one == mine else one for one in guide.wiring)
    assert (
        f"the wiring step {mine.id} joins a source, and does not wait for that person"
        in looked.lacks_look(guide.model_copy(update={"wiring": wiring}))
    )


@pytest.mark.parametrize(("ref", "number", "maker", "part", "_mass"), KNOWN)
def test_a_guide_that_does_not_say_what_tied_a_part_is_refused(
    ref: str, number: str, maker: str, part: str, _mass: object
) -> None:
    """The checker asks for the number that ties a side to its part. Left out, it is no pass."""
    guide = _known(ref, number, maker, part, "thing")
    (mine,) = _of(guide, ref)
    assert AT_JOINT not in (mine.text or "")
    rest = tuple(one for one in guide.tied_by_number if f"({ref})" not in one)
    assert len(rest) == len(guide.tied_by_number) - 1
    for tied in (rest, ()):
        # A known fuse has no holder here, and waits for that; the person is not named at it.
        assert (
            f"the wiring step {mine.id} joins a source, and does not wait for that person"
            in looked.lacks_look(guide.model_copy(update={"tied_by_number": tied}))
        )


@pytest.mark.parametrize("category", get_args(SafetyCategory))
def test_the_writer_and_the_checker_agree_on_each_picture_of_each_kind(
    category: SafetyCategory,
) -> None:
    for drawn in (None, *get_args(Drawing)):
        part = _part("j9", "bought", drawn or "washer")
        changed = {"safety": Safety(category=category)} | ({} if drawn else {"drawn": None})
        part = part.model_copy(update=changed)
        shown = source.gives_none(part)
        assert shown == looked._is_none(part), (category, drawn)
        if drawn is None or category in ("battery", "lithium_battery", "mains", "supply"):
            assert not shown, (category, drawn)


# -- beside USB alone ----------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["Motor pack", "Fuse PiSugar", "Capacitor bank 5V", "Motor"])
def test_beside_usb_alone_such_a_part_ends_the_exception(name: str) -> None:
    alone = _by_usb("USB wall charger")
    assert _both(alone) == (False, False)
    more = _second(name)
    mine = _of(more, "J9")
    ids = {one.left_part for one in mine} | {one.right_part for one in mine}
    parts = tuple(one for one in more.parts if one.id in ids)
    both = alone.model_copy(
        update={"parts": (*alone.parts, *parts), "wiring": (*alone.wiring, *mine)}
    )
    assert _both(both) == (True, True)
    guide = power.with_wiring(both)
    assert guide.wiring_first is not None
    assert all(map(_waits, _of(guide, "J9")))
