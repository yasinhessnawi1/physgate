"""The STEP AP242 file with semantic PMI: the part's own STEP file read back, and annotated.

:func:`write_pmi` hands :data:`PMI_SCRIPT` to the tool environment's interpreter
(:func:`~physgate.build.drawings.kernel.run_script`). The script reads the part's STEP file back,
which is the geometry a drawing is made from, and refuses unless the shape it read hashes to the
part's ``geometry_hash``. It then finds the faces the drawing's datum and holes name, by
geometry, since a face has no name that survives a file:

- **the datum's face**: a planar face whose outward normal is the datum's, whose plane passes
  through the centre the datum gives, and whose area is the datum's. Where several fit (two
  equal pads in one plane), the one whose centre of area is that centre. None, or still several,
  is a refusal.
- **a hole's faces**: every cylindrical face with the hole's radius, seen from inside (its
  normal points at its axis), whose axis is along the hole's and passes through the hole's
  position. A hole cut by a slot is several such faces, and all of them are taken. None is a
  refusal, and so is a face that two holes claim.

On those faces it writes, through the kernel's own document of dimensions and tolerances and
its AP242 writer: datum ``A`` on the datum's face; for each hole a diameter with, where the hole
has a fit, the fit's class; and, where the hole has one, a position tolerance with a cylindrical
zone that refers to the datum. The header's time is fixed, so two writes give the same bytes.

**The kernel's fault with grades.** The kernel (OCCT 8.0) writes a tolerance grade as the
position of the grade in its own list plus one: IT7 leaves as ``'9'``, IT11 as ``'13'``; only
IT01 leaves right. Its reader is not at fault: it reads ``'7'`` as IT7. So before the file is
written the script follows each ``LIMITS_AND_FITS`` of the kernel's model to the face it is
about, finds the hole that face is, and sets the grade to that hole's, by name. Nothing is
computed from what the kernel wrote, so a kernel that writes the grade right is given the same
text again.

**What is checked before a file is placed.** The script reads its own file back with the
kernel's reader and says what it found, entity by entity, with the face each is on; here that is
held to the datum and the holes, grade included (:func:`read_back_problems`). Then the bytes are
given to the text scan the drawing checker runs (:func:`check_pmi.scan`). A file that either
reader disagrees with is not placed, and the disagreement is the refusal.

**What the file carries, and what it does not.** One datum, ``A``. Per hole: a
``DIMENSIONAL_SIZE`` named ``diameter`` with its nominal value, a ``LIMITS_AND_FITS`` with the
class of the fit (letter and grade, not the deviations), and a ``POSITION_TOLERANCE`` with its
value, a datum system naming ``A`` and a tolerance zone of the form ``cylindrical or circular``.
Each is tied to its face. Nothing else is asked of the kernel: no graphical presentation (no
annotation a viewer would draw), no other tolerance, no dimension between features, no
theoretically exact dimension for a hole's position (the position is the model's geometry), no
material condition, no surface texture. The kernel adds two entities of its own beside each
tolerance zone (``RUNOUT_ZONE_DEFINITION`` and ``RUNOUT_ZONE_ORIENTATION`` with a zero angle),
which say nothing of a position tolerance; and it reads the one datum back as one datum for each
tolerance that refers to it. The file has been read by the kernel that wrote it and by the text
scan, and by no other program; it is not validated against AP242's schema.

The names in the file (a size named ``diameter``, a nominal value named ``nominal value``, a fit
of a ``hole``, a zone of the form ``cylindrical or circular``) and the way a fit hangs on a size
are those of the CAx-IF recommended practices for PMI in AP242 (version 4.1, its section on the
tolerance class and its tables of size names and of tolerance zone forms). That document says a
grade is a symbol of ISO 286 and shows no text for one. The grade is written here as a bare
number, ``7`` for IT7, which is what the kernel's reader takes; whether another reader wants
``IT7`` is not established.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from physgate.build.drawings.check_pmi import (
    DIRECTION_AGREEMENT,
    FACE_AGREEMENT_MM,
    FILE_SCHEMA,
    VALUE_AGREEMENT_MM,
    expected_entities,
    hole_point,
    scan,
)
from physgate.build.drawings.kernel import run_script
from physgate.build.drawings.record import Pmi, PmiEntity, entry_of

if TYPE_CHECKING:
    from collections.abc import Sequence

    from physgate.build.drawings.record import Datum, Hole

#: The line the script answers on.
MARKER = "PMI"
#: The time written into the file's header, so that one machine repeats its bytes.
TIMESTAMP = "2000-01-01T00:00:00"
#: The schema the kernel's writer is asked for, and what it then names in the header.
WRITER_SCHEMA = "AP242DIS"
#: How near a face's area is to the datum's, in square millimetres.
AREA_AGREEMENT_MM2 = 0.01

PMI_SCRIPT = r"""
import io, json, sys
sys.path.insert(0, sys.argv[1])
step, out, spec = sys.argv[2], sys.argv[3], json.loads(sys.argv[4])
agreed = spec["agreement"]
LENGTH, AREA, TURN = agreed["length"], agreed["area"], agreed["direction"]


