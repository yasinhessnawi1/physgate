"""The fits check passes a record whose fits are the table's, and fails each doctoring alone.

A row copies the committed plate drawing into a folder of its own, rewrites its record as layout
2 with a datum and five holes whose fits come from a lookup on the shipped table, writes the
role's ``plate.fits.json`` beside the part's record, and changes exactly what it tests. The
role names each hole by its nominal diameter and a point on its axis in the part's own
coordinates, never by the drawing's numbering. The ``fits`` line is read from the drawing
checker's own run (``check_drawing``), so the module is reached the way the checker reaches it.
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
    CENTRE_MATCH_MM,
    DIAMETER_MATCH_MM,
    TABLE_FILE,
    FitError,
    HoleMatchError,
    PartFits,
    load_part_fits,
    lookup,
    match_holes,
    recorded_fit,
    recorded_fit_table,
    shipped_table,
)
from physgate.build.drawings.record import Millimetres

#: The holes of the example part: diameter in mm and tag. Hole n's axis runs along z through
#: (5n, 4) mm in the part's coordinates; the drawing names it hn.
HOLES = (
    (3.4, "screw_clearance"),
    (6.6, "screw_clearance"),
    (6.0, "locating_transition"),
    (12.0, "press_fit"),
    (18.0, "sliding"),
)
DATUM = {
    "letter": "A",
    "chosen_by": "largest planar face",
    "tie_break": "the first listed",
    "face": {
        "normal": {"value": [0.0, 0.0, -1.0], "unit": "1"},
        "centre": {"value": [50.0, 20.0, 0.0], "unit": "mm"},
        "area": {"value": 4000.0, "unit": "mm**2"},
    },
    "corner": {"value": [0.0, 0.0, 0.0], "unit": "mm"},
    "u": {"value": [1.0, 0.0, 0.0], "unit": "1"},
    "v": {"value": [0.0, 1.0, 0.0], "unit": "1"},
}


def fit_of(size: float, tag: str) -> dict[str, Any]:
    fit = lookup(shipped_table().table, tag, Millimetres(value=size, unit="mm"))
    return recorded_fit(fit).model_dump(mode="json")


def hole(number: int, size: float, tag: str | None, at: float | None = None) -> dict[str, Any]:
    return {
        "id": f"h{number}",
        "diameter": {"value": size, "unit": "mm"},
        # The size the role declared, which the fit is looked up at; none for an undeclared hole.
        "nominal": None if tag is None else {"value": size, "unit": "mm"},
        "position": {
            "u": {"value": 5.0 * number if at is None else at, "unit": "mm"},
            "v": {"value": 4.0, "unit": "mm"},
        },
        "axis": {"value": [0.0, 0.0, 1.0], "unit": "1"},
        "depth": {"value": 3.0, "unit": "mm"},
        "kind": "through",
        "tag": tag,
        "fit": None if tag is None else fit_of(size, tag),
        "position_tolerance": None,
    }


def as_layout_2(record: dict[str, Any], holes: list[dict[str, Any]] | None = None) -> None:
    record["schema"] = 2
    # The fits line reads no features file: the entry is filled as a record's must be.
    record["files"]["features"] = {
        "file": "plate.features.json",
        "size": {"value": 1, "unit": "byte"},
        "sha256": "0" * 64,
    }
    record["datum"] = DATUM
    record["pmi"] = None
    if holes is None:
        holes = [hole(i, size, tag) for i, (size, tag) in enumerate(HOLES, start=1)]
    record["holes"] = holes
    record["fit_table"] = recorded_fit_table(shipped_table()).model_dump(mode="json")


def declared(size: float, tag: str, x: float, y: float = 4.0, z: float = 3.0) -> dict[str, Any]:
    # z = 3 mm: any point on the axis names the hole, not only where it meets the datum's face.
    return {
        "tag": tag,
        "diameter": {"value": size, "unit": "mm"},
        "centre": {"value": [x, y, z], "unit": "mm"},
    }


def declaration() -> dict[str, Any]:
    return {
        "schema": 1,
        "holes": [declared(size, tag, 5.0 * i) for i, (size, tag) in enumerate(HOLES, start=1)],
    }


class Drawing(Copy):
    """The plate's drawing as layout 2 with five fitted holes, and the role's declaration."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.record(as_layout_2)
        self.fits = check_fits.fits_file(self.part, "plate")
        self.declare(lambda _: None)

    def declare(self, edit: Callable[[dict[str, Any]], None]) -> None:
        held = declaration()
        edit(held)
        self.fits.write_text(json.dumps(held), encoding="utf-8")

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
    assert "agree with the 2010 text in all 100 cells" in message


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


def test_the_fit_is_looked_up_at_the_declared_nominal_not_the_measured_float(
    drawing: Drawing,
) -> None:
    # Measured 6.004 mm, declared 6.0 mm: the hole is in 3-6 mm, where the role put it.
    drawing.holes(lambda holes: holes[2]["diameter"].update(value=6.004))
    assert drawing.fits_line()[0] == "passes"
    drawing.holes(lambda holes: holes[2].update(fit=fit_of(6.004, "locating_transition")))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h3's fit has upper {'value': 15.0, 'unit': 'um'} where the table gives" in message
    assert "{'value': 12.0, 'unit': 'um'}" in message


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


