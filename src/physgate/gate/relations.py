"""The catalogue's relations, instantiated over the graph's ``constrains`` edges.

A relation instance names its terms by node and quantity. The unit check
evaluates every instance's two sides for unit consistency; the check named in
the relation's ``judged_by`` decides whether it holds. Both read the same
instances from here, so the unit check and the judging check can never disagree
about what the relation is.

An instance with a term missing (a component that gives its thermal resistance
but not its temperature limit) is kept, with the missing names: the checks
record it as unchecked rather than dropping it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from typing import Literal

from physgate.gate.catalogue import (
    KINDS,
    MAX_DISCHARGE_PER_HOUR,
    QUANTITIES,
    RELATIONS,
    SOURCES,
    Relation,
    inferred_by,
)
from physgate.gate.graph import GraphView
from physgate.gate.tolerances import holds_within_rounding
from physgate.gate.units import (
    PINT_ERRORS,
    UREG,
    Measured,
    UnitRefusedError,
    add,
    bounded,
    measure,
    multiply,
    parse,
)
from physgate.orchestrator.protocols import NumericOutput, Term


@dataclass(frozen=True)
class TermRef:
    """One quantity of one node."""

    node: str
    name: str

    def spelled(self) -> str:
        """The term as an expression writes it."""
        return f"{self.name}({self.node})"


@dataclass(frozen=True)
class Product:
    """Two quantities multiplied, where the catalogue names the product's kind."""

    left: TermRef
    right: TermRef

    def spelled(self) -> str:
        """The product as an expression writes it."""
        return f"{self.left.spelled()} * {self.right.spelled()}"

    def refs(self) -> tuple[TermRef, TermRef]:
        """Both factors."""
        return (self.left, self.right)


@dataclass(frozen=True)
class Scaled:
    """A quantity times a constant the catalogue sources: a discharge rate times a stored energy.

    ``unit`` is the constant's unit as pint reads it, so the unit check sees the product's
    dimension exactly as the judging check computes it.
    """

    ref: TermRef
    factor: Fraction
    unit: str
    #: The kind of the product, which the catalogue states with the constant.
    kind: str

    def spelled(self) -> str:
        """The scaled term as an expression writes it."""
        return f"{self.factor} {self.unit} * {self.ref.spelled()}"

    def refs(self) -> tuple[TermRef]:
        """The one quantity the term reads."""
        return (self.ref,)


Factor = TermRef | Product | Scaled


@dataclass(frozen=True)
class RelationInputs:
    """The quantity names one relation reads, every form of it together, and its comparator."""

    names: frozenset[str]
    comparator: Literal["<=", "=="]


#: Every relation the checks form, by the names it reads and its comparator: the catalogue's
#: relations, held to what :func:`instances` and the timing-budget check's own former read by a
#: test over a graph that forms them all, and the equilibrium check's readings, which the
#: relation names below the catalogue's list.
#: A law is refused when its names and its comparator are one of these: laws add relations,
#: they never count one the checks already judge a second time.
RELATION_INPUTS: Mapping[str, RelationInputs] = MappingProxyType(
    {
        "power_budget": RelationInputs(frozenset({"power_draw", "power_supply"}), "<="),
        "supply_covered": RelationInputs(frozenset({"power_supply", "power_draw"}), "<="),
        "source_rating": RelationInputs(
            frozenset({"power_supply", "max_discharge_power", "rated_output_power", "power_draw"}),
            "<=",
        ),
        "current_limit": RelationInputs(frozenset({"stall_current", "current_limit"}), "<="),
        "peak_current_limit": RelationInputs(
            frozenset({"peak_stall_current", "current_limit"}), "<="
        ),
        "discharge_rate": RelationInputs(
            frozenset({"max_discharge_power", "energy_capacity"}), "<="
        ),
        "mass_sum": RelationInputs(frozenset({"mass"}), "=="),
        "energy_balance": RelationInputs(
            frozenset({"input_power", "output_power", "heat_dissipation"}), "=="
        ),
        "heat_budget": RelationInputs(
            frozenset({"heat_dissipation", "heat_rejection_capacity"}), "<="
        ),
        "junction_limit": RelationInputs(
            frozenset(
                {"ambient_temperature", "thermal_resistance", "heat_dissipation", "max_temperature"}
            ),
            "<=",
        ),
        # The timing relations: formed and measured by the timing-budget check alone, never by
        # ``instances`` below, so the unit check does not read them.
        "update_fits_period": RelationInputs(
            frozenset({"update_execution_time", "update_rate"}), "<="
        ),
        "utilisation_covers_update": RelationInputs(
            frozenset({"update_execution_time", "update_rate", "cpu_utilisation"}), "<="
        ),
        "utilisation_within_limit": RelationInputs(
            frozenset({"cpu_utilisation", "cpu_utilisation_limit"}), "<="
        ),
        "delay_within_budget": RelationInputs(
            frozenset({"computation_delay", "computation_delay_budget"}), "<="
        ),
        "rate_monotonic_bound": RelationInputs(
            frozenset({"cpu_utilisation", "periodic_task_count"}), "<="
        ),
        # The equilibrium check's readings, which no catalogue relation states.
        "torque_unit": RelationInputs(
            frozenset({"torque_peak", "reaction_moment", "gear_ratio", "external_gear_ratio"}),
            "==",
        ),
        "carrier": RelationInputs(frozenset({"supported_mass", "mass"}), "=="),
        "mount_balance": RelationInputs(
            frozenset(
                {
                    "support_position",
                    "mount_position",
                    "reaction_force",
                    "reaction_moment",
                    "load_force",
                    "mass",
                }
            ),
            "==",
        ),
    }
)


