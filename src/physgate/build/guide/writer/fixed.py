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
Nor is it where a step of the assembly stops: a robot that is not whole gets no power.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from physgate.build.guide import plugs
from physgate.build.guide.schema import (
    MOST_LINES,
    RATED,
    Above,
    Angle,
    DoList,
    DoStep,
    Guide,
    Note,
    Part,
    PointArrow,
    Safety,
    SafetyCategory,
    ShoppingItem,
    Shown,
    ShownBuild,
    ShownPart,
    ShownSupply,
    Supply,
    Trouble,
    WiringStep,
    WrittenByCode,
)
from physgate.build.guide.stops import (
    ASK,
    BATTERY_IN,
    FIRST,
    MOTORS_UNCHECKED,
    bare_fuses,
    batteries_in,
    drawing_of,
    is_question,
    is_strap,
    is_washer,
    motors_unchecked,
    on_wires,
    questions,
)
from physgate.build.guide.warnings import (
    SOLDER_FIRST,
    connects,
    dangerous,
    gives_power,
    has_joints,
)
from physgate.build.guide.writer.actions import (
    AS_FAR_AS_SHOWN,
    AS_SHOWN,
    STUCK,
    WITH_ALL,
    Told,
    Verb,
    sticking,
    turning,
)
from physgate.build.guide.writer.joints import Held, asked_of, screws_said
from physgate.build.guide.writer.said import (
    SHARED,
    begun,
    in_sentence,
    is_power,
    pin_said,
    quoted,
    several,
    short_name,
    side,
    the,
)
from physgate.build.guide.writer.tables import Listed

BY_CODE = WrittenByCode(kind="written_after_the_run_by_code")
_BATTERY: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery"})
#: The most wires of one picture that are said in words beside it.
MOST_WIRES = 8
#: No more than this is the voltage of one cell that is not of lithium.
ONE_CELL_V = 1.6
#: The longest text the page takes in one piece.
MOST_TEXT = 1200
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
    "The battery's wires end in a plug, and that plug goes into the robot's own: the "
    "two together make the joints of this picture. Never cut the plug off, and join nothing to "
    "the battery's own wires."
)
#: The same where nobody knows yet that the two plugs go together.
KEEP_UNSURE_PLUG = (
    "The battery's wires end in a plug, which has to go together with the robot's own: the open "
    "points say how to see whether it does. Never cut the plug off, and join nothing to the "
    "battery's own wires."
)
BATTERY_FIRE = (
    "If the battery itself swells, hisses, smokes or gets too hot to touch, do not touch it: get "
    "everyone outside, stay outside, and call the fire service."
)


#: Said once, where something moves: a first run is a thing of its own, and no record has its steps.
def _no_moves(guide: Guide) -> str:
    """Where the tests end: only of what has wheels is it said that it does not drive yet."""
    rolls = any(re.search(r"\bwheels?\b", one.name, re.IGNORECASE) for one in guide.parts)
    drives = ", such as the first balancing or driving" if rolls else ""
    return (
        f"This guide ends before the robot moves by itself{drives}: the design gives no steps "
        "for that."
    )


#: The line of the shopping list that has the keys for every screw.
HEX_KEYS = "Hex keys"
SOLDERING = "Soldering iron and solder"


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
        shows: tuple[Shown, ...] = (), file: str | None = None, stops: bool = False,
    ) -> None:  # fmt: skip
        """One more thing to do."""
        name = f"{self.prefix}_step_{len(self.held) + 1}"
        self.held.append(
            DoStep(
                source=BY_CODE, id=name, title=title[:200], text=text[:1200], right_when=right,
                warning=warning, shows=shows, file=file, stops=stops,
            )
        )  # fmt: skip


# -- in the assembly -----------------------------------------------------------------------------


@dataclass(frozen=True)
class StepWords:
    """Everything one step of the assembly says."""

    title: str
    #: One thing to do in each.
    text: tuple[str, ...]
    #: What to know beside it.
    remarks: tuple[str, ...]
    right_when: str
    tools: tuple[str, ...]
    #: Whether the reader is to ask someone before going on.
    stops: bool
    #: The placed part the title names first, where an action gave the title.
    subject: str | None = None


#: Said once, before the first step.
NO_WASHERS = "The pictures show no washers. "
WASHERS = NO_WASHERS + "The text of a step says where each one goes."
WASHERS_UNSAID = NO_WASHERS + (
    "Where the design's tables say where they lie, the step says it. Otherwise, a washer usually "
    "lies under the head of a screw, or under a nut."
)
#: How the first question of a step begins.
_STOP = "Stop here. "
#: The line that stops a step of which something did not hold, and was left out.
DOUBT = (
    f"{_STOP}{ASK} how the parts of this step go together, {FIRST}: this guide could not check "
    "this step."
)
#: Said where something is begun beside the build.
PUT_ON_LATER = "This part of the robot is built by itself. Step {at} puts it onto the rest."
#: Said in the step that brings the part at the front, where the design says which way that is.
FRONT = "Mark the side with {part} with a piece of tape: it is the front."


#: Said where the design's own list has the other word for a side.
OTHER_SIDE = "The design's own list calls this side the {side} one. Go by the picture."
_NTH = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")


def nth(at: int) -> str:
    """The word for a place in a row, counted from none."""
    return _NTH[at] if at < len(_NTH) else f"{at + 1}th"


def sides_said(front: str) -> str:
    """Which side is left: ``front`` is the part that lies at the front."""
    return (
        "Left and right are as you see the robot from behind, looking the way its front faces. "
        f"Its front is the side where {front} goes."
    )


def _put(placed: str, many: bool) -> str:
    if many and not re.search(r",| and ", placed):
        return f"Put {placed} in their places, as the picture shows."
    if many:
        return f"Put these in their places, as the picture shows: {placed}."
    return f"Put {placed} in its place, as the picture shows."


def _in_place(
    part: Part, coming: Mapping[str, str], about: Collection[str], parts: Mapping[str, Part]
) -> str:
    """That a gear goes where the picture has it: the other one, where one of its name is on."""
    name = in_sentence(part)
    had = any(one in about and in_sentence(parts[kind]) == name for one, kind in coming.items())
    return _put(f"the {'other ' if had else ''}{name}", many=False)


#: Said wherever a wire goes to a fuse that has none of its own: heat spoils it.
NO_SOLDER = "Solder nothing to the fuse itself."


