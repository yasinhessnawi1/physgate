"""A sheet tells the person who makes the part what it leaves open; an older sheet keeps its words.

What a maker could take wrongly from a sheet is said on it: a hole through one wall of a hollow
part gives its depth and the part's, never ``through`` alone; a computed position tolerance names
the screw's diameter it was taken with; the material and the process are said to be missing; and
no cell runs into the next. A part whose hole table takes the views' room is refused for that,
not for its size.

``version_1_drawings`` holds the records and sheets of three drawings as version 1 wrote them, on
a provisioned tool environment. Each is still drawn again in version 1's words, byte for byte,
so it passes every check it passed then and a release of its record stands.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from physgate.build.drawings import sheet
from physgate.build.drawings.check import EXIT_FAILS, EXIT_PASSES, check_drawing, exit_status
from physgate.build.drawings.record import (
    DrawingRecordV2,
    Projection,
    RecordError,
    load_drawing,
    load_part,
    parse_projection,
    render,
)

HERE = Path(__file__).resolve().parent
OLDER = HERE / "version_1_drawings"
SVG = "{http://www.w3.org/2000/svg}"
#: Each part and the folder its drawing, as made now, and the files both were drawn from lie in.
FOLDERS = {
    "bracket": "bracket_drawing",
    "offset_plate": "offset_plate_drawing",
    "plate": "plate_drawing_layout_2",
}


def _held(part: str, *, older: bool = False) -> tuple[DrawingRecordV2, Projection]:
    folder = HERE / FOLDERS[part]
    record = load_drawing((OLDER if older else folder) / f"{part}.drawing.json")
    assert isinstance(record, DrawingRecordV2)
    told = json.loads((folder / f"{part}.projection.json").read_text(encoding="utf-8"))
    return record, parse_projection(told)


def _changed(record: DrawingRecordV2, index: int, **values: Any) -> DrawingRecordV2:  # noqa: ANN401
    """The record with the fields ``values`` of its hole at ``index`` changed."""
    told = json.loads(render(record))
    told["holes"][index].update(values)
    return DrawingRecordV2.model_validate_json(json.dumps(told))


def _cells(svg: str, hole: str) -> dict[str, str]:
    root = ElementTree.fromstring(svg)  # noqa: S314 - our own file
    return {
        text.get("data-column", ""): text.text or ""
        for text in root.iter(f"{SVG}text")
        if text.get("data-hole") == hole
    }


# --- what the maker is told ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("depth_mm", "said"),
    [
        (3.0, "through 3 of {whole} only; see views"),
        (0.9, "through 0.9 of {whole} only; see views"),
    ],
)
def test_a_hole_through_one_wall_gives_its_depth_and_the_part_s_and_never_through_alone(
    depth_mm: float, said: str
) -> None:
    record, projection = _held("offset_plate")
    whole = projection.box_mm[5] - projection.box_mm[2]
    assert whole > 3.0
    through = next(i for i, hole in enumerate(record.holes) if hole.kind == "through")
    one_wall = _changed(record, through, depth={"value": depth_mm, "unit": "mm"})
    cells = _cells(sheet.drawn(one_wall, projection), record.holes[through].id)
    assert cells["depth"] == said.format(whole=sheet.length(whole))


def test_a_hole_that_crosses_the_whole_part_is_through_and_a_thousandth_does_not_change_it() -> (
    None
):
    record, projection = _held("offset_plate")
    whole = projection.box_mm[5] - projection.box_mm[2]
    through = next(i for i, hole in enumerate(record.holes) if hole.kind == "through")
    for depth in (whole, whole - 0.001):
        same = _changed(record, through, depth={"value": depth, "unit": "mm"})
        cells = _cells(sheet.drawn(same, projection), record.holes[through].id)
        assert cells["depth"] == "through"


def test_the_depth_is_measured_along_the_datum_s_own_direction() -> None:
    # A part 100 by 40 by 20 whose datum faces along y: 40 is the whole way, and 20 is not.
    record, _ = _held("offset_plate")
    assert record.datum is not None
    hole = next(hole for hole in record.holes if hole.kind == "through")
    facing = record.datum.face.normal.model_copy(update={"value": (0.0, 1.0, 0.0)})
    datum = record.datum.model_copy(
        update={"face": record.datum.face.model_copy(update={"normal": facing})}
    )
    box = (0.0, 0.0, 0.0, 100.0, 40.0, 20.0)

    def said(depth: float) -> str:
        deep = hole.model_copy(update={"depth": hole.depth.model_copy(update={"value": depth})})
        return sheet.depth_text(deep, datum, box)

    assert said(40.0) == "through"
    assert said(20.0) == "through 20 of 40 only; see views"


def test_a_computed_tolerance_names_the_screw_s_diameter_it_was_taken_with() -> None:
    # A 4.2 mm hole with an M3.5 screw declared, or one version 2 took that thread for: only its
    # diameter on the sheet tells a person with an M4 screw in hand.
    record, projection = _held("offset_plate")
    screw = next(i for i, hole in enumerate(record.holes) if hole.tag == "screw_clearance")
    size = {"value": 4.2, "unit": "mm"}
    held = json.loads(render(record))["holes"][screw]
    wider = _changed(
        record,
        screw,
        nominal=size,
        diameter=size,
        position_tolerance={
            **held["position_tolerance"],
            "tolerance": {"value": 0.7, "unit": "mm"},
        },
    )
    cells = _cells(sheet.drawn(wider, projection), record.holes[screw].id)
    assert cells["position"] == "dia 0.7 cylindrical zone to A; computed, T = H - F, F = 3.5 mm"


def test_a_designer_s_stated_tolerance_names_no_screw() -> None:
    record, projection = _held("bracket")
    fitted = next(hole for hole in record.holes if hole.tag == "locating_clearance")
    cells = _cells(sheet.drawn(record, projection), fitted.id)
    assert cells["position"].endswith("; the designer's stated value")
    assert "F =" not in cells["position"]


@pytest.mark.parametrize("measured", [3.2, 3.25, 3.256, 12.345, 123.456])
def test_the_diameter_of_a_hole_with_no_declared_function_stays_in_its_column(
    measured: float,
) -> None:
    record, projection = _held("plate")
    changed = _changed(record, 0, diameter={"value": measured, "unit": "mm"})
    said = _cells(sheet.drawn(changed, projection), record.holes[0].id)["diameter"]
    assert said == f"dia {measured} (none declared)"
    starts = {name: at for name, _head, at in sheet.COLUMNS}
    assert len(said) * sheet.CELL_ADVANCE < starts["u"] - starts["diameter"]


def test_the_longest_depth_a_sheet_can_hold_stays_in_its_column() -> None:
    # The smallest scale is 1:10, so no part on a sheet is over 4 m.
    record, _ = _held("offset_plate")
    assert record.datum is not None
    hole = next(hole for hole in record.holes if hole.kind == "through")
    deep = hole.model_copy(update={"depth": hole.depth.model_copy(update={"value": 3999.123})})
    said = sheet.depth_text(deep, record.datum, (0.0, 0.0, 0.0, 1.0, 1.0, 3999.456))
    starts = {name: at for name, _head, at in sheet.COLUMNS}
    assert said == "through 3999.123 of 3999.456 only; see views"
    assert len(said) * sheet.CELL_ADVANCE < starts["fit"] - starts["depth"]


@pytest.mark.parametrize("part", FOLDERS)
def test_the_sheet_and_the_record_say_that_no_material_and_no_process_is_named(part: str) -> None:
    record, projection = _held(part)
    said = sheet.NO_MATERIAL
    assert "material" in said and "process" in said
    assert f">{said}</text>" in sheet.drawn(record, projection)
    assert "the part's material and the process it is made by" in record.left_out


# --- the hole table's room ----------------------------------------------------------------------


def _with_holes(record: DrawingRecordV2, count: int) -> DrawingRecordV2:
    told = json.loads(render(record))
    told["holes"] = [{**told["holes"][0], "id": f"h{i + 1}"} for i in range(count)]
    return DrawingRecordV2.model_validate_json(json.dumps(told))


def test_a_part_whose_hole_table_takes_the_views_room_is_refused_for_its_holes() -> None:
    record, projection = _held("plate")
    with pytest.raises(RecordError) as refused:
        sheet.drawn(_with_holes(record, 60), projection)
    said = str(refused.value)
    assert "the table of the part's 60 holes leaves no room for the views" in said
    assert "the part does not fit" not in said


def test_a_part_that_is_itself_too_large_is_still_refused_for_its_size() -> None:
    record, projection = _held("plate")
    told = json.loads(projection.model_dump_json())
    for view in told["views"].values():
        for kind in ("visible", "hidden"):
            view[kind] = [[[x * 100, y * 100] for x, y in line] for line in view[kind]]
    with pytest.raises(RecordError, match="the part does not fit one A3 sheet"):
        sheet.drawn(_with_holes(record, 60), parse_projection(told))


# --- a drawing an older version made ------------------------------------------------------------


def _older_folder(part: str, root: Path) -> Path:
    """The part's drawing as version 1 left it: its record and sheet, and the files they name."""
    folder = root / part
    shutil.copytree(HERE / FOLDERS[part], folder)
    for name in (f"{part}.svg", f"{part}.drawing.json"):
        shutil.copyfile(OLDER / name, folder / name)
    return folder


