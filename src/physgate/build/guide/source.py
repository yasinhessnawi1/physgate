"""Where a robot's power comes from, and the one stop that every guide with electrics carries.

Nobody can list every battery: a shop calls one a pack, a power module or a portable supply, and a
schematic draws it as a plug. So nothing here opens the way to power by knowing a battery. Every
guide stops before the first power and sends its reader to a person who knows electronics, whatever
the design calls its parts. Only where each source of a design is a USB port of a computer or a USB
charger, by the few names of :data:`_USB`, does it not.

What is known of a source beyond that makes the guide more helpful, and nothing else: whatever
gives power, and is neither USB nor a converter that changes the power of another source, has the
warnings, the plug, the fuse and the questions of a battery.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from physgate.build.guide.schema import (
    FIRST_SCHEMA,
    Guide,
    OpenPoint,
    Part,
    SafetyCategory,
    ShoppingItem,
)

_BATTERIES: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery"})

# -- the fixed stop, word for word ---------------------------------------------------------------

PERSON_TITLE = "Stop here: a person who knows electronics looks first"
PERSON = (
    "Give the robot no power yet: no battery, no other supply, no USB cable, and no program. First "
    "a person who knows electronics has to look at five things: where the power comes from, the "
    "plug of that source, which side of it is plus and which is minus, the fuse, and the check "
    "that no two lines are shorted. Show that person the robot, the battery or supply itself, and "
    "the open points of this guide. This guide cannot do that for you, and nothing you read in it "
    "takes the place of that person. Go on only when that person has looked at all five and has "
    "said yes."
)
#: The same beside a joint between a source and the robot.
PERSON_AT_JOINT = (
    "Before anyone makes it, a person who knows electronics has to look at the source, its plug, "
    "plus and minus, the fuse and the check for shorts, and has to say yes."
)
#: The list that has nothing but the stop, before the pages that come after it.
PERSON_LIST = "person_first"
#: How the title of each page behind the stop begins, and what stands under it.
AFTER_YES = "After that person has said yes: "
AFTER_YES_INTRO = (
    "All of this comes after the person who knows electronics has looked and has said yes. Until "
    "then, read it and do none of it."
)


def stop_first(points: Iterable[OpenPoint], most: int) -> tuple[OpenPoint, ...]:
    """The first ``most`` of ``points``, with the stop before all of them: it is never cut off."""
    return tuple(sorted(points, key=lambda one: one.title != PERSON_TITLE)[:most])


# -- the only sources that need no such person ---------------------------------------------------

#: What a design may call one, as the whole of its text, and the guide's own name for it. Nothing
#: that is only like it is one: a USB power bank is a battery, and a USB charger may charge one.
_CALLED_USB = re.compile(
    r"USB (?:(port of (?:a|the) computer)|wall charger)(?:,? 5 ?V)?", re.IGNORECASE
)
USB_PORT, USB_CHARGER = "USB port of a computer", "USB wall charger"
#: The whole name of one in a guide, with its mark in the wiring.
_USB = re.compile(rf"(?:{USB_PORT}|{USB_CHARGER})(?: \([A-Z]{{1,3}}\d{{1,3}}\))?")
_USB_V = 5.0


def usb_named(text: str) -> str | None:
    """The guide's own name for what a design calls one of the two; none for anything else."""
    found = _CALLED_USB.fullmatch(" ".join(text.split()))
    return None if found is None else USB_PORT if found[1] else USB_CHARGER


def is_usb(part: Part | ShoppingItem) -> bool:
    """Whether a part is a USB port of a computer or a USB charger, by its whole name and 5 V."""
    safety = part.safety
    return (
        safety is not None
        and safety.category == "supply"
        and safety.rating is not None
        and safety.rating.value == _USB_V
        and _USB.fullmatch(part.name) is not None
    )


_CONVERTS = re.compile(r"\b(?:converter|regulator)\b", re.IGNORECASE)
_STORES = re.compile(
    r"\b(?:accu\w*|akku\w*|back-?up|bank|batter\w*|cells?|packs?|portable|ups)\b", re.IGNORECASE
)


#: The guide's own word for one, which its writer gives by what the design calls it.
CONVERTER = "Converter"