def _ask(what: str, why: str) -> str:
    """The one line that stops a step: what to ask, and why nobody can go on without."""
    return f"{_STOP}{ASK} {what}, {FIRST}: {why}."


def questions_first(text: Iterable[str]) -> list[str]:
    """The lines of a step with what it asks before its first line of work.

    What is glued, pushed on or tightened cannot be undone for a part that is asked for later. The
    first of the questions stops the reader, and each after it only asks.
    """
    asks: list[str] = []
    work: list[str] = []
    for one in text:
        (asks if is_question(one) else work).append(one)
    return [*asks[:1], *(one.removeprefix(_STOP) for one in asks[1:]), *work]


def _listed(part: Part, one: Listed) -> str:
    """The fasteners a table lists for a part that comes in a step, with no place for them."""
    count = None if part.count is None else part.count.value
    return _ask(
        f"which holes the {screws_said(one)} go in",
        f"they hold {the([(part, count)])}, and the design records no place for them",
    )


def of_unnamed(them: Iterable[Listed]) -> list[str]:
    """What is asked of the fasteners a table lists for joints that no part has the name of."""
    return [_ask(*asked_of(one)) for one in them]


def _without_place(left_out: Sequence[Part], said: Collection[str]) -> list[str]:
    """What is asked of the parts a step brings with no recorded place.

    Washers are spoken of once, before the first step, and ``said`` are the sizes of the screws
    that were spoken of with what they hold.
    """
    found: list[str] = []
    left = [one for one in left_out if not is_washer(one)]
    small = [
        one for one in left if one.role == "fastener" and not any(size in one.name for size in said)
    ]
    big = [one for one in left if one.role != "fastener"]

    def named(parts: Sequence[Part]) -> tuple[str, bool]:
        them = [(one, None if one.count is None else one.count.value) for one in parts]
        return the(them), sum(n or 1 for _, n in them) > 1

    if small:
        names, many = named(small)
        found.append(
            _ask(
                f"what {names} {'hold' if many else 'holds'}",
                f"the design does not record it, so the pictures do not show {_it(many)}",
            )
        )
    if big:
        names, many = named(big)
        live = [one for one in big if is_power(one)]
        if live:
            found.append(f"Connect nothing to {named(live)[0]}.")
        found.append(
            _ask(
                f"where {names} {'go' if many else 'goes'}",
                f"the design does not record {'their places' if many else 'its place'}",
            )
        )
    return found


def _holderless(fuses: Sequence[Part], *, placed: bool = True) -> list[str]:
    """What is asked of a loose fuse that comes in a step, where the design lists no holder."""
    if not fuses:
        return []
    names = the((one, None if one.count is None else one.count.value) for one in fuses)
    where = "" if placed else ", and where that is fixed"
    return [
        _ask(
            f"which holder to get for {names}{where}",
            f"the design lists none. {NO_SOLDER} Lay it aside until you have one",
        )
    ]


def _hanging(parts: Sequence[Part]) -> tuple[list[str], list[str]]:
    """What is done with the small parts that only wires hold, and what is to be known of them.

    A resistor in a line needs no place to work. It needs its joints covered, and to be kept from
    what moves; the wiring pages come back to it, once it hangs there.
    """
    if not parts:
        return [], []
    them = [(one, None if one.count is None else one.count.value) for one in parts]
    many = sum(n or 1 for _, n in them) > 1
    fuse = [one for one in them if drawing_of(one[0]) == "cartridge_fuse"]
    holder = [one for one in them if drawing_of(one[0]) == "fuse_holder"]
    lines = [f"Put {the(fuse)} into {the(holder)}."] if fuse and holder else []
    # The fuse is in its holder from here on, and goes where that goes.
    them = [one for one in them if not (holder and one in fuse)]
    many = sum(n or 1 for _, n in them) > 1
    lines.append(f"Lay {the(them)} aside. {'They go' if many else 'It goes'} in with the wires.")
    known = (
        f"The design records no place for {the(them)}. Only {'their' if many else 'its'} wires "
        f"hold {_it(many)}: once the wires are on, hold {_it(many)} so that {_they(many)} cannot "
        "reach a wheel, a moving part or bare metal, and cover every joint."
    )
    return lines, [known]


def _they(many: bool) -> str:  # noqa: FBT001
    return "they" if many else "it"


def lacking(name: str, said_at: int | None, *, keeps: bool, count: int = 0) -> str:
    """That the design counts on a ``name`` round each screw, and lists none to buy or to make.

    It is said in full once. ``said_at`` is the step that did, and later ones point there.
    ``keeps`` says whether a table of the design has it so that the plastic is not clamped, and
    ``count`` how many the joints of the step take, where the design's list says it.
    """
    if said_at is not None:
        if count > 1:
            return f"The {count} {name}s of these screws are missing here too: see step {said_at}."
        return f"The {name} is missing here too: see step {said_at}."
    return (
        f"Each screw here also takes a {name} round it{f', {count} in all' if count > 1 else ''}"
        f"{', so that the screw does not squeeze the plastic' if keeps else ''}. The design lists "
        f"none to buy or to make. {ASK} what to use in its place. Look at every screw that "
        "takes one before each use of the robot."
    )


def not_for(name: str) -> str:
    """What to do where the design's notes cut or drill for a ``name`` that nobody can get."""
    return (
        f"The design’s notes on this step also speak of work for the {name}s: holes that are made "
        f"wider for them, or {name}s that are cut. The design lists none. {ASK} what takes their "
        "place, and change no hole for them until then."
    )


CLAMPED = "Nothing with a set screw slides on its shaft when you pull it lightly."
#: What a part that a set screw holds on its shaft is, by its drawing.
HELD_BY_SET_SCREW = re.compile(r"shaft_collar|(?:[a-z]+_)?gear(?:_\w+)?|pulley\w*|coupl\w*")


def _set_screws(them: Sequence[tuple[Part, int]]) -> tuple[str, ...]:
    """How the set screws that parts are bought with are made tight on a shaft."""
    each = "each of " if sum(n for _, n in them) > 1 else ""
    return (
        f"Find the small set screw in the side of {each}{the(them)}. If the shaft there has a flat "
        "side, the screw must face it: turn the part until it does.",
        "Once each part sits where the picture shows it, turn its set screw with the hex key that "
        "fits it until the end touches the shaft. Then turn it a little further, until the part no "
        "longer slides when you pull it lightly. Do not force the key.",
    )


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _it(many: bool) -> str:  # noqa: FBT001
    return "them" if many else "it"


