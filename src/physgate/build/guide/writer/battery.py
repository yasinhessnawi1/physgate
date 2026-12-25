"""What a run's records say of how the battery is joined, and of the fuse behind it.

A half of a plug is known by its maker's own part number, and by nothing else: shops and designs
call the same half male and female by turns, and a name such as XT60 is of both halves. Where the
records name no such number for the battery or for the robot, or name more than one, nobody can say
from them whether the two go together, and the guide asks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from physgate.build.guide.plugs import (
    APART,
    ENDINGS,
    FUSE_TITLE,
    HOLD,
    LEADS,
    LINES_TITLE,
    NO_FUSE_TITLE,
    NO_SOURCE_TITLE,
    PLUG_TITLE,
    given_by,
    is_cell,
    lacks_fuse,
    lacks_source,
    plug_waits,
    unmeasured,
    weak_fuses,
)
from physgate.build.guide.said import several, the
from physgate.build.guide.schema import (
    BatteryPlug,
    FromRun,
    Guide,
    OpenPoint,
    Part,
    PlugNumber,
    SafetyCategory,
)
from physgate.build.guide.writer import safety
from physgate.build.guide.writer.facts import Collected, Place, ShoppingFact, WiredPart, stated

_BATTERIES: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery"})
_KNOWN: Mapping[str, PlugNumber] = {one.casefold(): one for one in ENDINGS}
_MAKER = "amass"
_NUMBER = r"(XT60H?-[FM])"
#: A component's own number, and nothing beside it but its maker.
_ITS_OWN = re.compile(rf"(?:amass )?{_NUMBER}", re.IGNORECASE)
#: A battery's own plug, as a phrase that stands alone in what its record calls it. "For an
#: XT60-F" is of the robot's half, so nothing but these words is read.
_OF_PACK = re.compile(rf"(?:with )?(?:an? )?amass {_NUMBER}(?: (?:connector|plug))?", re.IGNORECASE)
#: What says that the plug a record names is not the one on the wires, or not on them any more.
_NOT_ON_IT = re.compile(
    r"\b(?:cut|instead|less|loose|missing|no|not|or|removed|separate|without)\b", re.IGNORECASE
)
_XT60 = re.compile(r"\bXT[ -]?60", re.IGNORECASE)
_ASK = "Ask someone who knows the design which plug the robot gets, before you join any wire to it."
_NORMALLY = (
    "A LiPo pack with an XT60 plug normally has the half with two holes, and the robot then needs "
    "the half with two pins."
)


@dataclass(frozen=True)
class Plug:
    """The robot's battery plug, as far as the records go."""

    #: Its component in the wiring list, where that has one.
    component: WiredPart | None
    pack: PlugNumber | None
    robot: PlugNumber | None
    #: What is not known, in the guide's words.
    why: str
    #: Where that was read.
    place: Place | None

    def said(self, name: str | None) -> BatteryPlug:
        """What the guide keeps of it; ``name`` is what its pictures call the robot's plug."""
        return BatteryPlug(name=name, pack=self.pack, robot=self.robot)


def _number(found: re.Match[str] | None) -> PlugNumber | None:
    return None if found is None else _KNOWN[found[1].casefold()]


def _of_pack(texts: Sequence[str]) -> PlugNumber | None:
    """The one half that a battery's records say it has; none where they say none, or two."""
    if any(_NOT_ON_IT.search(text) for text in texts):
        return None
    # Only the last thing that a record says: what stands behind it may take it back.
    phrases = [re.split(r"[,;()]", safety.plain(text).rstrip(" .)"))[-1].strip() for text in texts]
    said = {number for one in phrases if (number := _number(_OF_PACK.fullmatch(one))) is not None}
    # A half that is named anywhere else in the text may be the one the battery really has.
    also = {
        _KNOWN[one.casefold()]
        for text in texts
        for one in re.findall(_NUMBER, safety.plain(text), re.IGNORECASE)
    }
    return next(iter(said)) if len(said) == 1 and also == said else None


def plug_of(collected: Collected, parts: Sequence[Part]) -> Plug | None:
    """How the robot is joined to its battery; none where it has none, or cells in a holder."""
    facts = {one.part_number: one for one in collected.shopping}
    judged = {(one.place.file, one.ref): one for one in collected.components}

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
    them = [one for one in parts if one.safety is not None and one.safety.category in _BATTERIES]
    bought = [
        one
        for one in collected.shopping
        if one.safety.category in _BATTERIES and one.standing != "other"
    ]
    if (them and all(map(is_cell, them))) or not (them or bought):
        return None
    # A fuse or a motor whose words name the plug it is wired to is no plug.
    others = [one for one in wired if kind[id(one)] in (None, "none")]
    named = [one for one in others if _XT60.search(words(one))]
    on_it = [one for one in others if _on_the_battery(one, collected, kind)]
    component = next(iter([one for one in named if one in on_it] or on_it or named), None)
    listed = [
        one
        for one in collected.shopping
        if one.safety.category in (None, "none") and _XT60.search(of_fact(one))
    ]
    packs = [one for one in wired if kind[id(one)] in _BATTERIES]
    texts = [text for one in packs for text in (one.value, one.description) if text]
    texts += [offer.part for one in bought for offer in one.offers]
    pack = _of_pack(texts)
    robot = None
    if component is not None and on_it == [component] and named in ([], [component]):
        robot = _of_robot(component, fact(component))
    why = ["The design has more than one battery."] if len(bought) > 1 or len(them) > 1 else []
    if pack is None:
        why.append("The design does not say which plug the battery has, by its maker's own number.")
    else:
        why.append(f"For the battery the design names {pack} with two {ENDINGS[pack]}.")
    why.append(_why_robot(robot, component, [*named, *on_it], listed))
    if any(map(_XT60.search, [*texts, *map(words, named), *map(of_fact, listed)])):
        why.append(_NORMALLY)
    place = component.place if component else listed[0].offers[0].place if listed else None
    return Plug(component, pack, robot, " ".join(why), place)


