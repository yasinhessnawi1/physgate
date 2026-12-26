"""The rules a build guide must pass before a screen shows it. Code alone; no model judges.

In order, and each a sentence when it fails:

1. **Names.** Every id is used once, and every id and file named elsewhere is there; a file to
   print is named as one. This rule reads no file, so it is held before any is read
   (:func:`names`). Beside it, every file of the run that an entry says it comes from is there
   (:func:`run_files`, held by the reader, which knows the run).
   A thing to get has a picture: the layout itself refuses one without.
2. **Files.** Every file the guide names has the bytes it names, every named file is used, and a
   file to print is a mesh a slicer opens. A bought part's picture is as large as the space it is
   said to take, so what is seen is what was checked.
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
7. **Seen.** Each step's camera stands near enough for the build to be more than a speck. In it,
   every kind of part that arrives is in the picture, and at least one of each kind is not hidden
   behind something else, as it comes in or in its place (a washer is hidden for good once the
   screw head sits on it).
8. **Arrows.** An arrow has a meaning, and the app draws its direction from the front the guide
   states; one that needs a front is refused where there is none (:func:`names`). The part said to
   lie at the front does, a wheel is a disc that rolls that way, on the side said, and is seen
   from that side. No arrow is seen so nearly end on or edge on that its way cannot be read.
9. **Safety.** A guide carries exactly the warnings that follow from what its parts are, word for
   word and each in its place (:mod:`.warnings`). One guide was written before parts had a safety
   category. It is known by its bytes (:data:`FIRST_GUIDES`), is not held to this rule, and what
   was run says so; any other guide of the first version is refused.
10. **Stops.** A joint of a source of power says that it waits. A step of the assembly stops where a
   part it brings has no recorded place, where a check found two parts in one place or one that
   nothing holds, and where its own words send the reader to someone first (:mod:`.stops`). A small
   part that its own wires hold is no such question. While a step stops, no way on stands beside
   it, and no program and no test leads to power, by what it shows or by what it says. A guide
   that has no assembly stops in the same way. No page of the wiring ever tells to give power.
11. **Battery, fuse and lines.** Where the records do not show that the battery's plug and the
   robot's are the two halves of a pair, that a fuse can cut off what the battery gives, or that
   each line with its power has a check, an open point says so and no power is told of
   (:mod:`.plugs`). Every check with the meter and every step of the first power is worked out again
   from the guide's own parts and wiring, and has to be there word for word (:mod:`.power`).
12. **A person looks first.** Every guide with electrics stops, in the same fixed words in its open
   points, at each joint of a source, after the checks of the wiring, before its program and
   before its first power, until a person who knows electronics has looked. This does not depend on
   what the design calls its battery, and the writer is not asked (:mod:`.looked`).
13. **Whose words.** No field of a guide holds a sentence of the design or of a shop: what is in
   quotes is a name, and a line of the shopping list or of what to make says where its record is.
14. **Side of a shaft.** A small part that sits on a shaft against a larger one is told of with the
   side of it that the shapes show, and goes on after it on the outer side and before it on the
   inner one; where the shapes do not show it, the step stops and asks. The picture brings the two
   in that order and apart, and nothing hides the small one (:mod:`.shafts`).
15. **Tips.** A step has the tip that the program's own list gives it, word for word, or none; a
   step that stops never has one (:mod:`.tips`).

A guide says by which wording it was written, and is held whole to the sentences of that one, so an
older guide still opens. A guide of the older wording is not held to rule 14, and what was run says
so. Only a guide of the wording with tips may have any, and it has to have all of them.

A guide shows no assembly when its run did not finish or its build has a dangerous voltage. It
then has no placed parts, and its parts list, shopping, wiring and texts are held to the rest.

What passes these can still be wrong: a part turned the wrong way round may fit. The rules find
the mistakes that arithmetic can find.
"""

from __future__ import annotations

import hashlib
import math
import re
import struct
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations, pairwise

from pydantic import BaseModel

from physgate.build.guide.aside import notes as wanted_notes
from physgate.build.guide.aside import troubles as wanted_troubles
from physgate.build.guide.cutting import without_cells_out, without_nothing_joined
from physgate.build.guide.hazards import FRESH_AIR, READ_THE_GLUE
from physgate.build.guide.looked import is_after_yes, lacks_look, needs_look
from physgate.build.guide.plugs import (
    APART,
    FUSE_TITLE,
    HALVES,
    HOLD,
    HOLDER_TITLE,
    LEADS,
    LINES_TITLE,
    NO_CELL_HOLDER_TITLE,
    NO_FUSE_TITLE,
    NO_SOURCE_TITLE,
    NOT_YET_BOUGHT,
    OPEN_PLUG,
    PLUG_TITLE,
    lacks_cell_holder,
    lacks_fuse,
    lacks_source,
    of_the_plug,
    plug_waits,
    unmeasured,
    weak_fuses,
)
from physgate.build.guide.power import checks as wanted_checks
from physgate.build.guide.power import has_to_wait, wiring_words
from physgate.build.guide.power import program as wanted_program
from physgate.build.guide.power import tests as wanted_tests
from physgate.build.guide.said import IN_THE_FILE, MADE, MADE_UNSAID, NO_RECORD, RECORDED, USED
from physgate.build.guide.schema import (
    FIRST_SCHEMA,
    OLD_WORDING,
    AdjustedAfter,
    Arrow,
    Camera,
    DoStep,
    FittedAfter,
    FromRun,
    Guide,
    Part,
    PointArrow,
    ShownBuild,
    ShownPart,
    WheelArrow,
)
from physgate.build.guide.shafts import SHOWN_SHARE
from physgate.build.guide.shafts import faults as shaft_faults
from physgate.build.guide.solids import (
    AXES,
    Budget,
    MeshError,
    Placed,
    Shapes,
    Solid,
    Vec,
    bounds_of,
    glb_mesh,
    minus,
    overlap,
    plus,
    touches,
)
from physgate.build.guide.source import PERSON_LIST
from physgate.build.guide.stops import (
    AS_FAR_AS_SAID,
    ASK,
    BATTERY_IN,
    FOUND_SAYS,
    HOW_TIGHT,
    MOTORS_UNCHECKED,
    SAID_WITH,
    bare_fuses,
    batteries_in,
    is_question,
    is_strap,
    is_washer,
    motors_unchecked,
    must_stop,
    on_wires,
    questions,
    tells_of_power,
)
from physgate.build.guide.tips import faults as tip_faults
from physgate.build.guide.warnings import (
    JOINS_NOW,
    SOLDER_FIRST,
    dangerous,
    faults,
    gives_power,
    has_joints,
)
from physgate.build.guide.words import bare_marks, is_joint, is_label
from physgate.build.models3d.glb import GlbError, read_glb

