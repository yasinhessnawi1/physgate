"""A small made-up build guide, for the guide's own tests, the server's and the browser's.

A tray stand: one printed plate with two holes, two screws with a washer and a nut each, and a
bought sensor on it that hangs a small plug in its wire. Nobody designed it; every number is made
up here, and it is shaped like the guide of a real build so that each rule has something to hold.
:func:`guide_data` is the guide as data, which a test changes in one place; :func:`plant_guide`
writes it with its files into a run's ``build_guide`` folder.
"""

from __future__ import annotations

import functools
import hashlib
import json
import shutil
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ui_models_rig import STEP, glb_bytes

from physgate.build.guide.aside import notes, troubles
from physgate.build.guide.cutting import CELLS_OUT, with_cells_out
from physgate.build.guide.folder import guide_of
from physgate.build.guide.power import (
    after_yes,
    checks,
    has_to_wait,
    look_at_parts,
    look_first,
    program,
    tests,
    to_look_at,
    wiring_words,
)
from physgate.build.guide.said import is_own_word
from physgate.build.guide.schema import Called, DoList, DoStep, FromRun, Guide, OpenPoint
from physgate.build.guide.source import FIRST_TESTS, PERSON, PERSON_TITLE, PUT_IN, needs_person
from physgate.build.guide.stops import BATTERY_IN, questions
from physgate.build.guide.warnings import SOLDER_FIRST, dangerous, warned

COMMIT = "0123456789abcdef0123456789abcdef01234567"
AFTER = {"kind": "written_after_the_run_by_an_ai"}
#: A place the run's assembly has a little lower.
ADJUSTED = {
    "kind": "adjusted_after_the_run",
    "file": "modules/stand/assembly.py",
    "axis": "z",
    "by": {"value": 0.4, "unit": "mm"},
}
#: The maker's file the sensor names: the bytes are the model rig's own stand-in STEP file.
MAKER_STEP = STEP
Triangle = tuple[tuple[float, float, float], ...]
Edit = Callable[[dict[str, Any]], None]


def run_file(name: str) -> dict[str, str]:
    return {"kind": "run", "file": name}


def maker_page(title: str) -> dict[str, str]:
    return {"kind": "maker", "title": title, "url": "https://maker.example/part"}


def mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def at(x: float, y: float, z: float) -> dict[str, Any]:
    return {"value": [x, y, z], "unit": "mm"}


def turn(x: float, y: float, z: float) -> dict[str, Any]:
    return {"value": [x, y, z], "unit": "deg"}


def deg(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "deg"}


def pieces(n: int) -> dict[str, Any]:
    return {"value": n, "unit": "piece"}


def box_triangles(low: tuple[float, ...], high: tuple[float, ...]) -> list[Triangle]:
    """A closed box's twelve triangles, in millimetres with z up."""
    corners = [
        (x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])
    ]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return [
        tuple(corners[i] for i in three) for a, b, c, d in faces for three in ((a, b, c), (a, c, d))
    ]


