"""How the battery is joined to the robot, the fuse behind it, and the lines behind a switch.

One rule stands behind all of it: what the records do not show to be safe is a question, and a
question stops all power. So nothing here is a list of what is wrong. A battery's plug fits where
the records name both halves by their maker's numbers and the two are a pair, and anywhere else the
guide asks. A fuse is strong enough where one figure says what it cuts off of direct current and
another what the battery gives when its two lines touch, and anywhere else the guide asks.

What is joined by mistake at the battery's plug lies before the fuse, so it is measured there in
every guide with a battery, whatever the plug is called.

The writer asks this module what to say, and the checker asks it again of what was written.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from physgate.build.guide.said import SHARED, pin_said, quoted, side
from physgate.build.guide.schema import (
    BatteryPlug,
    Drawing,
    Guide,
    Part,
    PlugNumber,
    WiringStep,
)
from physgate.build.guide.source import is_battery, is_usb

#: The halves of an XT60 pair that a robot may have, by their pictures.
HALVES: frozenset[Drawing] = frozenset({"xt60_holes", "xt60_socket"})
#: AMASS's own part numbers, by the contacts the half has. Shops and designs call the same half
#: male and female by turns, so no word decides it.
ENDINGS: Mapping[PlugNumber, Literal["holes", "pins"]] = {
    "XT60-F": "holes",
    "XT60H-F": "holes",
    "XT60-M": "pins",
    "XT60H-M": "pins",
}
_HOLDERS: frozenset[Drawing] = frozenset({"fuse_clip", "fuse_holder"})

# -- is the battery's plug the other half of the robot's -----------------------------------------

#: Said of every battery with wires of its own, whatever is known of its plug.
LEADS = (
    "Never cut or strip the battery's own wires. Solder nothing to them, and clamp nothing onto "
    "them."
)
#: What a person sees at once and no meter finds.
HOLD = (
    "Look at the battery's plug and at the robot's own. If both have holes, or both have pins, "
    "they do not fit."
)
#: With wires on the robot's plug, one that goes in gives the robot its power.
APART = "Look only, and do not push one into the other."
PLUG_TITLE = "The battery's plug and the robot's"
#: Said beside each picture that joins something on the battery's side, before that is settled.
PLUG_YET = (
    "Do not make this joint yet. It is on the battery's side, and the design does not settle which "
    "plug goes there. Ask someone who knows the design which plug the robot gets, before you go "
    "on."
)
#: What the robot's own battery plug is called for as long as nobody knows which one it is.
OPEN_PLUG = "Robot-side plug, still an open question"
#: What its line under What to get begins with for as long.
NOT_YET_BOUGHT = "Do not buy it before the open point on the battery's plug is answered."
_PLUG_ASKED: Mapping[str, str] = {
    "same": "By the design, the battery's plug and the robot's may be the same half of a pair, "
    "and then they do not fit.",
    "not_told": "The design does not settle whether the battery's plug and the robot's go "
    "together.",
}
Joined = Literal["cells", "fit", "not_told", "same"]


def _is_drawn(part: Part, kinds: Iterable[Drawing]) -> bool:
    return part.drawn is not None and part.drawn.name in kinds


def is_cell(part: Part) -> bool:
    """Whether a part is a cell that lies in a holder and has no wires of its own.

    By its picture, and never one of lithium: a pack may be made of the same round cells.
    """
    return (
        _is_drawn(part, ("round_cell",))
        and part.safety is not None
        and part.safety.category == "battery"
    )


def _one(batteries: Sequence[Part]) -> bool:
    """Whether the design has a single battery, and says so."""
    return len(batteries) == 1 and batteries[0].count is not None and batteries[0].count.value == 1


def joined_by(parts: Iterable[Part], plug: BatteryPlug | None) -> Joined | None:
    """How the battery and the robot go together; none where there is no battery.

    ``fit`` only where both halves are known, are a pair, and no picture gives the lie to it.
    """
    held = list(parts)
    them = [one for one in held if is_battery(one)]
    if not them:
        return None if plug is None else "not_told"
    if all(map(is_cell, them)):
        return "cells"
    if plug is None:
        return "not_told"
    pack = None if plug.pack is None else ENDINGS[plug.pack]
    robot = None if plug.robot is None else ENDINGS[plug.robot]
    if (robot == "holes" and pack != "pins") or robot == pack == "pins":
        return "same"
    drawn = {one.drawn.name for one in held if one.drawn is not None}
    other: Drawing = "xt60_socket" if robot == "holes" else "xt60_holes"
    lies = other in drawn or (pack == "pins" and "lipo_2s_xt60" in drawn)
    known = None not in (pack, robot) and plug.name is not None
    return "fit" if known and not lies and _one(them) else "not_told"


def joined(guide: Guide) -> Joined | None:
    """:func:`joined_by` of a whole guide, whose shopping list may name a battery of its own."""
    found = joined_by(guide.parts, guide.battery_plug)
    if found is None and any(map(is_battery, guide.shopping)):
        return "not_told"
    return found


def plug_waits(guide: Guide) -> bool:
    """Whether nobody knows yet that the battery's plug and the robot's are the two halves."""
    return joined(guide) in _PLUG_ASKED


def _of_batteries(guide: Guide) -> frozenset[str]:
    return frozenset(one.id for one in guide.parts if is_battery(one))


def _returns(guide: Guide) -> frozenset[str]:
    return frozenset(one.returns for one in guide.power_nets)


def battery_lines(guide: Guide) -> frozenset[str]:
    """The shared joints that a battery's own wires lead to, but for the way back.

    Where no line is known to be the way back, none of them is taken for it.
    """
    them = _of_batteries(guide)
    return frozenset(
        wire.end
        for one in guide.wiring
        if one.left_part in them and one.right.casefold() == SHARED
        for wire in one.wires
    ) - _returns(guide)


def of_the_plug(guide: Guide, step: WiringStep) -> bool:
    """Whether a picture of the wiring has the robot's own battery plug."""
    plug = guide.battery_plug
    if plug is None or plug.name is None:
        return False
    return plug.name.casefold() in (step.left.casefold(), step.right.casefold())