#: The guides written in the first version of the layout, before it had safety rules, by their
#: bytes. The list never grows: it holds one guide, as corrected on 23.12.2026.
FIRST_GUIDES = frozenset({"8494699dec16da5f41d0bba1999a137dfd0172f84be1127647fd88326a597f2d"})
#: The most two parts may share without a declared fit, in cubic millimetres.
OVERLAP_MM3 = 1.0
#: How close two parts must come to be said to touch, in millimetres: a screw's play in its hole.
TOUCH_MM = 0.6
#: The camera's opening, top to bottom, in degrees; the app's own view uses the same.
VIEW_DEGREES = 32.0
#: The narrowest picture a step is judged in: as wide as it is tall.
VIEW_ASPECT = 1.0
#: The least of the picture's height the build so far is across: a camera further away shows a
#: speck, whatever stands in the middle of it.
LEAST_SHARE = 0.15
#: How far a picture's end may be from the end of the space its part takes, in millimetres.
DRAWN_MM = 1.0
#: Each way a build may go: the axis, and which way along it.
WAYS: Mapping[str, tuple[int, int]] = {"+x": (0, 1), "-x": (0, -1), "+y": (1, 1), "-y": (1, -1)}
#: How far ahead of the build's middle the part at its front lies, as a share of the way there.
AT_FRONT = 0.25
#: How much less than its furthest a wheel may reach in some direction, as a share: a circle a
#: printer's file draws with ten corners or more passes, and an octagon (0.076) does not.
ROUND = 0.05
#: How wide a wheel may be, as a share of its height.
FLAT = 0.75
#: The lines through a wheel's axle that find how far it reaches, a half turn of them, and the
#: places along the axle where each is asked. A groove or a hub is met at some, the rim at others.
ROUND_LINES = 36
ROUND_PLACES = 12
#: The least share the camera sees of a straight arrow's length, or of the face of the upright
#: circle a wheel's or a tilting arrow goes round: half, which is 30 degrees off that line or that
#: plane. Less than that is mostly the arrow's head, and no figure near the arithmetic's own error
#: can pass for a side.
SEEN_SHARE = 0.5
#: The same for an arrow that goes round over the build, whose circle lies level: a quarter, near
#: 15 degrees over the ground. A flatter circle's near and far halves, which go opposite ways,
#: fall on each other.
SEEN_ROUND = 0.25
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


def run_files(held: object) -> set[str]:
    """Every file of the run that something in ``held`` says it comes from."""
    if isinstance(held, FromRun | AdjustedAfter | FittedAfter):
        return {held.file}
    if isinstance(held, BaseModel):
        return set().union(*(run_files(getattr(held, name)) for name in type(held).model_fields))
    if isinstance(held, tuple):
        return set().union(*(run_files(one) for one in held))
    return set()


def assembles(guide: Guide) -> bool:
    """Whether the guide has an assembly to show.

    Its run finished, nothing in it can kill, and the guide does not say that nobody could write
    its steps.
    """
    if any(one.section == "assembly" for one in guide.missing):
        return False
    return (guide.run is None or guide.run.state != "unfinished") and not dangerous(guide)


def _whole(guide: Guide) -> list[str]:
    """That the guide has an assembly exactly where there is one to show."""
    held = {
        "a part": guide.parts,
        "a part in its place": guide.instances,
        "an assembly step": guide.assembly,
    }
    if not assembles(guide):
        why = "it says that its steps were not written"
        if guide.run is not None and guide.run.state == "unfinished":
            why = "its run did not finish"
        if dangerous(guide):
            why = "its build has a danger to life"
        del held["a part"]
        return [f"the guide has {what}, and {why}" for what, there in held.items() if there]
    if guide.unplaced and guide.schema_ != FIRST_SCHEMA:
        # Every part may be one the run gave no position.
        del held["a part in its place"]
    found = [f"the guide has not {what}" for what, there in held.items() if not there]
    if guide.schema_ == FIRST_SCHEMA:
        found += [
            f"no part arrives in the step {one.id}" for one in guide.assembly if not one.arrivals
        ]
    return found


def names(guide: Guide) -> list[str]:
    """Rule 1, and that a file is named as the kind of file it is used as."""
    found = _whole(guide)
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
        ("made part's line", [one.part for one in guide.making]),
        ("part with no position", [one.part for one in guide.unplaced]),
        ("part without wiring", list(guide.unwired)),
        ("section that is missing", [one.section for one in guide.missing]),
        ("power net", [one.name for one in guide.power_nets]),
        ("maker's file", [one.maker.file for one in guide.parts if one.maker is not None]),
    ]
    lists = [*guide.program, *guide.tests]
    lists += [one for one in (guide.wiring_first, guide.wiring_checks) if one is not None]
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
                found.append(f"the {part.role} part {part.id} is not a 3D model (.glb)")
    for instance in guide.instances:
        known(instance.part, parts, "part", f"the placed part {instance.id}")
        kind = parts.get(instance.part)
        if kind is not None and kind.file is None and not kind.shape:
            found.append(f"{instance.id} is placed, and the guide records no size of {kind.id}")
        if isinstance(instance.source, FittedAfter):
            for name in instance.source.to:
                known(name, instances - {instance.id}, "placed part", f"the fit of {instance.id}")
    for name in guide.unwired:
        known(name, parts, "part", "the list of parts the wiring leaves out")
    for left in guide.unplaced:
        known(left.part, parts, "part", "the list of parts with no position")
        if left.step is not None:
            known(left.step, steps, "step", f"the part with no position {left.part}")
    for found_one in guide.found_after:
        if found_one.step is not None:
            known(found_one.step, steps, "step", "what a check found after the run")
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
        for name in step.blocked:
            here = {one for move in step.arrivals for one in move.instances}
            known(name, here, "part that arrives in it", where)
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
        if not printed.file.endswith(".stl"):
            found.append(f"the print list prints {printed.file}, which is no file to print (.stl)")
    for made in guide.making:
        known(made.part, parts, "part", "the making list")
        known(made.file, listed, "file", "the making list")
        if not made.file.endswith((".step", ".dxf")):
            found.append(f"the making list cuts {made.file}, which is no drawing (.step, .dxf)")
    for one in lists:
        for do in one.steps:
            if do.file is not None:
                known(do.file, listed, "file", f"the step {do.id}")
            for shown in do.shows:
                if isinstance(shown, ShownPart):
                    known(shown.part, parts, "part", f"the step {do.id}")
    if guide.front is not None:
        known(guide.front.at, instances, "placed part", "the front")
    for name, build in _shown_builds(guide):
        if not instances:
            found.append(f"the step {name} shows the finished build, and no part is in its place")
        for arrow in build.arrows:
            if isinstance(arrow, PointArrow):
                known(arrow.at, instances, "placed part", f"the step {name}")
                continue
            if isinstance(arrow, WheelArrow):
                known(arrow.wheel, instances, "placed part", f"the step {name}")
            if guide.front is None:
                found.append(f"the step {name} has the arrow {arrow.kind}, and the build no front")
    return found


def _prints(data: bytes) -> bool:
    """Whether ``data`` is an STL file with at least one triangle, in either of its two forms."""
    if len(data) >= 84:
        count = int(struct.unpack_from("<I", data, 80)[0])
        if count > 0 and len(data) == 84 + 50 * count:
            return True
    return data.lstrip().startswith(b"solid") and b"facet normal" in data and b"endsolid" in data


def _draws(name: str, data: bytes) -> bool:
    """Whether ``data`` is a file a workshop opens: a STEP file, or a DXF drawing in text."""
    start = data[:512].lstrip()
    if name.endswith(".step"):
        return start.startswith(b"ISO-10303-21;")
    return start.startswith((b"0", b"999")) and b"SECTION" in data and b"EOF" in data[-64:]


