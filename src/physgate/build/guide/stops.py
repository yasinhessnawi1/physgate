"""Which steps of a guide stop with a question, and what of the guide waits for the answer.

A robot whose parts are not all fastened, or cut into each other, must not get power: something may
come off, or a wire may be crushed. So where one step of the assembly stops, or the guide has no
assembly at all, no page tells its reader to connect anything. The writer asks this module, and the
checker asks it again of what was written, so a guide that forgot is refused.

A small part that hangs on its own wires is no such question. A resistor needs no place to work: it
needs its joints covered, and to be kept from what moves. That is so only where the wiring says how
each of its ends is joined.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping

from physgate.build.guide.plugs import asked
from physgate.build.guide.schema import (
    RATED,
    AssemblyStep,
    Drawing,
    Found,
    Guide,
    Part,
    SafetyCategory,
)
from physgate.build.guide.source import is_battery

#: The parts that wires alone may hold: what is soldered or clamped into a line.
ON_WIRES: frozenset[Drawing] = frozenset(
    {
        "capacitor",
        "cartridge_fuse",
        "fuse_holder",
        "pigtail_fuse",
        "resistor",
        "xt60_holes",
        "xt60_socket",
    }
)
#: The kinds of danger that a part in the air may have: a joint that is covered makes it safe. A
#: source, a motor or a mains part is held by more than its wires.
_HARMLESS: frozenset[SafetyCategory] = frozenset({"none", "fuse", "polarised_capacitor"})
#: The most a resistor may be made to give off, in watt, for its wires to hold it. Such a one is a
#: bead of a few millimetres; a bigger one is made to get hot, and must be fastened clear of things.
SMALL_POWER = 0.5
#: What a loose fuse goes into.
HOLDERS: frozenset[Drawing] = frozenset({"fuse_holder", "fuse_clip"})
#: The ends such a part has.
_ENDS = 2
#: The name of one that has no picture.
_FUSE_HOLDER = re.compile(r"\bfuse[ -]?(?:block|clip|holder|socket)s?\b", re.IGNORECASE)
#: What a check of the parts found after the run that no person may build past without an answer.
#: That the robot fell in a simulation stops no step, and all power: :func:`questions` says so.
FOUND_STOPS: frozenset[Found] = frozenset({"clash", "held_by_nothing"})
#: The words of a question that has to be answered first.
ASK = "Ask someone who knows the design"
FIRST = "before you go on"
#: What the text of something found has to have, by what it is: each tells a reader to stop or ask.
FOUND_SAYS: Mapping[Found, tuple[str, ...]] = {
    "clash": (f"Stop here. {ASK}", "Do not force them."),
    "fell": (f"Keep the battery out. {ASK}",),
    "held_by_nothing": (f"Stop here. {ASK}",),
    "may_fall": (f"Keep the battery out. {ASK}",),
    "misfit": ("do not force them.",),
    "not_placed": ("ask someone who knows the design",),
}
#: What a line that says the one thing has to say as well.
SAID_WITH: tuple[tuple[str, str], ...] = (
    ("say how to connect: ", "Do not guess at those connections."),
    ("with the hex key that fits it until the end touches", "Do not force the key."),
    ("press harder by as much as", "and then stop."),
    ("The teeth reach into each other", "and do not press hard"),
)
#: Said where a guide has no steps, whether they were refused or never written.
NO_ASSEMBLY = (
    "This guide has no assembly steps, so it cannot say when the robot is whole and may get power."
)


#: The list that puts the battery into the robot: after the wiring and its checks, and before the
#: first power-up.
BATTERY_IN = "battery_in"
#: Said of a design whose motors no simulation has turned.
MOTORS_UNCHECKED = (
    "Nobody has checked which way its motors turn. They may turn the other way than its program "
    "expects."
)


#: Where the tests of what moves end.
NO_MOVING = "This guide ends before the robot moves by itself: the design gives no steps for that."
NO_DRIVING = (
    "This guide ends before the robot moves by itself, such as the first balancing or driving: "
    "the design gives no steps for that."
)


def is_strap(part: Part) -> bool:
    """Whether a part is a strap, by its picture or its name."""
    return drawing_of(part) == "strap" or bool(re.search(r"\bstrap\b", part.name, re.IGNORECASE))


def batteries_in(guide: Guide) -> frozenset[str]:
    """The placed batteries of a guide."""
    them = {one.id for one in guide.parts if is_battery(one)}
    return frozenset(one.id for one in guide.instances if one.part in them)


def motors_unchecked(guide: Guide) -> bool:
    """Whether the guide has a motor. No simulation can see which way a real one turns."""
    kinds = {one.safety.category for one in guide.parts if one.safety is not None}
    return "motor" in kinds


def drawing_of(part: Part) -> str:
    """The name of a part's picture; empty where it has none."""
    return "" if part.drawn is None else part.drawn.name


