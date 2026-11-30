"""The committed features files, read or doctored for a row, and a drawing to hold them to.

``feature_parts`` holds what the kernel's script printed, on a provisioned tool environment, for
four parts' STEP files read back: the chassis plate of ``plate_drawing`` and the three parts of
``feature_part_scripts.py``, with the record the geometry helper wrote for ``offset_plate``.
A row reads one, changes exactly what it tests, and needs no kernel.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from drawing_helpers import FIXTURE, Copy
from layout_2_helpers import ADDED, as_layout_2

from physgate.build.drawings.check import Context, ProjectionRead, SvgRead
from physgate.build.drawings.check_features import (
    TIE_RULE,
    Features,
    check,
    features_file,
    parse_features,
)
from physgate.build.drawings.features import datum_and_holes, text
from physgate.build.drawings.record import DrawingRecordV2, load_part

PARTS = Path(__file__).resolve().parent / "feature_parts"
Edit = Callable[[dict[str, Any]], None]
TOLERANCE = {"tolerance": {"value": 0.2, "unit": "mm"}, "zone": "cylindrical", "datums": ["A"]}


def told(name: str, edit: Edit | None = None) -> dict[str, Any]:
    """The committed features of ``name`` as JSON, after ``edit``."""
    data: dict[str, Any] = json.loads((PARTS / features_file(name)).read_text(encoding="utf-8"))
    if edit is not None:
        edit(data)
    return data


def features(name: str, edit: Edit | None = None) -> Features:
    return parse_features(told(name, edit))


def plate_drawing(root: Path, record: Edit | None = None, beside: Edit | None = None) -> Copy:
    """The plate's drawing as layout 2 with its features file beside it, each after its edit.

    The sample datum's words on a tie are replaced by the rule's own, which is what a writer
    that takes its datum from the features writes.
    """

    def rewrite(held: dict[str, Any]) -> None:
        held["datum"]["tie_break"] = TIE_RULE
        if record is not None:
            record(held)

    made = as_layout_2(Copy(root), rewrite)
    path = write_beside(made.root, "plate", beside)
    data = path.read_bytes()

    def restamp(held: dict[str, Any]) -> None:
        held["files"]["features"]["sha256"] = hashlib.sha256(data).hexdigest()
        held["files"]["features"]["size"]["value"] = len(data)

    made.record(restamp)
    declare(made.root, "plate", declaration(ADDED["datum"], ADDED["holes"]))
    return made


def declaration(datum: dict[str, Any], holes: list[dict[str, Any]]) -> dict[str, Any]:
    """A role's declaration under which the position rule gives each hole above 3 mm 0.2 mm.

    Each such hole is declared a screw's clearance hole whose screw is 0.2 mm under it, at the
    place the record has it; a hole of 3 mm or less, which the fit table has no range for, is
    left undeclared, so it has no tolerance.
    """
    corner, u, v = (datum[key]["value"] for key in ("corner", "u", "v"))
    said = []
    for hole in holes:
        size = hole["diameter"]["value"]
        if size <= 3.0:
            continue
        pu, pv = (hole["position"][key]["value"] for key in ("u", "v"))
        said.append(
            {
                "tag": "screw_clearance",
                "diameter": {"value": size, "unit": "mm"},
                "centre": {
                    "value": [corner[i] + pu * u[i] + pv * v[i] for i in range(3)],
                    "unit": "mm",
                },
                "fastener": {
                    "diameter": {"value": round(size - 0.2, 3), "unit": "mm"},
                    "case": "floating",
                },
            }
        )
    return {"schema": 1, "holes": said}


def declare(root: Path, part: str, said: dict[str, Any] | None) -> None:
    """Write ``said`` as the role's declaration of ``part``'s holes in ``root``; None removes it."""
    path = root / f"{part}.fits.json"
    if said is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(json.dumps(said, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def write_beside(root: Path, name: str, edit: Edit | None = None) -> Path:
    path = root / features_file(name)
    data = json.dumps(told(name, edit), sort_keys=True, separators=(",", ":")) + "\n"
    path.write_text(data, encoding="utf-8", newline="\n")
    return path


def offset_plate(root: Path, record: Edit | None = None, beside: Edit | None = None) -> Context:
    """What the features check is handed for a drawing of ``offset_plate``.

    The record is the plate's with what the two lines read replaced by the offset plate's own:
    its name, its hash, the STEP file its record names, and the datum and holes the rules give
    for its committed features, each hole with the position tolerance the rule gives for the
    declaration written beside the part's record. The other lines'
    files are not there, and the two lines read none of them.
    """
    root.mkdir(parents=True, exist_ok=True)
    part_record = root / "offset_plate.result.json"
    shutil.copyfile(PARTS / "offset_plate.result.json", part_record)
    part = load_part(part_record)
    datum, holes = datum_and_holes(features("offset_plate"))
    held: dict[str, Any] = json.loads((FIXTURE / "plate.drawing.json").read_text("utf-8"))
    held.update(copy.deepcopy(ADDED))
    held["schema"] = 2
    held["part"] = part.part
    held["geometry_hash"] = part.geometry_hash
    held["drawn_from"] = part.step().model_dump(mode="json")
    held["datum"] = datum.model_dump(mode="json")
    held["holes"] = [
        {
            **hole.model_dump(mode="json"),
            "position_tolerance": copy.deepcopy(TOLERANCE) if hole.diameter.value > 3.0 else None,
        }
        for hole in holes
    ]
    declare(root, "offset_plate", declaration(held["datum"], held["holes"]))
    data = write_beside(root, "offset_plate", beside).read_bytes()
    held["files"]["features"] = {
        "file": features_file("offset_plate"),
        "size": {"value": len(data), "unit": "byte"},
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    if record is not None:
        record(held)
    return Context(
        record=DrawingRecordV2.model_validate_json(json.dumps(held)),
        part=part,
        drawing=root / "offset_plate.drawing.json",
        part_record=part_record,
        svg=SvgRead(None, None, "not read by this row"),
        projection=ProjectionRead(None, None, "not read by this row"),
    )


def lines(context: Context) -> dict[str, tuple[str, str]]:
    """Each of the two lines' verdict and words for ``context``."""
    return {finding.check: (finding.verdict, finding.message) for finding in check(context)}


def same_text(found: Features) -> str:
    return text(found)