Ends = dict[tuple[int, int], float]


def _drawn_ends(part: Part) -> Ends:
    """Where the picture of ``part`` ends, by axis and side, along each it is given a size for.

    It is the layout of the app's drawings (``ui/src/guide3d/drawn.ts``), and a test of the app
    holds every drawing to the same ends.
    """
    if part.drawn is None or not part.drawn.sizes:
        return {}
    s = {name: size.value for name, size in part.drawn.sizes.items()}

    def across(axis: int, size: float) -> Ends:
        return {(axis, 0): -size / 2, (axis, 1): size / 2}

    match part.drawn.name:
        case "capacitor":
            return {**across(0, 2 * s["radius"]), **across(1, 2 * s["radius"]), (2, 1): s["length"]}
        case "foam_pad":
            deep = -max(s["tall_inside"], s["tall_outside"])
            return {**across(0, s["width"]), **across(1, s["depth"]), (2, 0): deep, (2, 1): 0.0}
        case "foam_tape" | "plain_block":
            return {
                **across(0, s["width"]),
                **across(1, s["length"]),
                (2, 0): 0.0,
                (2, 1): s["height"],
            }
        case "plain_cylinder":
            wide = 2 * s["radius"]
            return {**across(0, wide), **across(1, wide), (2, 0): 0.0, (2, 1): s["height"]}
        case "cartridge_fuse" | "pigtail_fuse":
            wide = 2 * s["radius"]
            return {**across(0, wide), **across(1, s["length"]), **across(2, wide)}
        case "fuse_clip":
            low = {(2, 0): 0.0, (2, 1): s["height"]}
            return {**across(0, s["width"]), **across(1, s["length"]), **low}
        case "hex_standoff":
            return {**across(1, s["across_flats"]), (2, 0): 0.0, (2, 1): s["length"]}
        case "miter_gear_20":
            wide = 2 * s["outer_radius"]
            return {**across(0, wide), **across(1, wide), (2, 0): 0.0, (2, 1): s["length"]}
        case "round_cell":
            wide = 2 * s["radius"]
            return {**across(0, wide), **across(1, wide), (2, 0): 0.0, (2, 1): s["length"]}
        case "shaft_with_flat":
            return {
                **across(0, 2 * s["radius"]),
                (1, 0): -s["radius"],
                (1, 1): min(s["across_flat"] - s["radius"], s["radius"]),
                (2, 0): 0.0,
                (2, 1): s["length"],
            }
        case "fuse_holder":
            return {**across(0, 2 * s["radius"]), **across(1, s["length"])}
        case "header_socket":
            return {**across(1, s["length"]), (2, 1): s["height"]}
        case "lipo_2s_xt60":
            return {
                **across(0, s["width"]),
                **across(1, s["length"]),
                (2, 0): -s["height"] / 2,
                (2, 1): s["height"] / 2 + 20,  # its plug, folded back over it
            }
        case "lock_nut" | "nut":
            return {**across(1, s["across_flats"]), **across(2, s["height"])}
        case "o_ring":
            wide = 2 * (s["ring_radius"] + s["section_radius"])
            return {**across(0, wide), **across(1, wide), **across(2, 2 * s["section_radius"])}
        case "pin_strip":
            return across(1, s["length"])
        case "screw_button" | "screw_set" | "screw_socket" | "screw_socket_m2":
            return {(2, 0): -s["length"]}
        case "strap":
            return {
                **across(0, s["span"]),
                **across(1, s["width"]),
                (2, 0): s["thick"] - s["drop"],
                (2, 1): s["thick"],
            }
        case "push_on_ring" | "shaft_collar" | "washer":
            return {**across(0, s["outer"]), **across(1, s["outer"]), **across(2, s["height"])}
        case _:
            return {}


def _pictures(guide: Guide) -> list[str]:
    """That each drawn picture is as large as the space its part is said to take."""
    found: list[str] = []
    for part in guide.parts:
        ends = _drawn_ends(part)
        if not ends or part.drawn is None:
            continue
        solid = Shapes(part.shape)
        for (axis, side), at in ends.items():
            there = solid.bounds[side][axis]
            if abs(there - at) > DRAWN_MM:
                found.append(
                    f"the picture of {part.id} ends at {'xyz'[axis]} = {at:g} mm, and the space "
                    f"the part takes ends at {there:g} mm"
                )
        s = {name: size.value for name, size in part.drawn.sizes.items()}
        hole = {
            "washer": s.get("inner", 0) / 2,
            "o_ring": s.get("ring_radius", 0) - s.get("section_radius", 0),
        }.get(part.drawn.name, s["bore"] / 2 if "bore" in s else None)
        if hole is not None and (
            hole <= 0
            or solid.spans((max(hole - DRAWN_MM, 0.0), 0.0, 0.0), AXES[2])
            or not solid.spans((hole + DRAWN_MM, 0.0, 0.0), AXES[2])
        ):
            found.append(f"the picture of {part.id} has a hole that the space it takes does not")
        if part.drawn.name == "foam_pad":
            half = s["width"] / 2 - 0.1
            for x, tall in ((-half, s["tall_inside"]), (half, s["tall_outside"])):
                spans = solid.spans((x, 0.0, 0.0), AXES[2])
                if not spans or abs(spans[0][0] + tall) > DRAWN_MM:
                    found.append(f"the picture of {part.id} is slanted, and its space is not so")
                    break
    return found


def _files(guide: Guide, files: Mapping[str, bytes]) -> list[str]:
    """Rule 2."""
    found = _pictures(guide)
    for name in sorted({one.file for one in guide.prints}):
        if name in files and not _prints(files[name]):
            found.append(f"the file {name} is not a mesh a slicer opens")
    for name in sorted({one.file for one in guide.making}):
        if name in files and not _draws(name, files[name]):
            found.append(f"the file {name} is not a drawing a workshop opens")
    used = {one.file for one in guide.parts if one.file is not None}
    used |= {one.file for one in guide.prints} | {one.file for one in guide.making}
    lists = [*guide.program, *guide.tests]
    lists += [one for one in (guide.wiring_first, guide.wiring_checks) if one is not None]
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
    batteries = frozenset() if guide.schema_ == FIRST_SCHEMA else batteries_in(guide)
    with_battery = _comes_later(guide)
    for name, at_steps in arrives.items():
        if name in batteries:
            if at_steps:
                found.append(
                    f"the battery {name} arrives in a step of the assembly, and it goes in after "
                    "the wiring"
                )
        elif not at_steps and name not in with_battery:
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


def _items(guide: Guide) -> list[str]:
    """That only the list before the first joint has lines of its own: no other rule reads them."""
    lists = [*guide.program, *guide.tests]
    lists += [] if guide.wiring_checks is None else [guide.wiring_checks]
    return [
        f"the step {step.id} has a list of its own, and only the first list of the wiring may"
        for one in lists
        for step in one.steps
        if step.items
    ]


