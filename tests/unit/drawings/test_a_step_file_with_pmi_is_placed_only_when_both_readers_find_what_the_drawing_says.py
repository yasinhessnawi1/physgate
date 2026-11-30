"""A STEP file with PMI is placed only when both readers find in it what the drawing says.

The writer hands a script to the tool environment's interpreter and is answered with a file and
with what the kernel's own reader found in it. These rows need no kernel: the interpreter is a
stand-in that hands back the real file the kernel wrote for the plate and what the kernel said
then (``pmi_helpers``), or a doctored copy of either. What is read is what was placed and what
the refusal says.
"""

from __future__ import annotations

import copy
import hashlib
import json
import stat
from pathlib import Path
from typing import Any

import pytest
from pmi_helpers import PLATE_DATUM, PLATE_HOLES, PLATE_STEP, models, said

from physgate.build.drawings import pmi
from physgate.build.drawings.check_pmi import FILE_SCHEMA
from physgate.build.drawings.kernel import KernelError

PLATE_HASH = "sha256:ff88fca266977bd1de7ea23c66e94b95492e4b3d1f976f49ca4521dac68dd151"


def _tree(root: Path, told: dict[str, Any], data: bytes | None) -> Path:
    """A tool environment whose interpreter writes ``data`` where it is asked and says ``told``.

    It holds what a provisioned environment is recognised by. Its interpreter is a shell script:
    it keeps the arguments it was handed after the script (the helpers' directory, the part's
    STEP file, where to write, what to write), copies ``data`` to where it is asked to write,
    and prints the answer after the kernel's own chatter, cut mid-line as the kernel leaves it.
    """
    tree = root / "tree"
    (tree / "venv" / "bin").mkdir(parents=True)
    (tree / "helpers").mkdir()
    (tree / "provisioned.json").write_text("{}\n", encoding="utf-8")
    (tree / "helpers" / "geometry.py").write_text("", encoding="utf-8")
    (tree / "said.txt").write_text(
        "******  Transferring Shape, Sha\nPMI " + json.dumps(told) + "\n", encoding="utf-8"
    )
    lines = [
        "#!/bin/sh",
        f"/bin/echo \"$5\" > '{tree}/step.txt'",
        f"/bin/echo \"$7\" > '{tree}/spec.json'",
    ]
    if data is not None:
        (tree / "file.step").write_bytes(data)
        lines.append(f"/bin/cp '{tree}/file.step' \"$6\"")
    lines.append(f"exec /bin/cat '{tree}/said.txt'")
    interpreter = tree / "venv" / "bin" / "python"
    interpreter.write_text("\n".join(lines) + "\n", encoding="utf-8")
    interpreter.chmod(interpreter.stat().st_mode | stat.S_IXUSR)
    return tree


def _write(tree: Path, out: Path, holes: list[dict[str, Any]] | None = None) -> Any:
    datum, held = models(PLATE_DATUM, PLATE_HOLES if holes is None else holes)
    step = tree.parent / "plate.step"
    step.write_bytes(b"the part's STEP file")
    return pmi.write_pmi(
        tree, step, out, part="plate", geometry_hash=PLATE_HASH, datum=datum, holes=held
    )


