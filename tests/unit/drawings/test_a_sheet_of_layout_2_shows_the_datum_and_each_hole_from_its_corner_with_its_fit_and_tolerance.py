"""The sheet of a layout 2 drawing: the datum's mark, each hole from the datum's corner, its fit.

Two committed drawings, each made by ``physgate drawing make`` on a provisioned tool environment
and passing every line of ``check`` there: the sensor bracket of ``show_bracket.py`` (three
screw clearance holes and one locating hole, all declared) and the offset plate of
``feature_part_scripts.py`` (four holes of four sizes, no mirror of which maps onto itself, one
of them declared nothing). The rows read the SVG as text and hold it to the record; none needs a
kernel.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from physgate.build.drawings import fits, sheet
from physgate.build.drawings.check import EXIT_PASSES, check_drawing, exit_status
from physgate.build.drawings.record import (
    TITLE_FIELDS,
    DrawingRecordV2,
    Projection,
    RecordError,
    load_drawing,
    load_part,
    parse_projection,
    render,
)
from physgate.ui.drawings import svg_refusal

HERE = Path(__file__).resolve().parent
SVG = "{http://www.w3.org/2000/svg}"
PARTS = ("bracket", "offset_plate")


class Made:
    """One committed drawing: its record, its projection and its sheet."""

    def __init__(self, part: str) -> None:
        self.part = part
        self.folder = HERE / f"{part}_drawing"
        held = load_drawing(self.folder / f"{part}.drawing.json")
        assert isinstance(held, DrawingRecordV2)
        self.record = held
        self.projection: Projection = parse_projection(
            json.loads((self.folder / f"{part}.projection.json").read_text(encoding="utf-8"))
        )
        self.svg = (self.folder / f"{part}.svg").read_text(encoding="utf-8")

    def cells(self, svg: str | None = None) -> dict[str, dict[str, str]]:
        """Each hole's row of the hole table, by the column each cell is marked with."""
        root = ElementTree.fromstring(self.svg if svg is None else svg)  # noqa: S314 - our own file
        rows: dict[str, dict[str, str]] = {}
        for text in root.iter(f"{SVG}text"):
            hole, column = text.get("data-hole"), text.get("data-column")
            if hole is not None and column is not None:
                rows.setdefault(hole, {})[column] = text.text or ""
        return rows

    def marked(self, attribute: str) -> list[ElementTree.Element]:
        root = ElementTree.fromstring(self.svg)  # noqa: S314 - our own file
        return [element for element in root.iter() if element.get(attribute) is not None]


@pytest.fixture(params=PARTS)
def made(request: pytest.FixtureRequest) -> Made:
    return Made(request.param)


def _with_holes(made: Made, holes: list[dict[str, Any]], **more: Any) -> DrawingRecordV2:  # noqa: ANN401
    held = json.loads(render(made.record))
    held["holes"] = holes
    held.update(more)
    return DrawingRecordV2.model_validate_json(json.dumps(held))


# --- the committed drawings are real ones ------------------------------------------------------


def test_each_committed_drawing_passes_every_line_of_the_checker(made: Made) -> None:
    findings = check_drawing(
        made.folder / f"{made.part}.drawing.json", made.folder / f"{made.part}.result.json"
    )
    assert [f.check for f in findings][-4:] == ["datum", "holes", "fits", "pmi"]
    assert exit_status(findings) == EXIT_PASSES, [f for f in findings if f.verdict != "passes"]


# --- nothing on the sheet comes from anywhere but the record -----------------------------------


def test_the_sheet_is_drawn_again_from_its_record_and_projection_alone_as_the_same_bytes(
    made: Made,
) -> None:
    assert sheet.drawn(made.record, made.projection) == made.svg
    assert sheet.drawn(made.record, made.projection) == made.svg


def test_the_drawing_is_composed_again_from_its_files_as_the_same_bytes(made: Made) -> None:
    record = made.record
    assert record.datum is not None
    part = load_part(made.folder / f"{made.part}.result.json")
    again = sheet.compose_v2(
        made.projection,
        part,
        record.drawn_from,
        features=record.files.features,
        datum=record.datum,
        holes=record.holes,
        fit_table=record.fit_table,
        pmi=record.pmi,
    )
    assert again.svg == made.svg
    assert render(again.record) == (made.folder / f"{made.part}.drawing.json").read_text("utf-8")
    assert again.projection == (made.folder / f"{made.part}.projection.json").read_text("utf-8")


def test_a_changed_hole_in_the_record_changes_the_sheet_drawn_from_it(made: Made) -> None:
    holes = json.loads(render(made.record))["holes"]
    holes[0]["position"]["u"]["value"] += 1.0
    assert sheet.drawn(_with_holes(made, holes), made.projection) != made.svg


