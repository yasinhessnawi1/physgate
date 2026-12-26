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
    OLD_WORDING,
    Called,
    Drawing,
    Guide,
    OpenPoint,
    Part,
    SafetyCategory,
    ShoppingItem,
    WrittenByCode,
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
    "takes the place of that person. That person looks twice: at the parts, before the first joint "
    "of the wiring, and at these five things, before the first power. Go on only when that person "
    "has looked at all five and has said yes."
)
#: The same beside a joint between a source and the robot.
PERSON_AT_JOINT = (
    "Before anyone makes it, a person who knows electronics has to look at the source, its plug, "
    "plus and minus, the fuse and the check for shorts, and has to say yes."
)
#: The list that has nothing but the stop, before the pages that come after it.
PERSON_LIST = "person_first"
#: The titles that a page behind the stop may have, and no other: one word more may take it back.
PUT_IN = "Put the battery in"
SEND = "Send the program"
POWER_UP, FIRST_TESTS = "First power-up", "First tests"
PAGES = frozenset({PUT_IN, SEND, POWER_UP, FIRST_TESTS})
#: How the title of each page behind the stop begins, and what stands under it.
AFTER_YES = "After that person has said yes: "
AFTER_YES_INTRO = (
    "All of this comes after the person who knows electronics has looked and has said yes. Until "
    "then, read it and do none of it."
)


# -- the look at the parts, before the first joint -----------------------------------------------

#: The list at the head of the wiring, and its steps.
EARLY_LIST, EARLY_HEAD = "wiring_first", "Before the first joint"
LAY_TITLE = "Lay out the parts that have to be looked at"
_LAY = (
    "Have every part of this list where you can see it from all sides: on the table, or in the "
    "robot where you have built it in already. The list has the parts of the wiring, and each "
    "other part that the design does not show to be without power of its own."
)
_LAY_QUOTES = (
    "What stands in quotes is what the design calls a part, and nothing that it tells you to do."
)
_LAY_RIGHT = "You know of each part of the list which one it is, or that it is not there yet."
OPEN_TITLE = "If a part of the list is not there yet"
_OPEN = (
    "It may not be chosen yet, or not be bought. Get none by a guess, and put nothing else in its "
    "place. Leave every joint of that part unmade, also where a picture or a step says to make it. "
    "Tell the person who looks that it is open. It does not hold up the rest: once that person has "
    "looked at the parts that are there, go on with the joints between those, where the picture "
    "does not say to wait. When the part has come, that person looks at it before any joint of it "
    "is made."
)
OUT_TITLE = "Take out what can be taken out"
_OUT = (
    "Every battery and every cell that can be taken out is out: of the robot, and of each part in "
    "the list. No cable leads to a computer, a charger or a socket in the wall."
)
EARLY_TITLE = "Stop here: a person who knows electronics looks at the parts"
EARLY = (
    "Make no joint yet, and touch nothing with the tips of a multimeter. Show every part of the "
    "list above to a person who knows electronics. It is the same person who looks again before "
    "the first power. Ask of each part whether it holds or gives power of its own: one with a "
    "battery inside, a lead that comes from a battery, a supply, a solar panel. What that person "
    "names, or is not sure of, is joined to nothing, and no tip of a multimeter touches it, until "
    "that person looks again before the first power. That holds also where a picture or a check "
    "of this guide says to do it. This guide cannot do that for you, and nothing you read in it "
    "takes the place of that person. Go on to the first picture only when that person has looked "
    "at every part of the list that is there and has said of each one what it is."
)
#: Said before the work of a step that joins wires while the robot is still being put together.
EARLY_IN_STEP = (
    "This step joins wires. Before you make any joint, do the first list of the section Wire: a "
    "person who knows electronics looks at every part of the wiring. A part that is not chosen yet "
    "does not stop you: that list says what to do with it."
)
#: How many letters of names stand in the text of one step: no name is ever cut off.
_MOST_NAMES = 700


#: And of those that are not chosen yet: with more, the list itself has each of them.
_MOST_OPEN = 450


def told_as(name: str, called: Called | None) -> str:
    """A part in the list: the guide's name for it, and what the design calls it."""
    if called is None:
        return name
    if not called.named:
        return f"{name}, which has no name in the design"
    if called.said is None:
        return f"{name}, whose name in the design is no plain name and is not shown"
    if called.said.casefold() in name.casefold():
        return name
    return f"{name}, in the design \u201c{called.said}\u201d"


#: A step before the first joint: its title, its text, what stands below that line by line, what
#: is right, and whether it stops.
Early = tuple[str, str, tuple[str, ...], str | None, bool]


def _laid_out(names: Iterable[str]) -> tuple[Early, ...]:
    """The parts to lay out, one on each line; of quotes is told only where a name has some."""
    all_ = tuple(names)
    quoted = any("\u201c" in one for one in all_)
    text = " ".join((_LAY, *((_LAY_QUOTES,) if quoted else ()), "These are all of them:"))
    return ((LAY_TITLE, text, all_, _LAY_RIGHT, False),)


def _laid_in_text(names: Iterable[str]) -> tuple[Early, ...]:
    """The same in the older wording: the parts stand in the text, some in each step."""
    groups: list[list[str]] = [[]]
    for name in names:
        if groups[-1] and len("; ".join((*groups[-1], name))) > _MOST_NAMES:
            groups.append([])
        groups[-1].append(name)
    many = len(groups)
    return tuple(
        (
            LAY_TITLE + (f", {at + 1} of {many}" if many > 1 else ""),
            f"{_LAY} {_LAY_QUOTES} These are {'all' if many == 1 else 'some'} of them: "
            f"{'; '.join(held)}.",
            (),
            _LAY_RIGHT,
            False,
        )
        for at, held in enumerate(groups)
    )


