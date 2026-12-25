"""A finished design's recorded values are answered against its brief, criterion by criterion.

The design is the pan-tilt head, whose values are typed from the public result of its run. The
best answer is "number within limit" and never "met": a recorded number may rest on an assumed
value, and nothing here was built or tested.
"""

from __future__ import annotations

from pathlib import Path

from physgate.brief_library.judge import judge
from physgate.brief_library.sheet import load_sheet, load_values, sheet_problems

ROOT = Path(__file__).resolve().parents[3]
BRIEF = ROOT / "experiments" / "R-GEN-01" / "briefs" / "pan_tilt.md"
SHEET = ROOT / "briefs" / "library" / "sheets" / "pan-tilt-head.json"
VALUES = ROOT / "tests" / "fixtures" / "brief_library" / "pan_tilt.values.json"

EXPECTED = {
    "not met": {7},
    "records disagree": {8, 15},
    "given": {5, 10},
    "number within limit": {6, 13, 16, 17, 18, 19, 20, 21},
}


def test_the_pan_tilt_head_gives_the_table_its_public_records_support() -> None:
    sheet = load_sheet(SHEET.read_bytes())
    assert sheet_problems(sheet, BRIEF.read_bytes()) == ()

    answers = {int(a.number): a for a in judge(sheet, load_values(VALUES.read_bytes()))}

    assert sorted(answers) == list(range(1, 32))
    shown = {n: said for said, numbers in EXPECTED.items() for n in numbers}
    assert {n: a.answer for n, a in answers.items()} == {
        n: shown.get(n, "not shown") for n in range(1, 32)
    }
    within = {n: a for n, a in answers.items() if a.answer == "number within limit"}
    assert {n for n, a in within.items() if a.assumed} == {13}
