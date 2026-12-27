"""Does an assembly go together: what collides, what floats, what has too little room.

``python assembly_fit.py ROOT [--parts-list FILE] [--out FILE]`` reads the assembly record of the
run at ROOT (:mod:`assembly_record`), builds every piece and fastener with the exact CAD kernel
(:mod:`assembly_solids`) and measures them in every pose the record states. It prints a report for
a person and writes the same as JSON.

**It advises and decides nothing.** The other helpers measure and compare with nothing; this one
compares, with the numbers of :mod:`assembly_numbers`, all of which every report prints, because a
list of every pair's numbers is one nobody reads. What it finds is for a person or a role to look
at. It is no gate, its report is
no result file the physics gate or a reviewer takes for evidence, and a report with no finding
says only that these checks found nothing (:data:`NOT_COVERED` is part of every report).

Each pair near each other gets one of four results:

- ``clash``: they share more than the tolerated volume, and no relation covers it;
- ``touching``: they meet, or share space a stated relation covers;
- ``gap``: they are apart, and the report says by how much;
- ``not decided``: the numbers cannot say, and the report says why: one of them is known only
  roughly and they overlap no deeper than that, or the kernel failed. For an envelope the depth is
  the least way the two would have to move apart, held to the envelope's stated uncertainty.

The findings:

- **clash** and **not decided**, as above;
- **floating**: a piece, a head, a nut or a set screw that touches nothing, or a solid of a piece
  that touches neither the rest of it nor anything else;
- **hole**: a hole the screw cannot pass, or far too wide for it, or off its axis, too little
  thread, or a screw too short or far too long for what holds it (:mod:`assembly_relations`);
- **floating** too: a group of pieces that hold each other and touch nothing else;
- **clearance**: a pair the record says keeps a distance, nearer than that in a pose it names;
- **relation**: one that is exceeded, or that nothing needs;
- **completeness**: an item with more or fewer places than its quantity, and, where a parts list
  is given, an item of one that is missing from the other;
- **freshness**: a file that is missing, unreadable, or not the shape the record was made for.

Beside the findings the report lists what the stated relations covered, with each amount and
reason, and **notes**: a hole that is close, a slot, an overlap too thin or too small to be a
clash, a screw of a length its source does not list, and an envelope nearer to something than its
own uncertainty. A note is no fault by itself. For a reader, many notes of one kind are one line,
and the numbers this check decides with come last; the file has every note. It lists too what the
record's author set and the run did not (``not_from_run``), for a finding may be about that.

What is measured the same way in several poses is one entry, with the least and the most and the
pose of each. The order in which the record lists its poses changes nothing.

The work is bounded. A check that reaches its bound says ``checked in part``, and names what it did
not reach; nothing it did not reach is counted among its results.

A run with no record, or one that cannot be read, gets a report that says ``not recorded``.

This file runs on the tool environment's interpreter and imports nothing of the harness.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import assembly_record  # noqa: E402
import assembly_solids as solids  # noqa: E402
import fastener_table  # noqa: E402
import geometry  # noqa: E402
from assembly_numbers import (  # noqa: E402
    CRUSHED,
    HOLD_MM,
    LINES_DRAWN,
    LISTED_MM,
    LOOKS,
    MEASUREMENTS,
    NOISE_MM,
    SHARED_MM3,
    THIN_MM,
    TOLERANCES,
    TOUCHING_MM,
)
from assembly_record import Exact, Fastener, NotRecorded, Pose, Record  # noqa: E402
from assembly_relations import HOLE, NOTE, RELATION, Relations, name_of  # noqa: E402
from assembly_solids import (  # noqa: E402
    Body,
    Finding,
    KernelRefusedError,
    Motion,
    NotReachedError,
    Work,
    asked,
    least_and_most,
)
from result_file import HelperRefusedError, quantity  # noqa: E402

FORMAT = "physgate.assembly_fit/1"
PARTS_LIST = "physgate.parts_list/1"
CHECKED, IN_PART = "checked", "checked in part"
CLASH, TOUCHING, GAP, NOT_DECIDED = "clash", "touching", "gap", "not decided"
FLOATING, CLEARANCE = "floating", "clearance"
COMPLETENESS, FRESHNESS = "completeness", "freshness"
#: The checks in the order their findings are shown.
ORDER = (CLASH, HOLE, FLOATING, CLEARANCE, RELATION, COMPLETENESS, FRESHNESS, NOT_DECIDED)

#: What no report of this check says anything about. It is printed on every one.
NOT_COVERED = (
    "Whether the record is true: a piece is checked where the record puts it, not where a "
    "person will.",
    "Whether a piece can be put in, or a tool can reach a screw. Only finished positions are "
    "checked.",
    "Movement between the stated poses.",
    "Manufacturing tolerances. Pieces are taken at the size they are drawn, screws and nuts at "
    "the largest their standard allows, with plain heads. A knurled head is up to 0.27 mm wider.",
    "Strength, stiffness, tightening, loosening, wear and heat.",
    "Cables, connectors, solder, glue and anything else the record does not list.",
    "The real form of threads, screw tips, sockets and rounded edges.",
    "Tooth phase: where the teeth of two gears stand to each other. A tooth that stands on a tooth "
    "and not in the gap beside it is not told. Gears whose axes cross, or whose teeth are shifted "
    "or not drawn, are not decided at all.",
    "The form of each tooth. A gear is held to its number of teeth, its circles, and how much of "
    "the pitch circle and of the tip circle all its teeth take together.",
    "Which of two parts is the soft one in a stated crush: that is taken at the record's word. "
    f"Where the hard one is named by mistake, an overlap of up to {CRUSHED:.0%} of its thickness "
    "is excused.",
    "A screw at another place in a slot. It is checked at the one place the record gives it.",
    f"What bridges a stated hold. It is taken at the record's word up to {HOLD_MM:g} mm.",
    "Whether what touches is also fastened: pieces that only rest on each other count as held.",
    "What a part is made of. A thread's material is taken at the record's word.",
)


@dataclass
class Pair:
    """Two bodies, and what was measured of them in the poses that place them alike."""

    a: Body
    b: Body
    result: str
    poses: list[str]
    gap: float | None = None
    volume: float = 0.0
    depth: float | None = None
    skin: tuple[float, float] | None = None
    undrawn: str = ""
    centre: tuple[float, float, float] | None = None
    why: str = ""
    covered_by: str = ""


#: How many poses, or pieces, a sentence names; the file beside the report names them all.
NAMED = 6


def some(names: Sequence[str]) -> str:
    """The first names of a list, and how many more there are."""
    more = names[NAMED:]
    return ", ".join(names[:NAMED]) + (f" and {len(more)} more" if more else "")


def at_pose(poses: Sequence[str], every: int) -> str:
    """The poses as a finding's sentence names them."""
    if len(poses) == every:
        return "in every pose" if poses[1:] else f"in pose {poses[0]}"
    return f"in {'poses' if poses[1:] else 'pose'} {some(poses)}"


def many(number: int, what: str) -> str:
    """How many there are of ``what``, which is a word that takes an s."""
    return f"{number} " + {1: what}.get(number, f"{what}s")


