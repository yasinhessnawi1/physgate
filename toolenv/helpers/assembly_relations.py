"""The relations a record states, each checked against the solids, and the holes screws are in.

Some pieces share space on purpose. A relation says which, and how much, and covers that and no
more; what is left over is a clash like any other:

- **thread**: the ring between the thread's minor and nominal diameter, around the screw's shank
  alone, along the stated length of engagement from the head's side. A head, a nut or a washer is
  another body and is never asked about a thread. The length is measured on lines along the thread,
  all around it: in a round wall they differ, and the stated one lies between the least and the
  most;
- **press fit**: the ring between the shaft and the bore, where the difference of their diameters
  is no more than stated; deeper than that, it covers nothing. Where two pieces meet in several
  such rings, each is held to the one statement;
- **crush** (foam, tape): what lies no deeper than stated under the face of the soft piece, along
  the stated direction. What is buried further in is not covered, however thin it is;
- **gear mesh**: the space inside both gears' tip circles. It covers nothing unless the circles
  are the gears' own: each centre on the axis of a round face, a round face as wide as the stated
  tips, a root that could be a gear's, and neither gear's tips past the other's root at the
  distance the two centres are measured to be apart;
- **held**: covers no overlap. It says why a piece that touches nothing does not fall, across a gap
  no wider than the stated one, nor than what is not drawn could bridge.

What each of them covered is listed in the report, with its amount and the reason the record gives.
A relation that is exceeded, or that nothing in any pose needs, is a finding: a stale excuse hides
the next fault.

**Holes.** A hole is read off the solid: a round, inward face around the screw. A screw must pass
the holes it goes through: one no wider than the thread's nominal diameter, the most its shank may
measure (ISO 4762), is a finding, and one off its middle by more than half the play is another. A
hole it does pass that is narrower than ISO 273's fine series is a note, with its play: it is close,
and may be meant to be. An opening that is not one round hole, a slot, is a note where there is
material on both sides of the screw and room between. The hole a screw goes into lies between the
thread's minor and pitch diameter (ISO 724). The standard gives no tap drill, so that upper bound is
this check's own choice: past the pitch diameter less than half of the thread's flank is left to
hold. An envelope has no holes drawn, so what a screw does in one is not decided.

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
from assembly_numbers import (  # noqa: E402
    HOLD_MM,
    LEAST_ROOT,
    LENGTH_MM,
    OFF_AXIS_MM,
    OWN_AXIS_DEG,
    ROUND,
    SHARED_MM3,
    SIZE_MM,
    SKIN_MM,
    WAYS,
)
from assembly_record import Fastener, Pose, Record, Relation, Vec  # noqa: E402
from assembly_solids import (  # noqa: E402
    Body,
    Finding,
    Motion,
    angle,
    dot,
    minus,
    plus,
)
from result_file import quantity  # noqa: E402

RELATION, HOLE, NOT_DECIDED = "relation", "hole", "not decided"
NOTE = "note"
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
#: How many times a depth that no statement covers is halved to find it.
HALVINGS = 16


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
        self.notes: list[Finding] = []
        self.covered: list[dict[str, Any]] = []
        self._own: dict[tuple[int, float], str] = {}
        self._needed: set[int] = set()
        self._exceeded: set[int] = set()
        self._fasteners = {fastener.id: fastener for fastener in record.fasteners}

    def _need(self, relation: Relation) -> None:
        self._needed.add(id(relation))

    def _covers(
        self, relation: Relation, between: tuple[str, str], poses: Sequence[str], amount: Any
    ) -> None:
        """Keep what ``relation`` excused, once for the poses in which it is the same."""
        for known in self.covered:
            if (known["relation"], known["between"], known["amount"]) == (
                name_of(relation),
                list(between),
                amount,
            ):
                known["poses"] += [pose for pose in poses if pose not in known["poses"]]
                return
        self.covered.append(
            {
                "relation": name_of(relation),
                "between": list(between),
                "amount": amount,
                "poses": list(poses),
                "stated": {key: quantity(n, "mm") for key, n in relation.numbers.items()},
                "reason": relation.reason,
            }
        )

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
            covered = before - solids.volume_of(cover.left)
            if covered > 0:
                cover.by.append(name_of(relation))
                amount = quantity(round(covered, 4), "mm**3")
                self._covers(relation, (a.id, b.id), poses, amount)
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
        stated = relation.numbers["engagement"]
        thread = fastener_table.thread(fastener.size)
        outer, inner = thread.diameter + 2 * SKIN_MM, thread.minor_diameter - 2 * SKIN_MM
        at = solids.along(seat, axis)
        stretches = _stretches(both, seat, axis)
        low, high = stretches[0][0] - 1, stretches[-1][1] + 1
        lines = solids.chords(both, at, thread.diameter / 2 - SKIN_MM, low, high)
        # A line that meets nothing, along a groove or past an edge, says nothing of the length.
        least, most = min((line for line in lines if line > 0), default=0.0), max(lines)
        # In a round wall the thread starts sooner on one side: what it starts sooner by is its own.
        left = stated + math.fsum(end - start for start, end in stretches) - least
        for start, end in stretches:
            if left > 0:
                zone = at * solids.ring(
                    outer, inner, start - SKIN_MM, min(end, start + left) + SKIN_MM
                )
                cover.left = solids.less(cover.left, zone)
            left -= end - start
        self._need(relation)
        if least > stated + LENGTH_MM:
            text = (
                f"The {name_of(relation)} is exceeded: it states {stated:g} mm of engagement and "
                f"they meet along {least:.2f} mm."
            )
            self._found(relation, text, poses, measured=least, stated=stated)
        elif most < stated - LENGTH_MM:
            text = (
                f"{relation.a} has too little thread in {relation.b}: {most:.2f} mm where the "
                f"record states {stated:g} mm."
            )
            self._found(relation, text, poses, HOLE, measured=most, stated=stated)

    def _press_fit(
        self,
        relation: Relation,
        poses: Sequence[str],
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> None:
        self._need(relation)
        stated = relation.numbers["interference"]
        deepest: float | None = None
        for solid in solids.solids_of(both):
            faces = [(float(face.radius), face.axis_of_rotation) for face in _cylinders(solid)]
            if not faces:
                text = f"The {name_of(relation)} covers a round fit, and what they share is not"
                self._found(relation, f"{text} round.", poses)
                continue
            shaft, axis = max(faces, key=lambda found: found[0])
            middle, along = _vec(axis.position), _vec(axis.direction)
            # Where no bore's face bounds what they share, the shaft stands in solid material.
            bore = max(
                (
                    radius
                    for radius, other in faces
                    if radius < shaft - SIZE_MM / 2
                    and _off(_vec(other.position), middle, along) < SIZE_MM
                ),
                default=0.0,
            )
            measured = 2 * (shaft - bore)
            if measured > stated + SIZE_MM or bore == 0:
                deepest = max(deepest or 0.0, measured)
                continue
            low, high = (edge - dot(middle, along) for edge in solids.extent(solid, along))
            zone = solids.ring(2 * (shaft + SKIN_MM), 2 * (bore - SKIN_MM), low - 1, high + 1)
            cover.left = solids.less(cover.left, solids.along(middle, along) * zone)
        if deepest is not None:
            text = (
                f"The {name_of(relation)} is exceeded: it states an interference of {stated:g} mm "
                f"on the diameter and they overlap by {deepest:.3f} mm."
            )
            self._found(relation, text, poses, measured=deepest, stated=stated)

    def _crush(
        self,
        relation: Relation,
        soft: Body,
        pose: Pose,
        poses: Sequence[str],
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> None:
        from build123d import Location, Vector

        self._need(relation)
        stated = relation.numbers["depth"]
        way = self.motion.way(relation.directions["direction"], soft.moves_with, pose)
        foam = self.motion.shape(soft.outer, soft.moves_with, pose)

        def under(depth: float) -> Any:  # noqa: ANN401 - the kernel's
            """What of the overlap lies deeper than ``depth`` under the soft piece's own face."""
            return solids.common(both, foam.moved(Location(Vector(*way) * depth)))

        deeper = solids.thick(under(stated + SIZE_MM))
        cover.left = solids.common(cover.left, deeper)
        if solids.volume_of(deeper) <= SHARED_MM3:
            return
        low, high = stated, stated + _length(foam, way)
        for _ in range(HALVINGS):
            middle = (low + high) / 2
            if under(middle) is None:
                high = middle
            else:
                low = middle
        text = (
            f"The {name_of(relation)} is exceeded: it states a depth of {stated:g} mm and they "
            f"overlap down to {low:.2f} mm under {relation.a}'s face."
        )
        self._found(relation, text, poses, measured=low, stated=stated)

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
        other = self.motion.point(relation.points["centre_b"], b.moves_with, pose)
        if self._not_its_own(relation, a, b, _off(other, one, along)):
            return
        low, high = solids.extent(both, along)
        zone: Any = both
        for side, centre in (("a", one), ("b", other)):
            base = dot(centre, along)
            tips = solids.rod(
                relation.numbers[f"tip_diameter_{side}"] + 2 * SKIN_MM,
                low - base - 1,
                high - base + 1,
            )
            zone = solids.common(zone, solids.along(centre, along) * tips)
        cover.left = solids.less(cover.left, zone)

    def _not_its_own(self, relation: Relation, a: Body, b: Body, apart: float) -> str:
        """Why the stated circles are not those of the gears ``apart`` from each other, or no text.

        With them held, no part of one gear's tip circle lies inside the other's root circle, so
        what the two tip circles share is where the teeth are and nothing else.
        """
        key = (id(relation), round(apart, 4))
        if key not in self._own:
            self._own[key] = self._why_not_its_own(relation, a, b, apart)
        return self._own[key]

    def _why_not_its_own(self, relation: Relation, a: Body, b: Body, apart: float) -> str:
        numbers, axis = relation.numbers, relation.directions["axis"]
        for side, gear in (("a", a), ("b", b)):
            tips, root = numbers[f"tip_diameter_{side}"], numbers[f"root_diameter_{side}"]
            own = _about(gear.outer, relation.points[f"centre_{side}"], axis)
            if not own:
                return (
                    f"puts {gear.id}'s centre where no round face of it has its axis, so the "
                    "distance between the centres is not decided"
                )
            if min(abs(size - tips) for size in own) > LENGTH_MM + 2 * gear.bigger:
                return (
                    f"states a tip diameter of {tips:g} mm for {gear.id}, which has no round face "
                    f"of that size about that centre; its widest is {max(own):.2f} mm"
                )
            if root < LEAST_ROOT * tips:
                return (
                    f"states a root diameter of {root:g} mm for {gear.id}, which is no gear's with "
                    f"tips of {tips:g} mm"
                )
        for side, other in (("a", "b"), ("b", "a")):
            reach = (numbers[f"tip_diameter_{side}"] + numbers[f"root_diameter_{other}"]) / 2
            if reach > apart + LENGTH_MM:
                return (
                    f"has the tips of one gear reach past the root of the other: together they "
                    f"measure {reach:.2f} mm from the centres, which are {apart:.2f} mm apart"
                )
        return ""

    # ---- what is asked once, after every pair ---------------------------------------------------

    def holds(self, body: Body, other: Body, gap: float, pose: str) -> str:
        """The relation that holds ``body`` at ``gap`` from ``other``, or no text.

        One that is stated and too short, or that reaches further than what is not drawn could
        bridge, is a finding, and holds nothing.
        """
        for relation in self.record.relations:
            if relation.kind != "held" or {relation.a, relation.b} != {body.owner, other.owner}:
                continue
            stated = relation.numbers["gap"]
            if gap <= min(stated, HOLD_MM) + SIZE_MM:
                self._need(relation)
                amount = quantity(round(gap, 4), "mm")
                self._covers(relation, (body.id, other.id), [pose], amount)
                return name_of(relation)
            if id(relation) in self._exceeded:
                return ""
            self._need(relation)
            self._exceeded.add(id(relation))
            text = (
                f"The {name_of(relation)} is exceeded: it states a gap of {stated:g} mm and they "
                f"are {gap:.2f} mm apart."
            )
            if gap <= stated + SIZE_MM:
                text = (
                    f"The {name_of(relation)} states a gap of {stated:g} mm, and holds nothing "
                    f"across more than {HOLD_MM:g} mm: what bridges more is a piece of its own, "
                    "and belongs in the record."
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
            a, b = by_id[relation.a], by_id[relation.b]
            measured: dict[float, list[str]] = {}
            for pose in self.record.poses:
                one, along = self._axis(relation.points["centre_a"], axis, a.moves_with, pose)
                other = self.motion.point(relation.points["centre_b"], b.moves_with, pose)
                measured.setdefault(round(_off(other, one, along), 4), []).append(pose.id)
            for apart, poses in measured.items():
                self._apart(relation, apart, poses)
                why = self._not_its_own(relation, a, b, apart)
                if why:
                    check = NOT_DECIDED if why.endswith(NOT_DECIDED) else RELATION
                    text = f"The {name_of(relation)} covers nothing: it {why}."
                    self._found(relation, text, poses, check)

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

    def holes(self, fastener: Fastener, bodies: Sequence[Body]) -> None:
        """Hold one screw to its holes and its nut, as the pieces stand in the first pose.

        Raises:
            KernelRefusedError: the kernel failed.
        """
        pose = self.record.poses[0]
        by_id = {body.id: body for body in bodies}
        shank = by_id.get(f"{fastener.id} {solids.SHANK}")
        for name in (*fastener.through, fastener.into):
            body = by_id.get(name or "")
            if body is None or shank is None:
                continue
            seat, axis = self._axis(fastener.seat, fastener.direction, fastener.moves_with, pose)
            shape = self.motion.shape(body.outer, body.moves_with, pose)
            low, high = (edge - dot(seat, axis) for edge in solids.extent(shape, axis))
            place = solids.stack(fastener)
            if low >= place.tip - SIZE_MM or high <= place.head + SIZE_MM:
                text = f"{fastener.id} does not reach into {name}, which the record puts it in."
                self._say(HOLE, fastener, body.id, text)
                continue
            if body.envelope:
                text = (
                    f"{fastener.id}'s hole in {name} is not decided: {name} is an envelope, which "
                    "has no holes drawn."
                )
                self._say(NOT_DECIDED, fastener, body.id, text)
                continue
            found = self._around(fastener, shape, pose)
            whole = [one for one in found if one.turn >= ROUND]
            if whole and name == fastener.into:
                self._tapped(fastener, body.id, min(whole, key=lambda one: one.diameter))
            elif whole:
                self._clear(fastener, body.id, whole)
            else:
                self._open(fastener, body, shank, shape, pose)

    def _open(self, fastener: Fastener, body: Body, shank: Body, shape: Any, pose: Pose) -> None:  # noqa: ANN401 - the kernel's
        """Say what an opening is that is not one round hole: a slot, or nothing at all."""
        seat, axis = self._axis(fastener.seat, fastener.direction, fastener.moves_with, pose)
        place, at = solids.stack(fastener), solids.along(seat, axis)
        width = fastener_table.thread(fastener.size).diameter
        # The material within one more shank's width of the screw, all around it.
        near = solids.common(shape, at * solids.rod(2 * width, place.head, place.tip))
        moved = self.motion.shape(shank.outer, shank.moves_with, pose)
        inside = solids.volume_of(solids.common(shape, moved)) > 0
        if inside or near is None or _around_both_ways(near, seat, at) < width / 2:
            text = f"There is no hole in {body.id} that {fastener.id} is in."
            self._say(HOLE, fastener, body.id, text)
            return
        room = solids.distance(shape, moved)
        text = (
            f"The opening in {body.id} around {fastener.id} is not one round hole; the screw has "
            f"{room:.2f} mm of room in it on its nearest side."
        )
        if body.id == fastener.into:
            text = f"{text} It has no thread there."
            self._say(HOLE, fastener, body.id, text, room=room)
            return
        self._say(NOTE, fastener, body.id, text, room=room)

    def _say(self, check: str, fastener: Fastener, name: str, text: str, **numbers: float) -> None:
        given = {key: quantity(round(value, 4), "mm") for key, value in numbers.items()}
        kept = self.notes if check == NOTE else self.findings
        kept.append(Finding(check, (fastener.id, name), text, [], given))

    def nut(self, fastener: Fastener) -> None:
        """Say so where ``fastener`` ends inside its nut."""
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
        room = narrow.diameter - thread.diameter
        if room <= SIZE_MM:
            text = (
                f"{name}'s hole for {fastener.id} is {narrow.diameter:.2f} mm wide, and the screw "
                f"cannot pass it: a shank of {fastener.size} may measure {thread.diameter:g} mm "
                "(ISO 4762)."
            )
            self._say(HOLE, fastener, name, text, hole=narrow.diameter)
            return
        if narrow.diameter < least - SIZE_MM:
            text = (
                f"{name}'s hole for {fastener.id} is {narrow.diameter:.2f} mm wide: the screw "
                f"passes with {room:.2f} mm of play, and the finest clearance hole of ISO 273 is "
                f"{least:g} mm."
            )
            self._say(NOTE, fastener, name, text, hole=narrow.diameter, play=room)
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
            if angle(along, axis) > OWN_AXIS_DEG or _outward(face, middle, along) >= 0:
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


def _length(shape: Any, axis: Vec) -> float:  # noqa: ANN401 - the kernel's
    """How long ``shape`` is along ``axis``."""
    low, high = solids.extent(shape, axis)
    return high - low


def _off(point: Vec, middle: Vec, along: Vec) -> float:
    """How far ``point`` lies from the line through ``middle`` along ``along``."""
    way = minus(point, middle)
    return math.hypot(*plus(way, along, -dot(way, along)))


def _outward(face: Any, middle: Vec, along: Vec) -> float:  # noqa: ANN401 - the kernel's
    """How far the round ``face`` looks away from its own axis: below zero for a hole's."""
    point = face.position_at(0.5, 0.5)
    way = minus(_vec(point), middle)
    return dot(plus(way, along, -dot(way, along)), _vec(face.normal_at(point)))


def _about(shape: Any, centre: Vec, axis: Vec) -> list[float]:  # noqa: ANN401 - the kernel's
    """The diameters of ``shape``'s round faces about the line through ``centre`` along ``axis``."""
    found = []
    for face in _cylinders(shape):
        own = face.axis_of_rotation
        lean = angle(_vec(own.direction), axis)
        if lean <= OWN_AXIS_DEG and _off(centre, _vec(own.position), axis) <= LENGTH_MM:
            found.append(2 * float(face.radius))
    return found


def _around_both_ways(near: Any, seat: Vec, at: Any) -> float:  # noqa: ANN401 - the kernel's
    """How far ``near``, what lies around a screw, reaches past its axis on the shorter side.

    It is the least of several ways across. An opening has material on both sides whichever way it
    is looked across; the edge of a plate, in some way, on one side alone.
    """
    from build123d import Rot

    found = []
    for index in range(WAYS):
        way = _across(at * Rot(0, 0, 180 * index / WAYS))
        low, high = solids.extent(near, way)
        found += [high - dot(seat, way), dot(seat, way) - low]
    return min(found)


def _across(place: Any) -> Vec:  # noqa: ANN401 - the kernel's
    """The direction of ``place``'s own x."""
    from build123d import Plane

    return _vec(Plane(place).x_dir)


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
