"""The robot's own battery plug, and the fuse behind it: what must be asked and measured there.

A pack's plug and the robot's have to be the two different halves of a pair. A design once named
the half with holes for the robot, a LiPo pack has the half with holes too, and only a person saw
that the two do not go together. And what is joined by mistake in that plug lies before the fuse:
no other check with the meter is made there.

The writer asks this module what to say, and the checker asks it again of what was written.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from physgate.build.guide.schema import Drawing, Guide, Part, SafetyCategory, WiringStep

#: The halves of an XT60 pair that a robot may have, by their pictures.
HALVES: frozenset[Drawing] = frozenset({"xt60_holes", "xt60_socket"})
_BATTERIES: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery"})
_HOLDERS: frozenset[Drawing] = frozenset({"fuse_clip", "fuse_holder"})

# -- do the two plugs go together ----------------------------------------------------------------

#: What a person sees at once and no meter finds.
HOLD = "Hold the two plugs together. Both have holes, or both have pins: they do not fit."
#: With wires on the robot's plug, one that goes in gives the robot its power.
APART = "Look only, and do not push one into the other."
PLUG_TITLE = "The battery's plug and the robot's"
#: Said beside each picture that has the robot's plug, while nobody knows that it is the right one.
PLUG_YET = (
    f"Do not make this joint yet. {HOLD} {APART} One must have two holes and the other two pins. "
    "Ask someone who knows the design which plug the robot gets, before you go on."
)
_PLUG_ASKED = {
    "same": "By the design, the battery's plug and the robot's may be the same half of a pair, "
    "and then they do not fit.",
    "not_told": "The design does not say whether the battery's plug and the robot's go together.",
}


def plug_waits(guide: Guide) -> bool:
    """Whether nobody knows yet that the battery's plug and the robot's are the two halves."""
    return guide.battery_plug is not None and guide.battery_plug.halves in _PLUG_ASKED


def plug_steps(guide: Guide) -> tuple[WiringStep, ...]:
    """The pictures of the wiring that have the robot's own battery plug."""
    plug = guide.battery_plug
    if plug is None or plug.name is None:
        return ()
    name = plug.name.casefold()
    return tuple(one for one in guide.wiring if name in (one.left.casefold(), one.right.casefold()))


# -- can the fuse break what the battery gives ---------------------------------------------------

FUSE_TITLE = "A person must check the fuse"
_FUSE_ASKED = (
    "Nobody has checked that the fuse can cut off what the battery gives when its two lines touch."
)


def _is_drawn(part: Part, kinds: frozenset[Drawing]) -> bool:
    return part.drawn is not None and part.drawn.name in kinds


def weak_fuses(parts: Iterable[Part]) -> tuple[Part, ...]:
    """The fuses of a design with a battery that its records do not show to be strong enough.

    A fuse that opens under more current than it can break may go on burning. A pack gives more
    than its rating when its ends are joined, so one that breaks less than that rating is too weak.
    """
    held = list(parts)
    batteries = [
        one.safety for one in held if one.safety is not None and one.safety.category in _BATTERIES
    ]
    if not batteries:
        return ()
    given = [None if one.can_give is None else one.can_give.value for one in batteries]
    most = None if None in given else max(one for one in given if one is not None)

    def weak(part: Part) -> bool:
        if part.safety is None or part.safety.category != "fuse" or _is_drawn(part, _HOLDERS):
            return False
        breaks = part.safety.breaks
        return breaks is None or most is None or breaks.value < most

    return tuple(one for one in held if weak(one))


def asked(guide: Guide) -> tuple[str, ...]:
    """What the plug and the fuse leave to be answered before anything gets power."""
    found: list[str] = []
    if guide.battery_plug is not None and guide.battery_plug.halves in _PLUG_ASKED:
        found.append(_PLUG_ASKED[guide.battery_plug.halves])
    if weak_fuses(guide.parts):
        found.append(_FUSE_ASKED)
    return tuple(found)


# -- the meter at the plug -----------------------------------------------------------------------

#: The one line that tells to put a switch on while nothing can give power. It leads to none, and
#: :func:`.stops.tells_of_power` knows it word for word.
DEAD_SWITCH = "Put the robot's power switch on, for this check alone."


def _and(said: Sequence[str]) -> str:
    *most, last = said
    return f"{', '.join(most)} and {last}" if most else last


@dataclass(frozen=True)
class PlugCheck:
    """One measurement at the robot's own battery plug."""

    title: str
    text: str
    right: str
    warning: str


def plug_checks(guide: Guide) -> tuple[PlugCheck, ...]:
    """What to measure at the robot's own battery plug before the battery is ever plugged in."""
    plug = guide.battery_plug
    if plug is None or not guide.wiring:
        return ()
    fuse = any(one.safety is not None and one.safety.category == "fuse" for one in guide.parts)
    switch = any(_is_drawn(one, frozenset({"slide_switch_board"})) for one in guide.parts)
    tips = (
        "Hold the red tip on the plus contact of the robot's own battery plug and the black tip "
        "on its minus contact. The two tips must not touch each other."
    )
    right = (
        "The multimeter is silent. A short sound that stops by itself is a capacitor filling up, "
        "and is right too."
    )
    warning = (
        "If it goes on sounding, never plug the battery in. Look for a bridge of solder between "
        "the two contacts and for wires that touch, put it right, and do this check again."
    )
    ready = ["the battery is unplugged and away from the robot"]
    ready += ["the fuse is in"] if fuse else []
    ready += ["the robot's power switch is off"] if switch else []
    first = PlugCheck(
        title="Listen for a short at the robot's own battery plug",
        text=("" if plug.name is None else f"The pictures call this plug \u201c{plug.name}\u201d. ")
        + (
            "Do this check once you have the right plug and its joints are made. "
            if plug_waits(guide)
            else ""
        )
        + f"See that {_and(ready)}. {tips} What is joined by mistake here shorts the battery "
        "at once"
        + (", and the fuse does not help, for it comes after this plug." if fuse else "."),
        right=right,
        warning=warning,
    )
    if not switch:
        return (first,)
    again = PlugCheck(
        title="Listen at the same plug again, with the switch the other way",
        text=f"The battery is still unplugged. {DEAD_SWITCH} {tips} Then put the switch back to "
        "off.",
        right=right,
        warning="If it goes on sounding, never plug the battery in. Two lines behind the switch "
        "are joined that must not be: find where they touch, put it right, and do both checks "
        "again.",
    )
    return (first, again)
