"""The geometry the guide's checks run on: rays through solids, in plain Python.

Every question a check asks (do two parts share space, do they touch, is a part seen from here)
is asked with a straight line: which stretches of this line lie inside the solid. A plain shape
answers from its own planes and cylinder; a mesh answers by counting the triangles the line
crosses, found through a tree of boxes. So one path serves turned boxes, holed washers and a
printed frame alike, and nothing beyond the standard library is needed: the harness's own
environment must stay without a numerical library.

Lengths are millimetres. A solid is given in its part's own frame; a :class:`Placed` solid is
asked in the assembly's frame.
"""

from __future__ import annotations

import json
import math
import struct
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from physgate.build.guide.schema import Box, Cylinder, Instance, Prism, Rotation

Vec = tuple[float, float, float]
Matrix = tuple[Vec, Vec, Vec]
Span = tuple[float, float]
Bounds = tuple[Vec, Vec]

IDENTITY: Matrix = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
_FAR = 1e9
_LEAF = 6


class MeshError(ValueError):
    """A model file whose triangles cannot be read: why, in words."""


def rotation(turn: Rotation | None) -> Matrix:
    """The matrix ``Rx @ Ry @ Rz`` of ``turn``."""
    if turn is None:
        return IDENTITY
    a, b, c = (math.radians(v) for v in turn.value)
    sa, ca, sb, cb, sc, cc = (f(v) for v in (a, b, c) for f in (math.sin, math.cos))
    return (
        (cb * cc, -cb * sc, sb),
        (ca * sc + sa * sb * cc, ca * cc - sa * sb * sc, -sa * cb),
        (sa * sc - ca * sb * cc, sa * cc + ca * sb * sc, ca * cb),
    )


def turned(m: Matrix, v: Vec) -> Vec:
    """``m`` times ``v``."""
    x, y, z = v
    return (
        m[0][0] * x + m[0][1] * y + m[0][2] * z,
        m[1][0] * x + m[1][1] * y + m[1][2] * z,
        m[2][0] * x + m[2][1] * y + m[2][2] * z,
    )


def unturned(m: Matrix, v: Vec) -> Vec:
    """The inverse of ``m`` (its transpose) times ``v``."""
    x, y, z = v
    return (
        m[0][0] * x + m[1][0] * y + m[2][0] * z,
        m[0][1] * x + m[1][1] * y + m[2][1] * z,
        m[0][2] * x + m[1][2] * y + m[2][2] * z,
    )


def minus(a: Vec, b: Vec) -> Vec:
    """``a - b``."""
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def plus(a: Vec, b: Vec, times: float = 1.0) -> Vec:
    """``a + times * b``."""
    return a[0] + times * b[0], a[1] + times * b[1], a[2] + times * b[2]


def bounds_of(points: Iterable[Vec]) -> Bounds:
    """The box round ``points``."""
    xs, ys, zs = zip(*points, strict=True)
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def merged(spans: Iterable[Span]) -> list[Span]:
    """``spans`` in order, those that meet joined."""
    out: list[Span] = []
    for low, high in sorted(spans):
        if out and low <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], high))
        elif high > low:
            out.append((low, high))
    return out


def without(span: Span, hole: Span | None) -> list[Span]:
    """``span`` with ``hole`` cut from it."""
    if hole is None or hole[1] <= span[0] or hole[0] >= span[1]:
        return [span]
    return [s for s in ((span[0], hole[0]), (hole[1], span[1])) if s[1] > s[0]]


class Solid(Protocol):
    """A solid in its own frame."""

    @property
    def bounds(self) -> Bounds:
        """The box round it."""

    def spans(self, origin: Vec, along: Vec) -> list[Span]:
        """The stretches of the line ``origin + t * along`` inside it, by ``t``, in order."""


