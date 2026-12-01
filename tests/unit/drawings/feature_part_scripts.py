"""The parts the committed features files are of, as the script that builds each on the kernel.

Text only: nothing here needs a kernel. A row that has a provisioned tool environment hands
:data:`BUILD` to its interpreter to build a part, export it and write its record with the
environment's own geometry helper, as a part script does; the features files in ``feature_parts``
are what the kernel then read back from each exported STEP file.

- ``offset_plate``: 90 by 50 by 8 mm, not symmetric in anything. Four holes of four diameters,
  placed so that no mirror and no swap of the two directions maps the set onto itself: two
  through holes (4 mm and 6.5 mm), a 5 mm hole 5 mm deep from below and a 3 mm hole 3 mm deep
  from above. The hole from below takes more of the lower face than the hole from above takes
  of the upper, so the upper face is the larger and the datum, with no tie.
- ``rounded_block``: 40 by 30 by 6 mm with one upright edge rounded to 2 mm: every face a plane
  but one, which is a quarter of a cylinder.
- ``countersunk_block``: 40 by 30 by 6 mm with a 4 mm through hole countersunk from above: one
  face is a cone.
- ``counterbored_plate``: 40 by 30 by 5 mm with a 3.4 mm through hole counterbored 6.5 mm wide
  and 2 mm deep from above: a stepped hole, two cylinders on one axis.
- ``notched_plate``: 40 by 30 by 3 mm with its low x, low y corner cut away 10 by 10 mm and a
  4 mm through hole: the corner of its box is not a point of the part.
- ``bossed_plate``: 40 by 30 by 3 mm with a boss 8 mm wide and 5 mm high on its upper face and
  a 4 mm through hole beside it.
"""

from __future__ import annotations

from typing import NamedTuple


class Cut(NamedTuple):
    """One hole of ``offset_plate`` as built: millimetres, from the box's low x, low y corner."""

    diameter: float
    x: float
    y: float
    cut: str
    depth: float


OFFSET_PLATE_HOLES = (
    Cut(4.0, 10.0, 8.0, "through", 8.0),
    Cut(5.0, 25.0, 38.0, "from below", 5.0),
    Cut(3.0, 60.0, 40.0, "from above", 3.0),
    Cut(6.5, 70.0, 12.0, "through", 8.0),
)
PARTS = (
    "offset_plate",
    "rounded_block",
    "countersunk_block",
    "counterbored_plate",
    "notched_plate",
    "bossed_plate",
)

BUILD = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
module, name = sys.argv[2], sys.argv[3]
import geometry, result_file
from build123d import Axis, Box, BuildPart, Cone, Cylinder, Locations, Mode, fillet


def offset_plate():
    length, width, thick = 90.0, 50.0, 8.0
    with BuildPart() as built:
        Box(length, width, thick)
        for diameter, x, y, depth, side in (
            (4.0, 10.0, 8.0, thick, 0),
            (5.0, 25.0, 38.0, 5.0, -1),
            (3.0, 60.0, 40.0, 3.0, 1),
            (6.5, 70.0, 12.0, thick, 0),
        ):
            z = side * (thick - depth) / 2
            with Locations((x - length / 2, y - width / 2, z)):
                Cylinder(diameter / 2, depth, mode=Mode.SUBTRACT)
    return built.part


def rounded_block():
    with BuildPart() as built:
        Box(40.0, 30.0, 6.0)
        upright = built.edges().filter_by(Axis.Z).sort_by(Axis.X)[-1]
        fillet(upright, 2.0)
    return built.part


def countersunk_block():
    with BuildPart() as built:
        Box(40.0, 30.0, 6.0)
        Cylinder(2.0, 6.0, mode=Mode.SUBTRACT)
        with Locations((0.0, 0.0, 2.0)):
            Cone(2.0, 4.0, 2.0, mode=Mode.SUBTRACT)
    return built.part


def counterbored_plate():
    with BuildPart() as built:
        Box(40.0, 30.0, 5.0)
        Cylinder(1.7, 5.0, mode=Mode.SUBTRACT)
        with Locations((0.0, 0.0, 1.5)):
            Cylinder(3.25, 2.0, mode=Mode.SUBTRACT)
    return built.part


def notched_plate():
    with BuildPart() as built:
        Box(40.0, 30.0, 3.0)
        with Locations((-15.0, -10.0, 0.0)):
            Box(10.0, 10.0, 3.0, mode=Mode.SUBTRACT)
        with Locations((8.0, 4.0, 0.0)):
            Cylinder(2.0, 3.0, mode=Mode.SUBTRACT)
    return built.part


def bossed_plate():
    with BuildPart() as built:
        Box(40.0, 30.0, 3.0)
        with Locations((-8.0, 0.0, 4.0)):
            Cylinder(4.0, 5.0)
        with Locations((10.0, 5.0, 0.0)):
            Cylinder(2.0, 3.0, mode=Mode.SUBTRACT)
    return built.part


shape = {"offset_plate": offset_plate, "rounded_block": rounded_block,
         "countersunk_block": countersunk_block, "counterbored_plate": counterbored_plate,
         "notched_plate": notched_plate, "bossed_plate": bossed_plate}[name]()
exports = geometry.export(shape, module, name)
try:
    result = geometry.geometry_result(
        name, shape, density={"value": 1240, "unit": "kg/m**3"},
        density_source="a figure for the fixture only", exports=exports)
except geometry.HelperRefusedError as refused:
    # The helper writes no record of a shape it gives no hash: the STEP file is all there is.
    print("BUILT " + json.dumps({"geometry_hash": None, "refused": str(refused)}))
else:
    result_file.write(os.path.join(module, name + ".result.json"), result)
    print("BUILT " + json.dumps({"geometry_hash": result["geometry_hash"]}))
"""
