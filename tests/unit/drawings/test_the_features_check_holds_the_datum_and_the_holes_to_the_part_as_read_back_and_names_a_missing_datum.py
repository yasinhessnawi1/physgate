"""The features check holds a record's datum and holes to the part as the kernel read it back.

The checker's ``datum`` and ``holes`` lines read the features file beside the record (what the
kernel's script printed for the part's STEP file) and run no kernel. The rows here doctor a
drawing in one way at a time and read which line fails and what it says: a record with no datum
fails naming the omission; a datum that is another face, another corner or other directions
fails ``datum``; a hole missing, added, moved, resized, mirrored or swapped fails ``holes``; and
a features file that is not of this drawing fails both.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import os
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import Copy
from feature_helpers import (
    PARTS,
    TOLERANCE,
    declaration,
    declare,
    lines,
    offset_plate,
    plate_drawing,
    told,
)
from layout_2_helpers import ADDED, StandIns, as_layout_2

from physgate.build.drawings.check import CHECKS_V2, EXIT_FAILS, EXIT_PASSES, exit_status
from physgate.build.drawings.check_features import (
    CHECKS,
    CORNER_RULE,
    LENGTH_AGREES_MM,
    ORDER_RULE,
    TIE_RULE,
    features_file,
)
from physgate.build.drawings.record import entry_of

Edit = Any


def _others(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for the two check modules that are another's, so every line is answered."""
    stand_ins = StandIns(monkeypatch)
    stand_ins.put("check_fits")
    stand_ins.put("check_pmi")


def _verdicts(context: Any) -> dict[str, str]:
    return {name: verdict for name, (verdict, _said) in lines(context).items()}


def _renumber(record: dict[str, Any]) -> None:
    for number, hole in enumerate(record["holes"], start=1):
        hole["id"] = f"h{number}"


# --- a real drawing passes, and a missing datum is named --------------------------------------


def test_the_plate_s_drawing_passes_both_lines_and_with_the_other_modules_every_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _others(monkeypatch)
    findings = plate_drawing(tmp_path / "d").check()
    assert tuple(f.check for f in findings) == CHECKS_V2
    assert {f.check: f.verdict for f in findings} == dict.fromkeys(CHECKS_V2, "passes")
    assert exit_status(findings) == EXIT_PASSES
    said = {f.check: f.message for f in findings}
    assert "datum A is the part's largest planar face (6567.83 mm**2" in said["datum"]
    assert "the part's 4 holes and no other" in said["holes"]
    assert "h1 through 3.2 mm" in said["holes"]
    assert CHECKS == ("datum", "holes")


def test_the_offset_plate_s_drawing_passes_both_lines(tmp_path: Path) -> None:
    said = lines(offset_plate(tmp_path))
    assert {name: verdict for name, (verdict, _) in said.items()} == {
        "datum": "passes",
        "holes": "passes",
    }
    assert "h2 blind 5 mm" in said["holes"][1] and "h4 through 6.5 mm" in said["holes"][1]


def test_a_record_with_no_datum_fails_naming_the_omission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _others(monkeypatch)

    def no_datum(record: dict[str, Any]) -> None:
        record["datum"] = None

    held = plate_drawing(tmp_path / "d", no_datum)
    findings = held.check()
    verdicts = {f.check: f.verdict for f in findings}
    assert verdicts["datum"] == "fails"
    said = held.message("datum")
    assert said.startswith("the drawing has no datum: its record's datum is null")
    assert "datum A, the largest planar face" in said
    assert exit_status(findings) == EXIT_FAILS
    # Its holes' tolerances then refer to a datum the drawing does not have.
    assert verdicts["holes"] == "fails"
    assert "h1's position tolerance refers to datum A, and the record has no datum" in (
        held.message("holes")
    )
    # No sheet can be drawn from a record with no datum, so the SVG is held to none: the file
    # line says so. Nothing else of the drawing is touched by it.
    assert verdicts["file"] == "fails"
    assert "no sheet can be drawn again from the record" in held.message("file")
    assert "the record has no datum" in held.message("file")
    assert {k: v for k, v in verdicts.items() if k not in (*CHECKS, "file")} == dict.fromkeys(
        (c for c in CHECKS_V2 if c not in (*CHECKS, "file")), "passes"
    )


