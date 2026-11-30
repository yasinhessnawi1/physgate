"""A hole's fit is looked up from its functional tag and nominal diameter, and nothing is defaulted.

The expected values below were read from the standard's pages (ISO 286-2:1988 tables 6, 21, 22,
24 and 26 as adopted word for word in IS 919 (Part 2):1993), not from the table under test, so a
row fails if the table's wiring or a cell drifts. A size on a range's edge goes where ISO 286's
column headings put it: above the lower edge, up to and including the upper one.
"""

from __future__ import annotations

import pytest

from physgate.build.drawings.fits import (
    NO_FIT,
    PLAY_CONVENTION,
    TAGS,
    FitError,
    NoFitDeclared,
    PartFits,
    SizeOutsideTableError,
    UnknownTagError,
    fit_of_hole,
    lookup,
    recorded_fit,
    require_tag,
    shipped_table,
)
from physgate.build.drawings.record import Millimetres

#: Per range, (upper, lower) deviation in micrometres, as the standard's pages print them.
H7 = {"3-6": (12, 0), "6-10": (15, 0), "10-18": (18, 0), "18-30": (21, 0), "30-50": (25, 0)}
H13 = {"3-6": (180, 0), "6-10": (220, 0), "10-18": (270, 0), "18-30": (330, 0), "30-50": (390, 0)}
G6 = {
    "3-6": (-4, -12),
    "6-10": (-5, -14),
    "10-18": (-6, -17),
    "18-30": (-7, -20),
    "30-50": (-9, -25),
}
H6 = {"3-6": (0, -8), "6-10": (0, -9), "10-18": (0, -11), "18-30": (0, -13), "30-50": (0, -16)}
K6 = {"3-6": (9, 1), "6-10": (10, 1), "10-18": (12, 1), "18-30": (15, 2), "30-50": (18, 2)}
P6 = {"3-6": (20, 12), "6-10": (24, 15), "10-18": (29, 18), "18-30": (35, 22), "30-50": (42, 26)}
#: What each tag selects: the hole's class, the mate's, and the kind of fit.
SELECTS = {
    "screw_clearance": (("H13", H13), None, None),
    "sliding": (("H7", H7), ("g6", G6), "clearance"),
    "locating_clearance": (("H7", H7), ("h6", H6), "clearance"),
    "locating_transition": (("H7", H7), ("k6", K6), "transition"),
    "press_fit": (("H7", H7), ("p6", P6), "interference"),
}
#: A size inside each range, away from its edges.
INSIDE = {"3-6": 4.5, "6-10": 8.0, "10-18": 12.0, "18-30": 25.0, "30-50": 40.0}


def mm(value: float) -> Millimetres:
    return Millimetres(value=value, unit="mm")


@pytest.mark.parametrize("tag", sorted(SELECTS))
@pytest.mark.parametrize("at", sorted(INSIDE))
def test_each_tag_gives_the_standard_s_deviations_for_its_classes_in_each_range(
    tag: str, at: str
) -> None:
    (hole_class, hole_cells), mate, character = SELECTS[tag]
    fit = lookup(shipped_table().table, tag, mm(INSIDE[at]))
    assert fit.range == at
    assert fit.hole.tolerance_class == hole_class
    assert fit.hole.grade == f"IT{hole_class[1:]}"
    assert (fit.hole.upper.value, fit.hole.lower.value) == hole_cells[at]
    assert fit.hole.upper.unit == fit.hole.lower.unit == "um"
    assert fit.character == character
    if mate is None:
        assert fit.mate is None
        assert fit.designation == hole_class
    else:
        assert fit.mate is not None
        assert fit.mate.tolerance_class == mate[0]
        assert (fit.mate.upper.value, fit.mate.lower.value) == mate[1][at]
        assert fit.designation == f"{hole_class}/{mate[0]}"


def test_the_vocabulary_is_the_five_tags_and_each_selects_a_fit() -> None:
    assert set(TAGS) == set(SELECTS)
    assert set(shipped_table().table.tags) == set(TAGS)


@pytest.mark.parametrize(
    ("size", "at"),
    [
        (6.0, "3-6"),
        (6.000001, "6-10"),
        (10.0, "6-10"),
        (10.000001, "10-18"),
        (18.0, "10-18"),
        (18.000001, "18-30"),
        (30.0, "18-30"),
        (30.000001, "30-50"),
        (50.0, "30-50"),
        (3.000001, "3-6"),
    ],
)
def test_a_size_on_a_range_s_upper_edge_is_in_that_range_and_just_above_it_in_the_next(
    size: float, at: str
) -> None:
    # ISO 286 heads every size column "Above" and "Up to and including".
    assert lookup(shipped_table().table, "press_fit", mm(size)).range == at


def test_the_recorded_nominal_is_the_diameter_given_as_it_was_given() -> None:
    fit = lookup(shipped_table().table, "sliding", mm(6.0))
    assert fit.nominal == mm(6.0)


def test_a_size_of_exactly_three_millimetres_is_refused_as_the_standard_s_range_below() -> None:
    with pytest.raises(SizeOutsideTableError, match="up to and including 3 mm"):
        lookup(shipped_table().table, "sliding", mm(3.0))


@pytest.mark.parametrize("size", [50.000001, 51.0, 2.5, 0.0, -8.0, 1000.0])
def test_a_size_outside_the_table_is_refused_naming_what_the_table_holds(size: float) -> None:
    with pytest.raises(SizeOutsideTableError, match="above 3 mm up to and including 50 mm"):
        lookup(shipped_table().table, "locating_transition", mm(size))


