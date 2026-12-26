"""The wiring, its checks and the first power, in the guide's own fixed sentences.

The writer takes them from here, and the checker works them out again from the finished guide and
asks for each one word for word: a check that was taken out, or softened, is a guide refused.

Where the facts in them come from, each page read in December 2026:

- the black lead belongs in COM and the red one in V, never in A, and a minus sign shows that the
  tips are the other way round: Fluke, "How to Measure DC Voltage with a Digital Multimeter"
- continuity is tested with no power, and a large capacitor makes one short sound: Adafruit,
  https://learn.adafruit.com/multimeters/continuity
- the shape of an XT60 plug keeps it from going in the wrong way round: SparkFun,
  https://www.sparkfun.com/xt60-connectors-male-female-pair.html
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from physgate.build.guide.plugs import (
    HALVES,
    LEADS,
    ONCE_SETTLED,
    OPEN_PLUG,
    PLUG_YET,
    PlugCheck,
    battery_lines,
    is_cell,
    joined,
    lacks_cell_holder,
    of_the_plug,
    plug_check,
    plug_steps,
    plug_waits,
)
from physgate.build.guide.said import (
    NO_RECORD,
    SHARED,
    is_own_word,
    pin_said,
    quoted,
    several,
    short_name,
    side,
    the,
)
from physgate.build.guide.schema import (
    OLD_WORDING,
    RATED,
    DoList,
    DoStep,
    Guide,
    Part,
    PowerNet,
    SafetyCategory,
    Shown,
    ShownPart,
    ShownSupply,
    Supply,
    WiringStep,
    WrittenByCode,
)
from physgate.build.guide.source import (
    AFTER_YES,
    AFTER_YES_INTRO,
    EARLY_HEAD,
    EARLY_LIST,
    FIRST_TESTS,
    PERSON,
    PERSON_AT_JOINT,
    PERSON_LIST,
    PERSON_TITLE,
    POWER_UP,
    SEND,
    early_steps,
    gives_none,
    is_battery,
    needs_person,
    told_as,
    unknown_sources,
)
from physgate.build.guide.stops import (
    ASK,
    FIRST,
    MOTORS_UNCHECKED,
    NO_DRIVING,
    NO_MOVING,
    bare_fuses,
    batteries_in,
    motors_unchecked,
    on_wires,
    questions,
)
from physgate.build.guide.warnings import (
    SOLDER_FIRST,
    TUBE_FIRST,
    dangerous,
    gives_power,
    has_joints,
    waiting_fuses,
)

BY_CODE = WrittenByCode(kind="written_after_the_run_by_code")
#: The most wires of one picture that are said in words beside it.
MOST_WIRES = 8
#: No more than this is the voltage of one cell that is not of lithium.
ONE_CELL_V = 1.6
NOT_YET = (
    "Do not make this joint yet. It is what gives the robot its power, so it is the last one of "
    "all: the first power-up, under Test, says when."
)
NEVER_YET = (
    "Do not make this joint. It is what gives the robot its power, and this guide does not have "
    "the steps that must come first. The picture is here only so that you know what it shows."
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
NEVER_CONNECTED = (
    "Do not connect {what}: this guide does not have the steps that must come before it."
)
KEEP_PLUG = (
    "The battery's wires end in a plug, and that plug goes into the robot's own: the two together "
    f"make the joints of this picture. {LEADS}"
)
#: The same where nobody knows yet that the two plugs go together.
KEEP_UNSURE_PLUG = (
    "How the battery is joined to the robot is still an open question: the open points say what to "
    f"ask. {LEADS}"
)
#: Said wherever a wire goes to a fuse that has none of its own: heat spoils it.
NO_SOLDER = "Solder nothing to the fuse itself."
BATTERY_FIRE = (
    "If the battery itself swells, hisses, smokes or gets too hot to touch, do not touch it: get "
    "everyone outside, stay outside, and call the fire service."
)


#: Said once, where something moves: a first run is a thing of its own, and no record has its steps.
def _no_moves(guide: Guide) -> str:
    """Where the tests end: only of what has wheels is it said that it does not drive yet."""
    rolls = any(re.search(r"\bwheels?\b", one.name, re.IGNORECASE) for one in guide.parts)
    return NO_DRIVING if rolls else NO_MOVING


#: The stop before the person's at the end of the checks: what else has to wait.
OFF_TITLE = "Stop here: leave the power off"
#: Who answers what, where a page stops for a question of the design as well as for the look.
TWO_PEOPLE = (
    "Two things come before any power. First, someone who knows the design answers what this step "
    "lists. Second, a person who knows electronics looks at the robot itself: that is the stop "
    "after this one. An answer to the one is no yes to the other. One person may do both, who "
    "knows both. This is open in the design:"
)
#: Said where nothing of the design is known to give power, so that no step can connect it.
NO_SOURCE_KNOWN = (
    "The design does not show what gives the robot its power, so this guide has no steps for it. "
    "That person has to find the source first, and says how and when it is connected."
)
#: Said beside a joint of what may give power, though the design does not call it a source.
MAY_GIVE = (
    "Do not make this joint yet. The design does not show whether something here gives the robot "
    "its power."
)


def is_of(part: Part, kinds: frozenset[SafetyCategory]) -> bool:
    """Whether a part is of one of ``kinds``."""
    return part.safety is not None and part.safety.category in kinds


def shows(parts: Sequence[str], *supplies: Supply) -> tuple[Shown, ...]:
    """The pictures beside one thing to do."""
    held: list[Shown] = [ShownPart(kind="part", part=one) for one in dict.fromkeys(parts)]
    held += [ShownSupply(kind="supply", supply=one) for one in supplies]
    return tuple(held[-4:])


class Steps:
    """The steps of one list, each with an id of its own."""

    def __init__(self, prefix: str) -> None:
        """No step yet; ``prefix`` begins the id of each."""
        self.prefix = prefix
        self.held: list[DoStep] = []

    def add(
        self, title: str, text: str, *, right: str | None = None, warning: str | None = None,
        shows: tuple[Shown, ...] = (), file: str | None = None, stops: bool = False,
        items: tuple[str, ...] = (),
    ) -> None:  # fmt: skip
        """One more thing to do."""
        name = f"{self.prefix}_step_{len(self.held) + 1}"
        self.held.append(
            DoStep(
                source=BY_CODE, id=name, title=title[:200], text=text[:1200], items=items,
                right_when=right, warning=warning, shows=shows, file=file, stops=stops,
            )
        )  # fmt: skip


# -- the wiring ----------------------------------------------------------------------------------


def _may_give(guide: Guide, step: WiringStep) -> bool:
    """Whether a picture has a thing that may be a source, though nobody judged it one."""
    return bool({step.left, step.right} & set(unknown_sources(guide)))


def _live(guide: Guide, step: WiringStep) -> bool:
    parts = {one.id: one for one in guide.parts}
    sides = [parts[one] for one in (step.left_part, step.right_part) if one is not None]
    # A step may already say it of an end that the parts list does not hold. One that waits for the
    # holder of a fuse, or for the right plug, gives no power.
    known = (FUSE_YET, MAY_GIVE, NO_HOLDER_YET, PLUG_YET)
    waits = step.stops and not (step.text or "").startswith(known)
    return waits or any(gives_power(one) for one in sides)


def _holds_nothing(guide: Guide, step: WiringStep) -> bool:
    """Whether a picture has the end of a loose fuse for which the design lists no holder."""
    return bool(bare_fuses(guide.parts) & {step.left_part, step.right_part})


def _fuse_waits(guide: Guide, step: WiringStep) -> bool:
    """Whether a picture joins a fuse of which an open point asks whether it may be used."""
    return bool(waiting_fuses(guide) & {step.left_part, step.right_part})


def _wrong_plug(guide: Guide, step: WiringStep) -> bool:
    """Whether a picture has the robot's battery plug, and that may be the wrong one."""
    return plug_waits(guide) and step in plug_steps(guide)


