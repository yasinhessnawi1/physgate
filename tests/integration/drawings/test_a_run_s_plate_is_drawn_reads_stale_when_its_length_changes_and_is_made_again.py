"""A run's part drawn by the real kernel, changed, read stale one scan later, and made again.

The chassis fixture's plate is written by the tool environment's own geometry helper into the
module of a finished run, placed as a run holds a merged module (no run has produced a part
yet). ``physgate drawing run`` draws it; the plate is then made 10 mm longer by the same helper,
so its record holds another geometry hash; the next scan reads the drawing stale and names both
hashes; ``physgate drawing run`` makes it again with the new hash and other bytes, and keeps the
older drawing whole. Neither the module nor the tool environment is changed by any of it.

A shape with a blend gets no geometry hash from the helper, so no record: its STEP file among
the module's exports is listed as not drawn, and so is a record written for it by hand, with
the kernel's own refusal, while the plate is still drawn.

``PHYSGATE_TOOL_ENVIRONMENT`` names a provisioned environment (``toolenv/provision.py``).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
from design_fixtures import GEOMETRY_HASH

from physgate.build.drawings.check import EXIT_FAILS, EXIT_PASSES, EXIT_STALE
from physgate.build.drawings.kernel import run_script
from physgate.cli import main
from physgate.toolenv.manifest import scan

NAMED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not NAMED, reason="PHYSGATE_TOOL_ENVIRONMENT names no tool environment"),
]

MODULE = "modules/chassis"
#: A box with every edge rounded, so its corners are parts of spheres: a blend, which the
#: helper does not hash.
FILLETED = """
import json, sys
sys.path.insert(0, sys.argv[1])
module = sys.argv[2]
import geometry
from build123d import Box, BuildPart, fillet
with BuildPart() as built:
    Box(40, 30, 10)
    fillet(built.edges(), radius=2)
exports = geometry.export(built.part, module, "filleted")
try:
    geometry.geometry_hash(built.part)
    hashed = True
except Exception:
    hashed = False