def test_a_missing_datum_is_named_even_with_no_features_file_to_compare_with(
    tmp_path: Path,
) -> None:
    def no_datum(record: dict[str, Any]) -> None:
        record["datum"] = None

    context = offset_plate(tmp_path, no_datum)
    (tmp_path / features_file("offset_plate")).unlink()
    assert lines(context)["datum"][1].startswith("the drawing has no datum")


# --- the datum line ---------------------------------------------------------------------------


def _upper_face(record: dict[str, Any]) -> None:
    record["datum"]["face"]["normal"]["value"] = [0.0, 0.0, 1.0]
    record["datum"]["face"]["centre"]["value"] = [0.0, 0.0, 1.5]


def _smaller_face(record: dict[str, Any]) -> None:
    record["datum"]["face"] = {
        "normal": {"value": [0.0, -1.0, 0.0], "unit": "1"},
        "centre": {"value": [0.0, -30.0, 0.0], "unit": "mm"},
        "area": {"value": 330.0, "unit": "mm**2"},
    }


def _sample_words(record: dict[str, Any]) -> None:
    record["datum"]["tie_break"] = "of two equal faces, the lower one along z"


def _far_corner(record: dict[str, Any]) -> None:
    record["datum"]["corner"]["value"] = [55.0, -30.0, -1.5]


def _corner_on_the_other_face(record: dict[str, Any]) -> None:
    record["datum"]["corner"]["value"] = [-55.0, -30.0, 1.5]


def _directions_swapped(record: dict[str, Any]) -> None:
    datum = record["datum"]
    datum["u"], datum["v"] = datum["v"], datum["u"]


def _u_reversed(record: dict[str, Any]) -> None:
    record["datum"]["u"]["value"] = [-1.0, 0.0, 0.0]


def _area_off(record: dict[str, Any]) -> None:
    record["datum"]["face"]["area"]["value"] += 0.05


#: A datum whose corner or directions are wrong also moves where the record says its holes are,
#: so the role's declaration, which places each hole in the part's own axes, matches none.
BOTH = ["datum", "holes"]


@pytest.mark.parametrize(
    ("edit", "says", "failing"),
    [
        (
            _upper_face,
            "the part's largest planar face is 6567.83 mm**2 with normal (0.0, 0.0, -1.0)",
            ["datum"],
        ),
        (_smaller_face, "the record's datum is a face of 330 mm**2", ["datum"]),
        (_area_off, "the record's datum is a face of 6567.88 mm**2", ["datum"]),
        (
            _sample_words,
            f"the record states another tie rule; this version's is: {TIE_RULE}",
            ["datum"],
        ),
        (_far_corner, f"and the corner is (-55.0, -30.0, -1.5) mm ({CORNER_RULE})", BOTH),
        (
            _corner_on_the_other_face,
            "the record measures hole positions from (-55.0, -30.0, 1.5)",
            ["datum"],
        ),
        (_directions_swapped, "the record's u is (0.0, 1.0, 0.0), and it is (1.0, 0.0, 0.0)", BOTH),
        (_u_reversed, "the record's u is (-1.0, 0.0, 0.0), and it is (1.0, 0.0, 0.0)", BOTH),
    ],
)
def test_a_datum_that_is_not_the_rule_s_fails_the_datum_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, edit: Edit, says: str, failing: list[str]
) -> None:
    _others(monkeypatch)
    held = plate_drawing(tmp_path / "d", edit)
    verdicts = held.verdicts()
    assert [name for name, verdict in verdicts.items() if verdict != "passes"] == failing
    assert says in held.message("datum")
    if failing == BOTH:
        assert "matches no hole of the drawing" in held.message("holes")


def test_the_layout_s_sample_drawing_passes_both_lines_beside_the_plate_s_declaration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The sample is the real plate's face, corner and holes, in the rule's own words.
    _others(monkeypatch)
    as_written = as_layout_2(Copy(tmp_path / "e"))
    declare(as_written.root, "plate", declaration(ADDED["datum"], ADDED["holes"]))
    verdicts = as_written.verdicts()
    assert (verdicts["datum"], verdicts["holes"]) == ("passes", "passes")


def test_the_upper_face_of_the_offset_plate_is_its_datum_and_the_lower_one_fails(
    tmp_path: Path,
) -> None:
    def lower(record: dict[str, Any]) -> None:
        record["datum"]["face"]["normal"]["value"] = [0.0, 0.0, -1.0]
        record["datum"]["face"]["centre"]["value"][2] = -4.0
        record["datum"]["corner"]["value"][2] = -4.0

    said = lines(offset_plate(tmp_path, lower))
    assert said["datum"][0] == "fails"
    assert (
        "the part's largest planar face is 4447.18 mm**2 with normal (0.0, 0.0, 1.0)"
        in (said["datum"][1])
    )
    assert "and the corner is (-45.0, -25.0, 4.0) mm" in said["datum"][1]