def power_is_told(guide: Guide) -> bool:
    """Whether the guide will say when the power is connected: nothing before may promise more."""
    return bool(guide.assembly and guide.wiring) and not (
        unknown(guide) or questions(guide) or dangerous(guide)
    )


def _end(step: WiringStep, name: str) -> str:
    """The far end of a wire: a pin, or a joint that several wires share."""
    if step.right.lower() == SHARED:
        return f"the shared joint {quoted(name)}"
    return pin_said(name)


#: Where a tip goes on a line that has no place of a part which is shown to give no power.
PERSON_SAYS_WHERE = "the place that the person who knows electronics shows you"


def _net_at(name: str, at: str | None, *, short: bool = False) -> str:
    """A net where a tip of the meter finds it; ``short`` where the heading names the line."""
    if short and at is not None:
        return at
    where = PERSON_SAYS_WHERE if at is None else at
    return f"{where}, on the line {quoted(name)}"


def _wires(step: WiringStep) -> str:
    said: list[str] = []
    for (start, end, colour), n in Counter(
        (one.start, one.end, one.colour) for one in step.wires[:MOST_WIRES]
    ).items():
        pin, wire = pin_said(start), colour.replace("_", " ")
        # A board may have several pins of one name, each with a wire of its own.
        pin = pin if n == 1 else f"{'both' if n == 2 else f'all {n}'} pins {pin}"  # noqa: PLR2004
        by = f"{'an' if wire[0] in 'aeiou' else 'a'} {wire}{'' if n == 1 else ' each'}"
        # The part's own wire needs no other: it is long enough, or gets one of its own colour.
        said.append(f"{pin} to {_end(step, end)}" + ("" if pin == f"the {wire}" else f" with {by}"))
    return "; ".join(said)


TO_ITS_HOLDER = (
    f"The wires go to its holder. {NO_SOLDER} It works either way round: take either end as end 1."
)
NO_HOLDER_YET = (
    "Do not make this joint yet. The loose fuse goes into a holder, and the design lists none to "
    f"get. {ASK} which holder it goes into, {FIRST}."
)


FUSE_YET = (
    "Do not make this joint yet. An open point of this guide asks about the fuse. "
    f"{ASK} whether this fuse may be used and where it goes, {FIRST}."
)


def _after(reason: str) -> str:
    """A reason to wait, said behind another one."""
    return reason.removeprefix("Do not make this joint yet. ")


