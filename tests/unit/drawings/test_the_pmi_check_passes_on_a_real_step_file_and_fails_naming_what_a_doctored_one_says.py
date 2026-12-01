"""The PMI check passes on a real STEP file with PMI, and fails naming what a doctored one says.

The file is the one the CAD kernel wrote for the chassis plate (``pmi_helpers``), beside the
committed drawing of that plate with its record rewritten as layout 2. Each row changes one
thing in the file's text, or in the record, and reads the ``pmi`` line: its verdict, and the
words that name what no longer agrees. A doctored file is named again by the record (its size
and sha256), unless the row is about the digest, so that only the thing changed fails.
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import Copy
from layout_2_helpers import as_layout_2
from pmi_helpers import (
    BLOCK_DATUM,
    BLOCK_HOLES,
    BLOCK_STEP,
    PLATE_DATUM,
    PLATE_HOLES,
    PLATE_STEP,
    models,
    pmi_entry,
)

from physgate.build.drawings.check import Finding
from physgate.build.drawings.check_pmi import (
    CHECKS,
    FILE_SCHEMA,
    expected_entities,
    grade_text,
    hole_point,
    scan,
)
from physgate.build.drawings.record import PmiEntity

NAME = "plate.pmi.step"
Edit = Callable[[dict[str, Any]], object]


def _drawing(root: Path, text: Callable[[str], str] | None = None, *, restamp: bool = True) -> Copy:
    """The plate's drawing as layout 2 with its real STEP file beside it, the file doctored."""
    real = PLATE_STEP.read_bytes()
    data = real
    if text is not None:
        before = real.decode("ascii")
        after = text(before)
        assert after != before, "the edit changed nothing"
        data = after.encode("ascii")
    held = Copy(root)
    (held.root / NAME).write_bytes(data)

    def rewrite(record: dict[str, Any]) -> None:
        record["datum"] = PLATE_DATUM
        record["holes"] = PLATE_HOLES
        record["pmi"] = pmi_entry(data if restamp else real, NAME, PLATE_HOLES, PLATE_DATUM)

    return as_layout_2(held, rewrite)


def _pmi(held: Copy) -> Finding:
    return next(finding for finding in held.check() if finding.check == "pmi")


def _swap(old: str, new: str) -> Callable[[str], str]:
    def edit(text: str) -> str:
        assert text.count(old) == 1, f"{old!r} is in the file {text.count(old)} times"
        return text.replace(old, new)

    return edit


def _without(*instances: str) -> Callable[[str], str]:
    """The file's text with each instance, given by how it starts, taken out to its ';'."""

    def edit(text: str) -> str:
        for start in instances:
            assert text.count(start) == 1, f"{start!r} is in the file {text.count(start)} times"
            at = text.index(start)
            text = text[:at] + text[text.index(";", at) + 2 :]
        return text

    return edit


def test_the_module_owns_the_pmi_line_alone() -> None:
    assert CHECKS == ("pmi",)


def test_the_real_file_of_the_plate_passes_and_says_what_was_read(tmp_path: Path) -> None:
    finding = _pmi(_drawing(tmp_path / "d"))
    assert finding.verdict == "passes", finding.message
    assert "plate.pmi.step is the one the record names" in finding.message
    assert FILE_SCHEMA in finding.message
    assert "the fit of h1, h3, h4" in finding.message
    assert "the position tolerance of h1, h2, h3, h4" in finding.message
    assert "a face's edges are not followed" in finding.message


def test_a_hole_of_two_faces_is_read_through_its_composite_aspect() -> None:
    datum, holes = models(BLOCK_DATUM, BLOCK_HOLES)
    entities = [PmiEntity(entity=e, about=a) for e, a in expected_entities(datum, holes)]
    data = BLOCK_STEP.read_bytes()
    assert b"COMPOSITE_SHAPE_ASPECT" in data
    assert scan(data, file_schema=FILE_SCHEMA, datum=datum, holes=holes, entities=entities) == ()
    # Tied to one of the hole's two faces only, the size is not the hole's.
    one_face = data.replace(b"#845 = SHAPE_ASPECT_RELATIONSHIP('',$,#841,#843);\n", b"")
    assert one_face != data
    problems = scan(one_face, file_schema=FILE_SCHEMA, datum=datum, holes=holes, entities=entities)
    assert "DIMENSIONAL_SIZE #849 is tied to only some of the faces of hole h1" in problems