#: The table's fits for holes declared at a range's upper edge, written out as ISO 286 gives
#: them, so that the row looks nothing up itself and the check alone does: 6 mm is in the range
#: above 3 up to and including 6 mm (H7 +12/0 um), 18 mm in the range above 10 up to and
#: including 18 mm (H7 +18/0 um), not in the ranges above them (+15/0 and +21/0 um).
ON_AN_UPPER_EDGE: dict[float, tuple[str, dict[str, Any]]] = {
    6.0: (
        "locating_transition",
        {
            "designation": "H7",
            "letter": "H",
            "grade": "IT7",
            "upper": {"value": 12.0, "unit": "um"},
            "lower": {"value": 0.0, "unit": "um"},
        },
    ),
    18.0: (
        "sliding",
        {
            "designation": "H7",
            "letter": "H",
            "grade": "IT7",
            "upper": {"value": 18.0, "unit": "um"},
            "lower": {"value": 0.0, "unit": "um"},
        },
    ),
}


def test_a_hole_declared_at_a_range_s_upper_edge_passes_with_that_range_s_fit(
    tmp_path: Path,
) -> None:
    held = Copy(tmp_path / "d")
    edges = list(ON_AN_UPPER_EDGE.items())
    holes = []
    for number, (size, (tag, fit)) in enumerate(edges, start=1):
        written = hole(number, size, None)
        written.update(tag=tag, fit=fit, nominal={"value": size, "unit": "mm"})
        holes.append(written)
    held.record(lambda record: as_layout_2(record, holes))
    check_fits.fits_file(held.part, "plate").write_text(
        json.dumps(
            {
                "schema": 1,
                "holes": [
                    declared(size, tag, 5.0 * number)
                    for number, (size, (tag, _)) in enumerate(edges, start=1)
                ],
            }
        ),
        encoding="utf-8",
    )
    [finding] = [f for f in held.check() if f.check == "fits"]
    assert finding.verdict == "passes", finding.message
    assert "h1 H7, h2 H7" in finding.message


def test_a_declaration_with_no_datum_to_place_it_by_is_refused_for_that_alone() -> None:
    # A drawing with no datum and no hole: the declaration is refused because nothing places
    # it, not because each declared hole then matches nothing.
    with pytest.raises(HoleMatchError) as refused:
        match_holes(PartFits.model_validate_json(json.dumps(declaration())), (), None)
    assert str(refused.value) == (
        "the drawing has no datum, so its holes have no place to match the declaration to"
    )


def test_an_unmatched_hole_passes_only_with_no_tag_and_no_fit(drawing: Drawing) -> None:
    drawing.holes(lambda holes: holes.append(hole(6, 8.0, None)))
    verdict, message = drawing.fits_line()
    assert verdict == "passes", message
    assert "h6 no fit declared" in message
    drawing.holes(lambda holes: holes[5].update(tag="sliding", fit=fit_of(8.0, "sliding")))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h6 carries the tag sliding and the fit H7, and no declaration names it" in message


def test_a_role_that_declares_no_hole_passes_holes_with_no_tag_and_no_fit(
    drawing: Drawing,
) -> None:
    drawing.declare(lambda d: d.update(holes=[]))

    def untag(holes: list[dict[str, Any]]) -> None:
        for held in holes:
            held.update(tag=None, fit=None, nominal=None)

    drawing.holes(untag)
    drawing.record(lambda r: r.update(fit_table=None))
    verdict, message = drawing.fits_line()
    assert verdict == "passes", message
    drawing.holes(lambda holes: holes[0].update(tag="sliding"))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h1 carries the tag sliding and the fit None, and no declaration" in message


def test_a_missing_declaration_fails_the_line_and_raises_nothing(drawing: Drawing) -> None:
    drawing.fits.unlink()
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "plate.fits.json" in message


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


# --- matching a declaration to the drawing's holes --------------------------------------------


def test_a_declared_hole_matches_within_the_stated_tolerances_and_not_beyond(
    drawing: Drawing,
) -> None:
    assert (DIAMETER_MATCH_MM, CENTRE_MATCH_MM) == (0.01, 0.05)

    def near(said: dict[str, Any]) -> None:
        # One edit: each call of declare starts from the declaration as first written.
        said["holes"][3]["diameter"].update(value=12.009)
        said["holes"][3]["centre"].update(value=[20.03, 4.03, -7.0])

    drawing.declare(near)
    # 12.009 mm is the declared nominal; the lookup takes it, in the same range as 12.0, and
    # the record holds it beside the measured 12.0.
    drawing.holes(lambda holes: holes[3]["nominal"].update(value=12.009))
    assert drawing.fits_line()[0] == "passes"