def has_to_wait(guide: Guide, step: WiringStep) -> str | None:
    """Why a picture of the wiring is of no joint to make yet; none where it is one."""
    live = {one.id for one in guide.parts if gives_power(one)}
    if live & {step.left_part, step.right_part}:
        return "joins a source of power"
    if _may_give(guide, step):
        return "joins what may be a source of power"
    if _wrong_plug(guide, step):
        return "joins something on the battery's side"
    if _holds_nothing(guide, step):
        return "joins a loose fuse that has no holder"
    if _fuse_waits(guide, step):
        return "joins a fuse that an open point asks about"
    return None


def _twice(guide: Guide, step: WiringStep) -> str:
    """Said where a part and the plug that is there for it are each joined to the same lines.

    A wiring list has both, one picture each. Who makes the joints of both joins them twice.
    """
    here = {one.end for one in step.wires}
    for n, one in enumerate(guide.wiring, start=1):
        if one is step or one.right.casefold() != SHARED or step.right.casefold() != SHARED:
            continue
        if {wire.end for wire in one.wires} != here:
            continue
        plug, part = (one.left.casefold(), step.left.casefold())
        if plug.startswith(f"plug for the {part.partition(' (')[0]} ("):
            return (
                f"Picture {n} shows the plug that is there for this part, on the same lines. Make "
                "these joints once, not twice: leave this picture out if the wires of the part end "
                "in that plug. "
            )
        if part.startswith(f"plug for the {plug.partition(' (')[0]} ("):
            return (
                f"This is the plug for the part of picture {n}, on the same lines. Make these "
                "joints once, not twice. "
            )
    return ""


def wiring_words(guide: Guide, step: WiringStep) -> str:
    """What stands beside one picture of the wiring."""
    drawn = {one.id: one.drawn.name for one in guide.parts if one.drawn is not None}
    ends = {drawn.get(one) for one in (step.left_part, step.right_part) if one is not None}
    live, told = _live(guide, step), power_is_told(guide)
    parts = {one.id: one for one in guide.parts}
    sides = [parts[one] for one in (step.left_part, step.right_part) if one is not None]
    first = f" {PERSON_AT_JOINT}" if needs_person(guide) else ""
    not_yet, never_yet = f"{NOT_YET}{first}", f"{NEVER_YET}{first}"
    if any(is_battery(one) and not is_cell(one) for one in sides):
        # The wires of this picture are the battery's own, so nothing is said of joining them.
        keep = KEEP_UNSURE_PLUG if plug_waits(guide) else KEEP_PLUG
        return f"{not_yet if told else never_yet} {keep}"
    fuse = ""
    if "cartridge_fuse" in ends:
        fuse = f" {TO_ITS_HOLDER}"
    said = _twice(guide, step)
    if guide.wording == OLD_WORDING:
        # The heading of the card and the two ends of its picture name both of them already.
        said += f"On the left is {side(step.left)}, on the right {side(step.right)}. "
    if live and not told:
        return f"{never_yet} {said}"[:1200].rstrip()
    if _wrong_plug(guide, step) and not live:
        also = f" {_after(NO_HOLDER_YET)}" if _holds_nothing(guide, step) else ""
        also += first if _may_give(guide, step) else ""
        return (f"{PLUG_YET}{also} {said}Once that is settled, join {_wires(step)}.{fuse}")[:1200]
    if _may_give(guide, step) and not live:
        also = f" {_after(NO_HOLDER_YET)}" if _holds_nothing(guide, step) else ""
        also += f" {_after(FUSE_YET)}" if _fuse_waits(guide, step) else ""
        return (f"{MAY_GIVE}{first}{also} {said}What goes together then: {_wires(step)}.{fuse}")[
            :1200
        ]
    if _holds_nothing(guide, step) and not live:
        return f"{NO_HOLDER_YET} {said}Once you have a holder, join {_wires(step)}.{fuse}"[:1200]
    if _fuse_waits(guide, step) and not live:
        return f"{FUSE_YET} {said}Once that is settled, join {_wires(step)}.{fuse}"[:1200]
    if live:
        return f"{not_yet} {said}What goes together then: {_wires(step)}.{fuse}"[:1200]
    if len(step.wires) > MOST_WIRES:
        return (
            f"{said}Join each pin on the left to the one beside it on the right, with a wire in "
            "the colour between them, one at a time."
        )[:1200]
    return f"{said}Join {_wires(step)}.{fuse}"[:1200]


def _plug_minus(guide: Guide, returns: str) -> tuple[str, str | None] | None:
    """The contact of the robot's own battery plug that leads to ``returns``, and its part."""
    for step in guide.wiring:
        if of_the_plug(guide, step):
            for one in step.wires:
                if one.end == returns:
                    return one.start, step.left_part
    return None


def _at_the_plug(guide: Guide, at: str | None) -> bool:
    """Whether a place to measure is a contact of the robot's own battery plug."""
    plug = guide.battery_plug
    return plug is not None and plug.name is not None and side(plug.name) in (at or "")


#: What is right at a check for a short, and what is not: in full, and after that in short.
SILENT = (
    "The multimeter is silent. A short sound that stops by itself is a capacitor filling up, and "
    "is right too."
)
SILENT_AGAIN = "The multimeter is silent, or makes one short sound that stops by itself."
SOUNDS = "If it goes on sounding, stop. Something is joined that must not be: find it first."
SOUNDS_AGAIN = "If it goes on sounding, stop, and find the fault first."
#: Said at a check that needs a place which has to be covered afterwards.
LEAVE_BARE = " Leave this place bare until this check is done."