# --- the holes line ---------------------------------------------------------------------------


def _one_fewer(record: dict[str, Any]) -> None:
    del record["holes"][1]
    _renumber(record)


def _one_more(record: dict[str, Any]) -> None:
    extra = dict(
        record["holes"][0],
        position={
            "u": {"value": 45.0, "unit": "mm"},
            "v": {"value": 25.0, "unit": "mm"},
        },
    )
    record["holes"].append(extra)
    _renumber(record)


def _mirrored_along_u(record: dict[str, Any]) -> None:
    for hole in record["holes"]:
        hole["position"]["u"]["value"] = 90.0 - hole["position"]["u"]["value"]


def _mirrored_along_v(record: dict[str, Any]) -> None:
    for hole in record["holes"]:
        hole["position"]["v"]["value"] = 50.0 - hole["position"]["v"]["value"]


def _positions_swapped(record: dict[str, Any]) -> None:
    for hole in record["holes"]:
        position = hole["position"]
        position["u"], position["v"] = position["v"], position["u"]


def _diameters_exchanged(record: dict[str, Any]) -> None:
    first, last = record["holes"][0], record["holes"][3]
    first["diameter"], last["diameter"] = last["diameter"], first["diameter"]


def _blind_hole_from_the_other_side(record: dict[str, Any]) -> None:
    record["holes"][1]["axis"]["value"] = [0.0, 0.0, -1.0]


def _order_exchanged(record: dict[str, Any]) -> None:
    holes = record["holes"]
    holes[1], holes[2] = holes[2], holes[1]
    _renumber(record)


def _no_tolerance(record: dict[str, Any]) -> None:
    record["holes"][1]["position_tolerance"] = None


def _tolerance_to_the_datum_twice(record: dict[str, Any]) -> None:
    record["holes"][1]["position_tolerance"]["datums"] = ["A", "A"]


@pytest.mark.parametrize(
    ("edit", "says"),
    [
        (
            _one_fewer,
            "the part's blind hole of diameter 5 mm at u 25 mm, v 38 mm with axis "
            "(0.0, 0.0, 1.0) is not in the record",
        ),
        (
            _one_more,
            "the record's h5 (diameter 4 mm at u 45 mm, v 25 mm, axis (0.0, 0.0, -1.0)) is no "
            "hole of the part",
        ),
        (_mirrored_along_u, "the record's h1 (diameter 4 mm at u 80 mm, v 8 mm"),
        (_mirrored_along_v, "the record's h1 (diameter 4 mm at u 10 mm, v 42 mm"),
        (_positions_swapped, "the record's h1 (diameter 4 mm at u 8 mm, v 10 mm"),
        (_diameters_exchanged, "the part's through hole of diameter 6.5 mm at u 70 mm, v 12 mm"),
        (
            _blind_hole_from_the_other_side,
            "the record's h2 (diameter 5 mm at u 25 mm, v 38 mm, axis (0.0, 0.0, -1.0)) is no hole",
        ),
        (
            _order_exchanged,
            f"h1, h3, h2, h4 in that order, and they are named in order {ORDER_RULE}",
        ),
        (_no_tolerance, "hole h2 carries no position tolerance, and the rule gives 0.2 mm"),
        (
            _tolerance_to_the_datum_twice,
            "h2's position tolerance refers to datum A, A, not to the record's datum A alone",
        ),
    ],
)
def test_holes_that_are_not_the_part_s_fail_the_holes_line_alone(
    tmp_path: Path, edit: Edit, says: str
) -> None:
    said = lines(offset_plate(tmp_path, edit))
    assert (said["datum"][0], said["holes"][0]) == ("passes", "fails")
    assert says in said["holes"][1]