def answer(told):
    # The kernel prints to the same stream, in blocks: the line is started afresh.
    sys.stdout.write("\n" + spec["marker"] + " " + json.dumps(told, sort_keys=True) + "\n")
    sys.stdout.flush()
    sys.exit(0)


def refuse(why):
    answer({"refused": why})


import geometry
from build123d import Shape, import_step
from OCP import XCAFDimTolObjects as X
from OCP.APIHeaderSection import APIHeaderSection_MakeHeader
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepGProp import BRepGProp
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs
from OCP.StepAP242 import StepAP242_GeometricItemSpecificUsage
from OCP.StepGeom import StepGeom_CylindricalSurface
from OCP.StepRepr import StepRepr_CompositeShapeAspect, StepRepr_ShapeAspectRelationship
from OCP.StepShape import (
    StepShape_AdvancedFace, StepShape_LimitsAndFits, StepShape_PlusMinusTolerance)
from OCP.TCollection import TCollection_ExtendedString, TCollection_HAsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import (
    XCAFDoc_Datum, XCAFDoc_Dimension, XCAFDoc_DocumentTool, XCAFDoc_GeomTolerance)
from OCP.collections import Sequence_TDF_Label
from OCP.gp import gp_Pnt, gp_Vec


def minus(a, b):
    return [a[i] - b[i] for i in range(3)]


def dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def length(a):
    return dot(a, a) ** 0.5


def unit(a):
    return [c / length(a) for c in a]


def xyz(p):
    return [p.X(), p.Y(), p.Z()]


def described(face):
    # A face as it is matched: its kind, its area and centre of area, and for a plane its
    # outward normal, for a cylinder its axis, its radius and whether it is seen from inside.
    # The normal is taken from the surface's own derivatives at the middle of the face and
    # turned with the face's orientation, so no convention of the surface is relied on.
    surface = BRepAdaptor_Surface(face)
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    told = {"area": props.Mass(), "centre": xyz(props.CentreOfMass()), "kind": "other"}
    kind = surface.GetType()
    if kind not in (GeomAbs_Plane, GeomAbs_Cylinder):
        return told
    u = (surface.FirstUParameter() + surface.LastUParameter()) / 2
    v = (surface.FirstVParameter() + surface.LastVParameter()) / 2
    at, along_u, along_v = gp_Pnt(), gp_Vec(), gp_Vec()
    surface.D1(u, v, at, along_u, along_v)
    normal = unit(xyz(along_u.Crossed(along_v)))
    if face.Orientation() == TopAbs_REVERSED:
        normal = [-c for c in normal]
    if kind == GeomAbs_Plane:
        told.update(kind="plane", normal=normal, on=xyz(at))
    else:
        cylinder = surface.Cylinder()
        location, axis = xyz(cylinder.Axis().Location()), xyz(cylinder.Axis().Direction())
        offset = minus(xyz(at), location)
        radial = minus(offset, [dot(offset, axis) * c for c in axis])
        told.update(kind="cylinder", radius=cylinder.Radius(), location=location, axis=axis,
                    inside=dot(normal, radial) < 0)
    return told


def on_datum_plane(told):
    datum = spec["datum"]
    return (told["kind"] == "plane"
            and length(minus(told["normal"], unit(datum["normal"]))) <= TURN
            and abs(dot(minus(datum["centre"], told["on"]), unit(datum["normal"]))) <= LENGTH)


def is_datum(told):
    return on_datum_plane(told) and abs(told["area"] - spec["datum"]["area"]) <= AREA


