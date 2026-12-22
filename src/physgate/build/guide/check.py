"""The rules a build guide must pass before a screen shows it. Code alone; no model judges.

In order, and each a sentence when it fails:

1. **Names.** Every id is used once, and every id and file named elsewhere is there.
2. **Files.** Every file the guide names has the bytes it names, and every named file is used.
3. **Steps.** Every part in its place arrives in exactly one step; a part moves or is laid aside
   only after the step it arrived in.
4. **Counts.** The parts in place are as many as the parts list says; the printing makes exactly
   those that are printed; the shopping list gives at least those that are bought.
5. **Room.** No two parts share more than :data:`OVERLAP_MM3`, except a pair of kinds the guide
   declares as a fit, with its reason and within the volume it names. A declared fit that no two
   parts need is refused too, so the list cannot hide a mistake.
6. **Nothing floats.** Every part comes within :data:`TOUCH_MM` of another that is there when its
   step ends, unless it lies there alone, and the finished build is one body. A part that hangs in
   its wires says so.
7. **Seen.** In each step's own camera, every kind of part that arrives is in the picture, and at
   least one of each kind is not hidden behind something else, as it comes in or in its place (a
   washer is hidden for good once the screw head sits on it).

What passes these can still be wrong: a part turned the wrong way round may fit. The rules find
the mistakes that arithmetic can find.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import combinations

from physgate.build.guide.schema import AssemblyStep, Guide
from physgate.build.guide.solids import (
    AXES,
    Budget,
    MeshError,
    Placed,
    Shapes,
    Solid,
    Vec,
    glb_mesh,
    minus,
    overlap,
    plus,
    touches,
)
from physgate.build.models3d.glb import GlbError, read_glb

#: The most two parts may share without a declared fit, in cubic millimetres.
OVERLAP_MM3 = 1.0
#: How close two parts must come to be said to touch, in millimetres: a screw's play in its hole.
TOUCH_MM = 0.6
#: The camera's opening, top to bottom, in degrees; the app's own view uses the same.
VIEW_DEGREES = 32.0
#: The narrowest picture a step is judged in: as wide as it is tall.
VIEW_ASPECT = 1.0
#: How many of a part's sample lines must reach it for it to be seen.
SEEN_LINES = 2
#: How many lines along each side of a part find the points of its surface that are aimed at.
AIM_LINES = 9
#: The most reasons listed; a guide with more is as wrong as one with these.
MAX_REASONS = 40


@dataclass(frozen=True)
class Checked:
    """What the rules found: the reasons it is refused (none when it passes), and what was done."""

    reasons: tuple[str, ...]
    #: One line per rule that ran, in words, with its figures.
    ran: tuple[str, ...]

    @property
    def passed(self) -> bool:
        """Whether every rule passed."""
        return not self.reasons


def _twice(ids: Iterable[str]) -> list[str]:
    return sorted(one for one, n in Counter(ids).items() if n > 1)


def _names(guide: Guide) -> list[str]:
    """Rule 1, and that a printed part's file is a model."""
    found: list[str] = []
    listed = {one.file for one in guide.files}
    parts = {one.id: one for one in guide.parts}
    instances = {one.id for one in guide.instances}
    steps = {one.id for one in guide.assembly}
    kinds: list[tuple[str, list[str]]] = [
        ("file", [one.file for one in guide.files]),
        ("part", [one.id for one in guide.parts]),
        ("placed part", [one.id for one in guide.instances]),
        ("assembly step", [one.id for one in guide.assembly]),
        ("cable", [one.id for one in guide.cables]),
        ("wiring step", [one.id for one in guide.wiring]),
        ("shopping line", [one.id for one in guide.shopping]),
        ("printed part's line", [one.part for one in guide.prints]),
        ("maker's file", [one.maker.file for one in guide.parts if one.maker is not None]),
    ]
    lists = [*guide.program, *guide.tests]
    lists += [] if guide.wiring_checks is None else [guide.wiring_checks]
    kinds.append(("list", [one.id for one in lists]))
    kinds.append(("thing to do", [step.id for one in lists for step in one.steps]))
    for what, ids in kinds:
        found += [f"the {what} {one} is named twice" for one in _twice(ids)]

    def known(name: str, among: Iterable[str], what: str, where: str) -> None:
        if name not in among:
            found.append(f"{where} names the {what} {name}, which the guide does not have")

    for part in guide.parts:
        if part.file is not None:
            known(part.file, listed, "file", f"the part {part.id}")
            if not part.file.endswith(".glb"):
                found.append(f"the printed part {part.id} is not a 3D model (.glb)")
    for instance in guide.instances:
        known(instance.part, parts, "part", f"the placed part {instance.id}")
    for fit in guide.fits:
        for name in fit.parts:
            known(name, parts, "part", "a fit")
    for cable in guide.cables:
        known(cable.step, steps, "step", f"the cable {cable.id}")
    for step in guide.assembly:
        where = f"the step {step.id}"
        for move in (*step.arrivals, *step.moves):
            for name in move.instances:
                known(name, instances, "placed part", where)
        for name in step.aside:
            known(name, instances, "placed part", where)
    for wiring in guide.wiring:
        for side in (wiring.left_part, wiring.right_part):
            if side is not None:
                known(side, parts, "part", f"the wiring step {wiring.id}")
    for item in guide.shopping:
        for given in item.gives:
            known(given.part, parts, "part", f"the shopping line {item.id}")
    for printed in guide.prints:
        known(printed.part, parts, "part", "the print list")
        known(printed.file, listed, "file", "the print list")
    for one in lists:
        for do in one.steps:
            if do.file is not None:
                known(do.file, listed, "file", f"the step {do.id}")
    return found


