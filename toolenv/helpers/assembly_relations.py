"""The relations a record states, each checked against the solids, and the holes screws are in.

Some pieces share space on purpose. A relation says which, and how much, and covers that and no
more; what is left over is a clash like any other:

- **thread**: the ring between the thread's minor and nominal diameter, around the screw's shank
  alone, along the stated length of engagement from the head's side. Where all that is left lies
  further in by no more than a tapped hole may lie off the screw's axis, that is covered too. A
  head, a nut or a washer is another body and is never asked about a thread. The length is measured
  on lines along the thread, all around it: in a round wall they differ, and the stated one lies
  between the least and the most;
- **press fit**: the ring between the shaft and the bore, where the difference of their diameters
  is no more than stated, nor than the tightest fit of that diameter in ISO 286
  (:data:`fastener_table.TIGHTEST`); deeper than that, it covers nothing. Where two pieces meet in
  several such rings, each is held to the one statement;
- **crush** (foam, tape): what lies no deeper than stated under the face of the soft piece, along
  the stated direction. What is buried further in is not covered, however thin it is; and where the
  soft piece is pressed in by more than a share of its own thickness there, nothing is;
- **gear mesh**: the space inside both gears' tip circles. Tips, roots and the distance between the
  centres follow from the stated module and numbers of teeth (ISO 53's basic rack) and are held to
  the solids: circles about each gear's axis must cross as many teeth as stated, at the tips, at the
  pitch circle and at the depth the other gear's tips reach, and the teeth must take half of the
  pitch circle, and no more than that at their tips. Where the solids are other gears than
  that, or have no teeth, whether they clash is not decided; where they are those gears at another
  distance, it is a clash. Where a tooth stands beside the other's tooth is not looked at;
- **other gears** (crossing axes, shifted teeth): covers nothing and leaves the pair not decided;
- **held**: covers no overlap. It says why a piece that touches nothing does not fall, across a gap
  no wider than the stated one, nor than what is not drawn could bridge; and for a screw's head, nut
  or washer, no wider than one turn of its thread.

What each of them covered is listed in the report, with its amount and the reason the record gives.
A relation that is exceeded, or that nothing in any pose needs, is a finding: a stale excuse hides
the next fault.

**Holes.** A hole is read off the solid: a round, inward face around the screw. A screw must pass
the holes it goes through: one no wider than the thread's nominal diameter, the most its shank may
measure (ISO 4762), is a finding; so is one wider than ISO 273's coarse series, where the screw may
be the wrong one, and one off its middle by more than half the play. A
hole it does pass that is narrower than ISO 273's fine series is a note, with its play: it is close,
and may be meant to be. An opening that is not one round hole, a slot, is a note where there is
material on both sides of the screw and room between. The hole a screw goes into lies between the
thread's minor and pitch diameter (ISO 724). The standard gives no tap drill, so that upper bound is
this check's own choice: past the pitch diameter less than half of the thread's flank is left to
hold. An envelope has no holes drawn, so what a screw does in one is not decided. A screw with less
thread than its material usually needs is a finding though the record states it so, and so is one
that ends far past what holds it. Where a pose moves a screw to its piece, each place is looked at.

This file runs on the tool environment's interpreter and imports nothing of the harness.
"""

from __future__ import annotations

import math
import os
import sys
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import assembly_solids as solids  # noqa: E402
import fastener_table  # noqa: E402
from assembly_numbers import (  # noqa: E402
    CRUSHED,
    HOLD_MM,
    HOLD_TURNS,
    LEAST_TEETH,
    LENGTH_MM,
    OFF_AXIS_MM,
    OWN_AXIS_DEG,
    PARALLEL_DEG,
    ROUND,
    SHARED_MM3,
    SIZE_MM,
    SKIN_MM,
    STICK_OUT,
    STICK_OUT_MOST,
    TOOTH_ROOT,
    TOOTH_SHARE,
    TOOTH_SHARE_OFF,
    TOOTH_TIP,
    WAYS,
    WHOLE,
)
from assembly_record import Fastener, Pose, Record, Relation, Vec  # noqa: E402
from assembly_solids import (  # noqa: E402
    Body,
    Finding,
    KernelRefusedError,
    Motion,
    Work,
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
    "other_gears": "gear pair",
    "held": "hold",
    "clearance": "clearance",
}
#: What is said of a gear where it lies within its roots: a hub.
NARROWER = "narrower"
#: The most circles that are drawn through one gear at one level to count its teeth.
CIRCLES = len(("inner", "roots", "middle", "tips", "past"))
COVERING = ("thread", "press_fit", "crush", "gear_mesh", "other_gears")
#: Where along a screw's way through a hole its wall is looked at, as parts of that way.
LEVELS = (0.25, 0.5, 0.75)
#: How many times a depth that no statement covers is halved to find it.
HALVINGS = 16


