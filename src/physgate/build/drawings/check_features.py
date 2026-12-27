"""The datum and the holes of a drawing, held to the part's faces as the kernel read them back.

The checker runs no kernel, so the part "as re-imported" is a file: ``<part>.features.json``
beside the drawing's record, which is what the kernel's script (:mod:`.features`) printed for the
part's STEP file read back. This module holds that file's closed schema, the rules that turn it
into a datum and a list of holes, and the two lines of the checker that hold a record to them.
It starts no process and reaches no kernel; :mod:`.features` imports the rules from here, never
the other way, so the writer and the check share one reading of the geometry.

**The file** (:class:`Features`). Bare numbers, each field's name saying its unit, as in the
projection file: lengths in millimetres, areas in square millimetres, angles in radians. It
holds the hash of the shape it was read from (null, with the reason, for a shape the geometry
helper gives none), the sha256 of the STEP file, the bounding box,
the number of solids, every planar face (area, outward normal, centre of area), every
cylindrical face (radius, axis, the two ends of the face on its axis, how far round it goes,
whether its material is outside it, and whether each end opens into empty space), and the count
of faces of any other kind.

**The rules**, each a constant here so a record can be held to the words:

- *What is drawn at all.* One solid whose every face is a plane or a whole turn of a cylinder.
  A face of another kind (a cone, a torus, a free-form surface) is refused by its kind; so is a
  part of a cylinder, which is what a rounded edge or the end of a slot is. No drawing is made
  from a blend.
- *The datum* (ARCH-110) is the largest planar face. Two faces are equal when their areas, each
  rounded to :data:`AREA_DECIMALS` decimals of a square millimetre, are the same number; among
  equal faces the one whose centre is lowest along z wins, then lowest along y, then along x
  (:data:`TIE_RULE`). A part is built in the position it is used in, so of two equal faces the
  lower is the one it rests on. The datum's normal must lie along one of the part's axes.
- *The corner* hole positions are measured from (:data:`CORNER_RULE`) is the corner of the
  part's bounding box that is lowest along both part axes lying in the datum's plane, taken in
  that plane; ``u`` and ``v`` are those two axes, positive, in the order x, y, z. So a position
  is two plain dimensions, neither negative.
- *A hole* is a whole turn of a cylinder with its material outside it and at least one end open.
  Faces sharing an axis and a radius that touch along the axis are one hole. Both ends open is a
  through hole, one a blind hole. Its diameter is twice the radius, its depth the length of the
  cylinder, its position where its axis meets the datum's plane; a hole whose axis is not square
  to the datum has no such position and is refused. Its recorded axis points into the material:
  for a blind hole from its open end to its bottom, for a through hole against the datum's
  outward normal.
- *A stepped hole is not drawn* (:data:`STEPPED`). Two holes on one axis, whatever their
  diameters, refuse the part whole: a counterbore or a spotface is a wider cylinder on a
  narrower one's axis, and each of the two reads as open at both ends, so listed apart they
  would be drawn as two through holes. Two holes of one diameter on one axis (a hole cut in two
  by a slot or a pocket, or two that face each other) are refused by the same rule: a drawing
  names a hole by its diameter and position, which cannot tell them apart. A countersink is a
  cone, and is refused as a face that is neither a plane nor a cylinder.
- *What is given no dimension* (:func:`not_dimensioned`). Only the part's box and its holes
  are dimensioned. A part that is more than its box with holes is still drawn, and the record
  and the sheet say what it has that no dimension describes: a planar face that is neither
  the datum's, the face opposite it, a side of the box nor a blind hole's floor (a step, a
  pocket, a notch, a boss's top); a side, the datum's face or the face opposite it that is not
  the box's whole rectangle less the holes opening on it; a whole cylinder with its material
  inside (a boss, a pin). The corner positions are measured from is then a corner of the box
  that need not be a point of the part.
- *The order* (:data:`ORDER_RULE`): holes are named ``h1``, ``h2`` and so on by position along
  ``u``, then along ``v``, then by diameter, then by axis.

A whole turn of a cylinder with its material inside it (a pin, a boss) is no hole: it is left
out of the holes and named among what is given no dimension.

**The two lines** (:func:`check`):

- ``datum``: the record has a datum, and it is the largest planar face of the part as the
  features file has it, chosen by the tie rule, with the corner and the two directions the corner
  rule gives; and the record's list of what is given no dimension is the one the part's faces
  give. A record whose datum is null fails, naming the omission.
- ``holes``: every hole of the part is in the record, and no other, each with its diameter,
  position, axis and depth within the tolerances below and through or blind as the part has it,
  named in the order rule's order; and each carries the position tolerance the rule gives for
  its declared tag (:mod:`.position`: computed for a screw's clearance hole, the designer's
  stated value for a fitted hole, none for a hole the role declared nothing for), referring to
  the record's datum alone. The declaration is the role's ``<part>.fits.json`` beside the
  part's record; with none there, no hole has a tag and none may carry a tolerance.

Both first hold the features file to the drawing: it is the file the record names, by size and
sha256; it is of the record's hash, read from the STEP file the record was drawn from, with the
record's libraries; and its box is the part's own. What is **not** held here: a hole's tag and
its fit, which are the fits check's to judge.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from itertools import combinations
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from physgate.build.drawings import fits, position
from physgate.build.drawings.check import Context, Finding, digest_problem, read_beside
from physgate.build.drawings.record import (
    Area,
    Datum,
    Direction,
    Face,
    Hash,
    Hole,
    HolePosition,
    Millimetres,
    Position,
    Positive,
    Sha256,
    Text,
)

#: The lines this module answers, in order: the checker's own table lists the same.
CHECKS: tuple[str, ...] = ("datum", "holes")

#: The decimals the kernel's script keeps: of a millimetre, a square millimetre, a direction's
#: component and a radian.
LENGTH_DECIMALS = 4
AREA_DECIMALS = 3
DIRECTION_DECIMALS = 6
ANGLE_DECIMALS = 6

#: How one face is taken among faces of equal area; written into every datum.
TIE_RULE = (
    "of faces whose areas are equal to 0.001 mm**2, the one whose centre is lowest along z, "
    "then along y, then along x: of two equal faces the lower is the one the part rests on"
)
#: Where hole positions are measured from, and along what.
CORNER_RULE = (
    "from the corner of the part's bounding box lowest along both part axes in the datum's "
    "plane, taken in that plane; u and v are those two axes, positive, in the order x, y, z"
)
#: The order holes are named in.
ORDER_RULE = "by position along u, then along v, then by diameter, then by axis"
#: The limit a part with two holes on one axis, or with a cone, is refused by.
STEPPED = "a stepped hole (counterbore, countersink or spotface) is not drawn by this version"
#: What a drawing dimensions, written with every list of what it does not.
DIMENSIONED = "only the part's box and its holes are dimensioned"

#: How closely a record's lengths (a diameter, a position, a corner, a centre) agree with the
#: geometry's, in millimetres; an area's, in square millimetres; a direction's components.
LENGTH_AGREES_MM = 0.001
AREA_AGREES_MM2 = 0.01
DIRECTION_AGREES = 1e-6
#: How closely the features file's box agrees with the part's record, which is in metres.
BOX_AGREES_MM = 0.001
#: How far from a whole turn a cylinder may be read and still be one, in radians.
TURN_AGREES_RAD = 1e-4
#: How far apart along their axis two faces of one cylinder may end and still touch.
TOUCH_MM = 0.001

AXES = ("x", "y", "z")
_Finite = Annotated[float, Field(allow_inf_nan=False)]
_Vector = tuple[_Finite, _Finite, _Finite]
_More = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class FeaturesError(ValueError):
    """The part's faces cannot be read as a datum and holes; the message is the reason."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class Plane(_Frozen):
    """A planar face: its area, its outward normal and its centre of area."""

    area_mm2: _More
    normal: _Vector
    centre_mm: _Vector