#: A place that is the joint of a wire which a part has of its own.
_OWN_WIRE = re.compile(r"the [a-z]+ wire of ")


def _bare_places(guide: Guide) -> tuple[str, ...]:
    """The places of the checks that lie at a joint to be covered: those of parts in the wires.

    The contacts of a plug are none: they are open, and lie inside it.
    """
    hung = on_wires(guide)
    drawn = {one.id: one.drawn.name for one in guide.parts if one.drawn is not None}
    names = {
        side(one.left)
        for one in guide.wiring
        if one.left_part in hung
        and drawn.get(one.left_part or "") not in HALVES
        and not of_the_plug(guide, one)
    } | {
        side(one.right)
        for one in guide.wiring
        if one.right_part in hung and drawn.get(one.right_part or "") not in HALVES
    }
    places = [at for net in guide.power_nets for at in (net.at, net.returns_at) if at is not None]
    return tuple(
        dict.fromkeys(
            at
            for at in places
            if _OWN_WIRE.match(at) or any(at.endswith(f" of {name}") for name in names)
        )
    )


def _pictures(numbers: Sequence[int]) -> str:
    return f"picture{'' if len(numbers) == 1 else 's'} {several([str(n) for n in numbers])}"


def _waiting(guide: Guide) -> dict[int, WiringStep]:
    """The pictures whose joints are not made yet when the checks are done, by their numbers."""
    return {
        n: one for n, one in enumerate(guide.wiring, start=1) if has_to_wait(guide, one) is not None
    }


def _until_joined(guide: Guide, net: PowerNet) -> str:
    """What stands before a check that has a tip at a joint which is not made yet."""
    needs = [
        n
        for n, one in _waiting(guide).items()
        if not any(gives_power(p) for p in guide.parts if p.id in (one.left_part, one.right_part))
        and {net.at, net.returns_at}
        & {
            *(f"{pin_said(wire.start)} of {side(one.left)}" for wire in one.wires),
            *(f"{pin_said(wire.end)} of {side(one.right)}" for wire in one.wires),
        }
    ]
    return f"Do this check once the joints of {_pictures(needs)} are made. " if needs else ""


