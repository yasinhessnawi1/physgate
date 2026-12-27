"""A shape's mass counts every solid it holds, however deep, and a buried part has no gap.

A small script is run on a provisioned tool environment's interpreter with the helpers of this
checkout. It builds shapes whose volumes and gaps are known in closed form: an assembly that
holds other assemblies, which must weigh what its solids weigh; one part wholly inside the
material of another, whose gap is nothing; and one inside a cavity, whose gap is the distance
to the cavity's wall. A flat shape has no solid, and gets no mass.

``PHYSGATE_TOOL_ENVIRONMENT`` names a provisioned environment (``toolenv/provision.py``).
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from design_fixtures import quiet_environment

pytestmark = pytest.mark.integration

HELPERS = Path(__file__).resolve().parents[3] / "toolenv" / "helpers"
NAMED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
needs_env = pytest.mark.skipif(not NAMED, reason="no provisioned tool environment named")

SCRIPT = """
import json, sys
sys.path.insert(0, sys.argv[1])
import geometry
from build123d import Box, Compound, Face, Pos, export_step, import_step

RHO = {"value": 1000, "unit": "kg/m**3"}

def mass(shape):
    try:
        found = geometry.geometry_result("part", shape, density=RHO, density_source="stated")
    except geometry.HelperRefusedError as refused:
        return {"refused": str(refused)}
    values = found["values"]
    return {"mass": values["mass"]["value"], "volume": values["volume"]["value"],
            "hash": found["geometry_hash"], "inertia": values["inertia"]["value"]}

def gap(first, second):
    pair = geometry.pair_result(["one", "two"], first, second)["values"]
    alone = geometry.clearance(first, second)["clearance"]["value"]
    assert alone == pair["clearance"]["value"]
    return alone

def boxes():
    return Box(10, 10, 10), Pos(30, 0, 0) * Box(10, 10, 20), Pos(60, 0, 0) * Box(10, 10, 30)

a, b, c = boxes()
two_deep = Compound(children=[Compound(children=[a, b]), Compound(children=[c])])
a, b, c = boxes()
beside = Compound(children=[a, Compound(children=[b, Compound(children=[c])])])
a, b, c = boxes()
flat = Compound(children=[a, b, c])
export_step(two_deep, "nested.step")
housing = Box(40, 40, 20) - Box(20, 20, 10)
small = Box(6, 6, 4)
print(json.dumps({
    "two_deep": mass(two_deep), "beside": mass(beside), "flat": mass(flat),
    "read_back": mass(import_step("nested.step")), "one": mass(Box(10, 10, 10)),
    "twice": mass(Compound([Box(10, 10, 10).solid()] * 2)),
    "sheet": mass(Face.make_rect(10, 10)),
    "buried": gap(small, Box(40, 40, 20)), "holding": gap(Box(40, 40, 20), small),
    "buried_deep": gap(Compound(children=[Compound(children=[Box(6, 6, 4)])]), Box(40, 40, 20)),
    "one_of_many": gap(
        Compound(children=[Pos(90, 0, 0) * Box(2, 2, 2), Box(6, 6, 4)]),
        Compound(children=[Pos(0, 90, 0) * Box(2, 2, 2), Box(40, 40, 20)]),
    ),
    "in_wall": gap(Pos(15, 0, 0) * Box(2, 2, 2), housing),
    "in_cavity": gap(small, housing), "apart": gap(small, Pos(20, 0, 0) * Box(6, 6, 4)),
}))
"""


@pytest.fixture(scope="module")
def told(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("shapes")
    (root / "home").mkdir()
    done = subprocess.run(
        [str(Path(NAMED) / "venv" / "bin" / "python"), "-B", "-I", "-c", SCRIPT, str(HELPERS)],
        cwd=root,
        env=quiet_environment(root / "home"),
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    found = json.loads(done.stdout.splitlines()[-1])
    assert isinstance(found, dict)
    return found


@needs_env
@pytest.mark.parametrize("shape", ["flat", "two_deep", "beside", "read_back"])
def test_an_assembly_weighs_the_sum_of_its_solids_however_deep_they_lie(
    told: dict[str, Any], shape: str
) -> None:
    # Three boxes of 1000, 2000 and 3000 mm3 at 1000 kg/m3: one, two and three grams.
    assert told[shape]["volume"] == pytest.approx(6e-6, rel=1e-9)
    assert told[shape]["mass"] == pytest.approx(6e-3, rel=1e-9)
    # One shape, however it is grouped: one hash, and the inertia that belongs to that mass.
    assert told[shape]["hash"] == told["flat"]["hash"]
    for row, wanted in zip(told[shape]["inertia"], told["flat"]["inertia"], strict=True):
        assert row == pytest.approx(wanted, rel=1e-9, abs=1e-15)


@needs_env
def test_one_solid_put_in_twice_counts_twice(told: dict[str, Any]) -> None:
    # Two wheels not yet moved to their places still weigh two wheels.
    assert told["twice"]["mass"] == pytest.approx(2e-3, rel=1e-9)


@needs_env
def test_a_shape_that_holds_no_solid_is_given_no_mass(told: dict[str, Any]) -> None:
    assert told["one"]["mass"] == pytest.approx(1e-3, rel=1e-9)
    assert "no solid" in told["sheet"].get("refused", ""), told["sheet"]


@needs_env
def test_a_part_inside_another_s_material_has_no_gap_and_one_in_a_cavity_has_its_own(
    told: dict[str, Any],
) -> None:
    for buried in ("buried", "holding", "buried_deep", "one_of_many", "in_wall"):
        assert told[buried] == 0.0, buried
    # 20 x 20 x 10 mm of room round a block of 6 x 6 x 4 mm: 3 mm above and below it.
    assert told["in_cavity"] == pytest.approx(3e-3, rel=1e-9)
    assert told["apart"] == pytest.approx(14e-3, rel=1e-9)