def _comes_later(guide: Guide) -> frozenset[str]:
    """What arrives in no step because it goes in with the battery: it, its strap, its screws.

    That these lie at the battery is asked where the solids are read.
    """
    if guide.schema_ == FIRST_SCHEMA or not (batteries := batteries_in(guide)):
        return frozenset()
    with_it = {one.id for one in guide.parts if one.role == "fastener" or is_strap(one)}
    there = {name for step in guide.assembly for move in step.arrivals for name in move.instances}
    return batteries | {
        one.id for one in guide.instances if one.part in with_it and one.id not in there
    }


def _battery_goes_in(guide: Guide) -> list[str]:
    """That a battery with a place is put in before the power, by a list that says so."""
    batteries = {one.part for one in guide.instances if one.id in batteries_in(guide)}
    tests = [one for one in guide.tests if one.id != PERSON_LIST]
    lists = [one.id for one in tests]
    if BATTERY_IN in lists[1:]:
        return ["the battery is put in after something that needs it"]
    if not batteries or not lists:
        return []
    if lists[0] != BATTERY_IN:
        return [f"{', '.join(sorted(batteries))} has a place, and nothing says when it goes in"]
    if len(lists) == 1:
        return ["the battery is put in, and nothing says how it is connected"]
    shown = {
        one.part for step in tests[0].steps for one in step.shows if isinstance(one, ShownPart)
    }
    return [f"nothing puts {one} in" for one in sorted(batteries - shown)]


#: How a question in an open point sends its reader to a person.
_SOMEONE = "Ask someone who "


def _asked_and_measured(guide: Guide) -> list[str]:
    """Rule 11: what plug, fuse and lines leave open is asked, and every check is there.

    The checks are worked out again from the guide's own parts and wiring, so one that was taken
    out, softened or put behind the line that stops is missed, whoever wrote the guide.
    """
    if dangerous(guide):
        return []
    found: list[str] = []
    titles = {one.title: one.text for one in guide.open_points}
    asks = titles.get(PLUG_TITLE, "")
    if plug_waits(guide) and not all(one in asks for one in (HOLD, APART, LEADS, _SOMEONE)):
        found.append("no open point asks which plug the robot gets for its battery")
    wanted = (
        (FUSE_TITLE, weak_fuses(guide.parts), "says that a person must check the fuse"),
        (NO_FUSE_TITLE, lacks_fuse(guide), "says that nothing cuts the battery off"),
        (NO_CELL_HOLDER_TITLE, lacks_cell_holder(guide), "asks for the holder of the cells"),
        (NO_SOURCE_TITLE, lacks_source(guide), "says that nobody knows what gives the power"),
        (LINES_TITLE, unmeasured(guide), "names the lines that no check covers"),
    )
    found += [
        f"no open point {says}"
        for title, there, says in wanted
        if there and _SOMEONE not in titles.get(title, "")
    ]
    if bare_fuses(guide.parts) and not any(one.startswith(HOLDER_TITLE) for one in titles):
        found.append("no open point says that a loose fuse needs a holder")
    open_plugs = {one.id for one in guide.parts if one.name == OPEN_PLUG}
    asked = "\n".join(line for one in guide.assembly for line in one.text if is_question(line))
    found += [
        f"no step asks what takes the place of the {lack[1]}"
        for one in titles
        if guide.assembly
        and (lack := _NOBODY_HAS.fullmatch(one)) is not None
        and re.search(rf"in place of the (?:\d+ )?{re.escape(lack[1])}s?\b", asked) is None
    ]
    found += _marks(guide) + [
        f"the shopping line {one.id} does not say to wait with the plug"
        for one in guide.shopping
        if any(given.part in open_plugs for given in one.gives)
        and not (one.note or "").startswith(NOT_YET_BOUGHT)
    ]
    steps = () if guide.wiring_checks is None else guide.wiring_checks.steps
    checks = wanted_checks(guide)
    return found + _lacking("checks of the wiring", steps, () if checks is None else checks.steps)


def _first_power(guide: Guide) -> list[str]:
    """That a guide has each step of the first power, in its turn, whatever gives it its power."""
    if guide.schema_ == FIRST_SCHEMA or not guide.wiring:
        return []
    if guide.assembly and not guide.tests and needs_look(guide) and not dangerous(guide):
        return ["the guide has a wiring, and no page of its tests stops for a person who looks"]
    if not guide.assembly and not guide.tests:
        # A guide that ends before its steps leads nobody to power, and each joint of it says so.
        return []
    # The stop for the person who looks first is held by a rule of its own.
    first = (BATTERY_IN, PERSON_LIST)
    done = [step for one in guide.tests if one.id not in first for step in one.steps]
    wanted = wanted_tests(guide)
    return _lacking("tests", done, () if wanted is None else wanted.steps)


def _beside(guide: Guide) -> list[str]:
    """That what is said beside the steps is there word for word: of a fire, and of the power."""
    if guide.schema_ == FIRST_SCHEMA or not (guide.assembly or guide.tests):
        return []
    notes = {(one.title, one.text) for one in guide.notes}
    faults_ = {(one.see, one.reason, one.fix) for one in guide.troubles}
    found = [
        f"no note says this, word for word: {one.title}"
        for one in wanted_notes(guide)
        if (one.title, one.text) not in notes
    ]
    found += [
        f"what may go wrong lacks this, word for word: {one.see}"
        for one in wanted_troubles(guide)
        if (one.see, one.reason, one.fix) not in faults_
    ]
    if not guide.program:
        return found
    there = [step for one in guide.program for step in one.steps]
    file = next((one.file for one in there if one.file is not None), None)
    # The design's own settings decide how a program is sent, and no guide holds them: one of the
    # two ways has to be there whole.
    ways = [
        [
            line
            for one in wanted_program(guide, file, own_way=own)
            for line in _lacking("program", there, one.steps, past=True)
        ]
        for own in (False, True)
    ]
    return found + min(ways, key=len)


#: The title of what to say where the design counts on a part that no list of it has.
_NOBODY_HAS = re.compile(r"No (.{1,60}) to buy or to make")


def _lacking(
    where: str, there: Sequence[DoStep], wanted: Sequence[DoStep], *, past: bool = False
) -> list[str]:
    """Which of ``wanted`` are not in ``there``, word for word and in their order.

    ``past`` where a reader comes past a stop, once a person has said yes.
    """

    def said(one: DoStep) -> tuple[object, ...]:
        return one.title, one.text, one.items, one.right_when, one.warning, one.stops

    # What comes after a step that stops is read by nobody, but for the stops right behind it.
    read = [said(one) for one in there]
    ends = next((at for at, one in enumerate(there) if one.stops), len(there))
    while ends < len(there) and there[ends].stops:
        ends += 1
    read = read if past else read[:ends]
    found: list[str] = []
    at = -1
    for want in wanted:
        if said(want) not in read[at + 1 :]:
            found.append(f"the {where} lack this one, word for word: {want.title}")
            continue
        at = read.index(said(want), at + 1)
    return found


