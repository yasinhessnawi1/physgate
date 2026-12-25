"""Quantities as the gate measures them: pint's arithmetic, plus the rules pint cannot see.

pint does the unit arithmetic, and where it refuses (a current compared with a
voltage, an addition to an offset temperature, a unit it does not know) its own
error is the refusal. Three things it gets wrong on its own, measured on 0.26.1:

- it treats the radian as dimensionless, so ``1 Hz + 1 rad/s`` comes out as
  ``2 rad/s``, a factor of 2 pi lost without a word;
- a torque in ``N*m`` converts to energy in ``J``, as if the two were one thing;
- an absolute temperature in degrees Celsius cannot be added to anything, which
  would refuse every legitimate thermal margin.

A fourth it gets wrong differently in different environments: it converts a
logarithmic unit (the decibel, the neper, the octave, the decade) through
``log``, which is numpy's where numpy is installed and the standard library's
otherwise, and only the latter takes an exact fraction. So whether pint refused a
decibel with its own error or crashed would depend on an optional package.

So a quantity is measured against the **kind** its name has in the catalogue,
in this order, stopping at the first failure:

1. its unit parses (pint's error), and is not logarithmic, alone or in a product
   (this gate's rule, applied before pint converts anything, so it is the same
   with and without numpy: a decibel is 20 log10 of an amplitude ratio to a
   control engineer and 10 log10 of a power ratio to the registry, and no single
   conversion of it is right);
2. it converts to the kind's canonical unit (pint's error);
3. an offset unit such as the degree Celsius appears only on an absolute
   temperature (pint's error, provoked on purpose), and a difference unit such
   as ``delta_degC`` never appears on one (this gate's rule: pint converts
   40 delta_degC to 40 K, so an ambient of 40 degrees read as a difference would
   be 273.15 K colder than written);
4. the power of the radian in its root units is the kind's, or one of those a
   reading of the name allows (a ``_frequency`` is f or omega, a ``torque_constant`` Kt
   or Ke) (this gate's rule);
5. its unit has the kind's factor shape, where the kind has one: a torque is a
   force times a length, an energy an energy unit or a power times a time (this
   gate's rule);
6. its value has the kind's sign, where the kind declares one: a mass or a
   power is never negative, a thermal resistance never zero or negative (this
   gate's rule: a -6 W consumer otherwise cancels 6 W of real draw on its
   supply).

Additions and comparisons then need one kind, except for temperature, which has
its own algebra: absolute minus absolute is a difference, absolute plus
difference is absolute, and two absolute temperatures are never added. Absolute
temperatures are converted to kelvin before any arithmetic. Rules 4 and 5 and the
kind algebra are this gate's own, and their refusals say so.

Arithmetic is exact: values enter as fractions of their decimal spelling, and the
registry computes in fractions. The registry is built once, when the gate is
imported, and nothing here changes it afterwards.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import pint

from physgate.gate.catalogue import KINDS, PRODUCTS, Kind
from physgate.gate.exceptions import GateError
from physgate.unit_spelling import UnitSpellingError, require_bounded_spelling

# pint's registry, computing in exact fractions. Built once at import; the gate
# only reads it. ``Any`` for its quantities: pint's own types are generic over
# the magnitude and do not narrow to Fraction, so the wrappers below carry them.
UREG = pint.UnitRegistry(non_int_type=Fraction)
PINT = f"pint {pint.__version__}"
#: The longest unit spelling the gate parses. Nothing physical needs more, and a
#: bound keeps a pathological string from making the gate slow; a longer one is
#: refused, which is the closed default.
MAX_UNIT_LENGTH = 64

#: pint's refusals, which are the tool's own output wherever they fire.
PINT_ERRORS = (pint.DimensionalityError, pint.OffsetUnitCalculusError)
#: The largest size of a value the checks compute with, in its kind's canonical unit, and one
#: over it the smallest size of one that is not zero. No part of a design is near either (the
#: observable universe holds about 1e53 kg). Without a bound a session's ``1e400`` or a prefix
#: raised to a high power gives a result no record can hold as a number.
LARGEST = Fraction(10) ** 60
OWN_RULE = "a rule of this gate, because unit arithmetic alone cannot see it"


def _said(kind_name: str) -> str:
    """A kind's name as prose, with its article."""
    said = kind_name.replace("_", " ")
    return ("an " if said[0] in "aeiou" else "a ") + said


