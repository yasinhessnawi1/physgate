"""The fits check passes a record whose fits are the table's, and fails each doctoring alone.

A row copies the committed plate drawing into a folder of its own, rewrites its record as layout
2 with five holes whose fits come from a lookup on the shipped table, writes the role's
``plate.fits.json`` beside the part's record, and changes exactly what it tests. The ``fits``
line is read from the drawing checker's own run (``check_drawing``), so the module is reached
the way the checker reaches it. The role's declaration is held to a closed schema: an unknown
tag is refused, never defaulted.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import Copy

import physgate.build.drawings.check_fits as check_fits
from physgate.build.drawings.fits import (
    TABLE_FILE,
    FitError,
    load_part_fits,
    lookup,
    recorded_fit,
    recorded_fit_table,
    shipped_table,
)
from physgate.build.drawings.record import Millimetres

#: The holes of the example part: diameter in mm and tag; named h1, h2, ... in this order.
HOLES = (
    (3.4, "screw_clearance"),
    (6.6, "screw_clearance"),
    (6.0, "locating_transition"),
    (12.0, "press_fit"),
    (18.0, "sliding"),
)


def fit_of(size: float, tag: str) -> dict[str, Any]:
    fit = lookup(shipped_table().table, tag, Millimetres(value=size, unit="mm"))
    return recorded_fit(fit).model_dump(mode="json")


def hole(number: int, size: float, tag: str | None) -> dict[str, Any]:
    return {
        "id": f"h{number}",
        "diameter": {"value": size, "unit": "mm"},
        "position": {"u": {"value": 5.0 * number, "unit": "mm"}, "v": {"value": 4.0, "unit": "mm"}},
        "axis": {"value": [0.0, 0.0, 1.0], "unit": "1"},
        "tag": tag,
        "fit": None if tag is None else fit_of(size, tag),
        "position_tolerance": None,
    }


def as_layout_2(record: dict[str, Any]) -> None:
    record["schema"] = 2
    record["datum"] = None
    record["pmi"] = None
    record["holes"] = [hole(i, size, tag) for i, (size, tag) in enumerate(HOLES, start=1)]
    record["fit_table"] = recorded_fit_table(shipped_table()).model_dump(mode="json")


def declaration() -> dict[str, Any]:
    return {
        "kind": "part_fits",
        "schema": 1,
        "part": "plate",
        "holes": [
            {"hole": f"h{i}", "diameter": {"value": size, "unit": "mm"}, "tag": tag}
            for i, (size, tag) in enumerate(HOLES, start=1)
        ],
    }


class Drawing(Copy):
    """The plate's drawing as layout 2 with five fitted holes, and the role's declaration."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.record(as_layout_2)
        self.fits = check_fits.fits_file(self.part, "plate")
        self.declare(lambda _: None)

    def declare(self, edit: Callable[[dict[str, Any]], None]) -> None:
        declared = declaration()
        edit(declared)
        self.fits.write_text(json.dumps(declared), encoding="utf-8")

    def holes(self, edit: Callable[[list[dict[str, Any]]], None]) -> None:
        self.record(lambda record: edit(record["holes"]))

    def fits_line(self) -> tuple[str, str]:
        found = [f for f in self.check() if f.check == "fits"]
        assert len(found) == 1
        return found[0].verdict, found[0].message


@pytest.fixture
def drawing(tmp_path: Path) -> Drawing:
    return Drawing(tmp_path / "d")


def test_a_record_whose_fits_are_the_table_s_passes_the_fits_line(drawing: Drawing) -> None:
    verdict, message = drawing.fits_line()
    assert verdict == "passes", message
    assert "h1 H13" in message
    assert "h3 H7" in message


def test_the_module_owns_the_one_line_the_checker_lists_for_it() -> None:
    assert check_fits.CHECKS == ("fits",)


def test_the_role_s_declaration_is_beside_the_part_s_record(tmp_path: Path) -> None:
    assert check_fits.fits_file(tmp_path / "plate.result.json", "plate") == (
        tmp_path / "plate.fits.json"
    )


# --- the table --------------------------------------------------------------------------------


