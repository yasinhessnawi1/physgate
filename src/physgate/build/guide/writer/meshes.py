"""The run's own model files, read for the guide: their solids, their holes, and one to draw.

A run writes its pieces as STL files, and may write all of them, bought parts too, into one file
of the whole assembly. Such a file names nothing, but it holds each part's surface whole: a solid
ends where its surface closes. Everything is in plain Python and in millimetres.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Sequence
from dataclasses import dataclass

from physgate.build.guide.solids import (
    AXES,
    MAX_TRIANGLES,
    Bounds,
    Matrix,
    MeshError,
    Triangle,
    Vec,
    bounds_of,
    minus,
    plus,
    turned,
)

_HEAD = 84
_ROW = struct.Struct("<12fH")
#: A wall is smooth where its facets turn by less than this from one to the next.
SMOOTH_DEGREES = 25.0
#: How far a hole's wall may be from a circle, in millimetres.
ROUND_MM = 0.05
#: The least of the way round that a hole's wall is there, in degrees.
SEEN_ROUND_DEGREES = 180.0


def dot(a: Vec, b: Vec) -> float:
    """The two multiplied and added up."""
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec, b: Vec) -> Vec:
    """What is square to both."""
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def one_long(a: Vec) -> Vec:
    """The same way, one long."""
    size = math.hypot(*a) or 1.0
    return a[0] / size, a[1] / size, a[2] / size


def middle_of(bounds: Bounds) -> Vec:
    """The middle of a box."""
    (a, b, c), (d, e, f) = bounds
    return (a + d) / 2, (b + e) / 2, (c + f) / 2


def sides_of(bounds: Bounds) -> Vec:
    """How far a box goes along each axis."""
    return minus(bounds[1], bounds[0])


def triangles_of(data: bytes) -> list[Triangle]:
    """The triangles of a binary STL file, in its order.

    Raises:
        MeshError: it is no such file, or holds more than may be read.
    """
    if len(data) < _HEAD:
        msg = "the file is too short to be an STL file"
        raise MeshError(msg)
    count = int.from_bytes(data[80:_HEAD], "little")
    if count > MAX_TRIANGLES or len(data) != _HEAD + _ROW.size * count:
        msg = "the file is no binary STL file, or holds too many triangles"
        raise MeshError(msg)
    found: list[Triangle] = []
    for row in _ROW.iter_unpack(data[_HEAD:]):
        if not all(map(math.isfinite, row[3:12])):
            msg = "a point of the file is no number"
            raise MeshError(msg)
        x = [round(v, 5) + 0.0 for v in row[3:12]]
        a, b, c = (x[0], x[1], x[2]), (x[3], x[4], x[5]), (x[6], x[7], x[8])
        if a != b and b != c and a != c:
            found.append((a, b, c))
    return found


def solids_in(triangles: Sequence[Triangle]) -> list[list[Triangle]]:
    """The solids of a file that holds several, one after the other: each ends where it closes.

    Raises:
        MeshError: what is left at the end closes nothing.
    """
    found: list[list[Triangle]] = []
    held: list[Triangle] = []
    walked: dict[tuple[Vec, Vec], int] = {}
    for triangle in triangles:
        held.append(triangle)
        a, b, c = triangle
        for start, end in ((a, b), (b, c), (c, a)):
            edge, way = ((start, end), 1) if start < end else ((end, start), -1)
            left = walked.get(edge, 0) + way
            if left:
                walked[edge] = left
            else:
                walked.pop(edge, None)
        if not walked:
            found.append(held)
            held = []
    if held:
        msg = "the surface of the file's last solid does not close"
        raise MeshError(msg)
    return found


def mass_of(triangles: Sequence[Triangle]) -> tuple[float, Vec]:
    """The volume a closed surface holds, and its centre of mass."""
    total = 0.0
    at = [0.0, 0.0, 0.0]
    for a, b, c in triangles:
        part = dot(a, cross(b, c)) / 6
        total += part
        for i in range(3):
            at[i] += part * (a[i] + b[i] + c[i]) / 4
    if abs(total) < 1e-9:
        msg = "the surface holds nothing"
        raise MeshError(msg)
    return abs(total), (at[0] / total, at[1] / total, at[2] / total)


# -- holes ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Hole:
    """A round hole: its axis from one end to the other, and its radius."""

    start: Vec
    end: Vec
    radius: float

    @property
    def way(self) -> Vec:
        """Along the axis, one long."""
        return one_long(minus(self.end, self.start))

    @property
    def middle(self) -> Vec:
        """Halfway along it."""
        return middle_of((self.start, self.end))

    def placed(self, turn: Matrix, at: Vec) -> Hole:
        """The same hole in its place."""
        start, end = (plus(turned(turn, one), at) for one in (self.start, self.end))
        return Hole(start, end, self.radius)

    def off(self, point: Vec) -> tuple[float, float]:
        """How far ``point`` lies from the axis, and how far beyond the hole's ends."""
        along = self.way
        there = dot(minus(point, self.start), along)
        aside = math.dist(point, plus(self.start, along, there))
        return aside, max(-there, there - math.dist(self.start, self.end), 0.0)