def _marks(guide: Guide) -> list[str]:
    """That the contacts of an XT60 plug are told by the marks on it, plus and minus as they are."""
    back = {one.returns for one in guide.power_nets}
    halves = {one.id for one in guide.parts if one.drawn is not None and one.drawn.name in HALVES}
    found: list[str] = []
    for one in guide.wiring:
        ours = one.left_part in halves or (of_the_plug(guide, one) and one.left_part is not None)
        for wire in one.wires if ours else ():
            if one.left_part in halves and not wire.start.startswith("contact "):
                found.append(f"the wiring step {one.id} calls a contact {wire.start[:40]}, no mark")
            plus = wire.start in ("contact marked +", "plus contact")
            minus = wire.start in ("contact marked \u2212", "minus contact")
            if (plus and wire.end in back) or (minus and back and wire.end not in back):
                found.append(f"the wiring step {one.id} has plus and minus the wrong way round")
    return found


def _gives(guide: Guide, step: DoStep) -> bool:
    """Whether a thing to do shows what power comes from: the computer's cable, or a source."""
    live = {one.id for one in guide.parts if gives_power(one)}
    return any(
        shown.part in live if isinstance(shown, ShownPart) else shown.supply == "micro_usb_cable"
        for shown in step.shows
        if not isinstance(shown, ShownBuild)
    )


def _asks(line: str) -> bool:
    """Whether a line sends its reader to someone who knows the design."""
    return ASK.casefold() in line.casefold()


def _late_questions(guide: Guide) -> list[str]:
    """The things to do that ask after their first line of work, outside the assembly."""
    lists = [one for one in (guide.wiring_first, guide.wiring_checks) if one is not None]
    return [
        f"the step {one.id} asks its question after work that must wait for it"
        for held in (*lists, *guide.program, *guide.tests)
        for one in held.steps
        if _asks(one.text) and not one.stops and not one.text.startswith(ASK)
    ]


#: A line that turns a screw until it touches and says no more, and a tool that is a glue.
_NO_END = re.compile(r"\buntil its .*\btouch(?:es)? what is (?:between them|under it)\.$")
_GLUE = re.compile(r"\b(?:adhesive|cement|epoxy|glue)\b", re.IGNORECASE)


def _stops(guide: Guide) -> list[str]:
    """That what must wait says so, and that nothing gives power while a question stands."""
    if guide.schema_ == FIRST_SCHEMA:
        return []
    found: list[str] = []
    for one in guide.wiring:
        if (why := has_to_wait(guide, one)) is None:
            continue
        if not one.stops:
            found.append(f"the wiring step {one.id} {why}, and does not say that it waits")
        if not dangerous(guide) and one.text != wiring_words(guide, one):
            found.append(f"the wiring step {one.id} {why}, and does not say so word for word")
    if has_joints(guide) and not (guide.wiring_warning or "").startswith(SOLDER_FIRST):
        found.append("the wiring does not say before its first joint when nobody may solder")
    for step in guide.assembly:
        reasons = must_stop(guide, step)
        if reasons and not step.stops:
            found.append(f"the step {step.id} does not stop, and {reasons[0]}")
        if step.stops and not step.text[0].startswith("Stop here. "):
            found.append(f"the step {step.id} stops, and its first line does not say so")
        if step.stops and not any(map(is_question, step.text)):
            found.append(f"the step {step.id} stops, and does not say what to ask")
        if any(_asks(late) and not _asks(one) for one, late in pairwise(step.text)) or any(
            map(_asks, step.remarks)
        ):
            found.append(f"the step {step.id} asks its question after work that must wait for it")
        said = "\n".join(step.text)
        joins = JOINS_NOW.search(said)
        if joins is not None and SOLDER_FIRST not in said[: joins.start()]:
            found.append(f"the step {step.id} joins wires, and says too late when nobody solders")
        if any(map(_NO_END.search, step.text)) or (
            HOW_TIGHT in said and not any(one.endswith(AS_FAR_AS_SAID) for one in step.text)
        ):
            found.append(f"the step {step.id} tightens a screw, and does not say how far")
        if any(map(_GLUE.search, step.tools)) and not {READ_THE_GLUE, FRESH_AIR} <= {*step.text}:
            found.append(
                f"the step {step.id} has a glue, and does not say to read of it and to air"
            )
        if step.stops and step.link is not None:
            found.append(f"the step {step.id} stops, and has a way on beside it")
    if guide.assembly:
        parts, hung = {one.id: one for one in guide.parts}, on_wires(guide)
        found += [
            f"{one.part} has no recorded place, and no step says so"
            for one in guide.unplaced
            if one.step is None and one.part not in hung and not is_washer(parts[one.part])
        ]
    asked = questions(guide)
    found += lacks_look(guide)
    if asked:
        for held in (*guide.program, *guide.tests):
            if not held.steps[-1].stops or any(
                _gives(guide, one) for one in held.steps if not one.stops
            ):
                found.append(f"the list {held.id} leads to power, and {asked[0]}")
            # The one who reads this page alone has to learn of each question there.
            told = " ".join(one.text for one in held.steps if one.stops)
            found += [
                f"the list {held.id} does not say why it stops: {one}"
                for one in asked
                if one not in told
            ]
    tests = [one for one in guide.tests if one.id != PERSON_LIST]
    waits = bool(asked) or any(one.stops for held in tests for one in held.steps)
    if not waits:
        found += _battery_goes_in(guide)
    if (
        guide.tests
        and guide.assembly
        and motors_unchecked(guide)
        and not any(MOTORS_UNCHECKED in (one.intro or "") for one in guide.tests)
    ):
        found.append("the guide has motors, and does not say that nobody checked their way")
    found += [
        f"what was found, {one.title}, does not say to stop or to ask"
        for one in guide.found_after
        if not all(said in one.text for said in FOUND_SAYS.get(one.what, ()))
    ]
    found += [
        f"the {where} leaves out what goes with it: {also}"
        for where, line in _told(guide)
        for said, also in SAID_WITH
        if said in line and also not in line
    ]
    found += _late_questions(guide) + _asked_and_measured(guide)
    return found + _told_of_power(guide, waits=bool(asked))


#: What stands in quotes, as the guide writes them, and the one name of a table that no list holds.
_QUOTED = re.compile(r"\u201c([^\u201d]*)\u201d?")
_JOINT = re.compile(r"for the joint \u201c([^\u201d]*)\u201d")
#: The fields that hold no words for a reader, but what a thing is known by to the program.
_NO_WORDS = frozenset(
    {"file", "id", "instances", "kind", "part", "rule_warnings", "sha256", "step_sha256", "url"}
)
#: What a line of the shopping list that is read from the run says of its source, and what a line
#: of the things to make does. The program has no other sentence there, so any other is not its own.
_OF_A_RECORD = re.compile(
    "|".join(
        re.escape(one).replace(re.escape("{where}"), IN_THE_FILE)
        for one in (USED, f"{RECORDED}.", NO_RECORD)
    )
    + "|"
    + re.escape(RECORDED).replace(re.escape("{where}"), IN_THE_FILE)
    + r"\. It is for: [A-Za-z0-9_ ,\u201c\u201d-]{1,600}\."
)
_OF_A_PIECE = re.compile(
    f"{re.escape(MADE).replace(re.escape('{where}'), IN_THE_FILE)}|{re.escape(MADE_UNSAID)}"
)