def _round(origin: Vec, along: Vec, radius: float) -> Span | None:
    """Where a line is inside the endless cylinder of ``radius`` about z."""
    a = along[0] ** 2 + along[1] ** 2
    c = origin[0] ** 2 + origin[1] ** 2 - radius**2
    if a < 1e-18:
        return (-_FAR, _FAR) if c < 0 else None
    b = origin[0] * along[0] + origin[1] * along[1]
    under = b * b - a * c
    if under <= 0:
        return None
    root = math.sqrt(under)
    return (-b - root) / a, (-b + root) / a


class Shape:
    """One plain shape: flat faces, or a round side, along its own z, with a bore or not."""

    def __init__(self, given: Box | Cylinder | Prism) -> None:
        """Take the shape as the guide gives it."""
        self._turn = rotation(given.rotation)
        self._centre = given.centre.value
        self._bore: float | None = None
        self._radius: float | None = None
        #: Each flat side: its outward normal in x and y, and its distance from the axis.
        self._sides: list[tuple[float, float, float]] = []
        if isinstance(given, Box):
            hx, hy, hz = (v / 2 for v in given.size.value)
            outline = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
            self._half = hz
        else:
            self._half = given.length.value / 2
            self._bore = None if given.bore is None else given.bore.value / 2
            if isinstance(given, Cylinder):
                r = self._radius = given.radius.value
                outline = [(-r, -r), (r, -r), (r, r), (-r, r)]
            else:
                outline = [(x, y) for x, y in given.outline]
        if self._radius is None:
            area = sum(
                a[0] * b[1] - b[0] * a[1]
                for a, b in zip(outline, outline[1:] + outline[:1], strict=True)
            )
            if area < 0:
                outline.reverse()
            for a, b in zip(outline, outline[1:] + outline[:1], strict=True):
                nx, ny = b[1] - a[1], a[0] - b[0]
                size = math.hypot(nx, ny)
                if size > 0:
                    self._sides.append((nx / size, ny / size, (nx * a[0] + ny * a[1]) / size))
        self.bounds: Bounds = bounds_of(
            plus(turned(self._turn, (x, y, z)), self._centre)
            for x, y in outline
            for z in (-self._half, self._half)
        )

    def spans(self, origin: Vec, along: Vec) -> list[Span]:
        """See :class:`Solid`."""
        o = unturned(self._turn, minus(origin, self._centre))
        d = unturned(self._turn, along)
        low, high = -_FAR, _FAR
        faces = [(0.0, 0.0, 1.0, self._half), (0.0, 0.0, -1.0, self._half)]
        faces += [(nx, ny, 0.0, far) for nx, ny, far in self._sides]
        for nx, ny, nz, far in faces:
            speed = nx * d[0] + ny * d[1] + nz * d[2]
            room = far - (nx * o[0] + ny * o[1] + nz * o[2])
            if abs(speed) < 1e-12:
                if room <= 0:
                    return []
            elif speed > 0:
                high = min(high, room / speed)
            else:
                low = max(low, room / speed)
        if self._radius is not None:
            side = _round(o, d, self._radius)
            if side is None:
                return []
            low, high = max(low, side[0]), min(high, side[1])
        if high <= low:
            return []
        return without((low, high), None if self._bore is None else _round(o, d, self._bore))


class Shapes:
    """Several plain shapes taken as one solid."""

    def __init__(self, given: Sequence[Box | Cylinder | Prism]) -> None:
        """Take the shapes as the guide gives them."""
        self._held = [Shape(one) for one in given]
        self.bounds: Bounds = bounds_of(corner for one in self._held for corner in one.bounds)

    def spans(self, origin: Vec, along: Vec) -> list[Span]:
        """See :class:`Solid`."""
        if len(self._held) == 1:
            return self._held[0].spans(origin, along)
        return merged(span for one in self._held for span in one.spans(origin, along))


Triangle = tuple[Vec, Vec, Vec]


@dataclass(frozen=True)
class _Node:
    low: Vec
    high: Vec
    left: _Node | None
    right: _Node | None
    held: tuple[Triangle, ...]