@dataclass(frozen=True)
class Instance:
    """One relation at one place in the graph: ``sum(left) op sum(right)``."""

    relation: Relation
    #: The node the relation is about: the supply, the module, the component.
    subject: str
    left: tuple[Factor, ...]
    op: Literal["<=", "=="]
    right: tuple[Factor, ...]
    #: Quantity names the relation needs here and the graph does not give.
    missing: tuple[str, ...] = ()
    #: What a member states of a load this relation sums, where it leaves the summed quantity
    #: out: one term a member. It is no term of either side, so :meth:`refs` and the unit check
    #: do not read it; the judging check leaves a relation that holds without it unchecked.
    unsummed: tuple[TermRef, ...] = ()

    def expression(self) -> str:
        """The instance as one line: which quantities of which nodes, and how."""
        left = " + ".join(t.spelled() for t in self.left) or "0"
        right = " + ".join(t.spelled() for t in self.right) or "0"
        return f"{left} {self.op} {right}"

    def refs(self) -> tuple[TermRef, ...]:
        """Every quantity the instance reads."""
        found: list[TermRef] = []
        for term in (*self.left, *self.right):
            found.extend(term.refs() if isinstance(term, Product | Scaled) else (term,))
        return tuple(found)

    def nodes(self) -> frozenset[str]:
        """Every node the instance reads, its subject included."""
        return frozenset({self.subject, *(r.node for r in self.refs())})

    def loads_unsummed(self) -> str:
        """The members the sum leaves out, each with what it states instead, for a record."""
        return ", ".join(f"{t.node} ({t.name})" for t in self.unsummed)


def _has(view: GraphView, node_id: str, name: str) -> bool:
    return name in view.nodes[node_id].quantities


def _members(view: GraphView, target: str, name: str) -> tuple[TermRef, ...]:
    return tuple(TermRef(n, name) for n in view.constrained_by(target) if _has(view, n, name))


#: What a node that takes electrical power may state of it. A power budget sums the first, under
#: that very name. None of the others is the power the node draws from its supply: a current needs
#: the voltage it is drawn at, a stall is what a motor can draw and not what it draws, and an
#: input power names no supply. A power or a heat budget that would miss such a node says so
#: instead of passing.
ELECTRICAL_LOADS: tuple[str, ...] = (
    "power_draw",
    "current_draw",
    "input_power",
    "stall_current",
    "peak_stall_current",
    "rated_stall_current",
    "no_load_current",
    "motor_current",
)


def _read_as(name: str) -> str:
    """The catalogued name ``name`` is read as: ``current_draw`` for ``current_draw_max``."""
    reading = inferred_by(name)
    return name if reading is None else reading.base.removeprefix("_")


def restates(view: GraphView, node_id: str, interface: str, name: str) -> bool:
    """Whether ``node_id`` holds ``name`` at the value ``interface`` fixes for it.

    A node joined to an interface writes the interface's figures again under their own names. The
    two may be rounded apart, so they may differ by that and no more
    (:mod:`physgate.gate.tolerances`): a figure further off is another one. So is one in a unit
    the two cannot be compared in, unless both are written alike.
    """
    held = view.nodes[node_id].quantities.get(name)
    fixed = view.nodes[interface].quantities.get(name)
    if held is None or fixed is None:
        return False
    if (held.value, held.unit) == (fixed.value, fixed.unit):
        return True
    try:
        here, there = (parse(q.value, q.unit).to_root_units() for q in (held, fixed))
    except (UnitRefusedError, *PINT_ERRORS):
        return False
    terms = (Fraction(here.magnitude), Fraction(there.magnitude))
    return bool(here.units == there.units) and holds_within_rounding(terms[0] - terms[1], terms)


