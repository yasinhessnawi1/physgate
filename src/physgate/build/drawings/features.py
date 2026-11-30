"""The datum and the holes of a part, read from its STEP file as the kernel reads it back.

A drawing's datum and hole positions are taken from the part's own geometry, never from what a
part script meant to build: the exported STEP file is read back by the CAD kernel on a
provisioned tool environment, and each face is reported as the kernel classifies it.

- :data:`FEATURES` is the script, run through :func:`~physgate.build.drawings.kernel.run_script`
  like every script of this package. It prints the hash of the shape it read (the geometry
  helper's ``geometry_hash``), the sha256 of the STEP file, the bounding box, the number of
  solids, every planar face (area, outward normal, centre of area), every cylindrical face
  (radius, axis, its two ends on the axis, how far round it goes, whether its material is
  outside it, whether each end opens into empty space) and the count of faces of any other kind.
  A shape the geometry helper gives no hash (it holds a kind of face or edge the helper does not
  describe) is still read: its hash is null and the helper's reason is beside it.
  Every number is rounded, a negative zero written as zero, and each list sorted, so the text
  does not depend on the order the kernel lists its faces in. It decides nothing: which face is
  the datum and what is a hole are rules, in :mod:`.check_features`, that run with no kernel.
- :func:`measure` runs it and holds the answer to its schema; :func:`text` is the answer as the
  file ``<part>.features.json`` beside a drawing's record, which is what the checker reads.
- :func:`datum_and_holes` turns the answer into the record's ``datum`` and ``holes``, every
  quantity a value with its unit. It is the rules of :mod:`.check_features` and nothing more, so
  given the script's answer it needs no kernel; a part no drawing is made from (a face that is
  neither a plane nor a whole cylinder, more than one solid, a hole not square to the datum) is
  refused with the reason.

**The seam with the fit lookup.** This module records geometry alone: each hole leaves here with
its name, diameter, position and axis, and with ``tag``, ``fit`` and ``position_tolerance``
null. What a hole is for, the fit that follows from it and the position tolerance's value are
the fit lookup's, keyed by the hole's name and diameter as given here; the features check holds
only that each hole carries a position tolerance referring to the record's datum.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from physgate.build.drawings.check_features import (
    ANGLE_DECIMALS,
    AREA_DECIMALS,
    DIRECTION_DECIMALS,
    LENGTH_DECIMALS,
    Features,
    FeaturesError,
    HoleFound,
    derive,
    features_file,
    parse_features,
    recorded_holes,
)
from physgate.build.drawings.kernel import run_script
from physgate.build.drawings.record import compact

if TYPE_CHECKING:
    from pathlib import Path

    from physgate.build.drawings.record import Datum, Hole

__all__ = [
    "FEATURES",
    "MARKER",
    "OPEN_PROBE_MM",
    "Features",
    "FeaturesError",
    "HoleFound",
    "datum_and_holes",
    "features_file",
    "found_holes",
    "measure",
    "not_dimensioned",
    "text",
]

#: The word the script's one line of answer starts with.
MARKER = "FEATURES"
#: How far past a cylinder's end, along its axis, the script looks for material, in millimetres.
OPEN_PROBE_MM = 0.01

FEATURES = """
import hashlib, json, sys
sys.path.insert(0, sys.argv[1])
step = sys.argv[2]
d_len, d_area, d_dir, d_ang = (int(a) for a in sys.argv[3:7])
probe = float(sys.argv[7])
import geometry
from build123d import CenterOf, GeomType, Vector, import_step
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepTools import BRepTools


def kept(number, decimals):
    held = round(float(number), decimals)
    return 0.0 if held == 0 else held


def lengths(vector):
    return [kept(vector.X, d_len), kept(vector.Y, d_len), kept(vector.Z, d_len)]


def directions(vector):
    return [kept(vector.X, d_dir), kept(vector.Y, d_dir), kept(vector.Z, d_dir)]


def in_material(solids, point):
    return any(solid.is_inside(point) for solid in solids)


