"""Every number the assembly fit check decides with, in one table that every report prints.

The other design helpers measure and compare with nothing. The fit check compares, so what it
compares with is kept in one place, each number with its unit and what it decides. None is a
requirement of a design: they say how fine the check looks, and what it lets a record excuse.
The sizes of screws and their holes are not here: each comes from its standard
(:mod:`fastener_table`), and a report names the standard where it uses one.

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
        0.005, "mm", "an overlap that is thinner on average is a touch and not a clash"
    ),
    "touching": _entry(0.05, "mm", "two solids no further apart are said to touch"),
    "listed_within": _entry(2.0, "mm", "pairs no further apart are listed, each with its gap"),
    # What holds two parts and is not drawn is a strap, a tape, a pad or a bead of glue, each a
    # few millimetres thick. Something thicker is a part, and belongs in the record.
    "longest_hold": _entry(5.0, "mm", "a stated hold excuses no wider gap"),
    "length": _entry(
        0.05,
        "mm",
        "a stated thread length, gear circle or centre distance is missed by more than this",
    ),
    "off_axis": _entry(0.05, "mm", "a tapped hole further off the screw's axis is a finding"),
    "face_size": _entry(
        1e-4, "mm", "a size read off a face, or a stated depth, is met this closely"
    ),
    "distance_noise": _entry(
        1e-6, "mm", "a stated distance that is short by less than this is kept"
    ),
    "covered_skin": _entry(1e-3, "mm", "a covering ring is made wider by this on each side"),
    "round_part": _entry(0.75, "1", "a round face that turns through less of a circle is no hole"),
    "own_axis": _entry(5.0, "deg", "a hole that leans more from a screw is not taken for its own"),
    # Six teeth of the usual proportions (tips one module out, roots one and a quarter in) give
    # 0.44. A gear with fewer is not made, and a root stated near zero would excuse any overlap.
    "least_root": _entry(
        0.4, "1", "a gear whose root is a smaller part of its tips than this is not taken for one"
    ),
    "volume_noise": _entry(
        1e-6, "1", "two ways to measure an overlap differ by no larger part of the smaller solid"
    ),
    "volume_noise_least": _entry(2e-3, "mm**3", "or by no more than this, however small the solid"),
    # A cut that takes nothing can leave the part larger by the kernel's own rounding.
    "volume_grown": _entry(1e-5, "1", "a cut that takes nothing adds no larger part of the solid"),
    "thread_lines": _entry(24, "1", "a thread is measured along this many lines around a screw"),
    "ways_across": _entry(8, "1", "a depth into a round envelope is measured this many ways"),
    "measurements": _entry(
        10_000, "1", "the check places and measures no more solids than this, and says so"
    ),
    "looks": _entry(20_000_000, "1", "nor looks at more pairs to see whether they are near"),
}

SHARED_MM3: float = TOLERANCES["shared_volume"]["value"]
THIN_MM: float = TOLERANCES["thin_overlap"]["value"]
TOUCHING_MM: float = TOLERANCES["touching"]["value"]
LISTED_MM: float = TOLERANCES["listed_within"]["value"]
HOLD_MM: float = TOLERANCES["longest_hold"]["value"]
LENGTH_MM: float = TOLERANCES["length"]["value"]
OFF_AXIS_MM: float = TOLERANCES["off_axis"]["value"]
SIZE_MM: float = TOLERANCES["face_size"]["value"]
NOISE_MM: float = TOLERANCES["distance_noise"]["value"]
SKIN_MM: float = TOLERANCES["covered_skin"]["value"]
ROUND: float = TOLERANCES["round_part"]["value"]
OWN_AXIS_DEG: float = TOLERANCES["own_axis"]["value"]
LEAST_ROOT: float = TOLERANCES["least_root"]["value"]
AGREEMENT: float = TOLERANCES["volume_noise"]["value"]
AGREEMENT_MM3: float = TOLERANCES["volume_noise_least"]["value"]
GROWN: float = TOLERANCES["volume_grown"]["value"]
LINES: int = TOLERANCES["thread_lines"]["value"]
WAYS: int = TOLERANCES["ways_across"]["value"]
MEASUREMENTS: int = TOLERANCES["measurements"]["value"]
LOOKS: int = TOLERANCES["looks"]["value"]