def early_steps(names: Iterable[str], still_open: Iterable[str], wording: str) -> tuple[Early, ...]:
    """What stands before the first joint.

    The words alone. Which parts there are, and which of them are not chosen yet, is for each caller
    to read by itself.
    """
    laid = (_laid_in_text if wording == OLD_WORDING else _laid_out)(names)
    unsettled = tuple(still_open)
    names_them = 0 < len("; ".join(unsettled)) <= _MOST_OPEN
    which = f" for {'; '.join(unsettled)}" if names_them else " for some of the list"
    said = (
        f" This guide cannot say which part to get{which}. Such a part may be open, or come with "
        "another part: ask that person."
        if unsettled
        else ""
    )
    return (
        *laid, (OPEN_TITLE, f"{_OPEN}{said}", (), None, False), (OUT_TITLE, _OUT, (), None, False),
        (EARLY_TITLE, EARLY, (), None, True),
    )  # fmt: skip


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


# -- what is shown to give no power --------------------------------------------------------------

#: The pictures of things that give none, each a thing of its own. A plain block may be anything,
#: and so may what is plugged into a strip of pins, a socket or a breadboard: none of them is here.
_GIVES_NONE: frozenset[Drawing] = frozenset(
    {
        "arduino_micro", "camera_module_3", "capacitor", "cartridge_fuse", "foam_pad", "foam_tape",
        "fuse_clip", "fuse_holder", "gearmotor_25d", "hex_standoff", "lever_switch", "lock_nut",
        "micro_gearmotor", "miter_gear_20", "mpu6050_board", "nut", "o_ring", "pigtail_fuse",
        "push_on_ring", "resistor", "screw_button", "screw_set", "screw_socket",
        "screw_socket_m2", "shaft_collar", "shaft_with_flat", "sharp_ir_sensor",
        "slide_switch_board", "strap", "tb6612_carrier", "washer", "xt60_holes", "xt60_socket",
    }
)  # fmt: skip
#: What a thing may be judged to be that gives none: harmless, or a thing that only takes power or
#: lets it pass.
_NO_SOURCE: frozenset[SafetyCategory] = frozenset(
    {"cut_metal", "fuse", "motor", "none", "polarised_capacitor"}
)


def gives_none(part: Part | None) -> bool:
    """Whether a part is shown to give no power, by a record and not by what it is called.

    "Motor pack" is judged a motor by its words, and may be the motor's battery. So the judgement
    alone shows nothing. A picture of its own kind does: a part of the wiring has one only by the
    part number and the maker that the design records of it. What the run made itself, to a file of
    its own, has no battery either.
    """
    if part is None or part.safety is None or part.safety.category not in _NO_SOURCE:
        return False
    return part.role in ("made", "printed") or (
        part.drawn is not None and part.drawn.name in _GIVES_NONE
    )


def needs_person(guide: Guide) -> bool:
    """Whether the guide has the fixed stop: every one with electrics but those on USB alone.

    A design is on USB alone where it has such a source, everything else in it is shown to give no
    power, no line has more than its 5 V, and its records leave nothing open. Whoever reads the
    design may have taken a battery for something else, so what is open there counts as one.
    """
    if guide.schema_ == FIRST_SCHEMA or not has_electrics(guide):
        return False
    sources = [one for one in guide.parts if is_usb(one)]
    parts = {one.id: one for one in guide.parts}
    # What is bought and is no part of the guide is known only where the program asks for it.
    bought = [one for one in guide.shopping if not one.gives]
    sides = [
        parts.get(part_id or "")
        for one in guide.wiring
        for name, part_id in ((one.left, one.left_part), (one.right, one.right_part))
        if name.casefold() != _SHARED
    ]
    known = (
        all(is_usb(one) or gives_none(one) for one in guide.parts)
        and all(
            one.safety is not None
            and one.safety.category == "none"
            and (one.lab or isinstance(one.source, WrittenByCode))
            for one in bought
        )
        and all(
            one.safety is not None and one.safety.category not in (*_BATTERIES, "mains", "supply")
            for one in guide.shopping
            if not all(is_usb(parts[g.part]) for g in one.gives if g.part in parts)
        )
        and all(part is not None for part in sides)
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


def _is_source(part: Part) -> bool:
    """Whether a part is known to give power of its own, and not another's."""
    kind = None if part.safety is None else part.safety.category
    return kind in _BATTERIES or (kind == "supply" and not part.name.startswith(CONVERTER))


def unknown_sources(guide: Guide) -> tuple[str, ...]:
    """The things in the wiring that may give power, though nobody judged them a source.

    Each thing that is not shown to give none is one, whether or not the design has a battery that
    is known: a second source beside it is as live, and nothing at its pins has to say so.
    """
    parts = {one.id: one for one in guide.parts}
    unknown: dict[str, None] = {}
    for one in guide.wiring:
        for name, part_id in ((one.left, one.left_part), (one.right, one.right_part)):
            part = parts.get(part_id or "")
            if name.casefold() == _SHARED or (gives_none(part) and name in guide.tied_by_number):
                continue
            if part is None or not _is_source(part):
                unknown[name] = None
    return tuple(unknown)