class Fit:
    """One assembly, built and measured."""

    def __init__(self, record: Record, root: str | os.PathLike[str]) -> None:
        """Build every body of ``record``, reading its files from ``root``."""
        self.record = record
        self.motion = Motion(record.joints)
        self.work = Work(MEASUREMENTS, LOOKS, LINES_DRAWN)
        self.relations = Relations(record, self.motion, self.work)
        self.findings: list[Finding] = []
        self.notes: list[Finding] = []
        self.pairs: list[Pair] = []
        self.bodies: list[Body] = []
        self.not_reached: list[str] = []
        #: The digest of every file a shape was read from, by its name in the run.
        self.files: dict[str, str] = {}
        self._named = {
            fastener.id: {*fastener.through, fastener.into} - {None}
            for fastener in record.fasteners
        }
        self._shapes: dict[Exact, Any] = {}
        self._placed: dict[tuple[Any, ...], Any] = {}
        self._bounds: dict[tuple[Any, ...], solids.Bounds] = {}
        self._measured: dict[tuple[Any, ...], Pair] = {}
        for piece in record.pieces:
            shape = None
            if isinstance(piece.shape, Exact):
                shape = self._read(piece.shape, os.fspath(root), piece.id)
                if shape is None:
                    continue
            built = self._try((piece.id,), "be built", solids.piece_body, piece, shape)
            self.bodies += [] if built is None else [built]
        for fastener in record.fasteners:
            self.bodies += (
                self._try((fastener.id,), "be built", solids.fastener_bodies, fastener) or []
            )
        self._order = {body.id: index for index, body in enumerate(self.bodies)}
        self._owned: dict[str, list[Body]] = {}
        for body in self.bodies:
            self._owned.setdefault(body.owner, []).append(body)
        #: What has a body the kernel could not place: it is measured in part at the most.
        self._unplaced: set[str] = set()

    def _try(self, about: tuple[str, ...], what: str, call: Callable[..., Any], *given: Any) -> Any:  # noqa: ANN401 - whatever the call takes
        """What ``call`` answers, or None and a finding that says why there is nothing."""
        try:
            return asked(call, *given)
        except KernelRefusedError as refused:
            text = f"{' and '.join(about)} could not {what}, so nothing about it is decided: "
            self.findings.append(Finding(NOT_DECIDED, about, f"{text}{refused}."))
            return None

    # ---- files ------------------------------------------------------------------------------

    def _read(self, wanted: Exact, root: str, about: str) -> Any:  # noqa: ANN401 - the kernel's
        """The shape in ``wanted``'s file, or None with a finding that says why there is none."""
        if wanted not in self._shapes:
            self._shapes[wanted] = self._import(wanted, root)
        shape = self._shapes[wanted]
        if shape is None:
            self.findings.append(
                Finding(
                    FRESHNESS,
                    (about, wanted.file),
                    f"{about}'s file {wanted.file} is missing or holds no solid, so nothing about "
                    f"{about} was checked.",
                )
            )
        return shape

    def _import(self, wanted: Exact, root: str) -> Any:  # noqa: ANN401 - the kernel's
        from build123d import Compound, import_step

        path = os.path.join(root, wanted.file)
        inside = os.path.realpath(path).startswith(os.path.realpath(root) + os.sep)
        if not inside or not os.path.isfile(path):
            return None
        try:
            found = solids.solids_of(import_step(path))
        except Exception:  # noqa: BLE001 - the kernel raises kinds of its own
            return None
        if not found:
            return None
        shape = Compound(found) if found[1:] else found[0]
        with open(path, "rb") as handle:
            self.files[wanted.file] = hashlib.file_digest(handle, "sha256").hexdigest()
        self._fresh(wanted, path, shape)
        return shape

    def _fresh(self, wanted: Exact, path: str, shape: Any) -> None:  # noqa: ANN401 - the kernel's
        """Say so where the file is not the shape the record names, or that cannot be told."""
        if wanted.sha256 is not None:
            now = self.files[wanted.file]
        else:
            try:
                now = geometry.geometry_hash(shape)
            except HelperRefusedError as refused:
                text = (
                    f"Whether {wanted.file} is still the shape the record was made for is not "
                    f"decided: {refused}. Give the file's sha256 instead."
                )
                self.findings.append(Finding(NOT_DECIDED, (wanted.file,), text))
                return
        if now != (wanted.sha256 or wanted.geometry_hash):
            text = (
                f"{wanted.file} is not the shape the record was made for: the record names "
                f"{wanted.sha256 or wanted.geometry_hash}, the file is {now}. The checks below use "
                "the file."
            )
            self.findings.append(Finding(FRESHNESS, (wanted.file,), text))

    # ---- pairs ------------------------------------------------------------------------------

    def placed(self, body: Body, pose: Pose) -> Any:  # noqa: ANN401 - the kernel's
        """The body's outer solid where ``pose`` puts it."""
        key = (body.id, self.motion.between(body.moves_with, None, pose))
        if key not in self._placed:
            self.work.measure()
            self._placed[key] = self.motion.shape(body.outer, body.moves_with, pose)
        return self._placed[key]

    def bounds(self, body: Body, pose: Pose) -> solids.Bounds:
        """The box around the body where ``pose`` puts it."""
        key = (body.id, self.motion.between(body.moves_with, None, pose))
        if key not in self._bounds:
            self._bounds[key] = solids.bounds(self.placed(body, pose))
        return self._bounds[key]

    def place_all(self) -> None:
        """Put every body in every pose, and leave out, in words, one the kernel cannot."""
        for body in list(self.bodies):
            for pose in self.record.poses:
                if self._try((body.id,), "be placed", self.bounds, body, pose) is None:
                    self.bodies.remove(body)
                    self._owned[body.owner].remove(body)
                    self._unplaced.add(body.owner)
                    break

    def measure(self, a: Body, b: Body, pose: Pose) -> Pair:
        """What ``a`` and ``b`` measure in ``pose``, and in every pose that places them alike."""
        key = (a.id, b.id, self.motion.between(a.moves_with, b.moves_with, pose))
        if key not in self._measured:
            self.work.measure()
            self.work.look(len(self.record.poses))
            alike = [
                other.id
                for other in self.record.poses
                if (a.id, b.id, self.motion.between(a.moves_with, b.moves_with, other)) == key
            ]
            try:
                self._measured[key] = asked(self._pair, a, b, pose, alike)
            except KernelRefusedError as refused:
                self._measured[key] = Pair(a, b, NOT_DECIDED, alike, why=str(refused))
        return self._measured[key]

    def _pair(self, a: Body, b: Body, pose: Pose, alike: list[str]) -> Pair:
        one, other = self.placed(a, pose), self.placed(b, pose)
        apart = solids.box_gap(self.bounds(a, pose), self.bounds(b, pose))
        both = solids.shared(one, other) if apart == 0 else None
        volume = solids.volume_of(both)
        cover = self.relations.cover(a, b, pose, alike, both)
        left, covered_by = solids.thick(cover.left, self.work), " and ".join(cover.by)
        said = left if not cover.unsure else cover.left
        if solids.volume_of(said) <= SHARED_MM3:
            gap = 0.0 if volume > 0 else solids.distance(one, other)
            touching = covered_by or gap <= TOUCHING_MM
            result = TOUCHING if touching else GAP
            pair = Pair(a, b, result, alike, gap, volume, covered_by=covered_by)
            over = solids.volume_of(cover.left)
            if over > SHARED_MM3 or left is not None:
                thick = max(
                    solids.thickness(solid, self.work) for solid in solids.solids_of(cover.left)
                )
                pair.skin = (over, thick)
            return pair
        left = said
        centre = left.center()
        where = (float(centre.X), float(centre.Y), float(centre.Z))
        pair = Pair(a, b, CLASH, alike, 0.0, solids.volume_of(left), centre=where)
        pair.covered_by = covered_by
        rough = [body for body in (a, b) if body.rough]
        envelopes = [body for body in rough if body.envelope]
        sure = left
        for body in rough:
            if not body.envelope:
                sure = solids.common(sure, self._sure(body, pose))
        if envelopes:
            pair.depth = min(self._depth(body, pose, left) for body in envelopes)
        if cover.unsure:
            pair.result, pair.why = NOT_DECIDED, cover.unsure
        elif cover.undrawn:
            pair.result, pair.why, pair.undrawn = NOT_DECIDED, cover.undrawn, cover.undrawn
        elif solids.volume_of(sure) <= SHARED_MM3 or (
            pair.depth is not None
            and min(self._depth(body, pose, sure) for body in envelopes)
            <= math.fsum(body.bigger for body in envelopes) + NOISE_MM
        ):
            pair.result, pair.why = NOT_DECIDED, "; ".join(body.rough for body in rough)
        return pair

    def _depth(self, body: Body, pose: Pose, both: Any) -> float:  # noqa: ANN401 - the kernel's
        """How deep ``both`` reaches into the envelope ``body`` where ``pose`` puts it."""
        ways = [(self.motion.way(way, body.moves_with, pose), half) for way, half in body.across]
        middle = self.motion.point(body.middle, body.moves_with, pose)
        return solids.depth(middle, ways, body.radius, both)

    def _sure(self, body: Body, pose: Pose) -> Any:  # noqa: ANN401 - the kernel's
        """The space ``body`` certainly fills where ``pose`` puts it, or None."""
        if body.inner is None:
            return None
        return self.motion.shape(body.inner, body.moves_with, pose)

    def _rests_on(self, body: Body) -> list[Body]:
        """What ``body`` may rest on: for a screw's parts the pieces the record puts it in.

        A head that meets only a neighbour of the piece it should hold down holds nothing.
        """
        named = self._named.get(body.owner, set())
        return [other for other in self._others(body) if not named or other.owner in named]

    def _in_order(self, one: Body, other: Body) -> tuple[Body, Body]:
        """Two bodies as the record lists them, so that a pair has one name."""
        return (one, other) if self._order[one.id] < self._order[other.id] else (other, one)

    def _between(self, a: str, b: str, pose: Pose) -> list[Pair]:
        """What every body of the entry ``a`` measures to every one of ``b`` in ``pose``."""
        ones, others = self._owned.get(a, []), self._owned.get(b, [])
        self.work.look(len(ones) * len(others))
        return [self.measure(*self._in_order(one, other), pose) for one in ones for other in others]

    def _others(self, body: Body) -> list[Body]:
        return [other for other in self.bodies if other.owner != body.owner]

    def measure_near(self) -> None:
        """Measure every pair that may lie within the listed distance, in every pose."""
        for pose in self.record.poses:
            for index, a in enumerate(self.bodies):
                self.work.look(len(self.bodies) - index)
                for b in self.bodies[index + 1 :]:
                    if a.owner == b.owner:
                        continue
                    if solids.box_gap(self.bounds(a, pose), self.bounds(b, pose)) <= LISTED_MM:
                        self.measure(a, b, pose)

    # ---- findings ---------------------------------------------------------------------------

    def _say(self, poses: Sequence[str]) -> str:
        return at_pose(poses, len(self.record.poses))

    def _alike(self) -> list[list[Pair]]:
        """The listed pairs, those of the same two bodies and the same result together."""
        found: dict[tuple[str, ...], list[Pair]] = {}
        for pair in self.pairs:
            same = (pair.a.id, pair.b.id, pair.result, pair.why, pair.covered_by)
            found.setdefault(same, []).append(pair)
        return list(found.values())

    def _poses(self, pairs: Sequence[Pair]) -> list[str]:
        """The poses of ``pairs``, as the record orders them."""
        there = {pose for pair in pairs for pose in pair.poses}
        return [pose.id for pose in self.record.poses if pose.id in there]

    def _spread(
        self, found: Sequence[tuple[float, str]], poses: Sequence[str], unit: str, how: str = ""
    ) -> str:
        """What was measured in ``poses``, as :func:`least_and_most` says it, and all of them."""
        said, when = least_and_most(found, unit, how), self._say(poses)
        if " in pose " not in said:
            return f"{said} {when}"
        # Where there are two poses, the least and the most have named them both.
        return f"{said}, the least and the most {when}" if poses[2:] else said

    def overlaps(self) -> None:
        """A finding for every clash, and for every pair that is not decided."""
        for pairs in self._alike():
            # The pair that shares the most, and of equal ones the same whatever the poses' order.
            pair = max(pairs, key=lambda one: (round(one.volume, 4), min(one.poses)))
            if pair.undrawn or pair.result not in (CLASH, NOT_DECIDED):
                # What an undrawn hole leaves open is said once, for the screw and its hole.
                continue
            poses = self._poses(pairs)
            names, when = f"{pair.a.id} and {pair.b.id}", self._say(poses)
            volumes = [(one.volume, min(one.poses)) for one in pairs]
            numbers = {"shared": quantity(round(pair.volume, 4), "mm**3")}
            least, shared, after = min(volumes)[0], f"{pair.volume:.2f} mm3", f", {when}"
            if round(least, 2) != round(pair.volume, 2):
                numbers["least_shared"] = quantity(round(least, 4), "mm**3")
                shared, after = f"{self._spread(volumes, poses, 'mm3')},", ""
            place = ""
            if pair.centre is not None:
                spot = [round(number, 2) + 0.0 for number in pair.centre]
                numbers["around"] = quantity(spot, "mm")
                place = f" around ({', '.join(f'{number:g}' for number in spot)}) mm"
            depths = [one.depth for one in pairs if one.depth is not None]
            if depths:
                numbers["depth"] = quantity(round(max(depths), 4), "mm")
                place += f", {max(depths):.2f} mm deep"
            if pair.result == CLASH:
                text = f"{names} share {shared}{place}{after}."
                if pair.covered_by:
                    text += f" That is what the {pair.covered_by} does not cover."
            elif pair.centre is not None:
                text = (
                    f"{names} overlap by {shared}{place}{after}, but whether they "
                    f"clash is not decided: {pair.why}."
                )
            else:
                text = f"{names} could not be measured {when}: {pair.why}."
            about = (pair.a.id, pair.b.id)
            self.findings.append(Finding(pair.result, about, text, poses, numbers))

    def thin(self) -> None:
        """A note for every overlap that is only too thin, or too small, to be said to clash."""
        for pairs in self._alike():
            skins = [(pair.skin, pair) for pair in pairs if pair.skin is not None]
            if not skins:
                continue
            poses = self._poses([pair for _, pair in skins])
            (shared, _), first = max(skins, key=lambda one: (one[0], min(one[1].poses)))
            thick = max(skin[1] for skin, _ in skins)
            over = self._spread([(skin[0], min(pair.poses)) for skin, pair in skins], poses, "mm3")
            why = f"nowhere more than {thick:.4f} mm thick"
            if thick > THIN_MM:
                why = f"no more than the {SHARED_MM3:g} mm3 this check lets go"
            text = (
                f"{first.a.id} and {first.b.id} share {over}, {why}: taken as "
                "touching, not as a clash."
            )
            numbers = {
                "shared": quantity(round(shared, 4), "mm**3"),
                "thickness": quantity(round(thick, 6), "mm"),
            }
            kind = "small" if thick > THIN_MM else "skin"
            about = (first.a.id, first.b.id)
            self.notes.append(Finding(NOTE, about, text, poses, numbers, kind))

    def close(self) -> None:
        """A note for every envelope that is nearer to something than it is known."""
        for pairs in self._alike():
            first = pairs[0]
            rough = first.a.bigger + first.b.bigger
            near = [(pair.gap, pair) for pair in pairs if pair.gap is not None and pair.gap < rough]
            if first.result != GAP or not near:
                continue
            poses = self._poses([pair for _, pair in near])
            apart = self._spread(
                [(gap, min(pair.poses)) for gap, pair in near], poses, "mm", "apart"
            )
            text = (
                f"{first.a.id} and {first.b.id} are {apart}, and an envelope among them may be out "
                f"by {rough:g} mm: they may meet."
            )
            least, most = min(gap for gap, _ in near), max(gap for gap, _ in near)
            numbers = {"gap": quantity(round(least, 4), "mm"), "out_by": quantity(rough, "mm")}
            if round(most, 2) != round(least, 2):
                numbers["most_gap"] = quantity(round(most, 4), "mm")
            about = (first.a.id, first.b.id)
            self.notes.append(Finding(NOTE, about, text, poses, numbers, "near"))

    def nearest(self, body: Body, pose: Pose) -> tuple[Pair | None, list[Pair]]:
        """The pair of ``body`` and whatever of another entry lies nearest to it in ``pose``.

        Beside it, the pairs on the way that could not be measured: one of them may be nearer.
        """
        own, others = self.bounds(body, pose), self._rests_on(body)
        self.work.look(len(self.bodies))
        apart = sorted(
            ((solids.box_gap(own, self.bounds(other, pose)), other) for other in others),
            key=lambda found: found[0],
        )
        best: Pair | None = None
        nearest, missed = math.inf, []
        for least, other in apart:
            if least >= nearest:
                break
            a, b = self._in_order(body, other)
            pair = self.measure(a, b, pose)
            if pair.gap is None:
                missed.append(pair)
            elif pair.gap < nearest:
                best, nearest = pair, pair.gap
        return best, missed

    def islands(self) -> None:
        """A finding for every solid of a piece that touches neither the rest of it nor another."""
        for body in self.bodies:
            if body.part != solids.PIECE or body.envelope:
                continue
            self._try((body.id,), "be read solid by solid", self._islands, body)

    def _islands(self, body: Body) -> None:
        groups = solids.pieces_of(body.outer, self.work)
        if not groups[1:]:
            return
        for index, group in enumerate(groups, start=1):
            alone: list[tuple[float, str, str]] = []
            for pose in self.record.poses:
                self.work.measure()
                shape = self.motion.shape(group, body.moves_with, pose)
                own, near, name = solids.bounds(shape), math.inf, ""
                self.work.look(len(self.bodies))
                for other in self._others(body):
                    if solids.box_gap(own, self.bounds(other, pose)) >= near:
                        continue
                    self.work.measure()
                    gap = solids.distance(shape, self.placed(other, pose))
                    near, name = min((near, name), (gap, other.id))
                    if near <= TOUCHING_MM:
                        break
                if TOUCHING_MM < near < math.inf:
                    alone.append((near, pose.id, name))
            if not alone:
                continue
            poses = [pose for _, pose, _ in alone]
            gap, _, name = min(alone)
            far = least_and_most([(near, pose) for near, pose, _ in alone], "mm", "away")
            text = (
                f"{body.id} is {len(groups)} solids that do not meet, and number {index} of "
                f"them touches nothing, {self._say(poses)}. The nearest is {name}, {far}."
            )
            numbers = {"gap": quantity(round(gap, 4), "mm")}
            self.findings.append(Finding(FLOATING, (body.id, name), text, poses, numbers))

    def _resting(self) -> list[Body]:
        """The bodies that must touch something of another entry: all but a shank under a head.

        Of a head and its washers only the washer nearest the part is asked, and so for a nut.
        """
        found = []
        for body in self.bodies:
            own = {other.part for other in self._owned[body.owner]}
            if body.part == solids.SHANK and own & {solids.HEAD, solids.NUT}:
                continue
            washer = {solids.HEAD: solids.HEAD_WASHER, solids.NUT: solids.NUT_WASHER}.get(body.part)
            if washer is not None and f"{washer} 1" in own:
                continue
            if body.part.startswith("washer") and not body.part.endswith(" 1"):
                continue
            found.append(body)
        return found

    def floating(self) -> None:
        """A finding for every body that touches nothing, with how far off the nearest thing is."""
        for body in self._resting():
            loose: dict[tuple[str, str], list[tuple[float, str]]] = {}
            for pose in self.record.poses:
                pair, missed = self.nearest(body, pose)
                gap = None if pair is None or pair.gap is None else round(pair.gap, 4)
                if gap is not None and gap <= TOUCHING_MM:
                    continue
                check, name = FLOATING, ""
                if pair is not None and gap is not None:
                    name = pair.b.id if pair.a is body else pair.a.id
                    if self._held(body, pose):
                        continue
                    if missed:
                        check, name, gap = NOT_DECIDED, missed[0].b.id, None
                        name = missed[0].a.id if missed[0].b is body else name
                    elif gap <= TOUCHING_MM + pair.a.bigger + pair.b.bigger:
                        check = NOT_DECIDED
                elif missed:
                    check, name = NOT_DECIDED, missed[0].a.id
                    name = missed[0].b.id if missed[0].a is body else name
                if gap is None:
                    gap = math.inf
                loose.setdefault((check, name), []).append((gap, pose.id))
            for (check, name), found in loose.items():
                self._float(body, check, name, found)
        self.relations.stretched()

    def groups(self) -> None:
        """A finding for every group of entries that hold each other and touch nothing else.

        A single entry that touches nothing is found by itself (:meth:`floating`). The largest
        group is the design, and of equal ones the one with the entry the record lists first.
        """
        order = self._order
        holds = [one for one in self.record.relations if one.kind == "held"]
        loose: dict[tuple[str, tuple[str, ...]], list[tuple[float, str, str]]] = {}
        for pose in self.record.poses:
            for hold in holds:
                self._between(hold.a, hold.b, pose)
            groups, open_ = self._joined(pose)
            groups.sort(key=lambda one: (-len({b.owner for b in one}), order[one[0].id]))
            for group in groups[1:]:
                owners = tuple(dict.fromkeys(body.owner for body in group))
                if not owners[1:]:
                    continue
                inside = {body.id for body in group}
                rest = [body for body in self.bodies if body.id not in inside]
                gap, name = self._apart(group, rest, pose)
                doubt = inside & open_
                check = NOT_DECIDED if doubt else FLOATING
                loose.setdefault((check, owners), []).append((gap, pose.id, name))
        for (check, owners), found in loose.items():
            poses, (gap, _, name) = [pose for _, pose, _ in found], min(found)
            far = least_and_most([(near, pose) for near, pose, _ in found], "mm", "away")
            text = (
                f"{some(owners)} hold each other and touch nothing else, {self._say(poses)}. The "
                f"nearest is {name}, {far}. The record says nothing of what holds them there."
            )
            if check == NOT_DECIDED:
                text += " One of them may touch after all: it could not be measured well enough."
            numbers = {"gap": quantity(round(gap, 4), "mm")}
            self.findings.append(Finding(check, owners, text, poses, numbers))

    def _joined(self, pose: Pose) -> tuple[list[list[Body]], set[str]]:
        """The bodies in groups that hold together in ``pose``, and those a doubtful pair names.

        A screw's own head, shank and nut are one. The pieces of one item are not: that they
        belong to it says nothing of what holds them, so they too must touch or be held.
        """
        links: dict[str, set[str]] = {body.id: set() for body in self.bodies}
        for own in self._owned.values():
            for body in own:
                links[own[0].id].add(body.id)
                links[body.id].add(own[0].id)
        doubtful: set[str] = set()
        self.work.look(len(self._measured) + len(self.bodies))
        for pair in self._measured.values():
            if pose.id not in pair.poses:
                continue
            rough = TOUCHING_MM + pair.a.bigger + pair.b.bigger
            touch = pair.volume > 0 or (pair.gap is not None and pair.gap <= TOUCHING_MM)
            # A hold is asked for only where there is a gap: two that touch have no need of it.
            if touch or (pair.gap is not None and self.relations.reaches(pair.a, pair.b, pair.gap)):
                links[pair.a.id].add(pair.b.id)
                links[pair.b.id].add(pair.a.id)
            elif pair.gap is None or pair.gap <= rough:
                doubtful |= {pair.a.id, pair.b.id}
        groups, seen = [], set()
        by_id = {body.id: body for body in self.bodies}
        for body in self.bodies:
            if body.id in seen:
                continue
            found, waiting = [], [body.id]
            seen.add(body.id)
            while waiting:
                name = waiting.pop()
                found.append(name)
                more = links[name] - seen
                seen |= more
                waiting += sorted(more)
            groups.append(
                [by_id[name] for name in sorted(found, key=lambda name: self._order[name])]
            )
        return groups, doubtful

    def _apart(self, group: Sequence[Body], rest: Sequence[Body], pose: Pose) -> tuple[float, str]:
        """How far ``group`` is from the nearest of ``rest``, and which that is."""
        self.work.look(len(group) * len(rest))
        apart = sorted(
            (solids.box_gap(self.bounds(own, pose), self.bounds(other, pose)), i, j)
            for i, own in enumerate(group)
            for j, other in enumerate(rest)
        )
        near, name = math.inf, ""
        for least, i, j in apart:
            if least >= near:
                break
            a, b = self._in_order(group[i], rest[j])
            gap = self.measure(a, b, pose).gap
            near, name = min((near, name), (math.inf if gap is None else gap, rest[j].id))
        return near, name

    def _held(self, body: Body, pose: Pose) -> str:
        """The stated relation that holds ``body`` where ``pose`` puts it, or no text."""
        for name in self.relations.holders(body.owner):
            for other in self._owned.get(name, []):
                self.work.look()
                gap = self.measure(*self._in_order(body, other), pose).gap
                found = "" if gap is None else self.relations.holds(body, other, gap, pose.id)
                if found:
                    return found
        return ""

    def _float(self, body: Body, check: str, name: str, found: Sequence[tuple[float, str]]) -> None:
        poses = [pose for _, pose in found]
        gap, _ = min(found)
        if gap == math.inf and check == NOT_DECIDED:
            text = (
                f"Whether {body.id} touches anything is not decided, {self._say(poses)}: the "
                f"distance to {name} could not be measured."
            )
            self.findings.append(Finding(check, (body.id, name), text, poses))
            return
        if gap == math.inf:
            text = f"{body.id} touches nothing: there is nothing else to measure to."
            self.findings.append(Finding(check, (body.id,), text, poses))
            return
        far = least_and_most(found, "mm", "away")
        text = f"{body.id} touches nothing, {self._say(poses)}. The nearest is {name}, {far}."
        if body.part != solids.PIECE:
            text = (
                f"{body.id} touches none of the pieces the record puts {body.owner} in, "
                f"{self._say(poses)}. The nearest of them is {name}, {far}."
            )
        if check == NOT_DECIDED:
            text += " That is within what an envelope may be out by, so it may touch after all."
        elif body.part == solids.PIECE:
            text += (
                " There is no place recorded that holds it. A part that hangs on its leads, a "
                "strap or a cable reads like this too, and is no fault of the design by that."
            )
        numbers = {"gap": quantity(gap, "mm")}
        self.findings.append(Finding(check, (body.id, name), text, poses, numbers))

    def clearances(self) -> None:
        """A finding for every stated distance that is not kept in a pose it is stated for.

        In a pose it is not stated for, one that is not kept is a note.
        """
        for relation in self.record.relations:
            if relation.kind != CLEARANCE:
                continue
            missed, nearer = [], []
            for pose in self.record.poses:
                pairs = self._between(relation.a, relation.b, pose)
                known = [pair for pair in pairs if pair.gap is not None]
                if known and len(known) == len(pairs):
                    nearer.append((pose.id, known))
                elif pose.id in relation.poses:
                    missed.append(pose.id)
            about = (relation.a, relation.b)
            if missed:
                text = f"The room between {relation.a} and {relation.b} could not be measured"
                text += f" {self._say(missed)}."
                self.findings.append(Finding(NOT_DECIDED, about, text, missed))
            self._clearance(relation, nearer)

    def _clearance(
        self, relation: assembly_record.Relation, nearer: Sequence[tuple[str, Sequence[Pair]]]
    ) -> None:
        wanted, about = relation.numbers["at_least"], (relation.a, relation.b)
        short: dict[str, list[tuple[float, str]]] = {}
        for pose, known in nearer:
            # Where a part is rough, the least room it may leave and the most are told apart.
            least = min((p.gap or 0.0) - p.a.bigger - p.b.bigger for p in known)
            most = min((p.gap or 0.0) + p.a.smaller + p.b.smaller for p in known)
            if least >= wanted - NOISE_MM:
                continue
            check = CLEARANCE if most < wanted - NOISE_MM else NOT_DECIDED
            check = check if pose in relation.poses else NOTE
            short.setdefault(check, []).append((min(p.gap or 0.0 for p in known), pose))
        for check, found in short.items():
            poses, gap = [pose for _, pose in found], min(found)[0]
            text = f"{about[0]} and {about[1]} are {self._spread(found, poses, 'mm', 'apart')}; "
            text += f"the record asks for at least {wanted:g} mm"
            there = "those poses" if poses[1:] else "that pose"
            text += f", but not in {there}." if check == NOTE else "."
            if check == NOT_DECIDED:
                text += " One of them is known only roughly, so this is not decided."
            numbers = {"gap": quantity(round(gap, 4), "mm"), "at_least": quantity(wanted, "mm")}
            kept = self.notes if check == NOTE else self.findings
            kind = "unasked" if check == NOTE else ""
            kept.append(Finding(check, about, text, poses, numbers, kind))

    def screws(self) -> None:
        """Every screw's nut and holes."""
        for fastener in self.record.fasteners:
            self.relations.nut(fastener)
            what = "be held to its holes"
            self._try((fastener.id,), what, self.relations.holes, fastener, self.bodies)
            why = fastener_table.unlisted(fastener.standard, fastener.size, fastener.length)
            if why:
                text = (
                    f"{fastener.id} is {fastener.standard} {fastener.size} x {fastener.length:g}: "
                    f"{why}. See that it can be bought."
                )
                numbers = {"length": quantity(fastener.length, "mm")}
                self.notes.append(Finding(NOTE, (fastener.id,), text, [], numbers, "length"))

    def meshes(self) -> None:
        """Every gear mesh's circles and centre distance."""
        self._try(("the gears",), "be measured", self.relations.gears, self.bodies)

    def unneeded(self) -> None:
        """Every relation nothing needs, of those whose two sides were built and placed."""
        self.relations.unneeded(self._owned.keys() - self._unplaced)

    def run(self) -> None:
        """Every check that needs the solids, or as many as the bound on the work lets through."""
        stages = (
            ("where the pieces stand", self.place_all),
            ("pairs near each other", self.measure_near),
            ("solids of one piece", self.islands),
            ("what touches nothing", self.floating),
            ("groups that touch nothing", self.groups),
            ("stated distances", self.clearances),
            ("gear meshes", self.meshes),
            ("screws in their holes", self.screws),
            ("relations that nothing needs", self.unneeded),
        )
        for index, (name, stage) in enumerate(stages):
            self.work.stage = name
            try:
                stage()
            except NotReachedError as stopped:
                self.not_reached = [name for name, _ in stages[index:]]
                text = (
                    f"The check stopped at its bound of {stopped}. Nothing is decided about what "
                    f"it did not reach, or reached in part: {', '.join(self.not_reached)}."
                )
                self.findings.append(Finding(NOT_DECIDED, ("the check",), text))
                break
        self.pairs = [
            pair
            for pair in self._measured.values()
            if pair.gap is None or pair.gap <= LISTED_MM or pair.result == NOT_DECIDED
        ]
        self.overlaps()
        self.thin()
        self.close()
        self.findings += self.relations.findings
        self.notes += self.relations.notes


