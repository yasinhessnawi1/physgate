"""The value of each hole's position tolerance, by its functional tag; nothing is guessed.

Computed for a screw's clearance hole, the designer's for a fitted hole, none for a hole with no
functional tag. A drawing's hole carries a position tolerance to datum A with a cylindrical
zone (ARCH-110). Its value is never recalled, and defaulted only from a sourced table. What
gives it depends on the hole's functional tag, which the role declares in ``<part>.fits.json``
(:mod:`.fits`):

- **a screw's clearance hole** (``screw_clearance``): the value is computed by the floating
  fastener relation of ASME Y14.5-2009, Nonmandatory Appendix B, "Formulas for positional
  tolerancing", B.3: ``T = H - F``, where ``H`` is the clearance hole's smallest diameter (its
  maximum material limit, B.2.1.3), ``F`` the fastener's largest diameter (its maximum material
  limit, B.2.1.2) and ``T`` the position tolerance's diameter (B.2.1.5). B.3 applies where all the
  parts have clearance holes for the fastener (a screw and a nut), and lets "any number of parts
  with different hole sizes and positional tolerances" be mated "provided the formula ... is
  applied to each part individually", so the value needs no number of the mating part; that the
  case is floating at all (every part has a clearance hole) is the role's statement, carried by
  the declared case. ``H`` is the hole's nominal size plus the lower deviation the fit table gives
  its class (H13's is zero, so ``H`` is the nominal). ``F`` is the role's declared fastener where
  it declares one; where it declares none, ``F`` is the nominal diameter of the thread whose
  clearance hole the hole's nominal size is in ISO 273 (fine, medium or coarse series, threads
  M3 to M12 as transcribed in :data:`ISO_273`), and the case is taken as floating. A size that is
  the clearance hole of no thread there, or of two, gets no default and no position tolerance,
  and the sheet says "fastener not declared, no position tolerance"; a default is never guessed.
  Nor is one taken for M3.5, M4.5 and M7 (:data:`NEVER_TAKEN`), which are seldom used: a hole of
  their size is as likely another screw's, and a tolerance for the wrong screw does not line the
  parts up. Versions 1 and 2 of the generator took those too, and a drawing they made is held to
  what they gave (``version``).
  A thread's nominal diameter as the screw's largest is the rule's choice, not a sourced bound.
  The relation
  gives a "no interference, no clearance" fit at the maximum material limits (B.1): the value
  leaves no margin, and B.1 asks that "additional geometric conditions" be considered.
  The fixed fastener case (a screw held in a tapped hole) is refused: its relations, B.4 with a
  projected tolerance zone on the tapped hole and B.5 without one, share the clearance between
  the clearance hole and the tapped part's own position tolerance (and, in B.5, the minimum
  depth of engagement D and the maximum projection P as well), which this part's declaration
  does not carry.
- **a located or fitted hole** (``sliding``, ``locating_clearance``, ``locating_transition``,
  ``press_fit``): no general rule gives the value. Where the mating part holds a pin in such a hole,
  B.4 names "holes for tight fitting members, such as dowels" (and B.5 "tapped or tight-fitting
  holes") among the fixed members, and their relations share out a clearance hole's clearance; a
  fitted hole has almost none of its own to share (the table's H7 with h6 leaves exactly none at the
  maximum material limits, with k6 or p6 less than none, with g6 4 to 9 micrometres), and where it
  must be held is set by what it locates. So the value is the designer's, declared in the role's
  file, and the rule only requires it to be positive and a whole number of micrometres; the sheet
  says it is the designer's stated value. Where none is declared the hole has none, and the sheet
  says "position tolerance not declared". That no general rule gives it is this module's reading
  of the appendix, not a sentence of it.
- **a hole with no functional tag** gets no position tolerance, and the sheet says so.

All values are taken and given as ``{value, unit}`` pairs, and computed in whole micrometres, so
a computed tolerance is the exact difference of the two sizes and never a float's remainder.

The rule is kernel-free and imports nothing of :mod:`.fits` at run time, so :mod:`.fits` may
import :class:`Fastener` for its declaration of a hole.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from physgate.build.drawings.record import (
    GENERATOR_VERSION_UNDECLARED,
    Hole,
    Millimetres,
    PositionTolerance,
    Positive,
)

if TYPE_CHECKING:
    from physgate.build.drawings.fits import Fit

#: The tag whose hole's value is computed from the hole's and the screw's sizes.
COMPUTED_TAGS: tuple[str, ...] = ("screw_clearance",)
#: The tags whose hole's value the designer declares: no general rule gives one.
DECLARED_TAGS: tuple[str, ...] = (
    "sliding",
    "locating_clearance",
    "locating_transition",
    "press_fit",
)
#: The datum every position tolerance refers to, and its zone's form.
DATUMS: tuple[Literal["A"], ...] = ("A",)
ZONE: Literal["cylindrical"] = "cylindrical"

#: Where the relation for a screw's clearance hole comes from.
SOURCE = (
    "ASME Y14.5-2009, Dimensioning and Tolerancing, Nonmandatory Appendix B, Formulas for "
    "Positional Tolerancing, B.2 and B.3 (floating fastener case), p. 191"
)
#: A freely published text that reproduces the relation, from the standard's 1994 edition (it
#: writes "MMB limit" where the standard writes "MMC limit"; its formulas are the standard's).
REPRODUCED_IN = (
    "H. Gibson, Calculating Locational Tolerances, 2022-05-17, section 4.4, Calculations from "
    "ASME Y14.5M-1994 Appendix B, http://home.eol.ca/~hgibson/tolerances.pdf, accessed 2026-11-30"
)
#: The relation, in the source's symbols.
RELATION = "T = H - F"
#: What the sheet says of a value the designer declared.
DECLARED = "the designer's stated value"
#: What the sheet says of a hole with no functional tag.
NO_TOLERANCE = "no position tolerance: the hole has no functional tag"
#: What the sheet says of a screw's clearance hole with no fastener and no ISO 273 default.
NO_FASTENER = "fastener not declared, no position tolerance"
#: What the sheet says of a fitted hole whose position tolerance the role did not declare.
NOT_DECLARED = "position tolerance not declared"
#: Where the default screw diameters come from.
ISO_273_SOURCE = (
    "ISO 273:1979, Fasteners - Clearance holes for bolts and screws, clause 2, the table of "
    "clearance holes d_h by thread diameter d and series (fine, medium, coarse), rows d = 3 to "
    "12 mm; as adopted, identical, in IS 1821:1987, Bureau of Indian Standards, "
    "https://law.resource.org/pub/in/bis/S01/is.1821.1987.pdf, accessed 2026-11-30"
)
#: The threads that are never taken from a hole's size, by their nominal diameter in millimetres.
NEVER_TAKEN: tuple[float, ...] = (3.5, 4.5, 7)
#: The versions of the generator that took them: a drawing one of them made is held to that.
TOOK_EVERY_THREAD: tuple[str, ...] = ("1", "2")
#: What this rule claims, and what it does not.
LIMIT = (
    "Each hole's position tolerance refers to datum A alone, with a cylindrical zone and no "
    "material condition modifier: it holds each hole's axis square to A and, with the holes' "
    "positions given as basic dimensions, the holes to one another as one pattern (a "
    "simultaneous requirement, ASME Y14.5-2009, 4.19), but not the "
    "pattern's place from the part's edges. For a screw's clearance hole the value is computed "
    "by the floating fastener relation T = H - F of ASME Y14.5-2009, Nonmandatory Appendix B, "
    "B.3, from the hole's smallest size in the fit table and the screw's largest diameter: the "
    "role's declared fastener, or, where it declares none, the nominal diameter of the thread "
    "whose ISO 273 clearance hole (fine, medium or coarse series, threads M3 to M12) the hole's "
    "nominal size is, with the screw taken to pass through clearance holes in every part. M3.5, "
    "M4.5 and M7 are never taken so: they are seldom used, and a hole of their size with no "
    "fastener declared gets no position tolerance and says so (a drawing made by version 1 or 2 "
    "took them, and is held to that). The "
    "standard's rows for M2 and M2.5 are left out: a hole of 3 mm or under is outside this "
    "version's fit table, so no drawing is made of a part that declares one a screw's hole. "
    "Every screw's clearance hole is given the class H13, which ISO 273 names for its medium "
    "series; for its fine series it names H12 and for its coarse H14, for information only, "
    "and this version's fit table holds neither, so a fine hole is drawn with a wider and a "
    "coarse one with a narrower size zone than the standard suggests. The lower limit is the "
    "nominal size in all three, so the computed position tolerance is the same. A "
    "thread's nominal diameter as the screw's largest is the rule's choice, not a sourced bound; "
    "a size that is the clearance hole of no thread in that table, or of two, gets no position "
    "tolerance and says so. The relation gives a no-interference, no-clearance fit "
    "at both parts' maximum material limits, so the value leaves no margin, and other geometric "
    "conditions are not considered. Applied with no modifier, the value holds the hole to it at "
    "every size it may be made, which is stricter than at maximum material, never looser: this "
    "is the rule's own reasoning, not the source's words. A screw held in a tapped hole is "
    "refused, since the appendix's fixed fastener relations need the tapped part's own position "
    "tolerance, which this part's declaration does not carry. For a located or fitted hole the "
    "value is the designer's stated value: no general rule gives it, by this rule's reading of the "
    "appendix; the rule checks only that it is positive and a whole number of micrometres, and "
    "where none is declared the hole has none and the sheet says so. A hole with no functional "
    "tag has no position tolerance. The relation is from "
    "an ASME appendix that is not mandatory and the one-pattern reading from the ASME standard, "
    "while the fits are ISO 286 and the clearance holes ISO 273; no ISO statement of either "
    "was opened."
)


class PositionToleranceError(ValueError):
    """A hole's position tolerance cannot be given from what the role declared."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class Fastener(_Frozen):
    """The screw through a clearance hole, as the role declares it beside the hole's tag.

    ``diameter`` is the screw's largest diameter (its maximum material limit, ASME Y14.5-2009
    Appendix B, B.2.1.2). ``case`` is how it is held: ``floating`` where every part it passes
    through has a clearance hole for it (a screw and a nut, B.3), ``fixed`` where it is held in a
    tapped hole of the mating part (B.4), which this rule refuses.
    """

    diameter: Positive
    case: Literal["floating", "fixed"]


