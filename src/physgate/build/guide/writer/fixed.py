"""The sentences of a guide that only code may write: everything about wires, power and testing.

Each is a fixed text with names and figures filled in from the guide's own wiring table, nets and
safety categories. No AI sees them, words them or can take one away, and no rule of :mod:`.words`
is asked of them: they are allowed because they stand here.

The order is part of what they say. The parts go in with nothing connected; each joint is made and
compared with its picture; the meter is used while there is no power; and the battery is connected
last of all, by the first power-up. Where the design leaves out how something is powered, or a
rating, or which leg is plus, the power-up is not told at all, and the guide says what is missing.
"""

from __future__ import annotations

from collections.abc import Sequence

from physgate.build.guide.schema import (
    RATED,
    DoList,
    DoStep,
    Guide,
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
from physgate.build.guide.writer.said import short_name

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
STOP_AT_ONCE = (
    "If anything gets hot, smells, smokes or sparks, disconnect the power at once. Leave it alone "
    "until it is cold, and then look for the fault."
)


def _is(part: Part, kinds: frozenset[SafetyCategory]) -> bool:
    return part.safety is not None and part.safety.category in kinds


def several(names: Sequence[str], most: int = 8) -> str:
    """Names in a sentence: "a, b and c"."""
    held = list(dict.fromkeys(names))
    if len(held) > most:
        return f"{', '.join(held[:most])} and {len(held) - most} more"
    return held[0] if len(held) == 1 else f"{', '.join(held[:-1])} and {held[-1]}"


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


def power_parts(placed: Sequence[Part], left_out: Sequence[Part]) -> tuple[str, ...]:
    """What a step says of the parts of the power that it brings."""
    said: list[str] = []
    batteries = [short_name(one) for one in placed if _is(one, _LIVE)]
    others = [short_name(one) for one in placed if not _is(one, _LIVE)]
    if others:
        said.append(
            f"Put each of these in its place, as the picture shows: {several(others)}. Connect "
            "nothing yet: their wires come later in this guide."
        )
    if batteries:
        said.append(
            f"Put this in its place, as the picture shows: {several(batteries)}. Leave it "
            "unplugged."
        )
    if left_out:
        names = several([short_name(one) for one in left_out])
        said.append(f"The design does not record where this goes: {names}. Do not connect it.")
    return tuple(said)


# -- the wiring ----------------------------------------------------------------------------------


def _live(guide: Guide, step: WiringStep) -> bool:
    parts = {one.id: one for one in guide.parts}
    sides = [parts[one] for one in (step.left_part, step.right_part) if one is not None]
    return any(_is(one, _LIVE) for one in sides)


def _wires(step: WiringStep) -> str:
    return "; ".join(
        f"{one.start} to {one.end} with {'an' if one.colour[0] in 'aeiou' else 'a'} "
        f"{one.colour.replace('_', ' ')}"
        for one in step.wires[:MOST_WIRES]
    )


def wiring_words(guide: Guide, step: WiringStep) -> str:
    """What stands beside one picture of the wiring."""
    if len(step.wires) > MOST_WIRES:
        said = (
            "Join each pin on the left to the one beside it on the right, with a wire in the "
            "colour between them, one at a time."
        )
    else:
        said = f"On the left is {step.left}, on the right {step.right}. Join {_wires(step)}."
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
    for part in guide.parts:
        if part.safety is None:
            continue
        name = short_name(part)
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
            f"touch. Hold one tip on {net.name} and the other on {net.returns}.",
            right="The multimeter is silent.",
            warning="If it sounds, stop. Something is joined that must not be: find it first.",
            shows=_shows([], "multimeter_beep"),
        )
    then = " The section Test says when and how." if guide.assembly else ""
    steps.add("Leave the battery unplugged", f"{LAST}{then}")
    return DoList(id="wiring_checks", title="Before any power", steps=tuple(steps.held))


def plain_step(parts: Sequence[Part]) -> tuple[str, str, str]:
    """A step's title, text and sign that it is right, where no answer's own words passed."""
    names = [short_name(one) for one in parts]
    if not names:
        return (
            "Compare it with the picture",
            "This step brings no new part. Hold what you have beside the picture.",
            "Each part sits as it does in the picture.",
        )
    return (
        f"Put in place: {several(names, 3)}"[:200],
        f"Put each of these in its place, as the picture shows: {several(names)}."[:1200],
        "Each part sits as it does in the picture.",
    )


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


def tests(guide: Guide) -> DoList | None:
    """The first tests, from the safest on; the battery is connected in the last but one."""
    if dangerous(guide) or not guide.assembly:
        return None
    steps = _Steps("test_1")
    live = [one for one in guide.parts if _is(one, _LIVE)]
    moves = any(_is(one, frozenset({"motor"})) for one in guide.parts)
    if moves:
        steps.add(
            "Move it by hand",
            "Nothing has power yet. Turn each part that can move, slowly and by hand, as far as it "
            "goes.",
            right="It moves the whole way, and nothing rubs or jams.",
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
        at = [n + 1 for n, one in enumerate(guide.wiring) if _live(guide, one)]
        joints = [_wires(one) for one in guide.wiring if _live(guide, one)]
        where = f"picture{'' if len(at) == 1 else 's'} {several([str(n) for n in at])}"
        steps.add(
            "Connect the battery, last of all"
            if any(_is(one, _BATTERY) for one in live)
            else "Connect the power, last of all",
            f"{LAST} Hold the robot so that its wheels and moving parts touch nothing. Then make "
            f"the joints of {where} of the wiring: {'; '.join(joints)}.",
            right="Nothing gets hot, smells or smokes.",
            warning=STOP_AT_ONCE,
            shows=_shows([one.id for one in live][:3]),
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
                f"Set the multimeter to volts. Hold its red tip on the first and its black tip on "
                f"the second: {said}.",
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
    """What may go wrong with the power and the program, and what to do."""
    if dangerous(guide) or not guide.wiring:
        return ()
    found = [
        Trouble(
            source=BY_CODE,
            see="Something gets hot, smells or smokes.",
            reason="Two lines may be joined that must not be, or a part is the wrong way round.",
            fix="Disconnect the power at once, and touch nothing until it is cold. Then go through "
            "the pictures of the wiring and the checks under them again.",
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
    return tuple(found)
