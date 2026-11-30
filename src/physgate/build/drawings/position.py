"""The value of each hole's position tolerance, by its functional tag; nothing is defaulted.

Computed for a screw's clearance hole, the designer's for a fitted hole, none for a hole with no
functional tag. A drawing's hole carries a position tolerance to datum A with a cylindrical
zone (ARCH-110). Its value is never recalled and never defaulted. What gives it depends on the
hole's functional tag, which the role declares in ``<part>.fits.json`` (:mod:`.fits`):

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
  its class (H13's is zero, so ``H`` is the nominal); ``F`` is declared by the role. The relation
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
  file, and the rule only requires it to be there, positive and a whole number of micrometres; the
  sheet says it is the designer's stated value. That no general rule gives it is this module's
  reading of the appendix, not a sentence of it.
- **a hole with no functional tag** gets no position tolerance, and the sheet says so.

All values are taken and given as ``{value, unit}`` pairs, and computed in whole micrometres, so
a computed tolerance is the exact difference of the two sizes and never a float's remainder.

The rule is kernel-free and imports nothing of :mod:`.fits` at run time, so :mod:`.fits` may
import :class:`Fastener` for its declaration of a hole.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from physgate.build.drawings.record import Hole, PositionTolerance, Positive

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
#: What this rule claims, and what it does not.
LIMIT = (
    "Each hole's position tolerance refers to datum A alone, with a cylindrical zone and no "
    "material condition modifier: it holds each hole's axis square to A and, with the holes' "
    "positions given as basic dimensions, the holes to one another as one pattern (a "
    "simultaneous requirement, ASME Y14.5-2009, 4.19), but not the "
    "pattern's place from the part's edges. For a screw's clearance hole the value is computed "
    "by the floating fastener relation T = H - F of ASME Y14.5-2009, Nonmandatory Appendix B, "
    "B.3, from the hole's smallest size in the fit table and the screw's largest diameter, both "
    "as the role declares them, with the role's statement that every part the screw passes "
    "through has a clearance hole for it. The relation gives a no-interference, no-clearance fit "
    "at both parts' maximum material limits, so the value leaves no margin, and other geometric "
    "conditions are not considered. Applied with no modifier, the value holds the hole to it at "
    "every size it may be made, which is stricter than at maximum material, never looser: this "
    "is the rule's own reasoning, not the source's words. A screw held in a tapped hole is "
    "refused, since the appendix's fixed fastener relations need the tapped part's own position "
    "tolerance, which this part's declaration does not carry. For a located or fitted hole the "
    "value is the designer's stated value: no general rule gives it, by this rule's reading of the "
    "appendix, and the rule checks only that it is declared, positive and a whole number of "
    "micrometres. A hole with no functional tag has no position tolerance. The relation is from "
    "an ASME appendix that is not mandatory and the one-pattern reading from the ASME standard, "
    "while the fits are ISO 286; no ISO statement of either was opened."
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


Basis = Literal["computed", "declared", "none"]


class Given(_Frozen):
    """A hole's position tolerance as the rule gives it, and what it was given from.

    ``tolerance`` is null only for a hole with no functional tag. For a computed value,
    ``hole_smallest`` (H) and ``fastener_largest`` (F) are the two sizes it is the difference of.
    """

    tag: str | None
    basis: Basis
    tolerance: Positive | None
    hole_smallest: Positive | None
    fastener_largest: Positive | None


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


def _computed(fit: Fit, fastener: Fastener | None, declared: Positive | None) -> Given:
    if declared is not None:
        msg = (
            f"a {fit.tag} hole's position tolerance is computed by {RELATION}, and the role "
            f"declared one of {declared.value!r} mm: a declared value is refused, not used"
        )
        raise PositionToleranceError(msg)
    if fastener is None:
        msg = (
            f"a {fit.tag} hole's position tolerance is computed by {RELATION} from the screw's "
            "largest diameter, and the role declared no fastener"
        )
        raise PositionToleranceError(msg)
    if fastener.case != "floating":
        msg = (
            f"a screw held in a tapped hole (the {fastener.case} fastener case) is refused: its "
            "relations share the clearance with the tapped part's own position tolerance, which "
            "this part's declaration does not carry"
        )
        raise PositionToleranceError(msg)
    hole = _micrometres(fit.nominal.value, "the hole's nominal size") + fit.hole.lower.value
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
    )


def _declared(fit: Fit, fastener: Fastener | None, declared: Positive | None) -> Given:
    if fastener is not None:
        msg = (
            f"a {fit.tag} hole's position tolerance is not computed from a fastener, and the "
            "role declared one: it is refused rather than left unread"
        )
        raise PositionToleranceError(msg)
    if declared is None:
        msg = (
            f"no general rule gives a {fit.tag} hole's position tolerance, and the role declared "
            "none: the designer states it"
        )
        raise PositionToleranceError(msg)
    _micrometres(declared.value, "the declared position tolerance")
    return Given(
        tag=fit.tag,
        basis="declared",
        tolerance=declared,
        hole_smallest=None,
        fastener_largest=None,
    )


def given_for(
    fit: Fit | None, fastener: Fastener | None = None, declared: Positive | None = None
) -> Given:
    """The position tolerance of a hole with ``fit``, from what the role declared beside its tag.

    ``fit`` is the fit table's lookup for the hole's declared tag and nominal size
    (:func:`.fits.lookup`), or None for a hole no declaration names. ``fastener`` and
    ``declared`` are the declaration's ``fastener`` and ``position_tolerance``.

    Raises:
        PositionToleranceError: the declaration cannot give a value: a screw's clearance hole
            with no fastener, a fixed fastener, a screw not under the hole, a value declared
            where one is computed or missing where one is declared, a fastener on a fitted
            hole, a size that is not a whole number of micrometres, or a tag the rule does not
            know.
    """
    if fit is None:
        if fastener is not None or declared is not None:
            msg = "a hole with no functional tag has no position tolerance, and one was declared"
            raise PositionToleranceError(msg)
        return Given(
            tag=None, basis="none", tolerance=None, hole_smallest=None, fastener_largest=None
        )
    if fit.tag in COMPUTED_TAGS:
        return _computed(fit, fastener, declared)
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
    if given.tolerance is None:
        return NO_TOLERANCE
    value = f"position {given.tolerance.value:g} mm diameter to datum {', '.join(DATUMS)}"
    if given.hole_smallest is None or given.fastener_largest is None:
        return f"{value}: {DECLARED}"
    return (
        f"{value}: {RELATION} = {given.hole_smallest.value:g} - "
        f"{given.fastener_largest.value:g} mm, H the hole's smallest size and F the screw's "
        "largest diameter as declared (floating fastener case, ASME Y14.5-2009 Appendix B, B.3)"
    )


def judge(
    hole: Hole,
    fit: Fit | None,
    fastener: Fastener | None = None,
    declared: Positive | None = None,
) -> list[str]:
    """The problems with ``hole``'s recorded position tolerance against the rule's; none if equal.

    Never raises for a bad drawing or declaration: each problem is said in words.
    """
    try:
        wanted = recorded(given_for(fit, fastener, declared))
    except PositionToleranceError as exc:
        return [f"hole {hole.id}'s position tolerance: {exc}"]
    held = hole.position_tolerance
    if held == wanted:
        return []
    if wanted is None:
        return [f"hole {hole.id} carries a position tolerance, and it has no functional tag"]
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