# ---- completeness: no kernel needed --------------------------------------------------------------


def fastener_items(fastener: Fastener) -> list[str]:
    """What one fastener takes from a parts list: its screw, its nut and its washers, by name."""
    found = [f"{fastener.standard} {fastener.size} x {fastener.length:g}"]
    if fastener.nut is not None:
        found.append(f"{fastener.nut.standard} {fastener.size}")
    return found + [f"{washer.standard} {fastener.size}" for washer in fastener.washers]


def read_parts_list(text: str) -> dict[str, int]:
    """The items of a parts list and how many of each.

    The list is ``{"format": "physgate.parts_list/1", "items": [{"item": "plate", "quantity":
    {"value": 1, "unit": "1"}}]}``. A fastener's item is its standard, size and length, as
    :func:`fastener_items` writes it.

    Raises:
        HelperRefusedError: it is not one, or it names an item twice.
    """
    given = assembly_record.load_json(text, "the parts list")
    if not isinstance(given, dict) or given.get("format") != PARTS_LIST:
        raise HelperRefusedError(f"a parts list has the format {PARTS_LIST!r}")
    if set(given) != {"format", "items"} or not isinstance(given["items"], list):
        raise HelperRefusedError("a parts list has a list of items and nothing else")
    found: dict[str, int] = {}
    for one in given["items"]:
        if not isinstance(one, dict) or set(one) != {"item", "quantity"}:
            raise HelperRefusedError("each item of a parts list is an item and a quantity")
        name, wanted = one["item"], one["quantity"]
        if not isinstance(name, str) or not name.strip() or name in found:
            raise HelperRefusedError(f"the parts list's item {name!r} is no name, or there twice")
        if not isinstance(wanted, dict) or set(wanted) != {"value", "unit"}:
            raise HelperRefusedError(f"the parts list's {name} has a quantity without its unit")
        number = wanted["value"]
        whole = isinstance(number, int) and not isinstance(number, bool) and number > 0
        if wanted["unit"] != "1" or not whole:
            raise HelperRefusedError(f"the parts list's {name} is not counted in whole pieces")
        found[name] = number
    return found