def test_the_declared_size_is_recorded_beside_the_measured_one_and_held_to_the_declaration(
    drawing: Drawing,
) -> None:
    # Measured 6.004 mm, declared 6.0 mm: the record keeps both, and the fit is the declared one's.
    drawing.holes(lambda holes: holes[2]["diameter"].update(value=6.004))
    assert drawing.fits_line()[0] == "passes"
    drawing.holes(lambda holes: holes[2]["nominal"].update(value=6.004))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert (
        "hole h3's declared nominal diameter is recorded as 6.004 mm, and the role declared 6 mm"
    ) in message
    drawing.holes(lambda holes: holes[2].update(nominal=None))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h3's declared nominal diameter is recorded as none" in message


def test_a_hole_no_declaration_names_carries_no_declared_size(drawing: Drawing) -> None:
    drawing.holes(lambda holes: holes.append(hole(6, 8.0, None)))
    drawing.holes(lambda holes: holes[5].update(nominal={"value": 8.0, "unit": "mm"}))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "hole h6 carries a declared nominal diameter of 8 mm, and no declaration" in message


@pytest.mark.parametrize(
    ("edit", "said"),
    [
        (
            lambda d: d["holes"][3]["diameter"].update(value=12.02),
            "the press_fit hole of 12.02 mm at (20, 4, 3) mm matches no hole of the drawing",
        ),
        (
            lambda d: d["holes"][3]["centre"].update(value=[20.0, 4.06, 3.0]),
            "the press_fit hole of 12 mm at (20, 4.06, 3) mm matches no hole of the drawing",
        ),
        (
            lambda d: d["holes"].append(declared(8.0, "sliding", 100.0)),
            "the sliding hole of 8 mm at (100, 4, 3) mm matches no hole of the drawing",
        ),
    ],
)
def test_a_declaration_that_matches_no_hole_fails_naming_it(
    drawing: Drawing, edit: Callable[[dict[str, Any]], None], said: str
) -> None:
    drawing.declare(edit)
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert said in message


def test_a_declaration_that_matches_two_holes_fails_naming_both(drawing: Drawing) -> None:
    # A second hole of 3.4 mm on the same axis line as h1 (one each side of a slot, say).
    drawing.holes(lambda holes: holes.append(hole(6, 3.4, None, at=5.0)))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert (
        "the screw_clearance hole of 3.4 mm at (5, 4, 3) mm matches more than one hole: h1, h6"
        in message
    )


def test_two_declarations_that_name_one_hole_fail(drawing: Drawing) -> None:
    drawing.declare(lambda d: d["holes"].append(declared(12.0, "sliding", 20.0, z=9.0)))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "both match h4" in message


def test_a_drawing_with_no_datum_cannot_place_its_holes_and_fails(drawing: Drawing) -> None:
    drawing.record(lambda r: r.update(datum=None))
    verdict, message = drawing.fits_line()
    assert verdict == "fails"
    assert "the drawing has no datum" in message


# --- the role's declaration -------------------------------------------------------------------


def test_the_role_s_declaration_is_read_with_each_hole_s_tag(drawing: Drawing) -> None:
    held = load_part_fits(drawing.fits)
    assert [(h.tag, h.diameter.value, h.centre.value) for h in held.holes] == [
        (tag, size, (5.0 * i, 4.0, 3.0)) for i, (size, tag) in enumerate(HOLES, start=1)
    ]


def test_the_smallest_declaration_is_read_as_written(tmp_path: Path) -> None:
    # The example a role's text gives: a hole by tag, diameter and a point on its axis.
    smallest = tmp_path / "plate.fits.json"
    smallest.write_text(
        '{"schema": 1, "holes": [\n'
        ' {"tag": "press_fit", "diameter": {"value": 8, "unit": "mm"},\n'
        '  "centre": {"value": [20, 15, 0], "unit": "mm"}}\n'
        "]}\n",
        encoding="utf-8",
    )
    held = load_part_fits(smallest).holes[0]
    assert (held.tag, held.diameter.value, held.centre.value) == ("press_fit", 8.0, (20, 15, 0))


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda d: d["holes"][0].update(tag="glued"), "holes.0.tag"),
        (lambda d: d["holes"][0].update(tag="Press_fit"), "holes.0.tag"),
        (lambda d: d["holes"][0].pop("tag"), "holes.0.tag"),
        (lambda d: d["holes"][0].update(fit="H7/p6"), "holes.0.fit"),
        (lambda d: d["holes"][0].update(hole="h1"), "holes.0.hole"),
        (lambda d: d["holes"][0].update(diameter=3.4), "holes.0.diameter"),
        (lambda d: d["holes"][0].update(diameter={"value": 3.4, "unit": "in"}), "unit"),
        (lambda d: d["holes"][0].update(diameter={"value": 0.0, "unit": "mm"}), "value"),
        (lambda d: d["holes"][0].update(centre=[5.0, 4.0, 0.0]), "holes.0.centre"),
        (lambda d: d["holes"][0].update(centre={"value": [5.0, 4.0], "unit": "mm"}), "centre"),
        (lambda d: d["holes"][0].pop("centre"), "holes.0.centre"),
        (lambda d: d.update(holes={}), "holes"),
        (lambda d: d.update(schema=2), "schema"),
        (lambda d: d.update(kind="part_fits"), "kind"),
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
