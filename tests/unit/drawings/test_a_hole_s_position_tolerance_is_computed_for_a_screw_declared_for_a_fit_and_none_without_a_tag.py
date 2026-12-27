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
    NO_FASTENER,
    NO_TOLERANCE,
    NOT_DECLARED,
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
        depth=_mm(1.5),
        kind="through",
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
        fastener_from="declared",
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


def test_the_show_part_s_three_m3_clearance_holes_get_0_4_mm_with_f_from_iso_273_medium() -> None:
    clearance = [given_for(_fit("screw_clearance", 3.4)) for _ in range(3)]
    assert [recorded(g) for g in clearance] == [_to_a(0.4)] * 3
    first = clearance[0]
    assert (first.fastener_from, first.thread, first.series) == ("iso273", "M3", "medium")
    assert (first.hole_smallest, first.fastener_largest) == (_mm(3.4), _mm(3.0))
    assert words(first) == (
        "position 0.4 mm diameter to datum A: T = H - F = 3.4 - 3 mm, H the hole's smallest size "
        "and F the nominal diameter of the M3 thread, whose ISO 273 medium series clearance hole "
        "this is (no fastener declared) (floating fastener case, ASME Y14.5-2009 Appendix B, B.3)"
    )


def test_the_show_part_s_locating_hole_takes_a_declared_value_or_says_none_was_declared() -> None:
    fit = _fit("locating_clearance", 4.0)
    assert fit.designation == "H7/h6"
    stated = given_for(fit, declared=_mm(0.05))
    assert (stated.basis, recorded(stated)) == ("declared", _to_a(0.05))
    assert words(stated) == f"position 0.05 mm diameter to datum A: {DECLARED}"
    unstated = given_for(fit)
    assert (unstated.basis, recorded(unstated)) == ("not_declared", None)
    assert words(unstated).startswith(f"{NOT_DECLARED}: ")


def test_a_declared_fastener_wins_over_the_iso_273_default() -> None:
    given = given_for(_fit("screw_clearance", 3.4), _screw(2.98))
    assert (given.tolerance, given.fastener_from, given.thread) == (_mm(0.42), "declared", None)
    assert "F the screw's largest diameter as declared" in words(given)


# --- ISO 273: the default screw diameter ---------------------------------------------------------

#: The table as read from ISO 273:1979's page (IS 1821:1987): thread, fine, medium, coarse (mm).
TRANSCRIBED = [
    (2, 2.2, 2.4, 2.6),
    (2.5, 2.7, 2.9, 3.1),
    (3, 3.2, 3.4, 3.6),
    (3.5, 3.7, 3.9, 4.2),
    (4, 4.3, 4.5, 4.8),
    (4.5, 4.8, 5, 5.3),
    (5, 5.3, 5.5, 5.8),
    (6, 6.4, 6.6, 7),
    (7, 7.4, 7.6, 8),
    (8, 8.4, 9, 10),
    (10, 10.5, 11, 12),
    (12, 13, 13.5, 14.5),
]


#: The rows held: a thread with a clearance hole of 3 mm or under is left out whole, since the
#: fit table starts above 3 mm and such a hole has no tolerance class here.
HELD = [row for row in TRANSCRIBED if min(row[1:]) > 3]


def test_the_iso_273_table_holds_the_threads_m3_to_m12_as_transcribed_in_millimetres() -> None:
    held = [
        (r.thread.value, r.fine.value, r.medium.value, r.coarse.value) for r in position.ISO_273
    ]
    assert held == HELD
    assert [row[0] for row in TRANSCRIBED if row not in HELD] == [2, 2.5]
    for row in position.ISO_273:
        assert {row.thread.unit, row.fine.unit, row.medium.unit, row.coarse.unit} == {"mm"}
        assert row.thread.value < row.fine.value < row.medium.value < row.coarse.value


