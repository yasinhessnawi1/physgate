"""The committed plate's drawing with its record rewritten as layout 2, for a row to doctor.

Nothing in this version writes a record of layout 2, so a row makes one: the committed record's
own fields, its ``schema`` set to 2, and the four fields layout 2 adds. The datum and the holes
are the plate's own (its lower face, its four 3.2 mm holes 6 mm in from each edge), as the
kernel reported them of the plate's STEP file on a provisioned tool environment: that report is
``feature_parts/plate.features.json``, and it is put beside the record and named in it, as a
writer does. The one fitted hole's fit is the shipped table's for a sliding hole declared 3.2 mm
and the fit table is the shipped one, so the sheet of layout 2 can be drawn from the record; the
position tolerance's value and the PMI file are samples that fill the schema's fields, read
from no rule and no file, and no row here judges them. The sheet beside the record is then
drawn again from it (:func:`redraw`), as a writer's is: the ``file`` line holds the SVG to the
sheet the record draws, so a record changed without its sheet fails there as well.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.abc
import importlib.machinery
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from drawing_helpers import Copy

from physgate.build.drawings import fits, sheet
from physgate.build.drawings.check import FEATURE_CHECKS, Context, Finding
from physgate.build.drawings.record import (
    DrawingRecordV2,
    RecordError,
    load_drawing,
    parse_projection,
)

PACKAGE = "physgate.build.drawings"
#: What the kernel reported of the plate's STEP file, as a writer puts it beside the record.
FEATURES = Path(__file__).resolve().parent / "feature_parts" / "plate.features.json"
FEATURES_FILE = "plate.features.json"
#: How one face is taken among equal ones, in the words every datum is written with.
TIE_RULE = (
    "of faces whose areas are equal to 0.001 mm**2, the one whose centre is lowest along z, "
    "then along y, then along x: of two equal faces the lower is the one the part rests on"
)


def _mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def _hole(name: str, u: float, v: float, *, fitted: bool) -> dict[str, Any]:
    return {
        "id": name,
        "diameter": _mm(3.2),
        "nominal": _mm(3.2) if fitted else None,
        "position": {"u": _mm(u), "v": _mm(v)},
        "axis": {"value": [0.0, 0.0, 1.0], "unit": "1"},
        "depth": _mm(3.0),
        "kind": "through",
        "tag": "sliding" if fitted else None,
        "fit": {
            "designation": "H7",
            "letter": "H",
            "grade": "IT7",
            "upper": {"value": 12.0, "unit": "um"},
            "lower": {"value": 0.0, "unit": "um"},
        }
        if fitted
        else None,
        "position_tolerance": {"tolerance": _mm(0.2), "zone": "cylindrical", "datums": ["A"]},
    }


ADDED: dict[str, Any] = {
    "datum": {
        "letter": "A",
        "chosen_by": "largest planar face",
        "tie_break": TIE_RULE,
        "face": {
            "normal": {"value": [0.0, 0.0, -1.0], "unit": "1"},
            "centre": {"value": [0.0, 0.0, -1.5], "unit": "mm"},
            "area": {"value": 6567.83, "unit": "mm**2"},
        },
        "corner": {"value": [-55.0, -30.0, -1.5], "unit": "mm"},
        "u": {"value": [1.0, 0.0, 0.0], "unit": "1"},
        "v": {"value": [0.0, 1.0, 0.0], "unit": "1"},
    },
    "holes": [
        _hole("h1", 6.0, 6.0, fitted=True),
        _hole("h2", 6.0, 54.0, fitted=False),
        _hole("h3", 104.0, 6.0, fitted=False),
        _hole("h4", 104.0, 54.0, fitted=False),
    ],
    "fit_table": fits.recorded_fit_table(fits.shipped_table()).model_dump(mode="json"),
    "pmi": {
        "file": {
            "file": "plate.pmi.step",
            "size": {"value": 1, "unit": "byte"},
            "sha256": "1" * 64,
        },
        "file_schema": "a sample that fills the field",
        "entities": [
            {"entity": "DATUM", "about": "datum"},
            {"entity": "POSITION_TOLERANCE", "about": "h1"},
        ],
    },
    # The plate is its whole box with its holes: nothing is left without a dimension.
    "not_dimensioned": [],
}


def as_layout_2(held: Copy, edit: Callable[[dict[str, Any]], None] | None = None) -> Copy:
    """Rewrite the copy's record as layout 2; ``edit`` then changes what a row tests."""
    told = FEATURES.read_bytes()
    (held.root / FEATURES_FILE).write_bytes(told)

    def rewrite(record: dict[str, Any]) -> None:
        record["schema"] = 2
        record.update(copy.deepcopy(ADDED))
        record["files"]["features"] = {
            "file": FEATURES_FILE,
            "size": {"value": len(told), "unit": "byte"},
            "sha256": hashlib.sha256(told).hexdigest(),
        }
        if edit is not None:
            edit(record)

    held.record(rewrite)
    redraw(held)
    return held