@pytest.mark.parametrize("tag", ["", "press", "Press_fit", "press_fit ", "bearing_press_fit"])
def test_an_unknown_tag_is_refused_naming_the_vocabulary_and_never_defaulted(tag: str) -> None:
    with pytest.raises(UnknownTagError, match="screw_clearance, sliding") as raised:
        lookup(shipped_table().table, tag, mm(8.0))
    assert isinstance(raised.value, FitError)
    with pytest.raises(UnknownTagError):
        require_tag(tag)


def test_an_unknown_tag_is_refused_before_the_size_is_looked_at() -> None:
    # Both wrong: the tag is named first, so a bad tag is never hidden behind a bad size.
    with pytest.raises(UnknownTagError):
        lookup(shipped_table().table, "glued", mm(3.0))


def test_a_diameter_is_a_value_with_millimetres_and_a_bare_number_is_no_diameter() -> None:
    assert Millimetres.model_validate_json('{"value": 8, "unit": "mm"}').value == 8.0
    with pytest.raises(ValueError, match="unit"):
        Millimetres.model_validate_json('{"value": 8.0, "unit": "um"}')
    with pytest.raises(ValueError, match="should be an object"):
        Millimetres.model_validate_json("8.0")


def test_the_record_holds_the_hole_s_class_alone_as_the_drawing_writes_it() -> None:
    # The callout and the STEP file's limits and fits are the hole's: "H7", never "H7/p6".
    fit = lookup(shipped_table().table, "press_fit", mm(12.0))
    held = recorded_fit(fit)
    assert (held.designation, held.letter, held.grade) == ("H7", "H", "IT7")
    assert (held.upper.value, held.lower.value) == (18.0, 0.0)
    assert held.upper.unit == held.lower.unit == "um"
    clearance = recorded_fit(lookup(shipped_table().table, "screw_clearance", mm(3.4)))
    assert (clearance.designation, clearance.grade, clearance.upper.value) == ("H13", "IT13", 180.0)


@pytest.mark.parametrize(
    ("tag", "size", "tightest", "loosest"),
    [
        # H7/p6 at 3-6 mm: the hole's top (+12) is the shaft's bottom (+12): least interference 0.
        ("press_fit", 6.0, -20, 0),
        ("press_fit", 12.0, -29, 0),
        # At 18-30 mm: hole top +21, shaft bottom +22: least interference 1 um.
        ("press_fit", 25.0, -35, -1),
        ("sliding", 8.0, 5, 29),
        ("locating_clearance", 40.0, 0, 41),
        ("locating_transition", 8.0, -10, 14),
    ],
)
def test_a_fit_carries_its_computed_play_hole_minus_shaft_in_micrometres(
    tag: str, size: float, tightest: int, loosest: int
) -> None:
    fit = lookup(shipped_table().table, tag, mm(size))
    assert fit.play is not None
    assert fit.play.convention == PLAY_CONVENTION
    assert "positive is a clearance, negative an interference" in fit.play.convention
    assert (fit.play.tightest.value, fit.play.loosest.value) == (tightest, loosest)
    assert fit.play.tightest.unit == fit.play.loosest.unit == "um"


def test_the_press_fit_s_least_interference_is_zero_below_18_mm_and_not_above() -> None:
    table = shipped_table().table
    assert table.tags["press_fit"].reason.endswith(
        "An interference fit; the least interference can be zero in small sizes, see the "
        "computed values"
    )
    least = {}
    for at, size in INSIDE.items():
        play = lookup(table, "press_fit", mm(size)).play
        assert play is not None
        least[at] = -play.loosest.value
    assert least == {"3-6": 0, "6-10": 0, "10-18": 0, "18-30": 1, "30-50": 1}


@pytest.mark.parametrize("tag", sorted(SELECTS))
@pytest.mark.parametrize("at", sorted(INSIDE))
def test_the_computed_play_is_the_kind_of_fit_the_tag_says(tag: str, at: str) -> None:
    fit = lookup(shipped_table().table, tag, mm(INSIDE[at]))
    if fit.mate is None:
        assert fit.play is None
        return
    assert fit.play is not None
    tightest, loosest = fit.play.tightest.value, fit.play.loosest.value
    if fit.character == "clearance":
        assert 0 <= tightest <= loosest
    elif fit.character == "interference":
        assert tightest <= loosest <= 0
    else:
        assert tightest < 0 < loosest


def test_a_hole_the_role_declared_nothing_for_is_given_no_fit_declared_in_words() -> None:
    table = shipped_table().table
    declared = PartFits.model_validate_json(
        '{"kind": "part_fits", "schema": 1, "part": "plate", "holes": '
        '[{"hole": "h2", "diameter": {"value": 8.0, "unit": "mm"}, "tag": "sliding"}]}'
    )
    untagged = fit_of_hole(table, declared, "h1", mm(5.0))
    assert isinstance(untagged, NoFitDeclared)
    assert untagged.fit == NO_FIT == "no fit declared"
    assert untagged.model_dump(mode="json") == {"hole": "h1", "fit": "no fit declared"}
    tagged = fit_of_hole(table, declared, "h2", mm(8.0))
    assert not isinstance(tagged, NoFitDeclared)
    assert tagged.designation == "H7/g6"
    nothing = PartFits.model_validate_json(
        '{"kind": "part_fits", "schema": 1, "part": "plate", "holes": []}'
    )
    assert isinstance(fit_of_hole(table, nothing, "h2", mm(8.0)), NoFitDeclared)