def _dimensions(container: Any) -> str:
    return " * ".join(k if v == 1 else f"{k}**{v}" for k, v in container.items()) or "none"


def unit_text(units: Any, *, symbols: bool = False) -> str:
    """A pint unit, or the container of its factors, spelt as pint's plain format spells it.

    pint 0.26.1 cannot print a unit with a power other than one when it computes in
    fractions: its formatter asks the fraction for the format ``n``, which a fraction does
    not support (measured: ``str()`` of ``m**2`` raises ``ValueError``). So the gate never
    prints a pint unit. It reads the factors and their powers and joins them as pint's
    default format does: the factors with a positive power by `` * ``, then each with a
    negative power after `` / ``, a power other than one as `` ** `` and its size, ``1`` for
    an empty numerator and ``dimensionless`` for no factor at all (``kilogram * meter ** 2``,
    ``radian / second ** 2``). The factors stand in pint's order: a unit (``pint.Unit``)
    sorted by name, ``meter * newton`` for ``N*m``, and the container of a unit's factors,
    which pint's errors carry, as they were written, ``newton * meter``. Where pint can print
    a unit, every power one or minus one, the text is pint's own, byte for byte. A unit pint
    names by a string is that string.

    With ``symbols``, each factor is its symbol and no factor at all is nothing, as pint's
    short format (``~``) spells a unit, in the same order: ``kg * m ** 2``, ``m * N / A``
    (the inject command's source check shows its numbers so).
    """
    if isinstance(units, str):
        return units
    # The powers are pint's fractions; typed Any, as pint's own types do not narrow to them.
    factors: list[tuple[str, Any]] = (
        sorted(units._units.items())  # noqa: SLF001 - no public view of the factors
        if isinstance(units, pint.Unit)
        else list(units.items())
    )
    if not factors:
        return "" if symbols else "dimensionless"

    def term(name: str, power: Any) -> str:
        said = UREG.get_symbol(name) if symbols else name
        return said if power == 1 else f"{said} ** {power}"

    above = [term(name, power) for name, power in factors if power > 0]
    below = [term(name, -power) for name, power in factors if power < 0]
    return " / ".join([" * ".join(above) or "1", *below])


def pint_message(exc: Exception) -> str:
    """Pint's refusal, as text.

    pint 0.26.1 cannot print its own dimensionality error when it computes in
    fractions: the exponents are fractions, and its formatter asks them for a
    format they do not support (measured), on the dimensions and on any unit with a
    power other than one. The refusal is still pint's; only the text is put together
    here, from the fields pint gives: the units by :func:`unit_text`, the dimensions
    by their factors. The refusal of an offset unit fails the same way beside a unit with
    a power (``degC*m**2``), so its text is put together here too.
    """
    if isinstance(exc, pint.DimensionalityError):
        return (
            f"pint cannot convert '{unit_text(exc.units1)}' ({_dimensions(exc.dim1)}) to "
            f"'{unit_text(exc.units2)}' ({_dimensions(exc.dim2)})"
        )
    if isinstance(exc, pint.OffsetUnitCalculusError):
        units = [exc.units1, *([exc.units2] if exc.units2 else [])]
        said = ", ".join(unit_text(u) for u in units)
        guide = pint.errors.OFFSET_ERROR_DOCS_HTML
        return f"pint: Ambiguous operation with offset unit ({said}). See {guide} for guidance."
    return f"pint: {exc}"


class UnitRefusedError(GateError):
    """A quantity or an expression the unit rules refuse, with the reason as prose."""


class SignRefusedError(UnitRefusedError):
    """A quantity whose value has a sign its kind never has."""

    def __init__(self, message: str, *, wanted: str, **context: str) -> None:
        """Keep ``wanted``, what the kind's values may be, beside the context."""
        super().__init__(message, **context)
        self.wanted = wanted