def plug_steps(guide: Guide) -> tuple[WiringStep, ...]:
    """The pictures that join something on the battery's side: at the plug, or on its line."""
    them, lines = _of_batteries(guide), battery_lines(guide)
    return tuple(
        one
        for one in guide.wiring
        if not them & {one.left_part, one.right_part}
        and (
            of_the_plug(guide, one)
            or (one.right.casefold() == SHARED and lines & {wire.end for wire in one.wires})
        )
    )


# -- can the fuse break what the battery gives ---------------------------------------------------

FUSE_TITLE = "A person must check the fuse"
NO_FUSE_TITLE = "No fuse for the battery"
#: How the title of what to get for a loose fuse begins.
HOLDER_TITLE = "Fuse holder"
_FUSE_ASKED = (
    "Nobody has checked that the fuse can cut off what the battery gives when its two lines touch."
)
_NO_FUSE = "The design does not put a fuse between the battery and everything else."
NO_SOURCE_TITLE = "Where the power comes from"
_NO_SOURCE = "The design has lines that carry power, and does not say what gives it."
#: What lies behind a resistor of at least this gets no current that could burn a wire.
LEAST_OHM = 100.0


def _is_fuse(part: Part) -> bool:
    return part.safety is not None and part.safety.category == "fuse"


def given_by(parts: Iterable[Part]) -> float | None:
    """What the battery gives when its lines touch, in A; none where that is not recorded.

    What several give together is in no record either.
    """
    them = [one for one in parts if is_battery(one)]
    if not _one(them) or them[0].safety is None or them[0].safety.can_give is None:
        return None
    return them[0].safety.can_give.value


def weak_fuses(parts: Iterable[Part]) -> tuple[Part, ...]:
    """The fuses of a design with a battery that its records do not show to be strong enough.

    A fuse that opens under more current than it can break may go on burning.
    """
    held = list(parts)
    if not any(map(is_battery, held)):
        return ()
    most = given_by(held)

    def weak(part: Part) -> bool:
        if part.safety is None or not _is_fuse(part) or _is_drawn(part, _HOLDERS):
            return False
        breaks = part.safety.breaks
        return breaks is None or most is None or breaks.value < most

    return tuple(one for one in held if weak(one))


def lacks_fuse(guide: Guide) -> bool:
    """Whether anything but a fuse is joined to the battery's own line, or no fuse is.

    What lies between the battery and its fuse is cut off by nothing. The robot's plug has to lie
    there, and what a resistor lets through burns no wire. Anything else there is a question.
    """
    if joined(guide) in (None, "cells") or not any(map(is_battery, guide.parts)):
        return False
    parts, lines = {one.id: one for one in guide.parts}, battery_lines(guide)
    beside: list[Part | None] = []
    for one in guide.wiring:
        sides = (parts.get(one.left_part or ""), parts.get(one.right_part or ""))
        ours = [part is not None and is_battery(part) for part in sides]
        if any(ours):
            # A wire of its own from the battery: from its plus, wherever it leads.
            ends = [(wire.start, wire.end)[ours.index(True)] for wire in one.wires]
            shared = one.right.casefold() == SHARED
            if not shared and not all(end.casefold() in _BACK for end in ends):
                beside += [part for part, own in zip(sides, ours, strict=True) if not own]
        elif not of_the_plug(guide, one) and lines & {wire.end for wire in one.wires}:
            beside.append(sides[0])

    def cuts(part: Part | None) -> bool:
        return part is not None and _is_fuse(part)

    def harmless(part: Part | None) -> bool:
        ohm = None if part is None or part.drawn is None else part.drawn.resistance
        return ohm is not None and ohm.value >= LEAST_OHM

    fuses = [one for one in guide.parts if _is_fuse(one) and not _is_drawn(one, _HOLDERS)]
    return (
        not fuses
        or not any(map(cuts, beside))
        or not all(cuts(one) or harmless(one) for one in beside)
    )


