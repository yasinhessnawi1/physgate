"""A real STEP file becomes the same GLB file twice on the CAD kernel, readable by the screen.

The chassis fixture's plate (110 by 60 by 3 mm with four holes) is made on a provisioned tool
environment exactly as a part script makes it, put in a run's drawings folder, and converted by
the command as a person runs it; then converted again from a fresh copy. The two GLB files are
the same bytes, the screen's reader reads one part with its triangles, and the record names the
STEP file's bytes and the deflection kept.

``PHYSGATE_TOOL_ENVIRONMENT`` names the provisioned environment; without it this row is skipped
(provisioning one needs the network, which the drawings' own kernel rows do once).
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

import pytest

from physgate.build.drawings.kernel import example_part, run_script
from physgate.build.models3d.convert import main
from physgate.build.models3d.glb import read_glb
from physgate.build.models3d.record import read_record

pytestmark = pytest.mark.integration

NAMED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")


@pytest.mark.skipif(not NAMED, reason="PHYSGATE_TOOL_ENVIRONMENT names no tool environment")
def test_the_plate_becomes_the_same_glb_twice_and_the_screen_reads_it(tmp_path: Path) -> None:
    tree = Path(NAMED)
    module = tmp_path / "module"
    example_part(tree, module, 110.0)
    step = module / "exports" / "plate.step"
    glbs = []
    for name in ("first", "second"):
        run_dir = tmp_path / name
        folder = run_dir / "drawings" / "plate"
        folder.mkdir(parents=True)
        (run_dir / "run.json").write_text("{}\n")
        shutil.copyfile(step, folder / "plate.step")
        assert main([str(run_dir), "--tool-environment", str(tree)]) == 0
        glbs.append((folder / "plate.glb").read_bytes())
        record = read_record((folder / "plate.glb.json").read_bytes())
        assert record.step.sha256 == hashlib.sha256(step.read_bytes()).hexdigest()
        assert record.tessellation.linear_deflection.value == 0.02
    assert glbs[0] == glbs[1]
    facts = read_glb(glbs[0])
    # One part, under whatever name the STEP file's product carries (the helper writes none).
    assert len(facts.parts) == 1
    assert facts.triangles > 12


#: A sphere a metre across, written as a STEP file by the kernel itself.
SPHERE = """
import json, sys
from build123d import Sphere, export_step
export_step(Sphere(float(sys.argv[3])), sys.argv[2])
print("SPHERE " + json.dumps({}))
"""


@pytest.mark.skipif(not NAMED, reason="PHYSGATE_TOOL_ENVIRONMENT names no tool environment")
def test_a_part_a_metre_across_is_meshed_to_its_size_not_to_a_bracket_s(tmp_path: Path) -> None:
    """Meshed to 0.02 mm, a sphere's triangles grow with its area: its first rung is its size's."""
    tree = Path(NAMED)
    run_dir = tmp_path / "run"
    folder = run_dir / "drawings" / "ball"
    folder.mkdir(parents=True)
    (run_dir / "run.json").write_text("{}\n")
    run_script(tree, SPHERE, "SPHERE", str(folder / "ball.step"), "500.0")
    assert main([str(run_dir), "--tool-environment", str(tree)]) == 0
    record = read_record((folder / "ball.glb.json").read_bytes())
    # The diagonal of a 1000 mm sphere's box is about 1732 mm, so the first rung is 0.17 mm.
    assert record.tessellation.linear_deflection.value == pytest.approx(0.1732, abs=0.001)
    assert record.tessellation.tried == ()