def test_a_mirror_passes_on_the_plate_whose_holes_are_symmetric_and_fails_on_the_offset_plate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Why the offset plate is there: the plate cannot show a mirrored reading.
    _others(monkeypatch)

    def mirrored(record: dict[str, Any]) -> None:
        for hole in record["holes"]:
            hole["position"]["u"]["value"] = 110.0 - hole["position"]["u"]["value"]
        holes = record["holes"]
        record["holes"] = [holes[2], holes[3], holes[0], holes[1]]
        _renumber(record)

    assert plate_drawing(tmp_path / "d", mirrored).verdicts()["holes"] == "passes"
    assert _verdicts(offset_plate(tmp_path / "o", _mirrored_along_u))["holes"] == "fails"


@pytest.mark.parametrize(
    ("field", "off", "verdict"),
    [
        ("diameter", LENGTH_AGREES_MM / 2, "passes"),
        ("diameter", LENGTH_AGREES_MM * 2, "fails"),
        ("diameter", -LENGTH_AGREES_MM * 2, "fails"),
        ("u", LENGTH_AGREES_MM / 2, "passes"),
        ("u", LENGTH_AGREES_MM * 2, "fails"),
        ("v", -LENGTH_AGREES_MM / 2, "passes"),
        ("v", -LENGTH_AGREES_MM * 2, "fails"),
    ],
)
def test_a_diameter_and_a_position_agree_within_a_thousandth_of_a_millimetre_and_no_further(
    tmp_path: Path, field: str, off: float, verdict: str
) -> None:
    assert LENGTH_AGREES_MM == 0.001

    def nudge(record: dict[str, Any]) -> None:
        hole = record["holes"][3]
        held = hole["diameter"] if field == "diameter" else hole["position"][field]
        held["value"] += off

    assert _verdicts(offset_plate(tmp_path, nudge)) == {"datum": "passes", "holes": verdict}


def test_a_record_with_no_hole_passes_only_for_a_part_with_none(tmp_path: Path) -> None:
    def none(record: dict[str, Any]) -> None:
        record["holes"] = []

    said = lines(offset_plate(tmp_path / "a", none))
    assert said["holes"][0] == "fails" and said["holes"][1].count("is not in the record") == 4

    def solid(data: dict[str, Any]) -> None:
        data["cylinders"] = []

    said = lines(offset_plate(tmp_path / "b", none, solid))
    assert said["holes"] == (
        "passes",
        "the part's 0 holes and no other, each within 0.001 mm in diameter, position and depth "
        "and with the position tolerance its declared tag's rule gives, to the datum",
    )


def test_the_holes_as_the_geometry_gives_them_fail_until_each_declared_one_has_its_tolerance(
    tmp_path: Path,
) -> None:
    def as_derived(record: dict[str, Any]) -> None:
        for hole in record["holes"]:
            hole["position_tolerance"] = None

    said = lines(offset_plate(tmp_path, as_derived))
    assert said["datum"][0] == "passes"
    # The 3 mm hole (h3) is declared nothing, so it rightly has none.
    assert said["holes"] == (
        "fails",
        "hole h1 carries no position tolerance, and the rule gives 0.2 mm; "
        "hole h2 carries no position tolerance, and the rule gives 0.2 mm; "
        "hole h4 carries no position tolerance, and the rule gives 0.2 mm",
    )


def test_a_position_tolerance_of_another_value_than_the_rule_gives_fails(tmp_path: Path) -> None:
    def another(record: dict[str, Any]) -> None:
        record["holes"][0]["position_tolerance"]["tolerance"]["value"] = 7.5

    said = lines(offset_plate(tmp_path, another))
    assert said["datum"][0] == "passes"
    assert said["holes"] == (
        "fails",
        "hole h1's position tolerance is 7.5 mm, cylindrical, to A, and the rule gives 0.2 mm, "
        "cylindrical, to A",
    )


def test_a_hole_the_role_declared_nothing_for_may_carry_no_position_tolerance(
    tmp_path: Path,
) -> None:
    def toleranced(record: dict[str, Any]) -> None:
        record["holes"][2]["position_tolerance"] = copy.deepcopy(TOLERANCE)

    said = lines(offset_plate(tmp_path, toleranced))
    assert said["holes"] == (
        "fails",
        "hole h3 carries a position tolerance, and the rule gives none: no position tolerance: "
        "the hole has no functional tag",
    )


def test_with_no_declaration_beside_the_part_no_hole_may_carry_a_position_tolerance(
    tmp_path: Path,
) -> None:
    context = offset_plate(tmp_path / "a")
    declare(tmp_path / "a", "offset_plate", None)
    said = lines(context)
    assert said["holes"][0] == "fails"
    assert said["holes"][1].count("carries a position tolerance, and the rule gives none") == 3

    def bare(record: dict[str, Any]) -> None:
        for hole in record["holes"]:
            hole["position_tolerance"] = None

    context = offset_plate(tmp_path / "b", bare)
    declare(tmp_path / "b", "offset_plate", None)
    assert lines(context)["holes"][0] == "passes"


