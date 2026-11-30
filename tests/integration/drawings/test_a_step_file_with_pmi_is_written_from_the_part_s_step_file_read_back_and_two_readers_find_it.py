"""A STEP file with PMI is written from a part's STEP file read back, and two readers find it.

On a provisioned tool environment, with the CAD kernel: a part is written into a module as a
part script writes one, and its STEP file is then read back from the disk and given a datum,
hole diameters with fits and position tolerances by ``physgate.build.drawings.pmi``. What was
written is read three ways: its text, by the scan the drawing checker runs; by the kernel's own
reader, entity by entity with the face each is on; and its bytes, written twice by two
processes.

Three parts: the chassis fixture's plate (four holes); a bracket that is not symmetric (a step
cut from one end, one hole off centre), whose datum face is not the only face in its direction;
and a block whose hole is cut in two by a slot, so that one hole is two faces.

The kernel writes a tolerance grade wrongly (IT7 as ``'9'``). The rows on grades show that it
still does, that the file nevertheless says the grade the drawing says, and that a file left
with the kernel's grade is not placed.

``PHYSGATE_TOOL_ENVIRONMENT`` names a provisioned environment (``toolenv/provision.py``); with
none named one is built here, which needs the network once (``PHYSGATE_TOOLENV_CACHE`` keeps
the downloads).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from physgate.build.drawings import check_features, features, fits, kernel, pmi
from physgate.build.drawings.check import check_drawing
from physgate.build.drawings.check_features import FeaturesError, HoleFound, recorded_holes
from physgate.build.drawings.check_pmi import FILE_SCHEMA, expected_entities, scan
from physgate.build.drawings.record import Datum, Hole, PmiEntity
from physgate.cli import main
from physgate.toolenv.manifest import scan as scan_tree

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[3]
NAMED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")

BRACKET = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
module = sys.argv[2]
import geometry
from build123d import Box, BuildPart, Cylinder, Locations, Mode
with BuildPart() as built:
    Box(100, 60, 20)
    with Locations((40, 0, 5)):
        Box(20, 60, 10, mode=Mode.SUBTRACT)
    with Locations((-30, 20, 0)):
        Cylinder(5, 20, mode=Mode.SUBTRACT)
geometry.export(built.part, module, "bracket")
print("PART " + json.dumps({"geometry_hash": geometry.geometry_hash(built.part)}))
"""
BLOCK = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
module = sys.argv[2]
import geometry
from build123d import Box, BuildPart, Cylinder, Mode
with BuildPart() as built:
    Box(40, 40, 30)
    Cylinder(4, 30, mode=Mode.SUBTRACT)
    Box(40, 20, 10, mode=Mode.SUBTRACT)
geometry.export(built.part, module, "block")
print("PART " + json.dumps({"geometry_hash": geometry.geometry_hash(built.part)}))
"""
PIN = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
module = sys.argv[2]
import geometry
from build123d import Box, BuildPart, Cylinder, Locations
with BuildPart() as built:
    Box(40, 40, 10)
    with Locations((0, 0, 10)):
        Cylinder(5, 10)
geometry.export(built.part, module, "pin")
print("PART " + json.dumps({"geometry_hash": geometry.geometry_hash(built.part)}))
"""
UPRIGHT = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
module = sys.argv[2]
import geometry
from build123d import Box, BuildPart, Cylinder, Locations, Mode
with BuildPart() as built:
    Box(3, 60, 110)
    with Locations((0, -18, -43), (0, 12, 30)):
        Cylinder(2, 3, rotation=(0, 90, 0), mode=Mode.SUBTRACT)
