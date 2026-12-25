"""The solids of an assembly record, where each is in every pose, and what two of them measure.

Each piece becomes one body. Each fastener becomes several, a head, a shank, a nut and washers,
drawn from :mod:`fastener_table` and never by a role, and kept apart so that what is said of a
screw's thread can never be said of its head.

Some bodies are known only roughly, and carry two solids: the ``outer`` one, all the space the part
may take, and the ``inner`` one, space it certainly fills (none, where nothing is certain):

- an envelope, which has no inner solid: how deep an overlap reaches into it is held to its stated
  uncertainty instead (:func:`depth`);
- a button head, the cylinder around it and the cone inside it: the source gives its width and
  height and not its curve, which bulges outside that cone;
- a nut, its height at the largest and at the least; and where the record does not say which way
  its flats face, the cylinder through its corners and the one inside its flats.

Everything here is in millimetres. This file runs on the tool environment's interpreter and imports
nothing of the harness; the kernel is imported only inside the functions that build or measure.
"""

from __future__ import annotations

import math
import os
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fastener_table  # noqa: E402
from assembly_numbers import (  # noqa: E402
    AGREEMENT,
    AGREEMENT_MM3,
    GROWN,
    GROWN_MM3,
    LINES,
    NOISE_MM,
    PLACES,
    PLACES_ON_A_FACE,
    SHARED_MM3,
    SIZE_MM,
    THIN_MM,
    WAYS,
)
from assembly_record import AXES, Envelope, Fastener, Joint, Piece, Pose, Vec  # noqa: E402
from result_file import HelperRefusedError  # noqa: E402

HEAD, SHANK, NUT, PIECE = "head", "shank", "nut", "piece"
HEAD_WASHER, NUT_WASHER = "washer under the head", "washer under the nut"
HEX = 6


@dataclass(frozen=True)
class Body:
    """One solid of the assembly, as it stands with every joint at zero.

    ``bigger`` and ``smaller`` say how far, in mm, the part's surface may lie outside and inside
    the outer solid; ``rough`` says why, and is empty for a body that is known exactly. An
    ``envelope`` has its middle and the ways ``across`` it, each with half its size that way; a
    round one has its axis alone there, and its ``radius``.
    """

    id: str
    owner: str
    part: str
    outer: Any
    inner: Any
    moves_with: str | None
    bigger: float = 0.0
    smaller: float = 0.0
    rough: str = ""
    envelope: str = ""
    middle: Vec = (0.0, 0.0, 0.0)
    across: tuple[tuple[Vec, float], ...] = ()
    radius: float = 0.0


@dataclass
class Finding:
    """One thing to look at: which check found it, about what, in which poses, in plain words.

    A note has a ``kind`` too: notes of one kind are told together where there are many.
    """

    check: str
    about: tuple[str, ...]
    text: str
    poses: list[str] = field(default_factory=list)
    numbers: dict[str, Any] = field(default_factory=dict)
    kind: str = ""


class KernelRefusedError(Exception):
    """The kernel could not measure two solids, or measured them two ways that disagree."""


class NotReachedError(Exception):
    """The check has done as much as its bound lets it."""


#: How long a check works before it says again, beside its report, that it is still at it.
TELL_EVERY_S = 15.0