def mesh_glb(triangles: list[Triangle], name: str = "plate") -> bytes:
    """A GLB file of ``triangles`` given in millimetres with z up, as the converter writes one."""
    points = [p for triangle in triangles for p in triangle]
    metres = [(x / 1000, z / 1000, -y / 1000) for x, y, z in points]
    body = b"".join(struct.pack("<3f", *p) for p in metres)
    body += struct.pack(f"<{len(points)}I", *range(len(points)))
    low, high = ([f(p[i] for p in metres) for i in range(3)] for f in (min, max))
    size = 12 * len(points)
    scene = {
        "asset": {"version": "2.0", "generator": "a test's hand"},
        "buffers": [{"byteLength": len(body)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": size},
            {"buffer": 0, "byteOffset": size, "byteLength": 4 * len(points)},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(points),
                "type": "VEC3",
                "min": low,
                "max": high,
            },
            {"bufferView": 1, "componentType": 5125, "count": len(points), "type": "SCALAR"},
        ],
        "meshes": [{"name": name, "primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0, "name": name}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    return glb_bytes(scene, body)


def plate_triangles() -> list[Triangle]:
    """The printed plate, 60 by 40 by 4 mm from z = 0, with a square hole at x = -20 and x = 20.

    Each hole is 4 mm wide. The plate is built of solid strips that meet, each a closed box.
    """
    strips = [((-30.0, -22.0)), ((-18.0, 18.0)), ((22.0, 30.0))]
    found: list[Triangle] = []
    for x0, x1 in strips:
        found += box_triangles((x0, -20.0, 0.0), (x1, 20.0, 4.0))
    for middle in (-20.0, 20.0):
        for y0, y1 in ((-20.0, -2.0), (2.0, 20.0)):
            found += box_triangles((middle - 2, y0, 0.0), (middle + 2, y1, 4.0))
    return found


PROGRAM = b"// a made-up program\nvoid setup() {}\nvoid loop() {}\n"


def stl_text(triangles: list[Triangle], name: str = "plate") -> bytes:
    """An STL file of ``triangles`` in its text form, as a slicer opens it."""
    lines = [f"solid {name}"]
    for triangle in triangles:
        corners = [f"vertex {x:g} {y:g} {z:g}" for x, y, z in triangle]
        lines += ["facet normal 0 0 0", "outer loop", *corners, "endloop", "endfacet"]
    return "\n".join([*lines, f"endsolid {name}", ""]).encode()


PRINT = stl_text(plate_triangles())
#: The files of the run the guide says its entries come from, in the run's merged work.
RUN_FILES = {
    "modules/stand/assembly.py": b"# a made-up assembly\n",
    "modules/stand/results/parts.tsv": b"plate\t1\n",
    "modules/wiring/stand.kicad_sch": b"(kicad_sch)\n",
}
FILES = {
    "parts/plate.glb": (mesh_glb(plate_triangles()), "Plate, for the 3D view"),
    "print/plate.stl": (PRINT, "Plate, to print"),
    "programs/check.ino": (PROGRAM, "The check program"),
}

#: The plate's file by its sha256, as a route is asked for it.
PLATE_SHA256 = hashlib.sha256(FILES["parts/plate.glb"][0]).hexdigest()


def _cylinder(radius: float, length: float, z: float, bore: float | None = None) -> dict[str, Any]:
    held = {"kind": "cylinder", "radius": mm(radius), "length": mm(length), "centre": at(0, 0, z)}
    return held if bore is None else {**held, "bore": mm(bore)}


def _part(name: str, title: str, count: int, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"id": name, "name": title, "count": pieces(count), "source": AFTER, **more}


def _placed(name: str, part: str, position: dict[str, Any], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "id": name,
        "part": part,
        "position": position,
        "rotation": turn(0, 0, 0),
        "source": run_file("modules/stand/assembly.py"),
        **more,
    }


def guide_data() -> dict[str, Any]:
    """The made-up guide, which passes every rule: with the stop that every such guide has."""
    held: dict[str, Any] = json.loads(_guide_text())
    return held


@functools.cache
def _guide_text() -> str:
    return json.dumps(warned_data(_own_guide_data()))


def _own_guide_data() -> dict[str, Any]:
    """The same with nothing in it that the program writes into every guide with electrics."""
    sides = (("left", -20.0), ("right", 20.0))
    instances = [_placed("plate", "plate", at(0, 0, 0))]
    for side, x in sides:
        instances += [
            _placed(f"washer_{side}", "washer", at(x, 0, 4.25)),
            _placed(f"screw_{side}", "screw", at(x, 0, 4.5)),
            _placed(f"nut_{side}", "nut", at(x, 0, -1.2)),
        ]
    instances += [
        _placed("sensor", "sensor", at(0, 0, 4)),
        _placed("plug", "plug", at(0, 30, 20), hangs="It hangs in its own wire."),
    ]
    camera = {
        "target": at(0, 0, 2),
        "azimuth": deg(40),
        "elevation": deg(30),
        "distance": mm(260),
    }

    def step(name: str, title: str, arrivals: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "id": name,
            "title": title,
            "text": ["Do this first.", "Then do that."],
            "right_when": "Nothing wobbles.",
            "arrivals": arrivals,
            "camera": camera,
            "source": AFTER,
        }

    def move(names: list[str], *start: float) -> dict[str, Any]:
        return {"instances": names, "start": at(*start)}

    def pair(name: str) -> list[str]:
        return [f"{name}_{side}" for side, _ in sides]

    held: dict[str, Any] = {
        "kind": "build_guide",
        "schema": 2,
        "run": {
            "state": "finished",
            "commit": COMMIT,
            "modules": [{"module": "stand", "merged": True}],
        },
        "joints": "plugged",
        "title": "Build a small stand",
        "summary": "A plate, two screws and a sensor.",
        "facts": [
            {
                "label": "Finished weight",
                "value": {"value": 0.05, "unit": "kg"},
                "source": run_file("modules/stand/results/parts.tsv"),
            }
        ],
        "notes": [{"title": "Take your time", "text": "Nothing here is urgent.", "source": AFTER}],
        "changes": [{"title": "A longer screw", "text": "It is easier to find.", "source": AFTER}],
        "files": [
            {
                "file": name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "size": {"value": len(data), "unit": "byte"},
                "what": what,
            }
            for name, (data, what) in FILES.items()
        ],
        "parts": [
            _part("plate", "Plate", 1, role="printed", file="parts/plate.glb"),
            _part(
                "screw",
                "Screw M3 × 10",
                2,
                role="fastener",
                shape=[_cylinder(1.5, 10, -5), _cylinder(2.75, 3, 1.5)],
                drawn={"name": "screw_socket", "sizes": {"length": mm(10)}},
            ),
            _part(
                "washer",
                "Washer M3",
                2,
                role="fastener",
                shape=[_cylinder(3.5, 0.5, 0, 3.2)],
                drawn={
                    "name": "washer",
                    "sizes": {"outer": mm(7), "inner": mm(3.2), "height": mm(0.5)},
                },
            ),
            _part(
                "nut",
                "Nut M3",
                2,
                role="fastener",
                shape=[_cylinder(2.9, 2.4, 0, 2.6)],
                drawn={"name": "nut", "sizes": {"across_flats": mm(5.5), "height": mm(2.4)}},
            ),
            _part(
                "sensor",
                "Sensor",
                1,
                role="bought",
                shape=[{"kind": "box", "size": at(16, 12, 6), "centre": at(0, 0, 3)}],
                drawn={"name": "tb6612_carrier", "sizes": {}},
                maker={
                    "source": maker_page("Sensor 3D model"),
                    "step_sha256": hashlib.sha256(MAKER_STEP).hexdigest(),
                    "file": "sensor.step",
                    "position": at(0, 0, 0),
                    "rotation": turn(0, 0, 0),
                },
            )
            | {"source": maker_page("Sensor datasheet")},
            _part(
                "plug",
                "Plug",
                1,
                role="bought",
                shape=[{"kind": "box", "size": at(6, 6, 6), "centre": at(0, 0, 0)}],
                drawn={"name": "xt60_socket", "sizes": {}},
            ),
        ],
        "instances": instances,
        "front": {"forward": "+y", "at": "plug"},
        "fits": [
            {
                "parts": ["nut", "screw"],
                "most": {"value": 6, "unit": "mm**3"},
                "reason": "The screw's thread turns into the nut's.",
                "source": AFTER,
            }
        ],
        "cables": [
            {
                "id": "lead",
                "name": "Sensor lead",
                "colour": "red_wire",
                "width": mm(1.2),
                "points": [at(0, 6, 8), at(0, 20, 16), at(0, 27, 20)],
                "step": "sensor_on",
                "source": AFTER,
            }
        ],
        "assembly": [
            step("plate_down", "Plate on the table", [move(["plate"], 0, 0, 40)]),
            step(
                "screws_in",
                "Screws in",
                [
                    move(pair("washer") + pair("screw"), 0, 0, 30),
                    move(pair("nut"), 0, 0, -30),
                ],
            )
            | {"warning": "Do not use a longer screw.", "tools": ["Hex key 2.5 mm"]},
            step("sensor_on", "Sensor on the plate", [move(["sensor", "plug"], 0, 0, 40)])
            | {"link": "wire"},
        ],
        "shopping": [
            {
                "id": "fasteners",
                "group": "Screws",
                "name": "Screws, washers and nuts",
                "why": "They hold the stand together.",
                "lab": True,
                "gives": [{"part": p, "count": pieces(2)} for p in ("screw", "washer", "nut")],
                "source": AFTER,
            },
            {
                "id": "sensor",
                "group": "Electronics",
                "name": "Sensor with its plug",
                "why": "It feels what happens.",
                "price": {"value": 12.5, "unit": "NOK"},
                "shops": [{"name": "A shop", "url": "https://shop.example/sensor"}],
                "gives": [{"part": p, "count": pieces(1)} for p in ("sensor", "plug")],
                "source": maker_page("A shop"),
            },
            {
                "id": "meter",
                "group": "Tools",
                "name": "Multimeter, and hex keys",
                "why": "To check the wires.",
                "lab": True,
                "supplies": ["multimeter", "hex_keys"],
                "source": AFTER,
            },
        ],
        "print_settings": [
            {"name": "Layers", "value": mm(0.2), "source": AFTER},
            {"name": "Plastic", "value": "PLA", "source": AFTER},
        ],
        "print_note": "Clean the holes.",
        "prints": [
            {
                "part": "plate",
                "count": pieces(1),
                "text": "Lies flat.",
                "file": "print/plate.stl",
                "source": AFTER,
            }
        ],
        "wiring_warning": f"{SOLDER_FIRST} Plus and minus must never touch.",
        "rails": [{"name": "GND", "colour": "black_wire"}],
        "wiring": [
            {
                "id": "power",
                "title": "Sensor power",
                "left": "Plug",
                "right": "Sensor",
                "left_part": "plug",
                "right_part": "sensor",
                "wires": [
                    {"start": "contact marked +", "end": "VCC", "colour": "red_wire"},
                    {"start": "contact marked \u2212", "end": "GND", "colour": "white_wire"},
                ],
                "source": run_file("modules/wiring/stand.kicad_sch"),
            }
        ],
        "wiring_checks": {
            "id": "meter",
            "title": "Check with a multimeter",
            "steps": [
                {
                    "id": "beep",
                    "title": "Beep",
                    "text": "Touch the tips.",
                    "shows": [{"kind": "supply", "supply": "multimeter_beep"}],
                    "source": AFTER,
                },
            ],
        },
        "program": [
            {
                "id": "load",
                "title": "Load the program",
                "steps": [
                    {
                        "id": "upload",
                        "title": "Upload",
                        "text": "Press the arrow.",
                        "right_when": "It says done.",
                        "file": "programs/check.ino",
                        "source": AFTER,
                    }
                ],
            }
        ],
        "tests": [
            {
                "id": "try",
                "title": "Try it",
                "intro": (
                    "Nobody has checked which way its motors turn. They may turn the other way "
                    "than its program expects."
                ),
                "steps": [
                    {
                        "id": "wave",
                        "title": "Wave",
                        "text": "Wave at the sensor.",
                        "key": "1",
                        "right_when": "It answers.",
                        "shows": [
                            {"kind": "part", "part": "sensor"},
                            {
                                "kind": "build",
                                "azimuth": deg(40),
                                "elevation": deg(20),
                                "arrows": [
                                    {"kind": "tilt_forward"},
                                    {"kind": "points_at", "at": "sensor"},
                                ],
                            },
                        ],
                        "source": AFTER,
                    }
                ],
            }
        ],
        "troubles": [
            {
                "see": "Nothing happens",
                "reason": "No power",
                "fix": "Look for a loose wire.",
                "source": AFTER,
            }
        ],
    }
    for one in (*held["parts"], *held["shopping"]):
        one["safety"] = {"category": "none"}
    for one in held["assembly"]:
        one["before"] = [CELLS_OUT]
    return held


def first_guide_data() -> dict[str, Any]:
    """The same guide in the first version of the layout, which had no run and no safety."""
    held = _own_guide_data() | {"schema": 1}
    for name in ("run", "joints"):
        del held[name]
    for one in (*held["parts"], *held["shopping"]):
        del one["safety"]
    for one in held["assembly"]:
        del one["before"]
    # That version asked for no marks of a plug.
    for wire, start in zip(held["wiring"][0]["wires"], ("Plus", "Minus"), strict=True):
        wire["start"] = start
    return held


#: The new guide's files: the old one's, and the bracket's model and the file it is cut to.
BRACKET = mesh_glb(box_triangles((-8.0, -6.0, 0.0), (8.0, 6.0, 1.5)), "bracket")
NEW_FILES = FILES | {
    "parts/bracket.glb": (BRACKET, "Bracket, for the 3D view"),
    "making/bracket.step": (STEP, "Bracket, to cut and bend"),
}
#: What the new guide lists of its parts, whose size the made-up design does not record.
_UNSIZED: dict[str, tuple[str, dict[str, Any] | None]] = {
    "battery": (
        "LiPo battery",
        {
            "category": "lithium_battery",
            "rating": {"value": 7.4, "unit": "V"},
            "can_give": {"value": 20, "unit": "A"},
        },
    ),
    "fuse": (
        "Fuse",
        {
            "category": "fuse",
            "rating": {"value": 2, "unit": "A"},
            "breaks": {"value": 1000, "unit": "A"},
        },
    ),
    "capacitor": (
        "Capacitor 100 uF",
        {"category": "polarised_capacitor", "polarity": {"plus": "+5V", "minus": "GND"}},
    ),
    "motor": ("Motor", {"category": "motor"}),
    "tape": ("Strange tape", None),
}


def new_guide_data() -> dict[str, Any]:
    """The same stand with dangers in it, and with no safety warning in it yet.

    It has more: a bracket cut from metal over the sensor, and five parts of no recorded size or
    place, each with a danger of its own but the last, which nobody judged.
    """
    held = _own_guide_data()
    held["run"] = {
        "state": "finished_with_open_points",
        "commit": COMMIT,
        "modules": [{"module": "stand", "merged": True}],
    }
    held["open_points"] = [
        {
            "title": "The stand may tip",
            "text": "Its own record says so.",
            "source": {"kind": "run_log", "line": {"value": 12, "unit": "line"}},
        }
    ]
    held["found_after"] = [
        {
            "what": "misfit",
            "title": "The holes of a plate do not meet its screw",
            "text": "The screw is thicker than the hole. If they do not go together, stop and "
            "ask someone who knows the design: do not force them.",
            "source": {"kind": "found_after_the_run_by_a_fit_check"},
            "step": held["assembly"][1]["id"],
        }
    ]
    held["troubles"][0]["source"] = {"kind": "written_after_the_run_by_code"}
    held["files"] += [
        {
            "file": name,
            "sha256": hashlib.sha256(NEW_FILES[name][0]).hexdigest(),
            "size": {"value": len(NEW_FILES[name][0]), "unit": "byte"},
            "what": NEW_FILES[name][1],
        }
        for name in NEW_FILES.keys() - FILES.keys()
    ]
    held["files"].sort(key=lambda one: one["file"])
    held["parts"].append(
        _part("bracket", "Bracket", 1, role="made", file="parts/bracket.glb")
        | {"safety": {"category": "cut_metal"}}
    )
    held["parts"] += [
        _part(name, title, 1, role="bought", safety=safety)
        for name, (title, safety) in _UNSIZED.items()
    ]
    held["instances"].append(
        _placed("bracket", "bracket", at(0, 0, 10)) | {"source": {"kind": "arranged_after_the_run"}}
    )
    held["assembly"].append(
        {
            "id": "bracket_on",
            "title": "Bracket on the sensor",
            "before": [CELLS_OUT],
            "text": [
                "Stop here. Ask someone who knows the design how it is held, before you go on.",
                "Lay it on.",
                "Lay it on.",
            ],
            "remarks": ["Its wires hold the capacitor."],
            "unshown": [
                {
                    "source": {"kind": "run", "file": "modules/stand/assembly.py"},
                    "first": {"value": 12, "unit": "line"},
                    "last": {"value": 14, "unit": "line"},
                }
            ],
            "right_when": "It lies flat.",
            "arrivals": [{"instances": ["bracket"], "start": at(0, 0, 40)}],
            "camera": held["assembly"][0]["camera"],
            "source": AFTER,
            "stops": True,
        }
    )
    held["wiring"].append(
        {
            "id": "battery",
            "title": "The battery, last of all",
            "left": "LiPo battery",
            "right": "The shared joints",
            "left_part": "battery",
            "right_part": None,
            "wires": [{"start": "+", "end": "/PACK", "colour": "red_wire"}],
            "text": "Do not make this joint yet.",
            "source": run_file("modules/wiring/stand.kicad_sch"),
            "stops": True,
        }
    )
    held["wiring"].append(
        {
            "id": "fuse",
            "title": "The fuse",
            "left": "Fuse",
            "right": "The shared joints",
            "left_part": "fuse",
            "right_part": None,
            "wires": [
                {"start": "end 1", "end": "/PACK", "colour": "red_wire"},
                {"start": "end 2", "end": "+5V", "colour": "orange_wire"},
            ],
            "source": run_file("modules/wiring/stand.kicad_sch"),
        }
    )
    held["battery_plug"] = {"name": "Plug", "pack": "XT60-F", "robot": "XT60-M"}
    held["wiring_checks"]["steps"].append(
        {
            "id": "wait",
            "title": "Leave the battery unplugged",
            "text": "Test says when.",
            "source": AFTER,
            "stops": True,
        }
    )
    for name in ("program", "tests"):
        held[name][0]["steps"].append(
            {
                "id": f"{name}_waits",
                "title": "Stop here: connect no power",
                "text": "Step 4 of Assemble stops with a question.",
                "source": AFTER,
                "stops": True,
            }
        )
    (moved,) = [one for one in held["instances"] if one["id"] == "nut_left"]
    moved["source"] = ADJUSTED
    (sensor,) = [one for one in held["instances"] if one["id"] == "sensor"]
    sensor["unsure"] = "The design does not record which way round it sits."
    sensor["sized"] = "The design gives its size as 9 × 9 mm; this part is 10 × 10 mm."
    held["unplaced"] = [
        {
            "part": name,
            "count": pieces(1),
            "why": "The design names it and gives it no place.",
            "step": "bracket_on",
            "source": run_file("modules/wiring/stand.kicad_sch"),
        }
        for name in _UNSIZED
    ]
    held["shopping"] += [
        {
            "id": name,
            "group": "Power",
            "name": title,
            "why": "The design names it.",
            "price": {"value": 3.5, "unit": "GBP"},
            "gives": [{"part": name, "count": pieces(1)}],
            "safety": safety,
            "source": maker_page("A shop"),
        }
        for name, (title, safety) in _UNSIZED.items()
    ]
    held["making"] = [
        {
            "part": "bracket",
            "count": pieces(1),
            "material": "Aluminium, 1.5 mm",
            "text": "Cut it out.",
            "file": "making/bracket.step",
            "source": AFTER,
        }
    ]
    held["power_nets"] = [
        {
            "name": "+5V",
            "returns": "GND",
            "volts": {"value": 5, "unit": "V"},
            "current": "dc",
            "source": run_file("modules/wiring/stand.kicad_sch"),
        }
    ]
    held["joints"] = "soldered"
    held["wording"] = "newer"
    return held


def unfinished_guide_data() -> dict[str, Any]:
    """The new guide of a run whose stand was never merged: what to get and to wire, no assembly."""
    held = new_guide_data()
    held["run"] = {
        "state": "unfinished",
        "commit": COMMIT,
        "modules": [
            {"module": "stand", "merged": False, "shows": "2 rounds, never reviewed."},
            {"module": "wiring", "merged": True},
        ],
        "why": ["The module stand was never merged."],
    }
    for name in ("instances", "assembly", "cables", "unplaced", "fits", "facts"):
        held[name] = []
    del held["front"]
    held["found_after"][0]["step"] = None
    held["tests"][0]["steps"][0]["shows"].pop()
    for one in (*held["making"], *held["power_nets"]):
        one["source"] = AFTER
    return held


def _asked_first(guide: Guide) -> Guide:
    """``guide`` with the open point that every one with electrics has, first of all."""
    if not needs_person(guide) or any(one.title == PERSON_TITLE for one in guide.open_points):
        return guide
    where = FromRun(kind="run", file="modules/wiring/stand.kicad_sch")
    point = OpenPoint(title=PERSON_TITLE, text=PERSON, source=where)
    run = guide.run
    if run is not None and run.state == "finished":
        run = run.model_copy(update={"state": "finished_with_open_points"})
    return guide.model_copy(update={"open_points": (point, *guide.open_points), "run": run})


def with_its_power(guide: Guide) -> Guide:
    """``guide`` with every check and every stop that a design with electrics has to have.

    They are the program's own sentences, so the made-up guide takes them from the program. What it
    has to do beside them stays before them, and its own lines on stopping give way to them.
    """
    guide = _asked_first(guide)
    if dangerous(guide):
        return guide
    sides = [(s, p) for one in guide.wiring
             for s, p in ((one.left, one.left_part), (one.right, one.right_part))]  # fmt: skip
    tied = tuple(dict.fromkeys(name for name, part in sides if part is not None))
    guide = guide.model_copy(update={"tied_by_number": tied})
    whole = guide.model_copy(
        update={
            "wiring": tuple(
                one
                if has_to_wait(guide, one) is None
                else one.model_copy(update={"text": wiring_words(guide, one), "stops": True})
                for one in guide.wiring
            )
        }
    )
    # The made-up design has no other name for what the guide calls just "Fuse".
    called = tuple(
        Called(name=one, said=None, named=False) for one in to_look_at(whole) if is_own_word(one)
    )
    whole = whole.model_copy(update={"called": called})
    whole = whole.model_copy(update={"wiring_first": look_at_parts(whole)})
    asked = " ".join(questions(whole))
    look = look_first(whole)
    waits = bool(questions(whole))

    def stopped(one: DoStep) -> DoStep:
        return one.model_copy(update={"text": asked}) if one.stops and asked else one

    def own(steps: tuple[DoStep, ...]) -> tuple[DoStep, ...]:
        return tuple(one for one in steps if not one.stops)

    def behind_it(one: DoList, ours: DoList | None) -> DoList:
        """``one`` behind the stop: such a page has no title and no head but the program's own."""
        title = PUT_IN if one.id == BATTERY_IN else FIRST_TESTS
        head: dict[str, object] = {"title": title, "intro": None}
        if ours is not None and one.id != BATTERY_IN:
            head = {"title": ours.title, "intro": ours.intro}
        head["warning"] = None
        return after_yes(whole, one.model_copy(update=head))

    def behind(name: str, held: tuple[DoList, ...]) -> tuple[DoList, ...]:
        """The lists of one page, behind the stop where they do not stop by themselves."""
        if not held or look is None or any(PERSON in one.text for one in held[-1].steps):
            return held
        steps = tuple(one.model_copy(update={"id": f"{name}_{one.id}"}) for one in look.steps)
        if held[-1].steps[-1].stops:
            last = held[-1].model_copy(update={"steps": (*held[-1].steps, *steps)})
            return (*held[:-1], last)
        stop = look.model_copy(update={"steps": steps})
        if name != "tests":
            stop = stop.model_copy(update={"id": f"{name}_waits"})
        return (stop, *(behind_it(one, first) for one in held))

    lists, first = checks(whole), tests(whole)
    if whole.wiring_checks is not None and lists is not None:
        listed = whole.wiring_checks
        steps = (*own(listed.steps), *lists.steps)
        whole = whole.model_copy(
            update={"wiring_checks": listed.model_copy(update={"steps": steps})}
        )
    if whole.tests:
        last = whole.tests[-1]
        more = () if first is None else first.steps
        kept = own(last.steps) if waits or first is not None else last.steps
        steps = (*kept, *more)
        whole = whole.model_copy(
            update={"tests": (*whole.tests[:-1], last.model_copy(update={"steps": steps}))}
        )
    held = tuple(
        one.model_copy(update={"steps": tuple(map(stopped, one.steps))}) for one in whole.program
    )
    if held:
        # The program's own page: what the made-up one says to do stands in the last list of it.
        file = next(step.file for one in held for step in one.steps if step.file is not None)
        *before, last = program(whole, file, own_way=False)
        # That page offers the file itself, once.
        more = tuple(one.model_copy(update={"file": None}) for one in own(held[-1].steps))
        at = 0 if last.steps[-1].stops else len(last.steps)
        mine = held[-1].model_copy(update={"steps": (*last.steps[:at], *more, *last.steps[at:])})
        held = (*before, behind_it(mine, last) if before else mine)
    whole = whole.model_copy(update={"program": held, "tests": behind("tests", whole.tests)})
    return whole.model_copy(
        update={
            "notes": (*whole.notes, *notes(whole)),
            "troubles": (*whole.troubles, *troubles(whole)),
        }
    )


def warned_data(data: dict[str, Any]) -> dict[str, Any]:
    """``data`` with the warnings the table asks of it, and with the checks of its power."""
    guide, reasons = guide_of(json.dumps(data).encode())
    assert guide is not None, reasons
    whole = with_cells_out(warned(with_its_power(guide)))
    held: dict[str, Any] = json.loads(whole.model_dump_json(by_alias=True))
    return held


def plant_new_guide(
    run_dir: Path, data: dict[str, Any] | None = None, edit: Edit | None = None
) -> Path:
    """The guide with dangers in the run's folder: warned first, and then ``edit``."""
    folder = plant_guide(run_dir)
    for name, (held, _) in NEW_FILES.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(held)
    made = warned_data(new_guide_data() if data is None else data)
    if edit is not None:
        edit(made)
    write_guide(folder, made)
    return folder


def write_guide(folder: Path, data: dict[str, Any]) -> None:
    """Write ``data`` as the guide of ``folder``, its files as they are."""
    (folder / "guide.json").write_text(json.dumps(data, indent=1), encoding="utf-8")


def plant_first_guide(run_dir: Path, edit: Edit | None = None) -> Path:
    """The guide in the first version of the layout in the run's folder, ``edit`` made to it."""
    folder = plant_guide(run_dir)
    held = first_guide_data()
    if edit is not None:
        edit(held)
    write_guide(folder, held)
    return folder


def known_first(folder: Path) -> frozenset[str]:
    """The bytes of the guide in ``folder``, as the list of the first version's guides."""
    return frozenset({hashlib.sha256((folder / "guide.json").read_bytes()).hexdigest()})


def plant_guide(run_dir: Path, edit: Edit | None = None) -> Path:
    """The made-up guide in the run's ``build_guide`` folder, ``edit`` made to it first."""
    folder = run_dir / "build_guide"
    for name, (data, _) in FILES.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    for name, data in RUN_FILES.items():
        path = run_dir / "worktrees" / "_integration" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    held = guide_data()
    if edit is not None:
        edit(held)
    write_guide(folder, held)
    return folder


#: The browser tests' runs: one whose guide is shown, and one whose guide is refused.
E2E_SHOWN = "guide-shown"
E2E_REFUSED = "guide-refused"


def _miscounted(guide: dict[str, Any]) -> None:
    guide["parts"][1]["count"] = pieces(3)


def guide_runs(made: Path, root: Path) -> None:
    """Two copies of the run at ``made`` under ``root``: with the guide, and with a wrong one."""
    for name, edit in ((E2E_SHOWN, None), (E2E_REFUSED, _miscounted)):
        shutil.copytree(made, root / name, symlinks=True)
        plant_guide(root / name, edit)