def completeness(record: Record, parts_list: Mapping[str, int] | None) -> list[Finding]:
    """What the entries, their quantities and the parts list do not agree on."""
    found = []
    places = Counter(piece.item for piece in record.pieces if piece.part_of is None)
    stated: dict[str, set[int]] = {}
    for piece in record.pieces:
        stated.setdefault(piece.item, set()).add(piece.quantity)
    for item, wanted in stated.items():
        if wanted != {places[item]}:
            says = " and ".join(str(number) for number in sorted(wanted))
            text = f"{item} is placed {places[item]} times; its entries say {says} are needed."
            found.append(Finding(COMPLETENESS, (item,), text))
    if parts_list is None:
        return found
    for fastener in record.fasteners:
        places.update(fastener_items(fastener))
    for item in sorted(set(places) | set(parts_list)):
        placed, listed = places.get(item, 0), parts_list.get(item, 0)
        if placed == listed:
            continue
        if listed == 0:
            text = f"{item} is placed {placed} times and is not on the parts list."
        elif placed == 0:
            text = (
                f"{item} is on the parts list ({listed}): no place recorded, so nothing about it "
                "was checked. For a cable, a strap or a ribbon that is no fault of the design."
            )
        else:
            text = f"{item} is placed {placed} times; the parts list says {listed}."
        found.append(Finding(COMPLETENESS, (item,), text))
    return found