def is_hole(told, hole):
    if told["kind"] != "cylinder" or not told["inside"]:
        return False
    offset = minus(hole["point"], told["location"])
    return (abs(2 * told["radius"] - hole["diameter"]) <= LENGTH
            and length(cross(told["axis"], unit(hole["axis"]))) <= TURN
            and length(cross(offset, told["axis"])) <= LENGTH)


def about(tolds):
    # What a set of faces is: the datum, one hole by its name, or nothing this drawing names.
    if tolds and all(is_datum(t) for t in tolds):
        return "datum"
    for hole in spec["holes"]:
        if tolds and all(is_hole(t, hole) for t in tolds):
            return hole["id"]
    return None


def faces_of(shape):
    found, explorer = [], TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = TopoDS.Face(explorer.Current())
        found.append((face, described(face)))
        explorer.Next()
    return found


def document():
    held = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    XCAFApp_Application.GetApplication_s().InitDocument(held)
    return held


def sequence(labels):
    held = Sequence_TDF_Label()
    for label in labels:
        held.Append(label)
    return held


def named(prefix, number):
    # The name of the kernel's enumeration value ``number``, without its prefix.
    for name in dir(X):
        if name.startswith(prefix + "_") and int(getattr(X, name)) == number:
            return name[len(prefix) + 1:]
    return str(number)


# --- the part's STEP file, read back ---------------------------------------------------------
imported = import_step(step)
found = geometry.geometry_hash(imported)
if found != spec["geometry_hash"]:
    refuse("the shape read back from the part's STEP file hashes to " + found
           + ", not to the part's " + spec["geometry_hash"])
shape = imported.wrapped
faces = faces_of(shape)

datum_faces = [face for face, told in faces if is_datum(told)]
if len(datum_faces) > 1:
    centred = [face for face, told in faces if is_datum(told)
               and length(minus(told["centre"], spec["datum"]["centre"])) <= LENGTH]
    if len(centred) != 1:
        refuse("%d faces of the part's STEP file fit the drawing's datum (its normal, its "
               "plane and its area), and its centre tells %d of them apart"
               % (len(datum_faces), len(centred)))
    datum_faces = centred
if not datum_faces:
    refuse("no planar face of the part's STEP file is the drawing's datum (its normal, its "
           "plane and its area)")

hole_faces, taken = {}, {}
for hole in spec["holes"]:
    mine = [k for k, (_, told) in enumerate(faces) if is_hole(told, hole)]
    if not mine:
        refuse("no cylindrical face of the part's STEP file is hole %s (its diameter, seen "
               "from inside, its axis through its position)" % hole["id"])
    for k in mine:
        if k in taken:
            refuse("one face of the part's STEP file is both hole %s and hole %s"
                   % (taken[k], hole["id"]))
        taken[k] = hole["id"]
    hole_faces[hole["id"]] = [faces[k][0] for k in mine]

# --- the kernel's document of dimensions and tolerances -------------------------------------
held = document()
shapes = XCAFDoc_DocumentTool.ShapeTool_s(held.Main())
gdt = XCAFDoc_DocumentTool.DimTolTool_s(held.Main())
top = shapes.AddShape(shape, False)
TDataStd_Name.Set_s(top, TCollection_ExtendedString(spec["part"]))


def label_of(face):
    label = shapes.AddSubShape(top, face)
    if label.IsNull():
        refuse("the kernel gave a face of the part no label to tie an entity to")
    return label


datum_label = gdt.AddDatum()
gdt.SetDatum(sequence([label_of(datum_faces[0])]), datum_label)
datum_object = X.XCAFDimTolObjects_DatumObject()
datum_object.SetName(TCollection_HAsciiString(spec["datum"]["letter"]))
datum_object.SetPosition(1)
XCAFDoc_Datum.Set_s(datum_label).SetObject(datum_object)