def _glue_first(did: Sequence[Told]) -> tuple[Told, ...]:
    """The actions without those that put a part where another of them sticks it.

    What sticks a part on says where it goes too, and the glue is on it before it goes there.
    """
    return tuple(
        one
        for one in did
        if one.do not in ("set_on", "hold_under", "put_against", "slide_into")
        or not any(
            glue.by is not None and one.parts - one.to <= glue.parts - glue.to and one.to <= glue.to
            for glue in did
        )
    )


def _on_with(
    glued: Mapping[tuple[str, bool], Sequence[tuple[Part, int]]],
    did: Sequence[Told],
    where: Mapping[str, str],
    parts: Mapping[str, Part],
) -> tuple[dict[tuple[str, bool], tuple[str, ...]], set[int]]:
    """How the parts of a step are stuck on, by each glue, and which actions that says already.

    An action that only puts such parts in their place is told with its tape or its glue: that
    goes on first. ``glued`` are the parts that no action sticks on, by their glue and by whether
    they stand with their taller edge to the middle. Those an action does stick on are told of
    with them, so that no glue is told of twice.
    """
    said: set[int] = set()
    found: dict[tuple[str, bool], tuple[str, ...]] = {}
    for (by, edged), them in glued.items():
        kinds = {part.id for part, _ in them}
        there: list[tuple[str, bool]] = []
        told: set[str] = set()
        stuck: Counter[str] = Counter()
        for at, one in enumerate(did):
            ours = [where[name] for name in one.parts if where.get(name) in kinds]
            if one.by == by and one.edged is edged:
                there += one.there
                stuck.update(kind for name, kind in where.items() if name in one.parts - one.to)
                continue
            others = {where[name] for name in one.parts if name in where} - kinds
            if one.puts and ours and not others:
                there.append((one.title, len(ours) > 1))
                said.add(at)
                told |= set(ours)
        rest = [(part, n) for part, n in them if part.id not in told]
        every = [*((parts[kind], n) for kind, n in stuck.items()), *them]
        if {in_sentence(parts[kind]) for kind in stuck} & {in_sentence(part) for part, _ in rest}:
            # A reader cannot tell one of four alike from the other three.
            there = [(f"Put {the(every)} in their places", True)]
        elif rest:
            many = sum(n for _, n in rest) > 1
            there.append((f"Put {the(rest)} in {'their places' if many else 'its place'}", many))
        turned = turning(sum(n for _, n in every)) if edged else ()
        found[by, edged] = sticking(by, the(every), there, turned=turned)
    return found, said


@dataclass(frozen=True)
class Last:
    """How the battery goes into the finished build, by the places and the shapes of the design."""

    #: The placed batteries, and the kinds of the straps that have a place over them.
    batteries: tuple[str, ...]
    straps: tuple[str, ...] = ()
    #: Whether no straight way in was found, and what lies over them: each kind, with its step.
    shut: bool = False
    over: tuple[tuple[str, int], ...] = ()
    #: The joints that hold them.
    did: tuple[Told, ...] = ()
    #: Where the finished build is seen from so that they are seen in it.
    seen_from: tuple[Angle, Angle] | None = None


def battery_in(guide: Guide, tests: DoList, held: Held, last: Last) -> DoList | None:
    """How the battery goes into the robot: after the wiring and its checks, and still unplugged.

    None where ``tests`` stop: then it stays out.
    """
    if any(one.stops for one in tests.steps):
        return None
    parts = {one.id: one for one in guide.parts}
    kinds = Counter(one.part for one in guide.instances if one.id in last.batteries)
    live = [(parts[kind], n) for kind, n in sorted(kinds.items())]
    them, many = the(live), sum(kinds.values()) > 1
    it = _it(many)
    steps = _Steps(BATTERY_IN)
    steps.add(
        "See that nothing is left to solder",
        f"{_capital(them)} {'go' if many else 'goes'} into the robot now, and "
        f"{'are' if many else 'is'} connected later. Before that, every wire is in its place, "
        "every check of the wiring is right, and the soldering iron is off.",
        warning="Never solder while a battery is in the robot.",
        shows=_shows([], "soldering_iron") if guide.joints != "plugged" else (),
    )
    if last.over:
        over = the((parts[kind], None) for kind, _ in last.over)
        ns = [str(n) for n in dict.fromkeys(n for _, n in last.over)]
        where = f"step{'' if len(ns) == 1 else 's'} {several(ns)} of Assemble"
        steps.add(
            "Open the way in",
            f"{_capital(over)} {'covers' if len(last.over) == 1 else 'cover'} the place. Undo "
            f"what {where} did there, so that {them} can go in.",
            shows=_shows([kind for kind, _ in last.over]),
        )
    straps = [(parts[kind], None) for kind in last.straps]
    strap = the(straps) if straps else "the strap"
    if held.strapped and held.slots is not None:
        one = strap if straps or held.strap or any(map(is_strap, parts.values())) else "a strap"
        steps.add(
            "Lay the strap ready",
            f"Pull {one} through the slots in the walls of {the([(parts[held.slots], None)])}, "
            "and leave it open.",
            shows=_shows([held.slots], *(("strap",) if held.strap is not None else ())),
        )
    text = f"Put {them} in {'their places' if many else 'its place'}, as the picture shows."
    if last.shut and not last.over:
        text += (
            " The arrow points at the place, and is not the way in. There is no straight way in: "
            f"tilt {it}, and do not force {it}."
        )
    if any(drawing_of(one) == "round_cell" for one, _ in live):
        text += " The plus end of each goes to the mark + of its holder."
    if held.leads is not None:
        text += (
            " Lead the wires out through the slot in the end wall of "
            f"{the([(parts[held.leads], None)])}."
        )
    build: tuple[Shown, ...] = ()
    if last.seen_from is not None:
        round_it, over_it = last.seen_from
        arrow = PointArrow(kind="points_at", at=last.batteries[0])
        up = Above(value=over_it.value, unit="deg")
        build = (ShownBuild(kind="build", azimuth=round_it, elevation=up, arrows=(arrow,)),)
    steps.add(
        f"Put {them} in",
        text,
        right=f"{'They lie' if many else 'It lies'} in place, and no wire is caught under {it}.",
        warning=f"Leave {it} unplugged, and let no metal touch the ends.",
        shows=(*_shows(list(kinds)[:3]), *build),
    )
    glues = [held.glue[one.id] for one, _ in live if held.glue.get(one.id)]
    if glues:
        steps.add(
            "Stick it on",
            " ".join(sticking(glues[0], them, [(f"Put {them} in place", many)])),
        )
    for told in last.did:
        lines = " ".join(told.lines)
        need = f" You need: {several(list(told.tools))}." if told.tools else ""
        steps.add(told.title, f"{lines}{need}", right=told.right_when)
    if held.strapped or straps:
        unknown_one = not straps and held.strap is None and not any(map(is_strap, parts.values()))
        steps.add(
            "Close the strap",
            f"Close {strap} over {them}."
            + (f" The design lists no strap to buy. {ASK} which one fits." if unknown_one else ""),
            right=f"{_capital(them)} {'do' if many else 'does'} not slide when you tilt the robot.",
            shows=_shows(list(last.straps)),
        )
    elif not (glues or last.did or last.over):
        steps.add(
            "See that it stays there",
            "Tilt the robot a little to each side, with a hand under it.",
            right=f"{_capital(them)} {'do' if many else 'does'} not slide.",
            warning=f"If {'they slide' if many else 'it slides'}, take {it} out again. The design "
            f"does not say what holds {it}: ask someone who knows it.",
        )
    if last.over:
        steps.add("Close it again", f"Put {over} back, the way {where} shows.")
    return DoList(id=BATTERY_IN, title="Put the battery in", steps=tuple(steps.held))