# ---- the report ---------------------------------------------------------------------------------


def _finding_entry(finding: Finding) -> dict[str, Any]:
    return {
        "check": finding.check,
        "about": list(finding.about),
        "poses": finding.poses,
        "text": finding.text,
        "numbers": finding.numbers,
    }


def _pair_entry(pair: Pair) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "a": pair.a.id,
        "b": pair.b.id,
        "poses": list(pair.poses),
        "result": pair.result,
        "gap": None if pair.gap is None else quantity(round(pair.gap, 4), "mm"),
        "shared": quantity(round(pair.volume, 4), "mm**3"),
        "depth": None if pair.depth is None else quantity(round(pair.depth, 4), "mm"),
        "covered_by": pair.covered_by or None,
        "why": pair.why or None,
    }
    return entry


def _smallest(record: Record, pairs: Sequence[Pair]) -> dict[str, Any] | None:
    """The smallest gap between two bodies that do not touch, or None where there is none.

    A screw's play in its own holes is left out: it is meant to be small, and would hide the rest.
    """
    own = {(f.id, name) for f in record.fasteners for name in (*f.through, f.into)}
    apart = [
        pair
        for pair in pairs
        if pair.result == GAP
        and pair.gap is not None
        and not (pair.b.part == solids.SHANK and (pair.b.owner, pair.a.owner) in own)
    ]
    if not apart:
        return None
    least = min(round(pair.gap or 0.0, 4) for pair in apart)
    pair = min(
        (one for one in apart if round(one.gap or 0.0, 4) == least),
        key=lambda one: (one.a.id, one.b.id),
    )
    there = {
        pose
        for one in apart
        if (one.a.id, one.b.id, round(one.gap or 0.0, 4)) == (pair.a.id, pair.b.id, least)
        for pose in one.poses
    }
    return {
        "between": [pair.a.id, pair.b.id],
        "poses": [pose.id for pose in record.poses if pose.id in there],
        "gap": quantity(least, "mm"),
    }