for hole in spec["holes"]:
    labels = [label_of(face) for face in hole_faces[hole["id"]]]
    size_label = gdt.AddDimension()
    if len(labels) == 1:
        gdt.SetDimension(labels[0], size_label)
    else:
        gdt.SetDimension(sequence(labels), Sequence_TDF_Label(), size_label)
    size = X.XCAFDimTolObjects_DimensionObject()
    size.SetType(X.XCAFDimTolObjects_DimensionType_Size_Diameter)
    size.SetValue(hole["diameter"])
    if hole["letter"] is not None:
        form = getattr(X, "XCAFDimTolObjects_DimensionFormVariance_" + hole["letter"], None)
        grade = getattr(X, "XCAFDimTolObjects_DimensionGrade_" + hole["grade"], None)
        if form is None or grade is None:
            refuse("the kernel has no fit class %s%s for hole %s"
                   % (hole["letter"], hole["grade"], hole["id"]))
        size.SetClassOfTolerance(True, form, grade)
    XCAFDoc_Dimension.Set_s(size_label).SetObject(size)
    if hole["tolerance"] is None:
        continue
    tolerance_label = gdt.AddGeomTolerance()
    if len(labels) == 1:
        gdt.SetGeomTolerance(labels[0], tolerance_label)
    else:
        gdt.SetGeomTolerance(sequence(labels), tolerance_label)
    tolerance = X.XCAFDimTolObjects_GeomToleranceObject()
    tolerance.SetType(X.XCAFDimTolObjects_GeomToleranceType_Position)
    tolerance.SetTypeOfValue(X.XCAFDimTolObjects_GeomToleranceTypeValue_Diameter)
    tolerance.SetValue(hole["tolerance"])
    XCAFDoc_GeomTolerance.Set_s(tolerance_label).SetObject(tolerance)
    gdt.SetDatumToGeomTol(datum_label, tolerance_label)

# --- the file --------------------------------------------------------------------------------
if not Interface_Static.SetCVal_s("write.step.schema", spec["schema"]):
    refuse("the kernel's writer does not know the schema " + spec["schema"])
writer = STEPCAFControl_Writer()
writer.SetDimTolMode(True)
writer.SetNameMode(True)
if not writer.Transfer(held, STEPControl_AsIs):
    refuse("the kernel's writer could not take the part with its dimensions and tolerances")
model = writer.ChangeWriter().Model()
# Kept in one list for as long as they are compared: an entity is known again by being the
# same object.
entities = [model.Value(k) for k in range(1, model.NbEntities() + 1)]
number = {id(entity): k for k, entity in enumerate(entities)}
tied = {}
for entity in entities:
    if isinstance(entity, StepAP242_GeometricItemSpecificUsage):
        aspect = number.get(id(entity.Definition().Value()))
        items = [entity.IdentifiedItemValue(k) for k in range(1, entity.NbIdentifiedItem() + 1)]
        tied.setdefault(aspect, []).extend(items)
members = {}
for entity in entities:
    if isinstance(entity, StepRepr_ShapeAspectRelationship) and isinstance(
            entity.RelatingShapeAspect(), StepRepr_CompositeShapeAspect):
        members.setdefault(number.get(id(entity.RelatingShapeAspect())), []).append(
            number.get(id(entity.RelatedShapeAspect())))


def written_hole(aspect):
    # The hole the shape aspect of the kernel's model is tied to, by its faces' cylinders.
    items = list(tied.get(aspect, []))
    for member in members.get(aspect, []):
        items += tied.get(member, [])
    tolds = []
    for item in items:
        surface = item.FaceGeometry() if isinstance(item, StepShape_AdvancedFace) else None
        if not isinstance(surface, StepGeom_CylindricalSurface):
            return None
        placed = surface.Position()
        axis = [0.0, 0.0, 1.0]
        if placed.HasAxis():
            axis = unit([placed.Axis().DirectionRatiosValue(k) for k in (1, 2, 3)])
        tolds.append({"kind": "cylinder", "radius": surface.Radius(), "axis": axis,
                      "location": [placed.Location().CoordinatesValue(k) for k in (1, 2, 3)],
                      "inside": not item.SameSense()})
    for hole in spec["holes"]:
        if tolds and all(is_hole(told, hole) for told in tolds):
            return hole
    return None


grades = []
for entity in entities:
    if not isinstance(entity, StepShape_PlusMinusTolerance):
        continue
    fit, size = entity.Range().Value(), entity.TolerancedDimension().Value()
    if not isinstance(fit, StepShape_LimitsAndFits):
        refuse("the kernel wrote a tolerance on a size that is not a fit class")
    hole = written_hole(number.get(id(size.AppliesTo())))
    if hole is None or hole["letter"] is None:
        refuse("the kernel wrote a fit class that is tied to no hole with a fit")
    wanted = hole["grade"][2:]
    grades.append({"hole": hole["id"], "kernel": fit.Grade().ToCString(), "written": wanted})
    fit.SetGrade(TCollection_HAsciiString(wanted))