def _patches(triangles: Sequence[Triangle], normals: Sequence[Vec | None]) -> list[list[int]]:
    """The facets in groups that go over into each other smoothly."""
    group = list(range(len(triangles)))

    def root(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    sides: dict[tuple[Vec, Vec], list[int]] = {}
    for i, (a, b, c) in enumerate(triangles):
        for start, end in ((a, b), (b, c), (c, a)):
            sides.setdefault((min(start, end), max(start, end)), []).append(i)
    least = math.cos(math.radians(SMOOTH_DEGREES))
    for pair in sides.values():
        if len(pair) != 2:
            continue
        one, other = normals[pair[0]], normals[pair[1]]
        if one is not None and other is not None and dot(one, other) > least:
            group[root(pair[0])] = root(pair[1])
    held: dict[int, list[int]] = {}
    for i in range(len(triangles)):
        held.setdefault(root(i), []).append(i)
    return list(held.values())


def _circle(points: Sequence[tuple[float, float]]) -> tuple[float, float, float] | None:
    """The circle that fits ``points`` best: its middle and its radius."""
    n = len(points)
    mx, my = (sum(p[i] for p in points) / n for i in (0, 1))
    held = [(x - mx, y - my) for x, y in points]
    xx, yy, xy = (sum(x * x for x, _ in held), sum(y * y for _, y in held), 0.0)
    xy = sum(x * y for x, y in held)
    zx, zy = (sum((x * x + y * y) * p for (x, y), p in zip(held, side, strict=True)) / 2
              for side in ([x for x, _ in held], [y for _, y in held]))  # fmt: skip
    under = xx * yy - xy * xy
    if abs(under) < 1e-12:
        return None
    x, y = (zx * yy - zy * xy) / under, (zy * xx - zx * xy) / under
    return x + mx, y + my, math.sqrt(x * x + y * y + (xx + yy) / n)


def _hole(triangles: Sequence[Triangle], normals: Sequence[Vec]) -> Hole | None:
    first = normals[0]
    other = max(normals, key=lambda n: math.hypot(*cross(first, n)))
    axis = cross(first, other)
    if math.hypot(*axis) < 0.1:
        return None
    axis = one_long(axis)
    if any(abs(dot(axis, n)) > 0.02 for n in normals):
        return None
    along_x = one_long(cross(axis, min(AXES, key=lambda one: abs(dot(axis, one)))))
    along_y = cross(axis, along_x)
    corners = [p for t in triangles for p in t]
    flat = [(dot(p, along_x), dot(p, along_y)) for p in corners]
    fit = _circle(flat)
    if fit is None:
        return None
    x, y, radius = fit
    if any(abs(math.hypot(p - x, q - y) - radius) > ROUND_MM for p, q in flat):
        return None
    # The wall of a hole faces its axis; a pin's faces away from it.
    for t, n in zip(triangles, normals, strict=True):
        facet = plus(plus(t[0], t[1]), t[2])
        out = (dot(facet, along_x) / 3 - x, dot(facet, along_y) / 3 - y)
        if out[0] * dot(n, along_x) + out[1] * dot(n, along_y) > 0:
            return None
    round_it = sorted(math.degrees(math.atan2(q - y, p - x)) for p, q in flat)
    gaps = [b - a for a, b in zip(round_it, [*round_it[1:], round_it[0] + 360], strict=True)]
    if 360 - max(gaps) < SEEN_ROUND_DEGREES:
        return None
    heights = [dot(p, axis) for p in corners]
    middle = plus(plus((0.0, 0.0, 0.0), along_x, x), along_y, y)
    return Hole(plus(middle, axis, min(heights)), plus(middle, axis, max(heights)), radius)


def holes_of(triangles: Sequence[Triangle]) -> list[Hole]:
    """Every round hole of a solid: a smooth hollow wall, square to one axis, on a circle."""
    normals: list[Vec | None] = []
    for a, b, c in triangles:
        out = cross(minus(b, a), minus(c, a))
        normals.append(one_long(out) if math.hypot(*out) > 1e-9 else None)
    found: list[Hole] = []
    for patch in _patches(triangles, normals):
        there = [(triangles[i], n) for i in patch if (n := normals[i]) is not None]
        if len(there) < 6:
            continue
        hole = _hole([t for t, _ in there], [n for _, n in there])
        if hole is not None:
            found.append(hole)
    return found


# -- a file the app draws ------------------------------------------------------------------------


def glb_of(triangles: Sequence[Triangle]) -> bytes:
    """``triangles`` as a GLB file: metres, y up, one mesh of one grey."""
    index: dict[Vec, int] = {}
    order = [index.setdefault(p, len(index)) for t in triangles for p in t]
    points = [(x / 1000, z / 1000, -y / 1000) for x, y, z in index]
    body = b"".join(struct.pack("<3f", *p) for p in points)
    split = len(body)
    body += struct.pack(f"<{len(order)}I", *order)
    low, high = bounds_of(struct.unpack_from("<3f", body, 12 * i) for i in range(len(points)))
    scene = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "materials": [{"pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.7}}],
        "meshes": [
            {"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(points),
                "type": "VEC3",
                "min": list(low),
                "max": list(high),
            },
            {"bufferView": 1, "componentType": 5125, "count": len(order), "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": split, "target": 34962},
            {"buffer": 0, "byteOffset": split, "byteLength": len(body) - split, "target": 34963},
        ],
        "buffers": [{"byteLength": len(body)}],
    }
    head = json.dumps(scene, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    size = 12 + 8 + len(head) + 8 + len(body)
    return b"".join(
        (
            struct.pack("<4sII", b"glTF", 2, size),
            struct.pack("<I4s", len(head), b"JSON"),
            head,
            struct.pack("<I4s", len(body), b"BIN\0"),
            body,
        )
    )
