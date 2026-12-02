"""KiCad pictures a committed schematic, contained, and the same schematic repeats its bytes.

The command is run as a person runs it, on a provisioned KiCad root, over a run whose merged
module commits the scripted slice's real schematic. Read here, on the pinned release:

- made a second time, into another folder, the picture is the same bytes, and so is its record;
  on macOS, where the committed fixtures were made, the picture is byte for byte the fixture,
  so what the unit rows and the screen's rows are built on is what this program makes (on
  another system the plotter may place a glyph otherwise, so only the repeat is held there);
- the operator UI's rule serves it, and serves the picture of a schematic that draws every
  kind of item the plotter has a shape for (wires solid and dashed, a bus, a junction, a
  no-connect, filled and outlined shapes, an arc, a curve, text plain, bold, turned and in an
  outline font, a text box, a table, labels of each kind);
- a schematic a real run merged, whose export is over what the screen reads because KiCad
  writes every stroke of its text as a path, is pictured within it and served;
- a schematic with an embedded bitmap is not pictured: KiCad writes the bitmap as an image
  element, which the screen refuses, and the line says so;
- the program ran inside the tool containment: nothing was written into the KiCad root, and in
  the run nothing outside its pictures folder.

``PHYSGATE_KICAD_ROOT`` names a provisioned KiCad root (``toolenv/provision.py --kicad-dest``)
at the pinned release; without it the rows skip and say so. Nothing here needs the network or a
model.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "unit" / "schematics"))

from schematic_helpers import (  # noqa: E402 - the unit rows' own run and fixtures
    FIXTURES,
    MODULE,
    PICTURE,
    REAL_RUN_EXPORT_BYTES,
    REAL_RUN_SCHEMATIC,
    SCHEMATIC,
    STEM,
    finished_run,
    tree_of,
)

from physgate.build.schematics import kicad, record, run  # noqa: E402
from physgate.toolenv.manifest import scan  # noqa: E402
from physgate.ui.design_files import MAX_SVG_BYTES, svg_refusal  # noqa: E402

pytestmark = pytest.mark.integration

NAMED_ROOT = os.environ.get("PHYSGATE_KICAD_ROOT", "")
#: The committed pictures were made on macOS: only there are KiCad's bytes held to them.
FIXTURES_MADE_HERE = sys.platform == "darwin"
VERSION = "10.0.8"


def _root() -> Path:
    if not NAMED_ROOT:
        pytest.skip("PHYSGATE_KICAD_ROOT names no provisioned KiCad root")
    return Path(NAMED_ROOT)


def _command(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, Any]]:
    status = run.main([*argv, "--json"])
    said = capsys.readouterr()
    assert status in (0, 1), said.err
    return status, json.loads(said.out)


def test_the_command_writes_the_committed_picture_twice_over_and_the_screen_serves_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root()
    before = scan([root])
    made = finished_run(tmp_path)
    untouched = tree_of(made.run_dir)
    status, told = _command([str(made.run_dir), "--kicad-root", str(root)], capsys)
    assert (status, told["kicad_version"]) == (0, VERSION), told
    picture = (made.pictures / f"{STEM}.svg").read_bytes()
    if FIXTURES_MADE_HERE:
        assert picture == PICTURE
    assert picture.startswith(record.DECLARATION + b"<svg\n") and picture.count(b"<path ") > 50
    assert record.expanded(picture).count(b"<path ") > 1000
    assert b"style" not in picture and b'stroke="#' in picture
    assert svg_refusal(picture) is None
    held = record.parse((made.pictures / f"{STEM}.picture.json").read_bytes())
    assert held == record.record_of(
        module=MODULE,
        stem=STEM,
        schematic=SCHEMATIC,
        commit=made.commit,
        picture=picture,
        kicad_version=VERSION,
    )
    # Again, into a folder elsewhere: another call, another time of export, the same bytes.
    elsewhere = tmp_path / "elsewhere"
    again, _ = _command(
        [str(made.run_dir), "--kicad-root", str(root), "--out", str(elsewhere)], capsys
    )
    assert again == 0
    for name in (f"{STEM}.svg", f"{STEM}.picture.json"):
        assert (elsewhere / MODULE / name).read_bytes() == (made.pictures / name).read_bytes()
    # And in place: nothing changes.
    _, third = _command([str(made.run_dir), "--kicad-root", str(root)], capsys)
    assert [line["change"] for line in third["schematics"]] == ["unchanged"]
    # Contained: the root as it was, and the run touched only in its pictures folder.
    assert scan([root]) == before
    assert tree_of(made.run_dir, without="schematics") == untouched


def test_a_real_run_s_schematic_whose_export_is_over_what_the_screen_reads_is_pictured(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A sheet a run merged, with a few lines of notes, is pictured and served.

    KiCad writes it as more than the screen reads, every stroke of its text a path; joined into
    lines, it fits.
    """
    root = _root()
    # Under its own name, as the run's module holds it: the title block spells the file name.
    exported = kicad.exported(kicad.found(root), REAL_RUN_SCHEMATIC, "sensor_connection.kicad_sch")
    assert len(exported) > MAX_SVG_BYTES
    if FIXTURES_MADE_HERE:
        assert len(exported) == REAL_RUN_EXPORT_BYTES
    assert len(record.repeatable(exported, "sensor_connection.svg")) <= MAX_SVG_BYTES
    made = finished_run(tmp_path, REAL_RUN_SCHEMATIC)
    status, told = _command([str(made.run_dir), "--kicad-root", str(root)], capsys)
    assert (status, [line["change"] for line in told["schematics"]]) == (0, ["made"]), told
    picture = (made.pictures / f"{STEM}.svg").read_bytes()
    assert len(picture) <= MAX_SVG_BYTES
    assert svg_refusal(picture) is None


def test_a_schematic_of_every_kind_of_drawn_item_is_pictured_and_served(tmp_path: Path) -> None:
    found = kicad.found(_root())
    assert found.version == VERSION
    drawn = (FIXTURES / "drawn_items.kicad_sch").read_bytes()
    exported = kicad.exported(found, drawn, "drawn_items.kicad_sch")
    picture = record.repeatable(exported, "drawn_items.svg")
    assert svg_refusal(picture) is None
    again = kicad.exported(found, drawn, "drawn_items.kicad_sch")
    assert record.repeatable(again, "drawn_items.svg") == picture
    if FIXTURES_MADE_HERE:
        assert picture == (FIXTURES / "drawn_items.svg").read_bytes()
    # The plotter wrote what the fixture was drawn to exercise.
    assert b"style" not in picture
    for written in (b"<circle ", b'stroke-dasharray="', b'fill-rule="evenodd"', b"rotate("):
        assert written in picture, written


def test_a_schematic_with_an_embedded_bitmap_is_not_pictured_and_says_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root()
    made = finished_run(tmp_path, (FIXTURES / "with_bitmap.kicad_sch").read_bytes())
    status, told = _command([str(made.run_dir), "--kicad-root", str(root)], capsys)
    (line,) = told["schematics"]
    assert status == 1
    assert line["change"] == "not pictured"
    assert "it holds the element image" in line["reason"]
    assert not (made.run_dir / "schematics").exists()