@dataclass
class Cover:
    """What relations leave of an overlap, which of them covered some, and what stays unknown."""

    left: Any
    by: list[str] = field(default_factory=list)
    undrawn: str = ""
    unsure: str = ""


@dataclass(frozen=True)
class Teeth:
    """Why a stated mesh is not that of two gears as they stand, and which finding that makes.

    ``shared`` is how much of their width runs together, and ``narrow`` the narrower one's.
    """

    why: str = ""
    check: str = RELATION
    shared: float = 0.0
    narrow: float = 0.0


@dataclass(frozen=True)
class Round:
    """A round hole around a screw: its diameter, how far off its middle is, how full its turn.

    ``turn`` is the part of a circle its wall goes round where it goes round most of it.
    """

    diameter: float
    off: float
    turn: float


def name_of(relation: Relation) -> str:
    """A relation as the report names it."""
    return f"{SAID[relation.kind]} of {relation.a} and {relation.b}"


class Relations:
    """The relations of one record, and what became of each as its pairs were measured."""

    def __init__(self, record: Record, motion: Motion, work: Work) -> None:
        """Keep ``record``'s relations; nothing is measured yet. ``work`` counts what will be."""
        self.record = record
        self.motion = motion
        self.work = work
        self._between: dict[frozenset[str], list[Relation]] = {}
        for relation in record.relations:
            self._between.setdefault(frozenset((relation.a, relation.b)), []).append(relation)
        self.findings: list[Finding] = []
        self.notes: list[Finding] = []
        self.covered: list[dict[str, Any]] = []
        self._teeth: dict[tuple[Any, ...], Teeth] = {}
        self._told: set[tuple[Any, ...]] = set()
        self._needed: set[int] = set()
        self._too_far: dict[tuple[int, str], dict[str, float]] = {}
        self._when: list[str] = []
        self._fasteners = {fastener.id: fastener for fastener in record.fasteners}

    def _need(self, relation: Relation) -> None:
        self._needed.add(id(relation))

    def _covers(
        self,
        relation: Relation,
        between: tuple[str, str],
        poses: Sequence[str],
        amount: Any,  # noqa: ANN401 - a quantity
        measured: Mapping[str, Any] | None = None,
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
        stated: dict[str, Any] = {key: quantity(n, "mm") for key, n in relation.numbers.items()}
        stated |= {key: quantity(n, "1") for key, n in relation.counts.items()}
        self.covered.append(
            {
                "relation": name_of(relation),
                "between": list(between),
                "amount": amount,
                "poses": list(poses),
                "stated": stated,
                "measured": dict(measured or {}),
                "material": relation.material,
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
        for relation in self._of(a, b):
            if relation.kind not in COVERING:
                continue
            self.work.measure()
            first, second = (a, b) if relation.a == a.owner else (b, a)
            before, measured = solids.volume_of(cover.left), {}
            if relation.kind == "thread":
                if first.part == solids.SHANK:
                    measured = self._thread(relation, pose, poses, both, cover)
            elif relation.kind == "press_fit":
                measured = self._press_fit(relation, poses, both, cover)
            elif relation.kind == "crush":
                measured = self._crush(relation, first, pose, poses, both, cover)
            elif relation.kind == "gear_mesh":
                self._mesh(relation, first, second, pose, both, cover)
            else:
                self._need(relation)
                cover.unsure = (
                    "they are stated to be gears this check cannot judge, with crossing axes or "
                    f"teeth that are shifted or not drawn ({relation.reason})"
                )
            covered = before - solids.volume_of(cover.left)
            if covered > 0:
                cover.by.append(name_of(relation))
                amount = quantity(round(covered, 4), "mm**3")
                self._covers(relation, (a.id, b.id), poses, amount, measured)
        return cover

    def _of(self, a: Body, b: Body) -> list[Relation]:
        """The relations stated between the entries of ``a`` and ``b``."""
        return self._between.get(frozenset((a.owner, b.owner)), [])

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
    ) -> dict[str, Any]:
        fastener = self._fasteners[relation.a]
        seat, axis = self._axis(fastener.seat, fastener.direction, fastener.moves_with, pose)
        stated = relation.numbers["engagement"]
        thread = fastener_table.thread(fastener.size)
        outer, inner = thread.diameter + 2 * SKIN_MM, thread.minor_diameter - 2 * SKIN_MM
        at = solids.along(seat, axis)
        stretches = _stretches(both, seat, axis)
        low, high = stretches[0][0] - 1, stretches[-1][1] + 1
        lines = solids.chords(both, at, thread.diameter / 2 - SKIN_MM, low, high, self.work)
        # A line that meets nothing, along a groove or past an edge, says nothing of the length.
        least, most = min((line for line in lines if line > 0), default=0.0), max(lines)
        # In a round wall the thread starts sooner on one side: what it starts sooner by is its own.
        left = stated + math.fsum(end - start for start, end in stretches) - least
        beside = cover.left
        for start, end in stretches:
            if left > 0:
                self.work.measure(2)
                low, high = start - SKIN_MM, min(end, start + left) + SKIN_MM
                cover.left = solids.less(cover.left, at * solids.ring(outer, inner, low, high))
                wide = solids.ring(outer, inner - 2 * OFF_AXIS_MM, low, high)
                beside = solids.less(beside, at * wide)
            left -= end - start
        if solids.volume_of(beside) <= SHARED_MM3:
            # All that is left is the wall of a hole no further off the axis than one may be.
            cover.left = beside
        self._need(relation)
        if least > stated + LENGTH_MM:
            text = (
                f"The {name_of(relation)} is exceeded: it states {stated:g} mm of engagement and "
                f"they meet along {least:.2f} mm."
            )
            self._found(relation, text, poses, measured=least, stated=stated)
        self._enough(relation, fastener, least, most, poses)
        return {"thread": quantity(round(least, 4), "mm")}

    def _enough(
        self,
        relation: Relation,
        fastener: Fastener,
        least: float,
        most: float,
        poses: Sequence[str],
    ) -> None:
        """Say so where there is less thread than stated, or than the material usually needs."""
        stated, diameter = relation.numbers["engagement"], fastener_table.thread(fastener.size)
        needs, material = fastener_table.ENGAGEMENT, relation.material or fastener_table.UNKNOWN
        usual = needs.get(material, min(needs.values())) * diameter.diameter
        short = least < usual - LENGTH_MM
        rule = (
            f"A screw of {fastener.size} usually has {usual:g} mm or more in "
            f"{material if material in needs else 'even the strongest material'}."
        )
        if most < stated - LENGTH_MM:
            text = (
                f"{relation.a} has less thread in {relation.b} than the record states: {most:.2f} "
                f"mm, not {stated:g} mm."
            )
            text += f" {rule}" if short else ""
            self._found(relation, text, poses, HOLE, measured=most, stated=stated)
        elif short:
            text = f"{relation.a} has only {least:.2f} mm of thread in {relation.b}. {rule}"
            self._found(relation, text, poses, HOLE, measured=least, usual=usual)
        elif material not in needs and least < max(needs.values()) * diameter.diameter - LENGTH_MM:
            text = (
                f"Whether {relation.a} has thread enough in {relation.b} is not decided: it has "
                f"{least:.2f} mm, and what {relation.b} is made of there is not known. A screw of "
                f"{fastener.size} usually has {usual:g} mm in steel, and up to "
                f"{max(needs.values()) * diameter.diameter:g} mm in softer materials."
            )
            self._found(relation, text, poses, NOT_DECIDED, measured=least)

    def _press_fit(
        self,
        relation: Relation,
        poses: Sequence[str],
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> dict[str, Any]:
        self._need(relation)
        stated = relation.numbers["interference"]
        found: dict[str, tuple[float, float]] = {}
        long, tight = math.inf, 0.0
        for solid in solids.solids_of(both):
            self.work.measure()
            faces = [(_radius(face), face.axis_of_rotation) for face in _cylinders(solid)]
            if not faces:
                text = f"The {name_of(relation)} covers a round fit, and what they share is not"
                self._found(relation, f"{text} round.", poses)
                continue
            shaft, axis = max(faces, key=lambda one: one[0])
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
            measured, most = 2 * (shaft - bore), fastener_table.tightest(2 * bore - SIZE_MM)
            if bore == 0:
                found["no bore"] = (2 * shaft, 0.0)
                continue
            if measured > min(stated, most) + SIZE_MM:
                past = "stated" if measured > stated + SIZE_MM else "tightest"
                past = past if most else "too wide"
                found[past] = max(found.get(past, (0.0, 0.0)), (measured, most))
                continue
            low, high = (edge - dot(middle, along) for edge in solids.extent(solid, along))
            long, tight = min(long, high - low), max(tight, measured)
            zone = solids.ring(2 * (shaft + SKIN_MM), 2 * (bore - SKIN_MM), low - 1, high + 1)
            cover.left = solids.less(cover.left, solids.along(middle, along) * zone)
        for past, (measured, most) in found.items():
            text = (
                f"The {name_of(relation)} covers nothing: a shaft {measured:.2f} mm wide stands in "
                "solid material, or beside the middle of its bore."
            )
            if past == "stated":
                text = (
                    f"The {name_of(relation)} is exceeded: it states an interference of {stated:g} "
                    f"mm on the diameter and they overlap by {measured:.3f} mm."
                )
            elif past == "tightest":
                text = (
                    f"The {name_of(relation)} is tighter than any fit of that size: they overlap "
                    f"by {measured:.3f} mm on the diameter, and ISO 286's shaft u6 in a hole H7 by "
                    f"{most:.3f} mm at the most."
                )
            elif past == "too wide":
                text = (
                    f"The {name_of(relation)} covers nothing: they overlap by {measured:.3f} mm on "
                    "the diameter, and the table holds no fit so wide."
                )
            self._found(relation, text, poses, measured=measured, stated=stated)
        if not tight:
            return {}
        return {
            "interference": quantity(round(tight, 4), "mm"),
            "along the shaft": quantity(round(long, 4), "mm"),
        }

    def _crush(
        self,
        relation: Relation,
        soft: Body,
        pose: Pose,
        poses: Sequence[str],
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> dict[str, Any]:
        from build123d import Location, Vector

        self._need(relation)
        stated = relation.numbers["depth"]
        way = self.motion.way(relation.directions["direction"], soft.moves_with, pose)
        foam = self.motion.shape(soft.outer, soft.moves_with, pose)

        def under(depth: float) -> Any:  # noqa: ANN401 - the kernel's
            """What of the overlap lies deeper than ``depth`` under the soft piece's own face."""
            self.work.measure()
            return solids.common(both, foam.moved(Location(Vector(*way) * depth)))

        deeper = under(stated + SIZE_MM)
        pressed, thick = self._pressed(foam, both, way)
        if pressed > CRUSHED * thick + SIZE_MM:
            text = (
                f"The {name_of(relation)} covers nothing: {relation.a} is pressed in by "
                f"{pressed:.2f} mm where it is {thick:.2f} mm thick, and more than "
                f"{CRUSHED:.0%} of its thickness is no crush but a piece in another's place."
            )
            self._found(relation, text, poses, measured=pressed, thickness=thick, stated=stated)
            return {}
        cover.left = solids.common(cover.left, deeper)
        measured = {
            "pressed in by": quantity(round(pressed, 4), "mm"),
            "of a thickness of": quantity(round(thick, 4), "mm"),
        }
        if solids.volume_of(deeper) <= SHARED_MM3:
            return measured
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
        return measured

    def _pressed(
        self,
        foam: Any,  # noqa: ANN401 - the kernel's
        both: Any,  # noqa: ANN401 - the kernel's
        way: Vec,
    ) -> tuple[float, float]:
        """How deep the soft piece is pressed in, and how thick it is there, where that is worst.

        Both are measured along ``way``, on lines through places all over what the two share. The
        soft piece is taken as no thicker than it is wide: pressed from its edge, a tape gives way
        no further than its own thickness lets it.

        Raises:
            KernelRefusedError: no line runs through the soft piece, so nothing can be said.
        """
        worst: tuple[float, float] | None = None
        for solid in solids.solids_of(foam):
            self.work.measure()
            shared = solids.common(solid, both)
            if shared is None:
                continue
            wide = min(_length(solid, across) for across in solids.ways_across(way))
            for face in shared.faces():
                for place, _ in solids.places_on(face, self.work):
                    self.work.line()
                    for low, high in solids.stretches_on(solid, place, way):
                        if low - SIZE_MM <= 0 <= high + SIZE_MM:
                            found = (-low, min(high - low, wide))
                            worst = max(worst or found, found, key=lambda one: one[0] / one[1])
        if worst is None:
            raise KernelRefusedError("how thick the soft piece is where it is pressed is not known")
        return worst

    def _mesh(
        self,
        relation: Relation,
        a: Body,
        b: Body,
        pose: Pose,
        both: Any,  # noqa: ANN401 - the kernel's
        cover: Cover,
    ) -> None:
        key, teeth = self._meshing(relation, a, b, pose)
        if teeth.why:
            if teeth.check == NOT_DECIDED:
                cover.unsure = f"the {name_of(relation)} {teeth.why}"
                if solids.volume_of(both) > SHARED_MM3:
                    self._told.add(key)
            return
        centres, along = self._centres(relation, a, b, pose)
        low, high = solids.extent(both, along)
        zone: Any = both
        for side, centre in zip(("a", "b"), centres, strict=True):
            base = dot(centre, along)
            width = 2 * (_corner(relation, side) + SKIN_MM)
            tips = solids.rod(width, low - base - 1, high - base + 1)
            zone = solids.common(zone, solids.along(centre, along) * tips)
        cover.left = solids.less(cover.left, zone)

    def _centres(
        self, relation: Relation, a: Body, b: Body, pose: Pose
    ) -> tuple[tuple[Vec, Vec], Vec]:
        """The two gears' centres where ``pose`` puts them, and the way of the first one's axis."""
        axis = relation.directions["axis"]
        one, along = self._axis(relation.points["centre_a"], axis, a.moves_with, pose)
        return (one, self.motion.point(relation.points["centre_b"], b.moves_with, pose)), along

    def _meshing(
        self, relation: Relation, a: Body, b: Body, pose: Pose
    ) -> tuple[tuple[Any, ...], Teeth]:
        """What :meth:`_held_to` says of the two gears, once for each way they stand to each other.

        Raises:
            KernelRefusedError: the kernel failed.
        """
        key = (id(relation), self.motion.between(a.moves_with, b.moves_with, pose))
        if key not in self._teeth:
            self.work.measure()
            self._teeth[key] = self._held_to(relation, a, b, pose)
        return key, self._teeth[key]

    def _held_to(self, relation: Relation, a: Body, b: Body, pose: Pose) -> Teeth:
        """Hold the gears the relation states, module and teeth, to the solids where they stand."""
        centres, along = self._centres(relation, a, b, pose)
        lean = angle(along, self.motion.way(relation.directions["axis"], b.moves_with, pose))
        if lean > PARALLEL_DEG:
            return Teeth(f"is between axes that cross at {lean:.1f} deg", NOT_DECIDED)
        shapes = [self.motion.shape(one.outer, one.moves_with, pose) for one in (a, b)]
        sides = list(zip(("a", "b"), (relation.a, relation.b), shapes, centres, strict=True))
        for side, own, shape, centre in sides:
            teeth = relation.counts[f"teeth_{side}"]
            if teeth < LEAST_TEETH:
                return Teeth(f"states {teeth} teeth for {own}, too few for a gear", NOT_DECIDED)
            if not _about(shape, centre, along):
                why = f"puts {own}'s centre where no round face of it has its axis"
                return Teeth(why, NOT_DECIDED)
        spans = [solids.extent(shape, along) for shape in shapes]
        low, high = max(span[0] for span in spans), min(span[1] for span in spans)
        if high - low <= LENGTH_MM:
            return Teeth(f"is between gears that lie {low - high:.2f} mm apart along their axis")
        together = 0.0
        for start, end in _steps(shapes, along, low, high):
            said = []
            for side, own, shape, centre in sides:
                level = plus(centre, along, (start + end) / 2 - dot(centre, along))
                said.append((own, self._not_those_teeth(shape, level, along, relation, side)))
            if NARROWER in [why for _, why in said]:
                # A hub beside the other gear: it lies within its own roots and meets nothing.
                continue
            for own, why in said:
                if why:
                    return Teeth(f"cannot be held to them: {own} {why}", NOT_DECIDED)
            together += end - start
        if together == 0:
            return Teeth("cannot be held to them: nowhere do both have teeth", NOT_DECIDED)
        wanted = _apart_by(relation)
        apart = _off(centres[1], centres[0], along)
        if abs(apart - wanted) > LENGTH_MM:
            return Teeth(
                f"covers nothing: its module and teeth put the centres {wanted:g} mm apart, and "
                f"they are {apart:.2f} mm apart",
                RELATION,
            )
        return Teeth(shared=together, narrow=min(end - start for start, end in spans))

    def _not_those_teeth(
        self,
        shape: Any,  # noqa: ANN401 - the kernel's
        level: Vec,
        axis: Vec,
        relation: Relation,
        side: str,
    ) -> str:
        """Why ``shape`` at ``level`` is not the stated gear, or no text where it is.

        :data:`NARROWER` is a hub, which lies within the stated gear's roots.
        """
        self.work.line(CIRCLES)
        module, teeth = relation.numbers["module"], relation.counts[f"teeth_{side}"]
        pitch = module * teeth / 2
        tips, reach = pitch + module * TOOTH_TIP, pitch - module * TOOTH_TIP
        deep = max(reach - LENGTH_MM, pitch - module * TOOTH_ROOT)
        inner, part = solids.arcs(shape, level, axis, deep)
        if inner == 0:
            return NARROWER
        if part >= 1 - SIZE_MM:
            across, wide = solids.arcs(shape, level, axis, pitch)
            if across and wide >= 1 - SIZE_MM:
                return "has no teeth drawn"
            return f"has no gaps between its teeth down to {reach:.2f} mm from its axis"
        for radius, where in ((deep, "roots"), (pitch, "middle"), (tips - LENGTH_MM, "tips")):
            there, share = solids.arcs(shape, level, axis, radius)
            if there != teeth:
                return (
                    f"has {there} teeth at their {where}, {radius:.2f} mm from its axis, where the "
                    f"record states {teeth} of module {module:g}"
                )
            if where == "middle" and abs(share - TOOTH_SHARE) > TOOTH_SHARE_OFF:
                return (
                    f"has teeth that take {share:.0%} of their pitch circle, where the standard's "
                    f"take {TOOTH_SHARE:.0%}"
                )
            if where == "tips" and share > TOOTH_SHARE + TOOTH_SHARE_OFF:
                return (
                    f"has teeth that take {share:.0%} of the circle at their tips, where they "
                    f"should take no more than {TOOTH_SHARE:.0%}"
                )
        past = _corner(relation, side) + LENGTH_MM
        beyond, part = solids.arcs(shape, level, axis, past)
        if beyond >= teeth or part >= 1 - SIZE_MM:
            return (
                f"has tips that reach further than {tips:.2f} mm from its axis, where the record's "
                f"module of {module:g} and {teeth} teeth end"
            )
        return ""

    # ---- what is asked once, after every pair ---------------------------------------------------

    def holds(self, body: Body, other: Body, gap: float, pose: str) -> str:
        """The relation that holds ``body`` at ``gap`` from ``other``, or no text.

        One that is stated and too short, or that reaches further than what is not drawn could
        bridge, or for a screw than one turn of its thread, is a finding, and holds nothing.
        """
        for relation in self._of(body, other):
            if relation.kind != "held":
                continue
            self._need(relation)
            if gap <= min(relation.numbers["gap"], self._reach(relation)) + SIZE_MM:
                amount = quantity(round(gap, 4), "mm")
                self._covers(relation, (body.id, other.id), [pose], amount)
                return name_of(relation)
            far = self._too_far.setdefault((id(relation), f"{body.id} and {other.id}"), {})
            far[pose] = round(gap, 4)
        return ""

    def reaches(self, a: Body, b: Body, gap: float) -> str:
        """The stated hold that holds ``a`` and ``b`` at ``gap`` from each other, or no text."""
        for relation in self._of(a, b):
            if relation.kind == "held":
                most = min(relation.numbers["gap"], self._reach(relation))
                if gap <= most + SIZE_MM:
                    self._need(relation)
                    return name_of(relation)
        return ""

    def _reach(self, relation: Relation) -> float:
        """The widest gap a hold may excuse, whatever it states; for a screw's, by its thread."""
        return min(
            HOLD_TURNS * fastener_table.thread(self._fasteners[name].size).pitch
            if name in self._fasteners
            else HOLD_MM
            for name in (relation.a, relation.b)
        )

    def stretched(self) -> None:
        """A finding for each stated hold that is too short for its gap, or reaches too far."""
        for relation in self.record.relations:
            for (known, names), far in self._too_far.items():
                if known != id(relation):
                    continue
                stated = relation.numbers["gap"]
                most, gap = self._reach(relation), max(far.values())
                say = solids.least_and_most(
                    [(one, pose) for pose, one in far.items()], "mm", "apart"
                )
                text = (
                    f"The {name_of(relation)} is exceeded: it states a gap of {stated:g} mm and "
                    f"{names} are {say}."
                )
                if gap <= stated + SIZE_MM:
                    text = (
                        f"The {name_of(relation)} states a gap of {stated:g} mm, and {names} are "
                        f"{say}. A hold excuses no more than {most:g} mm"
                    )
                    text += (
                        ": what bridges more is a piece of its own, and belongs in the record."
                        if most == HOLD_MM
                        else " for a screw, one turn of its thread: it clamps nothing there."
                    )
                self._found(relation, text, list(far), measured=gap, stated=stated)

    def holders(self, name: str) -> list[str]:
        """The entries a stated relation holds ``name`` to."""
        found = []
        for relation in self.record.relations:
            if relation.kind == "held" and name in (relation.a, relation.b):
                found.append(relation.b if relation.a == name else relation.a)
        return found

    def gears(self, bodies: Sequence[Body]) -> None:
        """Hold each gear mesh to the solids, whether or not the two share any space.

        Raises:
            KernelRefusedError: the kernel failed.
        """
        by_id = {body.id: body for body in bodies}
        for relation in self.record.relations:
            if relation.kind != "gear_mesh" or not {relation.a, relation.b} <= set(by_id):
                continue
            self._need(relation)
            a, b = by_id[relation.a], by_id[relation.b]
            found: dict[tuple[Any, ...], list[str]] = {}
            for pose in self.record.poses:
                self.work.look()
                key, _ = self._meshing(relation, a, b, pose)
                found.setdefault(key, []).append(pose.id)
            for key, poses in found.items():
                teeth = self._teeth[key]
                if teeth.why and key not in self._told:
                    text = f"The {name_of(relation)} {teeth.why}."
                    self._found(relation, text, poses, teeth.check)
                elif not teeth.why and teeth.shared < teeth.narrow - LENGTH_MM:
                    text = (
                        f"The teeth of {relation.a} and {relation.b} run together along "
                        f"{teeth.shared:.2f} mm; the narrower gear is {teeth.narrow:.2f} mm wide."
                    )
                    given = {"together": quantity(round(teeth.shared, 4), "mm")}
                    about = (relation.a, relation.b)
                    self.notes.append(Finding(NOTE, about, text, poses, given, "teeth"))

    def unneeded(self, built: Container[str]) -> None:
        """A finding for each relation that no pair, in any pose, needed.

        ``built`` holds the pieces and fasteners whose every body was built and placed. Any other
        was not measured whole, which is a finding of its own, so nothing is said of its relations.
        """
        for relation in self.record.relations:
            if relation.kind == "clearance" or id(relation) in self._needed:
                continue
            if relation.a not in built or relation.b not in built:
                continue
            text = (
                f"The {name_of(relation)} is not needed: in no pose do they share the space, or "
                "keep the distance, it speaks of. Take it out, or see whether a piece is misplaced."
            )
            self._found(relation, text, [])

    # ---- holes ------------------------------------------------------------------------------

    def holes(self, fastener: Fastener, bodies: Sequence[Body]) -> None:
        """Hold one screw to its holes, in every way the poses put it to the piece.

        Raises:
            KernelRefusedError: the kernel failed.
        """
        by_id = {body.id: body for body in bodies}
        shank = by_id.get(f"{fastener.id} {solids.SHANK}")
        for name in (*fastener.through, fastener.into):
            body = by_id.get(name or "")
            if body is None or shank is None:
                continue
            ways: dict[tuple[Any, ...], list[Pose]] = {}
            for pose in self.record.poses:
                self.work.look()
                way = self.motion.between(fastener.moves_with, body.moves_with, pose)
                ways.setdefault(way, []).append(pose)
            for poses in ways.values():
                # Where it is the same in every pose, no pose is named.
                self._when = [pose.id for pose in poses] if len(ways) > len([poses]) else []
                self.work.measure()
                self._in_hole(fastener, body, shank, poses[0])
            self._when = []

    def _in_hole(self, fastener: Fastener, body: Body, shank: Body, pose: Pose) -> None:
        """Hold one screw to one piece as ``pose`` puts them."""
        seat, axis = self._axis(fastener.seat, fastener.direction, fastener.moves_with, pose)
        shape = self.motion.shape(body.outer, body.moves_with, pose)
        low, high = (edge - dot(seat, axis) for edge in solids.extent(shape, axis))
        place = solids.stack(fastener)
        if low >= place.tip - SIZE_MM or high <= place.head + SIZE_MM:
            text = f"{fastener.id} does not reach into {body.id}, which the record puts it in."
            self._say(HOLE, fastener, body.id, text)
            return
        if body.envelope:
            text = (
                f"{fastener.id}'s hole in {body.id} is not decided: {body.id} is an envelope, "
                "which has no holes drawn."
            )
            self._say(NOT_DECIDED, fastener, body.id, text)
            return
        found = self._around(fastener, shape, pose)
        whole = [one for one in found if one.turn >= ROUND]
        if whole and body.id == fastener.into:
            self._tapped(fastener, body.id, min(whole, key=lambda one: one.diameter))
        elif whole:
            self._clear(fastener, body.id, whole)
        else:
            self._open(fastener, body, shank, shape, pose)
        opened = min((one.turn for one in whole), default=1.0)
        if opened < WHOLE:
            text = (
                f"{body.id}'s hole for {fastener.id} is open on one side: it goes round "
                f"{opened:.0%} of the screw."
            )
            self._say(NOTE, fastener, body.id, text, "open")
        if body.id == fastener.into and fastener.nut is None:
            self._past(fastener, body.id, shape, seat, axis)

    def _past(
        self,
        fastener: Fastener,
        name: str,
        shape: Any,  # noqa: ANN401 - the kernel's
        seat: Vec,
        axis: Vec,
    ) -> None:
        """Say how far a screw ends past the piece it is threaded into."""
        thread, place = fastener_table.thread(fastener.size), solids.stack(fastener)
        # What lies within half a diameter of the shank, all around it.
        near = solids.common(
            shape, solids.along(seat, axis) * solids.rod(2 * thread.diameter, place.head, place.tip)
        )
        if near is None:
            return
        spans = _stretches(near, seat, axis)
        self._sticks_out(fastener, name, place.tip - spans[-1][1])
        if fastener_table.row(fastener.standard, fastener.size, "screw").head == "none":
            out = spans[0][0] - place.head
            if out > STICK_OUT * thread.pitch + SIZE_MM:
                # It may stand in a passage for its key, so this is only told.
                text = f"{fastener.id} begins {out:.2f} mm before {name}, on the side of its key."
                self._say(NOTE, fastener, name, text, "before", out=out)

    def _sticks_out(self, fastener: Fastener, name: str, out: float) -> None:
        """Say so where ``fastener`` stands more threads out of what holds it than is usual."""
        pitch = fastener_table.thread(fastener.size).pitch
        if out <= STICK_OUT * pitch + SIZE_MM:
            return
        text = f"{fastener.id} ends {out:.2f} mm past {name}, {out / pitch:.1f} turns of its thread"
        if out > STICK_OUT_MOST * pitch + SIZE_MM:
            text += (
                ": it is far longer than it needs to be. The part past there holds nothing, so see "
                "that it is the right screw and that its end has room."
            )
            self._say(HOLE, fastener, name, text, out=out)
            return
        self._say(NOTE, fastener, name, f"{text}.", "past", out=out)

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
        self._say(NOTE, fastener, body.id, text, "slot", room=room)

    def _say(
        self,
        check: str,
        fastener: Fastener,
        name: str,
        text: str,
        kind: str = "",
        **numbers: float,
    ) -> None:
        given = {key: quantity(round(value, 4), "mm") for key, value in numbers.items()}
        kept = self.notes if check == NOTE else self.findings
        when = list(self._when)
        for known in kept:
            if (known.check, known.about, known.text) == (check, (fastener.id, name), text):
                known.poses += [pose for pose in when if pose not in known.poses]
                return
        kept.append(Finding(check, (fastener.id, name), text, when, given, kind))

    def nut(self, fastener: Fastener) -> None:
        """Say so where ``fastener`` ends inside its nut, or far past it."""
        place = solids.stack(fastener)
        if place.nut_end is None:
            return
        if place.tip >= place.nut_end - SIZE_MM:
            self._sticks_out(fastener, f"{fastener.id} {solids.NUT}", place.tip - place.nut_end)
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
            self._say(NOTE, fastener, name, text, "close", hole=narrow.diameter, play=room)
        most = thread.clearance["coarse"]
        if narrow.diameter > most + SIZE_MM:
            text = (
                f"{name}'s hole for {fastener.id} is {narrow.diameter:.2f} mm wide, {room:.2f} mm "
                f"wider than the screw. ISO 273's widest clearance hole for {fastener.size} is "
                f"{most:g} mm: see whether it is the right screw."
            )
            self._say(HOLE, fastener, name, text, hole=narrow.diameter, widest=most)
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
        found: dict[tuple[float, ...], Round] = {}
        for face in _cylinders(shape):
            own = face.axis_of_rotation
            middle, along = _vec(own.position), _vec(own.direction)
            radius = _radius(face)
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
            # Seen on circles just behind the wall, and not by the face's area: in a round part a
            # hole's ends are bent, and its area is less than its length there would make it.
            self.work.line(len(LEVELS))
            behind, turn = radius + SKIN_MM, 0.0
            for part in LEVELS:
                here = plus(seat, axis, start + part * (end - start))
                level = plus(middle, along, dot(minus(here, middle), along))
                turn = max(turn, solids.arcs(shape, level, along, behind)[1])
            known = found.setdefault(key, Round(2 * radius, off, turn))
            if turn > known.turn:
                found[key] = Round(known.diameter, known.off, turn)
        return list(found.values())


def _cylinders(shape: Any) -> list[Any]:  # noqa: ANN401 - the kernel's
    return [face for face in shape.faces() if face.geom_type.name == "CYLINDER"]


def _radius(face: Any) -> float:  # noqa: ANN401 - the kernel's
    """The radius of a round face: how far a point on it lies from its axis.

    A cut can leave a face whose surface the kernel holds as a part of a cylinder, and build123d
    gives such a face no radius though it calls it round and knows its axis.
    """
    axis = face.axis_of_rotation
    return _off(_vec(face.position_at(0.5, 0.5)), _vec(axis.position), _vec(axis.direction))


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


def _apart_by(relation: Relation) -> float:
    """How far apart the module and the teeth put the centres of two gears."""
    return relation.numbers["module"] * sum(relation.counts.values()) / 2


def _corner(relation: Relation, side: str) -> float:
    """How far from its axis a tooth may reach: the corners of a tip that is flat, and not round.

    No tooth is wider at its tip than at the pitch circle, where it is half a pitch.
    """
    module = relation.numbers["module"]
    tips = module * (relation.counts[f"teeth_{side}"] / 2 + TOOTH_TIP)
    return math.hypot(tips, math.pi * module / 4)


def _steps(shapes: Sequence[Any], axis: Vec, low: float, high: float) -> list[tuple[float, float]]:
    """The stretches along ``axis`` between the flat faces the shapes have square to it."""
    edges = {low, high}
    for shape in shapes:
        for face in shape.faces():
            start, end = solids.extent(face, axis)
            if end - start <= SIZE_MM:
                edges.add(start)
    ordered = sorted(edge for edge in edges if low <= edge <= high)
    return [
        (start, end)
        for start, end in zip(ordered[:-1], ordered[1:], strict=True)
        if end - start > LENGTH_MM
    ]


def _about(shape: Any, centre: Vec, axis: Vec) -> list[float]:  # noqa: ANN401 - the kernel's
    """The diameters of ``shape``'s round faces about the line through ``centre`` along ``axis``."""
    found = []
    for face in _cylinders(shape):
        own = face.axis_of_rotation
        lean = angle(_vec(own.direction), axis)
        if lean <= PARALLEL_DEG and _off(centre, _vec(own.position), axis) <= LENGTH_MM:
            found.append(2 * _radius(face))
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
