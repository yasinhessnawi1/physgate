"""What a run's records say of the robot's own battery plug, and of the fuse behind it.

A half of an XT60 pair is known by the ending its maker gives the part number, and by nothing
else: shops and designs call the same half male and female by turns. Where the records name no such
number, or name both halves, nobody can say from them whether the two plugs go together, and the
guide asks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from physgate.build.guide.plugs import APART, FUSE_TITLE, HALVES, HOLD, PLUG_TITLE
from physgate.build.guide.schema import FromRun, OpenPoint, Part, SafetyCategory
from physgate.build.guide.stops import drawing_of
from physgate.build.guide.writer import safety
from physgate.build.guide.writer.facts import Collected, Place, ShoppingFact, WiredPart, stated
from physgate.build.guide.writer.said import several, the

#: AMASS's own part numbers, by the contacts the half has.
ENDINGS: Mapping[str, Literal["holes", "pins"]] = MappingProxyType(
    {"XT60-F": "holes", "XT60H-F": "holes", "XT60-M": "pins", "XT60H-M": "pins"}
)
_NUMBER = re.compile(r"(?<![A-Za-z0-9-])XT60H?-[FM](?![A-Za-z0-9-])", re.IGNORECASE)
_XT60 = re.compile(r"\bXT-?60", re.IGNORECASE)
_BATTERIES: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery"})
_ASK = "Ask someone who knows the design which plug to get, before you join any wire to it."
_NORMALLY = (
    "A LiPo pack normally has the half with two holes, and the robot then needs the half with two "
    "pins."
)


@dataclass(frozen=True)
class Plug:
    """The robot's battery plug, as far as the records go."""

    #: Its component in the wiring list, where that has one.
    component: WiredPart | None
    halves: Literal["fit", "not_told", "same"] | None
    #: Why nobody can be sure, in the guide's words; empty where the two fit.
    why: str
    #: Where that was read.
    place: Place | None


def _numbers(*said: str | None) -> set[str]:
    return {one.upper() for text in said if text for one in _NUMBER.findall(text)}


def plug_of(collected: Collected, parts: Sequence[Part]) -> Plug | None:
    """The robot's own plug for its battery; none where it has no battery or no such plug."""
    facts = {one.part_number: one for one in collected.shopping}
    judged = {(one.place.file, one.ref): one for one in collected.components}
    drawn = {drawing_of(one) for one in parts}

    def fact(one: WiredPart) -> ShoppingFact | None:
        return facts.get(judged[one.place.file, one.ref].part_number or "")

    def words(one: WiredPart) -> str:
        known = fact(one)
        said = [one.value, one.description, one.part_number]
        said += [] if known is None else [known.part_number, *(o.part for o in known.offers)]
        return "\n".join(text for text in said if text)

    def of_fact(one: ShoppingFact) -> str:
        return "\n".join((one.part_number, *(offer.part for offer in one.offers)))

    wired = [one for held in collected.wiring for one in held.parts]
    kind = {id(one): judged[one.place.file, one.ref].safety.category for one in wired}
    kinds = {one.safety.category for one in parts if one.safety is not None} | set(kind.values())
    if not kinds & _BATTERIES:
        return None
    packs = [words(one) for one in wired if kind[id(one)] == "lithium_battery"]
    packs += [
        of_fact(one)
        for one in collected.shopping
        if one.safety.category == "lithium_battery" and one.standing != "other"
    ]
    of_pack = "lipo_2s_xt60" in drawn or any(_XT60.search(one) for one in packs)
    # A fuse or a motor whose words name the plug it is wired to is no plug.
    others = [one for one in wired if kind[id(one)] in (None, "none")]
    named = [one for one in others if _XT60.search(words(one))]
    joined = [one for one in others if _on_the_battery(one, collected, kind)]
    component = next(iter([one for one in named if one in joined] or named or joined), None)
    listed = [
        one
        for one in collected.shopping
        if one.safety.category in (None, "none") and _XT60.search(of_fact(one))
    ]
    of_robot = bool(named or listed or drawn & HALVES)
    if "lithium_battery" not in kinds or not (of_pack or of_robot):
        return None if component is None else Plug(component, None, "", component.place)
    numbers: set[str] = set()
    for one in named:
        known = fact(one)
        numbers |= (
            _numbers(one.part_number, one.value) if known is None else {known.part_number.upper()}
        )
    if not numbers:
        # The wiring list does not say which of what there is to buy it is.
        numbers = {one.part_number.upper() for one in listed}
    has = {ENDINGS.get(one) for one in numbers}
    place = component.place if component else listed[0].offers[0].place if listed else None
    known_halves = " and ".join(
        f"{one} with two {ENDINGS[one]}" for one in sorted(numbers) if one in ENDINGS
    )
    if not of_pack:
        why = "The design does not say which plug the battery has."
    elif not of_robot:
        why = "The battery has an XT60 plug, and the design lists no plug for the robot."
    elif has == {"holes"}:
        return Plug(component, "same", f"For the robot the design names {known_halves}.", place)
    elif has == {"pins"} and "xt60_holes" not in drawn:
        return Plug(component, "fit", "", place)
    elif known_halves:
        why = f"For the robot the design names {known_halves}, and does not say which it gets."
    else:
        why = "The design does not say which half of the pair the robot gets."
    return Plug(component, "not_told", why, place)