geometry.export(built.part, module, "upright")
print("PART " + json.dumps({"geometry_hash": geometry.geometry_hash(built.part)}))
"""


def _provision() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "toolenv_provision_for_pmi", REPO / "toolenv" / "provision.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _writable(root: Path) -> None:
    for directory, dirs, _ in os.walk(root):
        for name in [".", *dirs]:
            path = Path(directory, name)
            if not path.is_symlink():
                path.chmod(0o755)


@pytest.fixture(scope="module")
def env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    if NAMED:
        yield Path(NAMED)
        return
    built = tmp_path_factory.mktemp("built") / "env"
    kept = os.environ.get("PHYSGATE_TOOLENV_CACHE")
    cache = Path(kept) if kept else tmp_path_factory.mktemp("toolenv-cache")
    _provision().provision(built, cache)
    yield built
    _writable(built)


def _mm(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "mm"}


def _datum(
    centre: tuple[float, float, float], area: float, corner: tuple[float, float, float]
) -> Datum:
    """A datum on a face that looks down (-z); positions along x and y from ``corner``."""
    written = {
        "letter": "A",
        "chosen_by": "largest planar face",
        "tie_break": "the lower one along z",
        "face": {
            "normal": {"value": [0.0, 0.0, -1.0], "unit": "1"},
            "centre": {"value": list(centre), "unit": "mm"},
            "area": {"value": area, "unit": "mm**2"},
        },
        "corner": {"value": list(corner), "unit": "mm"},
        "u": {"value": [1.0, 0.0, 0.0], "unit": "1"},
        "v": {"value": [0.0, 1.0, 0.0], "unit": "1"},
    }
    return Datum.model_validate_json(json.dumps(written))


def _hole(
    name: str, diameter: float, u: float, v: float, tolerance: float, fit: str | None
) -> dict[str, Any]:
    """A hole along z as a record holds it; ``fit`` as ``"H IT7"``, its deviations a filler."""
    letter, _, grade = (fit or " ").partition(" ")
    # A record whose layout states a hole's depth and kind is given them (the depth is a
    # filler: nothing here reads it); one that does not know the two fields is not.
    stated = {"depth": _mm(1.0), "kind": "through"} if "depth" in Hole.model_fields else {}
    return {
        **stated,
        "id": name,
        "diameter": _mm(diameter),
        "position": {"u": _mm(u), "v": _mm(v)},
        "axis": {"value": [0.0, 0.0, 1.0], "unit": "1"},
        "tag": None,
        "fit": None
        if fit is None
        else {
            "designation": letter + grade[2:],
            "letter": letter,
            "grade": grade,
            "upper": {"value": 0.0, "unit": "um"},
            "lower": {"value": 0.0, "unit": "um"},
        },
        "position_tolerance": {
            "tolerance": _mm(tolerance),
            "zone": "cylindrical",
            "datums": ["A"],
        },
    }


def _holes(*written: dict[str, Any]) -> tuple[Hole, ...]:
    return tuple(Hole.model_validate_json(json.dumps(hole)) for hole in written)


PLATE_DATUM = _datum((0.0, 0.0, -1.5), 6567.83, (-55.0, -30.0, -1.5))
PLATE_HOLES = (
    _hole("h1", 3.2, 6.0, 6.0, 0.2, "H IT7"),
    _hole("h2", 3.2, 6.0, 54.0, 0.25, None),
    _hole("h3", 3.2, 104.0, 6.0, 0.3, "H IT11"),
    _hole("h4", 3.2, 104.0, 54.0, 0.35, "F IT8"),
)


def _files(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _agrees(data: bytes, datum: Datum, holes: tuple[Hole, ...]) -> tuple[str, ...]:
    entities = [PmiEntity(entity=e, about=a) for e, a in expected_entities(datum, holes)]
    return scan(data, file_schema=FILE_SCHEMA, datum=datum, holes=holes, entities=entities)


class Plate:
    """The plate written into a module, and its STEP file with PMI written twice from it."""

    def __init__(self, env: Path, root: Path) -> None:
        self.env, self.root = env, root
        self.module = root / "modules" / "chassis"
        self.hash = kernel.example_part(env, self.module, 110.0)
        self.step = self.module / "exports" / "plate.step"
        self.holes = _holes(*PLATE_HOLES)
        self.module_before = _files(self.module)
        self.env_before = scan_tree([env])
        self.first, self.second = root / "out-1", root / "out-2"
        self.entries = [self.write(out, self.holes) for out in (self.first, self.second)]
        self.data, self.told = pmi.write_and_read_back(
            env,
            self.step,
            part="plate",
            geometry_hash=self.hash,
            datum=PLATE_DATUM,
            holes=self.holes,
        )
        self.env_after = scan_tree([env])

    def write(self, out: Path, holes: tuple[Hole, ...], datum: Datum = PLATE_DATUM) -> Any:
        return pmi.write_pmi(
            self.env,
            self.step,
            out,
            part="plate",
            geometry_hash=self.hash,
            datum=datum,
            holes=holes,
        )


@pytest.fixture(scope="module")
def plate(env: Path, tmp_path_factory: pytest.TempPathFactory) -> Plate:
    return Plate(env, tmp_path_factory.mktemp("plate"))


def test_the_plate_s_file_holds_what_the_drawing_says_and_only_it_is_written(plate: Plate) -> None:
    data = (plate.first / "plate.pmi.step").read_bytes()
    assert [p.name for p in plate.first.iterdir()] == ["plate.pmi.step"]
    assert _agrees(data, PLATE_DATUM, plate.holes) == ()
    entry = plate.entries[0]
    assert entry.file.sha256 == hashlib.sha256(data).hexdigest()
    assert entry.file_schema == FILE_SCHEMA
    text = data.decode("ascii")
    assert FILE_SCHEMA in text
    assert "'2000-01-01T00:00:00'" in text
    assert text.count("= DATUM(") == 1 and ",'A');" in text
    assert text.count("= DATUM_FEATURE(") == 1
    assert text.count("= DIMENSIONAL_SIZE(") == 4
    assert text.count("POSITION_TOLERANCE() );") == 4
    assert text.count("= TOLERANCE_ZONE_FORM('cylindrical or circular');") == 4
    for fit in ("('H','hole','7','')", "('H','hole','11','')", "('F','hole','8','')"):
        assert text.count("= LIMITS_AND_FITS" + fit + ";") == 1
    assert text.count("= LIMITS_AND_FITS(") == 3
    # No annotation a viewer would draw.
    assert "ANNOTATION" not in text and "DRAUGHTING" not in text
    # The part's module and the tool environment are as they were.
    assert _files(plate.module) == plate.module_before
    assert plate.env_after == plate.env_before


def test_written_again_by_another_process_the_file_is_the_same_bytes(plate: Plate) -> None:
    first = (plate.first / "plate.pmi.step").read_bytes()
    assert (plate.second / "plate.pmi.step").read_bytes() == first
    assert plate.data == first
    assert plate.entries[0] == plate.entries[1]


def test_the_kernel_s_own_reader_finds_each_entity_on_its_face(plate: Plate) -> None:
    read = plate.told["read"]
    assert pmi.read_back_problems(read, plate.hash, PLATE_DATUM, plate.holes) == ()
    assert read["geometry_hash"] == plate.hash
    assert [(d["about"], d["kind"], d["value"]) for d in read["dimensions"]] == [
        ("h1", "Size_Diameter", 3.2),
        ("h2", "Size_Diameter", 3.2),
        ("h3", "Size_Diameter", 3.2),
        ("h4", "Size_Diameter", 3.2),
    ]
    assert [(d["fitted"], d["letter"], d["grade"]) for d in read["dimensions"] if d["fitted"]] == [
        (True, "H", "IT7"),
        (True, "H", "IT11"),
        (True, "F", "IT8"),
    ]
    assert [
        (t["about"], t["kind"], t["zone"], t["value"], t["datums"]) for t in read["tolerances"]
    ] == [
        ("h1", "Position", "Diameter", 0.2, ["A"]),
        ("h2", "Position", "Diameter", 0.25, ["A"]),
        ("h3", "Position", "Diameter", 0.3, ["A"]),
        ("h4", "Position", "Diameter", 0.35, ["A"]),
    ]
    # One DATUM is in the file; this kernel reads it once for each tolerance that refers to it.
    assert [(d["letter"], d["about"]) for d in read["datums"]] == [("A", "datum")] * 4


def test_the_kernel_still_writes_a_grade_as_its_place_plus_one_and_each_is_set_again(
    plate: Plate,
) -> None:
    # If this row fails because the kernel now writes '7' for IT7, the fault is gone: the
    # module's text and the setting-again in its script are then to be taken out.
    assert plate.told["grades"] == [
        {"hole": "h1", "kernel": "9", "written": "7"},
        {"hole": "h3", "kernel": "13", "written": "11"},
        {"hole": "h4", "kernel": "10", "written": "8"},
    ]
    assert plate.told["libraries"]["cadquery-ocp-novtk"].startswith("8.0.")


def test_each_grade_is_in_the_file_as_the_drawing_says_it(plate: Plate) -> None:
    holes = _holes(
        _hole("h1", 3.2, 6.0, 6.0, 0.2, "JS IT01"),
        _hole("h2", 3.2, 6.0, 54.0, 0.2, "H IT0"),
        _hole("h3", 3.2, 104.0, 6.0, 0.2, "ZC IT18"),
        _hole("h4", 3.2, 104.0, 54.0, 0.2, "H IT6"),
    )
    data, told = pmi.write_and_read_back(
        plate.env,
        plate.step,
        part="plate",
        geometry_hash=plate.hash,
        datum=PLATE_DATUM,
        holes=holes,
    )
    text = data.decode("ascii")
    for fit in (
        "('JS','hole','01','')",
        "('H','hole','0','')",
        "('ZC','hole','18','')",
        "('H','hole','6','')",
    ):
        assert text.count("= LIMITS_AND_FITS" + fit + ";") == 1
    # Each on its own hole, by the text and by the kernel's reader.
    assert _agrees(data, PLATE_DATUM, holes) == ()
    assert pmi.read_back_problems(told["read"], plate.hash, PLATE_DATUM, holes) == ()
    assert [(g["hole"], g["kernel"], g["written"]) for g in told["grades"]] == [
        ("h1", "01", "01"),
        ("h2", "2", "0"),
        ("h3", "20", "18"),
        ("h4", "8", "6"),
    ]


def test_a_file_left_with_the_kernel_s_grade_is_not_placed(
    plate: Plate, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    setting = "    fit.SetGrade(TCollection_HAsciiString(wanted))\n"
    assert pmi.PMI_SCRIPT.count(setting) == 1
    monkeypatch.setattr(pmi, "PMI_SCRIPT", pmi.PMI_SCRIPT.replace(setting, ""))
    with pytest.raises(pmi.PmiError) as refused:
        plate.write(tmp_path / "out", plate.holes)
    said = str(refused.value)
    assert said.startswith("the STEP file the kernel wrote is not placed: ")
    assert "h1: the file's grade is '9', the record's IT7 is written '7'" in said
    assert "h3: the file's grade is '13', the record's IT11 is written '11'" in said
    assert "h4: the file's grade is '10', the record's IT8 is written '8'" in said
    assert "h1: the kernel reads back the fit class ('H', 'IT9', True)" in said
    assert not (tmp_path / "out").exists()


def _moved(index: int, **changed: Any) -> tuple[Hole, ...]:
    written = [dict(hole) for hole in PLATE_HOLES]
    for key, value in changed.items():
        written[index][key] = value
    return _holes(*written)


NOT_FOUND: list[tuple[str, Datum, tuple[Hole, ...], str]] = [
    (
        "a hole a millimetre away",
        PLATE_DATUM,
        _moved(1, position={"u": _mm(7.0), "v": _mm(54.0)}),
        "no cylindrical face of the part's STEP file is hole h2",
    ),
    (
        "a hole of another diameter",
        PLATE_DATUM,
        _moved(2, diameter=_mm(3.3)),
        "no cylindrical face of the part's STEP file is hole h3",
    ),
    (
        "a hole along another axis",
        PLATE_DATUM,
        _moved(0, axis={"value": [1.0, 0.0, 0.0], "unit": "1"}),
        "no cylindrical face of the part's STEP file is hole h1",
    ),
    (
        "two holes at one place",
        PLATE_DATUM,
        _moved(3, position={"u": _mm(6.0), "v": _mm(6.0)}),
        "one face of the part's STEP file is both hole h1 and hole h4",
    ),
    (
        "a datum of another area",
        _datum((0.0, 0.0, -1.5), 6600.0, (-55.0, -30.0, -1.5)),
        _holes(*PLATE_HOLES),
        "no planar face of the part's STEP file is the drawing's datum",
    ),
    (
        "a datum plane the part has no face on",
        _datum((0.0, 0.0, -1.0), 6567.83, (-55.0, -30.0, -1.5)),
        _holes(*PLATE_HOLES),
        "no planar face of the part's STEP file is the drawing's datum",
    ),
]


@pytest.mark.parametrize(
    ("datum", "holes", "words"), [case[1:] for case in NOT_FOUND], ids=[c[0] for c in NOT_FOUND]
)
def test_a_face_the_drawing_names_and_the_step_file_does_not_hold_is_a_refusal(
    plate: Plate, tmp_path: Path, datum: Datum, holes: tuple[Hole, ...], words: str
) -> None:
    with pytest.raises(pmi.PmiError, match=words):
        plate.write(tmp_path / "out", holes, datum)
    assert not (tmp_path / "out").exists()


def test_a_step_file_that_is_not_the_part_s_shape_is_a_refusal(
    plate: Plate, tmp_path: Path
) -> None:
    other = "sha256:" + "0" * 64
    with pytest.raises(pmi.PmiError) as refused:
        pmi.write_pmi(
            plate.env, plate.step, tmp_path / "out", part="plate", geometry_hash=other,
            datum=PLATE_DATUM, holes=plate.holes,
        )  # fmt: skip
    assert str(refused.value) == (
        f"the shape read back from the part's STEP file hashes to {plate.hash}, not to the "
        f"part's {other}"
    )
    assert not (tmp_path / "out").exists()


def _part(env: Path, root: Path, script: str) -> tuple[Path, str]:
    module = root / "module"
    module.mkdir()
    told = kernel.run_script(env, script, "PART", str(module.resolve()))
    return module, told["geometry_hash"]


def test_a_part_that_is_not_symmetric_gets_each_entity_on_its_own_face(
    env: Path, tmp_path: Path
) -> None:
    module, found = _part(env, tmp_path, BRACKET)
    # The lower face (100 by 60 less the hole); the step's floor looks the other way, and the
    # upper face is smaller. The centre given is the middle of the box's lower side, not the
    # face's centre of area: any point of the datum's plane serves.
    datum = _datum((0.0, 0.0, -10.0), 5921.460184, (-50.0, -30.0, -10.0))
    holes = _holes(_hole("h1", 10.0, 20.0, 50.0, 0.1, "H IT8"))
    data, told = pmi.write_and_read_back(
        env,
        module / "exports" / "bracket.step",
        part="bracket",
        geometry_hash=found,
        datum=datum,
        holes=holes,
    )
    assert _agrees(data, datum, holes) == ()
    assert pmi.read_back_problems(told["read"], found, datum, holes) == ()
    assert "= LIMITS_AND_FITS('H','hole','8','');" in data.decode("ascii")
    # The same hole measured from the other end of the part is not where the hole is.
    mirrored = _holes(_hole("h1", 10.0, 80.0, 50.0, 0.1, "H IT8"))
    assert any("no cylindrical face that is hole h1" in p for p in _agrees(data, datum, mirrored))
    upper = _datum((0.0, 0.0, 10.0), 4721.460184, (-50.0, -30.0, 10.0))
    assert any("DATUM_FEATURE" in p for p in _agrees(data, upper, holes))


def test_a_hole_cut_in_two_by_a_slot_is_one_hole_on_two_faces(env: Path, tmp_path: Path) -> None:
    module, found = _part(env, tmp_path, BLOCK)
    datum = _datum((0.0, 0.0, -15.0), 1549.734518, (-20.0, -20.0, -15.0))
    holes = _holes(_hole("h1", 8.0, 20.0, 20.0, 0.1, "H IT7"))
    data, told = pmi.write_and_read_back(
        env,
        module / "exports" / "block.step",
        part="block",
        geometry_hash=found,
        datum=datum,
        holes=holes,
    )
    text = data.decode("ascii")
    assert text.count("= COMPOSITE_SHAPE_ASPECT(") == 2
    assert text.count("= DIMENSIONAL_SIZE(") == 1
    assert "= LIMITS_AND_FITS('H','hole','7','');" in text
    assert _agrees(data, datum, holes) == ()
    assert pmi.read_back_problems(told["read"], found, datum, holes) == ()
    assert [(d["about"], d["faces"]) for d in told["read"]["dimensions"]] == [("h1", 2)]
    assert [(t["about"], t["faces"]) for t in told["read"]["tolerances"]] == [("h1", 2)]


def test_a_pin_of_the_hole_s_size_where_the_hole_would_be_is_not_a_hole(
    env: Path, tmp_path: Path
) -> None:
    # A plate with a 10 mm pin standing on it and no hole: a cylinder of the right size about
    # the right axis, seen from outside.
    module, found = _part(env, tmp_path, PIN)
    datum = _datum((0.0, 0.0, -5.0), 1600.0, (-20.0, -20.0, -5.0))
    holes = _holes(_hole("h1", 10.0, 20.0, 20.0, 0.1, None))
    with pytest.raises(
        pmi.PmiError, match="no cylindrical face of the part's STEP file is hole h1"
    ):
        pmi.write_pmi(
            env, module / "exports" / "pin.step", tmp_path / "out", part="pin",
            geometry_hash=found, datum=datum, holes=holes,
        )  # fmt: skip
    assert not (tmp_path / "out").exists()


def _toleranced(holes: tuple[Hole, ...], fits: dict[str, str]) -> tuple[Hole, ...]:
    """The holes as the features module found them, each given a tolerance and some a fit."""
    given = []
    for k, hole in enumerate(holes):
        written = _hole(hole.id, 1.0, 0.0, 0.0, 0.1 + 0.05 * k, fits.get(hole.id))
        filled = Hole.model_validate_json(
            json.dumps({**json.loads(hole.model_dump_json()), "fit": written["fit"],
                        "position_tolerance": written["position_tolerance"]})
        )  # fmt: skip
        given.append(filled)
    return tuple(given)


def test_the_datum_and_holes_found_in_the_plate_s_step_file_are_the_faces_the_file_is_written_on(
    plate: Plate, tmp_path: Path
) -> None:
    # Nothing written by hand: the datum and the holes are the ones the features module reads
    # from the same STEP file, as a drawing's record will hold them.
    datum, found = features.datum_and_holes(features.measure(plate.env, plate.step))
    assert [hole.id for hole in found] == ["h1", "h2", "h3", "h4"]
    holes = _toleranced(found, {"h1": "H IT7", "h4": "F IT8"})
    entry = plate.write(tmp_path / "out", holes, datum)
    data = (tmp_path / "out" / "plate.pmi.step").read_bytes()
    assert _agrees(data, datum, holes) == ()
    assert [(e.entity, e.about) for e in entry.entities].count(("POSITION_TOLERANCE", "h3")) == 1
    text = data.decode("ascii")
    assert text.count("= LIMITS_AND_FITS(") == 2
    for value in ("0.1", "0.15", "0.2", "0.25"):
        assert text.count(f"LENGTH_MEASURE({value}),") == 1


def test_the_datum_and_hole_found_in_the_bracket_s_step_file_are_the_faces_the_file_is_written_on(
    env: Path, tmp_path: Path
) -> None:
    module, part_hash = _part(env, tmp_path, BRACKET)
    step = module / "exports" / "bracket.step"
    datum, found = features.datum_and_holes(features.measure(env, step))
    holes = _toleranced(found, {"h1": "H IT8"})
    assert [(hole.id, hole.diameter.value) for hole in holes] == [("h1", 10.0)]
    data, told = pmi.write_and_read_back(
        env, step, part="bracket", geometry_hash=part_hash, datum=datum, holes=holes
    )
    assert _agrees(data, datum, holes) == ()
    assert pmi.read_back_problems(told["read"], part_hash, datum, holes) == ()


def _with_fit(hole: Hole, tag: str, tolerance: float) -> Hole:
    """The hole with the fit the shipped table gives ``tag`` at its diameter, and a tolerance."""
    looked_up = fits.recorded_fit(fits.lookup(fits.shipped_table().table, tag, hole.diameter))
    written = {
        **json.loads(hole.model_dump_json()),
        "tag": tag,
        "fit": json.loads(looked_up.model_dump_json()),
        "position_tolerance": _hole("h1", 1.0, 0.0, 0.0, tolerance, None)["position_tolerance"],
    }
    return Hole.model_validate_json(json.dumps(written))


def test_a_fit_looked_up_from_a_hole_s_tag_is_the_class_the_file_gives_that_hole(
    plate: Plate, tmp_path: Path
) -> None:
    datum, found = features.datum_and_holes(features.measure(plate.env, plate.step))
    holes = (
        _with_fit(found[0], "press_fit", 0.1),
        *_toleranced(found[1:3], {}),
        _with_fit(found[3], "locating_clearance", 0.3),
    )
    classes = [None if hole.fit is None else (hole.fit.letter, hole.fit.grade) for hole in holes]
    assert classes == [("H", "IT7"), None, None, ("H", "IT7")]
    plate.write(tmp_path / "out", holes, datum)
    data = (tmp_path / "out" / "plate.pmi.step").read_bytes()
    assert _agrees(data, datum, holes) == ()
    assert data.decode("ascii").count("= LIMITS_AND_FITS('H','hole','7','');") == 2


def test_a_part_whose_datum_looks_along_x_gets_each_entity_on_its_own_face(
    env: Path, tmp_path: Path
) -> None:
    # A plate standing on its edge: its largest faces look along x and its holes run along x,
    # so a hole's position is measured along y and z. Nothing here is written by hand.
    module, part_hash = _part(env, tmp_path, UPRIGHT)
    step = module / "exports" / "upright.step"
    datum, found = features.datum_and_holes(features.measure(env, step))
    assert datum.face.normal.value == (-1.0, 0.0, 0.0)
    assert (datum.u.value, datum.v.value) == ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    placed = [(h.id, h.position.u.value, h.position.v.value, h.axis.value) for h in found]
    assert placed == [("h1", 12.0, 12.0, (1.0, 0.0, 0.0)), ("h2", 42.0, 85.0, (1.0, 0.0, 0.0))]
    holes = (
        _with_fit(found[0], "locating_clearance", 0.1),
        _with_fit(found[1], "screw_clearance", 0.4),
    )
    data, told = pmi.write_and_read_back(
        env, step, part="upright", geometry_hash=part_hash, datum=datum, holes=holes
    )
    text = data.decode("ascii")
    assert text.count("= LIMITS_AND_FITS('H','hole','7','');") == 1
    assert text.count("= LIMITS_AND_FITS('H','hole','13','');") == 1
    assert _agrees(data, datum, holes) == ()
    assert pmi.read_back_problems(told["read"], part_hash, datum, holes) == ()
    # Each tolerance is on its own hole: changed over, the record's values are not the file's.
    changed = (
        holes[0].model_copy(update={"position_tolerance": holes[1].position_tolerance}),
        holes[1].model_copy(update={"position_tolerance": holes[0].position_tolerance}),
    )
    problems = _agrees(data, datum, changed)
    assert any(p.startswith("h1: the file's position tolerance is 0.1 mm") for p in problems)
    assert any(p.startswith("h2: the file's position tolerance is 0.4 mm") for p in problems)


def test_two_holes_the_record_cannot_tell_apart_are_refused_where_they_are_read_and_by_the_writer(
    env: Path, tmp_path: Path
) -> None:
    # The block's hole is cut in two by the slot: two holes of one diameter at one position,
    # and a record says nothing that tells which face is which. The part is refused where its
    # holes are read; written by hand as one hole (the row above), the same part gets its file.
    module, part_hash = _part(env, tmp_path, BLOCK)
    step = module / "exports" / "block.step"
    read = features.measure(env, step)
    with pytest.raises(
        FeaturesError, match="two holes, of diameter 8 mm and 8 mm, lie on one axis at u 20"
    ):
        features.datum_and_holes(read)
    # A record that names the two all the same is refused by the writer, naming both.
    datum = check_features._datum(read)[0]  # noqa: SLF001 - the datum alone, the holes refused
    one = HoleFound(8.0, 20.0, 20.0, (0.0, 0.0, 1.0), 10.0, "through")
    found = recorded_holes((one, one))
    with pytest.raises(
        pmi.PmiError, match="one face of the part's STEP file is both hole h1 and hole h2"
    ):
        pmi.write_pmi(
            env, step, tmp_path / "out", part="block", geometry_hash=part_hash,
            datum=datum, holes=_toleranced(found, {}),
        )  # fmt: skip
    assert not (tmp_path / "out").exists()


def test_the_drawing_checker_passes_the_file_beside_a_drawing_made_of_the_plate(
    plate: Plate, tmp_path: Path
) -> None:
    out = tmp_path / "drawing"
    part = plate.module / "plate.result.json"
    made = main(
        ["drawing", "make", str(part), "--out", str(out), "--tool-environment", str(plate.env)]
    )
    assert made == 0
    entry = plate.write(out, plate.holes)
    drawing = out / "plate.drawing.json"
    record = json.loads(drawing.read_text(encoding="utf-8"))
    record.update(
        schema=2,
        datum=json.loads(PLATE_DATUM.model_dump_json()),
        holes=[json.loads(hole.model_dump_json()) for hole in plate.holes],
        fit_table=None,
        pmi=json.loads(entry.model_dump_json()),
    )
    drawing.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    findings = {finding.check: finding for finding in check_drawing(drawing, part)}
    assert findings["pmi"].verdict == "passes", findings["pmi"].message
    assert findings["part"].verdict == "passes"
    # The file changed after it was written: the line fails on its digest.
    (out / "plate.pmi.step").write_bytes((out / "plate.pmi.step").read_bytes() + b"\n")
    again = {finding.check: finding for finding in check_drawing(drawing, part)}
    assert again["pmi"].verdict == "fails"
    assert "sha256" in again["pmi"].message
