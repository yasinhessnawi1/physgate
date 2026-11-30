"""A drawing's record is read as the layout its ``schema`` names, and layout 2 is held strictly.

Layout 1 is read exactly as before. Layout 2 holds layout 1's fields and the datum, the holes,
the fit table and the PMI file: each is always written (a null says there is none), every number
in them is a value with its unit, and nothing a person's sign-off would change is a field.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import FIXTURE, PLATE_HASH, Copy
from layout_2_helpers import ADDED, FEATURES, TIE_RULE, as_layout_2

from physgate.build.drawings.record import (
    DATUM_RULE,
    SCHEMA,
    SCHEMA_V2,
    DrawingBase,
    DrawingRecord,
    DrawingRecordV2,
    RecordError,
    entry_of,
    load_drawing,
    render,
)

Edit = Callable[[dict[str, Any]], None]


def _refusal(tmp_path: Path, edit: Edit) -> str:
    held = as_layout_2(Copy(tmp_path / "drawing"), edit)
    with pytest.raises(RecordError) as refused:
        load_drawing(held.drawing)
    return str(refused.value)


def _loose_numbers(value: object, where: str = "") -> list[str]:
    """Every number in ``value`` that is not the ``value`` of a value with its unit."""
    if isinstance(value, dict):
        if set(value) >= {"value", "unit"} and isinstance(value["unit"], str):
            rest = {k: v for k, v in value.items() if k != "value"}
            inner = value["value"]
            numbers = inner if isinstance(inner, list) else [inner]
            bad = [where] if not all(isinstance(n, int | float) for n in numbers) else []
            return bad + _loose_numbers(rest, where)
        return [found for k, v in value.items() for found in _loose_numbers(v, f"{where}.{k}")]
    if isinstance(value, list):
        return [found for i, v in enumerate(value) for found in _loose_numbers(v, f"{where}.{i}")]
    if isinstance(value, bool):
        return []
    return [where] if isinstance(value, int | float) else []


def test_the_committed_record_is_still_read_as_layout_1_and_written_back_the_same_bytes() -> None:
    path = FIXTURE / "plate.drawing.json"
    record = load_drawing(path)
    assert type(record) is DrawingRecord
    assert record.schema_ == SCHEMA == 1
    assert render(record) == path.read_text(encoding="utf-8")


def test_a_record_that_states_schema_2_is_read_as_layout_2_with_layout_1_s_fields(
    tmp_path: Path,
) -> None:
    held = as_layout_2(Copy(tmp_path / "drawing"))
    record = load_drawing(held.drawing)
    first = load_drawing(FIXTURE / "plate.drawing.json")
    assert type(record) is DrawingRecordV2
    assert isinstance(record, DrawingBase)
    assert record.schema_ == SCHEMA_V2 == 2
    # The files are layout 1's and one more, held by a row of their own.
    shared = set(DrawingBase.model_fields) - {"schema_", "files"}
    assert {name: getattr(record, name) for name in shared} == {
        name: getattr(first, name) for name in shared
    }
    assert set(DrawingRecordV2.model_fields) - set(DrawingBase.model_fields) == {
        "datum",
        "holes",
        "fit_table",
        "pmi",
        "not_dimensioned",
    }
    assert record.not_dimensioned == ()
    assert record.datum is not None
    assert (record.datum.letter, record.datum.chosen_by) == ("A", DATUM_RULE)
    assert [hole.id for hole in record.holes] == ["h1", "h2", "h3", "h4"]
    assert record.holes[0].fit is not None
    assert record.holes[0].fit.upper.unit == "um"
    assert render(record) == held.drawing.read_text(encoding="utf-8")


def test_a_schema_neither_layout_has_is_refused_in_layout_1_s_words(tmp_path: Path) -> None:
    others: tuple[object, ...] = (3, 0, -2, "2", "1", 2.0, 1.0, True, False, None, [2], {})
    for stated in others:

        def state(record: dict[str, Any], stated: object = stated) -> None:
            record["schema"] = stated

        held = Copy(tmp_path / f"schema-{stated!r}".replace(".", "_"))
        held.record(state)
        with pytest.raises(RecordError) as refused:
            load_drawing(held.drawing)
        said = str(refused.value)
        assert said.startswith("the drawing's record is not one this version writes: schema:")
        assert "Input should be 1" in said, stated


def test_layout_1_s_fields_with_schema_2_and_nothing_added_is_refused_naming_what_is_missing(
    tmp_path: Path,
) -> None:
    held = Copy(tmp_path / "drawing")
    held.record(lambda record: record.update(schema=2))
    with pytest.raises(RecordError) as refused:
        load_drawing(held.drawing)
    assert "files.features: Field required" in str(refused.value)


def test_layout_2_s_fields_under_schema_1_are_refused(tmp_path: Path) -> None:
    said = _refusal(tmp_path, lambda record: record.update(schema=1))
    assert "Extra inputs are not permitted" in said


@pytest.mark.parametrize("name", ["datum", "holes", "fit_table", "pmi"])
def test_each_added_field_must_be_written(tmp_path: Path, name: str) -> None:
    said = _refusal(tmp_path, lambda record: record.pop(name))
    assert f"{name}: Field required" in said


@pytest.mark.parametrize("name", ["datum", "fit_table", "pmi"])
def test_a_drawing_with_no_datum_no_fit_table_or_no_pmi_file_says_so_with_a_null(
    tmp_path: Path, name: str
) -> None:
    held = as_layout_2(Copy(tmp_path / "drawing"), lambda record: record.update({name: None}))
    assert getattr(load_drawing(held.drawing), name) is None


def test_a_drawing_with_no_hole_lists_none_and_holes_may_not_be_null(tmp_path: Path) -> None:
    held = as_layout_2(Copy(tmp_path / "none"), lambda record: record.update(holes=[]))
    record = load_drawing(held.drawing)
    assert isinstance(record, DrawingRecordV2)
    assert record.holes == ()
    assert "holes" in _refusal(tmp_path, lambda record: record.update(holes=None))


@pytest.mark.parametrize("name", ["depth", "kind"])
def test_every_hole_states_its_depth_and_whether_it_is_through_or_blind(
    tmp_path: Path, name: str
) -> None:
    held = as_layout_2(Copy(tmp_path / "stated"))
    record = load_drawing(held.drawing)
    assert isinstance(record, DrawingRecordV2)
    assert [(hole.depth.value, hole.depth.unit, hole.kind) for hole in record.holes] == [
        (3.0, "mm", "through")
    ] * 4
    held = as_layout_2(Copy(tmp_path / "blind"), lambda r: r["holes"][0].update(kind="blind"))
    blind = load_drawing(held.drawing)
    assert isinstance(blind, DrawingRecordV2)
    assert blind.holes[0].kind == "blind"
    said = _refusal(tmp_path, lambda record: record["holes"][0].pop(name))
    assert f"holes.0.{name}: Field required" in said
    said = _refusal(tmp_path, lambda record: record["holes"][0].update({name: None}))
    assert f"holes.0.{name}" in said


def test_a_record_of_layout_2_names_the_features_file_beside_it_and_layout_1_names_none(
    tmp_path: Path,
) -> None:
    held = as_layout_2(Copy(tmp_path / "drawing"))
    record = load_drawing(held.drawing)
    assert isinstance(record, DrawingRecordV2)
    named = record.files.features
    beside = (held.root / named.file).read_bytes()
    assert named == entry_of(beside, "plate.features.json")
    assert beside == FEATURES.read_bytes()
    # The projection is layout 1's own; the sheet is layout 2's, drawn from this record.
    assert record.files.projection == load_drawing(FIXTURE / "plate.drawing.json").files.projection
    assert record.files.svg == entry_of(held.svg.read_bytes(), "plate.svg")
    assert record.files.svg != load_drawing(FIXTURE / "plate.drawing.json").files.svg
    said = _refusal(tmp_path, lambda r: r["files"].pop("features"))
    assert "files.features: Field required" in said
    first = Copy(tmp_path / "first")
    first.record(lambda r: r["files"].update(features=dict(r["files"]["svg"])))
    with pytest.raises(RecordError, match=r"files\.features: Extra inputs are not permitted"):
        load_drawing(first.drawing)


def test_the_sample_s_datum_and_holes_are_the_ones_in_the_plate_s_features_file() -> None:
    # The sample is written by hand: this holds it to what the kernel reported of the plate.
    told = json.loads(FEATURES.read_text(encoding="utf-8"))
    assert told["geometry_hash"] == PLATE_HASH
    largest = max(plane["area_mm2"] for plane in told["planes"])
    lowest = min(
        (plane for plane in told["planes"] if plane["area_mm2"] == largest),
        key=lambda plane: plane["centre_mm"][2],
    )
    datum = ADDED["datum"]
    assert datum["tie_break"] == TIE_RULE
    assert (datum["face"]["area"]["value"], datum["face"]["centre"]["value"]) == (
        lowest["area_mm2"],
        lowest["centre_mm"],
    )
    assert datum["face"]["normal"]["value"] == lowest["normal"]
    assert datum["corner"]["value"] == told["box_mm"][:3]
    corner = told["box_mm"]
    placed = sorted(
        (
            cylinder["start_mm"][0] - corner[0],
            cylinder["start_mm"][1] - corner[1],
            2 * cylinder["radius_mm"],
            cylinder["end_mm"][2] - cylinder["start_mm"][2],
            cylinder["start_open"] and cylinder["end_open"],
        )
        for cylinder in told["cylinders"]
    )
    assert [
        (
            hole["position"]["u"]["value"],
            hole["position"]["v"]["value"],
            hole["diameter"]["value"],
            hole["depth"]["value"],
            hole["kind"] == "through",
        )
        for hole in ADDED["holes"]
    ] == placed


@pytest.mark.parametrize("name", ["tag", "fit", "position_tolerance"])
def test_a_hole_s_tag_fit_and_position_tolerance_are_each_written_and_may_be_null(
    tmp_path: Path, name: str
) -> None:
    held = as_layout_2(
        Copy(tmp_path / "null"), lambda record: record["holes"][0].update({name: None})
    )
    record = load_drawing(held.drawing)
    assert isinstance(record, DrawingRecordV2)
    assert getattr(record.holes[0], name) is None
    said = _refusal(tmp_path, lambda record: record["holes"][0].pop(name))
    assert f"holes.0.{name}: Field required" in said


def test_every_number_in_a_record_of_layout_2_is_a_value_with_its_unit(tmp_path: Path) -> None:
    held = as_layout_2(Copy(tmp_path / "drawing"))
    record = json.loads(held.drawing.read_text(encoding="utf-8"))
    schema = record.pop("schema")
    assert schema == 2
    assert _loose_numbers(record) == []
    # The rule finds a bare number where one is put.
    record["holes"][0]["diameter"] = 3.2
    assert _loose_numbers(record) == [".holes.0.diameter"]


BARE: dict[str, Edit] = {
    "holes.0.diameter": lambda r: r["holes"][0].update(diameter=3.2),
    "holes.0.position.u": lambda r: r["holes"][0]["position"].update(u=6.0),
    "holes.0.depth": lambda r: r["holes"][0].update(depth=3.0),
    "files.features.size": lambda r: r["files"]["features"].update(size=1),
    "holes.0.axis": lambda r: r["holes"][0].update(axis=[0.0, 0.0, 1.0]),
    "holes.0.fit.upper": lambda r: r["holes"][0]["fit"].update(upper=75.0),
    "holes.0.fit.lower": lambda r: r["holes"][0]["fit"].update(lower=0.0),
    "holes.0.position_tolerance.tolerance": lambda r: r["holes"][0]["position_tolerance"].update(
        tolerance=0.2
    ),
    "datum.face.area": lambda r: r["datum"]["face"].update(area=6567.83),
    "datum.face.normal": lambda r: r["datum"]["face"].update(normal=[0.0, 0.0, -1.0]),
    "datum.face.centre": lambda r: r["datum"]["face"].update(centre=[0.0, 0.0, -1.5]),
    "datum.corner": lambda r: r["datum"].update(corner=[-55.0, -30.0, -1.5]),
    "datum.u": lambda r: r["datum"].update(u=[1.0, 0.0, 0.0]),
    "pmi.file.size": lambda r: r["pmi"]["file"].update(size=1),
}


@pytest.mark.parametrize("where", sorted(BARE))
def test_a_bare_number_anywhere_in_the_added_fields_is_refused_where_it_is(
    tmp_path: Path, where: str
) -> None:
    assert f"{where}:" in _refusal(tmp_path, BARE[where])


WRONG: dict[str, tuple[Edit, str]] = {
    "a unit that is not the field's": (
        lambda r: r["holes"][0]["diameter"].update(unit="m"),
        "holes.0.diameter.unit",
    ),
    "a deviation in millimetres": (
        lambda r: r["holes"][0]["fit"]["upper"].update(unit="mm"),
        "holes.0.fit.upper.unit",
    ),
    "a diameter of nothing": (
        lambda r: r["holes"][0]["diameter"].update(value=0.0),
        "holes.0.diameter.value",
    ),
    "a tolerance of nothing": (
        lambda r: r["holes"][0]["position_tolerance"]["tolerance"].update(value=0.0),
        "holes.0.position_tolerance.tolerance.value",
    ),
    "a tolerance that names no datum": (
        lambda r: r["holes"][0]["position_tolerance"].update(datums=[]),
        "holes.0.position_tolerance.datums",
    ),
    "a tolerance that names another datum": (
        lambda r: r["holes"][0]["position_tolerance"].update(datums=["B"]),
        "holes.0.position_tolerance.datums.0",
    ),
    "a zone that is not cylindrical": (
        lambda r: r["holes"][0]["position_tolerance"].update(zone="square"),
        "holes.0.position_tolerance.zone",
    ),
    "a grade written as a number": (
        lambda r: r["holes"][0]["fit"].update(grade=11),
        "holes.0.fit.grade",
    ),
    "a grade that is none": (
        lambda r: r["holes"][0]["fit"].update(grade="IT19"),
        "holes.0.fit.grade",
    ),
    "an upper deviation under the lower": (
        lambda r: r["holes"][0]["fit"]["upper"].update(value=-1.0),
        "the upper deviation is under the lower one",
    ),
    "a tag that is not a name": (
        lambda r: r["holes"][0].update(tag="Press Fit"),
        "holes.0.tag",
    ),
    "a second datum letter": (lambda r: r["datum"].update(letter="B"), "datum.letter"),
    "another way of choosing the datum": (
        lambda r: r["datum"].update(chosen_by="the person's pick"),
        "datum.chosen_by",
    ),
    "no word on the tie": (lambda r: r["datum"].update(tie_break=""), "datum.tie_break"),
    "a face of no area": (
        lambda r: r["datum"]["face"]["area"].update(value=0.0),
        "datum.face.area",
    ),
    "a number that is not finite": (
        lambda r: r["holes"][0]["position"]["u"].update(value=float("inf")),
        "holes.0.position.u.value: Input should be a finite number",
    ),
    "a fit table with no source": (lambda r: r["fit_table"].update(source=""), "fit_table.source"),
    "a fit table digest that is none": (
        lambda r: r["fit_table"].update(sha256="abc"),
        "fit_table.sha256",
    ),
    "a pmi file named out of the folder": (
        lambda r: r["pmi"]["file"].update(file="../plate.step"),
        "pmi.file.file",
    ),
    "an entity that is no keyword": (
        lambda r: r["pmi"]["entities"][0].update(entity="datum"),
        "pmi.entities.0.entity",
    ),
    "an entity about nothing the drawing names": (
        lambda r: r["pmi"]["entities"][0].update(about="the plate"),
        "pmi.entities.0.about",
    ),
    "a field nobody listed in a hole": (
        lambda r: r["holes"][0].update(countersink={"value": 3.0, "unit": "mm"}),
        "holes.0.countersink",
    ),
    "a depth of nothing": (
        lambda r: r["holes"][0]["depth"].update(value=0.0),
        "holes.0.depth.value",
    ),
    "a hole that is neither through nor blind": (
        lambda r: r["holes"][0].update(kind="stepped"),
        "holes.0.kind",
    ),
    "a features file named out of the folder": (
        lambda r: r["files"]["features"].update(file="../plate.features.json"),
        "files.features.file",
    ),
    "a features file digest that is none": (
        lambda r: r["files"]["features"].update(sha256="abc"),
        "files.features.sha256",
    ),
    "holes named out of order": (
        lambda r: r["holes"][1].update(id="h3"),
        "the holes are named h1, h3, h3, h4, not h1, h2, h3, h4",
    ),
    "a hole named twice": (
        lambda r: r["holes"][3].update(id="h1"),
        "the holes are named h1, h2, h3, h1",
    ),
}


@pytest.mark.parametrize("case", sorted(WRONG))
def test_what_the_added_fields_do_not_allow_is_refused_where_it_is(
    tmp_path: Path, case: str
) -> None:
    edit, said = WRONG[case]
    assert said in _refusal(tmp_path, edit)


@pytest.mark.parametrize("name", ["signed_off", "sign_off", "released", "approved_by"])
def test_a_sign_off_has_no_field_in_the_record(tmp_path: Path, name: str) -> None:
    # Signing would change the bytes the signature is of, so the record cannot hold it.
    for layout in (DrawingRecord, DrawingRecordV2):
        assert name not in layout.model_fields
    said = _refusal(tmp_path, lambda record: record.update({name: True}))
    assert f"{name}: Extra inputs are not permitted" in said


def test_a_pmi_file_with_no_entity_listed_is_a_file_of_geometry_alone(tmp_path: Path) -> None:
    held = as_layout_2(Copy(tmp_path / "drawing"), lambda r: r["pmi"].update(entities=[]))
    record = load_drawing(held.drawing)
    assert isinstance(record, DrawingRecordV2)
    assert record.pmi is not None
    assert record.pmi.entities == ()