def is_washer(part: Part) -> bool:
    """Whether a part is a washer or a shim: by what it is drawn as, and never by its name."""
    return drawing_of(part) == "washer"


def bare_fuses(parts: Iterable[Part]) -> frozenset[str]:
    """The loose fuses of a design that lists nothing for them to go into.

    Such a fuse has two metal ends and no wire. Nothing may be soldered to it, so without a holder
    nobody can join it.
    """
    held = list(parts)
    fuses = {one.id for one in held if drawing_of(one) == "cartridge_fuse"}
    listed = any(
        drawing_of(one) in HOLDERS or (one.id not in fuses and _FUSE_HOLDER.search(one.name))
        for one in held
    )
    return frozenset() if listed else frozenset(fuses)


def _joined(guide: Guide) -> dict[str, dict[str, set[str]]]:
    """The ends of each part that the wiring joins: by the part, and by which one of it."""
    ends: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for step in guide.wiring:
        if step.left_part is not None:
            ends[step.left_part][step.left] |= {one.start for one in step.wires}
        if step.right_part is not None:
            ends[step.right_part][step.right] |= {one.end for one in step.wires}
    return ends


def on_wires(guide: Guide) -> frozenset[str]:
    """The parts that wires alone may hold here: the wiring says how each end of each is joined."""
    ends = _joined(guide)

    def known(part: Part) -> bool:
        safety = part.safety
        if safety is None or safety.category not in _HARMLESS or part.id in guide.unwired:
            return False
        if part.drawn is not None and part.drawn.name == "resistor":
            power = part.drawn.power
            if power is None or power.value > SMALL_POWER:
                return False
        if safety.category in RATED and safety.rating is None:
            return False
        return safety.category != "polarised_capacitor" or safety.polarity is not None

    def whole(part: Part) -> bool:
        each = ends.get(part.id, {})
        return (
            part.count is not None
            and len(each) == part.count.value
            and all(len(held) >= _ENDS for held in each.values())
        )

    def hangs(part: Part) -> bool:
        # A capacitor of no recorded size has no picture, and is a capacitor all the same.
        kind = None if part.safety is None else part.safety.category
        return drawing_of(part) in ON_WIRES or (
            part.drawn is None and kind == "polarised_capacitor"
        )

    small = [one for one in guide.parts if hangs(one) and known(one)]
    found = {one.id for one in small if whole(one)}
    fuses = [one for one in small if drawing_of(one) == "cartridge_fuse"]
    # A bare fuse that goes into nothing is nothing a reader can join.
    found -= bare_fuses(guide.parts)
    alone = [one for one in small if drawing_of(one) == "fuse_holder" and one.id not in ends]
    # A holder is often in no list with a count: one fuse sits in one holder.
    counts = (None, fuses[0].count) if fuses else ()
    if len(alone) == len(fuses) == 1 and fuses[0].id in found and alone[0].count in counts:
        # The wiring list knows the fuse, and its wires go to the holder it sits in.
        found.add(alone[0].id)
    return frozenset(found)


#: Part of the question for what goes round a screw and cannot be got.
HOW_TIGHT = "and how tight these screws may then be"
#: How a line ends that tightens such a screw.
AS_FAR_AS_SAID = "Then stop, and go on only as far as the person you asked has said."


def is_question(line: str) -> bool:
    """Whether a line sends its reader to someone before the next step, in whatever letters."""
    said = line.casefold()
    return ASK.casefold() in said and FIRST in said