def checks(guide: Guide) -> DoList | None:
    """What to look at and to measure before any power, in order; the battery stays unplugged."""
    if not guide.wiring or dangerous(guide):
        return None
    steps, waits, waiting = Steps("wiring_check"), plug_waits(guide), _waiting(guide)
    steps.add(
        "Compare each joint with its picture",
        "Go through the pictures again from the top. Follow each wire with your finger from one "
        "end to the other."
        + (
            f" Leave out {_pictures(list(waiting))}: what they join has to wait, and is not joined "
            "yet."
            if waiting
            else ""
        ),
        right=("Each wire that you have joined goes" if waiting else "Each wire goes")
        + " where its picture has it, and no bare metal touches another wire.",
    )
    if guide.joints != "plugged":
        steps.add(
            "Look at each soldered joint",
            "Where you have soldered, look at the joint from all sides, and pull the wire lightly.",
            right="The solder has flowed round the wire and onto what it is joined to, it reaches "
            "no neighbour, and the wire does not move.",
            warning=SOLDER_FIRST,
        )
    fuses = [one for one in guide.parts if one.safety is not None and one.safety.category == "fuse"]
    for part in guide.parts:
        if part.safety is None:
            continue
        name = the([(part, 1)])
        if part.safety.category == "fuse" and pictured(part, "fuse_holder") and len(fuses) > 1:
            # The fuse in it is looked at by its own name.
            continue
        if part.safety.category == "polarised_capacitor" and part.safety.polarity is not None:
            legs = part.safety.polarity
            steps.add(
                f"Look at the legs of {name}",
                f"The plus leg goes to {quoted(legs.plus)}, and the minus leg to "
                f"{quoted(legs.minus)}. The marks "
                "on the part itself tell which leg is which: read what its maker says of them.",
                shows=shows([part.id]),
            )
        if part.safety.category == "fuse" and part.safety.rating is not None:
            rating = part.safety.rating
            bare, asked = part.id in bare_fuses(guide.parts), part.id in waiting_fuses(guide)
            steps.add(
                f"Look at {name}",
                f"The design states {rating.value:g} {rating.unit}. Read the figure on the fuse "
                + (
                    "itself. It goes into a holder that the design does not list. Do this check, "
                    "and those below it, once you have that holder, its joints are made and the "
                    "fuse is in it."
                    if bare
                    else "itself. It is not fitted yet: an open point of this guide asks about it. "
                    "Do this check, and those below it, once that is settled and the fuse is in."
                    if asked
                    else "itself, and see that the fuse is in its place."
                ),
                right=f"The fuse is in{' its holder' if bare else ''}, and says {rating.value:g} "
                f"{rating.unit}.",
                shows=shows([part.id]),
            )
    # Before every check with the meter: what is covered or moved after them may touch something.
    hung = on_wires(guide) & {one.part for one in guide.unplaced}
    # A holder that no list counts is the one that the fuse sits in.
    small = [(one, one.count.value if one.count else 1) for one in guide.parts if one.id in hung]
    if small or guide.joints != "plugged":
        held = (
            f" The design records no place for {the(small)}: the wires hold them. Fix them so that "
            "they cannot reach a wheel, a moving part or bare metal."
            if small
            else ""
        )
        steps.add(
            "Cover the bare joints" + (", and hold the small parts in place" if small else ""),
            "Do this before the checks with the multimeter: a joint that is covered or moved after "
            "them may touch another one, and nothing would find it. Wrap insulating tape round "
            "every bare joint. A heat-shrink tube does it as well, where you put it on the wire "
            f"before you soldered: afterwards it cannot go on.{held}",
            right="No bare metal shows but the pins and the contacts that the checks below need"
            + (", and no small part moves when you turn the robot about." if small else "."),
            shows=shows([one.id for one, _ in small]),
        )
    at_battery = plug_check(guide)
    measured = bool(guide.power_nets) or at_battery is not None
    if measured:
        steps.add(
            "Set the multimeter to its sound",
            "Nothing has power yet. Put the black lead in the socket COM and the red one in the "
            "socket marked V. Set the multimeter to the sound it makes when its two tips touch.",
            right="It sounds when you touch the two tips together, and is silent when you take "
            "them apart.",
            shows=shows([], "multimeter_beep"),
        )
        steps.add(
            "See that nothing gives power",
            "See that every battery and every cell is out of the robot, that its plug is in "
            "nothing, and that no cable leads to a computer or a charger. It stays so for each of "
            "the checks below.",
            right="Nothing that gives power is joined to the robot.",
        )
    uncovered = _bare_places(guide)
    for n, net in enumerate(guide.power_nets):
        # Said in full at the first of them, and at each other all that it asks of the reader.
        short = n > 0 and guide.wording != OLD_WORDING
        # What lies at a plug that nobody has settled is measured once somebody has.
        steps.add(
            f"Listen for a short between {quoted(net.name)} and {quoted(net.returns)}",
            (ONCE_SETTLED if waits and _at_the_plug(guide, net.at) else _until_joined(guide, net))
            + "Hold one tip on "
            f"{_net_at(net.name, net.at, short=short)}, and the other on "
            f"{_net_at(net.returns, net.returns_at, short=short)}."
            + (LEAVE_BARE if {net.at, net.returns_at} & set(uncovered) else ""),
            right=SILENT_AGAIN if short else SILENT,
            warning=SOUNDS_AGAIN if short else SOUNDS,
            shows=shows([], "multimeter_beep"),
        )
    for net in sorted(guide.power_nets, key=lambda one: _at_the_plug(guide, one.returns_at)):
        # Against another contact of the same line: against itself it would always sound. Where no
        # other place is known to give no power, the person shows one.
        there = None if _at_the_plug(guide, net.returns_at) else net.returns_at
        if (found := _plug_minus(guide, net.returns)) is not None:
            contact, at = found
            marked = contact.startswith("contact marked")
            steps.add(
                f"Hear that minus of the plug reaches {quoted(net.returns)}",
                (ONCE_SETTLED if waits else "")
                + (
                    "Look into the robot's own XT60 plug: its two contacts are marked + and "
                    "\u2212. Hold one tip on the contact marked \u2212"
                    if marked
                    else "Look into the robot's own battery plug, and find the contact that meets "
                    "the minus of the battery. Hold one tip on it"
                )
                + f", and the other on {_net_at(net.returns, there)}.",
                right="The multimeter sounds, and goes on sounding.",
                warning=f"If it is silent, touch the {'contact marked +' if marked else 'other'}"
                f"{'' if marked else ' contact'}. If it sounds there, the wires of the plug are "
                "swapped, and the battery would go in the wrong way round. Put that right before "
                "you go on.",
                shows=shows([] if at is None else [at], "multimeter_beep"),
            )
            break

    def add_at_battery(at_battery: PlugCheck) -> None:
        plugged = [one.left_part for one in guide.wiring if of_the_plug(guide, one)]
        steps.add(
            at_battery.title,
            at_battery.text,
            right=at_battery.right,
            warning=at_battery.warning,
            shows=shows([one for one in plugged if one is not None][:1], "multimeter_beep"),
            stops=at_battery.stops,
        )

    if at_battery is not None and not at_battery.stops:
        add_at_battery(at_battery)
    if uncovered:
        steps.add(
            "Cover the last bare places, and listen again",
            f"Now cover what you left bare for the checks: {several(uncovered)}. Then do each "
            "check for a short once more, from the first to the last. Where a place is covered "
            "now, use another bare end of the same line. A line that has none left is for the "
            "person who looks at the electronics next: say so.",
            right="Each check is right this time too, and no bare metal shows.",
            shows=shows([], "multimeter_beep"),
        )
    if at_battery is not None and at_battery.stops:
        # A question is the last thing before the stops: whoever has to ask does nothing after it.
        add_at_battery(at_battery)
    battery = any(map(is_battery, guide.parts))
    source = battery or any(map(gives_power, guide.parts))
    if power_is_told(guide):
        text = (
            f"{LAST} The section Test says when it goes in, and how it is connected."
            if battery
            else f"{LAST_POWER} The section Test says when and how."
            if source
            else NO_SOURCE_KNOWN
        )
    else:
        text = NEVER_CONNECTED.format(what="the battery" if battery else "any power")
    maybe = [n for n, one in enumerate(guide.wiring, start=1) if _may_give(guide, one)]
    if maybe:
        text = (
            f"{text} The joints of {_pictures(maybe)} wait for the person who knows electronics as "
            "well: make them only when that person says so, with every battery out, and then do "
            "all of these checks again."
        )
    steps.add(OFF_TITLE, text, stops=True)
    _look(steps, guide)
    return DoList(id="wiring_checks", title="Before any power", steps=tuple(steps.held))