def test_a_hole_is_found_along_both_of_the_datum_s_directions_whichever_axes_they_are() -> None:
    # The plate's datum with its two directions taken the other way round: u along y and v
    # along x, and each hole's two distances swapped with them. The holes are where they were,
    # so the file still holds each one; a hole placed without its distance along v (here x)
    # would be looked for at the corner's x and found nowhere.
    turned = copy.deepcopy(PLATE_DATUM)
    turned["u"]["value"], turned["v"]["value"] = [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]
    holes_turned = copy.deepcopy(PLATE_HOLES)
    for hole in holes_turned:
        hole["position"]["u"], hole["position"]["v"] = hole["position"]["v"], hole["position"]["u"]
    datum, holes = models(turned, holes_turned)
    plain_datum, plain_holes = models(PLATE_DATUM, PLATE_HOLES)
    assert [hole_point(datum, h) for h in holes] == [
        hole_point(plain_datum, h) for h in plain_holes
    ]
    assert hole_point(datum, holes[2]) == (49.0, -24.0, -1.5)
    entities = [PmiEntity(entity=e, about=a) for e, a in expected_entities(datum, holes)]
    found = scan(
        PLATE_STEP.read_bytes(),
        file_schema=FILE_SCHEMA,
        datum=datum,
        holes=holes,
        entities=entities,
    )
    assert found == ()


