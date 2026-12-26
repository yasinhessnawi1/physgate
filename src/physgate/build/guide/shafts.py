"""What sits on a shaft beside something larger: on which side of it, and so which goes on first.

A collar against a wheel is told in no words that help: it may sit on either side of the wheel, and
only on one of them can it still go on once the wheel is there. The placed shapes show both, and
this module reads them with lines along the shaft: what of the one lies in the way of the other as
it slides. So it finds the end of the shaft that is free, and the side of the larger part from
which the smaller one comes. Where the lines do not show that, nothing is guessed: the step asks.

Several that sit against one another on one shaft are one row, told of from its largest part
outwards, each once and by its neighbour. What came in an earlier step belongs to the row too: a
part that has to go past one that is on already cannot get to its place.

The sentences are here too, whole, for the writer to take and the checker to ask for.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import combinations
from typing import Literal

from physgate.build.guide.said import begun, in_sentence, the
from physgate.build.guide.schema import AssemblyStep, Guide, Part
from physgate.build.guide.solids import AXES, Placed, Vec, touches
from physgate.build.guide.stops import ASK, FIRST

#: How near two parts are that touch, as the rest of the checks have it.
TOUCH_MM = 0.6
#: In how many directions a part is looked for round a shaft, and in how many it has to be: a hole
#: for a set screw is open in one or two.
_AROUND, _CLOSED = 12, 10
#: How far the wall of a hole may be from what goes through it.
_WALL_MM = 2.0
#: How many slices of a part are looked at.
_SLICES = 9
#: How far apart the lines along the shaft are, and the most of them along one side.
_STEP_MM, _MOST_LINES = 0.5, 48
#: The area in the way, in square millimetres, from which on a part is held back, and below which
#: it is not: two round walls of one size meet in slivers. In between nobody can say.
_HELD_MM2, _FREE_MM2 = 4.0, 1.5
#: How far two parts may be in each other where they lie, and still be beside each other.
_INTO_MM = 0.3
#: How far apart two parts stand before they come in, so that each is seen by itself.
CLEAR_MM = 10.0
#: The least share of its surface that such a small part shows before it goes on.
SHOWN_SHARE = 0.12

Side = Literal["inner", "outer"]


@dataclass(frozen=True)
class Ring:
    """A part that sits on a shaft against a larger one, or in a row that leads to one."""

    part: str
    #: What it is told of by: the next part towards the largest of the row, of another name.
    beside: str
    shaft: str
    axis: int
    #: Towards which end of the axis both leave the shaft; 0 where that is not known.
    way: int
    #: Where it sits: between the other part and the free end, or behind it. None: not known.
    side: Side | None
    #: All that sits there in a row: from the inside out, or the largest first where not known.
    row: tuple[str, ...]
    #: The next part of the row towards its largest one, also where that has the same name.
    next_to: str
    #: What of the row this step brings and what it can not get past, for that is on already.
    late: tuple[str, str] | None = None


def _size(one: Placed) -> float:
    return math.prod(b - a for a, b in zip(*one.bounds, strict=True))


def _across(axis: int) -> tuple[int, int]:
    return (axis + 1) % 3, (axis + 2) % 3


def _on_shaft(one: Placed, shaft: Placed, axis: int, centre: Vec) -> bool:
    """Whether ``one`` closes round ``shaft``, near its wall, in some slice across ``axis``.

    ``centre`` is a point on the line along which both lie.
    """
    u, v = _across(axis)
    low, high = one.bounds[0][axis], one.bounds[1][axis]
    for n in range(_SLICES):
        start = [*centre]
        start[axis] = low + (high - low) * (n + 0.5) / _SLICES
        at = (start[0], start[1], start[2])
        met = 0
        for turn in range(_AROUND):
            angle = 2 * math.pi * (turn + 0.13) / _AROUND
            way = [0.0, 0.0, 0.0]
            way[u], way[v] = math.cos(angle), math.sin(angle)
            along = (way[0], way[1], way[2])
            ends = [end for begin, end in shaft.spans(at, along) if begin <= 0 <= end]
            if not ends:
                break
            met += any(
                end > ends[0] + 0.1 and begin <= ends[0] + _WALL_MM and end > 0
                for begin, end in one.spans(at, along)
            )
        if met >= _CLOSED:
            return True
    return False


def in_the_way(
    one: Placed, other: Placed, axis: int, far: tuple[float, float]
) -> tuple[float, float]:
    """What of ``other`` holds ``one`` back as it slides down the axis and up it, as an area.

    Lines run along the axis through both. ``far`` is how long each of the two ways is.
    """
    u, v = _across(axis)
    low = [max(one.bounds[0][i], other.bounds[0][i]) for i in (u, v)]
    high = [min(one.bounds[1][i], other.bounds[1][i]) for i in (u, v)]
    if any(b <= a for a, b in zip(low, high, strict=True)):
        return 0.0, 0.0
    many = [
        min(_MOST_LINES, max(4, math.ceil((b - a) / _STEP_MM)))
        for a, b in zip(low, high, strict=True)
    ]
    down = up = 0
    for i in range(many[0]):
        for j in range(many[1]):
            start = [0.0, 0.0, 0.0]
            start[u] = low[0] + (high[0] - low[0]) * (i + 0.4871) / many[0]
            start[v] = low[1] + (high[1] - low[1]) * (j + 0.5233) / many[1]
            at = (start[0], start[1], start[2])
            ours = one.spans(at, AXES[axis])
            theirs = other.spans(at, AXES[axis]) if ours else []
            down += any(-_INTO_MM <= a[0] - b[1] <= far[0] for a in ours for b in theirs)
            up += any(-_INTO_MM <= b[0] - a[1] <= far[1] for a in ours for b in theirs)
    each = (high[0] - low[0]) * (high[1] - low[1]) / (many[0] * many[1])
    return down * each, up * each


def _free(held: tuple[float, float]) -> tuple[bool | None, bool | None]:
    """Whether the way down the axis is free and the way up it, by what is in the way."""

    def one(area: float) -> bool | None:
        return True if area < _FREE_MM2 else False if area >= _HELD_MM2 else None

    return one(held[0]), one(held[1])


def _only(free: tuple[bool | None, bool | None]) -> int:
    """The one way that is free, where the other is not; 0 where that is not so."""
    return -1 if free == (True, False) else 1 if free == (False, True) else 0


def _free_end(one: str, shaft: str, axis: int, there: Mapping[str, Placed]) -> int:
    """The end of the shaft at which ``one`` comes off, with all that is ``there``."""
    mine, stem = there[one].bounds, there[shaft].bounds
    far = (
        max(0.0, mine[1][axis] - stem[0][axis]),
        max(0.0, stem[1][axis] - mine[0][axis]),
    )
    held = [0.0, 0.0]
    # The shaft first: most often it says enough of one way, and the rest is asked of the other.
    for name in sorted(there, key=lambda name: name != shaft):
        box = there[name].bounds
        may = (
            box[0][axis] < mine[1][axis] and box[1][axis] > mine[0][axis] - far[0],
            box[1][axis] > mine[0][axis] and box[0][axis] < mine[1][axis] + far[1],
        )
        if name == one or not any(
            is_near and area < _HELD_MM2 for is_near, area in zip(may, held, strict=True)
        ):
            continue
        down, up = in_the_way(there[one], there[name], axis, far)
        held = [held[0] + down, held[1] + up]
    return _only(_free((held[0], held[1])))


def rings(
    coming: Collection[str], there: Collection[str], solids: Mapping[str, Placed],
    parts: Mapping[str, Part],
) -> tuple[Ring, ...]:  # fmt: skip
    """What is on a shaft against something larger by this step's end, where the step brings of it.

    ``coming`` are the placed parts the step brings and ``there`` those of the steps before it, and
    ``parts`` what each of them is. A fastener is told of with its joint.
    """
    held = {one: solids[one] for one in (*there, *coming) if parts[one].role != "fastener"}
    ours = set(coming)
    rows: list[_Row] = []
    found: list[Ring] = []
    for one, other in combinations(sorted(held, key=lambda name: (_size(held[name]), name)), 2):
        if not {one, other} & ours or parts[one].id == parts[other].id:
            continue
        if any({one, other} <= set(row.names) for row in rows):
            continue
        for shaft, axis in _shafts_of(one, other, held, ours):
            row = _row([one, other], shaft, axis, held, ours)
            rows.append(row)
            found += _told(row, held, ours, parts)
            break
    return tuple(found)


@dataclass(frozen=True)
class _Row:
    """All that sits against one another on one shaft: from the inside out, where that is known."""

    names: tuple[str, ...]
    shaft: str
    axis: int
    way: int
    #: Each pair of which the first has to be on the shaft before the second; none: not known.
    before: frozenset[tuple[str, str]] | None


def _meets(one: str, other: str, shaft: str, axis: int, solids: Mapping[str, Placed]) -> bool:
    """Whether two parts touch and close round one shaft, and neither slides through the other."""
    if not touches(solids[one], solids[other], TOUCH_MM):
        return False
    one, other = sorted((one, other), key=lambda name: (_size(solids[name]), name))
    if not touches(solids[one], solids[shaft], _WALL_MM):
        return False
    low, high = solids[one].bounds
    centre = ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2)
    return all(
        _on_shaft(solids[name], solids[shaft], axis, centre) for name in (one, other)
    ) and _held(one, other, axis, solids) != (True, True)


def _held(
    one: str, other: str, axis: int, solids: Mapping[str, Placed]
) -> tuple[bool | None, bool | None]:
    """Whether ``one`` is free of ``other`` down the axis and up it, however far away that is."""
    return _free(in_the_way(solids[one], solids[other], axis, (math.inf, math.inf)))


def _shafts_of(
    one: str, other: str, solids: Mapping[str, Placed], ours: Collection[str]
) -> Iterable[tuple[str, int]]:
    """The shafts on which two parts meet, each with its axis."""
    if not touches(solids[one], solids[other], TOUCH_MM):
        return
    for shaft in solids:
        if shaft in (one, other) or (shaft in ours and not {one, other} <= set(ours)):
            # A shaft that this step brings goes into what is there, and that onto no shaft.
            continue
        for axis in range(3):
            if _meets(one, other, shaft, axis, solids):
                yield shaft, axis


def _row(
    names: Sequence[str], shaft: str, axis: int, solids: Mapping[str, Placed], ours: Collection[str]
) -> _Row:
    """The whole row that ``names`` are of, with what came before this step."""
    row = list(names)
    left = [
        one for one in solids if one not in (*row, shaft) and (shaft not in ours or one in ours)
    ]
    for had in row:
        more = [one for one in left if _meets(one, had, shaft, axis, solids)]
        row += more
        left = [one for one in left if one not in more]
    row.sort(key=lambda name: (_size(solids[name]), name), reverse=True)
    way = _way_off(row, shaft, axis, solids, ours)
    before: set[tuple[str, str]] = set()
    for one, other in combinations(row, 2):
        free = _held(one, other, axis, solids)
        if free == (True, True):
            continue
        if not way or not _only(free):
            return _Row(tuple(row), shaft, axis, way, None)
        before.add((other, one) if _only(free) == way else (one, other))
    order: list[str] = []
    while len(order) < len(row):
        # Of two that do not hold each other back, the one further in is told of first.
        ready = [
            one
            for one in row
            if one not in order and all(a in order for a, b in before if b == one)
        ]
        if not ready:
            return _Row(tuple(row), shaft, axis, way, None)
        order.append(min(ready, key=lambda name: way * sum(solids[name].bounds[i][axis]
                                                           for i in (0, 1))))  # fmt: skip
    return _Row(tuple(order), shaft, axis, way, frozenset(before))


def _way_off(
    row: Sequence[str], shaft: str, axis: int, solids: Mapping[str, Placed], ours: Collection[str]
) -> int:
    """The end of the shaft from which a row, its largest part first, goes on; 0: not known.

    What this step brings goes on last, so its own way off says it, past all that is there. Where
    the row itself is in its way, only the rest is asked: that it comes too late is found there.
    """
    there = [one for one in solids if one not in ours]
    coming = [one for one in row if one in ours]
    asked = [(one, (*there, shaft)) for one in coming]
    asked += [(one, (*(n for n in there if n not in row), shaft)) for one in (*coming, row[0])]
    ends = (
        _free_end(one, shaft, axis, {name: solids[name] for name in (*rest, one)})
        for one, rest in asked
    )
    return next((end for end in ends if end), 0)


def _told(
    row: _Row, solids: Mapping[str, Placed], ours: Collection[str], parts: Mapping[str, Part]
) -> list[Ring]:
    """What has to be told of a row: each part of it once, the nearest to its largest one first."""
    names, before = row.names, row.before
    main = max(names, key=lambda name: (_size(solids[name]), name))
    if before is None:
        return [
            Ring(one, main, row.shaft, row.axis, row.way, None, names, main)
            for one in names
            if one != main and parts[one].id != parts[main].id
        ]
    late = next(((a, b) for a in names for b in names
                 if (a, b) in before and a in ours and b not in ours), None)  # fmt: skip
    at = names.index(main)
    found: list[Ring] = []
    for n in (*range(at + 1, len(names)), *range(at - 1, -1, -1)):
        one = names[n]
        inwards = names[at:n][::-1] if n > at else names[n + 1 : at + 1]
        near = [name for name in inwards if (name, one) in before or (one, name) in before]
        if not near or not {one, near[0]} & set(ours):
            continue
        name = in_sentence(parts[one])
        other = next((two for two in near if in_sentence(parts[two]) != name), near[0])
        if parts[other].id == parts[one].id:
            # Two pieces of one part and nothing else: which goes on first is all the same.
            continue
        side: Side = "outer" if n > at else "inner"
        found.append(Ring(one, other, row.shaft, row.axis, row.way, side, names, near[0], late))
    return found


# -- the words -----------------------------------------------------------------------------------


#: How a part is put onto a shaft, whatever it is.
GENTLY = "Push straight and evenly, and force nothing."
_SAID: Mapping[Side, tuple[str, str]] = {
    "outer": ("after", "on the outer side of {other}, towards the end of the shaft"),
    "inner": ("before", "on the inner side of {other}, away from the end of the shaft"),
}


def words(ring: Ring, on: Sequence[Ring], parts: Mapping[str, Part], coming: Iterable[str]) -> str:
    """Where a part of a row goes and when, or the question.

    ``on`` is all that the step puts beside something on a shaft, and ``coming`` all it brings.
    """
    if ring.side is None:
        return _question(ring, parts)
    ours = tuple(coming)
    name, new = in_sentence(parts[ring.part]), ring.part in ours

    def like(one: Ring) -> tuple[object, ...]:
        return one.side, in_sentence(parts[one.part]), _other(one, parts), one.part in ours

    each = Counter(one.shaft for one in on if like(one) == like(ring))
    many, other = each[ring.shaft], _other(ring, parts)
    when, where = _SAID[ring.side]
    them = the([(parts[ring.part], many)])
    sits = f"{'it sits' if many == 1 else 'they sit'} {where.format(other=other)}"
    if not new:
        return f"{begun(them)} {'is' if many == 1 else 'are'} on the shaft already: {sits}."
    some = f"one {name}" if many == 1 else them.removeprefix("the ")
    turn = "" if many == 1 else ", one after the other"
    if len(each) > 1 and len(set(each.values())) == 1:
        its = other.removeprefix("the ")
        return f"Put {some} onto each shaft {when} its {its}{turn}: {sits}. {GENTLY}"
    which = them if sum(in_sentence(parts[one]) == name for one in ours) == many else some
    return f"Put {which} onto the shaft {when} {other}{turn}: {sits}. {GENTLY}"


def _other(ring: Ring, parts: Mapping[str, Part]) -> str:
    """What a part is told of by, with those of the same name that lie against it in the row."""
    name = in_sentence(parts[ring.beside])
    many = 0
    for one in ring.row[ring.row.index(ring.beside) :: 1 if ring.side == "inner" else -1]:
        if in_sentence(parts[one]) != name:
            break
        many += 1
    return the([(parts[ring.beside], many)])


def _question(ring: Ring, parts: Mapping[str, Part]) -> str:
    """What to ask of a row: one question for all of it."""
    name, other = in_sentence(parts[ring.part]), in_sentence(parts[ring.beside])
    if len(ring.row) == 2:  # noqa: PLR2004
        asks = f"on which side of the {other} the {name} goes, and which of the two goes onto the "
        asks += "shaft first"
    else:
        them = the((parts[one], 1) for one in ring.row)
        asks = f"in which order {them} go onto the shaft, and on which side of each other they sit"
    return f"Stop here. {ASK} {asks}, {FIRST}: the design\u2019s shapes do not show it."


# -- the checker ---------------------------------------------------------------------------------

_THROUGH = re.compile(r"\bthrough\b|\bonto the end that has come out\.\Z")
_PUTS = r"(?:Now )?(?:Hold|Push|Put|Set|Slide)"


def _names(line: str, name: str) -> bool:
    return re.search(rf"\b{re.escape(name)}s?\b", line, re.IGNORECASE) is not None


def _puts(line: str, name: str) -> bool:
    """Whether a line puts the part ``name`` somewhere."""
    first = rf"{_PUTS} (?:the |each |one |another )(?:of the )?(?:\d+ )?{re.escape(name)}s?\b"
    return re.match(first, line, re.IGNORECASE) is not None


def passes_both(
    text: Sequence[str], ring: Ring, parts: Mapping[str, Part], coming: Collection[str]
) -> bool:
    """Whether the shaft goes through both in this step: its lines have them in their order.

    Only a shaft that the step brings itself can be pushed through anything, whatever is said.
    """
    shaft = re.escape(in_sentence(parts[ring.shaft]))
    pushed = re.compile(rf"(?:Now )?Push (?:the |one |another )?{shaft} through\b", re.IGNORECASE)
    if ring.shaft not in coming or not any(pushed.match(line) for line in text):
        return False
    passed = [line for line in text if _THROUGH.search(line)]
    return all(
        any(_names(line, in_sentence(parts[name])) for line in passed)
        for name in (ring.part, ring.beside)
    )


def _of_step(
    step: AssemblyStep, ring: Ring, on: Sequence[Ring], parts: Mapping[str, Part],
    coming: Sequence[str],
) -> list[str]:  # fmt: skip
    """What is wrong with the words of a step on one part of a row on a shaft."""
    name = in_sentence(parts[ring.part])
    where = f"the step {step.id} does not say on which side of {ring.beside} {ring.part} goes"
    if words(replace(ring, side=None), on, parts, coming) in step.text:
        return [] if step.stops else [f"{where}, and does not stop to ask"]
    if ring.late is not None:
        return [f"the step {step.id} brings {ring.late[0]} when {ring.late[1]} is in its way"]
    said = words(ring, on, parts, coming)
    if said not in step.text:
        return [f"{where}, or asks"]
    at = step.text.index(said)
    found: list[str] = []
    own = {one.part: words(one, on, parts, coming) for one in on}
    others = [(n, line) for n, line in enumerate(step.text) if line not in own.values()]
    all_told = {one for one in coming if in_sentence(parts[one]) == name} <= set(own)
    row = {in_sentence(parts[one]) for one in ring.row}
    if all_told and any(
        _puts(line, name) or (_names(line, name) and any(_puts(line, one) for one in row))
        for _, line in others
    ):
        found.append(f"the step {step.id} says twice where {ring.part} goes")
    next_ = in_sentence(parts[ring.next_to])
    if ring.next_to in own:
        puts = [n for n, line in enumerate(step.text) if line == own[ring.next_to] and n != at]
        # Its own line may be missing, or be one for several alike: the first is told of there.
        late = not puts
    else:
        puts = [
            n
            for n, line in others
            if _puts(line, next_) or (_THROUGH.search(line) and _names(line, next_))
        ]
        late = ring.next_to not in coming
    if not late and (not puts or not all((n < at) == (ring.side == "outer") for n in puts)):
        found.append(
            f"the step {step.id} does not put {ring.next_to} on the shaft "
            f"{'before' if ring.side == 'outer' else 'after'} {ring.part}"
        )
    if any(line.startswith("Take ") for line in step.text[:at]):
        found.append(f"the step {step.id} fastens before {ring.part} is on the shaft")
    return found


def _drawn(step: AssemblyStep, ring: Ring, placed: Mapping[str, Placed]) -> list[str]:
    """What is wrong with how two of a row come in: in the order of the words, each by itself."""
    turn = {name: n for n, move in enumerate(step.arrivals) for name in move.instances}
    start = {name: move.start.value for move in step.arrivals for name in move.instances}
    one, other = ring.part, ring.next_to
    found: list[str] = []
    if {one, other} <= set(turn) and (
        turn[one] == turn[other] or (turn[one] > turn[other]) != (ring.side == "outer")
    ):
        found.append(f"the picture of {step.id} brings {one} in another order than its words")
    here, there = (
        placed[name].moved(start.get(name, (0.0, 0.0, 0.0))).bounds for name in (one, other)
    )
    if all(here[0][i] < there[1][i] and here[1][i] > there[0][i] for i in range(3)):
        found.append(f"the picture of {step.id} does not show {one} apart from {other}")
    return found


def faults(guide: Guide, placed: Mapping[str, Placed]) -> tuple[list[str], list[tuple[int, Ring]]]:
    """Where a step leaves out what the shapes show of a shaft; and what each step has on one."""
    kinds = {one.id: one for one in guide.parts}
    parts = {one.id: kinds[one.part] for one in guide.instances}
    there: list[str] = []
    found: list[str] = []
    held: list[tuple[int, Ring]] = []
    for at, step in enumerate(guide.assembly):
        coming = [name for move in step.arrivals for name in move.instances]
        here = [name for name in there if name not in step.aside]
        on = rings(coming, here, placed, parts)
        for ring in on:
            if passes_both(step.text, ring, parts, coming):
                continue
            found += _of_step(step, ring, on, parts, coming)
            new = ring.part in coming
            if ring.side is not None and (new or ring.late is None):
                found += _drawn(step, ring, placed)
            if ring.side is not None and new:
                held.append((at, ring))
        there += coming
    return found, held