#: The supplies that hold no power, whatever they are called.
_USED_UP: frozenset[Supply] = frozenset(
    {"contact_glue", "filament", "metal_sheet", "sensor_cable", "solder", "strap", "tape"}
)
NO_CELL_HOLDER = "Holder of the cells, which the design does not name"
NO_FUSE_HOLDER = "Holder of the fuse, which the design does not name"


def _sides(guide: Guide) -> dict[str, str | None]:
    """Each thing of the wiring by its name, with the part it is."""
    return {
        name: part
        for one in guide.wiring
        for name, part in ((one.left, one.left_part), (one.right, one.right_part))
        if name.casefold() != SHARED
    }


def to_look_at(guide: Guide) -> tuple[str, ...]:
    """What a person looks at before the first joint, by the guide's names.

    All of the wiring, and whatever else is to get and no record shows to give no power: with what
    is known of it by its words alone, it may be a battery. A name that has its part number is taken
    before one that has none.
    """
    sides = _sides(guide)
    names = list(sides)
    line = {given.part: one for one in guide.shopping for given in one.gives}
    for part in guide.parts:
        if part.id in sides.values() or part.role not in ("bought", "fastener"):
            continue
        item = line.get(part.id)
        unrecorded = item is not None and item.why == NO_RECORD
        if part.id in guide.unwired or unrecorded or not gives_none(part):
            names.append(part.name if item is None else item.name)
    names += [
        one.name
        for one in guide.shopping
        if not one.gives
        and not one.lab
        and not isinstance(one.source, WrittenByCode)
        and (
            one.safety is None
            or one.safety.category != "none"
            or not set(one.supplies) <= _USED_UP
            or is_own_word(one.name)
        )
    ]
    if lacks_cell_holder(guide):
        names.append(NO_CELL_HOLDER)
    if bare_fuses(guide.parts):
        names.append(NO_FUSE_HOLDER)
    return tuple(dict.fromkeys(names))


def still_open(guide: Guide) -> tuple[str, ...]:
    """What of it this guide knows no part to get for: it is open, or comes with another part."""
    return tuple(
        name
        for name in to_look_at(guide)
        if name in (NO_CELL_HOLDER, NO_FUSE_HOLDER)
        or name.startswith(OPEN_PLUG)
        or _sides(guide).get(name, "") is None
    )


def look_at_parts(guide: Guide) -> DoList | None:
    """What stands before the first joint: every part laid out, and the person who looks at it."""
    if dangerous(guide) or not needs_person(guide) or not (guide.wiring or guide.unwired):
        return None
    called = {one.name: one for one in guide.called}
    names = [told_as(one, called.get(one)) for one in to_look_at(guide)]
    steps = Steps(EARLY_LIST)
    for title, text, items, right, stops in early_steps(names, still_open(guide), guide.wording):
        steps.add(title, text, items=items, right=right, stops=stops)
    return DoList(id=EARLY_LIST, title=EARLY_HEAD, steps=tuple(steps.held))


def solder_first(guide: Guide) -> str:
    """What stands before the first joint of the wiring."""
    return SOLDER_FIRST if guide.joints == "plugged" else f"{SOLDER_FIRST} {TUBE_FIRST}"


def with_wiring(guide: Guide) -> Guide:
    """``guide`` with the words of its wiring, all of them from its own table."""
    if dangerous(guide):
        return guide
    return guide.model_copy(
        update={
            "wiring": tuple(
                one.model_copy(
                    update={
                        "text": wiring_words(guide, one),
                        "stops": _live(guide, one)
                        or _may_give(guide, one)
                        or _holds_nothing(guide, one)
                        or _fuse_waits(guide, one)
                        or _wrong_plug(guide, one),
                    }
                )
                for one in guide.wiring
            ),
            "wiring_first": look_at_parts(guide),
            "wiring_checks": checks(guide),
            "wiring_warning": solder_first(guide) if has_joints(guide) else guide.wiring_warning,
        }
    )


# -- the program and the first power -------------------------------------------------------------