def _inner(
    parts: Mapping[str, Part], coming: Mapping[str, str], did: Sequence[Told], first: Counter[str]
) -> list[str]:
    """That the parts a joint has in its middle, as a collar in a wheel, go in before the rest."""
    lines: list[str] = []
    for one in did:
        ours = Counter(coming[name] for name in one.between if name in coming)
        them = [(parts[kind], n) for kind, n in ours.items() if first[kind]]
        if not them:
            continue
        said = the(them)
        if one.into:
            into = the(
                (parts[kind], n) for kind, n in Counter(map(coming.get, one.into)).items() if kind
            )
            lines.append(f"Put {said} into {into}, as the picture shows.")
        else:
            lines.append(
                f"Put {said} in first, as the picture shows: the parts after this cover "
                f"{_it(sum(n for _, n in them) > 1)}."
            )
    return list(dict.fromkeys(lines))


#: What a step is named after, the strongest first: what holds a part says more than what lays it.
_NAMED_AFTER: tuple[Verb, ...] = (
    "fasten", "stick", "push_through", "push_onto", "slide_into", "stretch_round", "set_on",
    "hold_under", "put_against", "set_teeth", "lay_down",
)  # fmt: skip


def _title(
    did: Sequence[Told],
    coming: Mapping[str, str],
    parts: Mapping[str, Part],
    sizes: Mapping[str, float],
) -> tuple[str, str | None]:
    """What a step builds, and the placed part that the title names first.

    That is what its strongest action does to what was there before. A step that begins something
    of its own is named after that.
    """

    def rank(one: Told) -> int:
        return len(_NAMED_AFTER) if one.do is None else _NAMED_AFTER.index(one.do)

    ours = [name for name, kind in coming.items() if parts[kind].role != "fastener"]
    onto = [one for one in did if one.to - set(coming) and one.do is not None]
    if onto:
        best = min(onto, key=rank)
        if best.do != "fasten" or not ours:
            return best.title, next((one for one in ours if one in best.parts), None)
        # All that a screw of this step holds, whether to what was there or to one another.
        by = [one for one in did if one.do == "fasten"]
        held = {name for one in by for name in one.parts - one.between}
        them = [one for one in ours if one in held]
        if not them:
            return best.title, None
        _, _, to = best.title.rpartition(" to ")
        if any(one.to - set(coming) != best.to - set(coming) for one in onto if one.do == "fasten"):
            to = "what you have built"
        named = Counter(coming[one] for one in them)
        return f"Fasten {the((parts[kind], n) for kind, n in named.items())} to {to}", them[0]
    best = min(did, key=rank)
    begun_with = next((one for one in did if one.do == "lay_down"), None)
    kinds = list(dict.fromkeys(coming[one] for one in ours))
    if best.do in ("fasten", "stick") or len(kinds) <= 2:  # noqa: PLR2004
        return best.title, next((one for one in ours if one in best.parts), None)
    laid = begun_with.parts if begun_with is not None else frozenset()
    first = next((one for one in ours if one in laid), None)
    first = first or max(ours, key=lambda one: sizes.get(one, 0.0))
    rest = Counter(coming[one] for one in ours if coming[one] != coming[first])
    others = _some([(parts[kind], n) for kind, n in rest.items()])
    return f"Put {the([(parts[coming[first]], 1)])} together with {others}", first


def _sticking(
    coming: Mapping[str, str], did: Sequence[Told], tapes: Mapping[str, bool]
) -> set[str]:
    """The placed pieces of tape with glue of their own that an action puts against something."""
    return {
        name
        for one in did
        if one.puts and one.to
        for name in one.parts - one.to
        if tapes.get(coming.get(name, "")) is True
    }


def _taped(
    lines: Sequence[str],
    one: Told,
    coming: Mapping[str, str],
    parts: Mapping[str, Part],
    tapes: Mapping[str, bool],
) -> list[str]:
    """``lines`` of an action, with how a tape that has glue of its own stays where it is put."""
    found = Counter(coming[name] for name in _sticking(coming, [one], tapes))
    if not found:
        return list(lines)
    them = [(parts[kind], n) for kind, n in found.items()]
    many = sum(found.values()) > 1
    has, its = ("have glue of their own", "each piece") if many else ("has glue of its own", "it")
    return [
        f"By the design\u2019s record {the(them)} {has}. "
        "Peel off the backing first, if there is one.",
        *lines,
        f"Press {its} on there with the sticky side for a moment, so that it stays.",
    ]


def _untold(
    coming: Mapping[str, str],
    did: Sequence[Told],
    held: Held,
    parts: Mapping[str, Part],
    tapes: Mapping[str, bool],
) -> list[str]:
    """What there is to ask of a tape of which nothing says how it stays where it is.

    Between two parts that a screw pulls together it needs no glue.
    """
    known = _sticking(coming, did, tapes)
    known |= {one for told in did if told.by is not None for one in told.parts}
    known |= {one for joint in held.joints for one in joint.holds}
    left = Counter(kind for one, kind in coming.items() if kind in tapes and one not in known)
    return [
        _ask(
            f"what {the([(parts[kind], n)])} {'stick' if n > 1 else 'sticks'} to",
            f"the design records that {'they have' if n > 1 else 'it has'} glue, and not on which "
            "side",
        )
        if tapes[kind]
        else _ask(
            f"how {the([(parts[kind], n)])} {'stay' if n > 1 else 'stays'} in place",
            f"the design does not record whether {'they have' if n > 1 else 'it has'} glue of "
            f"{'their' if n > 1 else 'its'} own",
        )
        for kind, n in left.items()
    ]


