"""How two placed parts lie to each other: one on the other, round it, in it or through it.

Asked of the solids themselves, and never of the boxes round them. A plate with a mast is as high
as its mast, and what lies on the plate still lies on it; a bracket is wide on one side of the hole
its shaft goes through. So each question is asked where the two meet: with upright lines through
both, and in slices across the one that goes through the other.

An answer is yes, no, or none where the shapes decide neither.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from physgate.build.guide.check import TOUCH_MM
from physgate.build.guide.solids import AXES, Bounds, Placed, Vec, shared_box, touches
from physgate.build.guide.writer.meshes import sides_of

#: How far one part must reach into another for it to go into, onto or through it.
INTO_MM = 0.5
#: How far apart the upright lines are, and the most of them along one side.
_STEP_MM = 0.5
_MOST_LINES = 60
#: The least face that carries a part, in square millimetres: less is the arithmetic of an edge.
_LEAST_MM2 = 1.0
#: How many times as much must speak for one answer as for the other.
_CLEARLY = 3
#: In how many directions one part is looked for round another.
_AROUND = 8
#: Into how many slices the stretch is cut where both are, at least and at most. One in each
#: millimetre finds a hole in a thin sheet.
_SLICES, _MOST_SLICES = 12, 40
#: How many lines across a part find how far it reaches in a slice, at least.
_CUTS = 6
#: How much further the outer one must reach, so that two that end alike are not one in the other.
_FURTHER_MM = 0.05
#: How near the wall of a hole lies to what goes through it.
_WALL_MM = 2.0


def _facing(one: Placed, other: Placed) -> tuple[float, float]:
    """The faces on which ``one`` lies over ``other`` and under it, in square millimetres."""
    low = [max(one.bounds[0][i], other.bounds[0][i]) for i in (0, 1)]
    high = [min(one.bounds[1][i], other.bounds[1][i]) for i in (0, 1)]
    if any(b <= a for a, b in zip(low, high, strict=True)):
        return 0.0, 0.0
    many = [
        min(_MOST_LINES, max(4, math.ceil((b - a) / _STEP_MM)))
        for a, b in zip(low, high, strict=True)
    ]
    over = under = 0
    for i in range(many[0]):
        for j in range(many[1]):
            # A little off a regular grid, so that no line runs along a face or an edge.
            x = low[0] + (high[0] - low[0]) * (i + 0.4871) / many[0]
            y = low[1] + (high[1] - low[1]) * (j + 0.5233) / many[1]
            ours = one.spans((x, y, 0.0), AXES[2])
            theirs = other.spans((x, y, 0.0), AXES[2]) if ours else []
            over += any(abs(a[0] - b[1]) <= TOUCH_MM for a in ours for b in theirs)
            under += any(abs(a[1] - b[0]) <= TOUCH_MM for a in ours for b in theirs)
    each = (high[0] - low[0]) * (high[1] - low[1]) / (many[0] * many[1])
    return over * each, under * each


def lies_on(one: Placed, other: Placed) -> bool | None:
    """Whether ``one`` rests on a face of ``other``, whatever else of either is higher.

    None where it lies over and under it alike, as in a groove, or meets it on no more than an
    edge.
    """
    over, under = _facing(one, other)
    if over == under == 0.0:
        return False
    if over >= _LEAST_MM2 and over >= _CLEARLY * under:
        return True
    if under >= _LEAST_MM2 and under >= _CLEARLY * over:
        return False
    return None


def reaches_into(one: Placed, other: Placed) -> bool:
    """Whether two parts take up the same stretch in every direction, and touch."""
    box = shared_box(one, other)
    return box is not None and min(sides_of(box)) >= INTO_MM and touches(one, other, TOUCH_MM)


def _middle(solid: Placed, axis: int, at: float) -> Vec | None:
    """The middle of a part's slice at ``at`` along ``axis``; none where it is not there."""
    middle = [0.0, 0.0, 0.0]
    middle[axis] = at
    low, high = solid.bounds
    for across in (one for one in range(3) if one != axis):
        third = 3 - axis - across
        lines = max(_CUTS, math.ceil(high[third] - low[third]))
        ends: list[float] = []
        for n in range(lines):
            start = [0.0, 0.0, 0.0]
            start[axis] = at
            start[third] = low[third] + (high[third] - low[third]) * (n + 0.5) / lines
            spans = solid.spans((start[0], start[1], start[2]), AXES[across])
            ends += [end for span in spans for end in span]
        if not ends:
            return None
        middle[across] = (min(ends) + max(ends)) / 2
    return middle[0], middle[1], middle[2]


def _ways(axis: int) -> list[Vec]:
    """The directions round ``axis``."""
    first, second = (one for one in range(3) if one != axis)
    found: list[Vec] = []
    for n in range(_AROUND):
        way = [0.0, 0.0, 0.0]
        way[first] = math.cos(2 * math.pi * n / _AROUND)
        way[second] = math.sin(2 * math.pi * n / _AROUND)
        found.append((way[0], way[1], way[2]))
    return found


def _end(solid: Placed, start: Vec, way: Vec) -> float:
    """How far a part reaches along ``way``; nothing where it is not met."""
    return max((end for _, end in solid.spans(start, way)), default=0.0)


def _wall(outer: Placed, start: Vec, way: Vec, reach: float) -> bool:
    """Whether ``outer`` has a wall just past ``reach`` along ``way``."""
    return any(
        end >= reach + _FURTHER_MM and begin <= reach + _WALL_MM
        for begin, end in outer.spans(start, way)
    )


