"""A finished run holding the chassis fixture's module, placed as a run holds a merged module.

No run has produced a part yet, so the rows are built against this: a run directory with an
event log that plans the mechanical module ``modules/chassis`` and merges it, and the module in
the run's integration worktree with the committed plate's record and a STEP file the record
names. The kernel is a stand-in whose interpreter prints a projection: the committed plate's,
or the same lines told as a longer plate's, so a row can change the part and make its drawing
again with no kernel.
"""

from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path
from typing import Any

from drawing_helpers import FIXTURE, LAYOUT_2, PLATE_HASH

MODULE = "modules/chassis"
#: The hash the rows give the plate once it is made longer.
LONGER_HASH = "sha256:" + "1" * 64
RUN_ID = "run-1"


def line(seq: int, kind: str, **fields: Any) -> dict[str, Any]:  # noqa: ANN401 - an event's fields
    """One line of a run's event log."""
    head = {"seq": seq, "ts": "2026-11-30T12:00:00.000000Z", "run_id": RUN_ID, "gate_mode": "on"}
    return {**head, "kind": kind, **fields}


def planned(seq: int, subtask: str, role: str, module: str) -> dict[str, Any]:
    """A ``subtask_planned`` line."""
    spec = f".physgate/specs/{subtask}.md"
    return line(
        seq, "subtask_planned", subtask_id=subtask, spec_path=spec, assigned_role=role,
        module_dir=module,
    )  # fmt: skip


def merged(seq: int, subtask: str) -> dict[str, Any]:
    """A ``merged`` line."""
    return line(
        seq, "merged", subtask_id=subtask, attempt=1, attempt_commit="a" * 40,
        merge_commit="b" * 40,
    )  # fmt: skip


def tree_digests(root: Path) -> dict[str, str]:
    """Every file under ``root`` by its path and sha256."""
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def _step(length_mm: float) -> bytes:
    """What stands for a part's STEP file: the same bytes for every part of one length."""
    return f"ISO-10303-21; a part at {length_mm:g} mm\n".encode()