def test_a_table_changed_after_the_drawing_fails_by_its_sha256(
    drawing: Drawing, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    changed = tmp_path / "iso286.json"
    data = json.loads(TABLE_FILE.read_bytes())
    data["tags"]["sliding"]["reason"] += "."
    changed.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(check_fits, "TABLE_FILE", changed)
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "not the one the drawing was made with" in message


def test_a_table_doctored_in_one_cell_fails_by_its_sha256_and_by_its_cells(
    drawing: Drawing, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    changed = tmp_path / "iso286.json"
    data = json.loads(TABLE_FILE.read_bytes())
    data["classes"]["p6"]["lower"]["10-18"]["value"] = 17
    changed.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(check_fits, "TABLE_FILE", changed)
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "class p6 in 10-18 mm" in message
    assert "not the one the drawing was made with" in message


def test_a_record_naming_another_sha256_fails(drawing: Drawing) -> None:
    drawing.record(lambda r: r["fit_table"].update(sha256="0" * 64))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "were taken from " + "0" * 64 in message


def test_a_record_citing_the_table_without_its_limit_fails(drawing: Drawing) -> None:
    drawing.record(lambda r: r["fit_table"].update(source="ISO 286"))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "the record cites the fit table as 'ISO 286'" in message


def test_a_record_naming_another_table_file_fails(drawing: Drawing) -> None:
    drawing.record(lambda r: r["fit_table"].update(file="fits.json"))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "names the fit table fits.json, not iso286.json" in message


def test_fits_with_no_fit_table_named_fail(drawing: Drawing) -> None:
    drawing.record(lambda r: r.update(fit_table=None))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "the holes h1, h2, h3, h4, h5 carry a fit, and the record names no fit table" in message


# --- the holes --------------------------------------------------------------------------------


@pytest.mark.parametrize(("field", "value"), [("upper", 16.0), ("lower", 1.0)])
def test_a_recorded_deviation_that_is_not_the_table_s_fails_naming_the_hole(
    drawing: Drawing, field: str, value: float
) -> None:
    drawing.holes(lambda holes: holes[3]["fit"][field].update(value=value))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert f"hole h4's fit has {field}" in message


def test_a_recorded_class_grade_or_letter_that_is_not_the_table_s_fails(drawing: Drawing) -> None:
    def doctor(holes: list[dict[str, Any]]) -> None:
        holes[0]["fit"]["designation"] = "H12"
        holes[1]["fit"]["grade"] = "IT12"
        holes[2]["fit"]["letter"] = "J"

    drawing.holes(doctor)
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h1's fit has designation H12 where the table gives H13" in message
    assert "hole h2's fit has grade IT12" in message
    assert "hole h3's fit has letter J" in message


def test_a_recorded_tag_that_is_not_the_role_s_fails_though_its_fit_matches_it(
    drawing: Drawing,
) -> None:
    def doctor(holes: list[dict[str, Any]]) -> None:
        holes[3]["tag"] = "sliding"
        holes[3]["fit"] = fit_of(12.0, "sliding")

    drawing.holes(doctor)
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h4 is recorded as sliding, and the role declared press_fit" in message


def test_a_fit_from_the_range_below_a_size_fails(drawing: Drawing) -> None:
    # 6.0 mm is in 3-6 mm; at 6.5 mm the hole is in 6-10 mm, whose H7 is +15 um, not +12.
    drawing.holes(lambda holes: holes[2]["diameter"].update(value=6.5))
    drawing.declare(lambda d: d["holes"][2]["diameter"].update(value=6.5))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h3's fit has upper" in message
    assert "15" in message


def test_a_recorded_diameter_that_is_not_the_role_s_fails(drawing: Drawing) -> None:
    drawing.declare(lambda d: d["holes"][3]["diameter"].update(value=12.5))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h4 is recorded at 12.0 mm, and the role declared 12.5 mm" in message


def test_a_declared_hole_the_record_lacks_fails(drawing: Drawing) -> None:
    drawing.declare(
        lambda d: d["holes"].append(
            {"hole": "h6", "diameter": {"value": 8.0, "unit": "mm"}, "tag": "sliding"}
        )
    )
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "the role declared hole h6, and the record has no such hole" in message


def test_an_undeclared_hole_passes_only_with_no_tag_and_no_fit(drawing: Drawing) -> None:
    drawing.holes(lambda holes: holes.append(hole(6, 8.0, None)))
    verdict, message = drawing.fits_line()
    assert verdict == "passes", message
    assert "h6 no fit declared" in message
    assert "not checked against ISO 286:2010" in message
    drawing.holes(lambda holes: holes[5].update(tag="sliding", fit=fit_of(8.0, "sliding")))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert (
        "hole h6 carries the tag sliding and the fit H7, and the role declared nothing" in message
    )


def test_a_declared_hole_with_no_fit_recorded_fails(drawing: Drawing) -> None:
    drawing.holes(lambda holes: holes[4].update(fit=None))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h5 carries no fit, and the table gives H7" in message


def test_a_size_outside_the_table_fails_naming_it_and_is_not_defaulted(drawing: Drawing) -> None:
    drawing.holes(lambda holes: holes[0]["diameter"].update(value=3.0))
    drawing.declare(lambda d: d["holes"][0]["diameter"].update(value=3.0))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h1: a hole of 3 mm is outside the fit table" in message


def test_the_declaration_of_another_part_fails(drawing: Drawing) -> None:
    drawing.declare(lambda d: d.update(part="bracket"))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "the drawing is of part plate, and the fits of bracket" in message


def test_a_missing_declaration_fails_the_line_and_raises_nothing(drawing: Drawing) -> None:
    drawing.fits.unlink()
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "plate.fits.json" in message


def test_a_role_that_declares_no_hole_passes_holes_with_no_tag_and_no_fit(
    drawing: Drawing,
) -> None:
    drawing.declare(lambda d: d.update(holes=[]))

    def untag(holes: list[dict[str, Any]]) -> None:
        for held in holes:
            held.update(tag=None, fit=None)

    drawing.holes(untag)
    drawing.record(lambda r: r.update(fit_table=None))
    verdict, message = drawing.fits_line()
    assert verdict == "passes", message
    drawing.holes(lambda holes: holes[0].update(tag="sliding"))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert (
        "hole h1 carries the tag sliding and the fit None, and the role declared nothing" in message
    )


def test_a_drawing_with_no_holes_and_no_table_passes_without_a_declaration(
    drawing: Drawing,
) -> None:
    drawing.fits.unlink()
    drawing.record(lambda r: r.update(holes=[], fit_table=None))
    assert drawing.fits_line() == ("passes", "the drawing has no holes, so no fits")


def test_an_unknown_tag_in_the_declaration_fails_the_line_and_is_never_defaulted(
    drawing: Drawing,
) -> None:
    drawing.declare(lambda d: d["holes"][1].update(tag="glued"))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "holes.1.tag" in message


# --- the role's declaration -------------------------------------------------------------------


def test_the_role_s_declaration_is_read_with_each_hole_s_tag(drawing: Drawing) -> None:
    declared = load_part_fits(drawing.fits)
    assert [(h.hole, h.diameter.value, h.tag) for h in declared.holes] == [
        (f"h{i}", size, tag) for i, (size, tag) in enumerate(HOLES, start=1)
    ]


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda d: d["holes"][0].update(tag="glued"), "holes.0.tag"),
        (lambda d: d["holes"][0].update(tag="Press_fit"), "holes.0.tag"),
        (lambda d: d["holes"][0].pop("tag"), "holes.0.tag"),
        (lambda d: d["holes"][0].update(fit="H7/p6"), "holes.0.fit"),
        (lambda d: d["holes"][0].update(diameter=3.4), "holes.0.diameter"),
        (lambda d: d["holes"][0].update(diameter={"value": 3.4, "unit": "in"}), "unit"),
        (lambda d: d["holes"][0].update(diameter={"value": 0.0, "unit": "mm"}), "value"),
        (lambda d: d["holes"][0].update(hole="bolt-a"), "holes.0.hole"),
        (lambda d: d["holes"].append(d["holes"][0]), "declared more than once"),
        (lambda d: d.update(holes={}), "holes"),
        (lambda d: d.update(kind="fits"), "kind"),
        (lambda d: d.update(note="x"), "note"),
    ],
)
def test_the_role_s_declaration_is_held_to_a_closed_schema(
    drawing: Drawing,
    change: Any,  # noqa: ANN401
    said: str,
) -> None:
    drawing.declare(change)
    with pytest.raises(FitError, match="not a declaration") as raised:
        load_part_fits(drawing.fits)
    assert said in str(raised.value)


def test_a_declaration_that_is_not_json_or_not_a_file_is_refused(drawing: Drawing) -> None:
    drawing.fits.write_text("{", encoding="utf-8")
    with pytest.raises(FitError, match="not JSON"):
        load_part_fits(drawing.fits)
    with pytest.raises(FitError, match="not a file"):
        load_part_fits(drawing.fits.parent / "missing.fits.json")
