"""The sheet of a layout 2 drawing: the datum's mark, each hole from the datum's corner, its fit.

Two committed drawings, each made by ``physgate drawing make`` on a provisioned tool environment
and passing every line of ``check`` there: the sensor bracket of ``show_bracket.py`` (three
screw clearance holes and one locating hole, all declared) and the offset plate of
``feature_part_scripts.py`` (four holes of four sizes, no mirror of which maps onto itself, one
of them declared nothing). The rows read the SVG as text and hold it to the record; none needs a
kernel.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from physgate.build.drawings import fits, sheet
from physgate.build.drawings.check import EXIT_PASSES, check_drawing, exit_status
from physgate.build.drawings.record import (
    TITLE_FIELDS,
    DrawingRecordV2,
    Positive,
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
        measured = sheet.length(hole.diameter.value)
        if hole.nominal is None:
            assert row["diameter"] == f"dia {measured} (none declared)"
        else:
            assert (
                row["diameter"] == f"dia {sheet.length(hole.nominal.value)} (measured {measured})"
            )
        assert float(row["u"]) == pytest.approx(hole.position.u.value, abs=0.0005)
        assert float(row["v"]) == pytest.approx(hole.position.v.value, abs=0.0005)
        if hole.kind == "through":
            assert row["depth"] == "through"
        else:
            assert row["depth"].startswith(f"blind {sheet.length(hole.depth.value)} deep from ")


def test_a_blind_hole_s_row_says_which_side_it_is_drilled_from() -> None:
    # The offset plate's datum is its upper face: the 3 mm hole is cut from above, on the
    # datum's side, and the 5 mm hole from below.
    made = Made("offset_plate")
    rows = made.cells()
    by_size = {hole.diameter.value: rows[hole.id]["depth"] for hole in made.record.holes}
    assert by_size[3.0] == "blind 3 deep from A's side"
    assert by_size[5.0] == "blind 5 deep from the side opposite A"
    assert by_size[4.0] == by_size[6.5] == "through"


def test_a_fit_is_looked_up_and_shown_at_the_declared_size_with_the_measured_one_beside_it() -> (
    None
):
    # Declared 4.0 mm, modelled 4.005 mm: the row shows both, and the fit is the declared size's.
    made = Made("bracket")
    holes = json.loads(render(made.record))["holes"]
    holes[2]["diameter"]["value"] = 4.005
    rows = made.cells(sheet.drawn(_with_holes(made, holes), made.projection))
    assert rows["h3"]["diameter"] == "dia 4 (measured 4.005)"
    assert rows["h3"]["fit"] == "H7 +12/0 um; mate h6, clearance 0 to 20 um"
    # Declared 6.0 mm and modelled 6.005 mm: 6.0 is in the range up to 6 mm, where the measured
    # size is not, and the row still shows the declared size's fit.
    holes[2]["diameter"]["value"], holes[2]["nominal"]["value"] = 6.005, 6.0
    rows = made.cells(sheet.drawn(_with_holes(made, holes), made.projection))
    assert rows["h3"]["diameter"] == "dia 6 (measured 6.005)"
    assert rows["h3"]["fit"].startswith("H7 +12/0 um")
    # A fit with no declared size recorded is not drawn: the measured size is never looked up.
    holes[2]["nominal"] = None
    with pytest.raises(RecordError, match="holds no declared nominal diameter"):
        sheet.drawn(_with_holes(made, holes), made.projection)


def test_the_checker_draws_a_hole_measured_past_its_range_at_its_declared_size(
    tmp_path: Path,
) -> None:
    # Declared 6.0 mm and modelled 6.005 mm, in the record of a copy of the bracket's drawing:
    # the checker draws the sheet again at the declared size's fit, so the file line fails only
    # because the committed sheet shows the old size, never because no sheet can be drawn.
    made = Made("bracket")
    folder = tmp_path / "bracket_drawing"
    shutil.copytree(made.folder, folder)
    holes = json.loads(render(made.record))["holes"]
    holes[2]["diameter"]["value"], holes[2]["nominal"]["value"] = 6.005, 6.0
    record = folder / "bracket.drawing.json"
    record.write_text(render(_with_holes(made, holes)), encoding="utf-8")
    found = {f.check: f for f in check_drawing(record, folder / "bracket.result.json")}
    said = found["file"].message
    assert found["file"].verdict == "fails"
    assert "no sheet can be drawn again" not in said, said
    assert "bracket.svg is not the sheet this version draws from the record" in said


def test_the_bracket_s_rows_say_each_hole_s_fit_its_mate_and_play_and_whose_tolerance_it_is() -> (
    None
):
    rows = Made("bracket").cells()
    screw = "H13 +180/0 um; no mating part"
    computed = "dia 0.4 cylindrical zone to A; computed, T = H - F, F = 3 mm"
    assert [(r["diameter"], r["u"], r["v"]) for r in rows.values()] == [
        ("dia 3.4 (measured 3.4)", "4.5", "16.5"),
        ("dia 3.4 (measured 3.4)", "15.5", "5.5"),
        ("dia 4 (measured 4)", "30.5", "5.5"),
        ("dia 3.4 (measured 3.4)", "41.5", "16.5"),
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
        hole.model_copy(
            update={"nominal": None, "tag": None, "fit": None, "position_tolerance": None}
        )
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
    # What no tolerance on the sheet holds is said beside the tolerances.
    assert sheet.NOT_HELD in said["tolerances"]
    assert "the pattern's place from the part's edges is held by no tolerance" in sheet.NOT_HELD
    assert "each at the hole's declared size" in said["fits"]
    # Where the positions are from is stated, with the view the origin is marked on.
    assert "from the origin, the corner" in said["positions"]
    assert "marked on the TOP view" in said["positions"]
    assert "the origin is a corner of datum A's face" in said["positions"]
    assert "not-dimensioned" not in said


def test_the_sheet_and_the_record_claim_no_fitness_for_manufacture_and_no_release(
    made: Made,
) -> None:
    assert made.record.shown == sheet.SHOWN_V2 and made.record.left_out == sheet.LEFT_OUT_V2
    assert "nothing here claims the drawing is fit to manufacture from" in sheet.LEFT_OUT_V2
    assert "approval queue" in sheet.LEFT_OUT_V2
    assert "every sheet says NOT FOR MANUFACTURE, released or not" in sheet.LEFT_OUT_V2
    # The first layout's note denies what this sheet carries.
    assert sheet.NOTE not in made.svg


def test_every_sheet_says_not_for_manufacture_in_its_title_block_and_why_it_always_does(
    made: Made,
) -> None:
    [stamp] = made.marked("data-stamp")
    assert stamp.text == sheet.STAMP == "NOT FOR MANUFACTURE"
    assert stamp.get("class") == "stamp"
    lines = [element.text for element in made.marked("data-stamp-line")]
    assert tuple(lines) == sheet.NOTE_V2
    said = " ".join(sheet.NOTE_V2)
    assert "a sheet cannot know its own release" in said
    assert "approve of this record's bytes in the run's approval queue" in said
    assert "the operator's page and the assembly manual show that state beside the sheet" in said
    assert "no part was made from it" in said
    # The same words whatever the queue holds: nothing of a release is in the record to draw.
    assert sheet.drawn(made.record, made.projection) == made.svg
    assert "NOT FOR MANUFACTURE" in sheet.RELEASE_WORDS and "released or not" in sheet.RELEASE_WORDS


def test_the_origin_of_the_hole_positions_is_marked_on_the_view_that_shows_the_datum_face_on(
    made: Made,
) -> None:
    root = ElementTree.fromstring(made.svg)  # noqa: S314 - our own file
    [drawn] = [g for g in root.iter(f"{SVG}g") if g.get("id") == "holes"]
    cross = [p for p in drawn.iter(f"{SVG}path") if p.get("class") == "origin"]
    [word] = [t for t in drawn.iter(f"{SVG}text") if t.get("data-origin") == "A"]
    assert len(cross) == 2 and word.text == "origin"
    # The two strokes cross on one point, and the u and v arrows start from it.
    ends = [
        [
            (float(x), float(y))
            for x, y in re.findall(r"[ML](-?[0-9.]+) (-?[0-9.]+)", p.get("d", ""))
        ]
        for p in cross
    ]
    centres = {(round((a[0] + b[0]) / 2, 3), round((a[1] + b[1]) / 2, 3)) for a, b in ends}
    assert len(centres) == 1
    [centre] = centres
    arrows = [p for p in drawn.iter(f"{SVG}path") if p.get("class") == "dimension-line"]
    starts = {
        tuple(float(c) for c in re.findall(r"M(-?[0-9.]+) (-?[0-9.]+)", p.get("d", ""))[0])
        for p in arrows
    }
    assert starts == {centre}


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


# --- no text leaves its frame ------------------------------------------------------------------

#: The size of each class of text on the sheet, in millimetres, as the style sheet sets it.
SIZES = dict(re.findall(r"\.([a-z-]+)\{font-size:([0-9.]+)px", sheet.STYLE_V2))
Box = tuple[float, float, float, float]


def _box(text: ElementTree.Element) -> Box:
    """The box a text takes on the sheet: left, top, right, bottom, in millimetres.

    The sheet's text is monospace, so a text is as wide as its characters times the advance
    the sheet lays its own frames out by; a text turned a quarter runs up the sheet instead.
    """
    size = float(SIZES[text.get("class") or ""])
    run = len("".join(text.itertext())) * size * sheet.ADVANCE_PER_SIZE
    x, y = float(text.get("x", "nan")), float(text.get("y", "nan"))
    middle = text.get("text-anchor") == "middle"
    if "rotate(-90" in (text.get("transform") or ""):
        low = y - run / 2 if middle else y - run
        return (x - size, low, x + 0.3 * size, low + run)
    left = x - run / 2 if middle else x
    return (left, y - size, left + run, y + 0.3 * size)


def _inside(box: Box, frame: Box) -> bool:
    return box[0] >= frame[0] and box[1] >= frame[1] and box[2] <= frame[2] and box[3] <= frame[3]


def _overruns(svg: str) -> list[str]:
    """Each text of the sheet that leaves its frame, in words; none for a sheet that holds them.

    Every text is inside the sheet's border; a title block's text inside the title block; a
    hole table's heading or cell inside its own column; a note left of the title block and
    below the hole table.
    """
    root = ElementTree.fromstring(svg)  # noqa: S314 - our own file
    border = (
        sheet.BORDER,
        sheet.BORDER,
        sheet.SHEET_W - sheet.BORDER,
        sheet.SHEET_H - sheet.BORDER,
    )
    title = (border[2] - sheet.TITLE_W, border[3] - sheet.TITLE_H, border[2], border[3])
    table_left = border[2] - sheet.TABLE_W
    starts = [at for _name, _head, at in sheet.COLUMNS]
    columns = {
        at: (table_left + at, border[1], table_left + after - 0.5, border[3])
        for at, after in zip(starts, [*starts[1:], sheet.TABLE_W], strict=True)
    }
    frames: dict[str, Box] = {"title-block": title}
    out: list[str] = []
    seen = 0
    for group in root.iter(f"{SVG}g"):
        for text in group.findall(f"{SVG}text"):
            seen += 1
            box, said = _box(text), "".join(text.itertext())
            frame = frames.get(group.get("id") or "", border)
            if group.get("id") == "hole-table":
                at = round(float(text.get("x", "nan")) - table_left, 3)
                frame = columns[at]
            elif group.get("id") == "notes":
                frame = (border[0], title[1] - 2.0, title[0], border[3])
            if not (_inside(box, frame) and _inside(box, border)):
                out.append(f"{group.get('id')}: {said!r} takes {box}, outside {frame}")
    assert seen == len(list(root.iter(f"{SVG}text"))), "a text outside every group is not read"
    return out


def test_no_text_of_a_committed_sheet_overruns_the_title_block_its_column_or_the_sheet(
    made: Made,
) -> None:
    assert _overruns(made.svg) == []


def test_the_title_block_s_words_fit_it_and_a_line_too_long_for_it_is_seen_to_overrun(
    made: Made,
) -> None:
    # The row sees an overrun where there is one: the stamp's lines as one line run past the
    # title block's right edge, as the sentence there once did.
    one_line = made.svg.replace(sheet.NOTE_V2[0], " ".join(sheet.NOTE_V2))
    assert one_line != made.svg
    [overrun] = _overruns(one_line)
    assert overrun.startswith("title-block:")


def _longest(made: Made) -> DrawingRecordV2:
    """The record with the longest values a sheet is asked to hold, in every field it draws."""
    held = json.loads(render(made.record))
    name = "a" + "b" * 63
    held["part"] = held["title_block"]["part"] = name
    held["drawn_from"]["file"] = held["title_block"]["drawn_from"] = f"exports/{name}.step"
    table = fits.shipped_table()
    for index, hole in enumerate(held["holes"]):
        # 49.999 mm declared and measured, a transition fit (the longest words of a fit), a
        # position far along both directions, blind and deep from the far side.
        nominal = {"value": 49.999, "unit": "mm"}
        found = fits.lookup(table.table, "locating_transition", Positive(value=49.999, unit="mm"))
        hole.update(
            diameter=dict(nominal),
            nominal=dict(nominal),
            position={
                "u": {"value": 399.999 - index, "unit": "mm"},
                "v": {"value": 399.999, "unit": "mm"},
            },
            depth={"value": 399.999, "unit": "mm"},
            kind="blind",
            # Along the datum's outward normal: drilled from the side opposite the datum.
            axis={
                "value": [c + 0.0 for c in held["datum"]["face"]["normal"]["value"]],
                "unit": "1",
            },
            tag="locating_transition",
            fit=fits.recorded_fit(found).model_dump(mode="json"),
            position_tolerance={
                "tolerance": {"value": 12.345, "unit": "mm"},
                "zone": "cylindrical",
                "datums": ["A"],
            },
        )
    held["fit_table"] = fits.recorded_fit_table(table).model_dump(mode="json")
    held["datum"]["corner"]["value"] = [-399.999, -399.999, -399.999]
    held["datum"]["face"]["centre"]["value"] = [-399.999, -399.999, -399.999]
    held["datum"]["face"]["area"]["value"] = 159999.999
    held["not_dimensioned"] = [
        "12 planar faces not on the part's box (a step, a pocket, a notch or a boss)",
        "4 sides of the box are not whole faces of the part",
        "datum A's face is not the box's whole rectangle",
        "the face opposite datum A is not the box's whole rectangle",
        "a boss or a pin of diameter 8, 12.5, 20, 33.125 mm",
    ]
    return DrawingRecordV2.model_validate_json(json.dumps(held))


def test_the_longest_values_a_sheet_holds_stay_inside_their_frames(made: Made) -> None:
    longest = _longest(made)
    svg = sheet.drawn(longest, made.projection)
    rows = made.cells(svg)
    assert rows["h1"]["diameter"] == "dia 49.999 (measured 49.999)"
    assert rows["h1"]["depth"] == "blind 399.999 deep from the side opposite A"
    assert rows["h1"]["fit"] == "H7 +25/0 um; mate k6, from interference 18 to clearance 23 um"
    assert rows["h1"]["position"] == "dia 12.345 cylindrical zone to A; the designer's stated value"
    # The marks of this record (the holes', the origin's, the datum's) lie wherever its far
    # numbers put them; every text that has a frame of its own (the title block, the table,
    # the notes) is held to it.
    held = [line for line in _overruns(svg) if not line.startswith(("holes:", "datum:"))]
    assert held == []


def test_notes_that_do_not_fit_the_sheet_refuse_the_drawing_in_a_sentence(made: Made) -> None:
    held = json.loads(render(made.record))
    held["not_dimensioned"] = ["a feature with a long name " * 12] * 8
    record = DrawingRecordV2.model_validate_json(json.dumps(held))
    with pytest.raises(RecordError, match=r"the sheet's notes take \d+ lines and it has room for"):
        sheet.drawn(record, made.projection)


# --- what is given no dimension ----------------------------------------------------------------


def test_a_part_with_features_given_no_dimension_says_so_in_a_note_and_of_its_origin(
    made: Made,
) -> None:
    held = json.loads(render(made.record))
    held["not_dimensioned"] = [
        "2 planar faces not on the part's box (a step, a pocket, a notch or a boss)",
        "2 sides of the box are not whole faces of the part",
    ]
    record = DrawingRecordV2.model_validate_json(json.dumps(held))
    svg = sheet.drawn(record, made.projection)
    assert svg != made.svg
    said: dict[str, str] = {}
    for element in ElementTree.fromstring(svg).iter(f"{SVG}text"):  # noqa: S314 - our own
        name = element.get("data-note")
        if name is not None:
            said[name] = (said.get(name, "") + " " + (element.text or "")).strip()
    # The note comes first, in capitals, and names each entry of the record's list.
    assert next(iter(said)) == "not-dimensioned"
    assert said["not-dimensioned"].startswith(
        "THIS PART HAS FEATURES THIS VERSION DOES NOT DIMENSION: 2 planar faces not on"
    )
    assert "2 sides of the box are not whole faces of the part" in said["not-dimensioned"]
    assert "Only the part's box and its holes are dimensioned" in said["not-dimensioned"]
    assert (
        "the part is not its whole box, so the origin need not be a point of the part"
        in (said["positions"])
    )
    assert _overruns(svg) == []


# --- a sheet that says anything its record does not --------------------------------------------


def _resealed(made: Made, root: Path, edit: Callable[[str], str]) -> Path:
    """The committed drawing in ``root`` with its SVG edited and the record naming the edit."""
    shutil.copytree(made.folder, root)
    path = root / f"{made.part}.svg"
    before = path.read_text(encoding="utf-8")
    after = edit(before)
    assert after != before, "the edit changed nothing"
    path.write_text(after, encoding="utf-8", newline="\n")
    data = path.read_bytes()
    record = root / f"{made.part}.drawing.json"
    held = json.loads(record.read_text(encoding="utf-8"))
    held["files"]["svg"] = {
        "file": path.name,
        "size": {"value": len(data), "unit": "byte"},
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    record.write_text(json.dumps(held, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return record


def _cell(svg: str, hole: str, column: str, old: str, new: str) -> str:
    marked = f'data-hole="{hole}" data-column="{column}"'
    start = svg.index(marked)
    end = svg.index("</text>", start)
    assert old in svg[start:end]
    return svg[:start] + svg[start:end].replace(old, new) + svg[end:]


DOCTORED: dict[str, Callable[[str], str]] = {
    "a hole's position": lambda svg: _cell(svg, "h1", "u", ">", ">1"),
    "a hole's diameter": lambda svg: _cell(svg, "h1", "diameter", "dia ", "dia 1"),
    "a position tolerance": lambda svg: _cell(svg, "h1", "position", "dia 0.", "dia 1."),
    "a fit's deviation": lambda svg: _cell(svg, "h1", "fit", "/0 um", "/5 um"),
    "a through hole made blind": lambda svg: _cell(svg, "h1", "depth", "through", "blind 1 deep"),
    "the stamp taken off": lambda svg: svg.replace(">NOT FOR MANUFACTURE<", ">RELEASED<"),
    "a note's words": lambda svg: svg.replace("no material condition modifier", "at MMC"),
    "the datum's letter": lambda svg: svg.replace('data-datum-letter="A"', 'data-datum-letter="B"'),
    "a line added at the end": lambda svg: svg.replace("</svg>", "<g/></svg>"),
}


@pytest.mark.parametrize("edit", DOCTORED.values(), ids=DOCTORED)
def test_a_sheet_doctored_and_named_again_by_its_record_fails_the_file_line_alone(
    tmp_path: Path, edit: Callable[[str], str]
) -> None:
    made = Made("bracket")
    record = _resealed(made, tmp_path / "d", edit)
    findings = check_drawing(record, record.with_name("bracket.result.json"))
    verdicts = {finding.check: finding.verdict for finding in findings}
    assert verdicts == dict.fromkeys(verdicts, "passes") | {"file": "fails"}
    [said] = [finding.message for finding in findings if finding.check == "file"]
    assert "is not the sheet this version draws from the record and the projection" in said
    assert "differs first at line" in said
    # The digest is the edited file's own: only the redrawing finds it.
    assert "is not the file the record names" not in said


def test_the_file_line_says_the_svg_is_the_sheet_drawn_again(made: Made) -> None:
    findings = check_drawing(
        made.folder / f"{made.part}.drawing.json", made.folder / f"{made.part}.result.json"
    )
    [said] = [finding.message for finding in findings if finding.check == "file"]
    assert "the SVG is the sheet drawn again from the record and the projection" in said