Series = Literal["fine", "medium", "coarse"]
#: The three series of ISO 273, in the table's order.
SERIES: tuple[Series, ...] = ("fine", "medium", "coarse")


class ClearanceRow(_Frozen):
    """One row of ISO 273's table: a thread diameter and its clearance hole in each series."""

    thread: Positive
    fine: Positive
    medium: Positive
    coarse: Positive

    def hole(self, series: Series) -> Positive:
        """The clearance hole of this thread in ``series``."""
        return {"fine": self.fine, "medium": self.medium, "coarse": self.coarse}[series]


def _row(thread: float, fine: float, medium: float, coarse: float) -> ClearanceRow:
    return ClearanceRow(
        thread=Positive(value=thread, unit="mm"),
        fine=Positive(value=fine, unit="mm"),
        medium=Positive(value=medium, unit="mm"),
        coarse=Positive(value=coarse, unit="mm"),
    )


#: ISO 273's clearance holes for the threads M3 to M12 (:data:`ISO_273_SOURCE`), transcribed
#: from the table's page and read again by a second reader. Sizes of other threads are not here,
#: so a hole of their size gets no default. The standard's rows for M2 (2.2, 2.4, 2.6 mm) and
#: M2.5 (2.7, 2.9, 3.1 mm) are left out on purpose: the fit table starts above 3 mm, so a
#: screw's hole of 3 mm or under has no tolerance class here and its part is refused whole.
#: Five of those six sizes could never be reached, and a row kept for its one size above 3 mm
#: would read as if the thread were served.
ISO_273: tuple[ClearanceRow, ...] = (
    _row(3, 3.2, 3.4, 3.6),
    _row(3.5, 3.7, 3.9, 4.2),
    _row(4, 4.3, 4.5, 4.8),
    _row(4.5, 4.8, 5, 5.3),
    _row(5, 5.3, 5.5, 5.8),
    _row(6, 6.4, 6.6, 7),
    _row(7, 7.4, 7.6, 8),
    _row(8, 8.4, 9, 10),
    _row(10, 10.5, 11, 12),
    _row(12, 13, 13.5, 14.5),
)