class Cylinder(_Frozen):
    """A cylindrical face, as the kernel has it.

    ``axis`` is written with its first component that is not zero positive, and ``start_mm`` is
    the end of the face that is lower along it. ``inward`` says the material is outside the
    cylinder (a hole's wall). An end is open when the point just past it on the axis is in no
    material.
    """

    radius_mm: _More
    axis: _Vector
    start_mm: _Vector
    end_mm: _Vector
    turn_rad: _More
    inward: bool
    start_open: bool
    end_open: bool


class OtherFaces(_Frozen):
    """Faces that are neither planar nor cylindrical, by the kernel's name for their kind."""

    kind: Text
    count: Annotated[int, Field(ge=1)]


class Features(_Frozen):
    """What the kernel's script printed for a part's STEP file read back."""

    kind: Literal["features"]
    #: Null when the geometry helper gives the shape no hash; ``unhashed`` is then its reason.
    geometry_hash: Hash | None
    unhashed: Text | None
    step_sha256: Sha256
    #: The shape's bounding box in millimetres: the low corner, then the high one.
    box_mm: tuple[_Finite, _Finite, _Finite, _Finite, _Finite, _Finite]
    solids: Annotated[int, Field(ge=0)]
    planes: tuple[Plane, ...]
    cylinders: tuple[Cylinder, ...]
    other_faces: tuple[OtherFaces, ...]
    libraries: dict[Text, Text]