def test_a_declaration_that_cannot_be_read_or_matched_fails_the_holes_line(
    tmp_path: Path,
) -> None:
    context = offset_plate(tmp_path / "a")
    (tmp_path / "a" / "offset_plate.fits.json").write_text("{", encoding="utf-8")
    said = lines(context)
    assert said["holes"][0] == "fails"
    assert "no hole's position tolerance can be held to its rule" in said["holes"][1]

    context = offset_plate(tmp_path / "b")
    held = declaration(context.record.datum.model_dump(mode="json"), [])  # type: ignore[union-attr]
    held["holes"] = [
        {
            "tag": "sliding",
            "diameter": {"value": 9.0, "unit": "mm"},
            "centre": {"value": [0.0, 0.0, 0.0], "unit": "mm"},
            "position_tolerance": {"value": 0.05, "unit": "mm"},
        }
    ]
    declare(tmp_path / "b", "offset_plate", held)
    said = lines(context)
    assert said["holes"][0] == "fails" and "matches no hole of the drawing" in said["holes"][1]


def test_a_screw_held_in_a_tapped_hole_fails_the_holes_line_in_the_rule_s_words(
    tmp_path: Path,
) -> None:
    context = offset_plate(tmp_path)
    path = tmp_path / "offset_plate.fits.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    held["holes"][0]["fastener"]["case"] = "fixed"
    declare(tmp_path, "offset_plate", held)
    said = lines(context)
    assert said["holes"][0] == "fails"
    assert "hole h1's position tolerance: a screw held in a tapped hole" in said["holes"][1]


# --- the features file is this drawing's ------------------------------------------------------


def _another_hash(data: dict[str, Any]) -> None:
    data["geometry_hash"] = "sha256:" + "ab" * 32


def _another_step(data: dict[str, Any]) -> None:
    data["step_sha256"] = "cd" * 32


def _another_library(data: dict[str, Any]) -> None:
    data["libraries"]["build123d"] = "0.0.1"


def _another_box(data: dict[str, Any]) -> None:
    data["box_mm"][0] -= 10.0


def _not_features(data: dict[str, Any]) -> None:
    data["kind"] = "projection"


@pytest.mark.parametrize(
    ("beside", "says"),
    [
        (_another_hash, "offset_plate.features.json is of sha256:abab"),
        (_another_step, "was read from a STEP file with sha256 cdcd"),
        (_another_library, "was made with build123d 0.0.1, cadquery-ocp-novtk"),
        (_another_box, "has the part's box as (-55.0, -25.0, -4.0, 45.0, 25.0, 4.0) mm"),
        (_not_features, "is not one this reads: the part's features are not what this version"),
    ],
)
def test_a_features_file_that_is_not_of_this_drawing_fails_both_lines_saying_why(
    tmp_path: Path, beside: Edit, says: str
) -> None:
    said = lines(offset_plate(tmp_path, None, beside))
    assert (said["datum"][0], said["holes"][0]) == ("fails", "fails")
    assert says in said["datum"][1] and says in said["holes"][1]


def test_a_box_within_a_thousandth_of_the_part_s_is_the_part_s(tmp_path: Path) -> None:
    def hair(data: dict[str, Any]) -> None:
        data["box_mm"][3] += 0.0005

    assert _verdicts(offset_plate(tmp_path, None, hair)) == {"datum": "passes", "holes": "passes"}


def test_a_features_file_that_is_missing_a_link_or_not_json_fails_both_lines(
    tmp_path: Path,
) -> None:
    name = features_file("offset_plate")
    missing = offset_plate(tmp_path / "a")
    (tmp_path / "a" / name).unlink()
    assert lines(missing) == {
        "datum": ("fails", f"the file {name} is not there beside the record"),
        "holes": ("fails", f"the file {name} is not there beside the record"),
    }

    linked = offset_plate(tmp_path / "b")
    (tmp_path / "b" / name).unlink()
    os.symlink(PARTS / name, tmp_path / "b" / name)
    assert lines(linked)["datum"] == ("fails", f"the file {name} is not there beside the record")

    # Not the bytes the record names: refused by its digest before it is read.
    broken = offset_plate(tmp_path / "c")
    (tmp_path / "c" / name).write_text("{not json", encoding="utf-8")
    assert "is not the file the record names" in lines(broken)["holes"][1]

    # Named by the record and still not a features file.
    data = (tmp_path / "c" / name).read_bytes()
    files = broken.record.files.model_copy(update={"features": entry_of(data, name)})
    named = dataclasses.replace(broken, record=broken.record.model_copy(update={"files": files}))
    assert "is not one this reads" in lines(named)["holes"][1]


