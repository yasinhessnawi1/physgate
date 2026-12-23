"""The relations a record states, each checked against the solids, and the holes screws are in.

Some pieces share space on purpose. A relation says which, and how much, and covers that and no
more; what is left over is a clash like any other:

- **thread**: the ring between the thread's minor and nominal diameter, around the screw's shank
  alone, along the stated length of engagement from the head's side. A head, a nut or a washer is
  another body and is never asked about a thread;
- **press fit**: the ring between the shaft and the bore, where the difference of their diameters
  is no more than stated; deeper than that, it covers nothing;
- **crush** (foam, tape): the whole overlap, where it reaches no further along the stated direction
  than the stated depth;
- **gear mesh**: the space inside both gears' tip circles and outside both root circles. The
  distance between their centres is checked too;
- **held**: covers no overlap. It says why a piece that touches nothing does not fall.

A relation that is exceeded, or that nothing in any pose needs, is a finding: a stale excuse hides
the next fault.

**Holes.** A hole is read off the solid: a round, inward face around the screw. The holes a screw
goes through are held to ISO 273's fine series and to its middle within half their play; the hole it
is screwed into lies between the thread's minor and pitch diameter (ISO 724). The standard gives
no tap drill, so that upper bound is this check's own choice: past the pitch diameter less than
half of the thread's flank is left to hold.

This file runs on the tool environment's interpreter and imports nothing of the harness.
"""

from __future__ import annotations

import math
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import assembly_solids as solids  # noqa: E402
import fastener_table  # noqa: E402
from assembly_record import Fastener, Pose, Record, Relation, Vec  # noqa: E402
from assembly_solids import Body, Finding, Motion, dot, minus, plus  # noqa: E402
from result_file import quantity  # noqa: E402

RELATION, HOLE, NOT_DECIDED = "relation", "hole", "not decided"
#: What a relation's or a hole's measured length may differ from the stated one by.
LENGTH_MM = 0.05
#: How far a tapped hole's axis may lie from the screw's.
OFF_AXIS_MM = 0.05
#: The same for sizes read off faces, which the kernel gives to its own precision.
SIZE_MM = 1e-4
#: What a covering ring is made wider by on each side, so that no face of it lies in another's.
SKIN_MM = 1e-3
#: The part of a full turn a round face must have to be read as a hole.
ROUND = 0.75
#: The cosine of the widest angle, 5 deg, between a screw and a hole that is said to be its own.
ALONG = math.cos(math.radians(5))

#: Each kind of relation as a sentence names it.
SAID = {
    "thread": "thread",
    "press_fit": "press fit",
    "crush": "crush",
    "gear_mesh": "gear mesh",
    "held": "hold",
    "clearance": "clearance",
}
COVERING = ("thread", "press_fit", "crush", "gear_mesh")


@dataclass
class Cover:
    """What relations leave of an overlap, which of them covered some, and what stays unknown."""

    left: Any
    by: list[str] = field(default_factory=list)
    undrawn: str = ""


@dataclass(frozen=True)
class Round:
    """A round hole around a screw: its diameter, how far off its middle is, how full its turn."""

    diameter: float
    off: float
    turn: float


def name_of(relation: Relation) -> str:
    """A relation as the report names it."""
    return f"{SAID[relation.kind]} of {relation.a} and {relation.b}"