def test_the_real_file_is_placed_and_the_record_s_entry_names_it(tmp_path: Path) -> None:
    real = PLATE_STEP.read_bytes()
    tree = _tree(tmp_path, said(), real)
    out = tmp_path / "out"
    entry = _write(tree, out)
    assert [path.name for path in out.iterdir()] == ["plate.pmi.step"]
    assert (out / "plate.pmi.step").read_bytes() == real
    assert entry.file.file == "plate.pmi.step"
    assert entry.file.size.value == len(real)
    assert entry.file.sha256 == hashlib.sha256(real).hexdigest()
    assert entry.file_schema == FILE_SCHEMA
    assert [(e.entity, e.about) for e in entry.entities] == [
        ("DATUM", "datum"),
        ("DATUM_FEATURE", "datum"),
        ("DIMENSIONAL_SIZE", "h1"),
        ("LIMITS_AND_FITS", "h1"),
        ("POSITION_TOLERANCE", "h1"),
        ("DATUM_SYSTEM", "h1"),
        ("TOLERANCE_ZONE", "h1"),
        ("DIMENSIONAL_SIZE", "h2"),
        ("POSITION_TOLERANCE", "h2"),
        ("DATUM_SYSTEM", "h2"),
        ("TOLERANCE_ZONE", "h2"),
        ("DIMENSIONAL_SIZE", "h3"),
        ("LIMITS_AND_FITS", "h3"),
        ("POSITION_TOLERANCE", "h3"),
        ("DATUM_SYSTEM", "h3"),
        ("TOLERANCE_ZONE", "h3"),
        ("DIMENSIONAL_SIZE", "h4"),
        ("LIMITS_AND_FITS", "h4"),
        ("POSITION_TOLERANCE", "h4"),
        ("DATUM_SYSTEM", "h4"),
        ("TOLERANCE_ZONE", "h4"),
    ]


def test_the_script_is_handed_the_part_s_step_file_and_what_the_drawing_says(
    tmp_path: Path,
) -> None:
    tree = _tree(tmp_path, said(), PLATE_STEP.read_bytes())
    _write(tree, tmp_path / "out")
    assert (tree / "step.txt").read_text(encoding="utf-8").strip() == str(
        (tmp_path / "plate.step").resolve()
    )
    spec = json.loads((tree / "spec.json").read_text(encoding="utf-8"))
    assert spec["part"] == "plate"
    assert spec["geometry_hash"] == PLATE_HASH
    assert spec["timestamp"] == "2000-01-01T00:00:00"
    assert spec["schema"] == "AP242DIS"
    assert spec["datum"] == {
        "letter": "A",
        "normal": [0.0, 0.0, -1.0],
        "centre": [0.0, 0.0, -1.5],
        "area": 6567.83,
    }
    # A hole's position is from the datum's corner along its two directions, in the part's axes.
    assert [(h["id"], h["point"]) for h in spec["holes"]] == [
        ("h1", [-49.0, -24.0, -1.5]),
        ("h2", [-49.0, 24.0, -1.5]),
        ("h3", [49.0, -24.0, -1.5]),
        ("h4", [49.0, 24.0, -1.5]),
    ]
    assert [(h["letter"], h["grade"], h["tolerance"]) for h in spec["holes"]] == [
        ("H", "IT7", 0.2),
        (None, None, 0.25),
        ("H", "IT11", 0.3),
        ("F", "IT8", 0.35),
    ]
    assert spec["agreement"] == {"length": 0.001, "area": 0.01, "direction": 1e-06}


def test_a_refusal_of_the_script_is_the_refusal_and_nothing_is_placed(tmp_path: Path) -> None:
    why = "no cylindrical face of the part's STEP file is hole h2"
    tree = _tree(tmp_path, {"refused": why}, None)
    with pytest.raises(pmi.PmiError) as refused:
        _write(tree, tmp_path / "out")
    assert str(refused.value) == why
    assert not (tmp_path / "out").exists()