def _sides_met(outer: Placed, inner: Placed, axis: int, at: float) -> int:
    """On how many sides of ``inner`` a wall of ``outer`` is, in one slice."""
    middle = _middle(inner, axis, at)
    if middle is None:
        return 0
    met = 0
    for way in _ways(axis):
        reach = _end(inner, middle, way)
        if reach <= 0:
            return 0
        met += _wall(outer, middle, way, reach)
    return met


def _rings(outer: Placed, inner: Placed, axis: int, at: float) -> bool:
    """Whether ``outer`` closely surrounds ``inner`` in one slice."""
    return _sides_met(outer, inner, axis, at) == _AROUND


def _slices(box: Bounds, axis: int) -> list[float]:
    low, high = box[0][axis], box[1][axis]
    many = min(_MOST_SLICES, max(_SLICES, math.ceil(high - low)))
    return [low + (high - low) * (n + 0.5) / many for n in range(many)]


def goes_round(one: Placed, other: Placed) -> bool | None:
    """Whether ``one`` goes round ``other`` where both are, or ``other`` round it.

    None where neither does, or where each does as often: a slice at the edge of a part may have
    no more than a sliver of it, which anything goes round.
    """
    box = shared_box(one, other)
    if box is None:
        return None
    ours = theirs = 0
    for axis in range(3):
        for at in _slices(box, axis):
            ours += _rings(one, other, axis, at)
            theirs += _rings(other, one, axis, at)
    if ours == theirs or min(ours, theirs) * _CLEARLY > max(ours, theirs):
        return None
    return ours > theirs


def _walled(outer: Placed, inner: Placed, axis: int, end: int) -> bool:
    """Whether ``outer`` goes on past one end of ``inner``: its hole does, or has a bottom."""
    out = 1 if end else -1
    last = inner.bounds[end][axis]
    middle = _middle(inner, axis, last - out * INTO_MM)
    if middle is None:
        return True
    reach = [_end(inner, middle, way) for way in _ways(axis)]
    past = [*middle]
    past[axis] = last + out * (TOUCH_MM + _FURTHER_MM)
    start = past[0], past[1], past[2]
    if any(low <= 0 <= high for low, high in outer.spans(start, AXES[axis])):
        return True
    return all(
        any(high > 0 and low <= far + _WALL_MM for low, high in outer.spans(start, way))
        for way, far in zip(_ways(axis), reach, strict=True)
    )


def goes_through(one: Placed, other: Placed) -> bool | None:
    """Whether ``one`` goes through a hole of ``other`` and is out of it, or level, at both ends.

    None where it does so in a slot that is open on a side.
    """
    box = shared_box(one, other)
    if box is None or not reaches_into(one, other):
        return False
    open_sided = False
    for axis in range(3):
        most = max((_sides_met(other, one, axis, at) for at in _slices(box, axis)), default=0)
        if most <= _AROUND / 2 or _walled(other, one, axis, 0) or _walled(other, one, axis, 1):
            continue
        if most == _AROUND:
            return True
        open_sided = True
    return None if open_sided else False


#: How far apart the slices are in which a shaft is looked at, and the most of them.
_THIN_MM, _MOST_THIN = 0.5, 160


def closed_round(shaft: Placed, one: Placed) -> tuple[tuple[float, float], ...]:
    """The stretches of ``shaft`` that ``one`` closes round, measured along it."""
    sides = sides_of(shaft.bounds)
    axis = max(range(3), key=lambda at: sides[at])
    box = shared_box(shaft, one)
    if box is None:
        return ()
    low, high = box[0][axis], box[1][axis]
    many = min(_MOST_THIN, max(_SLICES, math.ceil((high - low) / _THIN_MM)))
    step = (high - low) / many
    runs: list[tuple[float, float]] = []
    for n in range(many):
        at = low + step * (n + 0.5)
        if not _rings(one, shaft, axis, at):
            continue
        if runs and at - runs[-1][1] <= 1.5 * step:
            runs[-1] = (runs[-1][0], at)
        else:
            runs.append((at, at))
    return tuple(runs)


def along(stretches: Mapping[str, Sequence[tuple[float, float]]]) -> tuple[str, ...]:
    """What closes round a shaft, by name, from one end of it to the other.

    A part with two sides, as a fork with something between them, is there twice. One with a hole
    across, as a collar with its set screw, is there once.
    """
    found = [(start + end, name) for name, held in stretches.items() for start, end in held]
    row: list[str] = []
    for _, name in sorted(found):
        if not row or row[-1] != name:
            row.append(name)
    return tuple(row)


def as_seen(one: str, other: str, solids: Sequence[Placed]) -> str:
    """How part ``one`` does lie to part ``other``, for the reader of a refusal."""
    ours, theirs = solids
    if not touches(ours, theirs, TOUCH_MM):
        return f"{one} and {other} do not touch"
    if reaches_into(ours, theirs):
        if goes_through(ours, theirs):
            return f"{one} goes through {other}"
        if goes_through(theirs, ours):
            return f"{one} goes round {other}, which goes through it"
        is_round = goes_round(ours, theirs)
        if lies_on(ours, theirs) is None and is_round is not None:
            return f"{one} goes {'round' if is_round else 'into'} {other}"
    if lies_on(ours, theirs):
        return f"{one} lies on {other}"
    if lies_on(theirs, ours):
        return f"{one} lies under {other}"
    return f"{one} touches {other} from the side"
