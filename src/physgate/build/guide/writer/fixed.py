"""The sentences of a guide that tell its reader what to do, but for the actions of its steps.

Each is a fixed text with names and figures filled in from the guide's own wiring table, nets and
safety categories. No AI sees them, words them or can take one away.

Where the facts in them come from, each page read in December 2026:

- the signs of a failing lithium battery, and to stop using it: U.S. Fire Administration,
  https://usfa.fema.gov/prevention/home-fires/prevent-fires/batteries/
- to get outside and call the fire service when one smokes: New York State Division of Homeland
  Security, https://www.dhses.ny.gov/lithium-ion-battery-fire-warning-signs
- a NiMH cell whose ends are joined gives enough current to burn skin or start a fire: Energizer,
  Nickel Metal Hydride Handbook and Application Manual (NiMH02.01), "Care and Handling"
- not to solder on a battery, not to mix kinds or old and new, and what a cell put in the wrong way
  round does: Toshiba, https://www.toshiba-lifestyle.com/jp/batteries-other-en/precautions
- the black lead belongs in COM and the red one in V, never in A, and a minus sign shows that the
  tips are the other way round: Fluke, "How to Measure DC Voltage with a Digital Multimeter"
- continuity is tested with no power, and a large capacitor makes one short sound: Adafruit,
  https://learn.adafruit.com/multimeters/continuity
- the shape of an XT60 plug keeps it from going in the wrong way round: SparkFun,
  https://www.sparkfun.com/xt60-connectors-male-female-pair.html
- the gears in a motor can break when its shaft is turned from outside: a reply of the maker
  Pololu, https://forum.pololu.com/t/25d-37d-gearmotors-reverse-mechanical-input/7026

The order is part of what they say. The parts go in with nothing connected; each joint is made and
compared with its picture; the meter is used while there is no power; and the battery is connected
last of all, by the first power-up. Where the design leaves out how something is powered, or a
rating, or which leg is plus, the power-up is not told at all, and the guide says what is missing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from physgate.build.guide.schema import (
    RATED,
    DoList,
    DoStep,
    Guide,
    Note,
    Part,
    SafetyCategory,
    Shown,
    ShownPart,
    ShownSupply,
    Supply,
    Trouble,
    WiringStep,
    WrittenByCode,
)
from physgate.build.guide.warnings import dangerous
from physgate.build.guide.writer.actions import AS_SHOWN, Told
from physgate.build.guide.writer.said import is_power, several, short_name, side, the

BY_CODE = WrittenByCode(kind="written_after_the_run_by_code")
_BATTERY: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery"})
_LIVE: frozenset[SafetyCategory] = _BATTERY | {"supply"}
#: The most wires of one picture that are said in words beside it.
MOST_WIRES = 8
NOT_YET = (
    "Do not make this joint yet. It is what gives the robot its power, so it is the last one of "
    "all: the first power-up, under Test, says when."
)
NEVER_YET = (
    "Do not make this joint. It is what gives the robot its power, and this guide does not have "
    "the steps that must come first."
)
LAST = (
    "Do not connect the battery until the robot is fully assembled and every check of the wiring "
    "is right."
)
LAST_POWER = (
    "Do not connect any power until the robot is fully assembled and every check of the wiring is "
    "right."
)
STOP_AT_ONCE = (
    "If anything gets hot, smells, smokes or sparks, disconnect the power at once. Leave it alone "
    "until it is cold, and then look for the fault."
)
KEEP_PLUG = (
    "The battery's wires end in a plug, and that plug goes into the XT60 socket: the "
    "two together make the joints of this picture. Never cut the plug off, and join nothing to "
    "the battery's own wires."
)
BATTERY_FIRE = (
    "If the battery itself swells, hisses, smokes or gets too hot to touch, do not touch it: get "
    "everyone outside, stay outside, and call the fire service."
)


def _is(part: Part, kinds: frozenset[SafetyCategory]) -> bool:
    return part.safety is not None and part.safety.category in kinds


def _shows(parts: Sequence[str], *supplies: Supply) -> tuple[Shown, ...]:
    held: list[Shown] = [ShownPart(kind="part", part=one) for one in dict.fromkeys(parts)]
    held += [ShownSupply(kind="supply", supply=one) for one in supplies]
    return tuple(held[-4:])


class _Steps:
    """The steps of one list, each with an id of its own."""

    def __init__(self, prefix: str) -> None:
        self.prefix = prefix
        self.held: list[DoStep] = []

    def add(
        self, title: str, text: str, *, right: str | None = None, warning: str | None = None,
        shows: tuple[Shown, ...] = (), file: str | None = None,
    ) -> None:  # fmt: skip
        """One more thing to do."""
        name = f"{self.prefix}_step_{len(self.held) + 1}"
        self.held.append(
            DoStep(
                source=BY_CODE, id=name, title=title[:200], text=text[:1200], right_when=right,
                warning=warning, shows=shows, file=file,
            )
        )  # fmt: skip


# -- in the assembly -----------------------------------------------------------------------------


@dataclass(frozen=True)
class StepWords:
    """Everything one step of the assembly says."""

    title: str
    text: tuple[str, ...]
    right_when: str
    tools: tuple[str, ...]


def _put(placed: str, many: bool) -> str:
    if many:
        return f"Put these in their places, as the picture shows: {placed}."
    return f"Put {placed} in its place, as the picture shows."


def step_words(
    parts: Mapping[str, Part],
    coming: Mapping[str, str],
    did: Sequence[Told],
    left_out: Sequence[Part],
) -> StepWords:
    """The words of a step that brings ``coming``, its placed parts each with its kind.

    ``did`` are the actions that hold. What none of them is about is said here: solid parts to be
    put in place, the parts of the power, and those the design gives no place.
    """

    def counted(kinds: Iterable[str]) -> list[tuple[Part, int]]:
        return [(parts[kind], n) for kind, n in Counter(kinds).items()]

    about = {one for told in did for one in told.parts}
    rest = counted(k for one, k in coming.items() if one not in about and not is_power(parts[k]))
    live = counted(kind for kind in coming.values() if _is(parts[kind], _LIVE))
    others = counted(
        kind for kind in coming.values() if is_power(parts[kind]) and not _is(parts[kind], _LIVE)
    )
    text = [one.text for one in did]
    if rest:
        text.append(_put(the(rest), sum(n for _, n in rest) > 1))
    if others:
        text.append(
            f"{_put(the(others), sum(n for _, n in others) > 1)} Connect nothing yet: the wires "
            "come later in this guide."
        )
    if live:
        text.append(
            f"{_put(the(live), sum(n for _, n in live) > 1)} Leave it unplugged, and let no metal "
            "touch its ends."
        )
    small = [one for one in left_out if one.role == "fastener"]
    left_out = [one for one in left_out if one.role != "fastener"]
    if small:
        names = the((one, None if one.count is None else one.count.value) for one in small)
        usual = " A washer usually lies under the head of a screw, or under a nut."
        text.append(
            f"The pictures do not show {names}, because the design does not record where each "
            f"goes.{usual if any('washer' in one.name.lower() for one in small) else ''} If you "
            "cannot tell, ask someone who knows the design."
        )
    if left_out:
        names = the((one, None if one.count is None else one.count.value) for one in left_out)
        more = " Connect nothing of this yet." if any(is_power(one) for one in left_out) else ""
        text.append(
            f"The design does not record the place of {names}.{more} Ask someone who knows the "
            "design before you go on."
        )
    main = [one for one in (*rest, *others, *live) if one[0].role != "fastener"]
    if did:
        title = did[0].title
    elif main or rest:
        title = f"Put {the((main or rest)[:3])} in place"
    elif left_out:
        title = f"Ask where to put {the((one, None) for one in left_out[:3])}"
    else:
        title = "Compare it with the picture"
    right = list(dict.fromkeys([*([AS_SHOWN] if coming else []), *(one.right_when for one in did)]))
    return StepWords(
        title=title[:200],
        text=tuple(one[:1200] for one in text[:8])
        or ("This step brings no new part. Hold what you have beside the picture.",),
        right_when=" ".join(right) or "You know where each of them goes.",
        tools=tuple(dict.fromkeys(tool for one in did for tool in one.tools)),
    )


# -- the wiring ----------------------------------------------------------------------------------


def _live(guide: Guide, step: WiringStep) -> bool:
    parts = {one.id: one for one in guide.parts}
    sides = [parts[one] for one in (step.left_part, step.right_part) if one is not None]
    return any(_is(one, _LIVE) for one in sides)


def _plugged(guide: Guide) -> bool:
    """Whether the battery has the plug that goes into the socket of this design."""
    drawn = {one.drawn.name for one in guide.parts if one.drawn is not None}
    return {"lipo_2s_xt60", "xt60_socket"} <= drawn


def _wires(step: WiringStep) -> str:
    return "; ".join(
        f"{one.start} to {one.end} with {'an' if one.colour[0] in 'aeiou' else 'a'} "
        f"{one.colour.replace('_', ' ')}"
        for one in step.wires[:MOST_WIRES]
    )


def wiring_words(guide: Guide, step: WiringStep) -> str:
    """What stands beside one picture of the wiring."""
    drawn = {one.id: one.drawn.name for one in guide.parts if one.drawn is not None}
    ends = {drawn.get(one) for one in (step.left_part, step.right_part) if one is not None}
    if "lipo_2s_xt60" in ends and _live(guide, step) and _plugged(guide):
        # The wires of this picture are the battery's own, so nothing is said of joining them.
        return f"{NOT_YET if guide.assembly else NEVER_YET} {KEEP_PLUG}"
    if len(step.wires) > MOST_WIRES:
        said = (
            f"On the left is {side(step.left)}, on the right {side(step.right)}. "
            "Join each pin on the left to the one beside it on the right, with a wire in the "
            "colour between them, one at a time."
        )
    else:
        said = (
            f"On the left is {side(step.left)}, on the right {side(step.right)}. "
            f"Join {_wires(step)}."
        )
    if _live(guide, step):
        said = f"{NOT_YET if guide.assembly else NEVER_YET} {said}"
    return said[:1200]


def checks(guide: Guide) -> DoList | None:
    """What to look at and to measure before any power, in order; the battery stays unplugged."""
    if not guide.wiring or dangerous(guide):
        return None
    steps = _Steps("wiring_check")
    steps.add(
        "Compare each joint with its picture",
        "Go through the pictures again from the top. Follow each wire with your finger from one "
        "end to the other.",
        right="Each wire goes where its picture has it, and no bare metal touches another wire.",
    )
    if guide.joints != "plugged":
        steps.add(
            "Look at each soldered joint",
            "Where you have soldered, look at the joint from all sides, and pull the wire lightly.",
            right="The solder has flowed round the wire and onto what it is joined to, it reaches "
            "no neighbour, and the wire does not move.",
            warning="Solder only while nothing has power, and never on a battery itself.",
        )
    fuses = [one for one in guide.parts if one.safety is not None and one.safety.category == "fuse"]
    for part in guide.parts:
        if part.safety is None:
            continue
        name = the([(part, 1)])
        if part.safety.category == "fuse" and _pictured(part, "fuse_holder") and len(fuses) > 1:
            # The fuse in it is looked at by its own name.
            continue
        if part.safety.category == "polarised_capacitor" and part.safety.polarity is not None:
            legs = part.safety.polarity
            steps.add(
                f"Look at the legs of {name}",
                f"The plus leg goes to {legs.plus}, and the minus leg to {legs.minus}. The marks "
                "on the part itself tell which leg is which: read what its maker says of them.",
                shows=_shows([part.id]),
            )
        if part.safety.category == "fuse" and part.safety.rating is not None:
            rating = part.safety.rating
            steps.add(
                f"Look at {name}",
                f"The design states {rating.value:g} {rating.unit}. Read the figure on the fuse "
                "itself, and see that the fuse is in its place.",
                right=f"The fuse is in, and says {rating.value:g} {rating.unit}.",
                shows=_shows([part.id]),
            )
    for net in guide.power_nets:
        steps.add(
            f"Listen for a short between {net.name} and {net.returns}",
            "Nothing has power yet. Set the multimeter to the sound it makes when its two tips "
            "touch. Its black lead goes in the socket COM and the red one in the socket marked V. "
            f"Touch the tips together once to hear the sound. Then hold one tip on {net.name} and "
            f"the other on {net.returns}.",
            right="The multimeter is silent. A short sound that stops by itself is a capacitor "
            "filling up, and is right too.",
            warning="If it goes on sounding, stop. Something is joined that must not be: find it "
            "first.",
            shows=_shows([], "multimeter_beep"),
        )
    then = " The section Test says when and how." if guide.assembly else ""
    live = [one for one in guide.parts if _is(one, _LIVE)]
    if any(_is(one, _BATTERY) for one in live):
        steps.add("Leave the battery unplugged", f"{LAST}{then}")
    else:
        steps.add("Leave the power off", f"{LAST_POWER}{then}")
    return DoList(id="wiring_checks", title="Before any power", steps=tuple(steps.held))


def with_wiring(guide: Guide) -> Guide:
    """``guide`` with the words of its wiring, all of them from its own table."""
    if dangerous(guide):
        return guide
    return guide.model_copy(
        update={
            "wiring": tuple(
                one.model_copy(update={"text": wiring_words(guide, one)}) for one in guide.wiring
            ),
            "wiring_checks": checks(guide),
        }
    )


# -- the program and the first power -------------------------------------------------------------


def program(guide: Guide, file: str, *, own_way: bool) -> DoList | None:
    """How the program gets onto the board; ``own_way`` where its settings name another way."""
    if dangerous(guide):
        return None
    steps = _Steps("program_1")
    steps.add(
        "Save the program",
        "Save this file on your computer and unpack it into a folder of its own.",
        file=file,
        shows=_shows([], "laptop"),
    )
    steps.add(
        "Open it",
        "Install the editor Visual Studio Code, and in it the extension PlatformIO. Then open the "
        "folder you unpacked.",
        right="The editor shows a small row of PlatformIO buttons at the bottom.",
    )
    if own_way:
        steps.add(
            "Ask how it is sent",
            "The settings of this program name their own way to reach the board. Ask someone who "
            "knows the design before you connect the board to anything.",
        )
    else:
        steps.add(
            "Send it to the board",
            "Leave the battery unplugged, and see that every check of the wiring is right. Connect "
            "the board to the computer with its USB cable. Press the button with the arrow to the "
            "right, which is called Upload.",
            right="The text at the bottom ends with the word SUCCESS.",
            shows=_shows([], "micro_usb_cable"),
        )
        steps.add("Take the cable out again", "Disconnect the USB cable before you go on.")
    return DoList(id="program_1", title="Put the program on the board", steps=tuple(steps.held))


def unknown(guide: Guide) -> tuple[str, ...]:
    """What of the power the design leaves out: with any of it, nobody is told to connect it."""
    names = {one.id: short_name(one) for one in guide.parts}
    found: list[str] = []
    if guide.unwired:
        found.append(
            f"how these are joined to power: {several([names[one] for one in guide.unwired])}"
        )
    rated = [
        short_name(one)
        for one in guide.parts
        if one.safety is not None and one.safety.category in RATED and one.safety.rating is None
    ]
    if rated:
        found.append(f"the rating of these: {several(rated)}")
    legs = [
        short_name(one)
        for one in guide.parts
        if one.safety is not None
        and one.safety.category == "polarised_capacitor"
        and one.safety.polarity is None
    ]
    if legs:
        found.append(f"which leg goes where on these: {several(legs)}")
    if any(_is(one, _LIVE) for one in guide.parts) and not guide.power_nets:
        found.append("which lines of the wiring carry the power")
    return tuple(found)


def _pictured(part: Part, name: str) -> bool:
    return part.drawn is not None and part.drawn.name == name


def _loose(batteries: Sequence[Part]) -> str:
    """What to do with cells that come loose, before the ends of the battery can be measured."""
    if not any(one.safety is not None and one.safety.category == "battery" for one in batteries):
        return ""
    return (
        "If its cells are loose, put them into their holder now, each with its plus end at the "
        "mark + of the holder. "
    )


def _shows_volts(batteries: Sequence[Part]) -> str:
    """What the multimeter shows on a battery, by the rating the design states of it."""
    rated = [one.safety.rating for one in batteries if one.safety is not None]
    volts = {one.value for one in rated if one is not None and one.unit == "V"}
    if len(volts) != 1:
        return "The multimeter shows a voltage, with no minus sign."
    return (
        f"The multimeter shows about {volts.pop():g} V, or somewhat more when the battery is newly "
        "charged, with no minus sign."
    )


def tests(guide: Guide) -> DoList | None:
    """The first tests, from the safest on; the power is connected once all before it is right."""
    if dangerous(guide) or not guide.assembly:
        return None
    steps = _Steps("test_1")
    live = [one for one in guide.parts if _is(one, _LIVE)]
    moves = any(_is(one, frozenset({"motor"})) for one in guide.parts)
    if moves:
        steps.add(
            "Look at what will move",
            "Nothing has power yet. Look at each part that will move, and follow with your eyes "
            "the way it will take. Do not turn it by hand where a motor holds it: that can break "
            "the gears in the motor.",
            right="Nothing stands in its way: no wire, no screw and no other part.",
        )
    lacks = unknown(guide)
    if lacks:
        steps.add(
            "Stop here: do not connect the power",
            f"The design does not say {'; nor '.join(lacks)}. Do not connect any power until "
            "someone who knows the design has said it.",
            shows=_shows([one.id for one in live][:3]),
        )
    elif live and guide.wiring:
        battery = [one for one in live if _is(one, _BATTERY)]
        at = [n + 1 for n, one in enumerate(guide.wiring) if _live(guide, one)]
        joints = "; ".join(_wires(one) for one in guide.wiring if _live(guide, one))
        where = f"picture{'' if len(at) == 1 else 's'} {several([str(n) for n in at])}"
        shown = _shows([one.id for one in live][:3])
        plug = bool(battery) and _plugged(guide)
        switch = [one for one in guide.parts if _pictured(one, "slide_switch_board")]
        if battery:
            steps.add(
                "Find plus and minus of the battery",
                f"{LAST} {_loose(battery)}Put the black lead of the multimeter in the "
                "socket COM and the red one in the socket marked V, never in one marked A. "
                "Set it to direct voltage. "
                + (
                    "The ends of the battery are the two metal contacts in its plug: plus is the "
                    "one its red wire goes to, and minus the one of its black wire. "
                    if plug
                    else ""
                )
                + "Hold the red tip on the plus end of the battery and the black tip on its minus "
                "end. The tips must not touch each other.",
                right=_shows_volts(battery),
                warning="A minus sign means that plus and minus are the other way round than you "
                "thought. Mark the ends before you go on.",
                shows=_shows([one.id for one in battery][:2], "multimeter_volts"),
            )
            steps.add(
                "See that plus meets plus",
                "Hold the battery beside what it is to be joined to, and do not join them yet. "
                f"By {where} of the wiring: {joints}."
                + (
                    " Look at how the plug would go in: the plus end you measured must meet the "
                    "end of the socket whose wire goes where the picture has the red wire of the "
                    "battery."
                    if plug
                    else ""
                ),
                right="The plus end you measured meets the plus side, and the minus end the minus "
                "side.",
                warning="A battery the wrong way round can destroy the electronics at once. If you "
                "are not sure, ask someone who works with electronics to look.",
                shows=shown,
            )
        if switch:
            steps.add(
                "Set the power switch to off",
                f"Slide {the((one, 1) for one in switch)} to off, so that nothing runs when the "
                "power is connected.",
                shows=_shows([one.id for one in switch][:2]),
            )
        steps.add(
            "Connect the battery, last of all" if battery else "Connect the power, last of all",
            f"{LAST if battery else LAST_POWER} Have someone hold the robot, or stand it on a "
            "box, so that its wheels and moving parts touch nothing and it cannot fall. "
            + (
                f"Then push the plug of the battery into the XT60 socket, which makes the joints "
                f"of {where} of the wiring. It goes in one way round only: do not force it."
                if plug
                else f"Then make the joints of {where} of the wiring: {joints}."
            ),
            right="Nothing gets hot, smells or smokes.",
            warning=f"{STOP_AT_ONCE} {BATTERY_FIRE}" if battery else STOP_AT_ONCE,
            shows=shown,
        )
        if switch:
            steps.add(
                "Switch it on",
                "Its wheels and moving parts still touch nothing. Keep a hand near the switch, "
                "and switch it on.",
                right="Nothing gets hot, smells or smokes.",
                warning="If it does, switch it off and disconnect the power at once.",
                shows=_shows([one.id for one in switch][:2]),
            )
        volts = [one for one in guide.power_nets if one.volts is not None]
        if volts:
            said = "; ".join(
                f"between {one.name} and {one.returns} about {one.volts.value:g} V"
                for one in volts
                if one.volts is not None
            )
            steps.add(
                "Measure the supply",
                "Set the multimeter to direct voltage. Hold its red tip on the first and its black "
                f"tip on the second, and let the tips touch nothing else: {said}.",
                right="The multimeter shows about that, with no minus sign.",
                warning="If it does not, disconnect the power and go through the wiring again.",
                shows=_shows([], "multimeter_volts"),
            )
        steps.add(
            "Disconnect it again",
            "Disconnect the power before you change anything, and whenever nobody is watching the "
            "robot.",
        )
    if not steps.held:
        return None
    title = "First power-up" if live and not lacks else "First tests"
    return DoList(id="test_1", title=title, steps=tuple(steps.held))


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
    if guide.wiring:
        found.append(
            (
                "Get help with two things",
                "Soldering, if you have never done it, and one look at your wiring before it gets "
                "power for the first time. Ask someone who works with electronics.",
            )
        )
    if "lithium_battery" in kinds:
        found.append(
            (
                "The battery is the greatest danger here",
                "A lithium battery can catch fire if its two ends touch, or if it is charged "
                "wrongly. Keep it unplugged until the guide says so. Stop using it if it smells, "
                f"leaks, or changes its colour or its shape. {BATTERY_FIRE}",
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
            + (f" {BATTERY_FIRE}" if any(_is(one, _BATTERY) for one in guide.parts) else ""),
        ),
        Trouble(
            source=BY_CODE,
            see="Nothing happens when the power is connected.",
            reason="A joint is loose, or a wire is not where its picture has it.",
            fix="Disconnect the power first. Then pull each wire a little and compare it with its "
            "picture.",
        ),
    ]
    if any(_is(one, frozenset({"fuse"})) for one in guide.parts):
        found.append(
            Trouble(
                source=BY_CODE,
                see="The fuse has blown.",
                reason="More current went through it than the design allows.",
                fix="Disconnect the power and find the fault first. Then fit a new fuse with the "
                "rating the design states, and no higher.",
            )
        )
    if guide.program:
        found.append(
            Trouble(
                source=BY_CODE,
                see="The computer does not find the board.",
                reason="Some USB cables only charge, and carry no data.",
                fix="Try another USB cable, and then another socket of the computer.",
            )
        )
    if any(_is(one, frozenset({"motor"})) for one in guide.parts):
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
