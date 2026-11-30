"""The fits check passes a record whose fits are the table's, and fails each doctoring alone.

A drawing's record names the fit table by sha256 and holds, per hole, the role's tag, the
diameter and the fit; the role's ``<part>.fits.json`` is the authority on each hole's tag. A row
writes the three files into a folder of its own, from a lookup on the shipped table, and changes
exactly what it tests. The role's declaration is held to a closed schema: an unknown tag is
refused, never defaulted.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from physgate.build.drawings.check_fits import check_fits, load_recorded_fits
from physgate.build.drawings.fits import (
    TABLE_FILE,
    FitError,
    load_part_fits,
    lookup,
    shipped_table,
)
from physgate.build.drawings.record import Millimetres, RecordError

#: The holes of the example part: name, diameter in mm, tag.
HOLES = (
    ("bolt-a", 3.4, "screw_clearance"),
    ("bolt-b", 6.6, "screw_clearance"),
    ("pin", 6.0, "locating_transition"),
    ("bush", 12.0, "press_fit"),
    ("guide", 18.0, "sliding"),
)


def declaration() -> dict[str, Any]:
    return {
        "kind": "part_fits",
        "schema": 1,
        "part": "plate",
        "holes": [
            {"hole": name, "diameter": {"value": size, "unit": "mm"}, "tag": tag}
            for name, size, tag in HOLES
        ],
    }


def record() -> dict[str, Any]:
    loaded = shipped_table()
    holes = []
    for name, size, tag in HOLES:
        diameter = Millimetres(value=size, unit="mm")
        holes.append(
            {
                "id": name,
                "diameter": diameter.model_dump(mode="json"),
                "tag": tag,
                "fit": lookup(loaded.table, tag, diameter).model_dump(mode="json"),
                "position": {"value": [1.0, 2.0], "unit": "mm"},
            }
        )
    return {
        "schema": 2,
        "kind": "drawing",
        "part": "plate",
        "fit_table": {"source": TABLE_FILE.name, "sha256": loaded.sha256},
        "holes": holes,
    }


class Folder:
    """The drawing's record, the role's fits and a copy of the table, in a row's own folder."""

    def __init__(self, root: Path) -> None:
        self.drawing = root / "holed.drawing.json"
        self.fits = root / "holed.fits.json"
        self.table = root / "iso286.json"
        self.table.write_bytes(TABLE_FILE.read_bytes())
        self.write(record(), declaration())

    def write(self, drawn: dict[str, Any], declared: dict[str, Any]) -> None:
        self.drawing.write_text(json.dumps(drawn), encoding="utf-8")
        self.fits.write_text(json.dumps(declared), encoding="utf-8")

    def verdicts(self) -> dict[str, tuple[str, str]]:
        found = check_fits(self.drawing, self.fits, self.table)
        return {f.check: (f.verdict, f.message) for f in found}


@pytest.fixture
def folder(tmp_path: Path) -> Folder:
    return Folder(tmp_path)


def test_a_record_whose_fits_are_the_table_s_passes_both_checks(folder: Folder) -> None:
    verdicts = folder.verdicts()
    assert verdicts["fit table"][0] == "passes"
    assert verdicts["fits"][0] == "passes"
    assert "pin H7/k6" in verdicts["fits"][1]
    assert "bolt-a H13" in verdicts["fits"][1]


def test_a_table_changed_after_the_drawing_fails_the_sha_check_alone(folder: Folder) -> None:
    data = json.loads(folder.table.read_bytes())
    data["tags"]["sliding"]["reason"] += "."
    folder.table.write_text(json.dumps(data), encoding="utf-8")
    verdicts = folder.verdicts()
    assert verdicts["fit table"][0] == "fails"
    assert "not the one the drawing was made with" in verdicts["fit table"][1]
    assert verdicts["fits"][0] == "passes"


def test_a_table_doctored_in_one_cell_fails_both_checks_by_sha_and_by_its_cells(
    folder: Folder,
) -> None:
    data = json.loads(folder.table.read_bytes())
    data["classes"]["p6"]["lower"]["10-18"]["value"] = 17
    folder.table.write_text(json.dumps(data), encoding="utf-8")
    verdicts = folder.verdicts()
    assert verdicts["fit table"][0] == "fails"
    assert verdicts["fits"][0] == "fails"
    assert "class p6 in 10-18 mm" in verdicts["fits"][1]


def test_one_byte_more_in_the_table_fails_the_sha_check(folder: Folder) -> None:
    folder.table.write_bytes(folder.table.read_bytes() + b" ")
    assert folder.verdicts()["fit table"][0] == "fails"


@pytest.mark.parametrize(
    ("field", "value", "said"),
    [
        ("upper", 16, "upper"),
        ("lower", 1, "lower"),
    ],
)
def test_a_hole_s_recorded_deviation_that_is_not_the_table_s_fails_naming_the_hole(
    folder: Folder, field: str, value: int, said: str
) -> None:
    drawn = record()
    drawn["holes"][3]["fit"]["hole"][field]["value"] = value
    folder.write(drawn, declaration())
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "hole bush's fit has hole" in message
    assert said in message


def test_a_recorded_mate_or_kind_of_fit_that_is_not_the_table_s_fails(folder: Folder) -> None:
    drawn = record()
    drawn["holes"][2]["fit"]["character"] = "interference"
    drawn["holes"][4]["fit"]["mate"]["lower"]["value"] = -16
    folder.write(drawn, declaration())
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "hole pin's fit has character" in message
    assert "hole guide's fit has mate" in message