def program(guide: Guide, file: str | None, *, own_way: bool) -> tuple[DoList, ...]:
    """How the program gets onto the board; ``own_way`` where its settings name another way.

    The cable gives the board power, so the lines that join it are a list of their own, behind the
    stop for the person who looks first.
    """
    if dangerous(guide):
        return ()
    person = needs_person(guide)
    title = "Put the program on the board"
    steps = Steps("program_1")
    steps.add(
        "Save the program",
        "Save this file on your computer and unpack it into a folder of its own.",
        file=file,
        shows=shows([], "laptop"),
    )
    steps.add(
        "Open it",
        "Install the editor Visual Studio Code, and in it the extension PlatformIO. Then open the "
        "folder you unpacked.",
        right="The editor shows a small row of PlatformIO buttons at the bottom.",
    )
    way = "The settings of this program name their own way to reach the board."
    if unknown(guide) or questions(guide):
        # The cable gives the board power too, whichever way the program is sent.
        lacks = (
            [f"The design does not say {'; nor '.join(unknown(guide))}."] if unknown(guide) else []
        )
        steps.add(
            "Stop here: do not connect the board",
            f"The computer's cable gives the board power. {TWO_PEOPLE} "
            f"{' '.join((*lacks, *questions(guide), *([way] if own_way else [])))}",
            stops=True,
        )
        _look(steps, guide)
    elif own_way:
        steps.add(
            "Ask how it is sent",
            f"{way} Ask someone who knows the design before you connect the board to anything.",
            stops=True,
        )
        _look(steps, guide)
    else:
        _look(steps, guide)
        if person:
            before = DoList(id="program_1", title=title, steps=tuple(steps.held))
            steps = Steps("program_2")
        steps.add(
            "Send it to the board",
            "Leave the battery out, and see that every check of the wiring is right. Connect "
            "the board to the computer with its USB cable. Press the button with the arrow to the "
            "right, which is called Upload.",
            right="The text at the bottom ends with the word SUCCESS.",
            shows=shows([], "micro_usb_cable"),
        )
        steps.add("Take the cable out again", "Disconnect the USB cable before you go on.")
        if person:
            after = DoList(id="program_2", title=SEND, steps=tuple(steps.held))
            return before, after_yes(guide, after)
    return (DoList(id="program_1", title=title, steps=tuple(steps.held)),)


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
    if any(gives_power(one) for one in guide.parts) and not guide.power_nets:
        found.append("which lines of the wiring carry the power")
    return tuple(found)


def pictured(part: Part, name: str) -> bool:
    """Whether a part has the picture ``name``."""
    return part.drawn is not None and part.drawn.name == name


def _at_a_battery(guide: Guide, net: PowerNet) -> bool:
    """Whether a line lies between the battery and its fuse, or a place of it is at the battery.

    No tip of the meter goes there while the battery is connected: one slip shorts it, and nothing
    cuts that off.
    """
    if net.name in battery_lines(guide):
        return True
    # A fuse has the battery's own line at its other end, a slip away.
    held = {one.id for one in guide.parts if is_battery(one) or is_of(one, frozenset({"fuse"}))}
    places: set[str] = set()
    for one in guide.wiring:
        if held & {one.left_part, one.right_part}:
            for wire in one.wires:
                places.add(f"{pin_said(wire.start)} of {side(one.left)}")
                places.add(f"{pin_said(wire.end)} of {side(one.right)}")
    return any(
        at is None or at in places or _at_the_plug(guide, at) for at in (net.at, net.returns_at)
    )


def _measured_live(guide: Guide) -> tuple[PowerNet, ...]:
    """The lines whose voltage a builder may measure with the power on, in the robot itself."""
    return tuple(
        one for one in guide.power_nets if one.volts is not None and not _at_a_battery(guide, one)
    )


def _look(steps: Steps, guide: Guide) -> None:
    """The stop for the person who looks first, as a step of its own: nothing cuts it short."""
    if needs_person(guide):
        steps.add(PERSON_TITLE, PERSON, stops=True)


def look_first(guide: Guide) -> DoList | None:
    """The page before the first power that is nothing but the stop; none where none is needed."""
    if dangerous(guide) or not needs_person(guide):
        return None
    steps = Steps(PERSON_LIST)
    _look(steps, guide)
    return DoList(id=PERSON_LIST, title="Before the first power", steps=tuple(steps.held))


def after_yes(guide: Guide, held: DoList) -> DoList:
    """``held`` headed as what comes after that person has said yes, where the guide needs one."""
    if not needs_person(guide) or held.title.startswith(AFTER_YES):
        return held
    intro = f"{AFTER_YES_INTRO} {held.intro or ''}".strip()
    return held.model_copy(update={"title": f"{AFTER_YES}{held.title}", "intro": intro})


