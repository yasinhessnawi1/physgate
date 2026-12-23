"""The solids of an assembly record, where each is in every pose, and what two of them measure.

Each piece becomes one body. Each fastener becomes several, a head, a shank, a nut and washers,
drawn from :mod:`fastener_table` and never by a role, and kept apart so that what is said of a
screw's thread can never be said of its head.

Some bodies are known only roughly, and carry two solids: the ``outer`` one, all the space the part
may take, and the ``inner`` one, space it certainly fills (none, where nothing is certain):

- an envelope, and the same envelope with its stated uncertainty taken off every side;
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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fastener_table  # noqa: E402
from assembly_record import AXES, Envelope, Fastener, Joint, Piece, Pose, Vec  # noqa: E402
from result_file import HelperRefusedError  # noqa: E402

#: The part of the smaller solid's volume two ways of measuring one overlap may differ by.
AGREEMENT = 1e-6
#: The volume, in mm**3, they may differ by however large or small the solids are.
AGREEMENT_MM3 = 2e-3

HEAD, SHANK, NUT, PIECE = "head", "shank", "nut", "piece"
HEAD_WASHER, NUT_WASHER = "washer under the head", "washer under the nut"
HEX = 6


@dataclass(frozen=True)
class Body:
    """One solid of the assembly, as it stands with every joint at zero.

    ``bigger`` and ``smaller`` say how far, in mm, the part's surface may lie outside and inside
    the outer solid; ``rough`` says why, and is empty for a body that is known exactly.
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


@dataclass
class Finding:
    """One thing to look at: which check found it, about what, in which poses, in plain words."""

    check: str
    about: tuple[str, ...]
    text: str
    poses: list[str] = field(default_factory=list)
    numbers: dict[str, Any] = field(default_factory=dict)


class KernelRefusedError(Exception):
    """The kernel could not measure two solids, or measured them two ways that disagree."""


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


def envelope_solids(shape: Envelope) -> tuple[Any, Any]:
    """An envelope's outer solid and its inner one, or None where its uncertainty leaves none."""
    from build123d import Box, Cylinder

    less = 2 * shape.uncertainty
    if shape.box is not None:
        sides = [side - less for side in shape.box]
        return Box(*shape.box), Box(*sides) if min(sides) > 0 else None
    if shape.diameter is None or shape.length is None:
        raise HelperRefusedError("an envelope is a box, or a cylinder with a diameter and a length")
    diameter, length = shape.diameter - less, shape.length - less
    inner = Cylinder(diameter / 2, length) if min(diameter, length) > 0 else None
    return Cylinder(shape.diameter / 2, shape.length), inner


def piece_body(piece: Piece, shape: Any) -> Body:  # noqa: ANN401 - a shape of the kernel's
    """The body of ``piece``; ``shape`` is its own file's, and None for an envelope."""
    from build123d import Location

    at = Location(piece.position, piece.rotation)
    if not isinstance(piece.shape, Envelope):
        return Body(piece.id, piece.id, PIECE, at * shape, at * shape, piece.moves_with)
    outer, inner = envelope_solids(piece.shape)
    uncertainty = piece.shape.uncertainty
    return Body(
        id=piece.id,
        owner=piece.id,
        part=PIECE,
        outer=at * outer,
        inner=None if inner is None else at * inner,
        moves_with=piece.moves_with,
        bigger=uncertainty,
        smaller=uncertainty,
        rough=f"{piece.id} is a plain envelope, stated to within {uncertainty:g} mm",
        envelope=piece.id,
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
        self._joints: Mapping[str, Joint] = {joint.id: joint for joint in joints}

    def chain(self, name: str | None) -> list[Joint]:
        """The joints that move what moves with ``name``, the nearest first."""
        found = []
        while name is not None:
            found.append(self._joints[name])
            name = self._joints[name].parent
        return found

    def between(self, a: str | None, b: str | None, pose: Pose) -> tuple[tuple[str, float], ...]:
        """The joint values that set how ``a``'s things lie to ``b``'s: equal ones, equal places."""
        one = {joint.id for joint in self.chain(a)}
        other = {joint.id for joint in self.chain(b)}
        return tuple((name, pose.joints.get(name, 0.0)) for name in sorted(one ^ other))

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


def minus(a: Vec, b: Vec) -> Vec:
    """``a`` less ``b``."""
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def plus(a: Vec, b: Vec, times: float = 1.0) -> Vec:
    """``a`` and ``times`` ``b``."""
    return a[0] + times * b[0], a[1] + times * b[1], a[2] + times * b[2]


def dot(a: Vec, b: Vec) -> float:
    """The product of ``a`` and ``b`` along each other."""
    return math.sumprod(a, b)


def _turned(v: Vec, k: Vec, angle: float) -> Vec:
    """``v`` turned by ``angle`` about ``k``, by the right hand (Rodrigues' formula)."""
    cross = (k[1] * v[2] - k[2] * v[1], k[2] * v[0] - k[0] * v[2], k[0] * v[1] - k[1] * v[0])
    kept = plus((0.0, 0.0, 0.0), v, math.cos(angle))
    return plus(plus(kept, cross, math.sin(angle)), k, dot(k, v) * (1 - math.cos(angle)))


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
    as a gap. So the two must agree.

    Raises:
        KernelRefusedError: the kernel failed, or the two ways disagree.
    """
    small, large = sorted((a, b), key=volume_of)
    found, whole = common(small, large), volume_of(small)
    taken = whole - volume_of(less(small, large))
    if abs(taken - volume_of(found)) > max(AGREEMENT_MM3, AGREEMENT * whole):
        raise KernelRefusedError(
            f"the kernel gives {volume_of(found):.3f} mm3 one way and {taken:.3f} mm3 the other"
        )
    return found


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
