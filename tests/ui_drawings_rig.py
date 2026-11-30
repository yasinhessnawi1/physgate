"""A run's drawings folder holding a real drawing, for the operator UI's drawing tests.

The drawing is the committed one of the chassis plate (``tests/unit/drawings/plate_drawing``):
the part's record as the geometry helper wrote it on a provisioned tool environment, and the SVG,
the drawing's record and the projection ``physgate drawing make`` composed from the kernel's
projection there. ``plant_drawing`` copies the four files into ``<run>/drawings/plate``, where the
server reads a run's drawings; no kernel and no model is needed. The helpers change one thing
each, as a row needs it.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

FIXTURE = Path(__file__).resolve().parent / "unit" / "drawings" / "plate_drawing"
PART = "plate"
FILES = ("plate.result.json", "plate.svg", "plate.drawing.json", "plate.projection.json")
#: The folder of a run its drawings lie in, written here independently of the server's own name.
FOLDER = "drawings"


def plant_drawing(run_dir: Path, *, part_record: bool = True) -> Path:
    """The plate's drawing in ``run_dir``'s drawings folder; returns the part's folder."""
    folder = run_dir / FOLDER / PART
    folder.mkdir(parents=True)
    for name in FILES:
        if part_record or name != "plate.result.json":
            shutil.copyfile(FIXTURE / name, folder / name)
    return folder


def edit_json(path: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    """Change the JSON file at ``path`` in place."""
    data = json.loads(path.read_text(encoding="utf-8"))
    edit(data)
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def reseal_svg(folder: Path, data: bytes, name: str = "plate.svg") -> None:
    """Write ``data`` as the drawing file ``name`` and make the record name exactly those bytes.

    A row about what an SVG holds must get past the digest: the record is edited with it, as
    someone who can write the SVG can write the record beside it.
    """
    target = folder / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)

    def stamp(record: dict[str, Any]) -> None:
        record["files"]["svg"] = {
            "file": name,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": {"value": len(data), "unit": "byte"},
        }

    edit_json(folder / "plate.drawing.json", stamp)


def record_sha256(folder: Path) -> str:
    """The sha256 of the drawing's record as it lies in ``folder`` now."""
    return hashlib.sha256((folder / "plate.drawing.json").read_bytes()).hexdigest()


def write_release(folder: Path, *, decision: str = "approve", record: str | None = None) -> Path:
    """A sign-off beside the drawing, naming ``record`` (by default the record as it lies now)."""
    path = folder / "plate.release.json"
    told = {
        "record_sha256": record_sha256(folder) if record is None else record,
        "item": "Q-0007",
        "decision": decision,
    }
    path.write_text(json.dumps(told, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


#: The runs of the browser tests that get a drawing, and what each one's drawing is.
E2E_AS_MADE = "drive-on"
E2E_STALE = "drive-observe"
E2E_FORGED_RELEASE = "drive-off"
#: One run per file a browser must never be handed, each sealed again by its record so that
#: only what the file holds can refuse it.
E2E_HOSTILE: dict[str, bytes] = {
    "run-on": b"<script>window.pwned = 1</script>",
    "run-observe": b'<rect width="9" height="9" onclick="window.pwned = 1"/>',
    "run-clean": b'<a href="https://example.invalid/out"><text x="9" y="9">out</text></a>',
    "drive-cut": (
        b'<foreignObject width="9" height="9"><body xmlns="http://www.w3.org/1999/xhtml">'
        b'<img src="https://example.invalid/x.png"/></body></foreignObject>'
    ),
}


def drawing_runs(runs: Path) -> None:
    """Plant the plate's drawing in runs the browser tests already have, one case each.

    As made; with the part's hash moved, so it reads stale; with a release file the queue holds
    no approval for; and four whose SVG holds a script, an event handler, a link out and foreign
    content. Only a ``drawings`` folder is added to each run, which no other screen reads.
    """
    plant_drawing(runs / E2E_AS_MADE)

    def moved(part: dict[str, Any]) -> None:
        part["geometry_hash"] = "sha256:" + "ab" * 32

    edit_json(plant_drawing(runs / E2E_STALE) / "plate.result.json", moved)
    write_release(plant_drawing(runs / E2E_FORGED_RELEASE))
    svg = (FIXTURE / "plate.svg").read_bytes().rstrip()
    assert svg.endswith(b"</svg>")
    for run, inserted in E2E_HOSTILE.items():
        reseal_svg(plant_drawing(runs / run), svg[: -len(b"</svg>")] + inserted + b"\n</svg>\n")
