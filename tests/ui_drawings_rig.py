"""A run's drawings folder holding a real drawing, for the operator UI's drawing tests.

The drawing is the committed one of the chassis plate (``tests/unit/drawings/plate_drawing``):
the part's record as the geometry helper wrote it on a provisioned tool environment, and the SVG,
the drawing's record and the projection ``physgate drawing make`` composed from the kernel's
projection there. ``plant_drawing`` copies the four files into ``<run>/drawings/plate``, where the
server reads a run's drawings; no kernel and no model is needed. The helpers change one thing
each, as a row needs it.

The part as it lies now is another file: ``plant_part`` puts the plate's record into a merged
module of the run's integration tree, where a run keeps what it merged. ``finished_run`` is a
run the real loop drove to its end over stand-in sessions, so its event log plans and merges
its module and its approval queue takes a drawing's release item; ``raise_release`` and
``decide`` list such an item and decide it through the queue's own functions.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from physgate.orchestrator import drawing_release
from physgate.orchestrator.queue import (
    PersonDecision,
    QueueItem,
    ShownItem,
    read_queue,
    record_decision,
)

FIXTURE = Path(__file__).resolve().parent / "unit" / "drawings" / "plate_drawing"
PART = "plate"
FILES = ("plate.result.json", "plate.svg", "plate.drawing.json", "plate.projection.json")
#: The folder of a run its drawings lie in, written here independently of the server's own name.
FOLDER = "drawings"
#: A run's integration tree, where its merged modules lie, written here independently too.
MERGED = ("worktrees", "_integration")
#: The one subtask of ``finished_run``'s plan, and the module directory the loop's rig gives it.
SUBTASK = "s1"
MODULE = f"modules/{SUBTASK}"
#: The loop's own tests, whose rig drives a run to its end over stand-ins.
ORCHESTRATOR_TESTS = Path(__file__).resolve().parent / "unit" / "orchestrator"


def plant_drawing(run_dir: Path, *, part_record: bool = True) -> Path:
    """The plate's drawing in ``run_dir``'s drawings folder; returns the part's folder."""
    folder = run_dir / FOLDER / PART
    folder.mkdir(parents=True)
    for name in FILES:
        if part_record or name != "plate.result.json":
            shutil.copyfile(FIXTURE / name, folder / name)
    return folder


def finished_run(run_dir: Path, *subtasks: str) -> Path:
    """A run the real loop drove to its end at ``run_dir``, each subtask's module merged.

    Over stand-in sessions and no model. The run is over, so its queue lists a drawing's release
    item; the stand-in merger keeps no tree, so the merged modules hold what ``plant_part`` puts.
    """
    if str(ORCHESTRATOR_TESTS) not in sys.path:
        sys.path.insert(0, str(ORCHESTRATOR_TESTS))
    from loop_fakes import FakeDispatcher, Rig, plan

    run_dir.mkdir(parents=True)
    loop = Rig(run_dir, dispatcher=FakeDispatcher(trajectories=run_dir / "sessions")).open()
    loop.start(plan(*(subtasks or (SUBTASK,))))
    ended = loop.run()
    loop.close()
    assert ended.kind == "done", ended
    return run_dir


def merged_modules(run_dir: Path) -> list[str]:
    """The module directories of the subtasks the run's event log merged, in the plan's order."""
    planned: dict[str, str] = {}
    merged: set[str] = set()
    for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event["kind"] == "subtask_planned":
            planned[event["subtask_id"]] = event["module_dir"]
        elif event["kind"] == "merged":
            merged.add(event["subtask_id"])
    return [module for subtask, module in planned.items() if subtask in merged]


def plant_part(run_dir: Path, module: str = MODULE) -> Path:
    """The plate's record in the merged module ``module`` of ``run_dir``; returns the record."""
    folder = run_dir.joinpath(*MERGED, *module.split("/"))
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURE / "plate.result.json", folder / "plate.result.json")
    return folder / "plate.result.json"


def move_hash(part_record: Path, to: str = "sha256:" + "ab" * 32) -> str:
    """Change the geometry hash in the part's record at ``part_record``, as a changed part has."""

    def moved(part: dict[str, Any]) -> None:
        part["geometry_hash"] = to

    edit_json(part_record, moved)
    return to


def raise_release(run_dir: Path) -> QueueItem:
    """List the release item of the plate's drawing, as it lies now, in the run's queue."""
    return drawing_release.list_item(run_dir, run_dir / FOLDER / PART / "plate.drawing.json")


def decide(
    run_dir: Path, item: QueueItem, verb: Literal["approve", "reject"], note: str | None = None
) -> None:
    """A person's decision on ``item`` through the queue's own decision function."""
    record_decision(
        run_dir,
        item.item_id,
        person=PersonDecision(verb=verb, note=note),
        resolved_by="operator",
        shown=ShownItem(item_sha256=read_queue(run_dir).digests[item.item_id], trajectories=()),
    )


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


def write_release(
    folder: Path,
    *,
    item: str = "run-1-DRAWING-plate-0123456789abcdef",
    record: str | None = None,
) -> Path:
    """A release file beside the drawing that no queue wrote, in the release command's layout.

    It claims an approve of ``record`` (by default the drawing's record as it lies now) on the
    item ``item``: what whoever can write the folder can write. Built here field by field, not
    by the release command, which refuses to write one the queue does not bear out.
    """
    data = (folder / "plate.drawing.json").read_bytes()
    drawn = json.loads(data)
    path = folder / "plate.release.json"
    told = {
        "schema": 1,
        "kind": "drawing_release",
        "copy_of": "a copy of what the run's approval queue holds",
        "part": drawn["part"],
        "geometry_hash": drawn["geometry_hash"],
        "record": {
            "file": "plate.drawing.json",
            "sha256": hashlib.sha256(data).hexdigest() if record is None else record,
            "size": {"value": len(data), "unit": "byte"},
        },
        "item": {"item_id": item, "item_sha256": "5e" * 32},
        "decision": {
            "verb": "approve",
            "resolved_by": "nobody",
            "decided": "2026-11-30T12:00:00.000000Z",
            "shown_sha256": "5e" * 32,
            "note": None,
        },
    }
    path.write_text(json.dumps(told, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


#: The runs of the browser tests that get a drawing, and what each one's drawing is. The first
#: two are runs that merged their module, so the part lies in it; the third never merged one, so
#: nothing says what its part is now, which its row does not ask.
E2E_AS_MADE = "drive-off"
E2E_STALE = "drive-observe"
E2E_FORGED_RELEASE = "drive-on"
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

    As made; with the part changed in the run's merged module after the drawing was made, so it
    reads stale; with a release file the queue holds no approval for; and four whose SVG holds a
    script, an event handler, a link out and foreign content. Each run gets a ``drawings``
    folder, which no other screen reads, and the first two the plate's record in the first
    module the run merged, an untracked file of its integration tree.
    """
    for run in (E2E_AS_MADE, E2E_STALE):
        plant_drawing(runs / run)
        merged = merged_modules(runs / run)
        assert merged, f"{run} merged no module, so its part lies nowhere"
        now = plant_part(runs / run, merged[0])
        if run == E2E_STALE:
            move_hash(now)
    write_release(plant_drawing(runs / E2E_FORGED_RELEASE))
    svg = (FIXTURE / "plate.svg").read_bytes().rstrip()
    assert svg.endswith(b"</svg>")
    for run, inserted in E2E_HOSTILE.items():
        reseal_svg(plant_drawing(runs / run), svg[: -len(b"</svg>")] + inserted + b"\n</svg>\n")