def step_words(
    parts: Mapping[str, Part],
    coming: Mapping[str, str],
    did: Sequence[Told],
    left_out: Sequence[Part],
    held: Held,
    hung: Collection[str] = (),
    sizes: Mapping[str, float] = MappingProxyType({}),
    clamped: Mapping[str, bool] = MappingProxyType({}),
    bare: Collection[str] = (),
    tapes: Mapping[str, bool] = MappingProxyType({}),
) -> StepWords:
    """The words of a step that brings ``coming``, its placed parts each with its kind.

    ``did`` are the actions that hold. What none of them is about is said here: solid parts to be
    put in place, the parts of the power, and those the design gives no place. ``hung`` are the
    kinds of these that their wires alone may hold, and ``sizes`` how much room each part takes.
    ``clamped`` are the placed parts that nothing but a screw of their own can hold on their shaft,
    each with whether the design says that it has one. ``bare`` are the kinds of loose fuse that
    nothing in the design's lists holds. ``tapes`` are the kinds of tape that no table sticks on,
    each with whether the design records that it has glue of its own.
    """

    def counted(kinds: Iterable[str]) -> list[tuple[Part, int]]:
        return [(parts[kind], n) for kind, n in Counter(kinds).items()]

    did = _glue_first(did)
    # That the teeth of a gear meet another's says nothing of where the gear goes.
    about = {one for told in did for one in told.parts if told.do != "set_teeth"}
    teeth = {one for told in did if told.do == "set_teeth" for one in told.parts}
    acted = {one for told in did if not told.between for one in told.parts}
    first = Counter(
        coming[one] for told in did for one in told.between if one in coming and one not in acted
    )
    rest = {
        one: kind
        for one, kind in coming.items()
        if one not in about and one not in teeth and not is_power(parts[kind])
    }
    loose = counted(kind for one, kind in rest.items() if one in held.loose)
    glued: dict[tuple[str, bool], list[tuple[Part, int]]] = {}
    stuck_on = {one for told in did if told.by is not None for one in told.parts - told.to}
    for part, n in counted(
        k for one, k in coming.items() if one not in stuck_on and k in held.glue
    ):
        glued.setdefault((held.glue[part.id], part.id in held.inside), []).append((part, n))
    stuck = {part.id for them in glued.values() for part, _ in them}
    put = counted(k for one, k in rest.items() if one not in held.loose and k not in stuck)
    live = counted(kind for kind in coming.values() if gives_power(parts[kind]))
    others = [
        (part, n)
        for part, n in counted(
            kind for one, kind in coming.items() if is_power(parts[kind]) and one not in about
        )
        if not gives_power(part)
    ]
    sticks, said_so = _on_with(glued, did, coming, parts)
    # What goes round the holes of a part goes there once that part lies on the table.
    laid = next((n for n, one in enumerate(did) if one.do != "lay_down"), len(did))
    text = [line for one in did[:laid] for line in one.lines]
    text += dict.fromkeys(told.before for told in did if told.before is not None)
    if first:
        text += _inner(parts, coming, did, first)
    meshing = [(one, kind) for one, kind in coming.items() if one in teeth - about]
    for at, one in enumerate(did[laid:], start=laid):
        # What an action sticks on is told of once, with all that the same glue holds.
        if one.do == "set_teeth":
            text += [_in_place(parts[kind], coming, about, parts) for _, kind in meshing]
            meshing = []
        with_it = sticks.pop((one.by, one.edged), one.lines) if one.by else one.lines
        if at not in said_so:
            text += _taped(with_it, one, coming, parts, tapes)
    if put:
        text.append(_put(the(put), sum(n for _, n in put) > 1))
    text += [line for lines in sticks.values() for line in lines]
    loosely = [one for one in others if one[0].id not in stuck]
    if loosely:
        text.append(_put(the(loosely), sum(n for _, n in loosely) > 1))
    text += [
        _ask(
            f"what holds {the([one])}",
            f"{'they are' if one[1] > 1 else 'it is'} pushed each time the robot is switched, and "
            "the design does not record what holds against that",
        )
        for one in loosely
        if drawing_of(one[0]) == "slide_switch_board"
    ]
    tight = counted(kind for one, kind in coming.items() if clamped.get(one) is True)
    if tight:
        text += _set_screws(tight)
    text += [
        _ask(
            f"how {the([one])} {'are' if one[1] > 1 else 'is'} held on the shaft",
            "the design does not record it, and what is loose there slides or turns",
        )
        for one in counted(kind for one, kind in coming.items() if clamped.get(one) is False)
    ]
    remarks = [one for told in did for one in told.remarks]
    small = [one for one in left_out if one.id in hung]
    left_out = [one for one in left_out if one.id not in hung]
    aside, known = _hanging(small)
    text += aside
    remarks += known
    if others:
        remarks.append(
            f"Connect nothing to {the(others)} yet: those wires come later in this guide."
        )
    if live:
        text.append(_put(the(live), sum(n for _, n in live) > 1))
        text.append("Leave it unplugged, and let no metal touch its ends.")
    if loose:
        many = sum(n for _, n in loose) > 1
        text.append(
            _ask(
                f"what {the(loose)} {'hold' if many else 'holds'}",
                f"the design gives {_it(many)} a place, and does not show it",
            )
        )
    text += _untold(coming, did, held, parts, tapes)
    lists = [(kind, one) for kind in dict.fromkeys(coming.values()) for one in
             held.listed.get(kind, ())]  # fmt: skip
    text += [_listed(parts[kind], one) for kind, one in lists]
    text += _holderless([parts[one] for one in dict.fromkeys(coming.values()) if one in bare])
    text += _holderless([one for one in left_out if one.id in bare], placed=False)
    text += _without_place(
        [one for one in left_out if one.id not in bare],
        {f"M{one.thread} \u00d7 {size}" for _, one in lists for size in one.lengths},
    )
    text = questions_first(text)
    right = [*(one.right_when for one in did), *([STUCK] if glued else [])]
    right += [CLAMPED] if tight else []
    right += [STUCK] if _sticking(coming, did, tapes) else []
    tools = [*(tool for one in did for tool in one.tools), *(begun(by) for by, _ in glued)]
    tools += ["Small hex keys"] if tight else []
    main = [one for one in (*put, *others, *live) if one[0].role != "fastener"]
    subject = None
    if did:
        title, subject = _title(did, coming, parts, sizes)
        title = title.replace(WITH_ALL, "")
        if title.startswith("Stick ") and subject is not None:
            # What sticks on where no action says, sticks on all the same.
            them = counted(one for one in coming.values() if one in held.glue)
            if glued:
                title = f"Stick {the(them)} in place"
    elif main or put:
        title = f"Put {_some(main or put)} in place"
    elif glued:
        title = f"Stick {_some([one for them in glued.values() for one in them])} in place"
    elif left_out and all(one.id in bare for one in left_out):
        title = f"Ask which holder to get for {_some([(one, None) for one in left_out])}"
    elif left_out:
        title = f"Ask where to put {_some([(one, None) for one in left_out])}"
    elif small:
        title = f"Lay {_some([(one, None) for one in small])} aside"
    else:
        title = "Compare it with the picture"
    if coming or did:
        all_shown = not (left_out or small or any(one.unseen for one in did) or lists)
        right.insert(0, AS_SHOWN if all_shown else AS_FAR_AS_SHOWN)
    # Two joints of a step end alike: what is then to be seen is said once.
    right = list(
        dict.fromkeys(line for one in right for line in re.split(r"(?<=\.) ", one) if line)
    )
    return StepWords(
        title=title[:200],
        subject=subject,
        text=within(text)
        or ("This step brings no new part. Hold what you have beside the picture.",),
        remarks=tuple(dict.fromkeys(remarks)),
        right_when=" ".join(right) or "You know where each of them goes.",
        tools=tuple(dict.fromkeys(tools)),
        stops=any(map(is_question, text)),
    )