#: What cells lie in, by its name.
_HOLDS_CELLS = re.compile(
    r"\b(?:battery|batteries|cells?|AAA?)\b.*\b(?:box|case|holder|tray)\b"
    r"|\b(?:box|case|holder|tray)\b.*\b(?:battery|batteries|cells?|AAA?)\b",
    re.IGNORECASE,
)
NO_CELL_HOLDER_TITLE = "Where the cells go"
_NO_CELL_HOLDER = "The design does not say which holder the cells go into."


def lacks_cell_holder(guide: Guide) -> bool:
    """Whether the design has loose cells, and nothing in its lists or its wiring holds them."""
    names = [one.name for one in guide.parts]
    names += [side for one in guide.wiring for side in (one.left, one.right)]
    return joined(guide) == "cells" and not any(map(_HOLDS_CELLS.search, names))


def lacks_source(guide: Guide) -> bool:
    """Whether the design has lines with power, or a battery's plug, and nothing that feeds them."""
    return bool(guide.power_nets) and not any(is_battery(one) or is_usb(one) for one in guide.parts)


# -- the lines behind a switch -------------------------------------------------------------------

LINES_TITLE = "Lines that no check covers"
_LINES_ASKED = (
    "The design does not record every line that gets the battery's power, so no check covers "
    "these: "
)
_SWITCH = re.compile(r"\b(?:switch|relay)(?:es|s)?\b", re.IGNORECASE)
#: What a contact is called that leads back to the source, where its line has no name of its own.
_BACK = frozenset(
    {"-", "\u2212", "black wire", "contact marked \u2212", "gnd", "ground", "minus contact"}
)


def is_switch(name: str, part: Part | None) -> bool:
    """Whether a thing in the wiring opens and closes a line, by its picture or by its name."""
    drawn = part is not None and _is_drawn(part, ("slide_switch_board",))
    return drawn or _SWITCH.search(name) is not None


def _contacts(guide: Guide) -> dict[str, tuple[Part | None, dict[str, str | None]]]:
    """Each thing the wiring joins: its part, and its contacts with the shared line of each."""
    parts = {one.id: one for one in guide.parts}
    found: dict[str, tuple[Part | None, dict[str, str | None]]] = {}
    for one in guide.wiring:
        shared = one.right.casefold() == SHARED
        left = found.setdefault(one.left, (parts.get(one.left_part or ""), {}))[1]
        for wire in one.wires:
            left[wire.start] = wire.end if shared else None
        if not shared:
            right = found.setdefault(one.right, (parts.get(one.right_part or ""), {}))[1]
            right.update({wire.end: None for wire in one.wires})
    return found


def behind_switches(guide: Guide) -> tuple[str, ...]:
    """The lines at a switch of the power that the guide has no check for."""
    known, back = {one.name for one in guide.power_nets}, _returns(guide)
    places = {one.at for one in guide.power_nets}
    lines = battery_lines(guide)
    found: list[str] = []
    for name, (part, contacts) in _contacts(guide).items():
        drawn = part is not None and _is_drawn(part, ("slide_switch_board",))
        if not is_switch(name, part):
            continue
        where = {one: f"{pin_said(one)} of {side(name)}" for one in contacts}
        on = [one for one, line in contacts.items() if line in known or where[one] in places]
        if not drawn and not on and not lines & {line for line in contacts.values() if line}:
            # A switch that tells a board something, and that no power goes through.
            continue
        found += [
            where[one] if line is None else quoted(line)
            for one, line in contacts.items()
            if one not in on and line not in back and one.casefold() not in _BACK
        ]
    return tuple(dict.fromkeys(found))


def unmeasured(guide: Guide) -> tuple[str, ...]:
    """The lines with power that no check covers: those the guide names, and those it does not."""
    return tuple(dict.fromkeys((*guide.unmeasured, *behind_switches(guide))))