class Relations:
    """The relations of one record, and what became of each as its pairs were measured."""

    def __init__(self, record: Record, motion: Motion) -> None:
        """Keep ``record``'s relations; nothing is measured yet."""
        self.record = record
        self.motion = motion
        self.findings: list[Finding] = []
        self._needed: set[int] = set()
        self._exceeded: set[int] = set()
        self._fasteners = {fastener.id: fastener for fastener in record.fasteners}

    def _need(self, relation: Relation) -> None:
        self._needed.add(id(relation))

    def _found(
        self,
        relation: Relation,
        text: str,
        poses: Sequence[str],
        check: str = RELATION,
        **numbers: float,
    ) -> None:
        given = {key: quantity(round(value, 4), "mm") for key, value in numbers.items()}
        about = (relation.a, relation.b)
        self.findings.append(Finding(check, about, text, list(poses), given))

    # ---- one overlap ------------------------------------------------------------------------

    def cover(self, a: Body, b: Body, pose: Pose, poses: Sequence[str], both: Any) -> Cover:  # noqa: ANN401 - the kernel's
        """What the stated relations leave of ``both``, the space ``a`` and ``b`` share.

        Raises:
            KernelRefusedError: the kernel failed.
        """
        cover = Cover(both)
        if both is None:
            return cover
        for shank, other in ((a, b), (b, a)):
            fastener = self._fasteners.get(shank.owner)
            if shank.part != solids.SHANK or fastener is None or not other.envelope:
                continue
            if other.owner in (*fastener.through, fastener.into):
                cover.undrawn = f"{other.id} is an envelope, which has no holes drawn"
        for relation in self.record.relations:
            if relation.kind not in COVERING or {relation.a, relation.b} != {a.owner, b.owner}:
                continue
            first, second = (a, b) if relation.a == a.owner else (b, a)
            before = solids.volume_of(cover.left)
            if relation.kind == "thread":
                if first.part == solids.SHANK:
                    self._thread(relation, pose, poses, both, cover)
            elif relation.kind == "press_fit":
                self._press_fit(relation, poses, both, cover)
            elif relation.kind == "crush":
                self._crush(relation, first, pose, poses, both, cover)
            else:
                self._mesh(relation, first, second, pose, both, cover)
            if solids.volume_of(cover.left) < before:
                cover.by.append(name_of(relation))
        return cover

    def _axis(self, point: Vec, axis: Vec, name: str | None, pose: Pose) -> tuple[Vec, Vec]:
        """A point and a direction that move with ``name``, where ``pose`` puts them."""
        start = self.motion.point(point, name, pose)
        end = self.motion.point(plus(point, axis), name, pose)
        return start, minus(end, start)

    def _thread(
        self,
        relation: Relation,
        pose: Pose,
        poses: Sequence[str],
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> None:
        fastener = self._fasteners[relation.a]
        seat, axis = self._axis(fastener.seat, fastener.direction, fastener.moves_with, pose)
        stated, measured = relation.numbers["engagement"], 0.0
        thread = fastener_table.thread(fastener.size)
        outer, inner = thread.diameter + 2 * SKIN_MM, thread.minor_diameter - 2 * SKIN_MM
        at = solids.along(seat, axis)
        for start, end in _stretches(both, seat, axis):
            left = stated - measured
            if left > 0:
                stop = min(end, start + left)
                zone = at * solids.ring(outer, inner, start - SKIN_MM, stop + SKIN_MM)
                cover.left = solids.less(cover.left, zone)
            measured += end - start
        self._need(relation)
        if measured > stated + LENGTH_MM:
            text = (
                f"The {name_of(relation)} is exceeded: it states {stated:g} mm of engagement and "
                f"they meet along {measured:.2f} mm."
            )
            self._found(relation, text, poses, measured=measured, stated=stated)
        elif measured < stated - LENGTH_MM:
            text = (
                f"{relation.a} has too little thread in {relation.b}: {measured:.2f} mm where the "
                f"record states {stated:g} mm."
            )
            self._found(relation, text, poses, HOLE, measured=measured, stated=stated)

    def _press_fit(
        self,
        relation: Relation,
        poses: Sequence[str],
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> None:
        self._need(relation)
        stated = relation.numbers["interference"]
        faces = [(float(face.radius), face.axis_of_rotation) for face in _cylinders(both)]
        if not faces:
            text = f"The {name_of(relation)} covers a round fit, and what they share is not round."
            self._found(relation, text, poses)
            return
        shaft, axis = max(faces, key=lambda found: found[0])
        middle, along = _vec(axis.position), _vec(axis.direction)
        bores = [
            radius
            for radius, other in faces
            if radius < shaft - SIZE_MM / 2 and _off(_vec(other.position), middle, along) < SIZE_MM
        ]
        if not bores:
            # No bore's face bounds what they share: the shaft stands in solid material.
            bores = [0.0]
        measured = 2 * (shaft - max(bores))
        if measured > stated + SIZE_MM or max(bores) == 0:
            text = (
                f"The {name_of(relation)} is exceeded: it states an interference of {stated:g} mm "
                f"on the diameter and they overlap by {measured:.3f} mm."
            )
            self._found(relation, text, poses, measured=measured, stated=stated)
            return
        low, high = solids.extent(both, along)
        base = dot(middle, along)
        zone = solids.ring(
            2 * (shaft + SKIN_MM), 2 * (max(bores) - SKIN_MM), low - base - 1, high - base + 1
        )
        cover.left = solids.less(cover.left, solids.along(middle, along) * zone)

    def _crush(
        self,
        relation: Relation,
        soft: Body,
        pose: Pose,
        poses: Sequence[str],
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> None:
        self._need(relation)
        stated = relation.numbers["depth"]
        origin = (0.0, 0.0, 0.0)
        _, along = self._axis(origin, relation.directions["direction"], soft.moves_with, pose)
        low, high = solids.extent(both, along)
        if high - low <= stated + SIZE_MM:
            cover.left = None
            return
        text = (
            f"The {name_of(relation)} is exceeded: it states a depth of {stated:g} mm and they "
            f"overlap {high - low:.2f} mm deep."
        )
        self._found(relation, text, poses, measured=high - low, stated=stated)

    def _mesh(
        self,
        relation: Relation,
        a: Body,
        b: Body,
        pose: Pose,
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> None:
        axis = relation.directions["axis"]
        one, along = self._axis(relation.points["centre_a"], axis, a.moves_with, pose)
        other, _ = self._axis(relation.points["centre_b"], axis, b.moves_with, pose)
        low, high = solids.extent(both, along)
        zone: Any = None
        roots = []
        for side, centre in (("a", one), ("b", other)):
            base = dot(centre, along)
            start, end = low - base - 1, high - base + 1
            at = solids.along(centre, along)
            tips = at * solids.rod(
                relation.numbers[f"tip_diameter_{side}"] + 2 * SKIN_MM, start, end
            )
            zone = tips if zone is None else solids.common(zone, tips)
            root = relation.numbers[f"root_diameter_{side}"] - 2 * SKIN_MM
            roots.append(at * solids.rod(root, start - 1, end + 1))
        for root in roots:
            zone = solids.less(zone, root)
        if zone is not None:
            cover.left = solids.less(cover.left, zone)

    # ---- what is asked once, after every pair ---------------------------------------------------

    def holds(self, name: str, other: str, gap: float) -> str:
        """The relation that holds ``name`` at ``gap`` from ``other``, or no text.

        One that is stated and too short is a finding, and holds nothing.
        """
        for relation in self.record.relations:
            if relation.kind != "held" or {relation.a, relation.b} != {name, other}:
                continue
            if gap <= relation.numbers["gap"] + SIZE_MM:
                self._need(relation)
                return name_of(relation)
            if id(relation) in self._exceeded:
                return ""
            self._need(relation)
            self._exceeded.add(id(relation))
            stated = relation.numbers["gap"]
            text = (
                f"The {name_of(relation)} is exceeded: it states a gap of {stated:g} mm and they "
                f"are {gap:.2f} mm apart."
            )
            self._found(relation, text, [], measured=gap, stated=stated)
        return ""

    def holders(self, name: str) -> list[str]:
        """The entries a stated relation holds ``name`` to."""
        found = []
        for relation in self.record.relations:
            if relation.kind == "held" and name in (relation.a, relation.b):
                found.append(relation.b if relation.a == name else relation.a)
        return found

    def gears(self, bodies: Sequence[Body]) -> None:
        """Hold each gear mesh to its centre distance, and its centres to the gears' own axes."""
        by_id = {body.id: body for body in bodies}
        for relation in self.record.relations:
            if relation.kind != "gear_mesh" or not {relation.a, relation.b} <= set(by_id):
                continue
            self._need(relation)
            axis = relation.directions["axis"]
            for side in ("a", "b"):
                self._centre(relation, by_id[getattr(relation, side)], side, axis)
            measured: dict[float, list[str]] = {}
            for pose in self.record.poses:
                a, b = by_id[relation.a], by_id[relation.b]
                one, along = self._axis(relation.points["centre_a"], axis, a.moves_with, pose)
                other = self.motion.point(relation.points["centre_b"], b.moves_with, pose)
                measured.setdefault(round(_off(other, one, along), 4), []).append(pose.id)
            for apart, poses in measured.items():
                self._apart(relation, apart, poses)

    def _apart(self, relation: Relation, apart: float, poses: Sequence[str]) -> None:
        stated = relation.numbers["centre_distance"]
        reach = (relation.numbers["tip_diameter_a"] + relation.numbers["tip_diameter_b"]) / 2
        if abs(apart - stated) > LENGTH_MM:
            text = (
                f"The {name_of(relation)} states {stated:g} mm between the centres; they are "
                f"{apart:.2f} mm apart."
            )
            self._found(relation, text, poses, measured=apart, stated=stated)
        if apart >= reach:
            text = (
                f"The teeth of {relation.a} and {relation.b} do not reach each other: the centres "
                f"are {apart:.2f} mm apart and the tips reach {reach:g} mm."
            )
            self._found(relation, text, poses, measured=apart, reach=reach)

    def _centre(self, relation: Relation, gear: Body, side: str, axis: Vec) -> None:
        centre = relation.points[f"centre_{side}"]
        for face in _cylinders(gear.outer):
            own = face.axis_of_rotation
            along = abs(dot(_vec(own.direction), axis))
            if along >= ALONG and _off(centre, _vec(own.position), axis) <= LENGTH_MM:
                return
        text = (
            f"The {name_of(relation)} puts {gear.id}'s centre where no round face of it has its "
            "axis, so the distance between the centres is not decided."
        )
        self._found(relation, text, [], NOT_DECIDED)

    def unneeded(self) -> None:
        """A finding for each relation that no pair, in any pose, needed."""
        for relation in self.record.relations:
            if relation.kind == "clearance" or id(relation) in self._needed:
                continue
            text = (
                f"The {name_of(relation)} is not needed: in no pose do they share the space, or "
                "keep the distance, it speaks of. Take it out, or see whether a piece is misplaced."
            )
            self._found(relation, text, [])

    # ---- holes ------------------------------------------------------------------------------

    def holes(self, bodies: Sequence[Body]) -> None:
        """Hold every screw to its holes and its nut, as the pieces stand in the first pose."""
        pose = self.record.poses[0]
        by_id = {body.id: body for body in bodies}
        for fastener in self.record.fasteners:
            self._nut(fastener)
            for name in (*fastener.through, fastener.into):
                body = by_id.get(name or "")
                # An envelope has no holes to measure; its overlap with the shank says so.
                if body is None or body.envelope:
                    continue
                shape = self.motion.shape(body.outer, body.moves_with, pose)
                found = self._around(fastener, shape, pose)
                whole = [one for one in found if one.turn >= ROUND]
                if found and not whole:
                    text = (
                        f"The opening in {name} that {fastener.id} is in is not a whole round "
                        "hole, so its size and place are not decided."
                    )
                    self._say(NOT_DECIDED, fastener, body.id, text)
                elif not whole:
                    text = f"There is no round hole in {name} around {fastener.id}."
                    self._say(HOLE, fastener, body.id, text)
                elif name == fastener.into:
                    self._tapped(fastener, body.id, min(whole, key=lambda one: one.diameter))
                else:
                    self._clear(fastener, body.id, whole)

    def _say(self, check: str, fastener: Fastener, name: str, text: str, **numbers: float) -> None:
        given = {key: quantity(round(value, 4), "mm") for key, value in numbers.items()}
        self.findings.append(Finding(check, (fastener.id, name), text, [], given))

    def _nut(self, fastener: Fastener) -> None:
        place = solids.stack(fastener)
        if place.nut_end is None or place.tip >= place.nut_end - SIZE_MM:
            return
        short = place.nut_end - place.tip
        text = (
            f"{fastener.id} is too short for its nut: its tip ends {short:.2f} mm before the nut's "
            "far face."
        )
        self._say(HOLE, fastener, fastener.id, text, short_by=short)

    def _tapped(self, fastener: Fastener, name: str, hole: Round) -> None:
        thread = fastener_table.thread(fastener.size)
        size = f"{name}'s hole for {fastener.id} is {hole.diameter:.3f} mm wide, too"
        if hole.diameter < thread.minor_diameter - SIZE_MM:
            text = (
                f"{size} narrow to tap {fastener.size}: the thread's minor diameter is "
                f"{thread.minor_diameter:g} mm (ISO 724)."
            )
            self._say(HOLE, fastener, name, text, hole=hole.diameter)
        elif hole.diameter > thread.pitch_diameter + SIZE_MM:
            text = (
                f"{size} wide to hold {fastener.size}: past the thread's pitch diameter, "
                f"{thread.pitch_diameter:g} mm (ISO 724), less than half of its flank is left."
            )
            self._say(HOLE, fastener, name, text, hole=hole.diameter)
        if hole.off > OFF_AXIS_MM:
            text = f"{name}'s hole for {fastener.id} is {hole.off:.2f} mm off the screw's axis."
            self._say(HOLE, fastener, name, text, off=hole.off)

    def _clear(self, fastener: Fastener, name: str, holes: Sequence[Round]) -> None:
        thread = fastener_table.thread(fastener.size)
        least = thread.clearance["fine"]
        narrow = min(holes, key=lambda one: one.diameter)
        if narrow.diameter < least - SIZE_MM:
            text = (
                f"{name}'s hole for {fastener.id} is {narrow.diameter:.2f} mm wide, too small for "
                f"{fastener.size}: the finest clearance hole of ISO 273 is {least:g} mm."
            )
            self._say(HOLE, fastener, name, text, hole=narrow.diameter)
            return
        tight = max(holes, key=lambda one: one.off - (one.diameter - thread.diameter) / 2)
        play = (tight.diameter - thread.diameter) / 2
        if tight.off > play + SIZE_MM:
            text = (
                f"{name}'s hole for {fastener.id} is {tight.off:.2f} mm off the screw's axis, more "
                f"than the {play:.2f} mm of play on each side."
            )
            self._say(HOLE, fastener, name, text, off=tight.off, play_each_side=play)

    def _around(self, fastener: Fastener, shape: Any, pose: Pose) -> list[Round]:  # noqa: ANN401 - the kernel's
        """The round openings of ``shape`` that the screw's shank lies in."""
        seat, axis = self._axis(fastener.seat, fastener.direction, fastener.moves_with, pose)
        place = solids.stack(fastener)
        base = dot(seat, axis)
        found: dict[tuple[float, ...], list[float]] = {}
        for face in _cylinders(shape):
            own = face.axis_of_rotation
            middle, along = _vec(own.position), _vec(own.direction)
            radius = float(face.radius)
            if abs(dot(along, axis)) < ALONG or not _inward(face, middle, along):
                continue
            low, high = (edge - base for edge in solids.extent(face, axis))
            start, end = max(low, place.head), min(high, place.tip)
            if end - start <= LENGTH_MM:
                continue
            off = max(_off(plus(seat, axis, at), middle, along) for at in (start, end))
            if off >= radius:
                continue
            # Faces about one axis, a hole split along it or cut in two, are one opening. The two
            # ends of a slot are not: they lie about two.
            way = minus(middle, seat)
            foot = plus(way, axis, -dot(way, axis))
            key = (round(radius, 3), *(round(number, 2) + 0.0 for number in foot))
            turn = float(face.area) / (2 * math.pi * radius * (high - low))
            found.setdefault(key, [radius, off, 0.0])[2] += turn
        return [Round(2 * radius, off, turn) for radius, off, turn in found.values()]


def _cylinders(shape: Any) -> list[Any]:  # noqa: ANN401 - the kernel's
    return [face for face in shape.faces() if face.geom_type.name == "CYLINDER"]


def _vec(vector: Any) -> Vec:  # noqa: ANN401 - a vector of the kernel's
    return float(vector.X), float(vector.Y), float(vector.Z)


def _off(point: Vec, middle: Vec, along: Vec) -> float:
    """How far ``point`` lies from the line through ``middle`` along ``along``."""
    way = minus(point, middle)
    return math.hypot(*plus(way, along, -dot(way, along)))


def _inward(face: Any, middle: Vec, along: Vec) -> int:  # noqa: ANN401 - the kernel's
    """1 where the round ``face`` looks at its own axis, as a hole's does, and 0 for a shaft's."""
    point = face.position_at(0.5, 0.5)
    way = minus(_vec(point), middle)
    out = plus(way, along, -dot(way, along))
    return int(dot(out, _vec(face.normal_at(point))) < 0)


def _stretches(shape: Any, seat: Vec, axis: Vec) -> list[tuple[float, float]]:  # noqa: ANN401 - the kernel's
    """Where ``shape``'s solids lie along a screw, in mm from its seat, joined where they meet."""
    base = dot(seat, axis)
    spans = sorted(
        (low - base, high - base)
        for low, high in (solids.extent(solid, axis) for solid in solids.solids_of(shape))
    )
    joined: list[tuple[float, float]] = []
    for low, high in spans:
        if joined and low <= joined[-1][1] + SIZE_MM:
            joined[-1] = (joined[-1][0], max(joined[-1][1], high))
        else:
            joined.append((low, high))
    return joined