def never_taken(row: ClearanceRow) -> bool:
    """Whether the thread of ``row`` is one that is not taken from a hole's size."""
    return row.thread.value in NEVER_TAKEN


def thread_name(row: ClearanceRow) -> str:
    """The thread as a drawing names it: ``M3``, ``M2.5``."""
    return f"M{row.thread.value:g}"


Basis = Literal["computed", "declared", "not_declared", "none"]


class Given(_Frozen):
    """A hole's position tolerance as the rule gives it, and what it was given from.

    ``tolerance`` is null for a hole with no functional tag (``none``) and for one whose value
    was not declared and has no default (``not_declared``, with ``note`` saying why). For a
    computed value, ``hole_smallest`` (H) and ``fastener_largest`` (F) are the two sizes it is
    the difference of, and ``fastener_from`` says whether F was declared or is ISO 273's thread,
    named by ``thread`` and ``series``.
    """

    tag: str | None
    basis: Basis
    tolerance: Positive | None
    hole_smallest: Positive | None = None
    fastener_largest: Positive | None = None
    fastener_from: Literal["declared", "iso273"] | None = None
    thread: str | None = None
    series: Series | None = None
    note: str | None = None


def _micrometres(length: float, what: str) -> int:
    """``length`` in millimetres as whole micrometres: a whole number, and at least one."""
    scaled = length * 1000
    whole = round(scaled)
    if abs(scaled - whole) > 1e-6:
        msg = f"{what} of {length!r} mm is not a whole number of micrometres"
        raise PositionToleranceError(msg)
    if whole < 1:
        msg = f"{what} of {length!r} mm is under one micrometre"
        raise PositionToleranceError(msg)
    return whole


