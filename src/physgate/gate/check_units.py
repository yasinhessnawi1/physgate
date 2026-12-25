"""Check 1, unit consistency: every quantity and every relation an attempt touches.

At subtask scope over the nodes the attempt wrote, and at system scope over every
node, the ones the decomposition wrote included:

1. every quantity's unit must parse; a name the catalogue does not know is
   recorded as unchecked, never as passed;
2. every relation instance that reads one of those nodes is evaluated on its
   declared units, as written: its two sides must be in units pint can compare,
   and pint's own refusal, naming the expression and both sides, is the finding. So is its
   refusal of a term: a temperature written in coulombs (``C`` for ``degC``), or a product
   with an offset unit in it;
3. every known quantity not already refused must meet its kind (the rules in
   :mod:`physgate.gate.units`), its sign included: a negative mass or power is
   refused here. A name the catalogue lacks but reads, by a suffix or by a quantity's
   name or suffix and its qualifier words (:func:`physgate.gate.catalogue.inferred_by`),
   is held to its reading's kind the same way, and a mismatch is recorded as unchecked,
   naming the reading, and refuses nothing: the reading is the gate's, not the
   catalogue's. A ``_frequency`` reading is f or omega, so it takes either power of the
   radian, and a ``torque_constant`` is Kt or Ke, so it takes the radian to the power 0 or -1
   (``EITHER_ANGLE``); their dimension and sign are still read. A value of a size no check
   can compute with is held to :func:`physgate.gate.units.bounded` in the same place.

Whether a relation holds is the business of the check its ``judged_by`` names.

Returns the offending expression and both unit sides (ARCH-080).
"""

from __future__ import annotations

from typing import Any

from physgate.gate.catalogue import Reading, angles_of, inferred_by, kind_of
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.relations import (
    Factor,
    Instance,
    Product,
    Scaled,
    TermRef,
    instances,
    touching,
)
from physgate.gate.result import CheckRun, Observation
from physgate.gate.units import (
    PINT,
    PINT_ERRORS,
    UREG,
    SignRefusedError,
    UnitRefusedError,
    bounded,
    measure,
    parse,
    pint_message,
    unit_text,
)
from physgate.orchestrator.protocols import (
    NumericOutput,
    QuantityRef,
    UncheckedDetails,
    UnitDetails,
)

TOOL = f"{PINT}, with the gate's unit catalogue"


class _MismatchError(Exception):
    """Two terms whose units do not combine, and pint's refusal.

    ``said`` says what was being done, where that is not the comparison of the two sides, and
    ``about`` names the quantities it was done with, so the finding shows those first.
    """

    def __init__(
        self, left: str, right: str, exc: Exception, said: str = "", about: tuple[TermRef, ...] = ()
    ) -> None:
        super().__init__(pint_message(exc))
        self.left, self.right = left, right
        self.said = said or f"compares '{left}' with '{right}'"
        self.about = about


def _declared(view: GraphView, ref: TermRef) -> Any:
    q = view.nodes[ref.node].quantities[ref.name]
    raw = parse(q.value, q.unit)
    kind = kind_of(ref.name)
    if kind is None or not kind.absolute:
        return raw
    # An absolute temperature enters arithmetic in kelvin, never in an offset unit.
    try:
        return raw.to("K")
    except PINT_ERRORS as exc:
        unit = unit_text(raw.units)
        said = f"needs a temperature, and {ref.spelled()} is {q.value} {q.unit}"
        raise _MismatchError(unit, "kelvin", exc, said, (ref,)) from None


def _times(left: Any, right: Any, about: tuple[TermRef, ...]) -> Any:
    """``left * right``, or pint's refusal to multiply a unit with an offset."""
    try:
        return left * right
    except PINT_ERRORS as exc:
        units = unit_text(left.units), unit_text(right.units)
        said = f"multiplies '{units[0]}' by '{units[1]}'"
        raise _MismatchError(*units, exc, said, about) from None


def _sum(view: GraphView, factors: tuple[Factor, ...]) -> Any:
    total: Any = None
    for factor in factors:
        if isinstance(factor, Scaled):
            constant = UREG.Quantity(factor.factor, factor.unit)
            value = _times(_declared(view, factor.ref), constant, factor.refs())
        elif isinstance(factor, Product):
            value = _times(
                _declared(view, factor.left), _declared(view, factor.right), factor.refs()
            )
        else:
            value = _declared(view, factor)
        if total is None:
            total = value
            continue
        try:
            total = total + value
        except PINT_ERRORS as exc:
            raise _MismatchError(unit_text(total.units), unit_text(value.units), exc) from None
    return total if total is not None else UREG.Quantity(0)