def set_by_author(record: Record) -> list[dict[str, Any]]:
    """What the record's author set and the run did not: each text once, with its entries."""
    found: dict[str, list[str]] = {}
    entries = (*record.pieces, *record.fasteners, *record.joints, *record.poses)
    given = [(entry.id, entry.not_from_run) for entry in entries]
    given += [(name_of(relation), relation.not_from_run) for relation in record.relations]
    for name, texts in given:
        for text in texts:
            found.setdefault(text, []).append(name)
    return [{"set": text, "for": names} for text, names in found.items()]


def not_recorded(reason: str) -> dict[str, Any]:
    """The report of a run whose assembly was not recorded: nothing was checked, and why."""
    return {
        "format": FORMAT,
        "state": assembly_record.NOT_RECORDED,
        "reason": reason,
        "tolerances": dict(TOLERANCES),
        "limits": fastener_table.limits(),
        "not_covered": list(NOT_COVERED),
    }


def check(
    record: Record, root: str | os.PathLike[str], parts_list: Mapping[str, int] | None = None
) -> dict[str, Any]:
    """The report on ``record``, whose files are read from ``root``."""
    fit = Fit(record, root)
    fit.run()
    findings = [*fit.findings, *completeness(record, parts_list)]
    findings.sort(key=lambda finding: ORDER.index(finding.check))
    # A pair is counted once for all the poses its finding names together, as a reader sees it.
    results = Counter(pairs[0].result for pairs in fit._alike())
    return {
        "format": FORMAT,
        "state": IN_PART if fit.not_reached else CHECKED,
        # What was read, so that a reader can tell which design the report is about.
        "files": [{"file": name, "sha256": fit.files[name]} for name in sorted(fit.files)],
        "not_reached": fit.not_reached,
        "advice": "for a person to read; it blocks nothing and proves nothing works",
        "poses": [pose.id for pose in record.poses],
        "pieces": quantity(len(record.pieces), "1"),
        "fasteners": quantity(len(record.fasteners), "1"),
        "results": {
            name: quantity(results[name], "1") for name in (CLASH, TOUCHING, GAP, NOT_DECIDED)
        },
        "measured": quantity(fit.work.done["measurements"], "1"),
        "smallest_gap": _smallest(record, fit.pairs),
        "parts_list": "compared" if parts_list is not None else "not given, so not compared",
        "findings": [_finding_entry(finding) for finding in findings],
        "covered": fit.relations.covered,
        "notes": [_finding_entry(note) | {"kind": note.kind} for note in fit.notes],
        "pairs": [_pair_entry(pair) for pair in fit.pairs],
        "set_by_author": set_by_author(record),
        "tolerances": dict(TOLERANCES),
        "limits": fastener_table.limits(),
        "not_covered": list(NOT_COVERED),
        "libraries": geometry.library_versions(),
    }