FAILS: list[tuple[str, Callable[[str], str], tuple[str, ...]]] = [
    (
        "no datum",
        _without("#689 = DATUM("),
        ("the file holds no DATUM; the record's datum is A",),
    ),
    (
        "another datum letter",
        _swap("#689 = DATUM('','',#4,.F.,'A');", "#689 = DATUM('','',#4,.F.,'B');"),
        (
            "the file's DATUM is 'B'; the record's datum is A",
            "h1: the file's position tolerance refers to B, the record's to A",
        ),
    ),
    (
        "no datum feature",
        _without("#687 = DATUM_FEATURE(", "#688 = GEOMETRIC_ITEM_SPECIFIC_USAGE("),
        ("the file holds 0 DATUM_FEATURE entities",),
    ),
    (
        "the datum on the plate's upper face",
        _swap(
            "#688 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#687,#10,#435);",
            "#688 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#687,#10,#213);",
        ),
        (
            "DATUM_FEATURE #687 is tied to #213, a plane through",
            "not to a face on the plane of the record's datum",
        ),
    ),
    (
        "the datum on a hole",
        _swap(
            "#688 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#687,#10,#435);",
            "#688 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#687,#10,#573);",
        ),
        ("DATUM_FEATURE #687 is tied to #573, a cylinder of diameter 3.2 mm",),
    ),
    (
        "no size on a hole",
        _without(
            "#718 = DIMENSIONAL_SIZE(",
            "#717 = DIMENSIONAL_CHARACTERISTIC_REPRESENTATION(",
            "#720 = PLUS_MINUS_TOLERANCE(",
            "#719 = LIMITS_AND_FITS(",
        ),
        (
            "the file holds no DIMENSIONAL_SIZE tied to hole h4",
            "the file holds no LIMITS_AND_FITS tied to hole h4",
        ),
    ),
    (
        "a size that is not a diameter",
        _swap(
            "#696 = DIMENSIONAL_SIZE(#691,'diameter');", "#696 = DIMENSIONAL_SIZE(#691,'radius');"
        ),
        ("h1: DIMENSIONAL_SIZE #696 is named 'radius', not 'diameter'",),
    ),
    (
        "another nominal diameter",
        _swap(
            "#701 = ( LENGTH_MEASURE_WITH_UNIT() MEASURE_REPRESENTATION_ITEM() \n"
            "MEASURE_WITH_UNIT(POSITIVE_LENGTH_MEASURE(3.2)",
            "#701 = ( LENGTH_MEASURE_WITH_UNIT() MEASURE_REPRESENTATION_ITEM() \n"
            "MEASURE_WITH_UNIT(POSITIVE_LENGTH_MEASURE(3.3)",
        ),
        ("h2: the file's nominal diameter is 3.3 mm, the record's 3.2 mm",),
    ),
    (
        "no fit where the record gives one",
        _without("#698 = PLUS_MINUS_TOLERANCE(", "#697 = LIMITS_AND_FITS("),
        ("the file holds no LIMITS_AND_FITS tied to hole h1",),
    ),
    (
        "the grade as the kernel writes it",
        _swap(
            "#697 = LIMITS_AND_FITS('H','hole','7','');",
            "#697 = LIMITS_AND_FITS('H','hole','9','');",
        ),
        ("h1: the file's grade is '9', the record's IT7 is written '7'",),
    ),
    (
        "another fit letter",
        _swap(
            "#719 = LIMITS_AND_FITS('F','hole','8','');",
            "#719 = LIMITS_AND_FITS('G','hole','8','');",
        ),
        ("h4: the file's fit is 'G' of a 'hole', the record's 'F' of a hole",),
    ),
    (
        "a shaft's class",
        _swap(
            "#711 = LIMITS_AND_FITS('H','hole','11','');",
            "#711 = LIMITS_AND_FITS('h','shaft','11','');",
        ),
        ("h3: the file's fit is 'h' of a 'shaft', the record's 'H' of a hole",),
    ),
    (
        "the hole's letter given to a shaft",
        # The letter is the record's; only what it is the class of is not: a hole's fit is
        # read as a hole's, never taken from a shaft's class that happens to share its letter.
        _swap(
            "#711 = LIMITS_AND_FITS('H','hole','11','');",
            "#711 = LIMITS_AND_FITS('H','shaft','11','');",
        ),
        ("h3: the file's fit is 'H' of a 'shaft', the record's 'H' of a hole",),
    ),
    (
        "a fit on the wrong hole",
        _swap("#698 = PLUS_MINUS_TOLERANCE(#697,#696);", "#698 = PLUS_MINUS_TOLERANCE(#697,#704);"),
        (
            "LIMITS_AND_FITS #697 is tied to hole h2, and the record gives that hole none",
            "the file holds no LIMITS_AND_FITS tied to hole h1",
        ),
    ),
    (
        "no position tolerance on a hole",
        _without("#737 = ( GEOMETRIC_TOLERANCE("),
        ("the file holds no POSITION_TOLERANCE tied to hole h2",),
    ),
    (
        "another tolerance value",
        _swap("LENGTH_MEASURE(0.3)", "LENGTH_MEASURE(0.31)"),
        ("h3: the file's position tolerance is 0.31 mm, the record's 0.3 mm",),
    ),
    (
        "two holes' tolerances changed over",
        lambda text: _swap(
            "#725 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#724,#10,#573);",
            "#725 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#724,#10,#627);",
        )(
            _swap(
                "#736 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#735,#10,#627);",
                "#736 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#735,#10,#573);",
            )(text)
        ),
        (
            "h1: the file's position tolerance is 0.25 mm, the record's 0.2 mm",
            "h2: the file's position tolerance is 0.2 mm, the record's 0.25 mm",
        ),
    ),
    (
        "a tolerance tied to another hole's face",
        _swap(
            "#758 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#757,#10,#654);",
            "#758 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#757,#10,#600);",
        ),
        (
            "the file holds no POSITION_TOLERANCE tied to hole h4",
            "the file holds 2 POSITION_TOLERANCE entities tied to hole h3 (#748, #759)",
        ),
    ),
    (
        "a tolerance tied to a flat face",
        _swap(
            "#758 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#757,#10,#654);",
            "#758 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#757,#10,#213);",
        ),
        (
            "POSITION_TOLERANCE #759 is tied to #213, a plane through",
            "which is no hole of the record",
        ),
    ),
    (
        "a tolerance tied to no face",
        _without("#758 = GEOMETRIC_ITEM_SPECIFIC_USAGE("),
        ("POSITION_TOLERANCE #759 is tied to no face, which is no hole of the record",),
    ),
    (
        "a tolerance tied to an edge loop",
        _swap(
            "#758 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#757,#10,#654);",
            "#758 = GEOMETRIC_ITEM_SPECIFIC_USAGE('','',#757,#10,#19);",
        ),
        ("#758 ties a shape aspect to #19, which is not a face of a solid",),
    ),
    (
        "a tolerance with no datum reference",
        _swap(
            "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE((#722)) POSITION_TOLERANCE() );",
            "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE(()) POSITION_TOLERANCE() );",
        ),
        (
            "h1: the file's position tolerance refers to no datum, the record's to A",
            "DATUM_SYSTEM #722 is referred to by no tolerance",
        ),
    ),
    (
        "another kind of tolerance",
        _swap(
            "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE((#733)) POSITION_TOLERANCE() );",
            "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE((#733)) PERPENDICULARITY_TOLERANCE() );",
        ),
        (
            "the file holds PERPENDICULARITY_TOLERANCE (#737), which this version neither "
            "writes nor reads",
            "the file holds no POSITION_TOLERANCE tied to hole h2",
        ),
    ),
    (
        "a zone that is not cylindrical",
        _swap(
            "#749 = TOLERANCE_ZONE_FORM('cylindrical or circular');",
            "#749 = TOLERANCE_ZONE_FORM('spherical');",
        ),
        ("h3: the file's tolerance zone is 'spherical'",),
    ),
    (
        "no tolerance zone",
        _without("#761 = TOLERANCE_ZONE("),
        ("h4: the file's tolerance zone is not there",),
    ),
    (
        "lengths in another unit",
        _swap("SI_UNIT(.MILLI.,.METRE.)", "SI_UNIT(.CENTI.,.METRE.)"),
        (
            "the file's length unit #682 is not the millimetre",
            "the unit of the position tolerance of h1 (#682) is not the millimetre",
            "the unit of the nominal value of #696 (#682) is not the millimetre",
        ),
    ),
    (
        "a hole's face seen from outside",
        _swap(
            "#573 = ADVANCED_FACE('',(#574),#282,.F.);", "#573 = ADVANCED_FACE('',(#574),#282,.T.);"
        ),
        ("the file's solid has no cylindrical face that is hole h1",),
    ),
    (
        "a hole of another size",
        _swap(
            "#282 = CYLINDRICAL_SURFACE('',#283,1.6);", "#282 = CYLINDRICAL_SURFACE('',#283,1.7);"
        ),
        (
            "the file's solid has no cylindrical face that is hole h1 (diameter 3.2 mm",
            "DIMENSIONAL_SIZE #696 is tied to #573, a cylinder of diameter 3.4 mm",
        ),
    ),
    (
        "an annotation a viewer would draw",
        _swap(
            "ENDSEC;\nEND-ISO-10303-21;",
            "#9001 = DRAUGHTING_MODEL('',(),#681);\nENDSEC;\nEND-ISO-10303-21;",
        ),
        ("the file holds DRAUGHTING_MODEL (#9001), which this version neither writes nor reads",),
    ),
    (
        "another schema in the header",
        _swap(
            "'AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF {1 0 10303 442 1 1 4 }'",
            "'AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'",
        ),
        ("the file's header names the schema 'AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'",),
    ),
    (
        "text that is no STEP file",
        lambda text: text.replace("ENDSEC;\nDATA;", "DATA;"),
        ("the file is not read as a STEP file",),
    ),
]