def tests(guide: Guide) -> DoList | None:
    """The first tests, from the safest on; the power is connected once all before it is right."""
    if dangerous(guide) or not (guide.assembly or guide.wiring or guide.program):
        return None
    steps = Steps("test_1")
    live = [one for one in guide.parts if gives_power(one)]
    moves = bool(guide.assembly) and any(is_of(one, frozenset({"motor"})) for one in guide.parts)
    if moves:
        steps.add(
            "Look at what will move",
            "Nothing has power yet. Look at each part that will move, and follow with your eyes "
            "the way it will take. Do not turn it by hand where a motor holds it: that can break "
            "the gears in the motor.",
            right="Nothing stands in its way: no wire, no screw and no other part.",
        )
    lacks = [f"The design does not say {'; nor '.join(unknown(guide))}."] if unknown(guide) else []
    lacks += questions(guide)
    if lacks:
        steps.add(
            "Stop here: do not connect the power",
            f"{TWO_PEOPLE} {' '.join(lacks)}",
            shows=shows([one.id for one in live][:3]),
            stops=True,
        )
        _look(steps, guide)
    elif live and guide.wiring:
        battery = [one for one in live if is_battery(one)]
        at = [n + 1 for n, one in enumerate(guide.wiring) if _live(guide, one)]
        joints = "; ".join(_wires(one) for one in guide.wiring if _live(guide, one))
        where = f"picture{'' if len(at) == 1 else 's'} {several([str(n) for n in at])}"
        shown = shows([one.id for one in live][:3])
        plug = joined(guide) == "fit"
        # Cells that no list puts in give the power as they go into their holder, last of all.
        cells = joined(guide) == "cells" and not batteries_in(guide)
        switch = [one for one in guide.parts if pictured(one, "slide_switch_board")]
        measured = _measured_live(guide)
        if measured:
            steps.add(
                "Set the multimeter to voltage",
                "Put the black lead in the socket COM and the red one in the socket marked V, "
                "never in one marked A. Set the multimeter to direct voltage.",
                right="It shows zero, or nearly zero, while its tips touch nothing.",
                shows=shows([], "multimeter_volts"),
            )
        if battery:
            if plug:
                meets = (
                    "Hold the plug of the battery in front of the robot's own, the way it would go "
                    "in, and do not push it in yet. The contact of the battery's red wire must "
                    "face the contact of the robot's plug marked +, and the one of its black wire "
                    "the contact marked \u2212. One plug has two holes and the other two pins: if "
                    "they are alike, they do not fit, and you stop here."
                )
            elif cells:
                meets = (
                    "Hold each cell beside its place in the holder, and do not put it in yet. Its "
                    "plus end is the one with the small knob, and goes to the mark + of the holder."
                )
            else:
                meets = (
                    "Read the marks + and \u2212 on the battery or on its holder, and join nothing "
                    f"yet. By {where} of the wiring: {joints}."
                )
            steps.add(
                "See that plus meets plus",
                f"{meets} Use your eyes alone: no tip of the multimeter goes to a battery here.",
                right="Plus meets the plus side, and minus the minus side.",
                warning="A battery the wrong way round can destroy the electronics at once. If you "
                "are not sure, ask someone who works with electronics to look.",
                shows=shown,
            )
        if switch:
            steps.add(
                "Set the power switch to off",
                f"Slide {the((one, 1) for one in switch)} to off, so that nothing runs when the "
                "power is connected.",
                shows=shows([one.id for one in switch][:2]),
            )
        maybe = [n for n, one in enumerate(guide.wiring, start=1) if _may_give(guide, one)]
        if maybe:
            steps.add(
                "See that nothing is left to join but the power",
                f"The joints of {_pictures(maybe)} had to wait for the person who looked. See that "
                "each of them is made as that person said, and that every check of the wiring was "
                "done again after it. If not, go back to the section Wire first.",
                right="No joint is missing but those of the power itself.",
            )
        steps.add(
            "Hold the robot up",
            "Have someone hold the robot, or stand it on a box, so that its wheels and moving "
            "parts are off the ground and touch nothing."
            + (f" {MOTORS_UNCHECKED}" if motors_unchecked(guide) else ""),
            right="It cannot fall, and what turns touches nothing.",
        )
        steps.add(
            "Connect the battery, last of all" if battery else "Connect the power, last of all",
            f"{LAST if battery else LAST_POWER} "
            + (
                f"Then push the plug of the battery into the robot's own, which makes the joints "
                f"of {where} of the wiring. It goes in one way round only: do not force it."
                if plug
                else f"See that every cell is out of its holder, and make the joints of {where} of "
                f"the wiring: {joints}. Then put the cells into their holder, each with its plus "
                "end at the mark +. That gives the robot its power."
                if cells
                else f"Then make the joints of {where} of the wiring: {joints}."
                + (
                    " Do not solder them, for the battery is in the robot: use a plug or a clamp."
                    if battery and guide.joints != "plugged"
                    else ""
                )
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
                warning="If anything gets hot, smells or smokes, switch it off and disconnect the "
                "power at once.",
                shows=shows([one.id for one in switch][:2]),
            )
        for one in measured:
            if one.volts is None:
                continue
            steps.add(
                f"Measure the supply “{one.name}”",
                "Set the multimeter to direct voltage. Hold its red tip on "
                f"{_net_at(one.name, one.at)}, and its black tip on "
                f"{_net_at(one.returns, one.returns_at)}. Let the tips touch nothing else. If "
                "a joint there is covered, leave the cover on, and use another bare "
                "end of the same line, such as a pin of a board.",
                right=f"The multimeter shows about {one.volts.value:g} V, with no minus sign.",
                warning="If it shows anything else, disconnect the power and go through the "
                "wiring again.",
                shows=shows([], "multimeter_volts"),
            )
        if battery and not measured:
            steps.add(
                "Leave the voltage to that person",
                "The design names no place in the robot, away from the battery, where its voltage "
                "can be measured. So measure nothing yourself. The person who looked at the "
                "electronics measures it, or says where.",
            )
        steps.add(
            "Disconnect it again",
            "Disconnect the power before you change anything, and whenever nobody is watching the "
            "robot."
            + (" Take the battery out before you solder anything again." if battery else ""),
        )
    if not steps.held:
        return None
    title = POWER_UP if live and not lacks else FIRST_TESTS
    intro = _no_moves(guide) if moves else None
    if guide.assembly and motors_unchecked(guide):
        intro = f"{MOTORS_UNCHECKED} {intro or ''}".strip()
    held = DoList(id="test_1", title=title, intro=intro, steps=tuple(steps.held))
    # A list that stops has the stop in it, and nothing after it.
    return held if lacks else after_yes(guide, held)