def _on_the_battery(
    one: WiredPart, collected: Collected, kind: Mapping[int, SafetyCategory | None]
) -> bool:
    """Whether ``one`` is a connector on the very lines of a battery's plus and minus."""
    if not (one.symbol or "").startswith("Connector"):
        return False
    held = next(wiring for wiring in collected.wiring if one in wiring.parts)
    packs = {part.ref for part in held.parts if kind[id(part)] in _BATTERIES}
    ends = {
        (pin.label or "")[:1]
        for net in held.nets
        if any(pin.ref == one.ref for pin in net.pins)
        for pin in net.pins
        if pin.ref in packs
    }
    return {"+", "-"} <= ends


def plug_point(plug: Plug | None, file: str) -> list[OpenPoint]:
    """The open point on the two plugs, where nobody knows that they go together."""
    if plug is None or plug.halves not in ("not_told", "same"):
        return []
    text = (
        f"{HOLD} {APART} One must have two holes and the other two pins. {plug.why} "
        f"{_NORMALLY} {_ASK}"
    )
    source = FromRun(kind="run", file=file if plug.place is None else plug.place.file)
    return [OpenPoint(title=PLUG_TITLE, text=text, source=source)]


def fuse_point(
    weak: Sequence[Part], parts: Sequence[Part], facts: Mapping[str, ShoppingFact], file: str
) -> list[OpenPoint]:
    """The open point on fuses that no record shows to be strong enough for the battery.

    ``facts`` is the shopping record of a part, by the part's id.
    """
    if not weak:
        return []
    why: list[str] = []
    gives = [
        one.safety.can_give
        for one in parts
        if one.safety is not None and one.safety.category in _BATTERIES
    ]
    most = max((one.value for one in gives if one is not None), default=None)
    for part in weak:
        name, fact = the([(part, None)]), facts.get(part.id)
        breaks = None if part.safety is None else part.safety.breaks
        if breaks is None and fact is not None and safety.breaks_ac(stated(fact.offers)):
            why.append(
                f"The design records what {name} can cut off for alternating current only, and a "
                "battery gives direct current."
            )
        elif breaks is None:
            why.append(f"The design does not record how much current {name} can cut off.")
        elif None in gives or most is None:
            why.append(
                f"The design records that {name} can cut off {breaks.value:g} A, and not how much "
                "the battery can give."
            )
        else:
            why.append(
                f"The design records that {name} can cut off {breaks.value:g} A, and that the "
                f"battery can give {most:g} A. That is too weak."
            )
    text = (
        "A fuse has to cut off all that the battery gives when its two lines touch. One that is "
        f"too weak for that can go on burning. {' '.join(dict.fromkeys(why))} Ask someone who "
        f"works with electronics whether {several([the([(one, None)]) for one in weak])} may be "
        "used with this battery, before the battery goes in."
    )
    first = facts.get(weak[0].id)
    source = FromRun(kind="run", file=file if first is None else first.offers[0].place.file)
    return [OpenPoint(title=FUSE_TITLE, text=text[:1200], source=source)]