def _told(held: object, where: str = "guide") -> Iterator[tuple[str, str]]:
    """Every text of a guide that somebody may read, and where it stands, whatever field has it.

    The rules' own warnings are held to their table word for word, and are left out.
    """
    if isinstance(held, str):
        yield where, held
    elif isinstance(held, tuple):
        for one in held:
            yield from _told(one, where)
    elif isinstance(held, BaseModel):
        name = getattr(held, "id", None) or getattr(held, "part", None)
        here = f"{where} {name}" if isinstance(name, str) else where
        for field in type(held).model_fields:
            if field not in _NO_WORDS:
                yield from _told(getattr(held, field), f"{here}, {field}")


def _quotes(guide: Guide) -> list[str]:
    """That no field of the guide holds words of the design or of a shop, but names.

    The rules that read a line for power take what is in quotes for a name, and ask nothing of it.
    A name is nouns and codes, or one that the guide has elsewhere as a whole: of a part, a pin, a
    line. A word alone is a code.
    """
    if guide.schema_ == FIRST_SCHEMA:
        return []
    known = [one.name for one in guide.parts] + [one.name for one in guide.rails]
    known += [one.strip("\u201c\u201d") for one in guide.unmeasured]
    known += [one.said for one in guide.called if one.said is not None]
    for step in guide.wiring:
        known += (
            step.left,
            step.right,
            *(end for one in step.wires for end in (one.start, one.end)),
        )
    for net in guide.power_nets:
        known += (net.name, net.returns, net.at or "", net.returns_at or "")
    for part in guide.parts:
        if part.safety is not None and part.safety.polarity is not None:
            known += (part.safety.polarity.plus, part.safety.polarity.minus)
    names_of = {one.casefold() for one in known}
    parts = [one.name for one in guide.parts]
    found: list[str] = []
    for where, line in _told(guide):
        joints = {one for one in _JOINT.findall(line) if is_joint(one, parts)}
        found += [
            f"the {where} has words of the design in quotes, and they are no name: {said[:80]}"
            for said in _QUOTED.findall(line)
            if " " in said.strip()
            and said.casefold() not in names_of
            and said not in joints
            and not is_label(said)
        ]
    found += [
        f"the shopping line {one.id} says why in words that are not this guide's: {one.why[:80]}"
        for one in guide.shopping
        if isinstance(one.source, FromRun) and _OF_A_RECORD.fullmatch(one.why) is None
    ]
    found += [
        f"the open point {one.title[:60]!r} has a mark of the design that is not in quotes: {mark}"
        for one in guide.open_points
        for mark in (*bare_marks(one.title), *bare_marks(one.text))
    ]
    return found + [
        f"the making line {one.part} has words that are not this guide's: {one.text[:80]}"
        for one in guide.making
        if isinstance(one.source, FromRun) and _OF_A_PIECE.fullmatch(one.text) is None
    ]


def _cells_out(guide: Guide) -> list[str]:
    """That every step of the assembly begins with the cells out of the robot."""
    if guide.schema_ == FIRST_SCHEMA:
        return []
    return [
        *(f"the step {one} does not begin with the cells out" for one in without_cells_out(guide)),
        *(
            f"the step {one} does not say to connect nothing to what it brings of the power"
            for one in without_nothing_joined(guide)
        ),
    ]


def _told_of_power(guide: Guide, *, waits: bool) -> list[str]:
    """What a step's own words tell of power where none may be given.

    Pictures say what a step is about, and its words say what is done: a line that connects the
    battery passes no rule by showing nothing.
    """
    tests = [one for one in guide.tests if one.id != PERSON_LIST]
    waits = waits or any(one.stops for held in tests for one in held.steps)
    lists = [one for one in (guide.wiring_first, guide.wiring_checks) if one is not None]
    # Only these may ever tell of it, and only while nothing waits.
    free = () if waits else (*guide.program, *guide.tests)
    lists += [
        one for one in (*guide.program, *guide.tests)
        if waits or any(step.stops for step in one.steps)
        or (needs_look(guide) and not is_after_yes(guide, one))
    ]  # fmt: skip
    may = {one.id for one in free} - {one.id for one in lists}
    held = guide.model_copy(
        update={
            "assembly": guide.assembly if waits or needs_look(guide) else (),
            "troubles": guide.troubles if waits else (),
            "program": tuple(one for one in guide.program if one.id not in may),
            "tests": tuple(one for one in guide.tests if one.id not in may),
        }
    )
    return [
        f"the {where} tells its reader to give power, and that has to wait: {line[:80]}"
        for where, line in _told(held)
        if tells_of_power(line)
    ]


def _counts(guide: Guide) -> list[str]:
    """Rule 4."""
    found: list[str] = []
    placed = Counter(one.part for one in guide.instances)
    left_out = {one.part: one.count for one in guide.unplaced}
    unplaced = {name: count.value for name, count in left_out.items() if count is not None}
    printed = {one.part: one.count.value for one in guide.prints}
    made = {one.part: one.count.value for one in guide.making}
    given: Counter[str] = Counter()
    unsaid: set[str] = set()
    for item in guide.shopping:
        for gives in item.gives:
            if gives.count is None:
                unsaid.add(gives.part)
            else:
                given[gives.part] += gives.count.value
    for part in guide.parts:
        if part.count is None:
            # Nobody knows how many: a number anywhere else would be somebody's guess.
            if placed[part.id] or given[part.id] or part.id in unplaced:
                found.append(f"the count of {part.id} is not recorded, and the guide gives one")
            if assembles(guide) and part.id not in left_out:
                found.append(f"the count of {part.id} is not recorded, and nothing says so")
            if part.id not in unsaid:
                found.append(f"{part.id} is needed, and the shopping list does not have it")
            continue
        if part.id in unsaid or left_out.get(part.id, 0) is None:
            found.append(f"the count of {part.id} is known, and the guide says it is not")
        want = part.count.value
        left = unplaced.get(part.id, 0)
        if assembles(guide) and placed[part.id] + left != want:
            others = f" and {left} have no position" if left else ""
            found.append(
                f"the parts list says {want} of {part.id}, and {placed[part.id]} are placed{others}"
            )
        for role, how, held in (("printed", "print", printed), ("made", "making", made)):
            there = held.get(part.id, 0)
            if part.role == role and there != want:
                found.append(f"{want} of {part.id} are used, and {there} are {role}")
            if part.role != role and there:
                how_got = part.role if part.role in ("printed", "made") else "bought"
                found.append(f"{part.id} is {how_got}, and the {how} list has it")
        if part.role in ("bought", "fastener") and given[part.id] < want:
            found.append(
                f"{want} of {part.id} are used, and the shopping list gives {given[part.id]}"
            )
    return found


def solids_of(guide: Guide, files: Mapping[str, bytes]) -> tuple[dict[str, Solid], list[str]]:
    """Each part's solid, and why a printed or made part's file gives none."""
    held: dict[str, Solid] = {}
    found: list[str] = []
    budget = Budget()
    for part in guide.parts:
        if part.file is None:
            # A part of no recorded size is listed and never placed.
            if part.shape:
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