def _unique_sizes() -> list[tuple[float, str, str]]:
    """Each size of one thread, but M3.5, M4.5 and M7, which are never taken from a size."""
    sizes: dict[float, list[tuple[str, str]]] = {}
    for thread, *holes in HELD:
        for series, size in zip(("fine", "medium", "coarse"), holes, strict=True):
            sizes.setdefault(size, []).append((f"M{thread:g}", series))
    return [
        (size, *found[0])
        for size, found in sizes.items()
        if len(found) == 1 and found[0][0] not in ("M3.5", "M4.5", "M7")
    ]


@pytest.mark.parametrize(("size", "thread", "series"), _unique_sizes())
def test_a_clearance_size_of_one_thread_takes_that_thread_s_nominal_as_f(
    size: float, thread: str, series: str
) -> None:
    given = given_for(_fit("screw_clearance", size))
    assert (given.basis, given.thread, given.series) == ("computed", thread, series)
    nominal = float(thread.removeprefix("M"))
    assert given.fastener_largest == _mm(nominal)
    assert given.tolerance == _mm(round(size - nominal, 3))


@pytest.mark.parametrize(
    ("size", "named"),
    [(4.8, "both M4 coarse and M4.5 fine"), (5.3, "both M4.5 coarse and M5 fine")],
)
def test_a_clearance_size_of_two_threads_gets_no_default_and_says_which(
    size: float, named: str
) -> None:
    given = given_for(_fit("screw_clearance", size))
    assert (given.basis, given.tolerance, recorded(given)) == ("not_declared", None, None)
    assert words(given) == f"{NO_FASTENER}: {size:g} mm is the ISO 273 clearance hole of {named}"


# 3.1 mm is M2.5's coarse hole in the standard: its row is not held, so it has no default.
@pytest.mark.parametrize("size", [3.1, 3.3, 4.0, 6.0, 15.0, 16.5])
def test_a_size_that_is_no_clearance_hole_of_m3_to_m12_gets_no_default(size: float) -> None:
    given = given_for(_fit("screw_clearance", size))
    assert (given.basis, given.tolerance) == ("not_declared", None)
    assert words(given) == (
        f"{NO_FASTENER}: {size:g} mm is the clearance hole of no thread in the ISO 273 rows "
        "M3 to M12 held here"
    )


def test_exactly_two_sizes_of_the_table_belong_to_two_threads() -> None:
    sizes = [size for _, *holes in TRANSCRIBED for size in holes]
    assert sorted({s for s in sizes if sizes.count(s) > 1}) == [4.8, 5.3]


# --- a located or fitted hole: declared --------------------------------------------------------


@pytest.mark.parametrize("tag", position.DECLARED_TAGS)
def test_a_fitted_hole_gets_the_value_the_designer_declares_and_the_sheet_says_so(tag: str) -> None:
    given = given_for(_fit(tag, 8.0), declared=_mm(0.02))
    assert (given.basis, given.tolerance, given.hole_smallest) == ("declared", _mm(0.02), None)
    assert words(given).endswith("the designer's stated value")


@pytest.mark.parametrize("tag", position.DECLARED_TAGS)
def test_a_fitted_hole_with_no_declared_value_has_none_and_the_sheet_says_so(tag: str) -> None:
    given = given_for(_fit(tag, 8.0))
    assert (given.basis, given.tolerance, recorded(given)) == ("not_declared", None, None)
    assert words(given) == (
        f"{NOT_DECLARED}: no general rule gives a {tag} hole's position tolerance"
    )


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
    ("fixed fastener", ("screw_clearance", 3.4), ("fixed", 3.0), None, "tapped part"),
    ("screw as large as the hole", ("screw_clearance", 3.4), ("floating", 3.4), None, "not under"),
    ("screw larger than the hole", ("screw_clearance", 3.4), ("floating", 3.5), None, "not under"),
    ("screw in fractions of a um", ("screw_clearance", 3.4), ("floating", 3.0004), None, "whole"),
    ("hole in fractions of a um", ("screw_clearance", 3.4004), ("floating", 3.0), None, "whole"),
    ("a value declared where computed", ("screw_clearance", 3.4), ("floating", 3.0), 0.1, "is"),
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


