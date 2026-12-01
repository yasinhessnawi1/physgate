"""A sensor bracket as a part script builds it, and what its role declares of its holes.

Text only: nothing here needs a kernel. The bracket is a flat plate, 46 by 22 by 1.5 mm, with
three 3.4 mm clearance holes for M3 screws and one 4.0 mm locating hole for a pin: the kind of
part a run's mechanical role makes. A row that has a provisioned tool environment hands
:data:`BUILD` to its interpreter, which builds the plate, exports it and writes its record with
the environment's own geometry helper; ``bracket_drawing`` beside this file holds the drawing
``physgate drawing make`` then made of it there, with the record and the declaration.
"""

from __future__ import annotations

from typing import Any

PART = "bracket"
LENGTH_MM = 46.0
#: Each hole as built: x and y of its axis from the plate's middle, and its diameter, in mm.
HOLES = ((-18.5, 5.5, 3.4), (18.5, 5.5, 3.4), (-7.5, -5.5, 3.4), (7.5, -5.5, 4.0))
#: The M3 screw's largest diameter as the role declares it, and the locating hole's stated
#: position tolerance: the designer's statements, from no table.
SCREW_MM = 3.0
LOCATING_TOLERANCE_MM = 0.05

BUILD = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
module, length, holes = sys.argv[2], float(sys.argv[3]), json.loads(sys.argv[4])
import geometry, result_file
from build123d import Box, BuildPart, Cylinder, Locations, Mode

with BuildPart() as built:
    Box(length, 22.0, 1.5)
    for x, y, diameter in holes:
        with Locations((x, y, 0.0)):
            Cylinder(diameter / 2, 1.5, mode=Mode.SUBTRACT)
shape = built.part
exports = geometry.export(shape, module, "bracket")
result = geometry.geometry_result(
    "bracket", shape, density={"value": 2700, "unit": "kg/m**3"},
    density_source="aluminium alloy 6061-T6 at 2.70 g/cm**3, as its task states it",
    exports=exports)
result_file.write(os.path.join(module, "bracket.result.json"), result)
print("BRACKET " + json.dumps({"geometry_hash": result["geometry_hash"]}))
"""
MARKER = "BRACKET"


def _mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def declaration() -> dict[str, Any]:
    """The role's ``bracket.fits.json``: three screw clearance holes and one locating hole."""
    said: list[dict[str, Any]] = []
    for x, y, diameter in HOLES:
        hole: dict[str, Any] = {
            "diameter": _mm(diameter),
            "centre": {"value": [x, y, 0.0], "unit": "mm"},
        }
        if diameter == 4.0:  # noqa: PLR2004 - the one locating hole
            hole |= {
                "tag": "locating_clearance",
                "position_tolerance": _mm(LOCATING_TOLERANCE_MM),
            }
        else:
            hole |= {
                "tag": "screw_clearance",
                "fastener": {"diameter": _mm(SCREW_MM), "case": "floating"},
            }
        said.append(hole)
    return {"schema": 1, "holes": said}