def _files(guide: Guide, files: Mapping[str, bytes]) -> list[str]:
    """Rule 2."""
    found: list[str] = []
    used = {one.file for one in guide.parts if one.file is not None}
    used |= {one.file for one in guide.prints}
    lists = [*guide.program, *guide.tests]
    lists += [] if guide.wiring_checks is None else [guide.wiring_checks]
    used |= {do.file for one in lists for do in one.steps if do.file is not None}
    for one in guide.files:
        data = files.get(one.file)
        if data is None:
            found.append(f"the file {one.file} is not there")
        elif len(data) != one.size.value or hashlib.sha256(data).hexdigest() != one.sha256:
            found.append(f"the file {one.file} is not the one the guide names: its bytes changed")
        if one.file not in used:
            found.append(f"the file {one.file} is listed and used by nothing")
    return found


def _steps(guide: Guide) -> list[str]:
    """Rule 3."""
    found: list[str] = []
    arrives: dict[str, list[int]] = {one.id: [] for one in guide.instances}
    for at, step in enumerate(guide.assembly):
        for move in step.arrivals:
            for name in move.instances:
                arrives[name].append(at)
    for name, at_steps in arrives.items():
        if not at_steps:
            found.append(f"the placed part {name} arrives in no step")
        elif len(at_steps) > 1:
            found.append(f"the placed part {name} arrives in {len(at_steps)} steps, not one")
    for at, step in enumerate(guide.assembly):
        later = [("moves", n) for move in step.moves for n in move.instances]
        later += [("is laid aside", n) for n in step.aside]
        for what, name in later:
            if not arrives[name] or min(arrives[name]) >= at:
                found.append(f"{name} {what} in the step {step.id} before it has arrived")
        both = {n for move in step.moves for n in move.instances} & set(step.aside)
        found += [f"{n} both moves and is laid aside in the step {step.id}" for n in sorted(both)]
    return found


def _counts(guide: Guide) -> list[str]:
    """Rule 4."""
    found: list[str] = []
    placed = Counter(one.part for one in guide.instances)
    printed: Counter[str] = Counter()
    for one in guide.prints:
        printed[one.part] += one.count.value
    given: Counter[str] = Counter()
    for item in guide.shopping:
        for gives in item.gives:
            given[gives.part] += gives.count.value
    for part in guide.parts:
        want = part.count.value
        if placed[part.id] != want:
            found.append(
                f"the parts list says {want} of {part.id}, and {placed[part.id]} are placed"
            )
        if part.role == "printed" and printed[part.id] != want:
            found.append(f"{want} of {part.id} are used, and {printed[part.id]} are printed")
        if part.role != "printed" and printed[part.id]:
            found.append(f"{part.id} is bought, and the print list prints it")
        if part.role != "printed" and given[part.id] < want:
            found.append(
                f"{want} of {part.id} are used, and the shopping list gives {given[part.id]}"
            )
    return found


