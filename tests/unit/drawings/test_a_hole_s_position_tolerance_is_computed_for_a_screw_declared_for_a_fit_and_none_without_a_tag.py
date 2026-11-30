"""A hole's position tolerance comes from its functional tag, and nothing is defaulted.

It is computed for a screw's clearance hole, the designer's for a fitted hole, and none for a
hole with no functional tag. A screw's clearance hole gets T = H - F (the floating fastener
case of ASME Y14.5-2009, Appendix B, B.3): H the hole's smallest size, its nominal plus the fit
table's lower deviation, and F the screw's largest diameter as the role declares it. A located
or fitted hole gets the value the role declares, and the sheet says it is the designer's. Every
refusal is said in words, and every value is a ``{value, unit}`` pair in whole micrometres.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from physgate.build.drawings import fits, position
from physgate.build.drawings.position import (
    DECLARED,
    NO_TOLERANCE,
    Fastener,
    Given,
    PositionToleranceError,
    given_for,
    judge,
    recorded,
    words,
)
from physgate.build.drawings.record import (
    Direction,
    Hole,
    HolePosition,
    Millimetres,
    PositionTolerance,
    Positive,
)

TABLE = fits.shipped_table().table


def _mm(value: float) -> Positive:
    return Positive(value=value, unit="mm")


def _fit(tag: str, diameter: float) -> fits.Fit:
    return fits.lookup(TABLE, tag, _mm(diameter))


def _screw(diameter: float, case: Any = "floating") -> Fastener:
    return Fastener(diameter=_mm(diameter), case=case)


def _hole(tolerance: PositionTolerance | None, hole_id: str = "h1") -> Hole:
    return Hole(
        id=hole_id,
        diameter=_mm(3.4),
        position=HolePosition(
            u=Millimetres(value=4.5, unit="mm"), v=Millimetres(value=3.5, unit="mm")
        ),
        axis=Direction(value=(0.0, 0.0, 1.0), unit="1"),
        tag=None,
        fit=None,
        position_tolerance=tolerance,
    )


def _to_a(value: float) -> PositionTolerance:
    return PositionTolerance(tolerance=_mm(value), zone="cylindrical", datums=("A",))


# --- the tags ---------------------------------------------------------------------------------


def test_every_functional_tag_has_exactly_one_rule_for_its_position_tolerance() -> None:
    computed, declared = set(position.COMPUTED_TAGS), set(position.DECLARED_TAGS)
    assert not computed & declared
    assert computed | declared == set(fits.TAGS)
    assert position.COMPUTED_TAGS == ("screw_clearance",)


# --- a screw's clearance hole: computed -------------------------------------------------------


def test_a_screw_clearance_hole_gets_its_smallest_size_less_the_screw_s_largest_diameter() -> None:
    given = given_for(_fit("screw_clearance", 3.4), _screw(3.0))
    assert given == Given(
        tag="screw_clearance",
        basis="computed",
        tolerance=_mm(0.4),
        hole_smallest=_mm(3.4),
        fastener_largest=_mm(3.0),
    )
    assert given.tolerance is not None
    assert given.tolerance.value == 0.4


@pytest.mark.parametrize(
    ("hole", "screw", "tolerance"),
    [(3.4, 3.0, 0.4), (3.4, 2.98, 0.42), (5.5, 5.0, 0.5), (6.6, 6.0, 0.6), (9.0, 8.0, 1.0)],
)
def test_the_computed_value_is_the_exact_difference_in_whole_micrometres(
    hole: float, screw: float, tolerance: float
) -> None:
    given = given_for(_fit("screw_clearance", hole), _screw(screw))
    assert given.tolerance == _mm(tolerance)


def test_the_hole_s_smallest_size_is_its_nominal_plus_the_table_s_lower_deviation() -> None:
    fit = _fit("screw_clearance", 3.4)
    assert fit.hole.tolerance_class == "H13"
    assert fit.hole.lower == fits.Micrometres(value=0, unit="um")
    raised = fit.model_copy(
        update={
            "hole": fit.hole.model_copy(update={"lower": fits.Micrometres(value=10, unit="um")})
        }
    )
    given = given_for(raised, _screw(3.0))
    assert given.hole_smallest == _mm(3.41)
    assert given.tolerance == _mm(0.41)


def test_the_show_part_s_three_m3_clearance_holes_and_its_locating_hole() -> None:
    clearance = [given_for(_fit("screw_clearance", 3.4), _screw(3.0)) for _ in range(3)]
    locating = given_for(_fit("locating_clearance", 4.0), declared=_mm(0.05))
    assert [recorded(g) for g in clearance] == [_to_a(0.4)] * 3
    assert recorded(locating) == _to_a(0.05)
    assert locating.basis == "declared"
    assert _fit("locating_clearance", 4.0).designation == "H7/h6"
    assert words(locating) == f"position 0.05 mm diameter to datum A: {DECLARED}"
    assert words(clearance[0]) == (
        "position 0.4 mm diameter to datum A: T = H - F = 3.4 - 3 mm, H the hole's smallest size "
        "and F the screw's largest diameter as declared (floating fastener case, ASME Y14.5-2009 "
        "Appendix B, B.3)"
    )


# --- a located or fitted hole: declared --------------------------------------------------------


@pytest.mark.parametrize("tag", position.DECLARED_TAGS)
def test_a_fitted_hole_gets_the_value_the_designer_declares_and_the_sheet_says_so(tag: str) -> None:
    given = given_for(_fit(tag, 8.0), declared=_mm(0.02))
    assert (given.basis, given.tolerance, given.hole_smallest) == ("declared", _mm(0.02), None)
    assert words(given).endswith("the designer's stated value")


@pytest.mark.parametrize("tag", position.DECLARED_TAGS)
@pytest.mark.parametrize("diameter", [4.0, 8.0, 12.0, 25.0, 40.0])
def test_a_fit_leaves_the_fastener_relation_almost_nothing_so_no_value_is_computed(
    tag: str, diameter: float
) -> None:
    play = _fit(tag, diameter).play
    assert play is not None
    least = play.tightest.value  # hole at its smallest minus the mate at its largest: H - F
    if tag == "locating_clearance":
        assert least == 0
    elif tag == "sliding":
        assert 0 < least <= 9
    else:
        assert least < 0


# --- a hole with no tag: none ----------------------------------------------------------------


def test_a_hole_with_no_tag_gets_no_position_tolerance_and_the_sheet_says_so() -> None:
    given = given_for(None)
    assert (given.basis, given.tolerance, recorded(given)) == ("none", None, None)
    assert words(given) == NO_TOLERANCE


# --- refusals ---------------------------------------------------------------------------------

REFUSED: list[tuple[str, Any, Any, Any, str]] = [
    ("no fastener", ("screw_clearance", 3.4), None, None, "declared no fastener"),
    ("fixed fastener", ("screw_clearance", 3.4), ("fixed", 3.0), None, "tapped part"),
    ("screw as large as the hole", ("screw_clearance", 3.4), ("floating", 3.4), None, "not under"),
    ("screw larger than the hole", ("screw_clearance", 3.4), ("floating", 3.5), None, "not under"),
    ("screw in fractions of a um", ("screw_clearance", 3.4), ("floating", 3.0004), None, "whole"),
    ("hole in fractions of a um", ("screw_clearance", 3.4004), ("floating", 3.0), None, "whole"),
    ("a value declared where computed", ("screw_clearance", 3.4), ("floating", 3.0), 0.1, "is"),
    ("no value for a fitted hole", ("locating_clearance", 4.0), None, None, "designer states"),
    ("a fastener on a fitted hole", ("press_fit", 4.0), ("floating", 3.0), 0.05, "unread"),
    ("a value in fractions of a um", ("sliding", 4.0), None, 0.0505, "whole"),
    ("a value under one um", ("sliding", 4.0), None, 4e-10, "under one micrometre"),
    ("a screw under one um", ("screw_clearance", 3.4), ("floating", 4e-10), None, "under one"),
    ("a value for an untagged hole", None, None, 0.05, "no functional tag"),
    ("a fastener for an untagged hole", None, ("floating", 3.0), None, "no functional tag"),
]


@pytest.mark.parametrize(
    ("fit", "fastener", "declared", "said"),
    [row[1:] for row in REFUSED],
    ids=[row[0] for row in REFUSED],
)
def test_each_declaration_the_rule_cannot_give_a_value_from_is_refused_in_words(
    fit: Any, fastener: Any, declared: Any, said: str
) -> None:
    held_fit = None if fit is None else _fit(*fit)
    screw = None if fastener is None else _screw(fastener[1], fastener[0])
    value = None if declared is None else _mm(declared)
    with pytest.raises(PositionToleranceError, match=said):
        given_for(held_fit, screw, value)


def test_a_tag_the_rule_does_not_know_is_refused() -> None:
    unknown = _fit("sliding", 4.0).model_copy(update={"tag": "bearing_seat"})
    with pytest.raises(PositionToleranceError, match="no rule"):
        given_for(unknown, declared=_mm(0.02))


# --- units ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fastener",
    [
        {"diameter": 3.0, "case": "floating"},
        {"diameter": {"value": 3.0, "unit": "in"}, "case": "floating"},
        {"diameter": {"value": 0, "unit": "mm"}, "case": "floating"},
        {"diameter": {"value": -3.0, "unit": "mm"}, "case": "floating"},
        {"diameter": {"value": 3.0, "unit": "mm"}},
        {"diameter": {"value": 3.0, "unit": "mm"}, "case": "tapped"},
        {"diameter": {"value": 3.0, "unit": "mm"}, "case": "floating", "grade": "8.8"},
    ],
    ids=["bare", "inches", "zero", "negative", "no case", "unknown case", "unknown field"],
)
def test_a_fastener_is_a_diameter_with_its_unit_and_a_case_and_nothing_else(
    fastener: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        Fastener.model_validate(fastener)


def test_every_value_the_rule_gives_is_in_millimetres() -> None:
    given = given_for(_fit("screw_clearance", 3.4), _screw(3.0))
    for held in (given.tolerance, given.hole_smallest, given.fastener_largest):
        assert held is not None
        assert held.unit == "mm"


# --- the record's tolerance against the rule's -----------------------------------------------


def test_a_recorded_tolerance_equal_to_the_rule_s_has_no_problem() -> None:
    fit = _fit("screw_clearance", 3.4)
    assert judge(_hole(_to_a(0.4)), fit, _screw(3.0)) == []
    assert judge(_hole(None), None) == []


@pytest.mark.parametrize(
    ("held", "fit", "said"),
    [
        (
            _to_a(0.2),
            ("screw_clearance", 3.4),
            "hole h1's position tolerance is 0.2 mm, cylindrical, to A, and the rule gives "
            "0.4 mm, cylindrical, to A",
        ),
        (
            None,
            ("screw_clearance", 3.4),
            "hole h1 carries no position tolerance, and the rule gives 0.4 mm",
        ),
        (
            _to_a(0.4),
            None,
            "hole h1 carries a position tolerance, and it has no functional tag",
        ),
    ],
    ids=["another value", "none where one is given", "one where none is given"],
)
def test_a_recorded_tolerance_other_than_the_rule_s_is_named(
    held: PositionTolerance | None, fit: Any, said: str
) -> None:
    screw = None if fit is None else _screw(3.0)
    assert judge(_hole(held), None if fit is None else _fit(*fit), screw) == [said]


def test_a_declaration_the_rule_refuses_is_a_problem_and_never_raises() -> None:
    problems = judge(_hole(_to_a(0.4)), _fit("screw_clearance", 3.4))
    assert len(problems) == 1
    assert problems[0].startswith("hole h1's position tolerance: ")
    assert "declared no fastener" in problems[0]


def test_the_stated_limit_names_the_datum_the_modifier_the_source_and_what_is_declared() -> None:
    for words_said in (
        "datum A alone",
        "no material condition modifier",
        "not the pattern's place from the part's edges",
        "basic dimensions",
        "leaves no margin",
        "the rule's own reasoning, not the source's words",
        "T = H - F",
        "B.3",
        "the tapped part's own position tolerance",
        "the designer's stated value",
        "no position tolerance",
        "no ISO statement of either was opened",
        "4.19",
    ):
        assert words_said in position.LIMIT
