"""What a guide says beside its steps: what to know before it, and what to do if it goes wrong.

Every sentence is fixed, and chosen by what the guide has. The writer puts them there, and the
checker asks for each of them again: that a battery which swells is left alone, and that the power
is taken away before anything is looked at, may not be lost from a guide.
"""

from __future__ import annotations

from physgate.build.guide.power import BATTERY_FIRE, BY_CODE, is_of
from physgate.build.guide.schema import Guide, Note, ShownSupply, Trouble
from physgate.build.guide.source import is_battery
from physgate.build.guide.warnings import connects, dangerous


def by_cable(guide: Guide) -> bool:
    """Whether the guide tells to join the board to a computer with its cable."""
    return any(
        isinstance(shown, ShownSupply) and shown.supply == "micro_usb_cable"
        for held in guide.program
        for step in held.steps
        for shown in step.shows
    )


def troubles(guide: Guide) -> tuple[Trouble, ...]:
    """What may go wrong, and what to do: first with the power, then with the solid parts."""
    if dangerous(guide):
        return ()
    return (*(_with_power(guide) if guide.wiring else ()), *_with_parts(guide))


def _with_parts(guide: Guide) -> list[Trouble]:
    """What may go wrong with solid parts, for the kinds of part this design has."""
    if not guide.assembly:
        return []
    drawn = {one.drawn.name for one in guide.parts if one.drawn is not None}
    known: list[tuple[bool, str, str, str]] = [
        (
            any(one.startswith("screw") for one in drawn),
            "A screw does not go in.",
            "The holes do not line up yet, or it is a screw of another step.",
            "Take it out and compare it with the picture. Loosen the screws beside it a little, "
            "line the holes up, and put it in again. Do not force it.",
        ),
        (
            any(one.role == "printed" for one in guide.parts),
            "A printed part does not fit.",
            "Loose threads or rough edges from the printer are in the way.",
            "Take them off with a small file, a little at a time, and try again. Do not force it.",
        ),
        (
            any("gear_" in one for one in drawn),
            "The gears jam or slip.",
            "They stand too near each other, or too far apart.",
            "Disconnect the power. Loosen what holds one of them, set it so that the teeth meet "
            "with a little play, and tighten it again.",
        ),
        (
            "screw_set" in drawn,
            "A part turns on its shaft.",
            "The set screw that holds it is loose, or it misses the flat side of the "
            "shaft, where the shaft has one.",
            "Disconnect the power. Loosen the set screw, turn the part until the screw points at "
            "the flat side, and tighten it again.",
        ),
    ]
    return [
        Trouble(source=BY_CODE, see=see, reason=reason, fix=fix)
        for asked, see, reason, fix in known
        if asked
    ]


def notes(guide: Guide) -> tuple[Note, ...]:
    """What to know before starting."""
    if dangerous(guide) or not guide.assembly:
        return ()
    found: list[tuple[str, str]] = []
    kinds = {one.safety.category for one in guide.parts if one.safety is not None}
    if guide.wiring and not connects(guide):
        # Nothing of a guide that ends before any power speaks of the first time there is some.
        found.append(
            (
                "Get help with soldering",
                "If you have never done it, ask someone who works with electronics to show you.",
            )
        )
    elif guide.wiring:
        found.append(
            (
                "Get help with two things",
                "Soldering, if you have never done it, and a look at the source of the power, its "
                "plug, the fuse and your wiring before there is any power. This guide stops there "
                "until a person who knows electronics has looked and has said yes.",
            )
        )
    lithium = "lithium_battery" in kinds or any(
        one.safety is not None and one.safety.category == "supply" and is_battery(one)
        for one in guide.parts
    )
    if lithium:
        found.append(
            (
                "The battery is the greatest danger here",
                "A lithium battery can catch fire if its two ends touch, or if it is charged "
                "wrongly. Keep it out of the robot, and unplugged, until the guide says so. "
                "Stop using it if it smells, leaks, or changes its colour or its shape. "
                f"{BATTERY_FIRE}",
            )
        )
    if "battery" in kinds:
        found.append(
            (
                "Batteries can burn you",
                "Metal that joins the two ends of a battery gets very hot at once. Keep coins, "
                "tools and loose screws away from them, and keep loose cells out of their holder "
                "until the guide says so. Never mix kinds, or old and new ones. Charge only the "
                "ones that say they can be charged, with a charger made for that kind.",
            )
        )
    found.append(
        (
            "If you get stuck",
            "Stop, disconnect the power, and look at what may go wrong at the end of this guide. "
            "Nothing is lost by waiting a day and asking someone.",
        )
    )
    return tuple(Note(source=BY_CODE, title=title, text=text) for title, text in found)


def _with_power(guide: Guide) -> list[Trouble]:
    """What may go wrong with the power and the program."""
    found = [
        Trouble(
            source=BY_CODE,
            see="Something gets hot, smells or smokes.",
            reason="Two lines may be joined that must not be, or a part is the wrong way round.",
            fix="Disconnect the power at once, and touch nothing until it is cold. Then go through "
            "the pictures of the wiring and the checks under them again."
            + (f" {BATTERY_FIRE}" if any(map(is_battery, guide.parts)) else ""),
        ),
        Trouble(
            source=BY_CODE,
            see="Nothing happens when the power is connected.",
            reason="A joint is loose, or a wire is not where its picture has it.",
            fix="Disconnect the power first. Then pull each wire a little and compare it with its "
            "picture.",
        ),
    ]
    if any(is_of(one, frozenset({"fuse"})) for one in guide.parts):
        found.append(
            Trouble(
                source=BY_CODE,
                see="The fuse has blown.",
                reason="More current went through it than the design allows.",
                fix="Disconnect the power and find the fault first. Then fit a new fuse with the "
                "rating the design states, and no higher.",
            )
        )
    if by_cable(guide):
        # Only where the page of the program tells to connect the board, and does not stop.
        found.append(
            Trouble(
                source=BY_CODE,
                see="The computer does not find the board.",
                reason="Some USB cables only charge, and carry no data.",
                fix="Try another USB cable, and then another socket of the computer.",
            )
        )
    if any(is_of(one, frozenset({"motor"})) for one in guide.parts):
        found.append(
            Trouble(
                source=BY_CODE,
                see="A motor turns the wrong way.",
                reason="Its wires may not be where their picture has them.",
                fix="Disconnect the power. Then compare each wire of that motor with its picture. "
                "If they are right, ask someone who knows the design.",
            )
        )
    return found