def _refs(
    view: GraphView, instance: Instance, first: tuple[TermRef, ...] = ()
) -> tuple[QuantityRef, ...]:
    refs = []
    for ref in tuple(dict.fromkeys((*first, *instance.refs())))[:3]:
        q = view.nodes[ref.node].quantities[ref.name]
        refs.append(QuantityRef(node_id=ref.node, name=ref.name, value=q.value, unit=q.unit))
    return tuple(refs)


def _relation_finding(view: GraphView, instance: Instance) -> Observation | None:
    """Pint's refusal of an instance's declared units, or ``None`` if its sides compare."""
    try:
        left = _sum(view, instance.left)
        right = _sum(view, instance.right)
        try:
            left - right  # noqa: B018 - pint's refusal is the finding
        except PINT_ERRORS as exc:
            raise _MismatchError(unit_text(left.units), unit_text(right.units), exc) from None
    except UnitRefusedError as exc:
        return Observation(
            outcome="fail",
            node=instance.subject,
            module=view.module_of(instance.subject),
            value=None,
            expected="every term of the relation in a unit pint can read",
            message=f"{instance.expression()} cannot be evaluated: {exc}",
            details=UnitDetails(
                expression=instance.expression(), left_unit="unreadable", right_unit="unreadable"
            ),
            quantities=_refs(view, instance),
        )
    except _MismatchError as mismatch:
        return Observation(
            outcome="fail",
            node=instance.subject,
            module=view.module_of(instance.subject),
            value=None,
            expected=f"both sides of '{instance.relation.statement}' in one kind of unit",
            message=(
                f"{instance.expression()} {mismatch.said}: {mismatch}. The relation cannot be "
                "evaluated, so nothing that depends on it can be trusted"
            ),
            details=UnitDetails(
                expression=instance.expression(),
                left_unit=mismatch.left,
                right_unit=mismatch.right,
            ),
            quantities=_refs(view, instance, mismatch.about),
        )
    return None


def run(ctx: CheckContext) -> CheckRun:
    """Check the units of the attempt's own nodes and of every relation they are in."""
    view = ctx.view
    # At system scope every node, the decomposition's included; otherwise the attempt's.
    own = tuple(view.nodes) if ctx.scope == "system" else view.own()
    observations: list[Observation] = []
    refused: set[tuple[str, str]] = set()
    evaluated = 0
    for node_id in own:
        unknown: list[str] = []
        inferred: list[str] = []
        qualified: list[str] = []
        for name, q in view.nodes[node_id].quantities.items():
            evaluated += 1
            if not name:
                refused.add((node_id, name))
                observations.append(_nameless(view, node_id))
                continue
            reading = inferred_by(name)
            if kind_of(name) is None:
                unknown.append(name)
            elif reading is not None:
                (qualified if reading.qualifiers else inferred).append(name)
            try:
                parse(q.value, q.unit)
            except UnitRefusedError as exc:
                refused.add((node_id, name))
                observations.append(
                    _quantity_finding(view, node_id, name, str(exc), "a unit pint can read")
                )
        if unknown:
            observations.append(
                Observation(
                    outcome="unchecked",
                    node=node_id,
                    module=view.module_of(node_id),
                    value=None,
                    expected=None,
                    message=(
                        f"{node_id} carries quantities the gate's catalogue does not know "
                        f"({', '.join(sorted(unknown))}): their units were parsed and their "
                        "magnitudes looked up, and no relation or kind was checked"
                    ),
                    details=UncheckedDetails(quantities=tuple(sorted(unknown))),
                )
            )
        if inferred:
            rules = ", ".join(
                f"{name} by {reading.rule}"
                for name in sorted(inferred)
                if (reading := inferred_by(name)) is not None
            )
            observations.append(
                Observation(
                    outcome="unchecked",
                    node=node_id,
                    module=view.module_of(node_id),
                    value=None,
                    expected=None,
                    message=(
                        f"{node_id} carries quantities the gate's catalogue does not know, "
                        f"whose kind their suffix suggests ({rules}): their unit's dimension "
                        "and their sign were read against that kind, and a mismatch is "
                        "recorded as unchecked, never refused; no relation forms from them "
                        "and no range applies to them by name"
                    ),
                    details=UncheckedDetails(quantities=tuple(sorted(inferred))),
                )
            )
        if qualified:
            rules = ", ".join(
                f"{name} by {reading.rule}"
                for name in sorted(qualified)
                if (reading := inferred_by(name)) is not None
            )
            observations.append(
                Observation(
                    outcome="unchecked",
                    node=node_id,
                    module=view.module_of(node_id),
                    value=None,
                    expected=None,
                    message=(
                        f"{node_id} carries quantities the gate's catalogue does not know, each "
                        "a quantity's name or suffix followed by words that say which value of it "
                        f"they are ({rules}): their unit's dimension and their sign were read "
                        "against that quantity's kind, and a mismatch is recorded as unchecked, "
                        "never refused; no relation forms from them and no range applies to "
                        "them by name"
                    ),
                    details=UncheckedDetails(quantities=tuple(sorted(qualified))),
                )
            )
    for instance in touching(instances(view), own):
        if instance.missing or any((r.node, r.name) in refused for r in instance.refs()):
            continue
        if not instance.left or not instance.right:
            # A side with no terms (a supply nothing draws from yet) has no unit to
            # compare; reading it as a dimensionless zero was a false refusal. It
            # is recorded, so the attempt's coverage counts it, and never passed.
            observations.append(
                Observation(
                    outcome="unchecked",
                    node=instance.subject,
                    module=view.module_of(instance.subject),
                    value=None,
                    expected=None,
                    message=(
                        f"{instance.expression()}: the relation has no terms on one side yet, "
                        "so there is nothing to compare its units with"
                    ),
                    details=UncheckedDetails(
                        quantities=tuple(sorted({r.name for r in instance.refs()}))
                    ),
                )
            )
            continue
        evaluated += 1
        finding = _relation_finding(view, instance)
        if finding is not None:
            observations.append(finding)
            refused.update((r.node, r.name) for r in instance.refs())
    for node_id in own:
        for name, q in view.nodes[node_id].quantities.items():
            kind = kind_of(name)
            if kind is None or (node_id, name) in refused:
                continue
            reading = inferred_by(name)
            try:
                bounded(measure(kind, q.value, q.unit, angles=angles_of(name)))
            except PINT_ERRORS as exc:
                reason, wanted = pint_message(exc), None
            except SignRefusedError as exc:
                reason, wanted = str(exc), exc.wanted
            except UnitRefusedError as exc:
                reason, wanted = str(exc), None
            else:
                continue
            if reading is not None:
                # The kind is the gate's reading of the name, not the catalogue's: a
                # mismatch is recorded, naming the reading, and refuses nothing.
                observations.append(_inferred_mismatch(view, node_id, name, reading, reason))
            else:
                observations.append(
                    _quantity_finding(view, node_id, name, reason, kind.canonical, wanted)
                )
    return CheckRun(tool=TOOL, evaluated=evaluated, observations=tuple(observations))


