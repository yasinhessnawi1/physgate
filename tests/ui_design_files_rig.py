"""A run's merged modules holding real design files, for the operator UI's design-files tests.

The files are the ones a scripted run of the real loop left when its mechanical and its
electrical module merged (``tests/unit/ui/design_files_slice``): the bracket's result record as
the geometry helper wrote it on a provisioned tool environment, with its STEP and STL; and the
sensor wiring's schematic with the rules-check report, the netlist and the parts list the circuit
helper had KiCad write. ``plant_modules`` copies them into the folders a run's own plan lines
name, in the run's merged work, where the server reads a module's files; no kernel, no KiCad and
no model is needed. The helpers change one thing each, as a row needs it.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from physgate.orchestrator.events import SubtaskPlanned, read_events

FIXTURE = Path(__file__).resolve().parent / "unit" / "ui" / "design_files_slice"
#: The two modules of the slice, by the folder each is kept in here.
BRACKET = "bracket"
WIRING = "sensor-wiring"
#: The part the bracket's record is of, and the name the wiring's schematic and exports carry.
PART = "sensor_bracket"
CIRCUIT = "sensor_wiring"
#: Where a run keeps its merged work, written here independently of the server's own names.
MERGED_WORK = ("worktrees", "_integration")


@dataclass(frozen=True)
class Planted:
    """A module of the slice in a run: the subtask it was planted for, and its folder."""

    subtask: str
    module_dir: str
    folder: Path


def planned(run_dir: Path) -> list[tuple[str, str]]:
    """The run's subtasks with their module directories, in the plan's order, from its log."""
    events = read_events(run_dir / "events.jsonl")
    return [(e.subtask_id, e.module_dir) for e in events if isinstance(e, SubtaskPlanned)]


def merged_folder(run_dir: Path, module_dir: str) -> Path:
    """Where the run's merged work holds the module directory ``module_dir``."""
    return run_dir.joinpath(*MERGED_WORK, *module_dir.split("/"))


def plant_modules(run_dir: Path, order: tuple[str, str] = (BRACKET, WIRING)) -> dict[str, Planted]:
    """The slice's two modules in the folders of the run's first two planned modules.

    In ``order``: by default the bracket goes to the first and the wiring to the second, each
    into the run's merged work under the directory the run's own plan line names. Returns each
    by the slice's module name.
    """
    modules = planned(run_dir)
    assert len(modules) >= 2, "the run plans fewer than two modules"
    held: dict[str, Planted] = {}
    for name, (subtask, module_dir) in zip(order, modules, strict=False):
        folder = merged_folder(run_dir, module_dir)
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copytree(FIXTURE / name, folder, dirs_exist_ok=True)
        held[name] = Planted(subtask, module_dir, folder)
    return held


def edit_json(path: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    """Change the JSON file at ``path`` in place."""
    data = json.loads(path.read_text(encoding="utf-8"))
    edit(data)
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def file_entry(folder: Path, name: str) -> dict[str, Any]:
    """The file ``name`` of a module as a helper's result names it: size and sha256."""
    data = (folder / name).read_bytes()
    return {
        "file": name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": {"value": len(data), "unit": "byte"},
    }


def record_exports(folder: Path, names: tuple[str, ...]) -> Path:
    """A result record in ``folder`` of the kind the circuit helper answers its exports with.

    A module that keeps the helper's answer as a result record names its exports' bytes; the
    slice's module did not, so a row that needs one writes it here.
    """
    path = folder / f"{CIRCUIT}_exports.result.json"
    told = {
        "schema": 1,
        "kind": "ecad_exports",
        "schematic": f"{CIRCUIT}.kicad_sch",
        "exports": [file_entry(folder, name) for name in names],
        "pdf": None,
        "exit_codes": {"netlist": 0, "parts_list": 0},
        "tool": {"kicad-cli": "10.0.8"},
    }
    path.write_text(json.dumps(told, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


#: An image of a schematic in the plain vocabulary: shapes and text, a style sheet that loads
#: nothing. No helper exports one today, so the rows that need one write this.
PLAIN_IMAGE = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" '
    b'viewBox="0 0 297 210">\n'
    b"<title>sensor_wiring</title>\n"
    b"<style>.wire{stroke:#000;stroke-width:0.25;fill:none}"
    b".label{font-family:sans-serif;font-size:3px}</style>\n"
    b'<g id="sheet">\n'
    b'<rect class="wire" x="10" y="10" width="277" height="190"/>\n'
    b'<line class="wire" x1="60" y1="80" x2="180" y2="80"/>\n'
    b'<path class="wire" d="M 60 90 L 180 90"/>\n'
    b'<text class="label" x="62" y="78">SENSOR_OUT</text>\n'
    b"</g>\n"
    b"</svg>\n"
)


def write_image(folder: Path, data: bytes = PLAIN_IMAGE) -> Path:
    """An image of the wiring's schematic in the module's exports, as ``data``."""
    path = folder / "exports" / f"{CIRCUIT}.svg"
    path.write_bytes(data)
    return path


def plant_swept(run_dir: Path) -> dict[str, Planted]:
    """The slice in a run a sweep over every route reads, so each design-files route answers.

    A sweep asks every route for the run's first subtask: that module is given the wiring, with
    a plain image of its schematic, so the listing, the module and the image are all served.
    """
    held = plant_modules(run_dir, order=(WIRING, BRACKET))
    write_image(held[WIRING].folder)
    return held


def with_inserted(inserted: bytes) -> bytes:
    """The plain image with ``inserted`` as its sheet's last child."""
    assert PLAIN_IMAGE.endswith(b"</svg>\n")
    return PLAIN_IMAGE[: -len(b"</svg>\n")] + inserted + b"\n</svg>\n"


#: The runs of the browser tests whose merged work gets the slice's modules, and what each is.
E2E_AS_MADE = "run-clean"
E2E_CHANGED = "run-observe"
E2E_HOSTILE_IMAGE = "run-on"
#: What the hostile image holds: a script a browser must never be handed.
E2E_SCRIPT = b"<script>window.pwned = 1</script>"


def design_file_runs(runs: Path) -> None:
    """Plant the slice's modules in runs the browser tests already have, one case each.

    As made; with the STEP's bytes changed after its record was written; and with an image of
    the schematic that holds a script. Only files of a module's folder in the run's merged work
    are added, which no other screen reads.
    """
    plant_modules(runs / E2E_AS_MADE)
    changed = plant_modules(runs / E2E_CHANGED)
    step = changed[BRACKET].folder / "exports" / f"{PART}.step"
    step.write_bytes(step.read_bytes() + b"/* edited after the record was written */\n")
    hostile = plant_modules(runs / E2E_HOSTILE_IMAGE)
    write_image(hostile[WIRING].folder, with_inserted(E2E_SCRIPT))