@dataclass(frozen=True)
class Measured:
    """A quantity that passed its kind's rules, in its kind's canonical unit."""

    kind: Kind
    #: A pint quantity with a Fraction magnitude.
    quantity: Any

    @property
    def magnitude(self) -> Fraction:
        """The value in the kind's canonical unit, exactly."""
        return Fraction(self.quantity.magnitude)


def exact(value: float | int) -> Fraction:
    """A declared number as the fraction its decimal spelling says."""
    return Fraction(repr(value)) if isinstance(value, float) else Fraction(value)


def parse(value: float | int, unit: str) -> Any:
    """Rule 1: ``value`` in ``unit`` as a pint quantity.

    The unit is a role's writing, so before the registry reads it, it is held to the shared
    spelling guard (:mod:`physgate.unit_spelling`): named units with small integer powers, a
    bracketed denominator read as the product it means. The registry reads that product.
    The registry evaluates any arithmetic in a unit exactly, and a length bound does not
    bound that work: ``10**10**10*m`` is twelve characters, and parsing it ran until a CPU
    limit killed it. The gate runs in the orchestrator's own process with no time bound, so
    such a unit is refused here, with the reason, and the registry never sees it.

    A logarithmic unit is refused here, by this gate's rule, whatever kind it is measured
    against and before pint converts it: pint's own handling of one depends on whether numpy
    is installed.

    Raises:
        UnitRefusedError: the unit is too long, is not spelt as named units with small
            integer powers, does not parse, or is logarithmic. pint's parser raises
            several unrelated types for a malformed spelling, so every one of them is
            caught and reported with the unit.
    """
    try:
        # The registry is handed the product the grammar reads the unit as: no bracket.
        product = require_bounded_spelling(unit)
    except UnitSpellingError as exc:
        if len(unit) > MAX_UNIT_LENGTH:
            hint = "" if exc.spelling is None else f"; write it as {exc.spelling}"
            msg = f"the unit {unit[:32]!r}... is longer than {MAX_UNIT_LENGTH} characters{hint}"
            raise UnitRefusedError(msg, unit=unit[:64]) from None
        raise UnitRefusedError(str(exc), unit=unit) from None
    try:
        quantity = UREG.Quantity(exact(value), product)
    except Exception as exc:  # noqa: BLE001 - pint raises many types for one fault
        msg = f"the unit {unit!r} is not one pint can read ({type(exc).__name__}: {exc})"
        raise UnitRefusedError(msg, unit=unit) from None
    if _logarithmic(quantity):
        msg = (
            f"the unit {unit!r} is logarithmic: a decibel is 20 log10 of an amplitude ratio "
            "to a control engineer and 10 log10 of a power ratio to the unit registry, so "
            f"no conversion of it is right; write a magnitude as a plain ratio ({OWN_RULE})"
        )
        raise UnitRefusedError(msg, unit=unit)
    return quantity


def _logarithmic(quantity: Any) -> bool:
    """Whether any unit of ``quantity`` is logarithmic, read off the registry's definitions.

    Each factor is the unit pint parsed, resolved by pint's own name parser to the
    definition it came from, never matched against a spelling; only the definition's
    converter is read, never a conversion, so the answer does not depend on numpy. pint
    marks the decibel and its kin with a logarithmic converter (0.26.x, measured); in a
    product it names the factor ``delta_decibel``, the difference of the unit it is judged
    by. The rule fails closed: a factor pint cannot resolve to exactly one definition is
    refused, not read as plain.

    Raises:
        UnitRefusedError: a factor the registry cannot resolve.
    """
    for name in quantity.units._units:  # noqa: SLF001 - no public view of the factors
        resolved = UREG.parse_unit_name(name.removeprefix("delta_"))
        definition = UREG._units.get(resolved[0][1]) if len(resolved) == 1 else None  # noqa: SLF001
        converter = None if definition is None else definition.converter
        if converter is None:
            msg = (
                f"the registry cannot say whether {name!r} is logarithmic: it resolves to "
                f"{len(resolved)} definitions, not one with a converter ({OWN_RULE})"
            )
            raise UnitRefusedError(msg, unit=name)
        if converter.is_logarithmic:
            return True
    return False