@dataclass(frozen=True)
class HoleFound:
    """One hole as the geometry has it, with what the record has no field for."""

    diameter_mm: float
    u_mm: float
    v_mm: float
    #: Into the material: a blind hole's from its open end, a through hole's against the datum.
    axis: tuple[float, float, float]
    depth_mm: float
    kind: Literal["through", "blind"]


@dataclass(frozen=True)
class Derived:
    """The datum and the holes the rules give for a part's features."""

    datum: Datum
    holes: tuple[HoleFound, ...]
    #: What the part has that the drawing gives no dimension, each a sentence; empty for a
    #: part that is its whole box with holes.
    not_dimensioned: tuple[str, ...] = ()


def features_file(part: str) -> str:
    """The name of a part's features file beside its drawing's record."""
    return f"{part}.features.json"


def parse_features(data: Any) -> Features:  # noqa: ANN401 - JSON as the kernel printed it
    """The features in ``data``, held to their schema.

    Raises:
        FeaturesError: it is not what this version's script prints.
    """
    try:
        return Features.model_validate_json(json.dumps(data))
    except (TypeError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            error = exc.errors()[0]
            where = ".".join(str(part) for part in error["loc"]) or "the top level"
            detail = f"{where}: {error['msg']}"
        else:
            detail = str(exc)
        msg = f"the part's features are not what this version reads: {detail}"
        raise FeaturesError(msg) from exc


# --- the rules --------------------------------------------------------------------------------


def _clean(number: float, decimals: int = LENGTH_DECIMALS) -> float:
    kept = round(float(number), decimals)
    return 0.0 if kept == 0 else kept


def _dot(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _along(vector: tuple[float, ...]) -> int | None:
    """The part axis ``vector`` lies along, either way, or None when it lies along none."""
    for index in range(3):
        if abs(abs(vector[index]) - 1.0) <= DIRECTION_AGREES and all(
            abs(vector[other]) <= DIRECTION_AGREES for other in range(3) if other != index
        ):
            return index
    return None


def _unit(index: int, sign: float = 1.0) -> tuple[float, float, float]:
    held = [0.0, 0.0, 0.0]
    held[index] = sign
    return (held[0], held[1], held[2])


def largest_plane(features: Features) -> Plane:
    """The planar face the datum is taken from: the largest, and among equal ones the lowest.

    Raises:
        FeaturesError: the part has no planar face.
    """
    if not features.planes:
        msg = "the part has no planar face, so it has no datum"
        raise FeaturesError(msg)
    largest = max(round(plane.area_mm2, AREA_DECIMALS) for plane in features.planes)
    equal = [p for p in features.planes if round(p.area_mm2, AREA_DECIMALS) == largest]
    return min(
        equal,
        key=lambda p: (p.centre_mm[2], p.centre_mm[1], p.centre_mm[0], p.normal[::-1]),
    )


def _datum(features: Features) -> tuple[Datum, int, tuple[int, int]]:
    plane = largest_plane(features)
    normal = _along(plane.normal)
    if normal is None:
        msg = (
            f"the largest planar face ({plane.area_mm2:g} mm**2, normal {plane.normal}) lies "
            "along none of the part's axes, so no corner of the part's box is in its plane and "
            "hole positions have nothing to be measured from"
        )
        raise FeaturesError(msg)
    in_plane = tuple(index for index in range(3) if index != normal)
    corner = [0.0, 0.0, 0.0]
    corner[normal] = plane.centre_mm[normal]
    for index in in_plane:
        corner[index] = features.box_mm[index]
    datum = Datum(
        letter="A",
        chosen_by="largest planar face",
        tie_break=TIE_RULE,
        face=Face(
            normal=Direction(value=plane.normal, unit="1"),
            centre=Position(value=plane.centre_mm, unit="mm"),
            area=Area(value=plane.area_mm2, unit="mm**2"),
        ),
        corner=Position(value=(corner[0], corner[1], corner[2]), unit="mm"),
        u=Direction(value=_unit(in_plane[0]), unit="1"),
        v=Direction(value=_unit(in_plane[1]), unit="1"),
    )
    return datum, normal, (in_plane[0], in_plane[1])


@dataclass(frozen=True)
class _Barrel:
    """The faces of one cylinder that touch along its axis, read as one."""

    inward: bool
    radius_mm: float
    axis: tuple[float, float, float]
    #: The point of the axis nearest the origin of the part's axes.
    anchor: tuple[float, float, float]
    low: float
    high: float
    turn_rad: float
    low_open: bool
    high_open: bool


def _barrel(key: tuple[Any, ...], faces: list[tuple[float, float, Cylinder]]) -> _Barrel:
    inward, radius, axis, anchor = key
    low, high = min(face[0] for face in faces), max(face[1] for face in faces)
    length = high - low
    if length <= TOUCH_MM:
        msg = f"a cylindrical face of radius {radius:g} mm has no length along its axis"
        raise FeaturesError(msg)
    turn = sum(face[2].turn_rad * (face[1] - face[0]) for face in faces) / length
    return _Barrel(
        inward=inward,
        radius_mm=radius,
        axis=axis,
        anchor=anchor,
        low=low,
        high=high,
        turn_rad=turn,
        low_open=all(f[2].start_open for f in faces if f[0] - low <= TOUCH_MM),
        high_open=all(f[2].end_open for f in faces if high - f[1] <= TOUCH_MM),
    )


def _barrels(features: Features) -> list[_Barrel]:
    """Every cylinder of the part, its faces that touch along one axis read as one."""
    lines: dict[tuple[Any, ...], list[tuple[float, float, Cylinder]]] = {}
    for face in features.cylinders:
        if abs(_dot(face.axis, face.axis) - 1.0) > DIRECTION_AGREES * 10:
            msg = f"a cylindrical face's axis {face.axis} is not a direction"
            raise FeaturesError(msg)
        low, high = _dot(face.start_mm, face.axis), _dot(face.end_mm, face.axis)
        anchor = tuple(_clean(face.start_mm[i] - low * face.axis[i], 3) for i in range(3))
        key = (face.inward, face.radius_mm, face.axis, anchor)
        lines.setdefault(key, []).append((min(low, high), max(low, high), face))
    found: list[_Barrel] = []
    for key in sorted(lines):
        spans = sorted(lines[key], key=lambda span: (span[0], span[1]))
        touching, reach = [spans[0]], spans[0][1]
        for span in spans[1:]:
            if span[0] <= reach + TOUCH_MM:
                touching.append(span)
                reach = max(reach, span[1])
            else:
                found.append(_barrel(key, touching))
                touching, reach = [span], span[1]
        found.append(_barrel(key, touching))
    return found


def refusal(features: Features) -> str | None:
    """Why no drawing is made from this part's faces, or None when one is."""
    if features.solids != 1:
        return f"the STEP file holds {features.solids} solids, and a drawing is of one"
    if features.other_faces:
        kinds = ", ".join(
            f"{other.count} {other.kind}"
            for other in sorted(features.other_faces, key=lambda other: other.kind)
        )
        cone = any(other.kind == "CONE" for other in features.other_faces)
        return (
            f"the part has faces that are neither planar nor cylindrical ({kinds}); this "
            "version draws planes and whole cylinders only, and makes no drawing from a blend"
            + (f". A countersink is a cone: {STEPPED}" if cone else "")
        )
    if features.geometry_hash is None:
        why = features.unhashed or "no reason is given"
        return f"the geometry helper gives the shape no hash, so no drawing is of it: {why}"
    try:
        barrels = _barrels(features)
    except FeaturesError as exc:
        return str(exc)
    for barrel in barrels:
        if abs(barrel.turn_rad - 2 * math.pi) > TURN_AGREES_RAD:
            degrees = math.degrees(barrel.turn_rad)
            return (
                f"the part has a part of a cylinder (radius {barrel.radius_mm:g} mm, "
                f"{degrees:.1f} degrees round): a rounded edge or a slot's end is a blend, and "
                "this version draws planes and whole cylinders only"
            )
    return None


def _hole(
    barrel: _Barrel, datum: Datum, normal: int, in_plane: tuple[int, int]
) -> HoleFound | None:
    if not barrel.inward:
        return None
    diameter = _clean(2 * barrel.radius_mm)
    if not (barrel.low_open or barrel.high_open):
        msg = (
            f"a cylinder of diameter {diameter:g} mm is closed at both ends: a hollow inside "
            "the part is no hole a drawing can place"
        )
        raise FeaturesError(msg)
    if _along(barrel.axis) != normal:
        msg = (
            f"a hole of diameter {diameter:g} mm has its axis along {barrel.axis}, not square "
            "to the datum's face: its axis does not meet the datum's plane at one point, so it "
            "has no position as two dimensions there, and this version does not draw it"
        )
        raise FeaturesError(msg)
    corner = datum.corner.value
    outward = datum.face.normal.value[normal]
    if barrel.low_open and barrel.high_open:
        kind: Literal["through", "blind"] = "through"
        sign = -outward
    else:
        kind = "blind"
        sign = barrel.axis[normal] if barrel.low_open else -barrel.axis[normal]
    return HoleFound(
        diameter_mm=diameter,
        u_mm=_clean(barrel.anchor[in_plane[0]] - corner[in_plane[0]]),
        v_mm=_clean(barrel.anchor[in_plane[1]] - corner[in_plane[1]]),
        axis=_unit(normal, 1.0 if sign > 0 else -1.0),
        depth_mm=_clean(barrel.high - barrel.low),
        kind=kind,
    )


def derive(features: Features) -> Derived:
    """The datum and the holes the rules give for ``features``.

    Raises:
        FeaturesError: the part is one no drawing is made from (:func:`refusal`), it has no
            planar face, its largest lies along none of its axes, a hole has no position in
            the datum's plane, or two holes of one diameter share an axis. The message is the
            reason.
    """
    refused = refusal(features)
    if refused is not None:
        raise FeaturesError(refused)
    datum, normal, in_plane = _datum(features)
    holes = [
        hole
        for barrel in _barrels(features)
        if (hole := _hole(barrel, datum, normal, in_plane)) is not None
    ]
    holes.sort(key=lambda h: (h.u_mm, h.v_mm, h.diameter_mm, h.axis, h.depth_mm))
    # Every pair, not only neighbours in the order: the order is exact and the comparison is
    # not, so a third hole can sort between two that share an axis.
    for one, other in combinations(holes, 2):
        if (
            abs(one.u_mm - other.u_mm) <= LENGTH_AGREES_MM
            and abs(one.v_mm - other.v_mm) <= LENGTH_AGREES_MM
        ):
            msg = (
                f"two holes, of diameter {one.diameter_mm:g} mm and {other.diameter_mm:g} mm, "
                f"lie on one axis at u {one.u_mm:g} mm, v {one.v_mm:g} mm: {STEPPED}, and two "
                "holes on one axis that are not one stepped hole (a hole cut in two by a slot "
                "or a pocket, or two holes that face each other) are not told apart by a "
                "drawing that names a hole by its diameter and its position; so no drawing is "
                "made of the part"
            )
            raise FeaturesError(msg)
    return Derived(datum, tuple(holes), not_dimensioned(features, datum, normal, in_plane))


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def not_dimensioned(
    features: Features, datum: Datum, normal: int, in_plane: tuple[int, int]
) -> tuple[str, ...]:
    """What the part has that a drawing of its box and its holes gives no dimension.

    Every planar face is taken as the datum's level, the level opposite it, one of the box's
    four sides, a blind hole's floor, or none of these; the faces at each of the first three
    must together be the box's whole rectangle there, less the holes that open on it. Each
    entry is a sentence with counts and sizes; the list is empty for a part that is its whole
    box with holes.
    """
    box = features.box_mm
    low, high = box[:3], box[3:]
    span = tuple(high[i] - low[i] for i in range(3))
    outward = datum.face.normal.value[normal]
    datum_at = datum.corner.value[normal]
    opposite_at = low[normal] if outward > 0 else high[normal]
    datum_on_box = abs(datum_at - (high[normal] if outward > 0 else low[normal])) <= TOUCH_MM

    barrels = _barrels(features)
    bores = [barrel for barrel in barrels if barrel.inward and _along(barrel.axis) == normal]

    def opening(at: float) -> float:
        """The area the holes take out of the face at ``at`` along the datum's normal."""
        return sum(
            math.pi * bore.radius_mm**2
            for bore in bores
            if (bore.low_open and abs(bore.low - at) <= TOUCH_MM)
            or (bore.high_open and abs(bore.high - at) <= TOUCH_MM)
        )

    def floor(plane: Plane) -> bool:
        """Whether ``plane`` is the flat bottom of one of the blind holes."""
        for bore in bores:
            if bore.low_open == bore.high_open:
                continue
            bottom = bore.high if bore.low_open else bore.low
            if (
                abs(plane.centre_mm[normal] - bottom) <= TOUCH_MM
                and all(
                    abs(plane.centre_mm[i] - bore.anchor[i]) <= 2 * LENGTH_AGREES_MM
                    for i in in_plane
                )
                and abs(plane.area_mm2 - math.pi * bore.radius_mm**2) <= AREA_AGREES_MM2
            ):
                return True
        return False

    at_datum = at_opposite = 0.0
    sides: dict[tuple[int, float], float] = {}
    others = 0
    for plane in features.planes:
        along = _along(plane.normal)
        way = 0.0 if along is None else plane.normal[along]
        at = 0.0 if along is None else plane.centre_mm[along]
        if along == normal and way * outward > 0 and abs(at - datum_at) <= TOUCH_MM:
            at_datum += plane.area_mm2
        elif (
            along == normal
            and datum_on_box
            and way * outward < 0
            and abs(at - opposite_at) <= TOUCH_MM
        ):
            at_opposite += plane.area_mm2
        elif along == normal and floor(plane):
            continue
        elif (
            along is not None
            and along != normal
            and abs(at - (high[along] if way > 0 else low[along])) <= TOUCH_MM
        ):
            sides[(along, way)] = sides.get((along, way), 0.0) + plane.area_mm2
        else:
            others += 1
    wide, deep = span[in_plane[0]], span[in_plane[1]]

    def whole(found: float, one: float, other: float, taken: float = 0.0) -> bool:
        """Whether faces of area ``found`` are the box's rectangle ``one`` by ``other``.

        Less what the holes take, and as closely as an area is kept and the box is held to
        the part's record: a cut smaller than that is not told from none.
        """
        return abs(found - (one * other - taken)) <= AREA_AGREES_MM2 + BOX_AGREES_MM * (one + other)

    said: list[str] = []
    if others:
        said.append(
            _count(others, "planar face", "planar faces")
            + " not on the part's box (a step, a pocket, a notch or a boss)"
        )
    short = sum(
        1
        for along, across in ((in_plane[0], deep), (in_plane[1], wide))
        for way in (-1.0, 1.0)
        if not whole(sides.get((along, way), 0.0), span[normal], across)
    )
    if short:
        said.append(
            _count(
                short, "side of the box is not a whole face", "sides of the box are not whole faces"
            )
            + " of the part"
        )
    if not datum_on_box:
        said.append(f"datum {datum.letter}'s face is not on the part's box")
    elif not whole(at_datum, wide, deep, opening(datum_at)):
        said.append(f"datum {datum.letter}'s face is not the box's whole rectangle")
    if datum_on_box and not whole(at_opposite, wide, deep, opening(opposite_at)):
        said.append(f"the face opposite datum {datum.letter} is not the box's whole rectangle")
    bosses = sorted({_clean(2 * barrel.radius_mm) for barrel in barrels if not barrel.inward})
    if bosses:
        said.append("a boss or a pin of diameter " + ", ".join(f"{d:g}" for d in bosses) + " mm")
    return tuple(said)


def recorded_holes(holes: tuple[HoleFound, ...]) -> tuple[Hole, ...]:
    """The holes as a record lists them: geometry alone, with no tag, fit or tolerance yet.

    The tag, the fit and the position tolerance are filled from the role's declaration, by
    the fit lookup and the position rule.
    """
    return tuple(
        Hole(
            id=f"h{number}",
            diameter=Positive(value=hole.diameter_mm, unit="mm"),
            position=HolePosition(
                u=Millimetres(value=hole.u_mm, unit="mm"),
                v=Millimetres(value=hole.v_mm, unit="mm"),
            ),
            axis=Direction(value=hole.axis, unit="1"),
            depth=Positive(value=hole.depth_mm, unit="mm"),
            kind=hole.kind,
            tag=None,
            fit=None,
            position_tolerance=None,
        )
        for number, hole in enumerate(holes, start=1)
    )


# --- the two lines ----------------------------------------------------------------------------


def _near(a: tuple[float, ...], b: tuple[float, ...], within: float) -> bool:
    return all(abs(x - y) <= within for x, y in zip(a, b, strict=True))


def _bound(context: Context) -> tuple[Features | None, str | None]:
    """The features file beside the record, held to the drawing; or why it cannot be used."""
    record, name = context.record, features_file(context.record.part)
    named = record.files.features
    if named.file != name:
        return None, f"the record names its features file {named.file}, and a part's is {name}"
    read = read_beside(context.drawing, name)
    if read.data is None:
        return None, read.problem or f"the file {name} cannot be read"
    unlike = digest_problem(named, read.data)
    if unlike is not None:
        return None, unlike
    try:
        features = parse_features(json.loads(read.data))
    except (ValueError, FeaturesError) as exc:
        return None, f"the features file {name} is not one this reads: {exc}"
    problems: list[str] = []
    if features.geometry_hash != record.geometry_hash:
        problems.append(f"{name} is of {features.geometry_hash}, not of the record's hash")
    if features.step_sha256 != record.drawn_from.sha256:
        problems.append(
            f"{name} was read from a STEP file with sha256 {features.step_sha256}, not from "
            f"the one the drawing was drawn from ({record.drawn_from.sha256})"
        )
    if features.libraries != record.libraries:
        found = ", ".join(f"{k} {v}" for k, v in sorted(features.libraries.items()))
        problems.append(f"{name} was made with {found}, not with the record's libraries")
    box = context.part.values.bounding_box
    part_box = tuple(c * 1000.0 for c in (*box.low_corner.value, *box.high_corner.value))
    if not _near(features.box_mm, part_box, BOX_AGREES_MM):
        problems.append(
            f"{name} has the part's box as {features.box_mm} mm, and the part's record as "
            f"{tuple(round(c, LENGTH_DECIMALS) for c in part_box)} mm"
        )
    if problems:
        return None, "; ".join(problems)
    return features, None


def _datum_problems(recorded: Datum, derived: Datum) -> list[str]:
    problems: list[str] = []
    face, wanted = recorded.face, derived.face
    same_face = (
        _near(face.normal.value, wanted.normal.value, DIRECTION_AGREES)
        and _near(face.centre.value, wanted.centre.value, LENGTH_AGREES_MM)
        and abs(face.area.value - wanted.area.value) <= AREA_AGREES_MM2
    )
    if not same_face:
        problems.append(
            f"the record's datum is a face of {face.area.value:g} mm**2 with normal "
            f"{face.normal.value} and centre {face.centre.value} mm; the part's largest planar "
            f"face is {wanted.area.value:g} mm**2 with normal {wanted.normal.value} and centre "
            f"{wanted.centre.value} mm ({TIE_RULE})"
        )
    if recorded.tie_break != TIE_RULE:
        problems.append(f"the record states another tie rule; this version's is: {TIE_RULE}")
    if not _near(recorded.corner.value, derived.corner.value, LENGTH_AGREES_MM):
        problems.append(
            f"the record measures hole positions from {recorded.corner.value} mm, and the "
            f"corner is {derived.corner.value} mm ({CORNER_RULE})"
        )
    for name, held, due in (("u", recorded.u, derived.u), ("v", recorded.v, derived.v)):
        if not _near(held.value, due.value, DIRECTION_AGREES):
            problems.append(
                f"the record's {name} is {held.value}, and it is {due.value} ({CORNER_RULE})"
            )
    return problems


def _check_datum(context: Context, derived: Derived | None, problem: str | None) -> Finding:
    recorded = context.record.datum
    if recorded is None:
        return Finding(
            "datum",
            "fails",
            "the drawing has no datum: its record's datum is null. A drawing names datum A, the "
            "largest planar face of the part, and its hole positions and position tolerances "
            "are taken from it (ARCH-110)",
        )
    if derived is None:
        return Finding("datum", "fails", problem or "the part's features cannot be read")
    problems = _datum_problems(recorded, derived.datum)
    listed = context.record.not_dimensioned
    if listed != derived.not_dimensioned:
        problems.append(
            "the record says the drawing gives no dimension to: "
            f"{'; '.join(listed) or 'nothing'}, and by the part's faces it is: "
            f"{'; '.join(derived.not_dimensioned) or 'nothing'} ({DIMENSIONED})"
        )
    if problems:
        return Finding("datum", "fails", "; ".join(problems))
    face = derived.datum.face
    left = (
        f". {DIMENSIONED[0].upper()}{DIMENSIONED[1:]}; this part has features this version does "
        f"not dimension: {'; '.join(listed)}; the corner is the box's and need not be a point "
        "of the part"
        if listed
        else f"; the part is its whole box with its holes, and {DIMENSIONED}"
    )
    return Finding(
        "datum",
        "passes",
        f"datum {recorded.letter} is the part's largest planar face ({face.area.value:g} mm**2, "
        f"normal {face.normal.value}), with hole positions from {derived.datum.corner.value} mm"
        + left,
    )


def _said(diameter: float, u: float, v: float) -> str:
    return f"diameter {diameter:g} mm at u {u:g} mm, v {v:g} mm"


def _is(hole: Hole, found: HoleFound) -> bool:
    return (
        abs(hole.diameter.value - found.diameter_mm) <= LENGTH_AGREES_MM
        and abs(hole.position.u.value - found.u_mm) <= LENGTH_AGREES_MM
        and abs(hole.position.v.value - found.v_mm) <= LENGTH_AGREES_MM
        and _near(hole.axis.value, found.axis, DIRECTION_AGREES)
        and abs(hole.depth.value - found.depth_mm) <= LENGTH_AGREES_MM
        and hole.kind == found.kind
    )


def _holes_problems(recorded: tuple[Hole, ...], found: tuple[HoleFound, ...]) -> list[str]:
    """Each hole of the part not in the record, each of the record not in the part, the order."""
    problems: list[str] = []
    left = list(recorded)
    matched: list[str] = []
    for hole in found:
        own = next((held for held in left if _is(held, hole)), None)
        if own is None:
            problems.append(
                f"the part's {hole.kind} hole of {_said(hole.diameter_mm, hole.u_mm, hole.v_mm)} "
                f"with axis {hole.axis} is not in the record"
            )
        else:
            left.remove(own)
            matched.append(own.id)
    problems += [
        f"the record's {held.id} "
        f"({_said(held.diameter.value, held.position.u.value, held.position.v.value)}, axis "
        f"{held.axis.value}) is no hole of the part"
        for held in left
    ]
    if not problems and matched != [hole.id for hole in recorded]:
        problems.append(
            f"the record names the part's holes {', '.join(matched)} in that order, and they "
            f"are named in order {ORDER_RULE}"
        )
    return problems


def _declared(context: Context) -> tuple[fits.Matches, fits.FitTable] | str:
    """Each hole's declaration and the fit table, or why the position tolerances cannot be held.

    With no declaration beside the part's record no hole has a functional tag, so none has a
    position tolerance; a declaration that is there and cannot be read or matched is a failure.
    """
    path = context.part_record.parent / f"{context.record.part}.fits.json"
    try:
        table = fits.shipped_table().table
        if not path.is_symlink() and not path.exists():
            return {}, table
        declared = fits.load_part_fits(path)
        return fits.match_holes(declared, context.record.holes, context.record.datum), table
    except fits.FitError as exc:
        return f"no hole's position tolerance can be held to its rule: {exc}"


def _tolerance_problems(context: Context) -> list[str]:
    """Each hole's position tolerance against the rule for its declared tag, and its datum."""
    datum = context.record.datum
    if not context.record.holes:
        return []
    if datum is None:
        # With no datum no declaration can be matched to a hole; each tolerance then refers
        # to a datum the drawing does not have.
        return [
            f"{hole.id}'s position tolerance refers to datum "
            f"{', '.join(hole.position_tolerance.datums)}, and the record has no datum"
            for hole in context.record.holes
            if hole.position_tolerance is not None
        ]
    found = _declared(context)
    if isinstance(found, str):
        return [found]
    matches, table = found
    problems: list[str] = []
    for hole in context.record.holes:
        said = matches.get(hole.id)
        try:
            fit = None if said is None else fits.lookup(table, said.tag, said.diameter)
        except fits.FitError as exc:
            problems.append(f"hole {hole.id}'s position tolerance: {exc}")
            continue
        problems += position.judge(
            hole,
            fit,
            None if said is None else said.fastener,
            None if said is None else said.position_tolerance,
            version=context.record.generator.version,
        )
        held = hole.position_tolerance
        if held is None:
            continue
        if held.datums != (datum.letter,):
            problems.append(
                f"{hole.id}'s position tolerance refers to datum {', '.join(held.datums)}, not "
                f"to the record's datum {datum.letter} alone"
            )
    return problems


def _check_holes(context: Context, derived: Derived | None, problem: str | None) -> Finding:
    if derived is None:
        problems = [problem or "the part's features cannot be read"]
    else:
        problems = _holes_problems(context.record.holes, derived.holes)
    problems += _tolerance_problems(context)
    if problems:
        return Finding("holes", "fails", "; ".join(problems))
    found = () if derived is None else derived.holes
    kinds = ", ".join(
        f"{hole.id} {own.kind} {own.diameter_mm:g} mm"
        for hole, own in zip(context.record.holes, found, strict=True)
    )
    return Finding(
        "holes",
        "passes",
        f"the part's {len(found)} holes and no other, each within {LENGTH_AGREES_MM:g} mm in "
        "diameter, position and depth and with the position tolerance its declared tag's rule "
        "gives, to the datum" + (f": {kinds}" if kinds else ""),
    )


def check(context: Context) -> tuple[Finding, ...]:
    """The ``datum`` and ``holes`` lines for a drawing of layout 2, each judged on its own."""
    features, problem = _bound(context)
    derived: Derived | None = None
    if features is not None:
        try:
            derived = derive(features)
        except FeaturesError as exc:
            problem = f"no datum and no holes can be read from the part: {exc}"
    return (
        _check_datum(context, derived, problem),
        _check_holes(context, derived, problem),
    )