def _copies(view: GraphView, node_id: str, target: str) -> bool:
    """Whether ``target`` is an interface and ``node_id`` holds all it fixes, value for value."""
    fixed = view.nodes[target]
    return fixed.kind == "interface" and all(
        restates(view, node_id, target, name) for name in fixed.quantities
    )


def _unsummed(view: GraphView, target: str, summed: str) -> tuple[TermRef, ...]:
    """What each member of ``target`` states of its load, where it leaves ``summed`` out.

    One term a member: the first of ``summed`` and :data:`ELECTRICAL_LOADS` it states, or states
    under a name the catalogue reads as that one. A sum takes in the plain name alone, so a member
    that states only ``power_draw_max`` is in none either. On an interface, a member that holds
    all the interface fixes is the interface written again, so what the two both state is not one
    more load. A member that holds only some of it, or another value, is a load of its own.
    """
    found: list[TermRef] = []
    for member in view.constrained_by(target):
        held = view.nodes[member].quantities
        if summed in held:
            continue
        repeated = view.nodes[target].quantities if _copies(view, member, target) else {}
        read = {_read_as(n): n for n in sorted(held, reverse=True) if n not in repeated}
        stated = [read[load] for load in (summed, *ELECTRICAL_LOADS) if load in read]
        if stated:
            found.append(TermRef(member, stated[0]))
    return tuple(found)


def upstream(view: GraphView, node_id: str) -> tuple[str, ...]:
    """The supplies ``node_id`` draws from: the nodes its edges name that declare one."""
    return tuple(
        t
        for t in view.nodes[node_id].constrains
        if t in view.nodes and _has(view, t, "power_supply")
    )


def unsaid_feeds(view: GraphView, node_id: str) -> tuple[str, ...]:
    """Where :func:`upstream` names none, the nodes that may supply ``node_id`` unsaid.

    Of the nodes its edges name: one not written yet; an interface, whose supply stands on the
    node of the module that produces it; a module, whose own budget is left unchecked where it
    declares no supply; and a part that passes power on, such as a fuse or a switch, where its
    own edges lead on to one of these or to a supply. A part that leads to none feeds nothing,
    and no node feeds itself.
    """
    return tuple(t for t in view.nodes[node_id].constrains if _may_feed(view, t, but=node_id))


def _may_feed(view: GraphView, node_id: str, *, but: str) -> bool:
    """Whether power may come from ``node_id``, or through it, and not from ``but`` itself."""
    seen, ahead = {but}, [node_id]
    while ahead:
        at = ahead.pop()
        if at in seen:
            continue
        seen.add(at)
        if at not in view.nodes or view.nodes[at].kind in ("interface", "module"):
            return True
        if _has(view, at, "power_supply"):
            return True
        ahead.extend(view.nodes[at].constrains)
    return False


def _bounded(view: GraphView, node_id: str) -> bool:
    """Whether a node its ``constrains`` edges name holds a current limit."""
    return any(
        t in view.nodes and _has(view, t, "current_limit") for t in view.nodes[node_id].constrains
    )


#: The stalls held to a current limit, each with the relation that holds it: the stall the design
#: sizes for, at the command limit's duty, and the peak, at full duty, which a driver's peak
#: rating and a fuse are judged against. Both are taken at the supply's highest voltage. The
#: peak's relation forms only where a node holds the peak, so a graph without it forms what it
#: formed before.
STALLS: tuple[tuple[str, str], ...] = (
    ("stall_current", "current_limit"),
    ("peak_stall_current", "peak_current_limit"),
)