def on_the_table(guide: Guide, coming: Mapping[str, str]) -> tuple[str, ...]:
    """That the wires between parts of one step are joined before the parts are fixed.

    ``coming`` is the step's placed parts, each with its kind. Only a picture both of whose ends
    are all here, and neither gives power or is a motor, whose wires lead out of the step.
    """
    here = Counter(coming.values())
    parts = {
        one.id: one
        for one in guide.parts
        if one.id in here
        and one.count is not None
        and one.count.value == here[one.id]
        and not is_power(one)
        and not (one.safety is not None and one.safety.category == "motor")
    }
    pictures = [
        (at + 1, step.left_part, step.right_part)
        for at, step in enumerate(guide.wiring)
        if step.left_part in parts and step.right_part in parts and not step.stops
    ]
    if not pictures:
        return ()
    ends = the(
        (parts[one], None)
        for one in dict.fromkeys(side for _, *sides in pictures for side in sides if side)
    )
    many = len(pictures) > 1
    numbers = several([str(at) for at, *_ in pictures])
    return (
        f"Begin on the table, where you reach best. Cut the wires between {ends} so long that they "
        "reach once the parts are in their places.",
        f"{SOLDER_FIRST} Join these wires as {'pictures' if many else 'picture'} {numbers} of the "
        f"wiring {'show' if many else 'shows'}.",
    )


def for_the_joints(guide: Guide, joining: Sequence[str]) -> tuple[str, ...]:
    """The tools of the lines ``joining`` that :func:`on_the_table` gave a step, if it gave any."""
    return (SOLDERING,) if joining and guide.joints != "plugged" else ()


def _some(parts: Sequence[tuple[Part, int | None]], most: int = 3) -> str:
    """The first few parts by name, each with all there are of it."""
    names = list(dict.fromkeys(short_name(part) for part, _ in parts))[:most]
    return the(one for one in parts if short_name(one[0]) in names)


class TooMuchError(ValueError):
    """A step says more than its card has room for."""


def within(text: Sequence[str]) -> tuple[str, ...]:
    """``text`` as a step has it.

    Raises:
        TooMuchError: a step has no room for so many lines, or for one so long.
    """
    if len(text) > MOST_LINES or any(len(one) > MOST_TEXT for one in text):
        msg = "does too much for one card"
        raise TooMuchError(msg)
    return tuple(text)


# -- the wiring ----------------------------------------------------------------------------------


def _live(guide: Guide, step: WiringStep) -> bool:
    parts = {one.id: one for one in guide.parts}
    sides = [parts[one] for one in (step.left_part, step.right_part) if one is not None]
    # A step may already say it of an end that the parts list does not hold. One that waits for the
    # holder of a fuse, or for the right plug, gives no power.
    waits = step.stops and not (step.text or "").startswith((NO_HOLDER_YET, plugs.PLUG_YET))
    return waits or any(gives_power(one) for one in sides)


def _holds_nothing(guide: Guide, step: WiringStep) -> bool:
    """Whether a picture has the end of a loose fuse for which the design lists no holder."""
    return bool(bare_fuses(guide.parts) & {step.left_part, step.right_part})


def _wrong_plug(guide: Guide, step: WiringStep) -> bool:
    """Whether a picture has the robot's battery plug, and that may be the wrong one."""
    return plugs.plug_waits(guide) and step in plugs.plug_steps(guide)


def _plugged(guide: Guide) -> bool:
    """Whether the battery and the robot of this design each have a half of an XT60 pair."""
    drawn = {one.drawn.name for one in guide.parts if one.drawn is not None}
    return "lipo_2s_xt60" in drawn and bool(drawn & plugs.HALVES)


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


def _net_at(name: str, at: str | None) -> str:
    """A net where a tip of the meter finds it."""
    return quoted(name) if at is None else f"{at}, on the line {quoted(name)}"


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


