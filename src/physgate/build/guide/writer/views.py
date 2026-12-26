"""How the build is shown: where parts come in from, the camera, the build pulled apart, wires.

All of it is found by search over the placed solids and is a picture only: no part's place comes
from here. The camera is judged by the checker's own test of sight, so a step this finds a camera
for is a step the checker lets through.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass

from physgate.build.guide.check import (
    OVERLAP_MM3,
    TOUCH_MM,
    VIEW_DEGREES,
    eye_of,
    in_picture,
    is_plain,
    is_seen,
    view_faults,
)
from physgate.build.guide.schema import Angle, Camera, Move, Position
from physgate.build.guide.solids import AXES, Bounds, Placed, Vec, bounds_of, minus, overlap, plus
from physgate.build.guide.solids import touches as _touches
from physgate.build.guide.writer.meshes import dot, middle_of, one_long, sides_of
from physgate.build.guide.writer.spaces import length, position

#: The least and the most a part comes in from, in millimetres.
LEAST_START_MM = 18.0
MOST_START_MM = 120.0
#: The places along its way in at which a part is held to the ones that are there.
ON_THE_WAY = 6
#: The cameras tried, the most usual first: angles round the build, and above the ground.
AZIMUTHS = (40, 60, 20, 80, 120, 150, 0, 100, 320, 300, 340, 200, 230, 260, 180, 280)
ELEVATIONS = (22, 38, 8, 55, -15, 72, -40)
#: How much of the picture's half height what it shows may fill.
FILL = 0.85
#: The share of the arriving parts a camera should show before the search is content.
CONTENT = 0.7
#: What is left free between parts when the build is pulled apart, in millimetres.
APART_MM = 8.0
MOST_APART_MM = 600.0
#: The mesh a wire's way is looked for on, and the room it keeps from every solid.
CELL_MM = 4.0
ROOM_MM = 1.2
#: How far a wire goes straight out of what it is fixed to.
OUT_MM = 6.0
MOST_POINTS = 32

Allowed = Callable[[str, str], float]


def _none(_: str, __: str) -> float:
    return OVERLAP_MM3


def _long(way: Vec, by: float) -> Vec:
    return way[0] * by, way[1] * by, way[2] * by


# -- coming in -----------------------------------------------------------------------------------


def _ways(solid: Placed) -> list[Vec]:
    """The ways a part may come in from: out of its own top or foot, then along each axis."""
    own = one_long((solid.turn[0][2], solid.turn[1][2], solid.turn[2][2]))
    ways = [own, _long(own, -1.0)]
    for axis in (AXES[2], AXES[0], AXES[1]):
        ways += [axis, _long(axis, -1.0)]
    kept: list[Vec] = []
    for way in ways:
        if all(dot(way, one) < 0.999 for one in kept):
            kept.append(way)
    return kept


def way_in(name: str, there: Mapping[str, Placed], allowed: Allowed = _none) -> tuple[Vec, bool]:
    """Where ``name`` comes in from, as an offset from its place, and whether the way is free.

    A short way is free too where the part can be brought to its start from the side: a nut goes
    in under a deck, and then up onto its screw.
    """
    solid = there[name]
    short: Vec | None = None
    others = {other: one for other, one in there.items() if other != name}
    best: tuple[float, float, int, Vec] | None = None
    for order, way in enumerate(_ways(solid)):
        size = sum(abs(one) * side for one, side in zip(way, sides_of(solid.bounds), strict=True))
        most_far = min(MOST_START_MM, max(LEAST_START_MM, size + 15))
        into, free = 0.0, 0.0
        for i in range(1, ON_THE_WAY + 1):
            far = most_far * i / ON_THE_WAY
            here = solid.moved(_long(way, far))
            for other, one in others.items():
                most = allowed(name, other)
                shared = overlap(here, one)
                into += shared if shared > most else 0.0
            if into == 0:
                free = far
        # Free all the way is best; then free for a good part of it, and stopping short; then
        # whatever runs through the least.
        if free >= LEAST_START_MM:
            found = (0.0, free - most_far, order, _long(way, free))
        else:
            found = (round(into, 1), 0.0, order, _long(way, most_far))
            if short is None and free > 0:
                start = _long(way, free)
                if _leaves(solid.moved(start), name, way, others, allowed):
                    short = start
        if best is None or (found[0], -found[1], order) < (best[0], -best[1], best[2]):
            best = found
        if free == most_far:
            break
    if best is None:
        msg = "a part has no way to come in"
        raise ValueError(msg)
    if best[0] > 0 and short is not None:
        return short, True
    return best[3], best[0] == 0


def _leaves(
    here: Placed, name: str, way: Vec, others: Mapping[str, Placed], allowed: Allowed
) -> bool:
    """Whether a part that stands clear of its place can be taken out to one side from there."""
    sides = [_long(axis, sign) for axis in AXES for sign in (1.0, -1.0)]
    for side in sides:
        if abs(dot(side, way)) > 0.001:  # noqa: PLR2004
            continue
        size = sum(abs(one) * wide for one, wide in zip(side, sides_of(here.bounds), strict=True))
        far = max(LEAST_START_MM, size + 15)
        steps = [here.moved(_long(side, far * i / ON_THE_WAY)) for i in range(1, ON_THE_WAY + 1)]
        if all(
            overlap(moved, one) <= allowed(name, other)
            for moved in steps
            for other, one in others.items()
        ):
            return True
    return False


def moves_in(
    order: Sequence[str],
    before: Mapping[str, Placed],
    solids: Mapping[str, Placed],
    kinds: Mapping[str, str],
    allowed: Allowed = _none,
) -> tuple[tuple[Move, ...], tuple[str, ...]]:
    """How the parts of one step come in, and which have no free way in.

    They come in their order. Where that shuts one of them out, those that are shut out come
    first, as long as fewer are then: a mount that closes over a motor comes after it.
    """
    best = _in_order(order, before, solids, kinds, allowed)
    tried = list(order)
    for _ in order:
        shut = best[1]
        turned = sorted(tried, key=lambda one: one not in shut)
        if not shut or turned == tried:
            break
        found = _in_order(turned, before, solids, kinds, allowed)
        if len(found[1]) >= len(shut):
            break
        best, tried = found, turned
    return best


def body_in(
    names: Sequence[str],
    there: Mapping[str, Placed],
    solids: Mapping[str, Placed],
    allowed: Allowed = _none,
) -> Move:
    """How parts that are together already come in as one: the way on which they meet the least."""
    low, high = bounds_of(p for name in names for p in solids[name].bounds)
    others = {name: one for name, one in there.items() if name not in names}
    best: tuple[float, int, Vec] | None = None
    ways = list(dict.fromkeys(way for name in names for way in _ways(solids[name])))
    for order, way in enumerate(ways):
        size = sum(abs(one) * (b - a) for one, a, b in zip(way, low, high, strict=True))
        far = min(MOST_START_MM, max(LEAST_START_MM, size + 15))
        into = 0.0
        for i in range(1, ON_THE_WAY + 1):
            by = _long(way, far * i / ON_THE_WAY)
            for name in names:
                here = solids[name].moved(by)
                for other, one in others.items():
                    shared = overlap(here, one)
                    into += shared if shared > allowed(name, other) else 0.0
        if best is None or (round(into, 1), order) < best[:2]:
            best = (round(into, 1), order, _long(way, far))
        if into == 0:
            break
    if best is None:
        msg = "no parts are to come in"
        raise ValueError(msg)
    x, y, z = best[2]
    return Move(instances=tuple(names), start=position((round(x, 1), round(y, 1), round(z, 1))))


def _in_order(
    order: Sequence[str],
    before: Mapping[str, Placed],
    solids: Mapping[str, Placed],
    kinds: Mapping[str, str],
    allowed: Allowed,
) -> tuple[tuple[Move, ...], tuple[str, ...]]:
    """How the parts come in, in just this order, and which have no free way in."""
    there = dict(before)
    held: list[tuple[str, tuple[float, float, float], list[str]]] = []
    blocked: list[str] = []
    for name in order:
        there[name] = solids[name]
        start, free = way_in(name, there, allowed)
        if not free:
            blocked.append(name)
        start = (round(start[0], 1), round(start[1], 1), round(start[2], 1))
        same = next((one for one in held if one[:2] == (kinds[name], start)), None)
        if same is None:
            held.append((kinds[name], start, [name]))
        else:
            same[2].append(name)
    return (
        tuple(Move(instances=tuple(names), start=position(start)) for _, start, names in held),
        tuple(blocked),
    )


# -- the camera ----------------------------------------------------------------------------------


def _camera(target: Vec, azimuth: float, elevation: float, far: float) -> Camera:
    return Camera(
        target=position([round(v, 1) for v in target]),
        azimuth=Angle(value=azimuth, unit="deg"),
        elevation=Angle(value=elevation, unit="deg"),
        distance=length(round(far)),
    )


def _corners(bounds: Bounds) -> Iterator[Vec]:
    low, high = bounds
    for x in (low[0], high[0]):
        for y in (low[1], high[1]):
            for z in (low[2], high[2]):
                yield x, y, z


def camera_of(
    step: str,
    moves: Sequence[Move],
    shown: Mapping[str, Placed],
    kinds: Mapping[str, str],
    also: Sequence[Move] = (),
    small: Sequence[str] = (),
) -> tuple[Camera, bool]:
    """A camera that shows what comes in, by the checker's own test, and whether it does.

    ``shown`` is every solid of the picture in its place, what comes in included. ``also`` are the
    parts of earlier steps that move into their place in this one, and ``small`` those of the step
    that have to be plain to see where they wait.
    """
    coming = dict(shown)
    arriving: dict[str, list[str]] = {}
    for move in moves:
        for name in move.instances:
            coming[name] = shown[name].moved(move.start.value)
            arriving.setdefault(kinds[name], []).append(name)
    names = [name for held in arriving.values() for name in held]
    for move in also:
        for name in move.instances:
            coming[name] = shown[name].moved(move.start.value)
            names.append(name)
    if not names:
        names = list(shown)
    points = [p for name in names for one in (shown, coming) for p in _corners(one[name].bounds)]
    focus = bounds_of(points)
    # Some of what is there already is shown round it, so that one sees where it goes.
    whole = bounds_of(p for one in shown.values() for p in _corners(one.bounds))
    around = max(math.dist(*focus) / 2, 0.3 * math.dist(*whole))
    far = max(60.0, around / math.tan(math.radians(VIEW_DEGREES / 2)) / FILL)
    target = middle_of(focus)
    best: tuple[int, float, Camera] | None = None
    for elevation in ELEVATIONS:
        for azimuth in AZIMUTHS:
            camera = _camera(target, azimuth, elevation, far)
            faults = view_faults(step, camera, arriving, shown, coming)
            faults += [name for name in small if not is_plain(name, camera, coming)]
            if best is not None and len(faults) > best[0]:
                continue
            eye = eye_of(camera)
            seen = sum(
                in_picture(camera, eye, middle_of(shown[name].bounds))
                and (is_seen(name, eye, shown))
                for name in names
            ) / len(names)  # fmt: skip
            if best is None or (len(faults), -seen) < (best[0], -best[1]):
                best = (len(faults), seen, camera)
            if not faults and seen >= CONTENT:
                return camera, True
        if best is not None and not best[0] and best[1] >= CONTENT / 2:
            break
    if best is None:
        msg = "there is no camera to try"
        raise ValueError(msg)
    return best[2], best[0] == 0


# -- pulled apart --------------------------------------------------------------------------------


def pulled_apart(
    steps: Sequence[Sequence[Move]], solids: Mapping[str, Placed]
) -> dict[str, Position]:
    """How far each part goes when the build is pulled apart.

    Each goes with the part it sits on, and from there back the way it came in, until it is clear
    of every part that came before it. The parts themselves are kept apart, and not the boxes
    round them: under a tall arm there is room, and what is sent past the arm's top is too far
    away to be seen with the rest.
    """
    gone: dict[str, Vec] = {}
    there: list[Placed] = []
    for moves in steps:
        for move in moves:
            way = one_long(move.start.value)
            for name in move.instances:
                solid = solids[name]
                sits = [one for one in gone if _touches(solid, solids[one], TOUCH_MM)]
                under = min(
                    sits, key=lambda one: math.prod(sides_of(solids[one].bounds)), default=None
                )
                base = (0.0, 0.0, 0.0) if under is None else gone[under]
                far = 0.0
                while far < MOST_APART_MM:
                    by = plus(base, way, far)
                    moved = solid.moved(by)
                    if not any(_touches(moved, one, APART_MM) for one in there):
                        break
                    far += 5.0
                gone[name] = by
                there.append(moved)
    return {name: position([round(v, 1) for v in by]) for name, by in gone.items()}


# -- wires ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class End:
    """Where a wire is fixed, and the way it leaves."""

    at: Vec
    way: Vec


Cell = tuple[int, int, int]


class Room:
    """The room round the placed solids, in cells: which a wire may go through."""

    def __init__(self, solids: Iterable[Placed]) -> None:
        """Mark every cell whose middle a solid comes near."""
        self._solids = list(solids)
        low, high = bounds_of(p for one in self._solids for p in one.bounds)
        self._low = minus(low, (25.0, 25.0, 25.0))
        self._most = tuple(math.ceil((high[i] - low[i] + 50) / CELL_MM) for i in range(3))
        self._full: set[Cell] = set()
        for solid in self._solids:
            self._fill(solid)

    def cell(self, at: Vec) -> Cell:
        """The cell ``at`` lies in."""
        x, y, z = (math.floor((at[i] - self._low[i]) / CELL_MM) for i in range(3))
        return x, y, z

    def middle(self, cell: Cell) -> Vec:
        """The middle of a cell."""
        x, y, z = (self._low[i] + (cell[i] + 0.5) * CELL_MM for i in range(3))
        return x, y, z

    def _fill(self, solid: Placed) -> None:
        # Thin plates pass between the middles of two cells, so each is looked at along each axis.
        first, last = (self.cell(one) for one in solid.bounds)
        for axis in range(3):
            u, v = (axis + 1) % 3, (axis + 2) % 3
            for i in range(first[u], last[u] + 1):
                for j in range(first[v], last[v] + 1):
                    cell = [0, 0, 0]
                    cell[u], cell[v] = i, j
                    origin = list(self.middle((cell[0], cell[1], cell[2])))
                    origin[axis] = 0.0
                    spans = solid.spans((origin[0], origin[1], origin[2]), AXES[axis])
                    for start, end in spans:
                        a = math.floor((start - ROOM_MM - self._low[axis]) / CELL_MM)
                        b = math.floor((end + ROOM_MM - self._low[axis]) / CELL_MM)
                        for k in range(a, b + 1):
                            cell[axis] = k
                            self._full.add((cell[0], cell[1], cell[2]))

    def free(self, cell: Cell) -> bool:
        """Whether a wire may go through ``cell``."""
        return cell not in self._full and all(
            0 <= one < most for one, most in zip(cell, self._most, strict=True)
        )

    def open_line(self, a: Vec, b: Vec) -> bool:
        """Whether the straight line from ``a`` to ``b`` stays clear of every solid."""
        size = math.dist(a, b)
        if size < 1e-9:
            return True
        along = one_long(minus(b, a))
        return not any(
            start < size and end > 0
            for solid in self._solids
            if solid.met(a, along)
            for start, end in solid.spans(a, along)
        )

    def way(self, start: Vec, end: Vec) -> list[Vec] | None:
        """The shortest way from cell to cell between two points, or none."""
        first, last = self._near(self.cell(start)), self._near(self.cell(end))
        if first is None or last is None:
            return None
        waiting: list[tuple[float, float, Cell]] = [(0.0, 0.0, first)]
        came: dict[Cell, Cell | None] = {first: None}
        cost: dict[Cell, float] = {first: 0.0}
        while waiting:
            _, so_far, here = heapq.heappop(waiting)
            if here == last:
                break
            if so_far > cost[here]:
                continue
            for step in _STEPS:
                there = (here[0] + step[0], here[1] + step[1], here[2] + step[2])
                if not self.free(there):
                    continue
                new = so_far + math.hypot(*step)
                if new < cost.get(there, math.inf):
                    cost[there] = new
                    came[there] = here
                    heapq.heappush(waiting, (new + math.dist(there, last), new, there))
        if last not in came:
            return None
        path: list[Vec] = []
        at: Cell | None = last
        while at is not None:
            path.append(self.middle(at))
            at = came[at]
        return path[::-1]

    def _near(self, cell: Cell) -> Cell | None:
        """The free cell nearest to ``cell``: an end lies against a solid, and so in a full one."""
        reach = range(-4, 5)
        found = [
            (abs(x) + abs(y) + abs(z), (cell[0] + x, cell[1] + y, cell[2] + z))
            for x in reach
            for y in reach
            for z in reach
        ]
        return next((one for _, one in sorted(found) if self.free(one)), None)


_STEPS = tuple(
    (x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)
)


def cable_between(room: Room, start: End, end: End) -> tuple[Position, ...] | None:
    """The points a wire goes through from one end to the other, clear of every solid; or none.

    It leaves each end straight out of it. Between them it is pulled as straight as the solids let
    it be.
    """
    out, back = (plus(one.at, one_long(one.way), OUT_MM) for one in (start, end))
    way = room.way(out, back)
    if way is None:
        return None
    points = [out, *way, back]
    kept = [points[0]]
    at = 0
    while at < len(points) - 1:
        far = len(points) - 1
        while far > at + 1 and not room.open_line(points[at], points[far]):
            far -= 1
        kept.append(points[far])
        at = far
    legs = zip(kept, kept[1:], strict=False)
    if len(kept) + 2 > MOST_POINTS or not all(room.open_line(a, b) for a, b in legs):
        return None
    return tuple(position([round(v, 2) for v in p]) for p in (start.at, *kept, end.at))