def _tree(held: list[tuple[Vec, Triangle]]) -> _Node:
    low, high = bounds_of(p for _, triangle in held for p in triangle)
    if len(held) <= _LEAF:
        return _Node(low, high, None, None, tuple(t for _, t in held))
    middle_low, middle_high = bounds_of(m for m, _ in held)
    axis = max(range(3), key=lambda i: middle_high[i] - middle_low[i])
    held.sort(key=lambda one: one[0][axis])
    half = len(held) // 2
    return _Node(low, high, _tree(held[:half]), _tree(held[half:]), ())


def open_edges(triangles: Iterable[Triangle]) -> int:
    """How many edges the surface is open at.

    On a closed surface each edge is walked as often one way as the other: every triangle on one
    side of it has one on the other side.
    """
    walked: Counter[tuple[Vec, Vec]] = Counter()
    for a, b, c in triangles:
        for start, end in ((a, b), (b, c), (c, a)):
            if start < end:
                walked[start, end] += 1
            else:
                walked[end, start] -= 1
    return sum(1 for n in walked.values() if n)


#: The least a model encloses, in cubic millimetres: a sheet folded back on itself is closed.
LEAST_VOLUME_MM3 = 0.01


def enclosed(triangles: Iterable[Triangle]) -> float:
    """The volume a closed surface encloses."""
    return abs(
        math.fsum(
            a[0] * (b[1] * c[2] - b[2] * c[1])
            + a[1] * (b[2] * c[0] - b[0] * c[2])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
            for a, b, c in triangles
        )
        / 6
    )


class Mesh:
    """A closed surface of triangles."""

    def __init__(self, triangles: Sequence[Triangle]) -> None:
        """Take the triangles; a line is then answered through a tree of boxes round them.

        Raises:
            MeshError: there are none, or they do not close: an open surface has no inside, so
                nothing could be said to share its room.
        """
        if not triangles:
            msg = "the model holds no triangle"
            raise MeshError(msg)
        gaps = open_edges(triangles)
        if gaps:
            msg = f"the model's surface is not closed: it is open at {gaps} edges"
            raise MeshError(msg)
        if enclosed(triangles) < LEAST_VOLUME_MM3:
            msg = "the model's surface encloses nothing"
            raise MeshError(msg)
        self.triangles = len(triangles)
        self._root = _tree(
            [
                ((sum(p[0] for p in t) / 3, sum(p[1] for p in t) / 3, sum(p[2] for p in t) / 3), t)
                for t in triangles
            ]
        )
        self.bounds: Bounds = (self._root.low, self._root.high)

    def crossings(self, origin: Vec, along: Vec) -> list[float]:
        """Every ``t`` at which the line crosses the surface, in order."""
        ox, oy, oz = origin
        dx, dy, dz = along
        ix, iy, iz = (1 / d if abs(d) > 1e-12 else math.copysign(1e12, d) for d in along)
        found: list[float] = []
        waiting: list[_Node] = [self._root]
        while waiting:
            node = waiting.pop()
            (lx, ly, lz), (hx, hy, hz) = node.low, node.high
            a, b = (lx - ox) * ix, (hx - ox) * ix
            low, high = (a, b) if a < b else (b, a)
            a, b = (ly - oy) * iy, (hy - oy) * iy
            if a > b:
                a, b = b, a
            low, high = max(low, a), min(high, b)
            a, b = (lz - oz) * iz, (hz - oz) * iz
            if a > b:
                a, b = b, a
            if max(low, a) > min(high, b) + 1e-6:
                continue
            if node.left is not None and node.right is not None:
                waiting.append(node.left)
                waiting.append(node.right)
                continue
            for (ax, ay, az), (bx, by, bz), (cx, cy, cz) in node.held:
                # Moller and Trumbore's line and triangle.
                ux, uy, uz = bx - ax, by - ay, bz - az
                vx, vy, vz = cx - ax, cy - ay, cz - az
                px, py, pz = dy * vz - dz * vy, dz * vx - dx * vz, dx * vy - dy * vx
                det = ux * px + uy * py + uz * pz
                if -1e-12 < det < 1e-12:
                    continue
                sx, sy, sz = ox - ax, oy - ay, oz - az
                u = (sx * px + sy * py + sz * pz) / det
                if u < 0 or u > 1:
                    continue
                qx, qy, qz = sy * uz - sz * uy, sz * ux - sx * uz, sx * uy - sy * ux
                v = (dx * qx + dy * qy + dz * qz) / det
                if v < 0 or u + v > 1:
                    continue
                found.append((vx * qx + vy * qy + vz * qz) / det)
        found.sort()
        # A line through the edge two triangles share is one crossing.
        kept: list[float] = []
        for t in found:
            if not kept or t - kept[-1] > 1e-7:
                kept.append(t)
        return kept

    def spans(self, origin: Vec, along: Vec) -> list[Span]:
        """See :class:`Solid`. A line that only grazes an edge or a corner answers nothing."""
        found = self.crossings(origin, along)
        if len(found) % 2:
            return []
        return list(zip(found[::2], found[1::2], strict=True))