def _mm(micrometres: int) -> Positive:
    return Positive(value=micrometres / 1000, unit="mm")


def iso273_matches(nominal: Positive | Millimetres) -> list[tuple[ClearanceRow, Series]]:
    """Every thread and series of :data:`ISO_273` whose clearance hole is ``nominal``, exactly."""
    size = _micrometres(nominal.value, "the hole's nominal size")
    return [
        (row, series)
        for row in ISO_273
        for series in SERIES
        if _micrometres(row.hole(series).value, "a clearance hole of the table") == size
    ]


def left_open(tag: str, nominal: Positive | Millimetres, fastener: Fastener | None) -> bool:
    """Whether a hole is one versions 1 and 2 guessed a seldom used screw for, and none is now.

    A screw's clearance hole with no screw declared, whose size is the clearance hole of exactly
    one thread and that one of :data:`NEVER_TAKEN`.
    """
    if tag not in COMPUTED_TAGS or fastener is not None:
        return False
    found = iso273_matches(nominal)
    return len(found) == 1 and never_taken(found[0][0])


def _not_declared(fit: Fit, note: str) -> Given:
    return Given(tag=fit.tag, basis="not_declared", tolerance=None, note=note)


def _computed(
    fit: Fit, fastener: Fastener | None, declared: Positive | None, version: str
) -> Given:
    if declared is not None:
        msg = (
            f"a {fit.tag} hole's position tolerance is computed by {RELATION}, and the role "
            f"declared one of {declared.value!r} mm: a declared value is refused, not used"
        )
        raise PositionToleranceError(msg)
    hole = _micrometres(fit.nominal.value, "the hole's nominal size") + fit.hole.lower.value
    if fastener is None:
        found = iso273_matches(fit.nominal)
        size = f"{fit.nominal.value:g} mm"
        if not found:
            return _not_declared(
                fit,
                f"{size} is the clearance hole of no thread in the ISO 273 rows M3 to M12 "
                "held here",
            )
        if len(found) > 1:
            named = " and ".join(f"{thread_name(row)} {series}" for row, series in found)
            return _not_declared(fit, f"{size} is the ISO 273 clearance hole of both {named}")
        row, series = found[0]
        if never_taken(row) and version not in TOOK_EVERY_THREAD:
            return _not_declared(
                fit,
                f"{size} is the ISO 273 {series} clearance hole of {thread_name(row)}, a thread "
                "that is not taken from a hole's size",
            )
        screw = _micrometres(row.thread.value, "the thread's nominal diameter")
        return Given(
            tag=fit.tag,
            basis="computed",
            tolerance=_mm(hole - screw),
            hole_smallest=_mm(hole),
            fastener_largest=_mm(screw),
            fastener_from="iso273",
            thread=thread_name(row),
            series=series,
        )
    if fastener.case != "floating":
        msg = (
            f"a screw held in a tapped hole (the {fastener.case} fastener case) is refused: its "
            "relations share the clearance with the tapped part's own position tolerance, which "
            "this part's declaration does not carry"
        )
        raise PositionToleranceError(msg)
    screw = _micrometres(fastener.diameter.value, "the screw's largest diameter")
    if screw >= hole:
        msg = (
            f"the screw's largest diameter of {screw / 1000:g} mm is not under the hole's "
            f"smallest size of {hole / 1000:g} mm, so {RELATION} leaves no position tolerance"
        )
        raise PositionToleranceError(msg)
    return Given(
        tag=fit.tag,
        basis="computed",
        tolerance=_mm(hole - screw),
        hole_smallest=_mm(hole),
        fastener_largest=_mm(screw),
        fastener_from="declared",
    )


def _declared(fit: Fit, fastener: Fastener | None, declared: Positive | None) -> Given:
    if fastener is not None:
        msg = (
            f"a {fit.tag} hole's position tolerance is not computed from a fastener, and the "
            "role declared one: it is refused rather than left unread"
        )
        raise PositionToleranceError(msg)
    if declared is None:
        return _not_declared(fit, f"no general rule gives a {fit.tag} hole's position tolerance")
    _micrometres(declared.value, "the declared position tolerance")
    return Given(tag=fit.tag, basis="declared", tolerance=declared)