class FixtureRun:
    """A run that planned and merged the chassis module, and a stand-in for the kernel."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.run = root / "run"
        self.integration = self.run / "worktrees" / "_integration"
        self.module = self.integration / MODULE
        (self.module / "exports").mkdir(parents=True)
        (self.run / "store").mkdir()
        (self.run / "run.json").write_text("{}\n", encoding="utf-8")
        self.lines: list[dict[str, Any]] = [
            line(0, "run_started", config_sha256="0" * 64),
            planned(1, "s1", "mechanical", MODULE),
            merged(2, "s1"),
        ]
        self.write_log()
        self.tree = root / "stand-in-tree"
        (self.tree / "venv" / "bin").mkdir(parents=True)
        (self.tree / "helpers").mkdir()
        (self.tree / "provisioned.json").write_text("{}\n", encoding="utf-8")
        (self.tree / "helpers" / "geometry.py").write_text("", encoding="utf-8")
        self.said = self.tree / "said.txt"
        interpreter = self.tree / "venv" / "bin" / "python"
        # ``-I -c SCRIPT HELPERS`` and then the script's own arguments: with the three the
        # script that writes the STEP file with manufacturing information takes, the plate's
        # committed file is put where that script would write it.
        interpreter.write_text(
            "#!/bin/sh\n"
            f"[ $# -eq 7 ] && /bin/cp '{LAYOUT_2 / 'plate.pmi.step'}' \"$6\"\n"
            f"exec /bin/cat '{self.said}'\n",
            encoding="utf-8",
        )
        interpreter.chmod(interpreter.stat().st_mode | stat.S_IXUSR)
        self.plate()

    def lists_components(self, *listed: tuple[str, str]) -> None:
        """The plan's components, each its node and its domain, on the run's decomposition line."""
        components = [{"node": node, "domain": domain} for node, domain in listed]
        self.lines.insert(1, line(1, "decomposed", components=components))
        self.write_log()

    @property
    def drawings(self) -> Path:
        return self.run / "drawings"

    def write_log(self, *, torn: bytes = b"") -> None:
        text = b"".join(
            json.dumps(one, separators=(",", ":")).encode() + b"\n" for one in self.lines
        )
        (self.run / "events.jsonl").write_bytes(text + torn)

    def part(
        self, name: str, geometry_hash: str, *, length_mm: float = 110.0, module: Path | None = None
    ) -> Path:
        """Write a part's record and a STEP file it names into the module; the record's path."""
        folder = self.module if module is None else module
        (folder / "exports").mkdir(parents=True, exist_ok=True)
        step = _step(length_mm)
        (folder / "exports" / f"{name}.step").write_bytes(step)
        record = json.loads((FIXTURE / "plate.result.json").read_text(encoding="utf-8"))
        record["part"] = name
        record["geometry_hash"] = geometry_hash
        box = record["values"]["bounding_box"]
        box["low_corner"]["value"][0] = -length_mm / 2000.0
        box["high_corner"]["value"][0] = length_mm / 2000.0
        record["exports"] = [
            {
                "file": f"exports/{name}.step",
                "size": {"value": len(step), "unit": "byte"},
                "sha256": hashlib.sha256(step).hexdigest(),
            }
        ]
        path = folder / f"{name}.result.json"
        path.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        # The role's declaration of the part's holes: none has a function a fit serves.
        (folder / f"{name}.fits.json").write_text('{"holes": [], "schema": 1}\n', encoding="utf-8")
        return path

    def says(self, geometry_hash: str, length_mm: float) -> None:
        """What the stand-in kernel prints next: the plate's answers, told as of this shape.

        Its projection, its faces as read back and what the script that writes its STEP file
        with manufacturing information said, each with this shape's hash and length; the faces
        as read from the STEP file :meth:`part` writes at this length, under whatever name.
        """
        low, high = -length_mm / 2.0, length_mm / 2.0
        told = json.loads((LAYOUT_2 / "plate.projection.json").read_text(encoding="utf-8"))
        told["geometry_hash"] = geometry_hash
        told["box_mm"][0], told["box_mm"][3] = low, high
        faces = json.loads((LAYOUT_2 / "plate.features.json").read_text(encoding="utf-8"))
        faces["geometry_hash"] = geometry_hash
        faces["box_mm"][0], faces["box_mm"][3] = low, high
        faces["step_sha256"] = hashlib.sha256(_step(length_mm)).hexdigest()
        model = json.loads((LAYOUT_2 / "plate.pmi.said.json").read_text(encoding="utf-8"))
        model["read"]["geometry_hash"] = geometry_hash
        self.said.write_text(
            "PROJECTION "
            + json.dumps(told)
            + "\nFEATURES "
            + json.dumps(faces)
            + "\nPMI "
            + json.dumps(model)
            + "\n",
            encoding="utf-8",
        )

    def plate(self) -> Path:
        """The plate as the chassis fixture has it, 110 mm long."""
        self.says(PLATE_HASH, 110.0)
        return self.part("plate", PLATE_HASH)

    def longer_plate(self) -> Path:
        """The plate with one dimension changed: 120 mm long, so another geometry hash."""
        self.says(LONGER_HASH, 120.0)
        return self.part("plate", LONGER_HASH, length_mm=120.0)

    def argv(self, *more: str) -> list[str]:
        """``physgate drawing run`` on this run with the stand-in kernel."""
        return ["drawing", "run", str(self.run), "--tool-environment", str(self.tree), *more]

    def index(self) -> dict[str, Any]:
        held: dict[str, Any] = json.loads(
            (self.drawings / "drawings.json").read_text(encoding="utf-8")
        )
        return held

    def record(self) -> dict[str, Any]:
        """The plate's drawing record as it lies in its folder."""
        path = self.drawings / "plate" / "plate.drawing.json"
        held: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return held

    def record_sha256(self) -> str:
        path = self.drawings / "plate" / "plate.drawing.json"
        return hashlib.sha256(path.read_bytes()).hexdigest()