def solids_of(guide: Guide, files: Mapping[str, bytes]) -> tuple[dict[str, Solid], list[str]]:
    """Each part's solid, and why a printed part's file gives none."""
    held: dict[str, Solid] = {}
    found: list[str] = []
    budget = Budget()
    for part in guide.parts:
        if part.file is None:
            held[part.id] = Shapes(part.shape)
            continue
        try:
            read_glb(files[part.file])
            held[part.id] = glb_mesh(files[part.file], budget)
        except (GlbError, MeshError) as exc:
            found.append(f"the file {part.file} gives no solid: {exc}")
    return held, found


def _room(guide: Guide, placed: Mapping[str, Placed]) -> tuple[list[str], int]:
    """Rule 5, and how many pairs were near enough to measure."""
    found: list[str] = []
    fits = {frozenset(one.parts): one for one in guide.fits}
    needed: set[frozenset[str]] = set()
    near = 0
    for a, b in combinations(guide.instances, 2):
        shared = overlap(placed[a.id], placed[b.id])
        if shared <= 0:
            continue
        near += 1
        if shared <= OVERLAP_MM3:
            continue
        pair = frozenset((a.part, b.part))
        fit = fits.get(pair)
        if fit is None:
            found.append(
                f"{a.id} and {b.id} share {shared:.1f} mm^3, and the guide declares no fit of them"
            )
        else:
            needed.add(pair)
            if shared > fit.most.value:
                found.append(
                    f"{a.id} and {b.id} share {shared:.1f} mm^3, more than the "
                    f"{fit.most.value:g} mm^3 their fit allows"
                )
    for pair, fit in fits.items():
        if pair not in needed:
            found.append(f"the fit of {' and '.join(fit.parts)} is declared, and nothing needs it")
    return found, near


def _touching(guide: Guide, placed: Mapping[str, Placed]) -> list[str]:
    """Rule 6."""
    found: list[str] = []
    hangs = {one.id for one in guide.instances if one.hangs is not None}
    there: list[str] = []
    group = {one.id: one.id for one in guide.instances}

    def root(name: str) -> str:
        while group[name] != name:
            group[name] = group[group[name]]
            name = group[name]
        return name

    for step in guide.assembly:
        new = [name for move in step.arrivals for name in move.instances]
        there += new
        for name in new:
            if name in hangs:
                continue
            met = False
            for other in there:
                if other == name or (met and root(other) == root(name)):
                    continue
                if touches(placed[name], placed[other], TOUCH_MM):
                    met = True
                    group[root(name)] = root(other)
            # The one part on the table is what the next ones are built onto.
            if not met and len(set(there) - set(step.aside)) > 1:
                found.append(f"{name} floats: nothing there at the end of {step.id} touches it")
    bodies = Counter(root(one.id) for one in guide.instances if one.id not in hangs)
    if not found and len(bodies) > 1:
        main = bodies.most_common(1)[0][0]
        loose = sorted(
            one.id for one in guide.instances if one.id not in hangs and root(one.id) != main
        )
        found.append(f"the finished build is {len(bodies)} bodies, not one: apart are {loose[:6]}")
    return found


def eye_of(step: AssemblyStep) -> Vec:
    """Where a step's camera stands."""
    az, el = (math.radians(a.value) for a in (step.camera.azimuth, step.camera.elevation))
    far = step.camera.distance.value
    way = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))
    return plus(step.camera.target.value, way, far)


def _in_picture(step: AssemblyStep, eye: Vec, point: Vec) -> bool:
    """Whether ``point`` lies inside the narrowest picture the step is shown in."""
    ahead = minus(step.camera.target.value, eye)
    size = math.dist(step.camera.target.value, eye)
    ax, ay, az = (v / size for v in ahead)
    level = math.hypot(ax, ay)
    right = (ay / level, -ax / level, 0.0)
    up = (-ax * az / level, -ay * az / level, level)
    to = minus(point, eye)
    depth = to[0] * ax + to[1] * ay + to[2] * az
    if depth <= 1:
        return False
    half = math.tan(math.radians(VIEW_DEGREES / 2)) * depth
    across = abs(to[0] * right[0] + to[1] * right[1])
    high = abs(to[0] * up[0] + to[1] * up[1] + to[2] * up[2])
    return across <= half * VIEW_ASPECT and high <= half


