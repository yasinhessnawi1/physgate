"""A figure is never an AI's: it points at a constant or a table's cell, and code reads it there."""

from __future__ import annotations

import guide_writer_rig as rig
import pytest

from physgate.build.guide.writer.quantities import Reading, ReadingError, quantity
from physgate.build.guide.writer.work import Sources

MD, TSV, PY, H = (
    "modules/mechanical/notes.md", "modules/mechanical/list.tsv", "modules/mechanical/sizes.py",
    "modules/firmware/src/config.h",
)  # fmt: skip
TWICE = "modules/mechanical/twice.tsv"
NOTES = """# Joints
The plate is 4 mm thick.
| Joint | Gap mm | Torque (Nm) | Size | Supply V |
|---|---|---|---|---|
| Motor mount | 0.5 | 0.4 | 25 | 7.4 |
| Frame | 2 V | 1,500 | 8 | 9 |
| Tray | 1 | 0.2 | 4 | 5 |
| Tray | 3 | 0.2 | 4 | 5 |
| J1 | 3 | 0.2 | 4 | 5 |
| Fuse out | 3 | 0.2 | 4 | 5 |
| Lid | 2 cm | 0.2 | 4 | 5 |
"""
FILES: dict[str, bytes | None] = {
    MD: NOTES.encode(),
    TSV: b"part\theight_mm\tmass_g\tn\nWheel\t12.5\t40\t6\n",
    TWICE: b"part\theight_mm\theight_mm\nWheel\t12.5\t9\n",
    PY: b"WHEEL_RADIUS_MM = 35.0\nWHEELS = 2\nTEETH_N = 20\nLEAVE_FUSE_OUT_MM = 3\n"
    b"FRAME_LENGTH_MM = 3\nFRAME_LENGTH_MM = 4\nPACK_V = 7.4\n",
    H: b"#define ARM_LENGTH_MM 80\nconstexpr float kTILT_ANGLE_DEG = 25.0f; // stop\n"
    b"#define BASE_WIDTH_MM 1\n#define BASE_WIDTH_MM 2\n",
}


def _read(file: str, line: int, name: str, column: str | None = None) -> tuple[str, float, str]:
    found = quantity(
        Sources(rig.work(FILES)), Reading(file=file, line=line, name=name, column=column)
    )
    return found.label, found.value.value, found.value.unit


@pytest.mark.parametrize(
    ("place", "wanted"),
    [
        ((MD, 5, "Motor mount", "Gap mm"), ("Motor mount gap", 0.5, "mm")),
        ((MD, 5, "Motor mount", "Torque (Nm)"), ("Motor mount torque", 0.4, "Nm")),
        ((TSV, 2, "Wheel", "height_mm"), ("Wheel height", 12.5, "mm")),
        ((TSV, 2, "Wheel", "mass_g"), ("Wheel mass", 40.0, "g")),
        ((PY, 1, "WHEEL_RADIUS_MM", None), ("Wheel radius", 35.0, "mm")),
        ((H, 1, "ARM_LENGTH_MM", None), ("Arm length", 80.0, "mm")),
    ],
)
def test_a_figure_is_the_one_the_run_has_under_that_name(
    place: tuple[str, int, str, str | None], wanted: tuple[str, float, str]
) -> None:
    assert _read(*place) == wanted


@pytest.mark.parametrize(
    ("place", "why"),
    [
        # The review's case: a count is no length because the table also has lengths.
        ((MD, 5, "Motor mount", "Size"), "gives the unit"),
        ((MD, 5, "Motor mount", "Supply V"), "not in plain words"),
        ((MD, 6, "Frame", "Gap mm"), "the unit there, V"),
        ((MD, 11, "Lid", "Gap mm"), "not the one of its name"),
        ((MD, 6, "Frame", "Torque (Nm)"), "is not one figure"),
        ((MD, 7, "Tray", "Gap mm"), "more than one row"),
        ((MD, 5, "Frame", "Gap mm"), "is no row Frame"),
        ((MD, 2, "The plate", "mm"), "no row of a table"),
        ((MD, 2, "plate", None), "does not state"),
        ((MD, 9, "J1", "Gap mm"), "not in plain words"),
        ((MD, 10, "Fuse out", "Gap mm"), "not in plain words"),
        ((MD, 99, "Frame", "Gap mm"), "no line 99"),
        (("modules/none.md", 1, "Frame", "Gap mm"), "no line 1"),
        ((TWICE, 2, "Wheel", "height_mm"), "with a column height_mm"),
        ((TSV, 1, "part", "height_mm"), "head of the table"),
        ((PY, 2, "WHEELS", None), "gives the unit"),
        ((PY, 3, "TEETH_N", None), "not in plain words"),
        ((PY, 4, "LEAVE_FUSE_OUT_MM", None), "not in plain words"),
        ((PY, 2, "WHEEL_RADIUS_MM", None), "does not state"),
        ((PY, 5, "FRAME_LENGTH_MM", None), "does not state"),
        ((PY, 7, "PACK_V", None), "not in plain words"),
        ((H, 3, "BASE_WIDTH_MM", None), "does not state"),
        ((H, 2, "ARM_LENGTH_MM", None), "does not state"),
    ],
)
def test_a_line_that_does_not_hold_the_figure_under_that_name_is_refused(
    place: tuple[str, int, str, str | None], why: str
) -> None:
    with pytest.raises(ReadingError, match=why):
        _read(*place)