def redraw(held: Copy) -> bool:
    """Draw the copy's sheet again from its record and name it there, as a writer does.

    False, and nothing written, when no sheet can be drawn from the record as it stands (it
    is not a record of layout 2, it has no datum, a fit is not the table's): where the record
    is read at all, the ``file`` line then says so.
    """
    try:
        record = load_drawing(held.drawing)
        if not isinstance(record, DrawingRecordV2):
            return False
        projection = parse_projection(
            json.loads((held.root / record.files.projection.file).read_text(encoding="utf-8"))
        )
        svg = sheet.drawn(record, projection).encode("utf-8")
    except (RecordError, OSError, ValueError):
        return False
    held.svg.write_bytes(svg)

    def stamp(told: dict[str, Any]) -> None:
        told["files"]["svg"]["sha256"] = hashlib.sha256(svg).hexdigest()
        told["files"]["svg"]["size"]["value"] = len(svg)

    held.record(stamp)
    return True


class StandIns:
    """Check modules a row puts in the listed modules' places, and what each was handed."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch
        self.asked: list[str] = []
        self.handed: list[Context] = []

    def put(
        self,
        module: str,
        *,
        fails: tuple[str, ...] = (),
        names: tuple[str, ...] | None = None,
        answer: Callable[[Context], object] | None = None,
    ) -> None:
        """Put a stand-in at ``module``: its lines pass but ``fails``, or it gives ``answer``."""
        lines = dict(FEATURE_CHECKS)[module]
        stand_in = ModuleType(f"{PACKAGE}.{module}")

        def check(context: Context) -> object:
            self.asked.append(module)
            self.handed.append(context)
            if answer is not None:
                return answer(context)
            return tuple(
                Finding(line, "fails" if line in fails else "passes", f"{line} as stood in")
                for line in lines
            )

        stand_in.CHECKS = lines if names is None else names  # type: ignore[attr-defined]
        stand_in.check = check  # type: ignore[attr-defined]
        self._monkeypatch.setitem(sys.modules, stand_in.__name__, stand_in)
        # ``import package.module as name`` binds the package's attribute where there is one,
        # which is the real module once anything has imported it.
        self._monkeypatch.setattr(sys.modules[PACKAGE], module, stand_in, raising=False)

    def put_all(self, **fails: tuple[str, ...]) -> None:
        for module, _lines in FEATURE_CHECKS:
            self.put(module, fails=fails.get(module, ()))


class _Lacking(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Finds one module, which on being loaded lacks another: there, and not importable."""

    def __init__(self, name: str) -> None:
        self._name = name

    def find_spec(self, fullname: str, path: object, target: object = None) -> Any:  # noqa: ANN401
        del path, target
        if fullname != self._name:
            return None
        return importlib.machinery.ModuleSpec(fullname, self)

    def create_module(self, spec: object) -> None:
        del spec

    def exec_module(self, module: object) -> None:
        del module
        raise ModuleNotFoundError("No module named 'something_else'", name="something_else")


def there_but_lacking(monkeypatch: pytest.MonkeyPatch, module: str) -> None:
    """Make the package's ``module`` one that is there and lacks another module it imports."""
    name = f"{PACKAGE}.{module}"
    monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(sys, "meta_path", [_Lacking(name), *sys.meta_path])