def test_a_screw_as_large_as_the_hole_is_refused_by_the_rule_s_own_sentence() -> None:
    # The boundary of the relation: a screw exactly as large as the hole's smallest size leaves
    # no tolerance. The rule says so in its own words, as the error a check turns into a line;
    # a zero tolerance refused only by the record's type would be another error, in pydantic's
    # words, which a check does not read. Both are value errors, so the row tells them apart.
    # The inputs are made before the call, so the value error held is the rule's alone.
    fit, screw = _fit("screw_clearance", 3.4), _screw(3.4)
    assert screw.diameter.value == fit.nominal.value + fit.hole.lower.value / 1000
    with pytest.raises(ValueError, match="not under") as refused:
        given_for(fit, screw)
    assert type(refused.value) is PositionToleranceError
    assert "leaves no position tolerance" in str(refused.value)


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
    assert judge(_hole(None), _fit("locating_clearance", 4.0)) == []
    assert judge(_hole(None), _fit("screw_clearance", 4.8)) == []
    assert judge(_hole(_to_a(0.4)), fit) == []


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
            f"hole h1 carries a position tolerance, and the rule gives none: {NO_TOLERANCE}",
        ),
    ],
    ids=["another value", "none where one is given", "one where none is given"],
)
def test_a_recorded_tolerance_other_than_the_rule_s_is_named(
    held: PositionTolerance | None, fit: Any, said: str
) -> None:
    screw = None if fit is None else _screw(3.0)
    assert judge(_hole(held), None if fit is None else _fit(*fit), screw) == [said]


def test_a_tolerance_where_nothing_was_declared_and_nothing_defaults_is_named() -> None:
    problems = judge(_hole(_to_a(0.4)), _fit("screw_clearance", 4.8))
    assert problems == [
        f"hole h1 carries a position tolerance, and the rule gives none: {NO_FASTENER}: 4.8 mm "
        "is the ISO 273 clearance hole of both M4 coarse and M4.5 fine"
    ]


def test_a_declaration_the_rule_refuses_is_a_problem_and_never_raises() -> None:
    problems = judge(_hole(_to_a(0.4)), _fit("screw_clearance", 3.4), _screw(3.0, "fixed"))
    assert len(problems) == 1
    assert problems[0].startswith("hole h1's position tolerance: ")
    assert "tapped part" in problems[0]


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
        "ISO 273",
        "the rule's choice, not a sourced bound",
        "the sheet says so",
    ):
        assert words_said in position.LIMIT


def test_the_rule_says_which_threads_it_serves_and_that_every_series_is_drawn_h13() -> None:
    assert "threads M3 to M12" in position.LIMIT and "M2 to M12" not in position.LIMIT
    assert "The standard's rows for M2 and M2.5 are left out" in position.LIMIT
    assert "a hole of 3 mm or under is outside this version's fit table" in position.LIMIT
    # ISO 273 names H12 for the fine series and H14 for the coarse, for information only.
    assert "Every screw's clearance hole is given the class H13" in position.LIMIT
    assert "for its fine series it names H12 and for its coarse H14" in position.LIMIT
    assert "the computed position tolerance is the same" in position.LIMIT
    # A screw's hole of 3 mm or under is refused by the fit table, whatever its series.
    with pytest.raises(fits.FitError, match="outside the fit table"):
        fits.lookup(fits.shipped_table().table, "screw_clearance", _mm(2.9))
    for series_hole in (3.2, 3.4, 3.6):
        found = fits.lookup(fits.shipped_table().table, "screw_clearance", _mm(series_hole))
        assert found.hole.tolerance_class == "H13"