if sorted(g["hole"] for g in grades) != sorted(
        h["id"] for h in spec["holes"] if h["letter"] is not None):
    refuse("the kernel did not write one fit class for each hole with a fit")

header = APIHeaderSection_MakeHeader(model)
header.SetTimeStamp(TCollection_HAsciiString(spec["timestamp"]))
header.SetName(TCollection_HAsciiString(spec["part"]))
if writer.Write(out) != IFSelect_RetDone:
    refuse("the kernel's writer could not write the file")

# --- the file read back by the kernel's own reader -------------------------------------------
again = document()
reader = STEPCAFControl_Reader()
reader.SetGDTMode(True)
reader.SetNameMode(True)
if reader.ReadFile(out) != IFSelect_RetDone or not reader.Transfer(again):
    refuse("the kernel's reader could not read the file it wrote")
read_shapes = XCAFDoc_DocumentTool.ShapeTool_s(again.Main())
read_gdt = XCAFDoc_DocumentTool.DimTolTool_s(again.Main())


def tied_faces(label):
    first, second = Sequence_TDF_Label(), Sequence_TDF_Label()
    read_gdt.GetRefShapeLabel_s(label, first, second)
    tolds = []
    for k in range(1, first.Length() + 1):
        found = read_shapes.GetShape_s(first.Value(k))
        tolds.append(described(TopoDS.Face(found)) if found.ShapeType() == TopAbs_FACE
                     else {"kind": "other"})
    return {"about": about(tolds), "faces": len(tolds), "second": second.Length()}


def dumped(held_object):
    stream = io.BytesIO()
    held_object.DumpJson(stream, -1)
    return json.loads("{" + stream.getvalue().decode("ascii") + "}")


def labels_of(fill):
    held_labels = Sequence_TDF_Label()
    fill(held_labels)
    return [held_labels.Value(k) for k in range(1, held_labels.Length() + 1)]


read = {"datums": [], "tolerances": [], "dimensions": []}
for label in labels_of(read_gdt.GetDatumLabels):
    told = tied_faces(label)
    told["letter"] = XCAFDoc_Datum.Set_s(label).GetObject().GetName().ToCString()
    read["datums"].append(told)
for label in labels_of(read_gdt.GetGeomToleranceLabels):
    held_object = XCAFDoc_GeomTolerance.Set_s(label).GetObject()
    told = tied_faces(label)
    referred = Sequence_TDF_Label()
    read_gdt.GetDatumWithObjectOfTolerLabels_s(label, referred)
    told.update(
        kind=named("XCAFDimTolObjects_GeomToleranceType", int(held_object.GetType())),
        zone=named("XCAFDimTolObjects_GeomToleranceTypeValue", int(held_object.GetTypeOfValue())),
        value=held_object.GetValue(),
        datums=[XCAFDoc_Datum.Set_s(referred.Value(k)).GetObject().GetName().ToCString()
                for k in range(1, referred.Length() + 1)])
    read["tolerances"].append(told)
for label in labels_of(read_gdt.GetDimensionLabels):
    said = dumped(XCAFDoc_Dimension.Set_s(label).GetObject())
    told = tied_faces(label)
    told.update(
        kind=named("XCAFDimTolObjects_DimensionType", said["Type"]), value=said["Value"],
        fitted=bool(XCAFDoc_Dimension.Set_s(label).GetObject().IsDimWithClassOfTolerance()),
        hole=bool(said["IsHole"]),
        letter=named("XCAFDimTolObjects_DimensionFormVariance", said["FormVariance"]),
        grade=named("XCAFDimTolObjects_DimensionGrade", said["Grade"]))
    read["dimensions"].append(told)
free = Sequence_TDF_Label()
read_shapes.GetFreeShapes(free)
read["shapes"] = free.Length()
read["geometry_hash"] = (
    geometry.geometry_hash(Shape.cast(read_shapes.GetShape_s(free.Value(1))))
    if free.Length() == 1 else None)

answer({"written": True, "grades": grades, "read": read,
        "libraries": geometry.library_versions()})