@pytest.mark.parametrize(("edit", "named"), [case[1:] for case in FAILS], ids=[c[0] for c in FAILS])
def test_a_doctored_file_fails_naming_what_it_says(
    tmp_path: Path, edit: Callable[[str], str], named: tuple[str, ...]
) -> None:
    held = _drawing(tmp_path / "d", edit)
    finding = _pmi(held)
    assert finding.verdict == "fails"
    for words in named:
        assert words in finding.message
    # The file is the one the record names: only what was changed is at fault.
    assert "sha256" not in finding.message
    # The file line is not the STEP file's: here it says only that this rig's sample fits (H11,
    # F8: the classes the real STEP files were written with) are in no fit table, so no sheet
    # is drawn from the record to hold the SVG to.
    assert NAME not in held.message("file")
    assert "no sheet can be drawn again from the record" in held.message("file")


def test_a_file_that_is_not_the_one_the_record_names_fails_on_its_digest(tmp_path: Path) -> None:
    held = _drawing(
        tmp_path / "d", _swap("2000-01-01T00:00:00", "2000-01-01T00:00:01"), restamp=False
    )
    finding = _pmi(held)
    assert finding.verdict == "fails"
    assert "sha256" in finding.message
    assert hashlib.sha256(PLATE_STEP.read_bytes()).hexdigest() in finding.message