#: What holds a battery is none.
_HOLDS_ONE = re.compile(
    r"\bbattery[ -](?:tray|strap|holder|box|bracket|case|clip|cover|deck|lid|mount|slot)s?\b"
)
_SOURCE = r"\b(?:batter(?:y|ies)|cells?|packs?|accumulators?)\b"
_POWER = rf"(?:{_SOURCE}|\b(?:power|supply|charger|mains|adapter|usb|computer|laptop)\b)"
#: What gives power, by what is done and with what.
_LIVE_WORDS = re.compile(
    rf"\b(?:re)?connect(?:ing|s)?\b.*{_POWER}"
    rf"|{_POWER}.*\b(?:re)?connect\b"
    rf"|\b(?:plug|attach|join|hook|solder|wire|insert|put|push|slide|place|lay|set|clip|fit|load"
    rf"|drop|mount|click|seat|snap|install)\b"
    rf".*{_SOURCE}"
    r"|\b(?:flip|throw|toggle)\b.*\b(?:switch|toggle)\b"
    r"|(?<!the )(?<!that )(?<!its )(?<!a )\bplug\b.*\b(?:in|into|usb|cable|board|computer)\b"
    r"|\busb\b.*\b(?:in|into)\b|\b(?:try|use|take|fit) (?:another|a|the|its) (?:\w+ )?usb\b"
    # A cable that carries data gives the board power too, and so does the one after it.
    r"|\banother (?:\w+ ){0,2}(?:adapter|cable|charger|lead|outlet|port|socket|supply)\b"
    r"|\b(?:use|try|fit|take) (?:a|the) (?:different|new|other|second) (?:\w+ )?(?:cable|charger)\b"
    r"|\bconnect(?:ing|s)?\b.*\b(?:board|controller|electronics|robot)\b"
    r"|\breconnect(?:ing|s)?\b|\bconnect (?:it|them) (?:again|back|up)\b"
    r"|\bgive\b.*\bpower\b"
    r"|\b(?:switch|turn|power)(?: \w+){0,4} (?:on|up)\b(?! (?:the|each|its|a)\b)"
    r"|\b(?:switch|turn|power) (?:on|up)\b"
    r"|\b(?:press|click|choose|push)\b.*\bupload\b"
)
#: What takes it back, before the verb it stands with, and the one that stands behind it.
_NOT_DONE = re.compile(r"\b(?:not|never|nothing|cannot|ask|asked)\b|\bno (?!longer)|n['\u2019]t\b")
_CLAUSES = re.compile(r"[.;:!?\n]+|,? (?:and then|then|but|and)\b|, ")


def tells_of_power(line: str) -> bool:
    """Whether a line tells its reader to give the build power, or to put its battery in.

    Each clause is asked by itself, so that no "do not" in one of them covers the next. A name in
    quotes is the design's own label and no word of the line.
    """
    said = re.sub(r"\u201c[^\u201d]*\u201d", "it", line.casefold())
    for clause in _CLAUSES.split(_HOLDS_ONE.sub("part", said)):
        found = _LIVE_WORDS.search(clause)
        if found is None or _NOT_DONE.search(clause[: found.end()]):
            continue
        return True
    return False


def must_stop(guide: Guide, step: AssemblyStep) -> tuple[str, ...]:
    """Why ``step`` has to stop, by what the guide itself holds; empty where it does not."""
    parts, hung = {one.id: one for one in guide.parts}, on_wires(guide)
    why = [
        f"{one.part} has no recorded place"
        for one in guide.unplaced
        if one.step == step.id and not is_washer(parts[one.part]) and one.part not in hung
    ]
    kind, bare = {one.id: one.part for one in guide.instances}, bare_fuses(guide.parts)
    why += [
        f"the design lists no holder for {name}"
        for name in dict.fromkeys(
            kind[one] for move in step.arrivals for one in move.instances if one in kind
        )
        if name in bare
    ]
    why += [
        one.title for one in guide.found_after if one.step == step.id and one.what in FOUND_STOPS
    ]
    if any(is_question(line) for line in (*step.text, *step.remarks)):
        why.append("it tells its reader to ask before going on")
    return tuple(why)


def questions(guide: Guide) -> tuple[str, ...]:
    """What the assembly leaves to be answered before anything gets power, each as a sentence.

    A guide without its assembly leaves all of it: nobody has said when the robot is whole.
    """
    if not guide.assembly:
        return (NO_ASSEMBLY,)
    # How many a step asks is said as well, so that none of them is lost from it unnoticed.
    asks = [
        (at + 1, sum(map(is_question, one.text)))
        for at, one in enumerate(guide.assembly)
        if one.stops
    ]
    numbers = [f"{at} ({n} questions)" if n > 1 else str(at) for at, n in asks]
    found: list[str] = []
    if len(numbers) == 1:
        what = "with a question" if asks[0][1] < 2 else "to ask"  # noqa: PLR2004
        found.append(f"Step {numbers[0]} of Assemble stops {what}.")
    elif numbers:
        found.append(f"Steps {', '.join(numbers[:-1])} and {numbers[-1]} of Assemble stop to ask.")
    if bare_fuses(guide.parts):
        found.append("A loose fuse needs a holder, and the design lists none to get.")
    found += asked(guide)
    if any(one.what == "fell" for one in guide.found_after):
        found.append("In a simulation the robot fell: the page Overview says more.")
    if any(one.what == "may_fall" for one in guide.found_after):
        found.append(
            "A simulation could not say that the robot stands: the page Overview says more."
        )
    if any(one.step is None and one.what in FOUND_STOPS for one in guide.found_after):
        found.append("A check found a fault in how the parts fit: the page Overview says which.")
    return tuple(found)