def test_a_script_that_says_it_wrote_and_left_no_file_is_refused(tmp_path: Path) -> None:
    tree = _tree(tmp_path, said(), None)
    with pytest.raises(pmi.PmiError, match="the file the kernel's script wrote cannot be read"):
        _write(tree, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_an_answer_that_is_neither_is_refused(tmp_path: Path) -> None:
    tree = _tree(tmp_path, {"written": "yes"}, PLATE_STEP.read_bytes())
    with pytest.raises(pmi.PmiError, match="the kernel's script wrote no file"):
        _write(tree, tmp_path / "out")
    with pytest.raises(KernelError, match="not a provisioned tool environment"):
        _write(tmp_path / "no-tree", tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_a_file_whose_text_says_the_kernel_s_grade_is_not_placed(tmp_path: Path) -> None:
    # What the kernel writes for IT7 when its grade is not set again: '9'.
    real = PLATE_STEP.read_bytes()
    as_kernel = real.replace(
        b"LIMITS_AND_FITS('H','hole','7','')", b"LIMITS_AND_FITS('H','hole','9','')"
    )
    assert as_kernel != real
    tree = _tree(tmp_path, said(), as_kernel)
    with pytest.raises(pmi.PmiError) as refused:
        _write(tree, tmp_path / "out")
    assert str(refused.value) == (
        "the STEP file the kernel wrote is not placed: h1: the file's grade is '9', the "
        "record's IT7 is written '7'"
    )
    assert not (tmp_path / "out").exists()


def _said(edit: Any) -> dict[str, Any]:
    told = copy.deepcopy(said())
    edit(told["read"])
    return told


READ_BACK: list[tuple[str, Any, str]] = [
    (
        "another grade",
        lambda read: read["dimensions"][0].update(grade="IT9"),
        "h1: the kernel reads back the fit class ('H', 'IT9', True), and the drawing gives "
        "('H', 'IT7', True)",
    ),
    (
        "a shaft's class",
        lambda read: read["dimensions"][3].update(hole=False),
        "h4: the kernel reads back the fit class ('F', 'IT8', False)",
    ),
    (
        "a fit on a hole that has none",
        lambda read: read["dimensions"][1].update(fitted=True, letter="H", grade="IT7", hole=True),
        "h2: the kernel reads back the fit class ('H', 'IT7', True), and the drawing gives None",
    ),
    (
        "no fit where the drawing gives one",
        lambda read: read["dimensions"][2].update(fitted=False),
        "h3: the kernel reads back the fit class None, and the drawing gives ('H', 'IT11', True)",
    ),
    (
        "another diameter",
        lambda read: read["dimensions"][0].update(value=3.3),
        "h1: the kernel reads back a Size_Diameter of 3.3 mm, not a diameter of 3.2 mm",
    ),
    (
        "a size that is not a diameter",
        lambda read: read["dimensions"][0].update(kind="Size_Radius"),
        "h1: the kernel reads back a Size_Radius of 3.2 mm",
    ),
    (
        "a diameter on no hole",
        lambda read: read["dimensions"][1].update(about=None),
        "the kernel does not read back one diameter on each hole's faces",
    ),
    (
        "two diameters on one hole",
        lambda read: read["dimensions"][1].update(about="h1"),
        "the kernel does not read back one diameter on each hole's faces",
    ),
    (
        "another tolerance value",
        lambda read: read["tolerances"][1].update(value=0.2),
        "h2: the kernel reads back a Position tolerance of 0.2 mm with a Diameter zone to "
        "['A'], not a position tolerance of 0.25 mm with a cylindrical zone to ['A']",
    ),
    (
        "another kind of tolerance",
        lambda read: read["tolerances"][0].update(kind="Flatness"),
        "h1: the kernel reads back a Flatness tolerance",
    ),
    (
        "a zone that is not cylindrical",
        lambda read: read["tolerances"][0].update(zone="None"),
        "h1: the kernel reads back a Position tolerance of 0.2 mm with a None zone",
    ),
    (
        "a tolerance that refers to no datum",
        lambda read: read["tolerances"][2].update(datums=[]),
        "h3: the kernel reads back a Position tolerance of 0.3 mm with a Diameter zone to []",
    ),
    (
        "a tolerance on another hole's faces",
        lambda read: read["tolerances"][3].update(about="h3"),
        "the kernel does not read back one position tolerance on the faces of each hole that "
        "has one",
    ),
    (
        "no tolerance read",
        lambda read: read["tolerances"].pop(),
        "the kernel does not read back one position tolerance on the faces of each hole that "
        "has one",
    ),
    (
        "another datum letter",
        lambda read: read["datums"][2].update(letter="B"),
        "the kernel reads back 4 datums, and not each is A on the datum's face",
    ),
    (
        "a datum on another face",
        lambda read: read["datums"][0].update(about=None),
        "the kernel reads back 4 datums, and not each is A on the datum's face",
    ),
    (
        "no datum read",
        lambda read: read["datums"].clear(),
        "the kernel reads back 0 datums, and not each is A on the datum's face",
    ),
    (
        "another shape",
        lambda read: read.update(geometry_hash="sha256:" + "0" * 64),
        "the shape the kernel reads back from the file hashes to sha256:" + "0" * 64,
    ),
]


@pytest.mark.parametrize(
    ("edit", "words"), [case[1:] for case in READ_BACK], ids=[c[0] for c in READ_BACK]
)
def test_a_file_the_kernel_reads_back_otherwise_is_not_placed(
    tmp_path: Path, edit: Any, words: str
) -> None:
    tree = _tree(tmp_path, _said(edit), PLATE_STEP.read_bytes())
    with pytest.raises(pmi.PmiError) as refused:
        _write(tree, tmp_path / "out")
    assert str(refused.value).startswith("the STEP file the kernel wrote is not placed: ")
    assert words in str(refused.value)
    assert not (tmp_path / "out").exists()


def test_what_the_kernel_said_of_the_real_file_agrees_with_the_drawing() -> None:
    datum, holes = models(PLATE_DATUM, PLATE_HOLES)
    told = said()
    assert pmi.read_back_problems(told["read"], PLATE_HASH, datum, holes) == ()
    # The kernel wrote each grade as its place in its own list plus one; each was set again.
    assert told["grades"] == [
        {"hole": "h1", "kernel": "9", "written": "7"},
        {"hole": "h3", "kernel": "13", "written": "11"},
        {"hole": "h4", "kernel": "10", "written": "8"},
    ]
    # One datum is in the file; the kernel reads it once for each tolerance that refers to it.
    assert PLATE_STEP.read_bytes().count(b"= DATUM(") == 1
    assert len(told["read"]["datums"]) == 4


def test_a_script_that_does_not_say_what_it_read_is_refused(tmp_path: Path) -> None:
    told = said()
    del told["read"]["dimensions"]
    tree = _tree(tmp_path, told, PLATE_STEP.read_bytes())
    with pytest.raises(pmi.PmiError, match="said nothing of the dimensions it read back"):
        _write(tree, tmp_path / "out")


def test_a_shaft_s_class_on_a_hole_is_refused_before_the_kernel_is_asked(tmp_path: Path) -> None:
    holes = copy.deepcopy(PLATE_HOLES)
    holes[0]["fit"].update(letter="h", designation="h7")
    tree = _tree(tmp_path, said(), PLATE_STEP.read_bytes())
    with pytest.raises(
        pmi.PmiError, match="hole h1 has the fit h7: a hole's class is written with capital letters"
    ):
        _write(tree, tmp_path / "out", holes)
    assert not (tree / "spec.json").exists()
    assert not (tmp_path / "out").exists()


def test_a_file_that_cannot_be_placed_is_refused_in_words(tmp_path: Path) -> None:
    tree = _tree(tmp_path, said(), PLATE_STEP.read_bytes())
    (tmp_path / "out").write_text("a file where the folder would be", encoding="utf-8")
    with pytest.raises(pmi.PmiError, match="the file plate.pmi.step cannot be written into"):
        _write(tree, tmp_path / "out")


def test_the_script_starts_its_answer_on_a_line_of_its_own() -> None:
    # The kernel prints to the same stream in blocks, so the answer follows a line break.
    assert 'sys.stdout.write("\\n" + spec["marker"] + " "' in pmi.PMI_SCRIPT
    assert pmi.MARKER == "PMI"