def test_a_record_with_no_datum_or_another_scale_is_not_drawn(made: Made) -> None:
    held = json.loads(render(made.record))
    held["datum"] = None
    with pytest.raises(RecordError, match="no datum"):
        sheet.drawn(DrawingRecordV2.model_validate_json(json.dumps(held)), made.projection)
    held = json.loads(render(made.record))
    held["scale"] = {"value": 0.1, "unit": "1", "shown_as": "1:10"}
    held["title_block"]["scale"] = "1:10"
    with pytest.raises(RecordError, match="places the views at"):
        sheet.drawn(DrawingRecordV2.model_validate_json(json.dumps(held)), made.projection)


# --- the hole table ----------------------------------------------------------------------------


def test_each_hole_has_one_row_with_its_diameter_position_and_depth_as_the_record_holds_them(
    made: Made,
) -> None:
    rows = made.cells()
    assert list(rows) == [hole.id for hole in made.record.holes]
    for hole in made.record.holes:
        row = rows[hole.id]
        assert row["hole"] == hole.id
        assert row["diameter"] == f"dia {sheet.length(hole.diameter.value)}"
        assert float(row["u"]) == pytest.approx(hole.position.u.value, abs=0.0005)
        assert float(row["v"]) == pytest.approx(hole.position.v.value, abs=0.0005)
        if hole.kind == "through":
            assert row["depth"] == "through"
        else:
            assert row["depth"] == f"blind, {sheet.length(hole.depth.value)} deep"


def test_the_bracket_s_rows_say_each_hole_s_fit_its_mate_and_play_and_whose_tolerance_it_is() -> (
    None
):
    rows = Made("bracket").cells()
    screw = "H13 +180/0 um; no mating part"
    computed = "dia 0.4 cylindrical zone to A; computed, T = H - F"
    assert [(r["diameter"], r["u"], r["v"]) for r in rows.values()] == [
        ("dia 3.4", "4.5", "16.5"),
        ("dia 3.4", "15.5", "5.5"),
        ("dia 4", "30.5", "5.5"),
        ("dia 3.4", "41.5", "16.5"),
    ]
    assert [(r["fit"], r["position"]) for r in rows.values()] == [
        (screw, computed),
        (screw, computed),
        (
            "H7 +12/0 um; mate h6, clearance 0 to 20 um",
            "dia 0.05 cylindrical zone to A; the designer's stated value",
        ),
        (screw, computed),
    ]


def test_a_hole_the_role_declared_nothing_for_says_no_fit_declared_and_has_no_tolerance() -> None:
    made = Made("offset_plate")
    [bare] = [hole for hole in made.record.holes if hole.tag is None]
    row = made.cells()[bare.id]
    assert row["fit"] == "no fit declared"
    assert row["position"] == "no position tolerance: the hole has no functional tag"


def test_a_position_is_framed_as_exact_only_where_a_position_tolerance_holds_the_hole() -> None:
    made = Made("offset_plate")
    framed = {element.get("data-basic") for element in made.marked("data-basic")}
    controlled = {
        element.get("data-control-frame") for element in made.marked("data-control-frame")
    }
    held = [hole.id for hole in made.record.holes if hole.position_tolerance is not None]
    assert len(held) == 3
    assert framed == {f"{hole}-{axis}" for hole in held for axis in ("u", "v")}
    assert controlled == set(held)


def test_a_fitted_hole_with_no_stated_tolerance_says_it_is_not_declared() -> None:
    made = Made("bracket")
    holes = json.loads(render(made.record))["holes"]
    holes[2]["position_tolerance"] = None
    rows = made.cells(sheet.drawn(_with_holes(made, holes), made.projection))
    assert rows["h3"]["position"] == "position tolerance not declared"
    assert rows["h3"]["fit"] == "H7 +12/0 um; mate h6, clearance 0 to 20 um"


def test_a_press_fit_states_its_computed_interference_which_can_be_none() -> None:
    made = Made("bracket")
    record = made.record
    assert record.datum is not None
    declared = json.loads((made.folder / "bracket.fits.json").read_text(encoding="utf-8"))
    declared["holes"][3]["tag"] = "press_fit"
    bare = tuple(
        hole.model_copy(update={"tag": None, "fit": None, "position_tolerance": None})
        for hole in record.holes
    )
    filled, table = fits.fill_holes(
        bare, record.datum, fits.PartFits.model_validate(declared, strict=False),
        fits.shipped_table(),
    )  # fmt: skip
    pressed = record.model_copy(update={"holes": filled, "fit_table": table})
    rows = made.cells(sheet.drawn(pressed, made.projection))
    assert rows["h3"]["fit"] == "H7 +12/0 um; mate p6, interference 0 to 20 um"