def _root_angle(quantity: Any) -> int:
    # pint keeps the radian as a unit of its own in root units although its
    # dimensionality is empty; its power there is the angle count.
    root = UREG.get_root_units(quantity.units)[1]
    power: Any = dict(root._units).get("radian", 0)  # noqa: SLF001 - no public view
    return int(power)


def _difference_units(quantity: Any) -> list[str]:
    # pint defines a difference unit for each offset unit by prefixing its name
    # with "delta_"; the parsed quantity carries the unit's full name.
    return [name for name in quantity.units._units if name.startswith("delta_")]  # noqa: SLF001


def _factors(quantity: Any) -> list[tuple[Any, Any]]:
    units = dict(quantity.units._units)  # noqa: SLF001 - no public view of the factors
    return [(UREG.Unit(name).dimensionality, power) for name, power in units.items()]


def _shape_holds(shape: str, quantity: Any) -> bool:
    factors = _factors(quantity)

    def made_of(*wanted: str) -> bool:
        dims = [UREG.Unit(u).dimensionality for u in wanted]
        return len(factors) == len(dims) and all(
            any(d == w and p == 1 for d, p in factors) for w in dims
        )

    if shape == "force*length":
        return made_of("N", "m")
    return made_of("J") or made_of("W", "s")


def measure(
    kind: Kind, value: float | int, unit: str, *, angles: tuple[int, ...] | None = None
) -> Measured:
    """Measure one quantity against its kind: rules 1 to 6, in order.

    ``angles`` are the powers of the radian rule 4 accepts, the kind's own unless the
    catalogue says otherwise for the name (``catalogue.angles_of``): a name ending in
    ``_frequency`` is f or omega, so it is read at either power, and a ``torque_constant`` is
    Kt in N*m/A or Ke in V*s/rad; its dimension and its sign are still the kind's.

    Raises:
        UnitRefusedError: the unit does not parse, or one of this gate's own rules
            refuses it.
        pint.DimensionalityError: it does not convert to the kind's unit.
        pint.OffsetUnitCalculusError: an offset unit on a kind that is not an
            absolute temperature.
    """
    quantity = parse(value, unit)
    # pint takes the radian as one, so a value read at another power of the radian than its
    # kind's is converted without that factor: 13.885 rad/s read as a frequency becomes
    # 13.885 Hz, not 13.885 / (2 pi) = 2.21 Hz (a torque constant's V*s/rad converts exactly).
    # Nothing reads that magnitude: the unit check reads the dimension and the sign only, and
    # no relation and no range takes a name read at another power (a guard row holds that).
    # A frequency envelope or range for such a name would first need omega converted.
    converted = quantity.to(kind.canonical)
    if not kind.absolute:
        # pint refuses arithmetic on an offset unit; provoking it is the test.
        quantity * 1  # noqa: B018 - the refusal is the point
    elif _difference_units(quantity):
        msg = (
            f"{_said(kind.name)} is not written in a temperature-difference unit such as "
            f"{unit!r}: pint reads {value} {unit} as {value} K above absolute zero, not "
            f"as a temperature of {value} degrees ({OWN_RULE})"
        )
        raise UnitRefusedError(msg, unit=unit, kind=kind.name)
    wanted = (kind.angle,) if angles is None else angles
    if _root_angle(quantity) not in wanted:
        msg = (
            f"{_said(kind.name)} is written with the radian to the power "
            f"{' or '.join(str(a) for a in wanted)}, and {unit!r} has it to the power "
            f"{_root_angle(quantity)} ({OWN_RULE})"
        )
        raise UnitRefusedError(msg, unit=unit, kind=kind.name)
    if kind.shape is not None and not _shape_holds(kind.shape, quantity):
        msg = f"{_said(kind.name)} is written as {kind.shape}, not {unit!r} ({OWN_RULE})"
        raise UnitRefusedError(msg, unit=unit, kind=kind.name)
    magnitude = converted.magnitude
    if (kind.sign == "nonnegative" and magnitude < 0) or (
        kind.sign == "positive" and magnitude <= 0
    ):
        bound = "at least 0" if kind.sign == "nonnegative" else "more than 0"
        never = "negative" if kind.sign == "nonnegative" else "zero or negative"
        msg = f"{_said(kind.name)} is never {never} ({OWN_RULE})"
        raise SignRefusedError(
            msg, wanted=f"of {bound} {kind.canonical}", unit=unit, kind=kind.name
        )
    return Measured(kind=kind, quantity=converted)