class Work:
    """How much a check has done of what it may: counted where it is done, before it is done.

    What takes the kernel long is a measurement: a solid placed, two of them intersected, cut or
    measured between, with the few cuts that one question about them takes. A line, a circle or a
    ball through a solid takes it less, and to look at a pair of bodies, or at a pair in a pose,
    takes no kernel at all.

    What is counted is also what a waiting person is told of now and then, on the standard error.
    """

    def __init__(
        self,
        measurements: float,
        looks: float,
        lines: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Nothing is done yet, and no more may be than the three limits."""
        self.stage = "the start"
        self._clock, self._told = clock, clock()
        self._most = {"measurements": measurements, "looks at a pair": looks, "lines": lines}
        self.done = dict.fromkeys(self._most, 0)

    def _count(self, what: str, times: int) -> None:
        if self.done[what] + times > self._most[what]:
            raise NotReachedError(f"{self._most[what]:g} {what}")
        self.done[what] += times
        if self._clock() - self._told >= TELL_EVERY_S:
            self._told = self._clock()
            done = self.done["measurements"]
            text = f"Still checking: {self.stage}. {done} solids placed or measured so far."
            print(text, file=sys.stderr, flush=True)

    def measure(self, times: int = 1) -> None:
        """Count what the kernel is about to place or measure.

        Raises:
            NotReachedError: that is more than the limit.
        """
        self._count("measurements", times)

    def look(self, times: int = 1) -> None:
        """Count the pairs, or the poses of one, that are about to be looked at.

        Raises:
            NotReachedError: that is more than the limit.
        """
        self._count("looks at a pair", times)

    def line(self, times: int = 1) -> None:
        """Count the lines, circles or balls about to be laid through a solid.

        Raises:
            NotReachedError: that is more than the limit.
        """
        self._count("lines", times)


def asked[T](call: Callable[..., T], *given: Any) -> T:  # noqa: ANN401 - whatever the call takes
    """What ``call`` answers, where the kernel may fail anywhere in it.

    Raises:
        KernelRefusedError: the kernel failed, in whatever kind of its own.
    """
    try:
        return call(*given)
    except (KernelRefusedError, NotReachedError, HelperRefusedError):
        raise
    except Exception as exc:  # the kernel raises kinds of its own, none of them documented
        raise KernelRefusedError(f"the kernel failed ({type(exc).__name__}: {exc})") from exc


# ---- building -----------------------------------------------------------------------------------


def along(origin: Vec, axis: Vec, across: Vec | None = None) -> Any:  # noqa: ANN401 - the kernel's
    """The place whose origin is ``origin`` and whose z runs along ``axis``."""
    from build123d import Location, Plane

    return Location(Plane(origin=origin, z_dir=axis, x_dir=across))


def rod(diameter: float, start: float, end: float) -> Any:  # noqa: ANN401 - the kernel's
    """A cylinder on the z axis from ``start`` to ``end``."""
    from build123d import Align, Cylinder, Pos

    low = (Align.CENTER, Align.CENTER, Align.MIN)
    return Pos(0, 0, start) * Cylinder(diameter / 2, end - start, align=low)


def ring(outer: float, inner: float, start: float, end: float) -> Any:  # noqa: ANN401 - the kernel's
    """A ring on the z axis from ``start`` to ``end``, between two diameters."""
    return rod(outer, start, end) - rod(inner, start - 1, end + 1)


def _hexagon(across_flats: float, start: float, end: float) -> Any:  # noqa: ANN401 - the kernel's
    """A hexagonal prism on the z axis, one of its flats facing x."""
    from build123d import Polygon, Pos, extrude

    corner = across_flats / math.sqrt(AXES)
    turns = [math.radians(30 + 60 * index) for index in range(HEX)]
    points = [(corner * math.cos(turn), corner * math.sin(turn)) for turn in turns]
    return Pos(0, 0, start) * extrude(Polygon(*points, align=None), end - start)


def _cone(diameter: float, start: float, tip: float) -> Any:  # noqa: ANN401 - the kernel's
    """A cone on the z axis with its base at ``start`` and its point at ``tip``, below it."""
    from build123d import Align, Cone, Pos

    low = (Align.CENTER, Align.CENTER, Align.MIN)
    return Pos(0, 0, tip) * Cone(0, diameter / 2, start - tip, align=low)


def envelope_solid(shape: Envelope) -> Any:  # noqa: ANN401 - the kernel's
    """The plain box or cylinder an envelope states."""
    from build123d import Box, Cylinder

    if shape.box is not None:
        return Box(*shape.box)
    if shape.diameter is None or shape.length is None:
        raise HelperRefusedError("an envelope is a box, or a cylinder with a diameter and a length")
    return Cylinder(shape.diameter / 2, shape.length)


def piece_body(piece: Piece, shape: Any) -> Body:  # noqa: ANN401 - a shape of the kernel's
    """The body of ``piece``; ``shape`` is its own file's, and None for an envelope."""
    from build123d import Location, Plane

    at = Location(piece.position, piece.rotation)
    if not isinstance(piece.shape, Envelope):
        return Body(piece.id, piece.id, PIECE, at * shape, at * shape, piece.moves_with)
    uncertainty = piece.shape.uncertainty
    plane = Plane(at)
    x, y, z = (
        (float(way.X), float(way.Y), float(way.Z))
        for way in (plane.x_dir, plane.y_dir, plane.z_dir)
    )
    sides: tuple[tuple[Vec, float], ...] = ((z, (piece.shape.length or 0.0) / 2),)
    if piece.shape.box is not None:
        sides = tuple((way, side / 2) for way, side in zip((x, y, z), piece.shape.box, strict=True))
    return Body(
        id=piece.id,
        owner=piece.id,
        part=PIECE,
        outer=at * envelope_solid(piece.shape),
        inner=None,
        moves_with=piece.moves_with,
        bigger=uncertainty,
        smaller=uncertainty,
        rough=f"{piece.id} is a plain envelope, stated to within {uncertainty:g} mm",
        envelope=piece.id,
        middle=piece.position,
        across=sides,
        radius=(piece.shape.diameter or 0.0) / 2,
    )


@dataclass(frozen=True)
class Stack:
    """Where a fastener's parts lie along its direction, in mm from its seat."""

    head: float
    tip: float
    nut_start: float | None
    nut_end: float | None


def stack(fastener: Fastener) -> Stack:
    """Where ``fastener``'s head, tip and nut lie: its washers move them."""
    under = {"head": 0.0, "nut": 0.0}
    for washer in fastener.washers:
        sizes = fastener_table.row(washer.standard, fastener.size, "washer").sizes
        under[washer.under] += sizes["thickness"]
    head = -under["head"]
    if fastener.nut is None:
        return Stack(head, head + fastener.length, None, None)
    height = fastener_table.row(fastener.nut.standard, fastener.size, "nut").sizes["height"]
    start = fastener.nut.at + under["nut"]
    return Stack(head, head + fastener.length, start, start + height)


def fastener_bodies(fastener: Fastener) -> list[Body]:
    """The head, shank, washers and nut of ``fastener``, from the table's sizes."""
    thread = fastener_table.thread(fastener.size)
    row = fastener_table.row(fastener.standard, fastener.size, "screw")
    place = stack(fastener)
    at = along(fastener.seat, fastener.direction)

    def body(part: str, outer: Any, inner: Any = None, **more: Any) -> Body:  # noqa: ANN401 - the kernel's
        within = at * outer if not more else None if inner is None else at * inner
        name = f"{fastener.id} {part}"
        return Body(name, fastener.id, part, at * outer, within, fastener.moves_with, **more)

    found = [body(SHANK, rod(thread.diameter, place.head, place.tip))]
    if row.head != "none":
        width, height = row.sizes["head_diameter"], row.sizes["head_height"]
        drawn = rod(width, place.head - height, place.head)
        if row.head == "dome":
            inside = _cone(width, place.head, place.head - height)
            why = f"the curve of {fastener.id}'s button head is not in the table"
            found.append(body(HEAD, drawn, inside, smaller=height, rough=why))
        else:
            found.append(body(HEAD, drawn))
    starts = {"head": 0.0, "nut": 0.0 if fastener.nut is None else fastener.nut.at}
    signs = {"head": -1.0, "nut": 1.0}
    names = {"head": HEAD_WASHER, "nut": NUT_WASHER}
    counts = {"head": 0, "nut": 0}
    for washer in fastener.washers:
        sizes = fastener_table.row(washer.standard, fastener.size, "washer").sizes
        near = starts[washer.under]
        far = near + signs[washer.under] * sizes["thickness"]
        starts[washer.under] = far
        counts[washer.under] += 1
        drawn = ring(
            sizes["outer_diameter"], sizes["inner_diameter"], min(near, far), max(near, far)
        )
        found.append(body(f"{names[washer.under]} {counts[washer.under]}", drawn))
    if fastener.nut is not None and place.nut_start is not None and place.nut_end is not None:
        found.append(_nut_body(fastener, thread.minor_diameter, place.nut_start, place.nut_end, at))
    return found


def _nut_body(fastener: Fastener, bore: float, start: float, end: float, at: Any) -> Body:  # noqa: ANN401 - the kernel's
    nut = fastener.nut
    if nut is None:
        raise HelperRefusedError(f"{fastener.id} has no nut")
    sizes = fastener_table.row(nut.standard, fastener.size, "nut").sizes
    flats, sure = sizes["across_flats"], start + sizes["least_height"]
    why = f"{fastener.id}'s nut may be lower than it is drawn"
    if nut.flat is None:
        corners = 2 * flats / math.sqrt(AXES)
        outer, inner = rod(corners, start, end), rod(flats, start, sure)
        why += ", and the record does not say which way its flats face"
        smaller = max((corners - flats) / 2, end - sure)
    else:
        at = along(fastener.seat, fastener.direction, nut.flat)
        outer, inner = _hexagon(flats, start, end), _hexagon(flats, start, sure)
        smaller = end - sure
    hole = rod(bore, start - 1, end + 1)
    return Body(
        id=f"{fastener.id} {NUT}",
        owner=fastener.id,
        part=NUT,
        outer=at * (outer - hole),
        inner=at * (inner - hole),
        moves_with=fastener.moves_with,
        smaller=smaller,
        rough=why,
    )


# ---- moving -------------------------------------------------------------------------------------


class Motion:
    """The joints of a record: which move what, and where a pose puts a point or a shape."""

    def __init__(self, joints: Sequence[Joint]) -> None:
        """Keep ``joints`` by name; each one's parent is listed before it."""
        self._chains: dict[str | None, list[Joint]] = {None: []}
        for joint in joints:
            self._chains[joint.id] = [joint, *self._chains[joint.parent]]
        self._apart: dict[tuple[str | None, str | None], list[str]] = {}

    def chain(self, name: str | None) -> list[Joint]:
        """The joints that move what moves with ``name``, the nearest first."""
        return self._chains[name]

    def between(self, a: str | None, b: str | None, pose: Pose) -> tuple[tuple[str, float], ...]:
        """The joint values that set how ``a``'s things lie to ``b``'s: equal ones, equal places."""
        if (a, b) not in self._apart:
            one, other = ({joint.id for joint in self.chain(name)} for name in (a, b))
            self._apart[a, b] = sorted(one ^ other)
        return tuple((name, pose.joints.get(name, 0.0)) for name in self._apart[a, b])

    def shape(self, shape: Any, name: str | None, pose: Pose) -> Any:  # noqa: ANN401 - the kernel's
        """``shape``, which moves with ``name``, where ``pose`` puts it."""
        from build123d import Axis, Location, Vector

        for joint in self.chain(name):
            value = pose.joints.get(joint.id, 0.0)
            if value == 0:
                continue
            if joint.kind == "turn":
                shape = shape.rotate(Axis(joint.point, joint.axis), value)
            else:
                shape = shape.moved(Location(Vector(*joint.axis) * value))
        return shape

    def point(self, point: Vec, name: str | None, pose: Pose) -> Vec:
        """``point``, which moves with ``name``, where ``pose`` puts it."""
        for joint in self.chain(name):
            value = pose.joints.get(joint.id, 0.0)
            if joint.kind == "turn":
                off = minus(point, joint.point)
                point = plus(joint.point, _turned(off, joint.axis, math.radians(value)))
            else:
                point = plus(point, joint.axis, value)
        return point

    def way(self, axis: Vec, name: str | None, pose: Pose) -> Vec:
        """The direction ``axis``, which moves with ``name``, where ``pose`` turns it."""
        origin = (0.0, 0.0, 0.0)
        return minus(self.point(axis, name, pose), self.point(origin, name, pose))


def minus(a: Vec, b: Vec) -> Vec:
    """``a`` less ``b``."""
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def plus(a: Vec, b: Vec, times: float = 1.0) -> Vec:
    """``a`` and ``times`` ``b``."""
    return a[0] + times * b[0], a[1] + times * b[1], a[2] + times * b[2]


def dot(a: Vec, b: Vec) -> float:
    """The product of ``a`` and ``b`` along each other."""
    return math.sumprod(a, b)


def angle(a: Vec, b: Vec) -> float:
    """The angle between the lines along ``a`` and ``b``, in deg, whichever way each points."""
    return math.degrees(math.acos(min(1.0, abs(dot(a, b)) / (math.hypot(*a) * math.hypot(*b)))))


def _turned(v: Vec, k: Vec, angle: float) -> Vec:
    """``v`` turned by ``angle`` about ``k``, by the right hand (Rodrigues' formula)."""
    cross = (k[1] * v[2] - k[2] * v[1], k[2] * v[0] - k[0] * v[2], k[0] * v[1] - k[1] * v[0])
    kept = plus((0.0, 0.0, 0.0), v, math.cos(angle))
    return plus(plus(kept, cross, math.sin(angle)), k, dot(k, v) * (1 - math.cos(angle)))


def least_and_most(found: Sequence[tuple[float, str]], unit: str, how: str = "") -> str:
    """The least and the most of what was measured in several poses, each with its pose.

    ``how`` is the word that goes with a number, as "apart" does; it is said once.
    """
    least, most = min(found), max(found)
    first = f"{least[0]:.2f} {unit}" + (f" {how}" if how else "")
    if round(least[0], 2) == round(most[0], 2):
        return first
    return f"{first} in pose {least[1]} and {most[0]:.2f} {unit} in pose {most[1]}"


# ---- measuring ----------------------------------------------------------------------------------


def solids_of(shape: Any) -> list[Any]:  # noqa: ANN401 - what the kernel answered
    """The solids in what the kernel answered, which may be nothing at all."""
    return list(shape.solids()) if shape is not None and hasattr(shape, "solids") else []


def volume_of(shape: Any) -> float:  # noqa: ANN401 - what the kernel answered
    """The volume of the solids in ``shape``, in mm**3."""
    return math.fsum(abs(float(solid.volume)) for solid in solids_of(shape))


def common(a: Any, b: Any) -> Any:  # noqa: ANN401 - two shapes of the kernel's
    """The space ``a`` and ``b`` both take, as one shape; None where there is none.

    Raises:
        KernelRefusedError: the kernel failed.
    """
    from build123d import Compound

    if a is None or b is None:
        return None
    try:
        found = solids_of(a & b)
    except Exception as exc:  # the kernel raises kinds of its own, none of them documented
        raise KernelRefusedError(f"the kernel could not intersect them ({exc})") from exc
    return Compound(found) if found else None


def less(a: Any, b: Any) -> Any:  # noqa: ANN401 - two shapes of the kernel's
    """``a`` without the space ``b`` takes; None where nothing is left.

    Raises:
        KernelRefusedError: the kernel failed.
    """
    from build123d import Compound

    if a is None or b is None:
        return a
    try:
        found = solids_of(a - b)
    except Exception as exc:  # as above
        raise KernelRefusedError(f"the kernel could not cut one from the other ({exc})") from exc
    return Compound(found) if found else None


def shared(a: Any, b: Any) -> Any:  # noqa: ANN401 - two shapes of the kernel's
    """:func:`common`, measured a second way: what ``b`` takes from ``a`` when it is cut away.

    The kernel can miss an intersection without saying so, and an overlap it missed would read
    as a gap. So the two must agree. What it missed shows as a cut that took more; a cut that took
    nothing, and left a large part larger by its own rounding, has missed nothing.

    Raises:
        KernelRefusedError: the kernel failed, or the two ways disagree.
    """
    small, large = sorted((a, b), key=volume_of)
    found, whole = common(small, large), volume_of(small)
    taken = whole - volume_of(less(small, large))
    if found is None and -min(GROWN * whole, GROWN_MM3) <= taken <= 0:
        return found
    apart = max(AGREEMENT_MM3, min(AGREEMENT * whole, SHARED_MM3))
    if abs(taken - volume_of(found)) > apart:
        raise KernelRefusedError(
            f"the kernel gives {volume_of(found):.3f} mm3 one way and {taken:.3f} mm3 the other"
        )
    return found


def thick(shape: Any, work: Work) -> Any:  # noqa: ANN401 - what the kernel answered
    """The solids of ``shape`` that are no mere skin, as one shape; None where there is none.

    A solid is a skin only where it is thin at its thickest place (:func:`thickness`): a mean would
    let a wide thin skin hide the one place where something stands deep.

    Raises:
        KernelRefusedError: the kernel failed, or there are too many places to look at.
    """
    from build123d import Compound

    found = [solid for solid in solids_of(shape) if thickness(solid, work) > THIN_MM]
    return Compound(found) if found else None


def thickness(solid: Any, work: Work) -> float:  # noqa: ANN401 - the kernel's
    """How thick ``solid`` is where it is thickest: the widest ball that fits in it.

    The mean, twice the volume over the surface, is never more than that, so a solid whose mean is
    no skin's is answered by it. For the rest a ball is laid against the inside of the surface, at
    many places of every face, and made smaller until it fits. Whatever stands deep has faces of its
    own, or a face that leans, and a ball laid there shows it. No ball is laid that is wider than
    twice a skin, so a solid that is no skin is answered by some number above one.

    Raises:
        KernelRefusedError: the kernel failed, or there are too many places to look at.
    """
    mean = 2 * volume_of(solid) / float(solid.area)
    if mean > THIN_MM:
        return mean
    return asked(_widest_ball, solid, mean, work)


def _widest_ball(solid: Any, mean: float, work: Work) -> float:  # noqa: ANN401 - the kernel's
    from build123d import Compound, Vertex

    faces = sorted(solid.faces(), key=lambda face: float(face.area))
    walls, widest, looked = Compound(faces), mean, 0
    for face in faces:
        for place, inwards in places_on(face, work):
            looked += 1
            if looked > PLACES:
                why = f"their overlap has more than {PLACES:g} places to look at"
                raise KernelRefusedError(f"{why}, so how thick it is cannot be told")
            radius = THIN_MM
            while 2 * radius > widest:
                work.line()
                middle = Vertex(*plus(place, inwards, radius))
                room, _, wall = middle.distance_to_with_closest_points(walls)
                if room >= radius - NOISE_MM:
                    widest = 2 * radius
                    break
                # The ball through this place and that point of the wall, touching here.
                way = minus((wall.X, wall.Y, wall.Z), place)
                into = dot(way, inwards)
                radius = min(dot(way, way) / (2 * into) if into > 0 else 0.0, radius - NOISE_MM)
            if widest > THIN_MM:
                return widest
    return widest


def places_on(face: Any, work: Work) -> list[tuple[Vec, Vec]]:  # noqa: ANN401 - the kernel's
    """Places all over ``face``, each with the direction from it into the solid.

    Raises:
        KernelRefusedError: it would take more places than the limit.
    """
    from build123d import Vertex

    points, triangles = face.tessellate(0.1, 0.5)
    if len(triangles) > PLACES:
        raise KernelRefusedError(f"one face of their overlap has more than {PLACES:g} places")
    corners = [(float(point.X), float(point.Y), float(point.Z)) for point in points]
    shapes = [(corners[i], corners[j], corners[k]) for i, j, k in triangles]
    while shapes and len(shapes) < PLACES_ON_A_FACE:
        shapes = [part for shape in shapes for part in _quarters(*shape)]
    work.line(len(shapes))
    found = []
    for a, b, c in shapes:
        middle = plus((0.0, 0.0, 0.0), plus(plus(a, b), c), 1 / AXES)
        # The triangles are flat and the face may not be: the place is the one on the face.
        _, _, near = Vertex(*middle).distance_to_with_closest_points(face)
        out = face.normal_at(near)
        found.append(
            (
                (float(near.X), float(near.Y), float(near.Z)),
                (-float(out.X), -float(out.Y), -float(out.Z)),
            )
        )
    return found


def _quarters(a: Vec, b: Vec, c: Vec) -> list[tuple[Vec, Vec, Vec]]:
    """The triangle ``a``, ``b``, ``c`` as four."""
    ab, bc, ca = (plus(p, minus(q, p), 1 / 2) for p, q in ((a, b), (b, c), (c, a)))
    return [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]


def pieces_of(shape: Any, work: Work) -> list[Any]:  # noqa: ANN401 - the kernel's
    """The solids of ``shape``, those that meet joined into one shape each.

    Raises:
        KernelRefusedError: the kernel failed.
    """
    from build123d import Compound

    left = [(solid, bounds(solid)) for solid in solids_of(shape)]
    groups = []
    while left:
        group = [left.pop()]
        for solid, box in group:
            work.look(len(left))
            near = [other for other in left if box_gap(box, other[1]) <= SIZE_MM]
            work.measure(len(near))
            near = [other for other in near if distance(solid, other[0]) <= SIZE_MM]
            left = [other for other in left if not any(other is one for one in near)]
            group += near
        groups.append([solid for solid, _ in group])
    return [Compound(group) if group[1:] else group[0] for group in groups]


def distance(a: Any, b: Any) -> float:  # noqa: ANN401 - two shapes of the kernel's
    """The shortest distance between two shapes that share no space, in mm.

    Raises:
        KernelRefusedError: the kernel failed.
    """
    try:
        return float(a.distance_to(b))
    except Exception as exc:  # as above
        raise KernelRefusedError(f"the kernel could not measure between them ({exc})") from exc


def extent(shape: Any, axis: Vec) -> tuple[float, float]:  # noqa: ANN401 - the kernel's
    """How far ``shape`` reaches along ``axis``, from and to, in mm from the frame's origin."""
    box = shape.moved(along((0.0, 0.0, 0.0), axis).inverse()).bounding_box()
    return float(box.min.Z), float(box.max.Z)


def depth(middle: Vec, across: Sequence[tuple[Vec, float]], radius: float, both: Any) -> float:  # noqa: ANN401 - the kernel's
    """How far ``both``, an overlap with an envelope, reaches in from the envelope's nearest face.

    It is the least way the two would have to move apart. ``middle``, ``across`` and ``radius`` are
    the envelope's own where the pose puts it (:class:`Body`).
    """
    ways = list(across)
    if radius > 0:
        axis = across[0][0]
        centre = both.center()
        out = minus((float(centre.X), float(centre.Y), float(centre.Z)), middle)
        out = plus(out, axis, -dot(out, axis))
        side = out if math.hypot(*out) > SIZE_MM else _square_to(axis)
        side = plus((0.0, 0.0, 0.0), side, 1 / math.hypot(*side))
        turns = [math.pi * index / WAYS for index in range(WAYS)]
        ways += [(_turned(side, axis, turn), radius) for turn in turns]
    found = []
    for way, half in ways:
        base = dot(middle, way)
        low, high = extent(both, way)
        found += [base + half - low, high - (base - half)]
    return min(found)


def ways_across(axis: Vec) -> list[Vec]:
    """:data:`WAYS` directions square to ``axis``, a half turn between them."""
    side = _square_to(axis)
    side = plus((0.0, 0.0, 0.0), side, 1 / math.hypot(*side))
    return [_turned(side, axis, math.pi * index / WAYS) for index in range(WAYS)]


def _square_to(axis: Vec) -> Vec:
    """Some direction square to ``axis``."""
    least = min(range(AXES), key=lambda index: abs(axis[index]))
    x, y, z = (1.0 if index == least else 0.0 for index in range(AXES))
    return plus((x, y, z), axis, -axis[least])


def chords(
    shape: Any,  # noqa: ANN401 - the kernel's
    at: Any,  # noqa: ANN401 - the kernel's
    radius: float,
    start: float,
    end: float,
    work: Work,
) -> list[float]:
    """How much of ``shape`` lies on each of :data:`LINES` lines along z of ``at``, around it.

    Raises:
        KernelRefusedError: the kernel failed.
    """
    from build123d import Edge

    work.line(LINES)
    found = []
    for index in range(LINES):
        turn = 2 * math.pi * index / LINES
        x, y = radius * math.cos(turn), radius * math.sin(turn)
        parts = _inside(at * Edge.make_line((x, y, start), (x, y, end)), shape)
        found.append(math.fsum(float(part.length) for part in parts))
    return found


def stretches_on(shape: Any, point: Vec, way: Vec) -> list[tuple[float, float]]:  # noqa: ANN401 - the kernel's
    """Where the line through ``point`` along ``way`` runs inside ``shape``, in mm from the point.

    Raises:
        KernelRefusedError: the kernel failed.
    """
    from build123d import Edge

    low, high = (edge - dot(point, way) for edge in extent(shape, way))
    line = Edge.make_line(plus(point, way, low - 1), plus(point, way, high + 1))
    found = []
    for edge in _inside(line, shape):
        ends = [minus(_place(edge, at), point) for at in (0, 1)]
        one, other = (dot(end, way) for end in ends)
        found.append((min(one, other), max(one, other)))
    return sorted(found)


def arcs(shape: Any, centre: Vec, axis: Vec, radius: float) -> tuple[int, float]:  # noqa: ANN401 - the kernel's
    """How often a circle about ``axis`` through ``centre`` runs into ``shape``, and how far in it.

    The second number is the part of the whole circle that lies inside: 1 where all of it does.

    Raises:
        KernelRefusedError: the kernel failed.
    """
    from build123d import Edge, Plane

    circle = Edge.make_circle(radius, Plane(origin=centre, z_dir=axis))
    parts = _inside(circle, shape)
    inside = math.fsum(float(part.length) for part in parts)
    # The kernel cuts the circle where it begins, so one arc across that place is given as two.
    begin = _place(circle, 0)
    there = [p for p in parts if min(math.dist(_place(p, at), begin) for at in (0, 1)) <= SIZE_MM]
    return len(parts) - len(there[1:]), inside / (2 * math.pi * radius)


def _inside(edge: Any, shape: Any) -> list[Any]:  # noqa: ANN401 - the kernel's
    """The parts of ``edge`` that lie inside ``shape``."""
    cut = asked(edge.intersect, shape)
    parts = [] if cut is None else cut.edges() if hasattr(cut, "edges") else cut
    return [part for part in parts if hasattr(part, "length") and float(part.length) > SIZE_MM]


def _place(edge: Any, at: float) -> Vec:  # noqa: ANN401 - the kernel's
    point = edge.position_at(at)
    return float(point.X), float(point.Y), float(point.Z)


Bounds = tuple[Vec, Vec]


def bounds(shape: Any) -> Bounds:  # noqa: ANN401 - the kernel's
    """The low and high corner of the box around ``shape``."""
    box = shape.bounding_box()
    return (
        (float(box.min.X), float(box.min.Y), float(box.min.Z)),
        (float(box.max.X), float(box.max.Y), float(box.max.Z)),
    )


def box_gap(a: Bounds, b: Bounds) -> float:
    """The distance between two boxes: never more than the distance between what they hold."""
    apart = [max(0.0, a[0][i] - b[1][i], b[0][i] - a[1][i]) for i in range(AXES)]
    return math.hypot(*apart)