def test_a_fit_that_is_not_the_table_s_for_the_hole_is_not_drawn() -> None:
    made = Made("bracket")
    holes = json.loads(render(made.record))["holes"]
    holes[2]["fit"]["upper"]["value"] = 15.0
    with pytest.raises(RecordError, match="hole h3's fit H7 is not what this version's fit table"):
        sheet.drawn(_with_holes(made, holes), made.projection)
    holes = json.loads(render(made.record))["holes"]
    table = json.loads(render(made.record))["fit_table"] | {"sha256": "0" * 64}
    with pytest.raises(RecordError, match="is not what this version's fit table"):
        sheet.drawn(_with_holes(made, holes, fit_table=table), made.projection)


# --- the datum's mark and where the holes are drawn --------------------------------------------


def _circles(group: ElementTree.Element) -> list[tuple[float, float, float]]:
    """Each closed many-sided line of a view as (centre x, centre y, width) on the sheet."""
    found = []
    for path in group.iter(f"{SVG}path"):
        points = [
            (float(x), float(y))
            for x, y in re.findall(r"[ML](-?[0-9.]+) (-?[0-9.]+)", path.get("d", ""))
        ]
        if len(points) > 12 and points[0] == points[-1]:  # noqa: PLR2004 - a curve, closed
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            found.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs)))
    return found


def test_each_hole_s_centre_mark_is_on_the_circle_the_kernel_projected_for_it(made: Made) -> None:
    # The offset plate is why this can fail: mirrored or swapped, no mark would be on a circle
    # of its own diameter.
    root = ElementTree.fromstring(made.svg)  # noqa: S314 - our own file
    [view] = [g for g in root.iter(f"{SVG}g") if g.get("id") == "view-top"]
    circles = _circles(view)
    [drawn] = [g for g in root.iter(f"{SVG}g") if g.get("id") == "holes"]
    marks = [p for p in drawn.iter(f"{SVG}path") if p.get("class") == "centre"]
    scale = made.record.scale.value
    assert len(marks) == 2 * len(made.record.holes)
    for hole, across in zip(made.record.holes, marks[::2], strict=True):
        (x1, y1), (x2, _y2) = (
            (float(x), float(y))
            for x, y in re.findall(r"[ML](-?[0-9.]+) (-?[0-9.]+)", across.get("d", ""))
        )
        centre = ((x1 + x2) / 2, y1)
        width = hole.diameter.value * scale
        assert any(
            abs(cx - centre[0]) <= 0.01 and abs(cy - centre[1]) <= 0.01 and abs(w - width) <= 0.01  # noqa: PLR2004
            for cx, cy, w in circles
        ), (hole.id, centre, width)


def test_no_mirror_of_the_offset_plate_s_holes_puts_every_mark_on_its_circle() -> None:
    made = Made("offset_plate")
    held = json.loads(render(made.record))
    width = made.record.overall["length_x"].value
    for hole in held["holes"]:
        hole["position"]["u"]["value"] = width - hole["position"]["u"]["value"]
    mirrored = sheet.drawn(DrawingRecordV2.model_validate_json(json.dumps(held)), made.projection)
    assert mirrored != made.svg


def test_the_datum_s_letter_is_marked_once_in_a_frame_on_the_view_that_shows_its_face_edge_on(
    made: Made,
) -> None:
    [mark] = made.marked("data-datum")
    assert mark.get("data-datum") == "A" and mark.get("id") == "datum"
    [letter] = made.marked("data-datum-letter")
    assert letter.text == "A"
    [frame] = [r for r in mark.iter(f"{SVG}rect") if r.get("class") == "datum-frame"]
    x, y = float(frame.get("x", "nan")), float(frame.get("y", "nan"))
    assert x <= float(letter.get("x", "nan")) <= x + float(frame.get("width", "nan"))
    assert y <= float(letter.get("y", "nan")) <= y + float(frame.get("height", "nan"))


def test_a_datum_on_the_lower_face_is_marked_below_the_front_view_and_one_on_the_upper_above() -> (
    None
):
    # The bracket's datum is its lower face (outward normal down), the offset plate's its upper.
    tips = {}
    for part in PARTS:
        made = Made(part)
        assert made.record.datum is not None
        [mark] = made.marked("data-datum")
        [triangle] = [p for p in mark.iter(f"{SVG}path") if p.get("class") == "datum-mark"]
        ys = [
            float(y) for _x, y in re.findall(r"[ML](-?[0-9.]+) (-?[0-9.]+)", triangle.get("d", ""))
        ]
        tips[part] = (made.record.datum.face.normal.value[2], ys[2] - ys[0])
    assert tips["bracket"][0] == -1.0 and tips["bracket"][1] > 0
    assert tips["offset_plate"][0] == 1.0 and tips["offset_plate"][1] < 0