"""


class PmiError(RuntimeError):
    """A STEP file with PMI cannot be written for this drawing, in words."""


def file_name(part: str) -> str:
    """The name of a part's STEP file with PMI, beside its drawing's record."""
    return f"{part}.pmi.step"


def _spec(part: str, geometry_hash: str, datum: Datum, holes: Sequence[Hole]) -> dict[str, Any]:
    asked: list[dict[str, Any]] = []
    for hole in holes:
        fit, tolerance = hole.fit, hole.position_tolerance
        if fit is not None and not fit.letter.isupper():
            msg = (
                f"hole {hole.id} has the fit {fit.designation}: a hole's class is written with "
                "capital letters, and a shaft's is not written on a hole"
            )
            raise PmiError(msg)
        if tolerance is not None and tolerance.datums != (datum.letter,):
            msg = (
                f"hole {hole.id}'s position tolerance refers to {', '.join(tolerance.datums)}, "
                f"and the drawing's one datum is {datum.letter}"
            )
            raise PmiError(msg)
        asked.append(
            {
                "id": hole.id,
                "diameter": hole.diameter.value,
                "point": list(hole_point(datum, hole)),
                "axis": list(hole.axis.value),
                "letter": None if fit is None else fit.letter,
                "grade": None if fit is None else fit.grade,
                "tolerance": None if tolerance is None else tolerance.tolerance.value,
            }
        )
    return {
        "marker": MARKER,
        "part": part,
        "geometry_hash": geometry_hash,
        "timestamp": TIMESTAMP,
        "schema": WRITER_SCHEMA,
        "agreement": {
            "length": FACE_AGREEMENT_MM,
            "area": AREA_AGREEMENT_MM2,
            "direction": DIRECTION_AGREEMENT,
        },
        "datum": {
            "letter": datum.letter,
            "normal": list(datum.face.normal.value),
            "centre": list(datum.face.centre.value),
            "area": datum.face.area.value,
        },
        "holes": asked,
    }


def _listed(told: object, key: str) -> list[dict[str, Any]]:
    held = told.get(key) if isinstance(told, dict) else None
    if not isinstance(held, list) or not all(isinstance(item, dict) for item in held):
        msg = f"the kernel's script said nothing of the {key} it read back"
        raise PmiError(msg)
    return held


def read_back_problems(  # noqa: C901 - one rule after another, each a sentence
    read: object, geometry_hash: str, datum: Datum, holes: Sequence[Hole]
) -> tuple[str, ...]:
    """Every way the kernel's own reading of the file it wrote disagrees with the drawing.

    ``read`` is what the script said it read back: each datum, tolerance and dimension with what
    its faces are (the datum, a hole by name, or nothing the drawing names). The kernel reads
    the one datum once for each tolerance that refers to it, so any number of datums is taken,
    each of them the drawing's; where no hole has a position tolerance it reads none.

    Raises:
        PmiError: the script did not say what it read.
    """
    problems: list[str] = []
    found = read.get("geometry_hash") if isinstance(read, dict) else None
    if found != geometry_hash:
        problems.append(
            f"the shape the kernel reads back from the file hashes to {found}, not to the "
            f"part's {geometry_hash}"
        )
    datums = _listed(read, "datums")
    # With no tolerance that refers to it, the kernel's reader reads the datum back not at
    # all; the text scan still holds the file's one datum to the datum's face.
    referred = any(hole.position_tolerance is not None for hole in holes)
    if (referred and not datums) or any(
        d.get("letter") != datum.letter or d.get("about") != "datum" for d in datums
    ):
        problems.append(
            f"the kernel reads back {len(datums)} datums, and not each is {datum.letter} on the "
            "datum's face"
        )
    dimensions = {d.get("about"): d for d in _listed(read, "dimensions")}
    tolerances = {t.get("about"): t for t in _listed(read, "tolerances")}
    if len(dimensions) != len(_listed(read, "dimensions")) or set(dimensions) != {
        hole.id for hole in holes
    }:
        problems.append("the kernel does not read back one diameter on each hole's faces")
    wanted = {hole.id for hole in holes if hole.position_tolerance is not None}
    if len(tolerances) != len(_listed(read, "tolerances")) or set(tolerances) != wanted:
        problems.append(
            "the kernel does not read back one position tolerance on the faces of each hole "
            "that has one"
        )
    for hole in holes:
        size, tolerance = dimensions.get(hole.id), tolerances.get(hole.id)
        if size is not None:
            if (
                size.get("kind") != "Size_Diameter"
                or abs(float(size.get("value", 0.0)) - hole.diameter.value) > VALUE_AGREEMENT_MM
            ):
                problems.append(
                    f"{hole.id}: the kernel reads back a {size.get('kind')} of "
                    f"{size.get('value')} mm, not a diameter of {hole.diameter.value:g} mm"
                )
            said = (
                (size.get("letter"), size.get("grade"), size.get("hole"))
                if size.get("fitted")
                else None
            )
            asked = None if hole.fit is None else (hole.fit.letter, hole.fit.grade, True)
            if said != asked:
                problems.append(
                    f"{hole.id}: the kernel reads back the fit class {said}, and the drawing "
                    f"gives {asked}"
                )
        if tolerance is not None and hole.position_tolerance is not None:
            given = hole.position_tolerance
            if (
                tolerance.get("kind") != "Position"
                or tolerance.get("zone") != "Diameter"
                or abs(float(tolerance.get("value", 0.0)) - given.tolerance.value)
                > VALUE_AGREEMENT_MM
                or tolerance.get("datums") != list(given.datums)
            ):
                problems.append(
                    f"{hole.id}: the kernel reads back a {tolerance.get('kind')} tolerance of "
                    f"{tolerance.get('value')} mm with a {tolerance.get('zone')} zone to "
                    f"{tolerance.get('datums')}, not a position tolerance of "
                    f"{given.tolerance.value:g} mm with a cylindrical zone to "
                    f"{list(given.datums)}"
                )
    return tuple(problems)


def write_and_read_back(
    tree: Path,
    step: Path,
    *,
    part: str,
    geometry_hash: str,
    datum: Datum,
    holes: Sequence[Hole],
) -> tuple[bytes, dict[str, Any]]:
    """The bytes of the STEP file with PMI, and what the kernel's script said of them.

    Nothing is placed. What the script said holds ``grades`` (for each fit, the grade as the
    kernel wrote it and as it was set), ``read`` (what the kernel's reader found in the file)
    and ``libraries``.

    Raises:
        PmiError: the drawing cannot be given such a file, or the kernel's script refused: the
            shape read back is not the part's, or a face the drawing names is not found.
        KernelError: the tool environment cannot be used, or the script failed.
    """
    spec = _spec(part, geometry_hash, datum, holes)
    with tempfile.TemporaryDirectory(prefix="physgate-pmi-") as scratch:
        target = Path(scratch) / file_name(part)
        told = run_script(
            tree, PMI_SCRIPT, MARKER, str(step.absolute()), str(target), json.dumps(spec)
        )
        if not isinstance(told, dict) or told.get("written") is not True:
            refused = told.get("refused") if isinstance(told, dict) else None
            msg = refused if isinstance(refused, str) else "the kernel's script wrote no file"
            raise PmiError(msg)
        try:
            data = target.read_bytes()
        except OSError as exc:
            msg = f"the file the kernel's script wrote cannot be read: {exc.strerror}"
            raise PmiError(msg) from exc
    return data, told


def write_pmi(
    tree: Path,
    step: Path,
    out: Path,
    *,
    part: str,
    geometry_hash: str,
    datum: Datum,
    holes: Sequence[Hole],
) -> Pmi:
    """Write ``<out>/<part>.pmi.step`` from the part's STEP file; what a record says of it.

    ``step`` is the part's own STEP file, ``geometry_hash`` the part's, ``datum`` and ``holes``
    the drawing's, as its record holds them. The file is placed only when the kernel's reader
    and the text scan both find in it what the datum and the holes say.

    Raises:
        PmiError: as :func:`write_and_read_back`; or one of the two readers disagrees with the
            file, naming how; or the file cannot be placed.
        KernelError: the tool environment cannot be used, or the script failed.
    """
    data, told = write_and_read_back(
        tree, step, part=part, geometry_hash=geometry_hash, datum=datum, holes=holes
    )
    entities = tuple(
        PmiEntity(entity=entity, about=about) for entity, about in expected_entities(datum, holes)
    )
    problems = [
        *read_back_problems(told.get("read"), geometry_hash, datum, holes),
        *scan(data, file_schema=FILE_SCHEMA, datum=datum, holes=holes, entities=entities),
    ]
    if problems:
        msg = "the STEP file the kernel wrote is not placed: " + "; ".join(problems)
        raise PmiError(msg)
    name = file_name(part)
    try:
        out.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(data)
    except OSError as exc:
        msg = f"the file {name} cannot be written into {out}: {exc.strerror}"
        raise PmiError(msg) from exc
    return Pmi(file=entry_of(data, name), file_schema=FILE_SCHEMA, entities=entities)