def converts(name: str) -> bool:
    """Whether a name is of a part that changes the power of another source."""
    return _CONVERTS.search(name) is not None and _STORES.search(name) is None


def is_battery(part: Part | ShoppingItem) -> bool:
    """Whether a part is held to be a battery: it is one, or nobody has shown that it is none."""
    if part.safety is None:
        return False
    if part.safety.category in _BATTERIES:
        return True
    if part.safety.category != "supply" or is_usb(part):
        return False
    return not (part.name.startswith(CONVERTER) or converts(part.name))


def needs_person(guide: Guide) -> bool:
    """Whether the guide has the fixed stop: every one with electrics but those on USB alone.

    A design is on USB alone where it has such a source, everything else in it was judged to give
    no power, no line has more than its 5 V, and its records leave nothing open. Whoever reads the
    design may have taken a battery for something else, so what is open there counts as one.
    """
    if guide.schema_ == FIRST_SCHEMA or not has_electrics(guide):
        return False
    sources = [one for one in guide.parts if is_usb(one)]
    others = [one.safety for one in guide.parts if not is_usb(one)]
    others += [one.safety for one in guide.shopping if not {g.part for g in one.gives}]
    known = all(
        one is not None and one.category not in (*_BATTERIES, "mains", "supply") for one in others
    )
    low = all(one.volts is None or one.volts.value <= _USB_V for one in guide.power_nets)
    left_open = (
        [one for one in guide.open_points if one.title != PERSON_TITLE]
        or guide.unwired
        or guide.unmeasured
        or guide.wiring_note
        or guide.battery_plug
    )
    wired = {side for one in guide.wiring for side in (one.left_part, one.right_part)}
    joined = bool(sources) and all(one.id in wired for one in sources)
    return not (joined and guide.power_nets and known and low and not left_open)


def has_electrics(guide: Guide) -> bool:
    """Whether anything in the guide is about electrics, or may be."""
    return bool(
        guide.wiring
        or guide.wiring_checks
        or guide.rails
        or guide.power_nets
        or guide.unmeasured
        or guide.unwired
        or guide.program
        or guide.battery_plug
        or any(
            one is None or one.category not in ("none", "cut_metal")
            for one in (
                *(part.safety for part in guide.parts),
                *(item.safety for item in guide.shopping),
            )
        )
    )


# -- what in the wiring may be a source ----------------------------------------------------------

_SHARED = "the shared joints"
_POLE = re.compile(r"(?:v|vbat|bat|batt|b|out|vout)?[+\u2212-]", re.IGNORECASE)


def _unknown(part: Part | None) -> bool:
    """Whether a side of a picture is of a thing of which nothing says that it gives no power."""
    if part is None or part.safety is None:
        return True
    return part.safety.category == "none" and part.drawn is None


def _is_source(part: Part) -> bool:
    """Whether a part is known to give power of its own, and not another's."""
    kind = None if part.safety is None else part.safety.category
    return kind in _BATTERIES or (kind == "supply" and not part.name.startswith(CONVERTER))


def unknown_sources(guide: Guide) -> tuple[str, ...]:
    """The things in the wiring that may give power, though nobody judged them a source.

    One with a plus and a minus of its own is asked about wherever it is. Where the wiring has no
    source that is known, each thing in it that nothing tells of may be the one.
    """
    parts = {one.id: one for one in guide.parts}
    ends: dict[str, set[str]] = {}
    unknown: dict[str, None] = {}
    known = False
    for one in guide.wiring:
        for name, part_id, at in (
            (one.left, one.left_part, {wire.start for wire in one.wires}),
            (one.right, one.right_part, {wire.end for wire in one.wires}),
        ):
            if name.casefold() == _SHARED:
                continue
            part = parts.get(part_id or "")
            ends.setdefault(name, set()).update(at)
            if part is not None and _is_source(part):
                known = True
            elif _unknown(part):
                unknown[name] = None

    def has_poles(name: str) -> bool:
        poles = {end[-1] for end in ends[name] if _POLE.fullmatch(end)}
        return "+" in poles and bool(poles & {"-", "\u2212"})

    return tuple(name for name in unknown if not known or has_poles(name))