@dataclass(frozen=True)
class Placed:
    """A solid in its place, asked in the assembly's frame."""

    solid: Solid
    turn: Matrix
    at: Vec
    bounds: Bounds

    @classmethod
    def of(cls, solid: Solid, instance: Instance) -> Placed:
        """``solid`` where ``instance`` puts it."""
        return cls.put(solid, rotation(instance.rotation), instance.position.value)

    @classmethod
    def put(cls, solid: Solid, turn: Matrix, at: Vec) -> Placed:
        """``solid`` turned by ``turn`` and moved to ``at``."""
        (lx, ly, lz), (hx, hy, hz) = solid.bounds
        corners = ((x, y, z) for x in (lx, hx) for y in (ly, hy) for z in (lz, hz))
        return cls(solid, turn, at, bounds_of(plus(turned(turn, c), at) for c in corners))

    def moved(self, by: Vec) -> Placed:
        """The same solid moved by ``by``."""
        low, high = self.bounds
        return Placed(self.solid, self.turn, plus(self.at, by), (plus(low, by), plus(high, by)))

    def spans(self, origin: Vec, along: Vec) -> list[Span]:
        """The stretches of the line inside it."""
        return self.solid.spans(
            unturned(self.turn, minus(origin, self.at)), unturned(self.turn, along)
        )

    def met(self, origin: Vec, along: Vec) -> bool:
        """Whether the line reaches the box round it at all."""
        low, high = -_FAR, _FAR
        for i in range(3):
            if abs(along[i]) < 1e-12:
                if not self.bounds[0][i] <= origin[i] <= self.bounds[1][i]:
                    return False
                continue
            a = (self.bounds[0][i] - origin[i]) / along[i]
            b = (self.bounds[1][i] - origin[i]) / along[i]
            low, high = max(low, min(a, b)), min(high, max(a, b))
        return high >= low


def shared_box(a: Placed, b: Placed, grow: float = 0.0) -> Bounds | None:
    """The box where the boxes round two parts meet, each grown by ``grow``; or none."""
    low = tuple(max(a.bounds[0][i], b.bounds[0][i]) - grow for i in range(3))
    high = tuple(min(a.bounds[1][i], b.bounds[1][i]) + grow for i in range(3))
    if any(high[i] <= low[i] for i in range(3)):
        return None
    return (low[0], low[1], low[2]), (high[0], high[1], high[2])


#: The lines are set a little off a regular grid, so none runs along a face or an edge.
_OFF = (0.4871, 0.5233)


def _lines(box: Bounds, axis: int, step: float, most: int) -> tuple[list[Vec], float]:
    """Starts of lines along ``axis`` across ``box``, and the area each stands for."""
    u, v = (axis + 1) % 3, (axis + 2) % 3
    wide, tall = box[1][u] - box[0][u], box[1][v] - box[0][v]
    nu = min(most, max(4, math.ceil(wide / step)))
    nv = min(most, max(4, math.ceil(tall / step)))
    starts: list[Vec] = []
    for i in range(nu):
        for j in range(nv):
            point = [0.0, 0.0, 0.0]
            point[u] = box[0][u] + (i + _OFF[0]) * wide / nu
            point[v] = box[0][v] + (j + _OFF[1]) * tall / nv
            starts.append((point[0], point[1], point[2]))
    return starts, wide * tall / (nu * nv)