print("FILLETED " + json.dumps({"exports": exports, "hashed": hashed}))
"""


def _line(seq: int, kind: str, **fields: Any) -> bytes:  # noqa: ANN401 - an event's fields
    head = {"seq": seq, "ts": "2026-11-30T12:00:00.000000Z", "run_id": "run-1", "gate_mode": "on"}
    return json.dumps({**head, "kind": kind, **fields}, separators=(",", ":")).encode() + b"\n"


def _digests(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


class Run:
    """A finished run whose one merged module holds the plate, written by the real helper."""

    def __init__(self, root: Path) -> None:
        self.env = Path(NAMED)
        self.dir = root / "run"
        self.module = self.dir / "worktrees" / "_integration" / MODULE
        self.module.mkdir(parents=True)
        (self.dir / "events.jsonl").write_bytes(
            _line(0, "run_started", config_sha256="0" * 64)
            + _line(
                1,
                "subtask_planned",
                subtask_id="s1",
                spec_path=".physgate/specs/s1.md",
                assigned_role="mechanical",
                module_dir=MODULE,
            )
            + _line(
                2,
                "merged",
                subtask_id="s1",
                attempt=1,
                attempt_commit="a" * 40,
                merge_commit="b" * 40,
            )  # fmt: skip
        )
        self.plate()

    def plate(self, length: str = "110") -> None:
        argv = ["drawing", "example-part", str(self.module), "--length", length]
        assert main([*argv, "--tool-environment", str(self.env)]) == EXIT_PASSES

    def draw(self) -> int:
        return main(["drawing", "run", str(self.dir), "--tool-environment", str(self.env)])

    def scan(self, capsys: pytest.CaptureFixture[str]) -> tuple[int, Any]:
        capsys.readouterr()
        status = main(["drawing", "run", "stale", str(self.dir), "--json"])
        return status, json.loads(capsys.readouterr().out)

    def record(self) -> tuple[dict[str, Any], str]:
        data = (self.dir / "drawings" / "plate" / "plate.drawing.json").read_bytes()
        return json.loads(data), hashlib.sha256(data).hexdigest()


def test_the_plate_is_drawn_reads_stale_one_scan_after_its_length_changes_and_is_made_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = Run(tmp_path)
    environment = scan([run.env])
    module = _digests(run.module)

    assert run.draw() == EXIT_PASSES
    first, first_sha = run.record()
    assert first["geometry_hash"] == GEOMETRY_HASH["plate"]
    assert _digests(run.module) == module
    status, told = run.scan(capsys)
    assert status == EXIT_PASSES and told["parts"][0]["state"] == "current"
    older = _digests(run.dir / "drawings" / "plate")

    # The injected change: one dimension of the part.
    run.plate("120")
    longer = json.loads((run.module / "plate.result.json").read_text())["geometry_hash"]
    assert longer != first["geometry_hash"]
    module = _digests(run.module)

    # One step later: the scan.
    status, told = run.scan(capsys)
    assert status == EXIT_STALE
    [row] = told["parts"]
    assert (row["state"], row["drawn_from"], row["now"]) == (
        "stale",
        first["geometry_hash"],
        longer,
    )
    assert first["geometry_hash"] in row["message"] and longer in row["message"]

    # Made again: a new hash, a new record, and the older drawing kept whole.
    assert run.draw() == EXIT_PASSES
    assert "plate: made again" in capsys.readouterr().out
    again, again_sha = run.record()
    assert again["geometry_hash"] == longer and again_sha != first_sha
    assert again["overall"]["length_x"] == {"value": 120.0, "unit": "mm"}
    kept = run.dir / "drawings" / "_superseded" / f"plate.{first_sha[:16]}"
    assert _digests(kept) == older
    status, told = run.scan(capsys)
    assert status == EXIT_PASSES and told["older_drawings_kept"] == 1
    assert _digests(run.module) == module
    assert scan([run.env]) == environment


def test_a_drawing_made_twice_from_the_same_plate_is_the_same_bytes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = Run(tmp_path)
    assert run.draw() == EXIT_PASSES
    first = _digests(run.dir / "drawings")
    assert run.draw() == EXIT_PASSES
    assert "plate: unchanged" in capsys.readouterr().out
    assert _digests(run.dir / "drawings") == first


def test_a_shape_with_a_blend_is_listed_as_not_drawn_and_the_plate_is_still_drawn(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = Run(tmp_path)
    told = run_script(run.env, FILLETED, "FILLETED", str(run.module))
    assert told["hashed"] is False

    # As a role's script leaves it: exported, and no record, since the helper gave no hash.
    assert run.draw() == EXIT_FAILS
    capsys.readouterr()
    index = json.loads((run.dir / "drawings" / "drawings.json").read_text())
    assert [made["part"] for made in index["drawings"]] == ["plate"]
    [left] = index["not_drawn"]
    assert left["file"] == "exports/filleted.step"
    assert "no part's record names this STEP file" in left["reason"]

    # With a record written for it by hand, the kernel's own refusal is the reason.
    step = next(e for e in told["exports"] if e["file"].endswith(".step"))
    record = json.loads((run.module / "plate.result.json").read_text())
    record.update(part="filleted", geometry_hash="sha256:" + "5" * 64, exports=[step])
    (run.module / "filleted.result.json").write_text(json.dumps(record))
    assert run.draw() == EXIT_FAILS
    capsys.readouterr()
    index = json.loads((run.dir / "drawings" / "drawings.json").read_text())
    assert [made["part"] for made in index["drawings"]] == ["plate"]
    [left] = index["not_drawn"]
    assert left["part"] == "filleted" and "the kernel's script failed" in left["reason"]
    assert not (run.dir / "drawings" / "filleted").exists()