def given_for(
    fit: Fit | None,
    fastener: Fastener | None = None,
    declared: Positive | None = None,
    *,
    version: str = GENERATOR_VERSION_UNDECLARED,
) -> Given:
    """The position tolerance of a hole with ``fit``, from what the role declared beside its tag.

    ``fit`` is the fit table's lookup for the hole's declared tag and nominal size
    (:func:`.fits.lookup`), or None for a hole no declaration names. ``fastener`` and
    ``declared`` are the declaration's ``fastener`` and ``position_tolerance``, each optional.
    A value that is not declared and has no default is no error: the hole gets none, said so.
    ``version`` is the generator's whose rule is asked for: the present one where none is named,
    and a drawing's own where one is checked.

    Raises:
        PositionToleranceError: the declaration cannot give a value: a fixed fastener, a screw
            not under the hole, a value declared where one is computed, a fastener on a fitted
            hole, a size that is not a whole number of micrometres or is under one, anything
            declared for an untagged hole, or a tag the rule does not know.
    """
    if fit is None:
        if fastener is not None or declared is not None:
            msg = "a hole with no functional tag has no position tolerance, and one was declared"
            raise PositionToleranceError(msg)
        return Given(tag=None, basis="none", tolerance=None)
    if fit.tag in COMPUTED_TAGS:
        return _computed(fit, fastener, declared, version)
    if fit.tag in DECLARED_TAGS:
        return _declared(fit, fastener, declared)
    msg = f"the tag {fit.tag!r} has no rule for its position tolerance"
    raise PositionToleranceError(msg)


def recorded(given: Given) -> PositionTolerance | None:
    """The record's position tolerance for ``given``: its value, to datum A, cylindrical."""
    if given.tolerance is None:
        return None
    return PositionTolerance(tolerance=given.tolerance, zone=ZONE, datums=DATUMS)


def words(given: Given) -> str:
    """What the sheet writes of a hole's position tolerance: its value and where it came from."""
    if given.basis == "none":
        return NO_TOLERANCE
    if given.tolerance is None:
        said = NO_FASTENER if given.tag in COMPUTED_TAGS else NOT_DECLARED
        return said if given.note is None else f"{said}: {given.note}"
    value = f"position {given.tolerance.value:g} mm diameter to datum {', '.join(DATUMS)}"
    if given.hole_smallest is None or given.fastener_largest is None:
        return f"{value}: {DECLARED}"
    if given.fastener_from == "iso273":
        screw = (
            f"F the nominal diameter of the {given.thread} thread, whose ISO 273 {given.series} "
            "series clearance hole this is (no fastener declared)"
        )
    else:
        screw = "F the screw's largest diameter as declared"
    return (
        f"{value}: {RELATION} = {given.hole_smallest.value:g} - "
        f"{given.fastener_largest.value:g} mm, H the hole's smallest size and {screw} (floating "
        "fastener case, ASME Y14.5-2009 Appendix B, B.3)"
    )


def judge(
    hole: Hole,
    fit: Fit | None,
    fastener: Fastener | None = None,
    declared: Positive | None = None,
    *,
    version: str = GENERATOR_VERSION_UNDECLARED,
) -> list[str]:
    """The problems with ``hole``'s recorded position tolerance against the rule's; none if equal.

    Never raises for a bad drawing or declaration: each problem is said in words. A hole the rule
    gives no value (no tag, or nothing declared and no default) passes when it carries none. The
    rule is the one of the generator's ``version`` that made the drawing.
    """
    try:
        given = given_for(fit, fastener, declared, version=version)
    except PositionToleranceError as exc:
        return [f"hole {hole.id}'s position tolerance: {exc}"]
    wanted = recorded(given)
    held = hole.position_tolerance
    if held == wanted:
        return []
    if wanted is None:
        return [
            f"hole {hole.id} carries a position tolerance, and the rule gives none: {words(given)}"
        ]
    if held is None:
        return [
            f"hole {hole.id} carries no position tolerance, and the rule gives "
            f"{wanted.tolerance.value:g} mm"
        ]
    return [
        f"hole {hole.id}'s position tolerance is {held.tolerance.value!r} mm, {held.zone}, to "
        f"{', '.join(held.datums)}, and the rule gives {wanted.tolerance.value:g} mm, "
        f"{wanted.zone}, to {', '.join(wanted.datums)}"
    ]