def test_features_of_a_part_no_drawing_is_made_from_fail_both_lines_with_the_reason(
    tmp_path: Path,
) -> None:
    def rounded(data: dict[str, Any]) -> None:
        data["cylinders"].append(told("rounded_block")["cylinders"][0])

    def cone(data: dict[str, Any]) -> None:
        data["other_faces"] = [{"kind": "CONE", "count": 2}]

    def counterbored(data: dict[str, Any]) -> None:
        # A wider, shorter cylinder on the 4 mm through hole's axis, open at both its ends as
        # the kernel reads a counterbore: a record that lists the two apart is held to nothing.
        whole = next(c for c in data["cylinders"] if c["radius_mm"] == 2.0)
        wider = json.loads(json.dumps(whole))
        wider["radius_mm"], wider["start_mm"][2] = 3.25, 2.0
        whole["end_mm"][2] = 2.0
        data["cylinders"].append(wider)

    for number, (edit, says) in enumerate(
        (
            (rounded, "a part of a cylinder (radius 2 mm, 90.0 degrees round)"),
            (cone, "neither planar nor cylindrical (2 CONE)"),
            (cone, "A countersink is a cone: a stepped hole (counterbore, countersink or"),
            (counterbored, "two holes, of diameter 4 mm and 6.5 mm, lie on one axis"),
            (counterbored, "a stepped hole (counterbore, countersink or spotface) is not drawn"),
        )
    ):
        said = lines(offset_plate(tmp_path / str(number), None, edit))
        for line in CHECKS:
            assert said[line][0] == "fails"
            assert "no datum and no holes can be read from the part" in said[line][1]
            assert says in said[line][1]


# --- what is given no dimension ----------------------------------------------------------------


def _notched(data: dict[str, Any]) -> None:
    """Take a square millimetre out of the box's low x side: no longer a whole face of the part."""
    low = min(data["planes"], key=lambda p: p["centre_mm"][0])
    low["area_mm2"] -= 1.0


NOTCH = "1 side of the box is not a whole face of the part"


def test_a_part_that_is_more_than_its_box_fails_the_datum_line_until_its_record_says_so(
    tmp_path: Path,
) -> None:
    said = lines(offset_plate(tmp_path / "silent", None, _notched))
    assert said["datum"][0] == "fails"
    assert (
        "the record says the drawing gives no dimension to: nothing, and by the part's faces "
        f"it is: {NOTCH} (only the part's box and its holes are dimensioned)"
    ) in said["datum"][1]
    # The holes line judges the holes alone, and they are the part's.
    assert said["holes"][0] == "passes"

    def names_it(record: dict[str, Any]) -> None:
        record["not_dimensioned"] = [NOTCH]

    said = lines(offset_plate(tmp_path / "said", names_it, _notched))
    assert (said["datum"][0], said["holes"][0]) == ("passes", "passes")
    assert f"this part has features this version does not dimension: {NOTCH}" in said["datum"][1]
    assert "the corner is the box's and need not be a point of the part" in said["datum"][1]


def test_a_record_that_names_a_feature_the_part_does_not_have_fails_the_datum_line(
    tmp_path: Path,
) -> None:
    def invents(record: dict[str, Any]) -> None:
        record["not_dimensioned"] = [NOTCH]

    said = lines(offset_plate(tmp_path, invents))
    assert said["datum"][0] == "fails"
    assert (
        f"gives no dimension to: {NOTCH}, and by the part's faces it is: nothing"
        in (said["datum"][1])
    )
    assert said["holes"][0] == "passes"


def test_a_whole_box_with_holes_passes_saying_what_alone_is_dimensioned(tmp_path: Path) -> None:
    said = lines(offset_plate(tmp_path))
    assert said["datum"][0] == "passes"
    assert "the part is its whole box with its holes" in said["datum"][1]