@pytest.mark.parametrize("held_as", ["absent", "a link"])
def test_a_file_that_is_not_beside_the_record_fails(tmp_path: Path, held_as: str) -> None:
    held = _drawing(tmp_path / "d")
    (held.root / NAME).unlink()
    if held_as == "a link":
        (held.root / NAME).symlink_to(PLATE_STEP)
    finding = _pmi(held)
    assert (finding.verdict, finding.message) == (
        "fails",
        "the file plate.pmi.step is not there beside the record",
    )


def test_a_record_that_names_no_step_file_fails(tmp_path: Path) -> None:
    held = _drawing(tmp_path / "d")
    held.record(lambda record: record.update(pmi=None))
    finding = _pmi(held)
    assert finding.verdict == "fails"
    assert "the drawing names no STEP file" in finding.message


RECORDS: list[tuple[str, Edit, tuple[str, ...]]] = [
    (
        "a fit the file does not hold",
        lambda r: r["holes"][1].update(fit=dict(PLATE_HOLES[0]["fit"]), tag="sample_tag"),
        ("the file holds no LIMITS_AND_FITS tied to hole h2",),
    ),
    (
        "another grade",
        lambda r: r["holes"][0]["fit"].update(grade="IT9", designation="H9"),
        ("h1: the file's grade is '7', the record's IT9 is written '9'",),
    ),
    (
        "another tolerance",
        lambda r: r["holes"][3]["position_tolerance"]["tolerance"].update(value=0.4),
        ("h4: the file's position tolerance is 0.35 mm, the record's 0.4 mm",),
    ),
    (
        "no tolerance on a hole the file gives one",
        lambda r: r["holes"][2].update(position_tolerance=None),
        ("POSITION_TOLERANCE #748 is tied to hole h3, and the record gives that hole none",),
    ),
    (
        "another diameter",
        lambda r: r["holes"][0]["diameter"].update(value=3.0),
        ("the file's solid has no cylindrical face that is hole h1 (diameter 3 mm",),
    ),
    (
        "a hole somewhere else",
        lambda r: r["holes"][0]["position"]["u"].update(value=7.0),
        ("the file's solid has no cylindrical face that is hole h1",),
    ),
    (
        "a hole along another axis",
        lambda r: r["holes"][2]["axis"].update(value=[1.0, 0.0, 0.0]),
        ("the file's solid has no cylindrical face that is hole h3",),
    ),
    (
        "the datum on the upper face",
        lambda r: (
            r["datum"]["face"]["normal"].update(value=[0.0, 0.0, 1.0]),
            r["datum"]["face"]["centre"].update(value=[0.0, 0.0, 1.5]),
        ),
        ("DATUM_FEATURE #687 is tied to #435", "normal (0, 0, 1) through (0, 0, 1.5)"),
    ),
    (
        # The face's plane passes through the record's centre; only the way it faces differs.
        "the datum facing the other way on its own plane",
        lambda r: r["datum"]["face"]["normal"].update(value=[0.0, 0.0, 1.0]),
        ("DATUM_FEATURE #687 is tied to #435", "normal (0, 0, 1) through (0, 0, -1.5)"),
    ),
    (
        # The face faces the record's way; only its plane is another, 3 mm off.
        "the datum's plane moved and its normal kept",
        lambda r: r["datum"]["face"]["centre"].update(value=[0.0, 0.0, 1.5]),
        ("DATUM_FEATURE #687 is tied to #435", "normal (0, 0, -1) through (0, 0, 1.5)"),
    ),
    (
        "another schema",
        lambda r: r["pmi"].update(file_schema="AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }"),
        (
            "the record's file_schema, 'AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }', is not "
            "AP242's",
            "the file's header names the schema",
        ),
    ),
]