@pytest.mark.parametrize("part", FOLDERS)
def test_a_drawing_version_1_made_is_drawn_in_its_own_words_and_passes_as_it_did(
    part: str, tmp_path: Path
) -> None:
    record, projection = _held(part, older=True)
    assert record.generator.version == "1"
    assert sheet.drawn(record, projection) == (OLDER / f"{part}.svg").read_text(encoding="utf-8")
    folder = _older_folder(part, tmp_path)
    findings = check_drawing(folder / f"{part}.drawing.json", folder / f"{part}.result.json")
    assert exit_status(findings) == EXIT_PASSES, [f for f in findings if f.verdict != "passes"]


def test_a_hole_through_one_wall_in_a_drawing_version_1_made_keeps_its_word() -> None:
    record, projection = _held("offset_plate", older=True)
    through = next(i for i, hole in enumerate(record.holes) if hole.kind == "through")
    one_wall = _changed(record, through, depth={"value": 3.0, "unit": "mm"})
    cells = _cells(sheet.drawn(one_wall, projection), record.holes[through].id)
    assert cells["depth"] == "through"


@pytest.mark.parametrize("part", ["plate", "offset_plate"])
def test_a_sheet_in_one_version_s_words_does_not_pass_beside_the_other_s_record(
    part: str, tmp_path: Path
) -> None:
    # The record says which words its sheet carries; the digests are written again, so the only
    # thing left to find the exchange is the sheet drawn again.
    folder = _older_folder(part, tmp_path)
    path = folder / f"{part}.drawing.json"
    now = (HERE / FOLDERS[part] / f"{part}.svg").read_bytes()
    (folder / f"{part}.svg").write_bytes(now)
    told = json.loads(path.read_text(encoding="utf-8"))
    made = json.loads((HERE / FOLDERS[part] / f"{part}.drawing.json").read_text(encoding="utf-8"))
    told["files"]["svg"] = made["files"]["svg"]
    path.write_text(json.dumps(told), encoding="utf-8")
    findings = check_drawing(path, folder / f"{part}.result.json")
    assert exit_status(findings) == EXIT_FAILS
    [file] = [f for f in findings if f.check == "file"]
    assert "is not the sheet this version draws from the record" in file.message


