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
- **hole**: a hole the screw cannot pass, or off its axis, too little thread, or a screw too short
  for its nut or for the piece it goes into (:mod:`assembly_relations`);
- **clearance**: a pair the record says keeps a distance, nearer than that in a pose it names;
- **relation**: one that is exceeded, or that nothing needs;
- **completeness**: an item with more or fewer places than its quantity, and, where a parts list
  is given, an item of one that is missing from the other;
- **freshness**: a file that is missing, unreadable, or not the shape the record was made for.

Beside the findings the report lists what the stated relations covered, with each amount and
reason, and **notes**: a hole that is close, a slot, an overlap too thin to be a clash, and an
envelope nearer to something than its own uncertainty. A note is no fault by itself.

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
from dataclasses import dataclass, replace
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import assembly_record  # noqa: E402
import assembly_solids as solids  # noqa: E402
import geometry  # noqa: E402
from assembly_numbers import (  # noqa: E402
    HOLD_MM,
    LISTED_MM,
    LOOKS,
    MEASUREMENTS,
    NOISE_MM,
    SHARED_MM3,
    TOLERANCES,
    TOUCHING_MM,
)
from assembly_record import Exact, Fastener, NotRecorded, Pose, Record  # noqa: E402
from assembly_relations import HOLE, NOTE, RELATION, Relations  # noqa: E402
from assembly_solids import (  # noqa: E402
    Body,
    Finding,
    KernelRefusedError,
    Motion,
    NotReachedError,
    asked,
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
    "Gears whose axes cross. A record can state a mesh between parallel axes only, so a bevel or "
    "miter pair whose teeth are not drawn shows as a clash.",
    f"What bridges a stated hold. It is taken at the record's word up to {HOLD_MM:g} mm.",
    "Whether two groups of pieces that each hold together are held to each other.",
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


def at_pose(poses: Sequence[str], every: int) -> str:
    """The poses as a finding's sentence names them."""
    if len(poses) == every:
        return "in every pose" if poses[1:] else f"in pose {poses[0]}"
    return f"in pose {', '.join(poses)}"


class Fit:
    """One assembly, built and measured."""

    def __init__(self, record: Record, root: str | os.PathLike[str]) -> None:
        """Build every body of ``record``, reading its files from ``root``."""
        self.record = record
        self.motion = Motion(record.joints)
        self.relations = Relations(record, self.motion)
        self.findings: list[Finding] = []
        self.notes: list[Finding] = []
        self.pairs: list[Pair] = []
        self.bodies: list[Body] = []
        self.not_reached: list[str] = []
        self.steps = 0
        self._looks = 0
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

    def _try(self, about: tuple[str, ...], what: str, call: Callable[..., Any], *given: Any) -> Any:  # noqa: ANN401 - whatever the call takes
        """What ``call`` answers, or None and a finding that says why there is nothing."""
        try:
            return asked(call, *given)
        except KernelRefusedError as refused:
            text = f"{' and '.join(about)} could not {what}, so nothing about it is decided: "
            self.findings.append(Finding(NOT_DECIDED, about, f"{text}{refused}."))
            return None

    def _step(self) -> None:
        """Count one solid placed or one pair measured, and stop where the bound is reached."""
        if self.steps >= MEASUREMENTS:
            raise NotReachedError(f"{MEASUREMENTS:g} measurements")
        self.steps += 1

    def _look(self) -> None:
        """Count one pair looked at, and stop where the bound is reached."""
        if self._looks >= LOOKS:
            raise NotReachedError(f"{LOOKS:g} looks at a pair")
        self._looks += 1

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
        self._fresh(wanted, path, shape)
        return shape

    def _fresh(self, wanted: Exact, path: str, shape: Any) -> None:  # noqa: ANN401 - the kernel's
        """Say so where the file is not the shape the record names, or that cannot be told."""
        if wanted.sha256 is not None:
            with open(path, "rb") as handle:
                now = hashlib.file_digest(handle, "sha256").hexdigest()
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
            self._step()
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
                    break

    def measure(self, a: Body, b: Body, pose: Pose) -> Pair:
        """What ``a`` and ``b`` measure in ``pose``, and in every pose that places them alike."""
        key = (a.id, b.id, self.motion.between(a.moves_with, b.moves_with, pose))
        if key not in self._measured:
            self._step()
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
        left, covered_by = solids.thick(cover.left), " and ".join(cover.by)
        if solids.volume_of(left) <= SHARED_MM3:
            gap = 0.0 if volume > 0 else solids.distance(one, other)
            touching = covered_by or gap <= TOUCHING_MM
            result = TOUCHING if touching else GAP
            pair = Pair(a, b, result, alike, gap, volume, covered_by=covered_by)
            thin = solids.volume_of(cover.left)
            if thin > SHARED_MM3:
                pair.skin = (thin, solids.thickness(cover.left))
            return pair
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
        if cover.undrawn:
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

    def _others(self, body: Body) -> list[Body]:
        return [other for other in self.bodies if other.owner != body.owner]

    def measure_near(self) -> None:
        """Measure every pair that may lie within the listed distance, in every pose."""
        for pose in self.record.poses:
            for index, a in enumerate(self.bodies):
                for b in self.bodies[index + 1 :]:
                    if a.owner == b.owner:
                        continue
                    self._look()
                    if solids.box_gap(self.bounds(a, pose), self.bounds(b, pose)) <= LISTED_MM:
                        self.measure(a, b, pose)

    # ---- findings ---------------------------------------------------------------------------

    def _say(self, poses: Sequence[str]) -> str:
        return at_pose(poses, len(self.record.poses))

    def _alike(self) -> list[Pair]:
        """The listed pairs; two that measure the same in different poses are one."""
        found: dict[tuple[Any, ...], Pair] = {}
        for pair in self.pairs:
            depth = None if pair.depth is None else round(pair.depth, 2)
            same = (pair.a.id, pair.b.id, pair.result, pair.why, round(pair.volume, 2), depth)
            if same in found:
                found[same].poses += pair.poses
            else:
                found[same] = replace(pair, poses=list(pair.poses))
        order = [pose.id for pose in self.record.poses]
        for pair in found.values():
            pair.poses.sort(key=order.index)
        return list(found.values())

    def overlaps(self) -> None:
        """A finding for every clash, and for every pair that is not decided."""
        for pair in self._alike():
            if pair.undrawn:
                # Said once, for the screw and the hole that is not drawn.
                continue
            names, when = f"{pair.a.id} and {pair.b.id}", self._say(pair.poses)
            numbers = {"shared": quantity(round(pair.volume, 4), "mm**3")}
            place = ""
            if pair.centre is not None:
                spot = [round(number, 2) + 0.0 for number in pair.centre]
                numbers["around"] = quantity(spot, "mm")
                place = f" around ({', '.join(f'{number:g}' for number in spot)}) mm"
            if pair.depth is not None:
                numbers["depth"] = quantity(round(pair.depth, 4), "mm")
                place += f", {pair.depth:.2f} mm deep"
            if pair.result == CLASH:
                text = f"{names} share {pair.volume:.2f} mm3{place}, {when}."
                if pair.covered_by:
                    text += f" That is what the {pair.covered_by} does not cover."
            elif pair.result == NOT_DECIDED and pair.centre is not None:
                text = (
                    f"{names} overlap by {pair.volume:.2f} mm3{place}, {when}, but whether they "
                    f"clash is not decided: {pair.why}."
                )
            elif pair.result == NOT_DECIDED:
                text = f"{names} could not be measured {when}: {pair.why}."
            else:
                continue
            about = (pair.a.id, pair.b.id)
            self.findings.append(Finding(pair.result, about, text, list(pair.poses), numbers))

    def thin(self) -> None:
        """A note for every overlap that is only too thin to be said to clash."""
        for pair in self._alike():
            if pair.skin is None:
                continue
            shared, thick = pair.skin
            text = (
                f"{pair.a.id} and {pair.b.id} share {shared:.2f} mm3 {self._say(pair.poses)}, "
                f"{thick:.4f} mm thick on average: taken as touching, not as a clash."
            )
            numbers = {
                "shared": quantity(round(shared, 4), "mm**3"),
                "thickness": quantity(round(thick, 6), "mm"),
            }
            self.notes.append(Finding(NOTE, (pair.a.id, pair.b.id), text, pair.poses, numbers))

    def close(self) -> None:
        """A note for every envelope that is nearer to something than it is known."""
        for pair in self._alike():
            rough = pair.a.bigger + pair.b.bigger
            if pair.result != GAP or pair.gap is None or pair.gap >= rough:
                continue
            text = (
                f"{pair.a.id} and {pair.b.id} are {pair.gap:.2f} mm apart {self._say(pair.poses)}, "
                f"and an envelope among them may be out by {rough:g} mm: they may meet."
            )
            numbers = {"gap": quantity(round(pair.gap, 4), "mm"), "out_by": quantity(rough, "mm")}
            self.notes.append(Finding(NOTE, (pair.a.id, pair.b.id), text, pair.poses, numbers))

    def nearest(self, body: Body, pose: Pose) -> tuple[Pair | None, list[Pair]]:
        """The pair of ``body`` and whatever of another entry lies nearest to it in ``pose``.

        Beside it, the pairs on the way that could not be measured: one of them may be nearer.
        """
        own = self.bounds(body, pose)
        apart = sorted(
            (
                (solids.box_gap(own, self.bounds(other, pose)), other)
                for other in self._others(body)
            ),
            key=lambda found: found[0],
        )
        best: Pair | None = None
        nearest, missed = math.inf, []
        for least, other in apart:
            if least >= nearest:
                break
            a, b = sorted((body, other), key=self.bodies.index)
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
        groups = solids.pieces_of(body.outer)
        if not groups[1:]:
            return
        for index, group in enumerate(groups, start=1):
            alone: dict[tuple[str, float], list[str]] = {}
            for pose in self.record.poses:
                shape = self.motion.shape(group, body.moves_with, pose)
                own, near, name = solids.bounds(shape), math.inf, ""
                for other in self._others(body):
                    if solids.box_gap(own, self.bounds(other, pose)) >= near:
                        continue
                    self._step()
                    gap = solids.distance(shape, self.placed(other, pose))
                    near, name = min((near, name), (gap, other.id))
                    if near <= TOUCHING_MM:
                        break
                if TOUCHING_MM < near < math.inf:
                    alone.setdefault((name, round(near, 4)), []).append(pose.id)
            for (name, gap), poses in alone.items():
                text = (
                    f"{body.id} is {len(groups)} solids that do not meet, and number {index} of "
                    f"them touches nothing, {self._say(poses)}. The nearest is {name}, "
                    f"{gap:.2f} mm away."
                )
                numbers = {"gap": quantity(gap, "mm")}
                self.findings.append(Finding(FLOATING, (body.id, name), text, poses, numbers))

    def _resting(self) -> list[Body]:
        """The bodies that must touch something of another entry: all but a shank under a head.

        Of a head and its washers only the washer nearest the part is asked, and so for a nut.
        """
        found = []
        for body in self.bodies:
            own = {other.part for other in self.bodies if other.owner == body.owner}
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
            loose: dict[tuple[str, str, float | None], list[str]] = {}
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
                loose.setdefault((check, name, gap), []).append(pose.id)
            for (check, name, gap), poses in loose.items():
                self._float(body, check, name, gap, poses)

    def _held(self, body: Body, pose: Pose) -> str:
        """The stated relation that holds ``body`` where ``pose`` puts it, or no text."""
        for name in self.relations.holders(body.owner):
            for other in self.bodies:
                if other.owner == name:
                    a, b = sorted((body, other), key=self.bodies.index)
                    gap = self.measure(a, b, pose).gap
                    found = "" if gap is None else self.relations.holds(body, other, gap, pose.id)
                    if found:
                        return found
        return ""

    def _float(
        self, body: Body, check: str, name: str, gap: float | None, poses: list[str]
    ) -> None:
        if gap is None and check == NOT_DECIDED:
            text = (
                f"Whether {body.id} touches anything is not decided, {self._say(poses)}: the "
                f"distance to {name} could not be measured."
            )
            self.findings.append(Finding(check, (body.id, name), text, poses))
            return
        if gap is None:
            text = f"{body.id} touches nothing: there is nothing else to measure to."
            self.findings.append(Finding(check, (body.id,), text, poses))
            return
        text = f"{body.id} touches nothing, {self._say(poses)}. The nearest is {name}, {gap:.2f} mm"
        text += " away."
        if check == NOT_DECIDED:
            text += " That is within what an envelope may be out by, so it may touch after all."
        numbers = {"gap": quantity(gap, "mm")}
        self.findings.append(Finding(check, (body.id, name), text, poses, numbers))

    def clearances(self) -> None:
        """A finding for every stated distance that is not kept in a pose it is stated for."""
        poses = {pose.id: pose for pose in self.record.poses}
        for relation in self.record.relations:
            if relation.kind != CLEARANCE:
                continue
            wanted = relation.numbers["at_least"]
            for name in relation.poses:
                pairs = [
                    self.measure(*sorted((a, b), key=self.bodies.index), poses[name])
                    for a in self.bodies
                    if a.owner == relation.a
                    for b in self.bodies
                    if b.owner == relation.b
                ]
                known = [pair for pair in pairs if pair.gap is not None]
                about = (relation.a, relation.b)
                if not known or len(known) < len(pairs):
                    text = f"The room between {relation.a} and {relation.b} could not be measured"
                    text += f" {self._say([name])}."
                    self.findings.append(Finding(NOT_DECIDED, about, text, [name]))
                    continue
                self._clearance(about, name, wanted, known)

    def _clearance(
        self, about: tuple[str, str], pose: str, wanted: float, known: Sequence[Pair]
    ) -> None:
        # Where a part is rough, the least room it may leave and the most are both told apart.
        least = min((p.gap or 0.0) - p.a.bigger - p.b.bigger for p in known)
        most = min((p.gap or 0.0) + p.a.smaller + p.b.smaller for p in known)
        if least >= wanted - NOISE_MM:
            return
        gap = min(p.gap or 0.0 for p in known)
        text = f"{about[0]} and {about[1]} are {gap:.2f} mm apart {self._say([pose])}; the record "
        text += f"asks for at least {wanted:g} mm."
        check = CLEARANCE
        if most >= wanted - NOISE_MM:
            check = NOT_DECIDED
            text += " One of them is known only roughly, so this is not decided."
        numbers = {"gap": quantity(round(gap, 4), "mm"), "at_least": quantity(wanted, "mm")}
        self.findings.append(Finding(check, about, text, [pose], numbers))

    def screws(self) -> None:
        """Every screw's nut and holes."""
        for fastener in self.record.fasteners:
            self.relations.nut(fastener)
            self._step()
            what = "be held to its holes"
            self._try((fastener.id,), what, self.relations.holes, fastener, self.bodies)

    def meshes(self) -> None:
        """Every gear mesh's circles and centre distance."""
        self._try(("the gears",), "be measured", self.relations.gears, self.bodies)

    def run(self) -> None:
        """Every check that needs the solids, or as many as the bound on the work lets through."""
        stages = (
            ("where the pieces stand", self.place_all),
            ("pairs near each other", self.measure_near),
            ("solids of one piece", self.islands),
            ("what touches nothing", self.floating),
            ("stated distances", self.clearances),
            ("gear meshes", self.meshes),
            ("screws in their holes", self.screws),
            ("relations that nothing needs", self.relations.unneeded),
        )
        for index, (_, stage) in enumerate(stages):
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
            text = f"{item} is on the parts list ({listed}) and has no place in the assembly."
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
    pair = min(apart, key=lambda one: one.gap or 0.0)
    return {
        "between": [pair.a.id, pair.b.id],
        "poses": list(pair.poses),
        "gap": quantity(round(pair.gap or 0.0, 4), "mm"),
    }


def not_recorded(reason: str) -> dict[str, Any]:
    """The report of a run whose assembly was not recorded: nothing was checked, and why."""
    return {
        "format": FORMAT,
        "state": assembly_record.NOT_RECORDED,
        "reason": reason,
        "tolerances": dict(TOLERANCES),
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
    results = Counter(pair.result for pair in fit.pairs)
    return {
        "format": FORMAT,
        "state": IN_PART if fit.not_reached else CHECKED,
        "not_reached": fit.not_reached,
        "advice": "for a person to read; it blocks nothing and proves nothing works",
        "poses": [pose.id for pose in record.poses],
        "pieces": quantity(len(record.pieces), "1"),
        "fasteners": quantity(len(record.fasteners), "1"),
        "results": {
            name: quantity(results[name], "1") for name in (CLASH, TOUCHING, GAP, NOT_DECIDED)
        },
        "measured": quantity(fit.steps, "1"),
        "smallest_gap": _smallest(record, fit.pairs),
        "parts_list": "compared" if parts_list is not None else "not given, so not compared",
        "findings": [_finding_entry(finding) for finding in findings],
        "covered": fit.relations.covered,
        "notes": [_finding_entry(note) for note in fit.notes],
        "pairs": [_pair_entry(pair) for pair in fit.pairs],
        "tolerances": dict(TOLERANCES),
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
    """The report as a person reads it."""
    lines = ["Assembly fit check. It advises only: it blocks nothing.", ""]
    if report["state"] == assembly_record.NOT_RECORDED:
        lines += [f"Not recorded: {report['reason']}", "Nothing was checked."]
        return "\n".join([*lines, *_always(report)]) + "\n"
    if report["not_reached"]:
        lines += [f"Not finished. Not reached: {', '.join(report['not_reached'])}.", ""]
    results = report["results"]
    lines.append(
        f"{report['pieces']['value']} pieces and {report['fasteners']['value']} fasteners, in "
        f"{len(report['poses'])} poses ({', '.join(report['poses'])})."
    )
    counts = ", ".join(f"{results[name]['value']} {name}" for name in results)
    lines.append(f"Pairs within {LISTED_MM:g} mm of each other: {counts}.")
    smallest = report["smallest_gap"]
    if smallest is not None:
        gap, between = smallest["gap"], " and ".join(smallest["between"])
        lines.append(
            f"Smallest gap, a screw's play in its own holes left out: {gap['value']:g} "
            f"{gap['unit']}, between {between} in pose {', '.join(smallest['poses'])}."
        )
    lines.append(
        f"Solids placed and measured: {report['measured']['value']} times, of at most "
        f"{MEASUREMENTS:g}."
    )
    lines.append(f"Parts list: {report['parts_list']}.")
    lines += ["", f"To look at ({len(report['findings'])}):"]
    for index, finding in enumerate(report["findings"], start=1):
        lines.append(f"{index}. {finding['check'].upper()}. {finding['text']}")
    if not report["findings"]:
        lines.append("Nothing was found by these checks.")
    covered = report["covered"]
    lines += ["", f"Covered by what the record states, so not a finding ({len(covered)}):"]
    lines += [f"- {_covered_line(one, len(report['poses']))}" for one in covered]
    notes = _notes(report["notes"])
    lines += ["", f"Notes, no fault by themselves ({len(report['notes'])}):"]
    lines += [f"- {line}" for line in notes]
    return "\n".join([*lines, *_always(report)]) + "\n"


def _always(report: Mapping[str, Any]) -> list[str]:
    """What every report ends with: the numbers it judges by and what it does not cover."""
    lines = ["", "The numbers this check decides with:"]
    for name, one in report["tolerances"].items():
        unit = "" if one["unit"] == "1" else f" {one['unit']}"
        lines.append(f"- {name}, {one['value']:g}{unit}: {one['decides']}.")
    lines += ["", "Not covered by this check:"]
    return lines + [f"- {line}" for line in report["not_covered"]]


def _covered_line(one: Mapping[str, Any], every: int) -> str:
    """One thing a relation excused: how much, where, what the record states and why."""
    amount, stated = one["amount"], one["stated"]
    states = ", ".join(f"{key.replace('_', ' ')} {n['value']:g}" for key, n in stated.items())
    reason = f" Reason given: {one['reason']}." if one["reason"] else ""
    return (
        f"{one['relation']}: {amount['value']:g} {amount['unit']} between "
        f"{' and '.join(one['between'])}, {at_pose(one['poses'], every)}. It states, in mm: "
        f"{states}.{reason}"
    )


def _notes(notes: Sequence[Mapping[str, Any]]) -> list[str]:
    """The notes as lines; holes of one size for one play are one line, with every place named."""
    lines: dict[str, list[str]] = {}
    firsts: dict[str, str] = {}
    for note in notes:
        alike = json.dumps(note["numbers"]) if "play" in note["numbers"] else note["text"]
        firsts.setdefault(alike, note["text"])
        lines.setdefault(alike, []).append(" in ".join(note["about"]))
    return [
        firsts[alike] + (f" The same for {', '.join(places[1:])}." if places[1:] else "")
        for alike, places in lines.items()
    ]


def main(argv: Sequence[str] | None = None) -> int:
    """Print the report on the run at ROOT; 0 whatever it finds, 2 where the record is refused."""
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
    if args.out is not None:
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(as_text(report), end="")
    return code


if __name__ == "__main__":
    sys.exit(main())
