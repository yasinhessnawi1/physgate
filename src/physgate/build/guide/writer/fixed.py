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

from physgate.build.guide.power import (
    BATTERIES,
    BATTERY_FIRE,
    BY_CODE,
    NO_SOLDER,
    Steps,
    is_of,
    shows,
)
from physgate.build.guide.said import (
    begun,
    in_sentence,
    is_power,
    several,
    short_name,
    the,
)
from physgate.build.guide.schema import (
    MOST_LINES,
    Above,
    Angle,
    DoList,
    Guide,
    Note,
    Part,
    PointArrow,
    Safety,
    ShoppingItem,
    Shown,
    ShownBuild,
    ShownSupply,
    Supply,
    Trouble,
)
from physgate.build.guide.stops import (
    ASK,
    BATTERY_IN,
    FIRST,
    drawing_of,
    is_question,
    is_strap,
    is_washer,
)
from physgate.build.guide.warnings import (
    SOLDER_FIRST,
    connects,
    dangerous,
    gives_power,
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
from physgate.build.guide.writer.tables import Listed

#: The longest text the page takes in one piece.
MOST_TEXT = 1200
#: The line of the shopping list that has the keys for every screw.
HEX_KEYS = "Hex keys"
SOLDERING = "Soldering iron and solder"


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
    """What is asked of a ``name`` round each screw that the design counts on and does not list.

    A screw that is tightened without it squeezes the part, so this is asked before the first
    screw goes in. ``said_at`` is the step that asked it first, and later ones point there.
    ``keeps`` says whether a table of the design has it so that the plastic is not clamped, and
    ``count`` how many the joints of the step take, where the design's list says it.
    """
    many = f"the {count} {name}s" if count > 1 else f"the {name}"
    what = f"what to use in place of {many} round the screws of this step"
    if said_at is not None:
        return _ask(what, f"the design lists none here too, as in step {said_at}")
    why = "the design counts on one round each screw, and lists none to buy or to make"
    return _ask(what, f"{why}{'. Without it a screw squeezes the plastic' if keeps else ''}")


#: Said once, beside the first step whose screws lack something round them.
LOOK_AT_EACH = "Look at every screw that takes a {name} before each use of the robot."


def not_for(name: str) -> str:
    """What is asked where the design's notes cut or drill for a ``name`` that nobody can get."""
    return _ask(
        f"whether a hole is made wider or a {name} is cut in this step",
        f"the design’s notes speak of such work, and the design lists no {name}. Change no "
        "hole until then",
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
    steps = Steps(BATTERY_IN)
    steps.add(
        "See that nothing is left to solder",
        f"{_capital(them)} {'go' if many else 'goes'} into the robot now, and "
        f"{'are' if many else 'is'} connected later. Before that, every wire is in its place, "
        "every check of the wiring is right, and the soldering iron is off.",
        warning="Never solder while a battery is in the robot.",
        shows=shows([], "soldering_iron") if guide.joints != "plugged" else (),
    )
    if last.over:
        over = the((parts[kind], None) for kind, _ in last.over)
        ns = [str(n) for n in dict.fromkeys(n for _, n in last.over)]
        where = f"step{'' if len(ns) == 1 else 's'} {several(ns)} of Assemble"
        steps.add(
            "Open the way in",
            f"{_capital(over)} {'covers' if len(last.over) == 1 else 'cover'} the place. Undo "
            f"what {where} did there, so that {them} can go in.",
            shows=shows([kind for kind, _ in last.over]),
        )
    straps = [(parts[kind], None) for kind in last.straps]
    strap = the(straps) if straps else "the strap"
    unknown_one = not straps and held.strap is None and not any(map(is_strap, parts.values()))
    # Asked in the first of the two steps that need one.
    which = (
        f"{ASK} which strap fits, {FIRST}: the design lists none to buy. " if unknown_one else ""
    )
    if held.strapped and held.slots is not None:
        one = strap if straps or held.strap or any(map(is_strap, parts.values())) else "a strap"
        steps.add(
            "Lay the strap ready",
            f"{which}Pull {one} through the slots in the walls of "
            f"{the([(parts[held.slots], None)])}, and leave it open.",
            shows=shows([held.slots], *(("strap",) if held.strap is not None else ())),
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
        shows=(*shows(list(kinds)[:3]), *build),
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
        steps.add(
            "Close the strap",
            f"{'' if held.strapped and held.slots is not None else which}Close {strap} over "
            f"{them}.",
            right=f"{_capital(them)} {'do' if many else 'does'} not slide when you tilt the robot.",
            shows=shows(list(last.straps)),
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
            + (f" {BATTERY_FIRE}" if any(is_of(one, BATTERIES) for one in guide.parts) else ""),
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