def wiring_words(guide: Guide, step: WiringStep) -> str:
    """What stands beside one picture of the wiring."""
    drawn = {one.id: one.drawn.name for one in guide.parts if one.drawn is not None}
    ends = {drawn.get(one) for one in (step.left_part, step.right_part) if one is not None}
    live, told = _live(guide, step), power_is_told(guide)
    if "lipo_2s_xt60" in ends and live and _plugged(guide):
        # The wires of this picture are the battery's own, so nothing is said of joining them.
        keep = KEEP_UNSURE_PLUG if plugs.plug_waits(guide) else KEEP_PLUG
        return f"{NOT_YET if told else NEVER_YET} {keep}"
    fuse = ""
    if "cartridge_fuse" in ends:
        fuse = f" {TO_ITS_HOLDER}"
    said = f"On the left is {side(step.left)}, on the right {side(step.right)}."
    if live and not told:
        return f"{NEVER_YET} {said}"[:1200]
    if _wrong_plug(guide, step) and not live:
        also = f" {NO_HOLDER_YET}" if _holds_nothing(guide, step) else ""
        return (
            f"{plugs.PLUG_YET}{also} {said} Once you have the right plug, join "
            f"{_wires(step)}.{fuse}"
        )[:1200]
    if _holds_nothing(guide, step) and not live:
        return f"{NO_HOLDER_YET} {said} Once you have a holder, join {_wires(step)}.{fuse}"[:1200]
    if live:
        return f"{NOT_YET} {said} What goes together then: {_wires(step)}.{fuse}"[:1200]
    if len(step.wires) > MOST_WIRES:
        return (
            f"{said} Join each pin on the left to the one beside it on the right, with a wire in "
            "the colour between them, one at a time."
        )[:1200]
    return f"{said} Join {_wires(step)}.{fuse}"[:1200]


def _plug_minus(guide: Guide, returns: str) -> str | None:
    """The robot's own battery plug, where the wiring leads one of its wires to ``returns``."""
    own = {one.id for one in guide.parts if drawing_of(one) in plugs.HALVES}
    for step in guide.wiring:
        for part, end in ((step.left_part, "end"), (step.right_part, "start")):
            if part in own and any(getattr(one, end) == returns for one in step.wires):
                return part
    return None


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
            warning=SOLDER_FIRST,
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
                f"The plus leg goes to {quoted(legs.plus)}, and the minus leg to "
                f"{quoted(legs.minus)}. The marks "
                "on the part itself tell which leg is which: read what its maker says of them.",
                shows=_shows([part.id]),
            )
        if part.safety.category == "fuse" and part.safety.rating is not None:
            rating = part.safety.rating
            bare = part.id in bare_fuses(guide.parts)
            steps.add(
                f"Look at {name}",
                f"The design states {rating.value:g} {rating.unit}. Read the figure on the fuse "
                + (
                    "itself. It goes into a holder that the design does not list. Do this check, "
                    "and those below it, once you have that holder, its joints are made and the "
                    "fuse is in it."
                    if bare
                    else "itself, and see that the fuse is in its place."
                ),
                right=f"The fuse is in{' its holder' if bare else ''}, and says {rating.value:g} "
                f"{rating.unit}.",
                shows=_shows([part.id]),
            )
    if guide.power_nets or plugs.plug_checks(guide):
        steps.add(
            "Set the multimeter to its sound",
            "Nothing has power yet. Put the black lead in the socket COM and the red one in the "
            "socket marked V. Set the multimeter to the sound it makes when its two tips touch.",
            right="It sounds when you touch the two tips together, and is silent when you take "
            "them apart.",
            shows=_shows([], "multimeter_beep"),
        )
    for net in guide.power_nets:
        steps.add(
            f"Listen for a short between {quoted(net.name)} and {quoted(net.returns)}",
            "Hold one tip on "
            f"{_net_at(net.name, net.at)}, and the other on "
            f"{_net_at(net.returns, net.returns_at)}.",
            right="The multimeter is silent. A short sound that stops by itself is a capacitor "
            "filling up, and is right too.",
            warning="If it goes on sounding, stop. Something is joined that must not be: find it "
            "first.",
            shows=_shows([], "multimeter_beep"),
        )
    for net in guide.power_nets:
        if (at := _plug_minus(guide, net.returns)) is not None:
            steps.add(
                f"Hear that minus of the plug reaches {quoted(net.returns)}",
                "Look into the robot's own XT60 plug: its two contacts are marked + and \u2212. "
                "Hold one tip on the contact marked \u2212, and the other on "
                f"{_net_at(net.returns, net.returns_at)}.",
                right="The multimeter sounds, and goes on sounding.",
                warning="If it is silent, touch the contact marked +. If it sounds there, the "
                "wires of the plug are swapped, and the battery would go in the wrong way round. "
                "Put that right before you go on.",
                shows=_shows([at], "multimeter_beep"),
            )
            break
    plugged = [one.id for one in guide.parts if drawing_of(one) in plugs.HALVES]
    for one in plugs.plug_checks(guide):
        steps.add(
            one.title,
            one.text,
            right=one.right,
            warning=one.warning,
            shows=_shows(plugged[:1], "multimeter_beep"),
        )
    live = [one for one in guide.parts if gives_power(one)]
    battery = any(_is(one, _BATTERY) for one in live)
    # Last, for a tip of the meter does not reach a joint that is covered.
    hung = on_wires(guide) & {one.part for one in guide.unplaced}
    # A holder that no list counts is the one that the fuse sits in.
    small = [(one, one.count.value if one.count else 1) for one in guide.parts if one.id in hung]
    if small:
        steps.add(
            "Hold the small parts in place",
            f"The design records no place for {the(small)}: the wires hold them. Cover every joint "
            "of them with heat-shrink tube or insulating tape. Then fix them so that they cannot "
            "reach a wheel, a moving part or bare metal.",
            right="No bare metal shows, and none of them moves when you turn the robot about.",
            shows=_shows([one.id for one, _ in small]),
        )
    title = "Leave the battery out" if battery else "Leave the power off"
    if power_is_told(guide):
        text = (
            f"{LAST} The section Test says when it goes in, and how it is connected."
            if battery
            else f"{LAST_POWER} The section Test says when and how."
        )
    else:
        text = NEVER_CONNECTED.format(what="the battery" if battery else "any power")
    steps.add(title, text, stops=True)
    return DoList(id="wiring_checks", title="Before any power", steps=tuple(steps.held))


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
                        or _holds_nothing(guide, one)
                        or _wrong_plug(guide, one),
                    }
                )
                for one in guide.wiring
            ),
            "wiring_checks": checks(guide),
            "wiring_warning": SOLDER_FIRST if has_joints(guide) else guide.wiring_warning,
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
    way = "The settings of this program name their own way to reach the board."
    if unknown(guide) or questions(guide):
        # The cable gives the board power too, whichever way the program is sent.
        lacks = (
            ["The design leaves out something about its power: the section Test says what."]
            if unknown(guide)
            else []
        )
        steps.add(
            "Stop here: do not connect the board",
            f"The computer's cable gives the board power. "
            f"{' '.join((*lacks, *questions(guide), *([way] if own_way else [])))} "
            "Do not connect the board until someone who knows the design has answered that.",
            stops=True,
        )
    elif own_way:
        steps.add(
            "Ask how it is sent",
            f"{way} Ask someone who knows the design before you connect the board to anything.",
            stops=True,
        )
    else:
        steps.add(
            "Send it to the board",
            "Leave the battery out, and see that every check of the wiring is right. Connect "
            "the board to the computer with its USB cable. Press the button with the arrow to the "
            "right, which is called Upload.",
            right="The text at the bottom ends with the word SUCCESS.",
            shows=_shows([], "micro_usb_cable"),
        )
        steps.add("Take the cable out again", "Disconnect the USB cable before you go on.")
    return DoList(id="program_1", title="Put the program on the board", steps=tuple(steps.held))