def test_a_recorded_tag_that_is_not_the_role_s_fails_though_its_fit_matches_the_tag(
    folder: Folder,
) -> None:
    drawn = record()
    loaded = shipped_table()
    drawn["holes"][3]["tag"] = "sliding"
    drawn["holes"][3]["fit"] = lookup(
        loaded.table, "sliding", Millimetres(value=12.0, unit="mm")
    ).model_dump(mode="json")
    folder.write(drawn, declaration())
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "hole bush is recorded as sliding, and the role declared press_fit" in message


def test_a_fit_taken_from_the_range_below_a_size_fails(folder: Folder) -> None:
    # 6.0 mm is in 3-6; the same hole recorded at 6.5 mm with the 3-6 fit is wrong.
    drawn, declared = record(), declaration()
    drawn["holes"][2]["diameter"]["value"] = 6.5
    drawn["holes"][2]["fit"]["nominal"]["value"] = 6.5
    declared["holes"][2]["diameter"]["value"] = 6.5
    folder.write(drawn, declared)
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "range" in message
    assert "6-10" in message


def test_a_recorded_diameter_that_is_not_the_role_s_fails(folder: Folder) -> None:
    declared = declaration()
    declared["holes"][3]["diameter"]["value"] = 12.5
    folder.write(record(), declared)
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "hole bush is recorded at 12.0 mm, and the role declared 12.5 mm" in message


def test_a_hole_the_role_did_not_declare_and_one_the_record_lacks_both_fail(
    folder: Folder,
) -> None:
    declared = declaration()
    declared["holes"][0]["hole"] = "bolt-c"
    folder.write(record(), declared)
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "the role declared hole bolt-c, and the record has no such hole" in message
    assert "the record has hole bolt-a, which the role declared no tag for" in message


def test_a_hole_recorded_twice_fails(folder: Folder) -> None:
    drawn = record()
    drawn["holes"].append(drawn["holes"][0])
    folder.write(drawn, declaration())
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "the record holds hole bolt-a more than once" in message


def test_a_size_outside_the_table_fails_naming_it_and_is_not_defaulted(folder: Folder) -> None:
    drawn, declared = record(), declaration()
    drawn["holes"][0]["diameter"]["value"] = 3.0
    drawn["holes"][0]["fit"]["nominal"]["value"] = 3.0
    declared["holes"][0]["diameter"]["value"] = 3.0
    folder.write(drawn, declared)
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "hole bolt-a: a hole of 3 mm is outside the fit table" in message


def test_the_record_of_another_part_fails(folder: Folder) -> None:
    declared = declaration()
    declared["part"] = "bracket"
    folder.write(record(), declared)
    verdict, message = folder.verdicts()["fits"]
    assert verdict == "fails"
    assert "the record is of part plate, and the fits of bracket" in message


def test_a_record_with_an_unknown_tag_in_its_fit_is_refused_as_holding_no_fits(
    folder: Folder,
) -> None:
    drawn = record()
    drawn["holes"][0]["fit"]["tag"] = "glued"
    folder.write(drawn, declaration())
    with pytest.raises(RecordError, match="holds no fits"):
        folder.verdicts()


def test_a_record_with_no_fit_table_is_refused(folder: Folder) -> None:
    drawn = record()
    del drawn["fit_table"]
    folder.write(drawn, declaration())
    with pytest.raises(RecordError, match="fit_table"):
        load_recorded_fits(folder.drawing)


# --- the role's declaration -------------------------------------------------------------------


def test_the_role_s_declaration_is_read_with_each_hole_s_tag(folder: Folder) -> None:
    declared = load_part_fits(folder.fits)
    assert [(h.hole, h.diameter.value, h.tag) for h in declared.holes] == list(HOLES)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda d: d["holes"][0].update(tag="glued"), "holes.0.tag"),
        (lambda d: d["holes"][0].update(tag="Press_fit"), "holes.0.tag"),
        (lambda d: d["holes"][0].pop("tag"), "holes.0.tag"),
        (lambda d: d["holes"][0].update(fit="H7/p6"), "holes.0.fit"),
        (lambda d: d["holes"][0].update(diameter=3.4), "holes.0.diameter"),
        (lambda d: d["holes"][0].update(diameter={"value": 3.4, "unit": "in"}), "unit"),
        (lambda d: d["holes"][0].update(hole="Bolt A"), "holes.0.hole"),
        (lambda d: d["holes"].append(d["holes"][0]), "declared more than once"),
        (lambda d: d.update(holes=[]), "holes"),
        (lambda d: d.update(kind="fits"), "kind"),
        (lambda d: d.update(note="x"), "note"),
    ],
)
def test_the_role_s_declaration_is_held_to_a_closed_schema(
    folder: Folder,
    change: Any,  # noqa: ANN401
    said: str,
) -> None:
    declared = declaration()
    change(declared)
    folder.write(record(), declared)
    with pytest.raises(FitError, match="not a declaration") as raised:
        load_part_fits(folder.fits)
    assert said in str(raised.value)


def test_an_unknown_tag_is_refused_by_the_check_and_never_defaulted(folder: Folder) -> None:
    declared = declaration()
    declared["holes"][1]["tag"] = "glued"
    folder.write(record(), declared)
    with pytest.raises(FitError, match=r"holes\.1\.tag"):
        folder.verdicts()


def test_a_declaration_that_is_not_json_or_not_a_file_is_refused(folder: Folder) -> None:
    folder.fits.write_text("{", encoding="utf-8")
    with pytest.raises(FitError, match="not JSON"):
        load_part_fits(folder.fits)
    with pytest.raises(FitError, match="not a file"):
        load_part_fits(folder.fits.parent / "missing.fits.json")
