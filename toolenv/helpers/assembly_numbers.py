"""Every number the assembly fit check decides with, in one table that every report prints.

The other design helpers measure and compare with nothing. The fit check compares, so what it
compares with is kept in one place, each number with its unit and what it decides. None is a
requirement of a design: they say how fine the check looks, and what it lets a record excuse.
The sizes of screws and their holes are not here, nor the least thread and the tightest press fit:
each comes from a source (:mod:`fastener_table`), and a report prints the limits among them with it.

Where a number is this check's own choice, the reason stands beside it.

This file runs on the tool environment's interpreter, needs the standard library only, and
imports nothing of the harness.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from result_file import quantity  # noqa: E402


def _entry(value: float, unit: str, decides: str) -> dict[str, Any]:
    return quantity(value, unit) | {"decides": decides}


TOLERANCES: Mapping[str, Mapping[str, Any]] = {
    # Well under the 0.28 mm3 of the smallest clash found by hand in a real design.
    "shared_volume": _entry(0.02, "mm**3", "two solids that share no more are not said to clash"),
    # What a hundredth of a millimetre on a diameter is on each side. A sleeve drawn to its inch
    # size in a hole drawn to the millimetre shares a thinner skin all round. A press fit of less
    # than a hundredth is therefore not asked for, and one that is stated is checked as any other.
    "thin_overlap": _entry(
        0.005, "mm", "an overlap that is nowhere thicker is a touch and not a clash"
    ),
    "places_on_a_face": _entry(
        12, "1", "an overlap's thickness is measured from at least this many places on each face"
    ),
    "places": _entry(5000, "1", "an overlap that would take more places than this is not decided"),
    "touching": _entry(0.05, "mm", "two solids no further apart are said to touch"),
    "listed_within": _entry(2.0, "mm", "pairs no further apart are listed, each with its gap"),
    # What holds two parts and is not drawn is a strap, a tape, a pad or a bead of glue, each a
    # few millimetres thick. Something thicker is a part, and belongs in the record.
    "longest_hold": _entry(5.0, "mm", "a stated hold excuses no wider gap"),
    # A nut that is backed off on purpose is backed off by a part of a turn. A head or a nut that
    # stands further off holds nothing.
    "hold_of_a_screw": _entry(
        1.0, "1", "nor, for a screw's head, nut or washer, one of more turns of its thread"
    ),
    # This check's own choice: no source was read that sets a most. A screw that ends far past its
    # nut may be the wrong one or meet something, and is no weaker for it.
    "stick_out": _entry(
        5, "1", "a screw that ends more threads past what holds it is noted, with its length"
    ),
    "stick_out_most": _entry(10, "1", "and one that ends more threads past it is a finding"),
    # Makers draw a foam's force and test how it recovers up to half its thickness.
    "crushed_share": _entry(
        0.5, "1", "a soft part pressed in by more of its thickness is not excused by a crush"
    ),
    "length": _entry(
        0.05,
        "mm",
        "a thread length, a gear's circle or a centre distance is missed by more than this",
    ),
    "off_axis": _entry(
        0.05,
        "mm",
        "a tapped hole further off the screw's axis is a finding, and one no further is none",
    ),
    "face_size": _entry(
        1e-4, "mm", "a size read off a face, or a stated depth, is met this closely"
    ),
    "distance_noise": _entry(
        1e-6, "mm", "a stated distance that is short by less than this is kept"
    ),
    "covered_skin": _entry(1e-3, "mm", "a covering ring is made wider by this on each side"),
    "round_part": _entry(0.75, "1", "a round face that turns through less of a circle is no hole"),
    "round_whole": _entry(0.95, "1", "a hole that turns through less of a circle is noted"),
    "own_axis": _entry(5.0, "deg", "a hole that leans more from a screw is not taken for its own"),
    "parallel": _entry(0.5, "deg", "two gears whose axes lean more to each other are not decided"),
    # The basic rack of ISO 53: tips one module outside the pitch circle, roots 1.25 inside it.
    "tooth_tip": _entry(1.0, "1", "a tooth's tip lies this many modules outside the pitch circle"),
    "tooth_root": _entry(1.25, "1", "and its root this many modules inside it"),
    # Half of the pitch is tooth and half is gap. Real pairs are cut a little thin, for play: at
    # module 1, two gears each at the lower end have 0.19 mm of it.
    "tooth_share": _entry(0.5, "1", "teeth take this part of the pitch circle"),
    "tooth_share_off": _entry(
        0.03, "1", "a gear whose teeth take more or less of it by over this is not decided"
    ),
    "least_teeth": _entry(6, "1", "a gear with fewer teeth is not taken for one"),
    "volume_noise": _entry(
        1e-6,
        "1",
        "two ways to measure an overlap differ by no larger part of the smaller solid, nor by more "
        "than the shared volume above",
    ),
    "volume_noise_least": _entry(2e-3, "mm**3", "or by no more than this, however small the solid"),
    # A cut that takes nothing can leave the part larger by the kernel's own rounding.
    "volume_grown": _entry(1e-5, "1", "a cut that takes nothing adds no larger part of the solid"),
    # A part of the solid is a large volume where the solid is large, and could hide a clash.
    "volume_grown_most": _entry(0.1, "mm**3", "nor more than this, however large the solid"),
    "thread_lines": _entry(24, "1", "a thread is measured along this many lines around a screw"),
    "ways_across": _entry(8, "1", "a depth into a round envelope is measured this many ways"),
    "measurements": _entry(
        10_000, "1", "the check places and measures no more solids than this, and says so"
    ),
    "looks": _entry(20_000_000, "1", "nor looks at more pairs to see whether they are near"),
    "lines": _entry(100_000, "1", "nor draws more lines, circles and balls through the solids"),
}

SHARED_MM3: float = TOLERANCES["shared_volume"]["value"]
THIN_MM: float = TOLERANCES["thin_overlap"]["value"]
TOUCHING_MM: float = TOLERANCES["touching"]["value"]
LISTED_MM: float = TOLERANCES["listed_within"]["value"]
PLACES_ON_A_FACE: int = TOLERANCES["places_on_a_face"]["value"]
PLACES: int = TOLERANCES["places"]["value"]
HOLD_MM: float = TOLERANCES["longest_hold"]["value"]
HOLD_TURNS: float = TOLERANCES["hold_of_a_screw"]["value"]
STICK_OUT: int = TOLERANCES["stick_out"]["value"]
STICK_OUT_MOST: int = TOLERANCES["stick_out_most"]["value"]
CRUSHED: float = TOLERANCES["crushed_share"]["value"]
LENGTH_MM: float = TOLERANCES["length"]["value"]
OFF_AXIS_MM: float = TOLERANCES["off_axis"]["value"]
SIZE_MM: float = TOLERANCES["face_size"]["value"]
NOISE_MM: float = TOLERANCES["distance_noise"]["value"]
SKIN_MM: float = TOLERANCES["covered_skin"]["value"]
ROUND: float = TOLERANCES["round_part"]["value"]
OWN_AXIS_DEG: float = TOLERANCES["own_axis"]["value"]
WHOLE: float = TOLERANCES["round_whole"]["value"]
PARALLEL_DEG: float = TOLERANCES["parallel"]["value"]
TOOTH_TIP: float = TOLERANCES["tooth_tip"]["value"]
TOOTH_ROOT: float = TOLERANCES["tooth_root"]["value"]
TOOTH_SHARE: float = TOLERANCES["tooth_share"]["value"]
TOOTH_SHARE_OFF: float = TOLERANCES["tooth_share_off"]["value"]
LEAST_TEETH: int = TOLERANCES["least_teeth"]["value"]
AGREEMENT: float = TOLERANCES["volume_noise"]["value"]
AGREEMENT_MM3: float = TOLERANCES["volume_noise_least"]["value"]
GROWN: float = TOLERANCES["volume_grown"]["value"]
GROWN_MM3: float = TOLERANCES["volume_grown_most"]["value"]
LINES: int = TOLERANCES["thread_lines"]["value"]
WAYS: int = TOLERANCES["ways_across"]["value"]
MEASUREMENTS: int = TOLERANCES["measurements"]["value"]
LOOKS: int = TOLERANCES["looks"]["value"]
LINES_DRAWN: int = TOLERANCES["lines"]["value"]
