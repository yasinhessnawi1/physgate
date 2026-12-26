"""What sits on a shaft beside something larger: on which side of it, and so which goes on first.

A collar against a wheel is told in no words that help: it may sit on either side of the wheel, and
only on one of them can it still go on once the wheel is there. The placed shapes show both, and
this module reads them with lines along the shaft: what of the one lies in the way of the other as
it slides. So it finds the end of the shaft that is free, and the side of the larger part from
which the smaller one comes. Where the lines do not show that, nothing is guessed: the step asks.

The sentences are here too, whole, for the writer to take and the checker to ask for.
"""

from __future__ import annotations

import math
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from physgate.build.guide.said import in_sentence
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
    """A small part that sits on a shaft against a larger one."""

    part: str
    beside: str
    shaft: str
    axis: int
    #: Towards which end of the axis both leave the shaft; 0 where that is not known.
    way: int
    #: Where it sits: between the larger part and the free end, or behind it. None: not known.
    side: Side | None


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
    """What this step puts on a shaft against something larger that is on it by the step's end.

    ``coming`` are the placed parts the step brings and ``there`` those of the steps before it, and
    ``parts`` what each of them is. A fastener is told of with its joint.
    """
    solid = [one for one in (*there, *coming) if parts[one].role != "fastener"]
    ours = set(coming)
    found: list[Ring] = []
    for one in solid:
        if one not in ours:
            continue
        for other in solid:
            pair = solids[one], solids[other]
            if other == one or parts[one].id == parts[other].id:
                continue
            if (_size(pair[0]), one) > (_size(pair[1]), other) or not touches(*pair, TOUCH_MM):
                continue
            ring = _ring(one, other, solid, {name: solids[name] for name in solid}, set(there))
            if ring is not None:
                found.append(ring)
    return tuple(found)


def _ring(
    one: str, other: str, solid: Sequence[str], solids: Mapping[str, Placed], before: set[str]
) -> Ring | None:
    low, high = solids[one].bounds
    centre = ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2)
    for shaft in solid:
        if shaft in (one, other) or not touches(solids[one], solids[shaft], _WALL_MM):
            continue
        if shaft not in before and other in before:
            # Here the shaft goes into what is there, and the larger one onto no shaft.
            continue
        for axis in range(3):
            if not all(
                _on_shaft(solids[name], solids[shaft], axis, centre) for name in (one, other)
            ):
                continue
            free = _free(in_the_way(solids[one], solids[other], axis, (math.inf, math.inf)))
            if free == (True, True):
                # It slides through the larger one either way: it has no side of it.
                return None
            # What else the step brings is not in the way yet: it comes when these are on.
            rest = {
                name: solids[name]
                for name in solid
                if name in (other, shaft) or (name in before and name != one)
            }
            way, from_ = _free_end(other, shaft, axis, rest), _only(free)
            side: Side | None = None
            if way and from_:
                side = "outer" if way == from_ else "inner"
            return Ring(one, other, shaft, axis, way, side)
    return None


# -- the words -----------------------------------------------------------------------------------


def words(ring: Ring, on: Sequence[Ring], parts: Mapping[str, Part], coming: Iterable[str]) -> str:
    """Where the small part goes and when, or the question.

    ``on`` is all that the step puts beside something on a shaft, and ``coming`` all it brings.
    """
    name, other = in_sentence(parts[ring.part]), in_sentence(parts[ring.beside])
    if ring.side is None:
        return (
            f"Stop here. {ASK} on which side of the {other} the {name} goes, and which of the two "
            f"goes onto the shaft first, {FIRST}: the design\u2019s shapes do not show it."
        )
    alike = [
        one
        for one in on
        if one.side == ring.side
        and in_sentence(parts[one.part]) == name
        and in_sentence(parts[one.beside]) == other
    ]
    when, where = _SAID[ring.side]
    if len(alike) > 1 and len({one.shaft for one in alike}) == len(alike):
        return f"Put one {name} onto each shaft {when} its {other}: {where.format(other=other)}."
    of_name = sum(in_sentence(parts[one]) == name for one in coming)
    which = f"the {name}" if of_name == 1 else f"one {name}"
    return f"Put {which} onto the shaft {when} the {other}: {where.format(other=other)}."


_SAID: Mapping[Side, tuple[str, str]] = {
    "outer": ("after", "it sits on the outer side of the {other}, where the shaft ends"),
    "inner": ("before", "it sits on the inner side of the {other}, away from the end of the shaft"),
}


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
    """What is wrong with the words of a step on one small part of a shaft."""
    one, other = (in_sentence(parts[name]) for name in (ring.part, ring.beside))
    where = f"the step {step.id} does not say on which side of {ring.beside} {ring.part} goes"
    if words(replace(ring, side=None), on, parts, coming) in step.text:
        return [] if step.stops else [f"{where}, and does not stop to ask"]
    late = ring.beside not in coming
    if ring.side == "inner" and late:
        return [f"the step {step.id} brings {ring.part} when {ring.beside} is in its way"]
    said = words(ring, on, parts, coming)
    if said not in step.text:
        return [f"{where}, or asks"]
    at = step.text.index(said)
    found: list[str] = []
    ours = {words(one, on, parts, coming) for one in on}
    others = [(n, line) for n, line in enumerate(step.text) if line not in ours]
    all_told = {name for name in coming if in_sentence(parts[name]) == one} <= {
        one.part for one in on
    }
    if all_told and any(
        _puts(line, one) or (_puts(line, other) and _names(line, one)) for _, line in others
    ):
        found.append(f"the step {step.id} says twice where {ring.part} goes")
    puts = [
        n
        for n, line in others
        if _puts(line, other) or (_THROUGH.search(line) and _names(line, other))
    ]
    if not late and (not puts or not all((n < at) == (ring.side == "outer") for n in puts)):
        found.append(
            f"the step {step.id} does not put {ring.beside} on the shaft "
            f"{'before' if ring.side == 'outer' else 'after'} {ring.part}"
        )
    if any(line.startswith("Take ") for line in step.text[:at]):
        found.append(f"the step {step.id} fastens before {ring.part} is on the shaft")
    return found


def _drawn(step: AssemblyStep, ring: Ring, placed: Mapping[str, Placed]) -> list[str]:
    """What is wrong with how the two come in: in the order of the words, each by itself."""
    turn = {name: n for n, move in enumerate(step.arrivals) for name in move.instances}
    start = {name: move.start.value for move in step.arrivals for name in move.instances}
    found: list[str] = []
    if ring.beside in turn and (
        turn[ring.part] == turn[ring.beside]
        or (turn[ring.part] > turn[ring.beside]) != (ring.side == "outer")
    ):
        found.append(f"the picture of {step.id} brings {ring.part} in another order than its words")
    here = placed[ring.part].moved(start[ring.part]).bounds
    there = placed[ring.beside].moved(start.get(ring.beside, (0.0, 0.0, 0.0))).bounds
    if all(here[0][i] < there[1][i] and here[1][i] > there[0][i] for i in range(3)):
        found.append(f"the picture of {step.id} does not show {ring.part} apart from {ring.beside}")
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
            if ring.side is not None:
                found += _drawn(step, ring, placed)
                held.append((at, ring))
        there += coming
    return found, held