def cylinder(face, solids):
    surface = BRepAdaptor_Surface(face.wrapped)
    held = surface.Cylinder()
    u_low, u_high, v_low, v_high = BRepTools.UVBounds_s(face.wrapped)
    place, way = held.Axis().Location(), held.Axis().Direction()
    origin = Vector(place.X(), place.Y(), place.Z())
    axis = Vector(way.X(), way.Y(), way.Z())
    start, end = origin + axis * v_low, origin + axis * v_high
    written = directions(axis)
    if next((c for c in written if c != 0), 1.0) < 0:
        axis, start, end = axis * -1, end, start
        written = directions(axis)
    on = surface.Value((u_low + u_high) / 2, (v_low + v_high) / 2)
    on = Vector(on.X(), on.Y(), on.Z())
    along = (on - start).dot(axis)
    outward = on - (start + axis * along)
    return {
        "radius_mm": kept(held.Radius(), d_len),
        "axis": written,
        "start_mm": lengths(start),
        "end_mm": lengths(end),
        "turn_rad": kept(u_high - u_low, d_ang),
        "inward": face.normal_at(on).dot(outward) < 0,
        "start_open": not in_material(solids, start - axis * probe),
        "end_open": not in_material(solids, end + axis * probe),
    }


def order(entry):
    return json.dumps(entry, sort_keys=True)


shape = import_step(step)
measured = geometry.measure(shape)
solids = list(shape.solids())
planes, cylinders, others = [], [], {}
for face in shape.faces():
    kind = face.geom_type
    if kind == GeomType.PLANE:
        centre = face.center(CenterOf.MASS)
        planes.append({
            "area_mm2": kept(face.area, d_area),
            "normal": directions(face.normal_at(centre)),
            "centre_mm": lengths(centre),
        })
    elif kind == GeomType.CYLINDER:
        cylinders.append(cylinder(face, solids))
    else:
        others[kind.name] = others.get(kind.name, 0) + 1
with open(step, "rb") as held:
    digest = hashlib.sha256(held.read()).hexdigest()
try:
    shape_hash, unhashed = geometry.hash_of(measured), None
except geometry.HelperRefusedError as refused:
    shape_hash, unhashed = None, str(refused)
told = {
    "kind": "features",
    "geometry_hash": shape_hash,
    "unhashed": unhashed,
    "step_sha256": digest,
    "box_mm": [kept(number, d_len) for number in measured["box"]],
    "solids": len(solids),
    "planes": sorted(planes, key=order),
    "cylinders": sorted(cylinders, key=order),
    "other_faces": [{"kind": kind, "count": others[kind]} for kind in sorted(others)],
    "libraries": geometry.library_versions(),
}
print("FEATURES " + json.dumps(told, sort_keys=True))
"""


def measure(tree: Path, step: Path) -> Features:
    """The faces of the shape in ``step`` as the kernel on ``tree`` reads them back.

    Raises:
        KernelError: as :func:`~physgate.build.drawings.kernel.run_script`.
        FeaturesError: the script answered with something this version does not read.
    """
    told = run_script(
        tree,
        FEATURES,
        MARKER,
        str(step.absolute()),
        str(LENGTH_DECIMALS),
        str(AREA_DECIMALS),
        str(DIRECTION_DECIMALS),
        str(ANGLE_DECIMALS),
        repr(OPEN_PROBE_MM),
    )
    return parse_features(told)


def text(features: Features) -> str:
    """The features as the file beside a drawing's record: sorted keys, one line, one line end."""
    return compact(features)


def found_holes(features: Features) -> tuple[HoleFound, ...]:
    """The part's holes as the geometry has them, with each one's depth and whether it is blind.

    Raises:
        FeaturesError: as :func:`datum_and_holes`.
    """
    return derive(features).holes


def not_dimensioned(features: Features) -> tuple[str, ...]:
    """What the part has that a drawing of its box and its holes gives no dimension.

    Raises:
        FeaturesError: as :func:`datum_and_holes`.
    """
    return derive(features).not_dimensioned


def datum_and_holes(features: Features) -> tuple[Datum, tuple[Hole, ...]]:
    """The record's ``datum`` and ``holes`` for a part's features: geometry alone.

    Each hole's ``tag``, ``fit`` and ``position_tolerance`` are null: they are the fit lookup's.

    Raises:
        FeaturesError: no drawing is made from this part, with the reason.
    """
    derived = derive(features)
    return derived.datum, recorded_holes(derived.holes)