def test_a_datum_along_none_of_the_part_s_axes_is_not_drawn() -> None:
    made = Made("bracket")
    held = json.loads(render(made.record))
    held["datum"]["face"]["normal"]["value"] = [0.0, 0.6, -0.8]
    with pytest.raises(RecordError, match="along none of the part's axes"):
        sheet.drawn(DrawingRecordV2.model_validate_json(json.dumps(held)), made.projection)


# --- the notes and the words -------------------------------------------------------------------


def test_the_notes_say_the_datum_s_rule_the_fit_table_s_limit_and_the_step_file(made: Made) -> None:
    said: dict[str, str] = {}
    for element in made.marked("data-note"):
        name = element.get("data-note") or ""
        said[name] = (said.get(name, "") + " " + (element.text or "")).strip()
    record = made.record
    assert record.datum is not None and record.fit_table is not None and record.pmi is not None
    assert said["datum"].startswith("Datum A: the largest planar face")
    assert record.datum.tie_break in said["datum"]
    assert fits.EDITION_LIMIT in said["fits"] and fits.LIMIT in said["fits"]
    assert record.fit_table.sha256 in said["fits"]
    assert record.pmi.file.sha256 in said["pmi"] and record.pmi.file.file in said["pmi"]
    assert (
        "T = H - F" in said["tolerances"] and "no material condition modifier" in said["tolerances"]
    )


def test_the_sheet_and_the_record_claim_no_fitness_for_manufacture_and_no_release(
    made: Made,
) -> None:
    assert made.record.shown == sheet.SHOWN_V2 and made.record.left_out == sheet.LEFT_OUT_V2
    assert "nothing here claims the drawing is fit to manufacture from" in sheet.LEFT_OUT_V2
    assert "approval queue" in sheet.LEFT_OUT_V2
    assert sheet.NOTE_V2 in made.svg and "No part has been made from this drawing" in sheet.NOTE_V2
    # The first layout's note denies what this sheet carries.
    assert sheet.NOTE not in made.svg


def test_the_title_block_is_the_first_layout_s_fields_in_its_order(made: Made) -> None:
    fields = [element.get("data-field") for element in made.marked("data-field")]
    assert fields == list(TITLE_FIELDS)
    assert made.record.title_block["part"] == made.part


def test_the_operator_s_page_admits_the_sheet_as_a_plain_drawing(made: Made) -> None:
    assert svg_refusal(made.svg.encode("utf-8")) is None


# --- an edge drawn once ------------------------------------------------------------------------


def _projection(visible: list[Any], hidden: list[Any]) -> Projection:
    made = Made("bracket")
    told = json.loads(made.projection.model_dump_json())
    told["views"]["front"] = {"visible": visible, "hidden": hidden}
    return parse_projection(told)


def test_a_hidden_line_that_lies_on_a_visible_one_is_left_out_and_any_other_is_kept() -> None:
    edge = [[0.0, 0.0], [10.0, 0.0]]
    on_it = [[2.0, 0.0], [8.0, 0.0]]
    on_two = [[5.0, 0.0], [15.0, 0.0]]
    partly = [[5.0, 0.0], [25.0, 0.0]]
    beside = [[2.0, 0.5], [8.0, 0.5]]
    crossing = [[5.0, -1.0], [5.0, 1.0]]
    told = _projection(
        [edge, [[10.0, 0.0], [20.0, 0.0]]], [on_it, on_two, partly, beside, crossing, edge]
    )
    kept = sheet.without_covered_hidden(told).views["front"].hidden
    assert [list(map(list, line)) for line in kept] == [partly, beside, crossing]
    assert sheet.without_covered_hidden(told).views["front"].visible == told.views["front"].visible
    # Again changes nothing more.
    once = sheet.without_covered_hidden(told)
    assert sheet.without_covered_hidden(once) == once


def test_the_record_and_the_projection_beside_it_count_the_lines_the_sheet_draws(
    made: Made,
) -> None:
    root = ElementTree.fromstring(made.svg)  # noqa: S314 - our own file
    for view in made.record.views:
        [group] = [g for g in root.iter(f"{SVG}g") if g.get("id") == f"view-{view.name}"]
        hidden = [p for p in group.iter(f"{SVG}path") if p.get("class") == "hidden"]
        assert (
            len(hidden) == view.hidden_paths.value == len(made.projection.views[view.name].hidden)
        )
    assert sheet.without_covered_hidden(made.projection) == made.projection