def instances(view: GraphView) -> list[Instance]:
    """Every relation instance in the graph, in a stable order.

    The timing relations are not formed here: the timing-budget check forms and measures
    its own, so nothing the unit check does depends on them.
    """
    found: list[Instance] = []
    for node_id, node in view.nodes.items():
        q = node.quantities
        consumers = _members(view, node_id, "power_draw")
        if "power_supply" in q or (node.kind == "module" and consumers):
            found.append(
                Instance(
                    relation=RELATIONS["power_budget"],
                    subject=node_id,
                    left=consumers,
                    op="<=",
                    right=(TermRef(node_id, "power_supply"),) if "power_supply" in q else (),
                    missing=() if "power_supply" in q else ("power_supply",),
                    unsummed=_unsummed(view, node_id, "power_draw"),
                )
            )
        markers = [m for m in SOURCES if m in q]
        if "power_supply" in q and markers:
            # A declared source: its supply is held to its rating, plus its draw where a node
            # it names is charged with that draw, or may be. A draw nothing feeds adds nothing.
            ratings = [SOURCES[m] for m in markers if SOURCES[m] in q]
            fed = "power_draw" in q and (upstream(view, node_id) or unsaid_feeds(view, node_id))
            draw = (TermRef(node_id, "power_draw"),) if fed else ()
            found.append(
                Instance(
                    relation=RELATIONS["source_rating"],
                    subject=node_id,
                    left=(TermRef(node_id, "power_supply"),),
                    op="<=",
                    right=(TermRef(node_id, ratings[0]), *draw) if ratings else (),
                    missing=() if ratings else (SOURCES[markers[0]],),
                )
            )
        if "power_supply" in q and not markers:
            # Not a declared source, so what it supplies it must draw from upstream.
            found.append(
                Instance(
                    relation=RELATIONS["supply_covered"],
                    subject=node_id,
                    left=(TermRef(node_id, "power_supply"),),
                    op="<=",
                    right=(TermRef(node_id, "power_draw"),) if "power_draw" in q else (),
                    missing=() if "power_draw" in q else ("power_draw",),
                )
            )
        if "max_discharge_power" in q and "energy_capacity" in q:
            # A store's rating is bounded by what it stores: no store class the catalogue
            # sources discharges continuously faster than its highest rate.
            found.append(
                Instance(
                    relation=RELATIONS["discharge_rate"],
                    subject=node_id,
                    left=(TermRef(node_id, "max_discharge_power"),),
                    op="<=",
                    right=(
                        Scaled(
                            TermRef(node_id, "energy_capacity"),
                            MAX_DISCHARGE_PER_HOUR,
                            "1/h",
                            "power",
                        ),
                    ),
                )
            )
        for stall, headroom in STALLS:
            if "current_limit" in q:
                found.extend(
                    Instance(
                        relation=RELATIONS[headroom],
                        subject=node_id,
                        left=(consumer,),
                        op="<=",
                        right=(TermRef(node_id, "current_limit"),),
                    )
                    for consumer in _members(view, node_id, stall)
                )
            if stall in q and "current_limit" in q:
                # A node holding both is held to its own limit: a consumer aggregated with the
                # supply that carries it, which its stall must not overrun either.
                found.append(
                    Instance(
                        relation=RELATIONS[headroom],
                        subject=node_id,
                        left=(TermRef(node_id, stall),),
                        op="<=",
                        right=(TermRef(node_id, "current_limit"),),
                    )
                )
            elif stall in q and not _bounded(view, node_id):
                # A stall no limit bounds, on its node or on a node its edges name, is kept
                # with the limit missing, so it is recorded as unchecked, never passed.
                found.append(
                    Instance(
                        relation=RELATIONS[headroom],
                        subject=node_id,
                        left=(TermRef(node_id, stall),),
                        op="<=",
                        right=(),
                        missing=("current_limit",),
                    )
                )
        members = _members(view, node_id, "mass")
        if node.kind == "module" and members:
            found.append(
                Instance(
                    relation=RELATIONS["mass_sum"],
                    subject=node_id,
                    left=(TermRef(node_id, "mass"),) if "mass" in q else (),
                    op="==",
                    right=members,
                    missing=() if "mass" in q else ("mass",),
                )
            )
        if "input_power" in q or "output_power" in q:
            needed = [n for n in ("input_power", "output_power") if n not in q]
            right = [TermRef(node_id, "output_power")] if "output_power" in q else []
            if "heat_dissipation" in q:
                right.append(TermRef(node_id, "heat_dissipation"))
            found.append(
                Instance(
                    relation=RELATIONS["energy_balance"],
                    subject=node_id,
                    left=(TermRef(node_id, "input_power"),) if "input_power" in q else (),
                    op="==",
                    right=tuple(right),
                    missing=tuple(needed),
                )
            )
        if "heat_rejection_capacity" in q:
            capacity = (TermRef(node_id, "heat_rejection_capacity"),)
            heating = _members(view, node_id, "heat_dissipation")
            unstated = _unsummed(view, node_id, "heat_dissipation")
            stated = "heat_dissipation" in q
            if heating or unstated or not stated:
                # With no heat stated at all the left side is empty: nothing to hold the capacity
                # to, which the check records and never passes.
                found.append(
                    Instance(
                        relation=RELATIONS["heat_budget"],
                        subject=node_id,
                        left=heating,
                        op="<=",
                        right=capacity,
                        unsummed=unstated,
                    )
                )
            if stated:
                # The node's own heat is held to its own capacity, and never added to its
                # members': it may be their total.
                found.append(
                    Instance(
                        relation=RELATIONS["heat_budget"],
                        subject=node_id,
                        left=(TermRef(node_id, "heat_dissipation"),),
                        op="<=",
                        right=capacity,
                    )
                )
        elif node.kind == "module" and (heating := _members(view, node_id, "heat_dissipation")):
            # Heat with no capacity beside it is kept with the capacity missing, as a module's
            # draws are with no supply and its masses with none of its own.
            found.append(
                Instance(
                    relation=RELATIONS["heat_budget"],
                    subject=node_id,
                    left=heating,
                    op="<=",
                    right=(),
                    missing=("heat_rejection_capacity",),
                )
            )
        junction = (
            "ambient_temperature",
            "thermal_resistance",
            "heat_dissipation",
            "max_temperature",
        )
        # Heat alone says nothing of a temperature: many parts state it for their module's budget.
        # Heat with the ambient temperature beside it is half of this relation.
        heated = "heat_dissipation" in q and "ambient_temperature" in q
        if "thermal_resistance" in q or "max_temperature" in q or heated:
            absent = tuple(n for n in junction if n not in q)
            complete = not absent
            found.append(
                Instance(
                    relation=RELATIONS["junction_limit"],
                    subject=node_id,
                    left=(
                        TermRef(node_id, "ambient_temperature"),
                        Product(
                            TermRef(node_id, "thermal_resistance"),
                            TermRef(node_id, "heat_dissipation"),
                        ),
                    )
                    if complete
                    else (),
                    op="<=",
                    right=(TermRef(node_id, "max_temperature"),) if complete else (),
                    missing=absent,
                )
            )
    return found


