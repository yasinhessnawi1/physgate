"""Real STEP files with PMI, written by the CAD kernel, and the records they were written from.

``pmi_files`` holds what ``physgate.build.drawings.pmi`` wrote on a provisioned tool environment
(macOS arm64; build123d 0.13.0, cadquery-ocp-novtk 8.0.1.1.0), each from the STEP file of a part
read back:

- ``plate.pmi.step``: the chassis fixture's plate (110 by 60 by 3 mm, four 3.2 mm holes), the
  part ``plate_drawing`` is a drawing of. Its datum and holes are written here by hand, as a
  record of layout 2 holds them: three holes with three different fits, one with none, and a
  different position tolerance on each, so that a value on the wrong hole is a different value.
- ``plate.pmi.said.json``: what the kernel's script said when it wrote that file: each grade as
  the kernel wrote it and as it was set, and what the kernel's own reader found in the file.
- ``block.pmi.step``: a block whose one hole is cut in two by a slot, so the hole is two faces.

A row copies what it needs and changes exactly what it tests.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from physgate.build.drawings.check_pmi import FILE_SCHEMA, expected_entities
from physgate.build.drawings.record import Datum, Hole

FILES = Path(__file__).resolve().parent / "pmi_files"
PLATE_STEP = FILES / "plate.pmi.step"
PLATE_SAID = FILES / "plate.pmi.said.json"
BLOCK_STEP = FILES / "block.pmi.step"
BLOCK_HASH = "sha256:4e891c603ad858bb92e6214b8e7786bf9eaa5e74bd35acd46a7e007cfceb5f6e"


def _mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def _vector(x: float, y: float, z: float, unit: str) -> dict[str, Any]:
    return {"value": [x, y, z], "unit": unit}


def _fit(letter: str, grade: int, upper: float, lower: float) -> dict[str, Any]:
    return {
        "designation": f"{letter}{grade}",
        "letter": letter,
        "grade": f"IT{grade}",
        "upper": {"value": upper, "unit": "um"},
        "lower": {"value": lower, "unit": "um"},
    }


def hole(
    name: str,
    diameter: float,
    u: float,
    v: float,
    tolerance: float | None,
    fit: dict[str, Any] | None = None,
    depth: float = 3.0,
) -> dict[str, Any]:
    """A through hole along z as a record of layout 2 holds it."""
    # A record whose layout states a hole's depth and kind is given them; one that does not
    # know the two fields is not.
    stated = {"depth": _mm(depth), "kind": "through"} if "depth" in Hole.model_fields else {}
    return {
        **stated,
        "id": name,
        "diameter": _mm(diameter),
        "position": {"u": _mm(u), "v": _mm(v)},
        "axis": _vector(0.0, 0.0, 1.0, "1"),
        "tag": None if fit is None else "sample_tag",
        "fit": fit,
        "position_tolerance": None
        if tolerance is None
        else {"tolerance": _mm(tolerance), "zone": "cylindrical", "datums": ["A"]},
    }


def datum(
    centre: tuple[float, float, float], area: float, corner: tuple[float, float, float]
) -> dict[str, Any]:
    """A datum on a face that looks down (-z), positions along x and y from ``corner``."""
    return {
        "letter": "A",
        "chosen_by": "largest planar face",
        "tie_break": "of two equal faces, the lower one along z",
        "face": {
            "normal": _vector(0.0, 0.0, -1.0, "1"),
            "centre": _vector(*centre, "mm"),
            "area": {"value": area, "unit": "mm**2"},
        },
        "corner": _vector(*corner, "mm"),
        "u": _vector(1.0, 0.0, 0.0, "1"),
        "v": _vector(0.0, 1.0, 0.0, "1"),
    }


#: The plate's lower face, and its four holes 6 mm in from each edge. The deviations are the
#: fits' own for a 3.2 mm hole and are in no STEP file; no row here reads them from a table.
PLATE_DATUM: dict[str, Any] = datum((0.0, 0.0, -1.5), 6567.83, (-55.0, -30.0, -1.5))
PLATE_HOLES: list[dict[str, Any]] = [
    hole("h1", 3.2, 6.0, 6.0, 0.2, _fit("H", 7, 12.0, 0.0)),
    hole("h2", 3.2, 6.0, 54.0, 0.25),
    hole("h3", 3.2, 104.0, 6.0, 0.3, _fit("H", 11, 75.0, 0.0)),
    hole("h4", 3.2, 104.0, 54.0, 0.35, _fit("F", 8, 28.0, 10.0)),
]
#: The block (40 by 40 by 30 mm), its lower face, and its 8 mm hole through the middle.
BLOCK_DATUM: dict[str, Any] = datum((0.0, 0.0, -15.0), 1549.734518, (-20.0, -20.0, -15.0))
BLOCK_HOLES: list[dict[str, Any]] = [
    hole("h1", 8.0, 20.0, 20.0, 0.1, _fit("H", 7, 15.0, 0.0), depth=30.0)
]


def models(
    datum_as_written: dict[str, Any], holes_as_written: list[dict[str, Any]]
) -> tuple[Datum, tuple[Hole, ...]]:
    """The datum and the holes as a record read from its file holds them."""
    return (
        Datum.model_validate_json(json.dumps(datum_as_written)),
        tuple(Hole.model_validate_json(json.dumps(h)) for h in holes_as_written),
    )


def pmi_entry(
    data: bytes, name: str, holes_as_written: list[dict[str, Any]], datum_as_written: dict[str, Any]
) -> dict[str, Any]:
    """What a record says of the STEP file ``data``: the file, its schema, the entities to find."""
    held_datum, held_holes = models(datum_as_written, holes_as_written)
    return {
        "file": {
            "file": name,
            "size": {"value": len(data), "unit": "byte"},
            "sha256": hashlib.sha256(data).hexdigest(),
        },
        "file_schema": FILE_SCHEMA,
        "entities": [
            {"entity": entity, "about": about}
            for entity, about in expected_entities(held_datum, held_holes)
        ],
    }


def said() -> dict[str, Any]:
    """What the kernel's script said when it wrote the committed plate's file."""
    told: dict[str, Any] = json.loads(PLATE_SAID.read_text(encoding="utf-8"))
    return told