AXES: tuple[Vec, Vec, Vec] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
#: How far apart the lines are, and the most of them across one side of a shared box.
OVERLAP_STEP = 0.5
OVERLAP_LINES = 36
TOUCH_STEP = 1.0
TOUCH_LINES = 14


def _quick_first(a: Placed, b: Placed) -> tuple[Placed, Placed]:
    """The two, a plain shape before a mesh: a line that misses the first never asks the second."""
    return (b, a) if isinstance(a.solid, Mesh) and not isinstance(b.solid, Mesh) else (a, b)


def overlap(a: Placed, b: Placed, enough: float = math.inf) -> float:
    """The volume two parts share, in cubic millimetres, by lines along the box's long side.

    Once more than ``enough`` is found no more is looked for, and what was found is given.
    """
    box = shared_box(a, b)
    if box is None:
        return 0.0
    a, b = _quick_first(a, b)
    axis = max(range(3), key=lambda i: box[1][i] - box[0][i])
    starts, area = _lines(box, axis, OVERLAP_STEP, OVERLAP_LINES)
    total = 0.0
    for start in starts:
        ours = a.spans(start, AXES[axis])
        if not ours:
            continue
        for low, high in b.spans(start, AXES[axis]):
            for l2, h2 in ours:
                # Faces that lie on each other share nothing: a hundredth is arithmetic.
                total += max(0.0, min(high, h2) - max(low, l2) - 0.01)
        if total * area > enough:
            break
    return total * area


def touches(a: Placed, b: Placed, gap: float) -> bool:
    """Whether two parts come within ``gap`` of each other along any of the three axes."""
    box = shared_box(a, b, gap)
    if box is None:
        return False
    a, b = _quick_first(a, b)
    for axis in (2, 1, 0):
        starts, _ = _lines(box, axis, TOUCH_STEP, TOUCH_LINES)
        for start in starts:
            ours = a.spans(start, AXES[axis])
            if not ours:
                continue
            for low, high in b.spans(start, AXES[axis]):
                if any(low - h2 <= gap and l2 - high <= gap for l2, h2 in ours):
                    return True
    return False


# -- a model file's triangles --------------------------------------------------------------------

_FORMATS = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
_WIDTHS = {"SCALAR": 1, "VEC3": 3}
#: The most triangles a mesh is read with: a printed part of a desk robot has a few thousand.
MAX_TRIANGLES = 400_000
#: The most a whole guide's model files may ask to be read: one for each node, each primitive,
#: each vertex and each index, counted every time it is read and before it is.
MAX_READ = 2 * 3 * MAX_TRIANGLES


class Budget:
    """What may still be read of the model files of one guide."""

    def __init__(self, most: int = MAX_READ) -> None:
        """A budget of ``most`` points, indices, nodes and primitives."""
        self.left = most

    def charge(self, amount: int) -> None:
        """Take ``amount`` from what is left.

        Raises:
            MeshError: there is not that much left.
        """
        if not 0 <= amount <= self.left:
            msg = "the models ask for more points and triangles than a guide may have"
            raise MeshError(msg)
        self.left -= amount


def _column(
    scene: dict[str, Any], body: bytes, index: int, budget: Budget
) -> list[tuple[float, ...]]:
    accessor = scene["accessors"][index]
    view = scene["bufferViews"][accessor["bufferView"]]
    letter, size = _FORMATS[accessor["componentType"]]
    width = _WIDTHS[accessor["type"]]
    count = int(accessor["count"])
    budget.charge(count)
    start = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
    stride = int(view.get("byteStride", width * size))
    row = struct.Struct(f"<{width}{letter}")
    if start < 0 or stride < row.size or start + stride * (count - 1) + row.size > len(body):
        msg = "the model's numbers run past the end of the file"
        raise MeshError(msg)
    return [row.unpack_from(body, start + i * stride) for i in range(count)]