def touching(found: Iterable[Instance], nodes: Iterable[str]) -> list[Instance]:
    """The instances that read any of ``nodes``."""
    wanted = set(nodes)
    return [i for i in found if i.nodes() & wanted]


def measured(view: GraphView, ref: TermRef) -> Measured:
    """One term measured against its kind, and of a size the checks can compute with.

    Raises:
        UnitRefusedError, pint errors: see :func:`physgate.gate.units.measure` and
            :func:`physgate.gate.units.bounded`.
    """
    quantity = view.nodes[ref.node].quantities[ref.name]
    entry = QUANTITIES.get(ref.name)
    # Relations are built from catalogue names only: a name the gate merely reads, by a suffix
    # or by qualifier words, has a kind but is never a term.
    if entry is None:
        msg = f"relation term {ref.name!r} is not in the catalogue"
        raise ValueError(msg)
    return bounded(measure(KINDS[entry.kind], quantity.value, quantity.unit))


def scaled(view: GraphView, term: Scaled) -> Measured:
    """A scaled term measured as the kind the catalogue gives its product.

    Raises:
        UnitRefusedError, pint errors: the term is refused, or the product is not that kind.
    """
    kind = KINDS[term.kind]
    product = measured(view, term.ref).quantity * UREG.Quantity(term.factor, term.unit)
    return Measured(kind=kind, quantity=product.to(kind.canonical))


def side(view: GraphView, factors: tuple[Factor, ...]) -> Measured | None:
    """The sum of one side's factors, under the kind algebra; ``None`` for an empty side.

    Raises:
        UnitRefusedError, pint errors: a term is refused, or the kinds do not combine.
    """
    total: Measured | None = None
    for factor in factors:
        if isinstance(factor, Scaled):
            value = scaled(view, factor)
        elif isinstance(factor, Product):
            value = multiply(measured(view, factor.left), measured(view, factor.right))
        else:
            value = measured(view, factor)
        total = value if total is None else add(total, value)
    return total


def terms_of(view: GraphView, instance: Instance) -> tuple[Term, ...]:
    """The instance's quantities as they are declared, for a finding's details."""
    return tuple(
        Term(
            node_id=ref.node,
            name=ref.name,
            value=NumericOutput(
                value=view.nodes[ref.node].quantities[ref.name].value,
                unit=view.nodes[ref.node].quantities[ref.name].unit,
            ),
        )
        for ref in instance.refs()
    )


def output(value: Fraction, unit: str) -> NumericOutput:
    """An exact number as a record's output: an integer where it is one."""
    number: float | int = int(value) if value.denominator == 1 else float(value)
    return NumericOutput(value=number, unit=unit)