def _by_cable(guide: Guide) -> bool:
    """Whether the guide tells to join the board to a computer with its cable."""
    return any(
        isinstance(shown, ShownSupply) and shown.supply == "micro_usb_cable"
        for held in guide.program
        for step in held.steps
        for shown in step.shows
    )


def to_get(guide: Guide, held: Held = Held()) -> tuple[ShoppingItem, ...]:  # noqa: B008 - frozen
    """The shopping list with what the work itself asks for: known once every step is written."""
    asked: dict[str, list[str]] = {}
    for at, step in enumerate(guide.assembly):
        for tool in step.tools:
            kind, _, size = tool.partition(" ")
            name = {"Hex": HEX_KEYS, "Spanner": "Spanners"}.get(kind)
            asked.setdefault(name or tool, []).append(
                f"step {at + 1}" if name is None else size.removeprefix("key ")
            )
    items = [
        one.model_copy(update={"why": f"For the screws: {several(sorted(set(asked[one.name])))}."})
        if one.name == HEX_KEYS and one.name in asked
        else one
        for one in guide.shopping
    ]
    wanted: list[tuple[str, str, Supply]] = []
    for name, where in asked.items():
        if name == HEX_KEYS:
            continue
        if name == "Spanners":
            wanted.append((name, f"To hold the nuts: {several(sorted(set(where)))}.", "spanner"))
            continue
        why = f"For {several(list(dict.fromkeys(where)))} of Assemble."
        wanted.append((name, why, "tape" if name.endswith("tape") else "contact_glue"))
    if guide.wiring and guide.joints != "plugged":
        wanted.append(
            ("Heat-shrink tube or insulating tape", "To cover the wires\u2019 joints.", "tape")
        )
    if _by_cable(guide):
        wanted.append(
            (
                "USB cable for the board",
                "To send the program to the board. It must carry data: some cables only charge.",
                "micro_usb_cable",
            )
        )
    have = {one.name for one in items}
    if held.strap is not None:
        items.append(
            ShoppingItem(
                source=BY_CODE, id="work_strap", group="Screws and small parts", name=held.strap,
                why="To hold the battery in its place. The design states its kind and its width, "
                "and no length: take one that goes round the battery and through the slots, with "
                "some left to close it.",
                supplies=("strap",),
                safety=Safety(category="none"),
            )
        )  # fmt: skip
    items += [
        ShoppingItem(
            source=BY_CODE, id=f"work_{at + 1}", group="Tools", name=name, why=why, lab=True,
            supplies=(supply,), safety=Safety(category="none"),
        )
        for at, (name, why, supply) in enumerate(wanted)
        if name not in have
    ]  # fmt: skip
    return tuple(items)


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
    alone = len(batteries) == 1 and batteries[0].count is not None and batteries[0].count.value == 1
    if not alone or min(volts) <= ONE_CELL_V:
        return (
            f"Each battery by itself shows about {volts.pop():g} V, or somewhat more when it is "
            "newly charged. Those that sit one after another in a holder add up, so the whole "
            "holder shows that many times more. There is no minus sign."
        )
    return (
        f"The multimeter shows about {volts.pop():g} V, or somewhat more when the battery is newly "
        "charged, with no minus sign."
    )


def tests(guide: Guide) -> DoList | None:
    """The first tests, from the safest on; the power is connected once all before it is right."""
    if dangerous(guide) or not (guide.assembly or guide.wiring or guide.program):
        return None
    steps = _Steps("test_1")
    live = [one for one in guide.parts if gives_power(one)]
    moves = bool(guide.assembly) and any(_is(one, frozenset({"motor"})) for one in guide.parts)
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
            f"{' '.join(lacks)} Do not connect any power until someone who knows the design has "
            "answered that.",
            shows=_shows([one.id for one in live][:3]),
            stops=True,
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
                "Set the multimeter to voltage",
                "Put the black lead in the socket COM and the red one in the socket marked V, "
                "never in one marked A. Set the multimeter to direct voltage.",
                right="It shows zero, or nearly zero, while its tips touch nothing.",
                shows=_shows([], "multimeter_volts"),
            )
            steps.add(
                "Find plus and minus of the battery",
                ("" if batteries_in(guide) else _loose(battery))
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
                "Hold the plug of the battery in front of the robot's own, the way it would go in, "
                "and do not push it in yet. The plus end you measured must face the contact of the "
                "robot's plug marked +, and the minus end the one marked \u2212."
                if plug
                else "Hold the ends of the battery beside what they are to be joined to, and do "
                f"not join them yet. By {where} of the wiring: {joints}.",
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
                shows=_shows([one.id for one in switch][:2]),
            )
        for one in guide.power_nets:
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
                shows=_shows([], "multimeter_volts"),
            )
        steps.add(
            "Disconnect it again",
            "Disconnect the power before you change anything, and whenever nobody is watching the "
            "robot."
            + (" Take the battery out before you solder anything again." if battery else ""),
        )
    if not steps.held:
        return None
    title = "First power-up" if live and not lacks else "First tests"
    intro = _no_moves(guide) if moves else None
    if guide.assembly and motors_unchecked(guide):
        intro = f"{MOTORS_UNCHECKED} {intro or ''}".strip()
    return DoList(id="test_1", title=title, intro=intro, steps=tuple(steps.held))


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
                "Soldering, if you have never done it, and one look at your wiring before it gets "
                "power for the first time. Ask someone who works with electronics.",
            )
        )
    if "lithium_battery" in kinds:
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
    if _by_cable(guide):
        # Only where the page of the program tells to connect the board, and does not stop.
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