def _nameless(view: GraphView, node_id: str) -> Observation:
    """The refusal of a quantity whose name is empty: nothing says what the number is."""
    q = view.nodes[node_id].quantities[""]
    return Observation(
        outcome="fail",
        node=node_id,
        module=view.module_of(node_id),
        value=NumericOutput(value=q.value, unit=q.unit),
        expected="a name for every quantity",
        message=(
            f"{node_id} holds {q.value} {q.unit} under an empty name, so nothing says which "
            "quantity it is and no check can judge it"
        ),
        details=UnitDetails(
            expression=f"(no name)({node_id}) = {q.value} {q.unit}",
            left_unit=q.unit,
            right_unit="unknown: the quantity has no name",
        ),
    )


def _inferred_mismatch(
    view: GraphView, node_id: str, name: str, reading: Reading, reason: str
) -> Observation:
    """The unchecked record for an uncatalogued name whose unit or sign is not its reading's."""
    q = view.nodes[node_id].quantities[name]
    said = (
        f"which is not what its name suggests once the words that say which value it is are "
        f"taken off ({reading.rule}): {reason}; the reading is of a name the catalogue does "
        "not know"
        if reading.qualifiers
        else f"which is not what its suffix {reading.base} suggests: {reason}; the suffix is a "
        "reading of a name the catalogue does not know"
    )
    return Observation(
        outcome="unchecked",
        node=node_id,
        module=view.module_of(node_id),
        value=None,
        expected=None,
        message=(
            f"{name} of {node_id} is {q.value} {q.unit}, {said}, so this is recorded as "
            "unchecked and refuses nothing"
        ),
        details=UncheckedDetails(quantities=(name,)),
    )


def _quantity_finding(
    view: GraphView,
    node_id: str,
    name: str,
    reason: str,
    wanted: str,
    value_wanted: str | None = None,
) -> Observation:
    q = view.nodes[node_id].quantities[name]
    kind = kind_of(name)
    said = kind.name.replace("_", " ") if kind is not None else "quantity"
    what = ("an " if said[0] in "aeiou" else "a ") + said
    return Observation(
        outcome="fail",
        node=node_id,
        module=view.module_of(node_id),
        value=NumericOutput(value=q.value, unit=q.unit),
        expected=f"{what} {value_wanted}" if value_wanted else f"{what} in {wanted}",
        message=f"{name} of {node_id} is {q.value} {q.unit}, and {what} cannot be: {reason}",
        details=UnitDetails(
            expression=f"{name}({node_id}) = {q.value} {q.unit}",
            left_unit=q.unit,
            right_unit=wanted,
        ),
        quantities=(QuantityRef(node_id=node_id, name=name, value=q.value, unit=q.unit),),
    )