@pytest.mark.parametrize("older", [False, True])
def test_a_record_of_a_version_whose_words_are_not_known_here_does_not_pass(
    older: bool,  # noqa: FBT001 - a case of the table
    tmp_path: Path,
) -> None:
    # Everything but the version is whole: the title block and the digest name it as well.
    folder = _older_folder("plate", tmp_path)
    if not older:
        for name in ("plate.svg", "plate.drawing.json"):
            shutil.copyfile(HERE / FOLDERS["plate"] / name, folder / name)
    path, svg = folder / "plate.drawing.json", folder / "plate.svg"
    told = json.loads(path.read_text(encoding="utf-8"))
    was = told["title_block"]["generator"]
    data = svg.read_text(encoding="utf-8").replace(was, "physgate drawing 4").encode("utf-8")
    svg.write_bytes(data)
    told["generator"]["version"] = "4"
    told["title_block"]["generator"] = "physgate drawing 4"
    told["files"]["svg"]["sha256"] = hashlib.sha256(data).hexdigest()
    path.write_text(json.dumps(told), encoding="utf-8")
    findings = check_drawing(path, folder / "plate.result.json")
    assert exit_status(findings) == EXIT_FAILS
    [file] = [f for f in findings if f.verdict != "passes"]
    assert "version 4 of the generator" in file.message


@pytest.mark.parametrize("part", FOLDERS)
def test_a_drawing_made_now_is_version_2_s_and_differs_from_version_1_s_only_in_its_words(
    part: str,
) -> None:
    older, projection = _held(part, older=True)
    assert older.datum is not None
    again = sheet.compose_v2(
        projection,
        load_part(HERE / FOLDERS[part] / f"{part}.result.json"),
        older.drawn_from,
        features=older.files.features,
        datum=older.datum,
        holes=older.holes,
        fit_table=older.fit_table,
        pmi=older.pmi,
        not_dimensioned=older.not_dimensioned,
    )
    assert again.record.generator.version == "2"
    was, now = json.loads(render(older)), json.loads(render(again.record))
    assert {name for name in was if was[name] != now[name]} == {
        "files",
        "generator",
        "left_out",
        "title_block",
    }
    drawn = re.compile(r"<(?:path|rect)[^>]*>")
    older_svg = (OLDER / f"{part}.svg").read_text(encoding="utf-8")
    assert drawn.findall(again.svg) == drawn.findall(older_svg)
