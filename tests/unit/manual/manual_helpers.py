"""A run's records as the manual reads them, copied for a row and changed where the row needs it.

``assembly_fixture`` holds one folder the manual assembles from: the shared parts fixture's event
log (a synthetic run of four components, one a part to buy), an example price sheet and a
person's quantities for it, one close-out per component, the chassis plate's real drawing (its
record and SVG as ``physgate drawing make`` wrote them) and a small KiCad netlist. A row copies
the folder into a place of its own and changes exactly what it tests.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from physgate.build.manual.cli import main

FIXTURE = Path(__file__).resolve().parent / "assembly_fixture"
#: Every file of the fixture, by its place in the folder, and what the manual reads it as.
FIXTURE_FILES: dict[str, str] = {
    "closeouts/electrical.battery_pack.json": "close-out",
    "closeouts/electrical.motor_driver.json": "close-out",
    "closeouts/electrical.wheel_encoder.json": "close-out",
    "closeouts/mechanical.chassis_plate.json": "close-out",
    "drawings/plate/plate.drawing.json": "drawing record",
    "drawings/plate/plate.svg": "drawing svg",
    "events.jsonl": "event log",
    "price_sheet.json": "price sheet",
    "quantities.json": "quantities",
    "wiring/board.net": "netlist",
}
DRIVER = "closeouts/electrical.motor_driver.json"
ENCODER = "closeouts/electrical.wheel_encoder.json"
BATTERY = "closeouts/electrical.battery_pack.json"
PLATE = "closeouts/mechanical.chassis_plate.json"
SECTIONS = (
    "## Parts list",
    "## Drawings",
    "## Wiring",
    "## Assembly order",
    "## Notes per component",
)


def copy_fixture(where: Path) -> Path:
    """The fixture folder, copied to ``where``."""
    shutil.copytree(FIXTURE, where)
    return where


def edit_json(path: Path, change: Callable[[Any], Any]) -> None:
    """Rewrite the JSON file at ``path`` with ``change`` applied to its data."""
    data = json.loads(path.read_text(encoding="utf-8"))
    changed = change(data)
    path.write_text(json.dumps(data if changed is None else changed, indent=2), encoding="utf-8")


def without_closeouts(folder: Path, *names: str) -> Path:
    """``folder`` with the close-outs ``names`` removed, or with none at all if none is named."""
    if names:
        for name in names:
            (folder / name).unlink()
    else:
        shutil.rmtree(folder / "closeouts")
    return folder


def assemble(
    folder: Path, out: Path, capsys: pytest.CaptureFixture[str], *, run: Path | None = None
) -> tuple[int, dict[str, Any] | None]:
    """The command's exit status, and its refusal as data where it refused.

    ``run`` is the run's directory, named so that its approval queue is asked.
    """
    capsys.readouterr()
    named = [] if run is None else ["--run", str(run)]
    status = main(["assemble", str(folder), "--out", str(out), *named])
    err = capsys.readouterr().err
    return status, (json.loads(err) if err else None)


def manual_of(
    folder: Path, out: Path, capsys: pytest.CaptureFixture[str], *, run: Path | None = None
) -> str:
    """The manual assembled from ``folder``, which must be written."""
    status, refusal = assemble(folder, out, capsys, run=run)
    assert (status, refusal) == (0, None)
    return (out / "manual.md").read_text(encoding="utf-8")


def section(manual: str, heading: str) -> str:
    """The text of the section under ``heading``, up to the next section."""
    start = manual.index(heading + "\n")
    following = [manual.find(f"\n{one}\n", start + 1) for one in SECTIONS if one != heading]
    ends = [end for end in following if end > start]
    return manual[start : min(ends) if ends else len(manual)]
