"""The committed pan-tilt sheet and its values, and a way to change one thing in a copy."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from physgate.brief_library.judge import CriterionAnswer, judge
from physgate.brief_library.sheet import load_sheet, load_values, sheet_problems

ROOT = Path(__file__).resolve().parents[3]
BRIEF = ROOT / "experiments" / "R-GEN-01" / "briefs" / "pan_tilt.md"
SHEET = ROOT / "briefs" / "library" / "sheets" / "pan-tilt-head.json"
VALUES = ROOT / "tests" / "fixtures" / "brief_library" / "pan_tilt.values.json"
CONFIRMED = ROOT / "briefs" / "library" / "confirmed.json"

Change = Callable[[dict[str, Any]], object]


def changed(path: Path, change: Change) -> bytes:
    """The bytes of ``path``'s JSON after ``change`` was made to it."""
    data = copy.deepcopy(json.loads(path.read_text(encoding="utf-8")))
    change(data)
    return json.dumps(data).encode()


def clause(sheet: dict[str, Any], name: str) -> dict[str, Any]:
    """The clause called ``name`` of a sheet's parsed JSON."""
    found: dict[str, Any] = next(
        one for one in sheet["criteria"][name[:-1]]["clauses"] if one["id"] == name
    )
    return found


def lines(values: dict[str, Any], name: str, for_: object = None) -> list[dict[str, Any]]:
    """The lines of a values file for the clause ``name``, and for ``for_`` where it is given."""
    return [
        one
        for one in values["values"]
        if one["clause"] == name and (for_ is None or one["for"] == for_)
    ]


def problems(change: Change) -> tuple[str, ...]:
    """What the committed brief says against the committed sheet after ``change``."""
    return sheet_problems(load_sheet(changed(SHEET, change)), BRIEF.read_bytes())


def answers(change: Change) -> dict[str, CriterionAnswer]:
    """The answers of the committed sheet to the committed values after ``change``."""
    values = load_values(changed(VALUES, change))
    return {one.number: one for one in judge(load_sheet(SHEET.read_bytes()), values)}