def _aims(part: Placed) -> list[Vec]:
    """Points on the part's own surface: where lines along each axis enter and leave it."""
    found: list[Vec] = []
    low, high = part.bounds
    for axis, along in enumerate(AXES):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for i in range(AIM_LINES):
            for j in range(AIM_LINES):
                start = [0.0, 0.0, 0.0]
                start[u] = low[u] + (high[u] - low[u]) * (i + 0.47) / AIM_LINES
                start[v] = low[v] + (high[v] - low[v]) * (j + 0.52) / AIM_LINES
                origin = (start[0], start[1], start[2])
                for span in part.spans(origin, along):
                    found += [plus(origin, along, t) for t in span]
    return found


def _seen(name: str, eye: Vec, shown: Mapping[str, Placed]) -> bool:
    """Whether enough lines from the eye reach the part's surface before anything else."""
    reached = 0
    for aim in _aims(shown[name]):
        along = minus(aim, eye)
        if any(
            span[1] > 0 and span[0] < 1 - 1e-4
            for solid in shown.values()
            if solid.met(eye, along)
            for span in solid.spans(eye, along)
        ):
            continue
        reached += 1
        if reached >= SEEN_LINES:
            return True
    return False


def _visible(guide: Guide, placed: Mapping[str, Placed]) -> list[str]:
    """Rule 7."""
    found: list[str] = []
    part_of = {one.id: one.part for one in guide.instances}
    there: list[str] = []
    for step in guide.assembly:
        camera = step.camera
        if not -85 <= camera.elevation.value <= 85 or camera.distance.value <= 1:
            found.append(f"the camera of the step {step.id} looks straight down, up or from inside")
            continue
        eye = eye_of(step)
        there += [name for move in step.arrivals for name in move.instances]
        shown = {name: placed[name] for name in there if name not in step.aside}
        coming = dict(shown)
        kinds: dict[str, list[str]] = {}
        for move in (*step.moves, *step.arrivals):
            for name in move.instances:
                coming[name] = placed[name].moved(move.start.value)
        for move in step.arrivals:
            for name in move.instances:
                kinds.setdefault(part_of[name], []).append(name)
        for kind, names in kinds.items():
            inside = [n for n in names if _in_picture(step, eye, _middle(placed[n]))]
            if not inside:
                found.append(f"{kind} arrives outside the picture of the step {step.id}")
            elif not any(_seen(n, eye, shown) or _seen(n, eye, coming) for n in inside):
                found.append(f"{kind} arrives in the step {step.id} and is hidden in its picture")
    return found


def _middle(part: Placed) -> Vec:
    low, high = part.bounds
    return (low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2


def check(guide: Guide, files: Mapping[str, bytes]) -> Checked:
    """Hold ``guide`` to every rule; ``files`` is each named file's bytes, by the guide's name."""
    ran = [f"names: {len(guide.parts)} parts, {len(guide.assembly)} steps"]
    reasons = _names(guide)
    if reasons:
        return Checked(tuple(reasons[:MAX_REASONS]), tuple(ran))
    reasons += _files(guide, files) + _steps(guide) + _counts(guide)
    ran += [
        f"files: {len(guide.files)} held to their sha256",
        f"steps: {len(guide.instances)} placed parts, each arriving once",
        "counts: parts list, print list and shopping list agree",
    ]
    if reasons:
        return Checked(tuple(reasons[:MAX_REASONS]), tuple(ran))
    solids, reasons = solids_of(guide, files)
    if reasons:
        return Checked(tuple(reasons[:MAX_REASONS]), tuple(ran))
    placed = {one.id: Placed.of(solids[one.part], one) for one in guide.instances}
    room, near = _room(guide, placed)
    reasons = room + _touching(guide, placed) + _visible(guide, placed)
    ran += [
        f"room: no pair shares over {OVERLAP_MM3:g} mm^3 outside {len(guide.fits)} declared fits "
        f"({near} pairs share any)",
        f"nothing floats: every part is within {TOUCH_MM:g} mm of another",
        "seen: every kind of part is in its step's picture",
    ]
    return Checked(tuple(reasons[:MAX_REASONS]), tuple(ran))