def _of_robot(one: WiredPart, known: ShoppingFact | None) -> PlugNumber | None:
    """The half that a component of the wiring is, by its own number and its maker."""
    number = _number(_ITS_OWN.fullmatch(" ".join((one.part_number or "").split())))
    makers = [one.maker or ""] if known is None else list(known.makers)
    own = known is None or known.part_number.casefold() == (number or "").casefold()
    by = all(re.search(rf"\b{_MAKER}\b", maker, re.IGNORECASE) for maker in makers)
    return number if own and by else None


def _why_robot(
    robot: PlugNumber | None,
    component: WiredPart | None,
    named: Sequence[WiredPart],
    listed: Sequence[ShoppingFact],
) -> str:
    """What the records say of the robot's own half, in the guide's words."""
    numbers = {
        _KNOWN[found.casefold()]
        for text in (
            *(one.part_number or "" for one in named),
            *(one.part_number for one in listed),
        )
        for found in re.findall(_NUMBER, text, re.IGNORECASE)
    }
    known = " and ".join(f"{one} with two {ENDINGS[one]}" for one in sorted(numbers))
    if robot is not None:
        return f"For the robot the design names {robot} with two {ENDINGS[robot]}."
    if known:
        which = ", and does not say which it gets" if len(numbers) > 1 else ""
        return f"For the robot the design names {known}{which}."
    if component is None and not listed:
        return "The design lists no plug for the robot."
    return "The design does not say which half of a plug the robot gets."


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


def points(
    guide: Guide, plug: Plug | None, facts: Mapping[str, ShoppingFact], file: str
) -> list[OpenPoint]:
    """What has to be asked of the battery, its fuse and its lines, before anything gets power.

    ``guide`` is what is written so far, and ``facts`` the shopping record of a part, by its id.
    """
    found = _of_plug(plug, file) if plug_waits(guide) else []
    if lacks_source(guide):
        text = (
            "The wiring has lines that carry power, and no part of the design is a battery or a "
            "supply that feeds them. Ask someone who knows the design what does, and what is to be "
            "checked before that, before anything gets power."
        )
        found.append(OpenPoint(title=NO_SOURCE_TITLE, text=text, source=_from(plug, file)))
    if lacks_fuse(guide):
        text = (
            "A fuse has to come right after the battery, before anything else that it feeds, or "
            "nothing cuts the battery off when two lines there touch, and the wires can burn. The "
            "design has no fuse, or joins something to the battery before it. Ask someone who "
            "knows the design which fuse goes in, and where, before the battery goes in."
        )
        found.append(OpenPoint(title=NO_FUSE_TITLE, text=text, source=_from(plug, file)))
    weak = weak_fuses(guide.parts)
    if weak:
        found.append(_of_fuses(weak, guide.parts, facts, file))
    lines = unmeasured(guide)
    if lines:
        text = (
            f"The battery's power reaches these lines, and the design does not record that they "
            f"carry it: {', '.join(lines)[:600]}. So this guide has no check that finds a short "
            "there. Ask someone who works with electronics how to check each of them against the "
            "minus line, before anything gets power."
        )
        found.append(OpenPoint(title=LINES_TITLE, text=text, source=_from(plug, file)))
    return found


def _from(plug: Plug | None, file: str) -> FromRun:
    return FromRun(kind="run", file=file if plug is None or plug.place is None else plug.place.file)


def _of_plug(plug: Plug | None, file: str) -> list[OpenPoint]:
    """The open point on the two plugs, where nobody knows that they go together."""
    why = "The design does not say how the battery is joined to the robot."
    text = (
        f"{HOLD} {APART} They have to be the two halves of one kind of plug, one with holes and "
        f"the other with pins. {why if plug is None else plug.why} {LEADS} {_ASK}"
    )
    return [OpenPoint(title=PLUG_TITLE, text=text, source=_from(plug, file))]


def _of_fuses(
    weak: Sequence[Part], parts: Sequence[Part], facts: Mapping[str, ShoppingFact], file: str
) -> OpenPoint:
    """The open point on fuses that no record shows to be strong enough for the battery."""
    why: list[str] = []
    most = given_by(parts)
    for part in weak:
        name, fact = the([(part, None)]), facts.get(part.id)
        breaks = None if part.safety is None else part.safety.breaks
        if breaks is None and fact is not None and safety.breaks_unsaid(stated(fact.offers)):
            why.append(
                f"The design has a figure for what {name} can cut off, and that figure does not "
                "say that it is of direct current alone. A battery gives direct current."
            )
        elif breaks is None:
            why.append(f"The design does not record how much direct current {name} can cut off.")
        elif most is not None:
            why.append(
                f"The design records that {name} can cut off {breaks.value:g} A, and that the "
                f"battery gives {most:g} A when its two lines touch. That is too weak."
            )
    if most is None:
        why.append(
            "The design does not record the battery's short-circuit current, which is what it "
            "gives when its two lines touch. What it may give in use is less, and does not settle "
            "this."
        )
    text = (
        "A fuse has to cut off all that the battery gives when its two lines touch. One that is "
        f"too weak for that can go on burning. {' '.join(dict.fromkeys(why))} Ask someone who "
        f"works with electronics whether {several([the([(one, None)]) for one in weak])} may be "
        "used with this battery, before the battery goes in."
    )
    first = facts.get(weak[0].id)
    source = FromRun(kind="run", file=file if first is None else first.offers[0].place.file)
    return OpenPoint(title=FUSE_TITLE, text=text[:1200], source=source)