def touching(guide: Guide, placed: Mapping[str, Placed]) -> list[str]:
    """Rule 6: what floats when it is put on, and what of the finished build is loose."""
    found: list[str] = []
    hangs = {one.id for one in guide.instances if one.hangs is not None}
    there: list[str] = []
    later = _comes_later(guide)
    batteries = batteries_in(guide) & later
    group = {one.id: one.id for one in guide.instances}

    def root(name: str) -> str:
        while group[name] != name:
            group[name] = group[group[name]]
            name = group[name]
        return name

    for step in guide.assembly:
        new = [name for move in step.arrivals for name in move.instances]
        there += new
        # What is put together beside the build touches it only once it moves into its place.
        here = [name for name in there if name not in step.aside]
        moved = [name for move in step.moves for name in move.instances]
        for name in new:
            met = False
            for other in here:
                if other == name or (met and root(other) == root(name)):
                    continue
                if touches(placed[name], placed[other], TOUCH_MM):
                    met = True
                    group[root(name)] = root(other)
            # The one part on the table is what the next ones are built onto.
            if not met and name not in hangs and len(here) > 1:
                found.append(f"{name} floats: nothing there at the end of {step.id} touches it")
        meets = [
            (name, other)
            for name in moved
            for other in here
            if other not in moved and touches(placed[name], placed[other], TOUCH_MM)
        ]
        for name, other in meets:
            group[root(name)] = root(other)
        if moved and not meets and len(here) > len(moved):
            found.append(f"what moves into its place in {step.id} floats: nothing touches it there")
    for name in sorted(later, key=lambda one: one not in batteries):
        # A battery lies in the build, and its strap and its screws at the battery.
        round_it = [
            one
            for one in (*there, *batteries - {name})
            if touches(placed[name], placed[one], TOUCH_MM)
        ]
        at = there if name in batteries else batteries
        if name not in hangs and not set(round_it) & set(at):
            found.append(f"{name} floats: nothing touches it where it goes in")
        for one in round_it:
            group[root(name)] = root(one)
    bodies = Counter(root(one.id) for one in guide.instances if one.id not in hangs)
    if not found and len(bodies) > 1:
        main = bodies.most_common(1)[0][0]
        loose = sorted(
            one.id for one in guide.instances if one.id not in hangs and root(one.id) != main
        )
        found.append(f"the finished build is {len(bodies)} bodies, not one: apart are {loose[:6]}")
    return found


def eye_of(camera: Camera) -> Vec:
    """Where a step's camera stands."""
    az, el = (math.radians(a.value) for a in (camera.azimuth, camera.elevation))
    far = camera.distance.value
    way = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))
    return plus(camera.target.value, way, far)


def in_picture(camera: Camera, eye: Vec, point: Vec) -> bool:
    """Whether ``point`` lies inside the narrowest picture a step is shown in."""
    ahead = minus(camera.target.value, eye)
    size = math.dist(camera.target.value, eye)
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


def is_seen(name: str, eye: Vec, shown: Mapping[str, Placed]) -> bool:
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


def view_faults(
    step: str,
    camera: Camera,
    arriving: Mapping[str, Sequence[str]],
    shown: Mapping[str, Placed],
    coming: Mapping[str, Placed],
) -> list[str]:
    """What is wrong with the picture of one step, or nothing.

    ``arriving`` is the instances that come in by the kind of part they are, ``shown`` every solid
    of the picture in its place, and ``coming`` the same with the moving ones where they start.
    """
    if not -85 <= camera.elevation.value <= 85 or camera.distance.value <= 1:
        return [f"the camera of the step {step} looks straight down, up or from inside"]
    if not shown:
        return []
    low, high = bounds_of(corner for one in shown.values() for corner in one.bounds)
    tall = 2 * math.tan(math.radians(VIEW_DEGREES / 2)) * camera.distance.value
    if math.dist(low, high) < LEAST_SHARE * tall:
        return [f"the camera of the step {step} is so far away that it shows a speck"]
    eye = eye_of(camera)
    found: list[str] = []
    for kind, names in arriving.items():
        inside = [n for n in names if n in shown]
        inside = [n for n in inside if in_picture(camera, eye, _middle(shown[n]))]
        if not inside:
            found.append(f"{kind} arrives outside the picture of the step {step}")
        elif not any(is_seen(n, eye, shown) or is_seen(n, eye, coming) for n in inside):
            found.append(f"{kind} arrives in the step {step} and is hidden in its picture")
    return found


def is_plain(name: str, camera: Camera, shown: Mapping[str, Placed]) -> bool:
    """Whether a small part is plain to see: in the picture, with a good share of its surface."""
    eye = eye_of(camera)
    if not in_picture(camera, eye, _middle(shown[name])):
        return False
    aims = _aims(shown[name])
    free = sum(
        not any(
            span[1] > 0 and span[0] < 1 - 1e-4
            for solid in shown.values()
            if solid.met(eye, minus(aim, eye))
            for span in solid.spans(eye, minus(aim, eye))
        )
        for aim in aims
    )
    return free >= SHOWN_SHARE * len(aims)


def _on_shafts(guide: Guide, placed: Mapping[str, Placed]) -> tuple[list[str], int]:
    """That what sits on a shaft against something larger is told of and shown as it lies.

    The shapes are read again here, whatever the step says. With what is wrong comes how many there
    are.
    """
    found, held = shaft_faults(guide, placed)
    there: list[str] = []
    for at, step in enumerate(guide.assembly):
        there += [name for move in step.arrivals for name in move.instances]
        rings = [ring for n, ring in held if n == at]
        if not rings:
            continue
        waiting = {name: placed[name] for name in there if name not in step.aside}
        for move in (*step.moves, *step.arrivals):
            for name in move.instances:
                waiting[name] = placed[name].moved(move.start.value)
        found += [
            f"{ring.part} is hidden in the picture of the step {step.id} before it goes on"
            for ring in rings
            if not is_plain(ring.part, step.camera, waiting)
        ]
    return found, len(held)


def _visible(guide: Guide, placed: Mapping[str, Placed]) -> list[str]:
    """Rule 7."""
    found: list[str] = []
    part_of = {one.id: one.part for one in guide.instances}
    there: list[str] = []
    for step in guide.assembly:
        there += [name for move in step.arrivals for name in move.instances]
        shown = {name: placed[name] for name in there if name not in step.aside}
        coming = dict(shown)
        for move in (*step.moves, *step.arrivals):
            for name in move.instances:
                coming[name] = placed[name].moved(move.start.value)
        kinds: dict[str, list[str]] = {}
        for move in step.arrivals:
            for name in move.instances:
                kinds.setdefault(part_of[name], []).append(name)
        found += view_faults(step.id, step.camera, kinds, shown, coming)
    return found


def _shown_builds(guide: Guide) -> Iterable[tuple[str, ShownBuild]]:
    """Each picture of the build in a thing to do, with that thing's id."""
    lists = [*guide.program, *guide.tests]
    lists += [one for one in (guide.wiring_first, guide.wiring_checks) if one is not None]
    for one in lists:
        for step in one.steps:
            for shown in step.shows:
                if isinstance(shown, ShownBuild):
                    yield step.id, shown


def left_of(forward: str) -> tuple[int, int]:
    """The axis and the way along it that lie left of ``forward``, up being z."""
    along, sign = WAYS[forward]
    return (1, sign) if along == 0 else (0, -sign)