def asked(guide: Guide) -> tuple[str, ...]:
    """What plug, fuse and lines leave to be answered before anything gets power."""
    found: list[str] = []
    state = joined(guide)
    if state is not None and state in _PLUG_ASKED:
        found.append(_PLUG_ASKED[state])
    if lacks_source(guide):
        found.append(_NO_SOURCE)
    if lacks_cell_holder(guide):
        found.append(_NO_CELL_HOLDER)
    if lacks_fuse(guide):
        found.append(_NO_FUSE)
    if weak_fuses(guide.parts):
        found.append(_FUSE_ASKED)
    lines = unmeasured(guide)
    if lines:
        found.append(f"{_LINES_ASKED}{', '.join(lines)}."[:600])
    return tuple(found)


# -- the meter where the battery is joined -------------------------------------------------------


def _and(said: Sequence[str]) -> str:
    *most, last = said
    return f"{', '.join(most)} and {last}" if most else last


@dataclass(frozen=True)
class PlugCheck:
    """One measurement where the battery is joined to the robot."""

    title: str
    text: str
    right: str
    warning: str
    #: Whether it is a question, and nothing to be done before somebody has answered it.
    stops: bool = False


#: Said before a check at a plug that nobody has settled.
ONCE_SETTLED = "Do this check once you have the right plug and its joints are made. "
_SILENT = (
    "The multimeter is silent. A short sound that stops by itself is a capacitor filling up, and "
    "is right too."
)


def plug_check(guide: Guide) -> PlugCheck | None:
    """What to measure where the battery is joined, before it ever is.

    Every guide with a battery and a wiring has it, whatever is known of the plug. It is made with
    the switch off. A switch that needs the battery's own voltage to close stays open for a meter,
    so what lies behind one is measured at its own contacts, by the check of that line.
    """
    state = joined(guide)
    if state is None or not guide.wiring:
        return None
    fuse = any(map(_is_fuse, guide.parts))
    switch = any(_is_drawn(one, ("slide_switch_board",)) for one in guide.parts)
    ready = ["the fuse is in"] if fuse else []
    ready += ["the robot's power switch is off"] if switch else []
    if state == "cells" and lacks_cell_holder(guide):
        return PlugCheck(
            title="Stop here: ask where the cells go",
            stops=True,
            text="Ask someone who knows the design which holder the cells go into, and which of "
            "its two ends is plus, before you go on: the design names no holder. Once you know, "
            "and once the person who knows electronics has looked at that holder, take every cell "
            "out of it. Hold the red tip on its plus end and the black tip on its "
            "minus end, where its wires or its board begin. The two tips must not touch each "
            "other. What is joined by mistake here shorts the cells at once.",
            right=_SILENT,
            warning="If it goes on sounding, never put the cells in. Look for a bridge of "
            "solder and for wires that touch, put it right, and do this check again.",
        )
    if state == "cells":
        return PlugCheck(
            title="Listen for a short where the holder of the cells is joined",
            text=f"See that {_and(['every cell is out of its holder', *ready])}. Hold the red tip "
            "on the plus end of the empty holder and the black tip on its minus end, where its "
            "wires or its board begin. The two tips must not touch each other. What is joined by "
            "mistake here shorts the cells at once"
            + (", and the fuse does not help, for it comes after this place." if fuse else "."),
            right=_SILENT,
            warning="If it goes on sounding, never put the cells in. Look for a bridge of "
            "solder and for wires that touch, put it right, and do this check again.",
        )
    plug = guide.battery_plug
    name = None if plug is None else plug.name
    marked = any(
        wire.start.startswith("contact marked")
        for one in guide.wiring
        if of_the_plug(guide, one)
        for wire in one.wires
    )
    at = (
        ("contact marked +", "contact marked \u2212")
        if marked
        else ("plus contact", "minus contact")
    )
    ready = ["the battery is unplugged and away from the robot", *ready]
    return PlugCheck(
        title="Listen for a short at the robot's own battery plug",
        text=("" if name is None else f"The pictures call this plug {quoted(name)}. ")
        + (ONCE_SETTLED if plug_waits(guide) else "")
        + f"See that {_and(ready)}. Hold the red tip on the {at[0]} of the robot's own battery "
        f"plug and the black tip on its {at[1]}. The two tips must not touch each other. What is "
        "joined by mistake here shorts the battery at once"
        + (", and the fuse does not help, for it comes after this plug." if fuse else "."),
        right=_SILENT,
        warning="If it goes on sounding, never plug the battery in. Look for a bridge of solder "
        "between the two contacts and for wires that touch, put it right, and do this check again.",
    )
