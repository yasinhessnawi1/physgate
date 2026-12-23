"""Where a bought part must stand for what it is joined to: found by its holes, shaft and faces.

A run may place every piece that is made to go on a bought part and leave the part itself out.
The pieces then say where it is: their screw holes lie on its holes, its shaft goes through a hole
that takes it, and its faces lie against theirs. All three are held here at once, for each of the
24 ways a part lies along the axes, and how far they are from meeting is given with the answer.

More than one answer is an answer too: a part that goes on either way round has two. What to do
then is the caller's, and it is never to pick one in silence.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from physgate.build.guide.solids import Matrix, Vec, minus, plus, turned
from physgate.build.guide.writer.catalogue import Mates
from physgate.build.guide.writer.meshes import Hole, dot

#: How far a hole may lie from the one it meets, sideways, and a face from its neighbour, in
#: millimetres: less than a screw's play in its hole on both sides.
MEETS_MM = 0.3
#: How much wider than the shaft a hole is that takes it, in diameter, in millimetres.
SHAFT_PLAY_MM = 0.3
#: The fewest screw holes that say where a part stands.
LEAST_HOLES = 3
_PARALLEL = 0.9999


@dataclass(frozen=True)
class Stand:
    """One way a part stands: its turn, its place, what it is joined to, and how well."""

    turn: Matrix
    at: Vec
    #: The placed pieces whose holes and faces it meets.
    to: tuple[str, ...]
    #: The furthest any of them is from meeting, in millimetres.
    residual: float


def _aside(point: Vec, line: Vec, way: Vec) -> float:
    """How far ``point`` lies from the line through ``line`` along ``way``."""
    there = minus(point, line)
    return math.dist(there, plus((0.0, 0.0, 0.0), way, dot(there, way)))


def _between(ends: Iterable[tuple[float, float]], faces: tuple[float, float]) -> float | None:
    """How far along its way a part goes to lie between the pieces at both its faces.

    ``ends`` are the pieces' ends along that way, seen from the part's middle, and ``faces`` the
    part's own two. None where a piece does not lie clear of the part on either side.
    """
    low, high = faces
    held = list(ends)
    middle = sum(a + b for a, b in held) / 2 / len(held)
    below = [b for a, b in held if (a + b) / 2 < middle]
    above = [a for a, b in held if (a + b) / 2 > middle]
    if not below or not above:
        return None
    return (max(below) + min(above)) / 2 - (low + high) / 2


def stands(
    mates: Mates, holes: Mapping[str, Sequence[Hole]], turns: Iterable[Matrix]
) -> tuple[Stand, ...]:
    """Every way a part with ``mates`` stands among the pieces with ``holes``, the nearest first.

    A way is one only where a hole takes the shaft, enough screw holes lie on the part's own, no
    piece that is screwed on has a hole beside them, and pieces lie against both faces.
    """
    found: list[tuple[int, Stand]] = []
    for by in turns:
        way = turned(by, mates.way)
        along = [
            (name, one)
            for name, held in holes.items()
            for one in held
            if abs(dot(one.way, way)) > _PARALLEL
        ]
        takes = [
            one
            for _, one in along
            if 0 <= 2 * (one.radius - mates.shaft_radius) <= SHAFT_PLAY_MM
        ]  # fmt: skip
        screws = [(n, one) for n, one in along if mates.least <= 2 * one.radius <= mates.most]
        shaft = turned(by, mates.shaft)
        lines = {tuple(round(v, 2) for v in _flat(one.middle, way)): one for one in takes}
        for line in lines.values():
            at = minus(_flat(line.middle, way), _flat(shaft, way))
            stand = _met(mates, by, at, way, screws, takes)
            if stand is not None:
                found.append(stand)
    most = max((count for count, _ in found), default=0)
    best = [one for count, one in found if count == most]
    return tuple(sorted(best, key=lambda one: one.residual))


def _flat(point: Vec, way: Vec) -> Vec:
    return plus(point, way, -dot(point, way))


def _met(
    mates: Mates,
    by: Matrix,
    at: Vec,
    way: Vec,
    screws: Sequence[tuple[str, Hole]],
    takes: Sequence[Hole],
) -> tuple[int, Stand] | None:
    own = [plus(turned(by, one), at) for one in mates.holes]
    off: dict[str, list[float]] = {}
    for name, one in screws:
        off.setdefault(name, []).append(min(_aside(one.middle, line, way) for line in own))
    joined = {name: held for name, held in off.items() if max(held) <= MEETS_MM}
    # A piece with a hole that lies half over one of the part's is not screwed on there, and the
    # place is then not this one.
    count = sum(len(held) for held in joined.values())
    half = [n for n, held in off.items() if n not in joined and min(held) <= mates.least / 2]
    if count < LEAST_HOLES or half:
        return None
    ends = [
        (min(a, b), max(a, b))
        for name, one in screws
        if name in joined
        for a, b in [(dot(one.start, way), dot(one.end, way))]
    ]
    far = _between(ends, mates.faces)
    if far is None:
        return None
    low, high = (far + face for face in mates.faces)
    faces = min(abs(b - low) for _, b in ends), min(abs(a - high) for a, _ in ends)
    if max(faces) > MEETS_MM:
        return None
    there = plus(at, way, far)
    shaft = plus(turned(by, mates.shaft), there)
    beside = [d for one in takes if (d := _aside(one.middle, shaft, way)) <= MEETS_MM]
    residual = max(*faces, *beside, *(max(held) for held in joined.values()))
    return count, Stand(by, there, tuple(sorted(joined)), residual)