def _node_matrix(node: dict[str, Any]) -> list[float]:
    if "matrix" in node:
        return [float(v) for v in node["matrix"]]
    x, y, z, w = (float(v) for v in node.get("rotation", (0, 0, 0, 1)))
    sx, sy, sz = (float(v) for v in node.get("scale", (1, 1, 1)))
    tx, ty, tz = (float(v) for v in node.get("translation", (0, 0, 0)))
    return [
        (1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0,
        2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0,
        2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0,
        tx, ty, tz, 1,
    ]  # fmt: skip


def _times(a: list[float], b: list[float]) -> list[float]:
    """Two glTF matrices, column by column, multiplied."""
    return [
        sum(a[row + 4 * k] * b[k + 4 * col] for k in range(4))
        for col in range(4)
        for row in range(4)
    ]


def _mm(m: list[float], p: tuple[float, ...]) -> Vec:
    """A point of the file (metres, y up) in millimetres with z up."""
    x, y, z = (m[i] * p[0] + m[4 + i] * p[1] + m[8 + i] * p[2] + m[12 + i] for i in range(3))
    return round(x * 1000, 5), round(-z * 1000, 5), round(y * 1000, 5)


def glb_mesh(data: bytes, budget: Budget | None = None) -> Mesh:
    """The triangles of a GLB file already held to be one the screen may draw.

    The nodes must be a tree, as glTF 2.0 says (section 3.5.2): a node reached twice, by two
    parents or by a circle, refuses the file. What is read is charged to ``budget``, which the
    files of one guide share.

    Raises:
        MeshError: its triangles cannot be read, or there are more than may be.
    """
    budget = Budget() if budget is None else budget
    try:
        size = struct.unpack_from("<I", data, 12)[0]
        scene = json.loads(data[20 : 20 + size])
        body = data[20 + size + 8 :]
        nodes = scene.get("nodes", [])
        start = scene["scenes"][scene.get("scene", 0)]["nodes"]
        one = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]
        waiting: list[tuple[int, list[float], int]] = [(i, one, 0) for i in start]
        triangles: list[Triangle] = []
        reached: set[int] = set()
        while waiting:
            index, above, depth = waiting.pop()
            budget.charge(1)
            if type(index) is not int or not 0 <= index < len(nodes):
                msg = "the model names a node it does not have"
                raise MeshError(msg)
            if index in reached:
                msg = "a node of the model is reached twice, and its nodes must be a tree"
                raise MeshError(msg)
            reached.add(index)
            if depth > 32:
                msg = "the model's nodes are nested too deep"
                raise MeshError(msg)
            node = nodes[index]
            here = _times(above, _node_matrix(node))
            waiting += [(child, here, depth + 1) for child in node.get("children", [])]
            if "mesh" not in node:
                continue
            for primitive in scene["meshes"][node["mesh"]]["primitives"]:
                budget.charge(1)
                if primitive.get("mode", 4) != 4:
                    continue
                corners = _column(scene, body, primitive["attributes"]["POSITION"], budget)
                points = [_mm(here, p) for p in corners]
                order = [int(i[0]) for i in _column(scene, body, primitive["indices"], budget)]
                for k in range(0, len(order) - 2, 3):
                    a, b, c = (points[order[k + j]] for j in range(3))
                    if a != b and b != c and a != c:
                        triangles.append((a, b, c))
                if len(triangles) > MAX_TRIANGLES:
                    msg = f"the model has more than {MAX_TRIANGLES} triangles"
                    raise MeshError(msg)
    except (
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        OverflowError,
        struct.error,
    ) as exc:
        if isinstance(exc, MeshError):
            raise
        msg = "the model's triangles cannot be read"
        raise MeshError(msg) from None
    return Mesh(triangles)
