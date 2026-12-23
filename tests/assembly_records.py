"""A small complete assembly record for the tests, and the helpers of this checkout as modules."""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

HELPERS = Path(__file__).resolve().parents[1] / "toolenv" / "helpers"
HASH = "sha256:" + "0" * 64


def helper(name: str) -> ModuleType:
    """The helper ``name``, loaded under its own name as on the tool environment's interpreter."""
    spec = importlib.util.spec_from_file_location(name, HELPERS / f"{name}.py")
    assert spec is not None and spec.loader is not None, f"there is no {name} helper"
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def mm(value: Any) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def deg(value: Any) -> dict[str, Any]:
    return {"value": value, "unit": "deg"}


def count(value: Any) -> dict[str, Any]:
    return {"value": value, "unit": "1"}


def piece(name: str, shape: dict[str, Any], at: tuple[float, ...] = (0, 0, 0), **more: Any) -> Any:
    """One piece, of its own item, that does not move unless ``more`` says so."""
    return {
        "id": name,
        "item": name,
        "part_of": None,
        "name": name.replace("_", " "),
        "part_number": None,
        "making": "bought",
        "print_face": None,
        "quantity": count(1),
        "step": 1,
        "moves_with": None,
        "shape": shape,
        "position": mm(list(at)),
        "rotation": deg([0, 0, 0]),
        "not_from_run": [],
    } | more


def exact(name: str, geometry_hash: str = HASH) -> dict[str, Any]:
    return {"kind": "exact", "file": f"exports/{name}.step", "geometry_hash": geometry_hash}


def box(x: float, y: float, z: float, uncertainty: float = 0.0) -> dict[str, Any]:
    return {"kind": "envelope", "box": mm([x, y, z]), "uncertainty": mm(uncertainty)}


def screw(name: str, size: str, length: float, into: str | None, **more: Any) -> dict[str, Any]:
    """One ISO 4762 screw pointing down from the origin unless ``more`` says otherwise."""
    return {
        "id": name,
        "standard": "ISO 4762",
        "size": size,
        "length": mm(length),
        "seat": mm([0, 0, 0]),
        "direction": [0, 0, -1],
        "through": [],
        "into": into,
        "nut": None,
        "washers": [],
        "step": 1,
        "moves_with": None,
        "not_from_run": [],
    } | more


def record(**parts: Any) -> dict[str, Any]:
    """A record with the given lists, and one pose where no pose is given.

    What a small case need not say is filled in: an entry that names nothing as its author's own
    has nothing of the kind, and a thread is in steel.
    """
    parts = {
        name: [
            {"not_from_run": []}
            | ({"material": "steel"} if one.get("kind") == "thread" else {})
            | one
            for one in entries
        ]
        for name, entries in parts.items()
    }
    return {
        "format": "physgate.assembly/1",
        "joints": [],
        "poses": [{"id": "home", "joints": {}, "not_from_run": []}],
        "pieces": [],
        "fasteners": [],
        "relations": [],
    } | parts


FULL: dict[str, Any] = record(
    joints=[
        {
            "id": "pan",
            "parent": None,
            "kind": "turn",
            "point": mm([0, 0, 0]),
            "axis": [0, 0, 1],
        },
        {
            "id": "lift",
            "parent": "pan",
            "kind": "slide",
            "point": mm([0, 0, 0]),
            "axis": [0, 0, 1],
        },
    ],
    poses=[
        {"id": "home", "joints": {}},
        {"id": "turned", "joints": {"pan": deg(45), "lift": mm(2)}},
    ],
    pieces=[
        piece("plate", exact("plate"), making="printed", print_face="-z"),
        piece("lid", box(10, 10, 2, 0.5), (0, 0, 5), moves_with="lift"),
        piece(
            "motor",
            {
                "kind": "envelope",
                "cylinder": {"diameter": mm(12), "length": mm(20)},
                "uncertainty": mm(0.1),
            },
        ),
    ],
    fasteners=[
        screw(
            "sw_1",
            "M2",
            12,
            "plate",
            through=["lid"],
            nut={"standard": "ISO 4032", "at": mm(6), "flat": [1, 0, 0]},
            washers=[{"standard": "ISO 7089", "under": "head"}],
        )
    ],
    relations=[
        {"kind": "thread", "a": "sw_1", "b": "plate", "engagement": mm(4)},
        {"kind": "clearance", "a": "lid", "b": "motor", "at_least": mm(1), "poses": ["turned"]},
        {"kind": "press_fit", "a": "motor", "b": "plate", "interference": mm(0.02), "reason": "r"},
        {
            "kind": "crush",
            "a": "lid",
            "b": "plate",
            "depth": mm(0.5),
            "direction": [0, 0, 1],
            "reason": "foam",
        },
        {"kind": "held", "a": "lid", "b": "motor", "gap": mm(1), "reason": "a strap"},
        {
            "kind": "gear_mesh",
            "a": "plate",
            "b": "lid",
            "axis": [0, 0, 1],
            "centre_a": mm([0, 0, 0]),
            "centre_b": mm([20, 0, 0]),
            "module": mm(1),
            "teeth_a": count(20),
            "teeth_b": count(20),
            "reason": "the pan drive",
        },
        {"kind": "other_gears", "a": "motor", "b": "lid", "reason": "a bevel pair"},
    ],
)


def full() -> dict[str, Any]:
    return copy.deepcopy(FULL)