def check_run(
    root: str | os.PathLike[str], parts_list: Mapping[str, int] | None = None
) -> dict[str, Any]:
    """The report on the run at ``root``; ``not recorded`` where it has no record.

    Raises:
        HelperRefusedError: there is a record and it cannot be read.
    """
    record = assembly_record.read(root)
    if isinstance(record, NotRecorded):
        return not_recorded(record.reason)
    return check(record, root, parts_list)


def as_text(report: Mapping[str, Any]) -> str:
    """The report as a person reads it: what to look at first, and the tables in an appendix."""
    lines = ["Assembly fit check. It advises only: it blocks nothing.", ""]
    if report["state"] == assembly_record.NOT_RECORDED:
        lines += [f"Not recorded: {report['reason']}", "Nothing was checked."]
        return "\n".join([*lines, *_not_covered(report), *_tables(report)]) + "\n"
    every = len(report["poses"])
    if report["not_reached"]:
        lines += [f"Not finished. Not reached: {', '.join(report['not_reached'])}.", ""]
    results = report["results"]
    lines.append(
        f"{many(report['pieces']['value'], 'piece')} and "
        f"{many(report['fasteners']['value'], 'fastener')}, in "
        f"{many(every, 'pose')} ({some(report['poses'])})."
    )
    counts = ", ".join(f"{results[name]['value']} {name}" for name in results)
    lines.append(
        f"Pairs within {LISTED_MM:g} mm of each other, one that is alike in several poses counted "
        f"once: {counts}."
    )
    smallest = report["smallest_gap"]
    if smallest is not None:
        gap, between = smallest["gap"], " and ".join(smallest["between"])
        lines.append(
            f"Smallest gap, a screw's play in its own holes left out: {gap['value']:g} "
            f"{gap['unit']}, between {between} {at_pose(smallest['poses'], every)}."
        )
    lines.append(f"Parts list: {report['parts_list']}.")
    lines += ["", f"To look at ({len(report['findings'])}):"]
    for index, finding in enumerate(report["findings"], start=1):
        lines.append(f"{index}. {finding['check'].upper()}. {finding['text']}")
    if not report["findings"]:
        lines.append("Nothing was found by these checks.")
    lines += _notes(report["notes"])
    own = report["set_by_author"]
    lines += ["", f"Set by whoever wrote the record, and not by the run ({len(own)}):"]
    lines += [f"- {some(one['for'])}: {one['set']}" for one in own]
    if not own:
        lines.append("Nothing, says the record.")
    lines += _not_covered(report)
    covered = report["covered"]
    lines += ["", "Appendix", ""]
    lines.append(f"Excused by what the record states, so not a finding ({len(covered)}):")
    lines += [f"- {_covered_line(one, every)}" for one in covered]
    lines += [
        "",
        f"Solids placed and measured: {report['measured']['value']} times, of at most "
        f"{MEASUREMENTS:g}.",
    ]
    return "\n".join([*lines, *_tables(report)]) + "\n"