def sight_of(shown: ShownBuild) -> Vec:
    """The way from the build to the camera of a picture, one long."""
    az, el = (math.radians(a.value) for a in (shown.azimuth, shown.elevation))
    return math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)


def _reaches(wheel: Placed, across: int, middle: Vec) -> list[tuple[float, float, float]]:
    """How far the solid reaches from the line along ``across`` through ``middle``, all round it.

    Each is the furthest at one angle, wherever along the line that is, with the two parts of the
    way it was found in.
    """
    low, high = wheel.bounds
    u, v = (across + 1) % 3, (across + 2) % 3
    reaches: list[tuple[float, float, float]] = []
    for i in range(ROUND_LINES):
        # A little off a regular grid, so that no line runs along a face or an edge.
        angle = math.pi * (i + 0.37) / ROUND_LINES
        along = [0.0, 0.0, 0.0]
        along[u], along[v] = math.cos(angle), math.sin(angle)
        one = other = 0.0
        for j in range(ROUND_PLACES):
            origin = list(middle)
            origin[across] = low[across] + (high[across] - low[across]) * (j + 0.47) / ROUND_PLACES
            spans = wheel.spans((origin[0], origin[1], origin[2]), (along[0], along[1], along[2]))
            if spans:
                one, other = max(one, spans[-1][1]), max(other, -spans[0][0])
        reaches += [(one, along[u], along[v]), (other, -along[u], -along[v])]
    return reaches


def _is_round(wheel: Placed, across: int) -> bool:
    """Whether the solid itself reaches equally far all the way round its middle line.

    A groove in the rim, a hub or holes in the web take nothing away; a corner or a gap in the rim
    does. The middle is that of the circle that fits the rim best: a circle drawn with an odd
    number of corners does not lie in the middle of the box round it.
    """
    middle = list(_middle(wheel))
    first = _reaches(wheel, across, _middle(wheel))
    for axis, part in (((across + 1) % 3, 1), ((across + 2) % 3, 2)):
        middle[axis] += 2 * sum(one[0] * one[part] for one in first) / len(first)
    reaches = [one[0] for one in _reaches(wheel, across, (middle[0], middle[1], middle[2]))]
    return min(reaches) >= (1 - ROUND) * max(reaches) > 0


def _unread(arrow: Arrow, along: int, sight: Vec) -> str | None:
    """How ``arrow`` is seen when its way cannot be read from ``sight``, or none."""
    if arrow.kind == "tilt_forward":
        # An arc over the build, in the upright plane it goes forward in, like a wheel's arrow.
        return "edge on" if abs(sight[1 - along]) < SEEN_SHARE else None
    if arrow.kind in ("drive_forward", "drive_back"):
        # What is seen of a line is the sine of its angle to the sight.
        return "end on" if math.sqrt(1 - sight[along] ** 2) < SEEN_SHARE else None
    if arrow.kind in ("turn_left", "turn_right"):
        return "edge on" if sight[2] < SEEN_ROUND else None
    return None


def _directions(guide: Guide, placed: Mapping[str, Placed]) -> list[str]:
    """Rule 8, for a build that has a front."""
    if guide.front is None:
        return []
    along, sign = WAYS[guide.front.forward]
    across, left = left_of(guide.front.forward)
    low, high = bounds_of(corner for one in placed.values() for corner in one.bounds)
    middle = _between(low, high)
    found: list[str] = []
    ahead = sign * (_middle(placed[guide.front.at])[along] - middle[along])
    if ahead < AT_FRONT * (high[along] - low[along]) / 2:
        found.append(f"{guide.front.at} does not lie at the front, which is {guide.front.forward}")
    for step, shown in _shown_builds(guide):
        sight = sight_of(shown)
        for arrow in shown.arrows:
            unread = _unread(arrow, along, sight)
            if unread is not None:
                found.append(f"the step {step} shows its arrow {arrow.kind} {unread}")
            if not isinstance(arrow, WheelArrow):
                continue
            wheel = placed[arrow.wheel]
            size = minus(wheel.bounds[1], wheel.bounds[0])
            if size[across] > FLAT * size[2] or not _is_round(wheel, across):
                found.append(f"{arrow.wheel} in the step {step} is no wheel that rolls forward")
            to_left = left * (_middle(wheel)[across] - middle[across])
            side = 1 if arrow.side == "left" else -1
            # All of it lies on its side: one that the middle runs through is on neither.
            if side * to_left <= size[across] / 2:
                found.append(f"{arrow.wheel} in the step {step} is not on the {arrow.side}")
            if side * left * sight[across] < SEEN_SHARE:
                found.append(f"the step {step} shows {arrow.wheel} from its other side or edge on")
    return found


def _between(low: Vec, high: Vec) -> Vec:
    return (low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2


def _middle(part: Placed) -> Vec:
    return _between(*part.bounds)


def first_version(guide: Guide, sha256: str) -> list[str]:
    """Why a guide of the first version is not read, unless its bytes are ones that are known."""
    if guide.schema_ != FIRST_SCHEMA or sha256 in FIRST_GUIDES:
        return []
    return ["a guide of the first version has no safety rules, and no new one is read"]


def check(
    guide: Guide, files: Mapping[str, bytes], sha256: str, *, finished: bool = True
) -> Checked:
    """Hold ``guide`` to every rule.

    ``files`` is each named file's bytes, by the guide's name, and ``sha256`` the guide's own. Only
    the writer, whose steps are judged before its tests are written, asks of one not ``finished``.
    """
    ran = [f"names: {len(guide.parts)} parts, {len(guide.assembly)} steps"]
    reasons = first_version(guide, sha256) + names(guide)
    if reasons:
        return Checked(tuple(reasons[:MAX_REASONS]), tuple(ran))
    if guide.schema_ == FIRST_SCHEMA:
        ran.append("safety: not held to the table of warnings, which the first version has not")
    else:
        reasons += faults(guide)
        ran.append("safety: every warning that follows from the parts, word for word")
    reasons += _files(guide, files) + _steps(guide) + _items(guide) + _stops(guide) + _counts(guide)
    reasons += _cells_out(guide) + _quotes(guide) + tip_faults(guide)
    reasons += _first_power(guide) + _beside(guide) if finished else []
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
    if not guide.instances:
        ran.append("room, touch and sight: no part is in its place, so none was held to them")
        return Checked((), tuple(ran))
    placed = {one.id: Placed.of(solids[one.part], one) for one in guide.instances}
    room, near = _room(guide, placed)
    reasons = room + touching(guide, placed) + _visible(guide, placed)
    reasons += _directions(guide, placed)
    if guide.wording == OLD_WORDING:
        ran.append("older wording: held to its own fixed sentences, and not to the shafts")
    else:
        beside, many = _on_shafts(guide, placed)
        reasons += beside
        ran.append(f"shafts: {many} small parts told of and shown on their side of a larger one")
    ran += [
        f"room: no pair shares over {OVERLAP_MM3:g} mm^3 outside {len(guide.fits)} declared fits "
        f"({near} pairs share any)",
        f"nothing floats: every part is within {TOUCH_MM:g} mm of another",
        "seen: every kind of part is in its step's picture",
        "arrows: the front is where the guide says, and each wheel on its side",
    ]
    return Checked(tuple(reasons[:MAX_REASONS]), tuple(ran))