@pytest.mark.parametrize(
    ("edit", "named"), [case[1:] for case in RECORDS], ids=[c[0] for c in RECORDS]
)
def test_a_record_that_says_something_else_than_the_real_file_fails_naming_it(
    tmp_path: Path, edit: Edit, named: tuple[str, ...]
) -> None:
    held = _drawing(tmp_path / "d")

    def rewrite(record: dict[str, Any]) -> None:
        edit(record)
        # The list follows the record's own datum and holes, so only the file disagrees.
        record["pmi"]["entities"] = pmi_entry(b"", NAME, record["holes"], record["datum"])[
            "entities"
        ]

    held.record(rewrite)
    finding = _pmi(held)
    assert finding.verdict == "fails"
    for words in named:
        assert words in finding.message


def test_a_list_that_leaves_out_what_the_holes_ask_for_fails_naming_it(tmp_path: Path) -> None:
    held = _drawing(tmp_path / "d")

    def shorten(record: dict[str, Any]) -> None:
        listed = record["pmi"]["entities"]
        listed.remove({"entity": "POSITION_TOLERANCE", "about": "h2"})
        listed.append({"entity": "LIMITS_AND_FITS", "about": "h2"})

    held.record(shorten)
    finding = _pmi(held)
    assert finding.verdict == "fails"
    assert (
        "the record's list of PMI entities is not what its datum and holes ask for: it leaves "
        "out POSITION_TOLERANCE about h2; it lists LIMITS_AND_FITS about h2, which they do not "
        "ask for"
    ) in finding.message


def test_entities_listed_with_no_datum_fail(tmp_path: Path) -> None:
    held = _drawing(tmp_path / "d")
    held.record(lambda record: record.update(datum=None))
    finding = _pmi(held)
    assert finding.verdict == "fails"
    assert "the record lists PMI entities and has no datum for them to refer to" in finding.message


def test_a_record_that_lists_no_entity_passes_only_on_a_file_that_holds_none(
    tmp_path: Path,
) -> None:
    # The real file holds PMI: a record that says it is geometry alone is wrong about it.
    with_pmi = _drawing(tmp_path / "a")
    with_pmi.record(lambda record: record["pmi"].update(entities=[]))
    finding = _pmi(with_pmi)
    assert finding.verdict == "fails"
    assert "the file is to be geometry alone, and it holds DATUM (#689)" in finding.message
    assert "POSITION_TOLERANCE (#726)" in finding.message

    # The same file with every PMI instance cut out by hand (no writer of this version writes
    # such a file): geometry alone, and the line says so.
    def cut(text: str) -> str:
        return text[: text.index("#687 = DATUM_FEATURE(")] + "ENDSEC;\nEND-ISO-10303-21;\n"

    alone = _drawing(tmp_path / "b", cut)
    alone.record(lambda record: record["pmi"].update(entities=[]))
    finding = _pmi(alone)
    assert finding.verdict == "passes", finding.message
    assert "is geometry alone" in finding.message
    assert "the tolerances are in the record and on the sheet only" in finding.message


@pytest.mark.parametrize(
    ("grade", "written"), [("IT01", "01"), ("IT0", "0"), ("IT7", "7"), ("IT18", "18")]
)
def test_a_grade_is_written_as_its_number(grade: str, written: str) -> None:
    assert grade_text(grade) == written