def _not_covered(report: Mapping[str, Any]) -> list[str]:
    return ["", "Not covered by this check:", *(f"- {line}" for line in report["not_covered"])]


def _tables(report: Mapping[str, Any]) -> list[str]:
    """The numbers every report judges by, and where those of a source are from."""
    lines = ["", "The numbers this check decides with:"]
    for name, one in report["tolerances"].items():
        unit = "" if one["unit"] == "1" else f" {one['unit']}"
        lines.append(f"- {name}, {one['value']:g}{unit}: {one['decides']}.")
    lines += ["", "The limits it takes from a source:"]
    for one in report["limits"]:
        unit = "" if one["unit"] == "1" else f" {one['unit']}"
        lines.append(f"- {one['limit']}, {one['value']:g}{unit}: {one['source']}.")
    return lines


def _covered_line(one: Mapping[str, Any], every: int) -> str:
    """One thing a relation excused: how much, where, what the record states and why."""
    amount, stated = one["amount"], one["stated"]
    states = _values(stated)
    states += f", in {one['material']}" if one["material"] else ""
    found = f" Measured: {_values(one['measured'])}." if one["measured"] else ""
    reason = f" Reason given: {one['reason']}." if one["reason"] else ""
    return (
        f"{one['relation']}: {amount['value']:g} {amount['unit']} between "
        f"{' and '.join(one['between'])}, {at_pose(one['poses'], every)}. It states: "
        f"{states}.{found}{reason}"
    )


def _values(given: Mapping[str, Any]) -> str:
    """Some quantities by name, as a line gives them."""
    return ", ".join(
        f"{key.replace('_', ' ')} {n['value']:g}" + ("" if n["unit"] == "1" else f" {n['unit']}")
        for key, n in given.items()
    )


@dataclass(frozen=True)
class Kind:
    """What one line says of many notes of one kind, with the ``worst`` of one ``number`` in it.

    ``who`` says whether the line names both sides of each pair or its screw alone.
    """

    said: str
    number: str = ""
    worst: Callable[..., Any] = min
    who: str = "both"


#: The notes in the groups and the order a reader gets them in. What no kind here names comes last.
GROUPS: Mapping[str, Mapping[str, Kind]] = {
    "Parts that may meet": {
        "near": Kind(
            "pairs may meet, for an envelope among them is known no better than their gap. The "
            "smallest gap is {} mm",
            "gap",
        ),
        "unasked": Kind(
            "pairs are nearer than the record asks, in poses it does not ask it for. The smallest "
            "gap is {} mm",
            "gap",
        ),
    },
    "Unusual openings": {
        "slot": Kind(
            "openings are not one round hole. Their screws have at least {} mm of room", "room"
        ),
        "open": Kind("holes are open on one side"),
    },
    "Screw lengths": {
        "length": Kind(
            "screws are of a length their source does not list. See that they can be bought",
            who="screws",
        ),
        "past": Kind("screws end past what holds them, at most {} mm", "out", max, "screws"),
        "before": Kind(
            "set screws begin before their part, on the side of their key, at most {} mm",
            "out",
            max,
            "screws",
        ),
    },
    "Close holes": {
        "close": Kind(
            "holes are narrower than ISO 273's finest. Their screws pass, with at least {} mm of "
            "play",
            "play",
        ),
    },
    "Overlaps too small to be a clash": {
        "skin": Kind("thin overlaps, at most {} mm thick, are taken as touching", "thickness", max),
        "small": Kind("small overlaps, at most {} mm3, are taken as touching", "shared", max),
    },
}


def _notes(notes: Sequence[Mapping[str, Any]]) -> list[str]:
    """The notes in their groups. Those of one kind are one line, which says how many they are."""
    lines = ["", f"Notes, no fault by themselves ({len(notes)})."]
    if notes:
        lines[-1] += " Many alike are one line here; the JSON report lists each of them."
    left = list(notes)
    for group, kinds in GROUPS.items():
        found = {name: [one for one in notes if one["kind"] == name] for name in kinds}
        if not any(found.values()):
            continue
        lines += ["", f"{group} ({sum(len(alike) for alike in found.values())}):"]
        lines += [f"- {_alike(kinds[name], alike)}" for name, alike in found.items() if alike]
        left = [one for one in left if one["kind"] not in kinds]
    if left:
        lines += ["", f"Other notes ({len(left)}):", *(f"- {one['text']}" for one in left)]
    return lines


def _alike(kind: Kind, notes: Sequence[Mapping[str, Any]]) -> str:
    """One line for ``notes``, all of one kind; one that is alone keeps its own sentence."""
    if not notes[1:]:
        return str(notes[0]["text"])
    said = kind.said
    if kind.number:
        value = kind.worst(note["numbers"][kind.number]["value"] for note in notes)
        said = said.format(f"{value:.3g}")
    about = [note["about"] for note in notes]
    places = some([names[0] for names in about]) if kind.who == "screws" else _places(about)
    return f"{len(notes)} {said}: {places}."


def _places(about: Sequence[Sequence[str]]) -> str:
    """The parts of many pairs, each once, with what it is paired with or how often it is."""
    # Of the two sides of a pair, the one with fewer names: a frame, and not each of its screws.
    side = min((0, 1), key=lambda one: len({names[one] for names in about}))
    found: dict[str, list[str]] = {}
    for names in about:
        found.setdefault(names[side], []).append(names[1 - side])
    if about[NAMED:]:
        return some([f"{one} ({len(others)})" for one, others in found.items()])
    return "; ".join(f"{one} with {', '.join(others)}" for one, others in found.items())


def main(argv: Sequence[str] | None = None) -> int:
    """Print the report on the run at ROOT, and write it to ``--out`` where that is given.

    0 whatever it finds, 2 where the record is refused, and 1 where only the file was not written.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("root", help="the run's merged work, which holds modules/")
    parser.add_argument("--parts-list", help=f"a list of format {PARTS_LIST}")
    parser.add_argument("--out", help="also write the report here, as JSON")
    args = parser.parse_args(argv)
    code = 0
    try:
        listed = None
        if args.parts_list is not None:
            text = assembly_record.read_text(args.parts_list, "the parts list")
            listed = read_parts_list(text)
        report = check_run(args.root, listed)
    except HelperRefusedError as refused:
        print(f"refused: {refused}", file=sys.stderr)
        report, code = not_recorded(f"the record could not be read: {refused}"), 2
    except Exception as broken:  # noqa: BLE001 - a report that says so, whatever it was
        print(f"broke down: {type(broken).__name__}: {broken}", file=sys.stderr)
        why = f"the check broke down on it ({type(broken).__name__}: {broken})"
        report, code = not_recorded(why), 2
    # Printed first: the work is done, and a file that cannot be written must not lose it.
    print(as_text(report), end="")
    if args.out is not None:
        try:
            with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
        except OSError as refused:
            print(f"not written: {args.out}: {refused.strerror}", file=sys.stderr)
            code = code or 1
    return code


if __name__ == "__main__":
    sys.exit(main())
