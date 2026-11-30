"""The committed plate's drawing with its record rewritten as layout 2, for a row to doctor.

Nothing in this version writes a record of layout 2, so a row makes one: the committed record's
own fields, its ``schema`` set to 2, and the four fields layout 2 adds. The datum and the holes
are the plate's own (its lower face, its four 3.2 mm holes 6 mm in from each edge). The fit, the
fit table and the PMI file are samples that fill the schema's fields: they are read from no
table and no file, and no row here judges them.
"""

from __future__ import annotations

import copy
import sys
from collections.abc import Callable
from types import ModuleType
from typing import Any

import pytest
from drawing_helpers import Copy

from physgate.build.drawings.check import FEATURE_CHECKS, Context, Finding

PACKAGE = "physgate.build.drawings"


def _mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def _hole(name: str, u: float, v: float, *, fitted: bool) -> dict[str, Any]:
    return {
        "id": name,
        "diameter": _mm(3.2),
        "position": {"u": _mm(u), "v": _mm(v)},
        "axis": {"value": [0.0, 0.0, 1.0], "unit": "1"},
        "tag": "sample_tag" if fitted else None,
        "fit": {
            "designation": "H11",
            "letter": "H",
            "grade": "IT11",
            "upper": {"value": 75.0, "unit": "um"},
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
        "tie_break": "of two equal faces, the lower one along z",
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
    "fit_table": {
        "file": "sample_table.json",
        "source": "a sample that fills the field; read from no table",
        "sha256": "0" * 64,
    },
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
}


def as_layout_2(held: Copy, edit: Callable[[dict[str, Any]], None] | None = None) -> Copy:
    """Rewrite the copy's record as layout 2; ``edit`` then changes what a row tests."""

    def rewrite(record: dict[str, Any]) -> None:
        record["schema"] = 2
        record.update(copy.deepcopy(ADDED))
        if edit is not None:
            edit(record)

    held.record(rewrite)
    return held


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

    def put_all(self, **fails: tuple[str, ...]) -> None:
        for module, _lines in FEATURE_CHECKS:
            self.put(module, fails=fails.get(module, ()))