def bounded(measured: Measured) -> Measured:
    """``measured``, if the checks can compute with a value of its size.

    Raises:
        UnitRefusedError: its size is above :data:`LARGEST`, or not zero and below one over it.
    """
    size = abs(measured.magnitude)
    if size > LARGEST or 0 < size < 1 / LARGEST:
        how = "large" if size > LARGEST else "small"
        msg = (
            f"the value is too {how} to compute with: its size in {measured.kind.canonical} is "
            f"not between 1e-60 and 1e60 ({OWN_RULE})"
        )
        raise UnitRefusedError(msg, kind=measured.kind.name)
    return measured


def add(left: Measured, right: Measured) -> Measured:
    """``left + right``, under the kind algebra.

    Raises:
        UnitRefusedError: the kinds may not be added.
    """
    kinds = (left.kind.name, right.kind.name)
    if kinds == ("temperature", "temperature"):
        msg = f"two absolute temperatures are never added ({OWN_RULE})"
        raise UnitRefusedError(msg)
    if left.kind.name == right.kind.name:
        return Measured(kind=left.kind, quantity=left.quantity + right.quantity)
    if set(kinds) == {"temperature", "temperature_difference"}:
        return Measured(kind=KINDS["temperature"], quantity=left.quantity + right.quantity)
    msg = f"{_said(kinds[0])} is not added to {_said(kinds[1])} ({OWN_RULE})"
    raise UnitRefusedError(msg, left=kinds[0], right=kinds[1])


def subtract(left: Measured, right: Measured) -> Measured:
    """``left - right``, under the kind algebra.

    Raises:
        UnitRefusedError: the kinds may not be subtracted.
    """
    kinds = (left.kind.name, right.kind.name)
    if kinds == ("temperature", "temperature"):
        return Measured(
            kind=KINDS["temperature_difference"], quantity=left.quantity - right.quantity
        )
    if left.kind.name == right.kind.name or kinds == ("temperature", "temperature_difference"):
        return Measured(kind=left.kind, quantity=left.quantity - right.quantity)
    msg = f"{_said(kinds[1])} is not taken from {_said(kinds[0])} ({OWN_RULE})"
    raise UnitRefusedError(msg, left=kinds[0], right=kinds[1])


def multiply(left: Measured, right: Measured) -> Measured:
    """``left * right``, where the catalogue names the product's kind.

    Raises:
        UnitRefusedError: the catalogue names no kind for this product.
    """
    product = PRODUCTS.get((left.kind.name, right.kind.name))
    if product is None:
        msg = f"the catalogue names no kind for {left.kind.name} times {right.kind.name}"
        raise UnitRefusedError(msg, left=left.kind.name, right=right.kind.name)
    kind = KINDS[product]
    return Measured(kind=kind, quantity=(left.quantity * right.quantity).to(kind.canonical))


def compare(left: Measured, right: Measured) -> Fraction:
    """``left - right`` as a number in ``right``'s canonical unit, for an inequality.

    Raises:
        UnitRefusedError: the kinds may not be compared.
    """
    comparable = left.kind.name == right.kind.name
    if not comparable:
        what = f"{_said(left.kind.name)} is not compared with {_said(right.kind.name)}"
        msg = f"{what} ({OWN_RULE})"
        raise UnitRefusedError(msg, left=left.kind.name, right=right.kind.name)
    return Fraction((left.quantity - right.quantity).to(right.kind.canonical).magnitude)
