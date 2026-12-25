"""Check 4, power balance: every supply against the power drawn by what constrains it.

A supply is a node carrying ``power_supply``; its consumers are the nodes whose
``constrains`` edges name it and that carry ``power_draw``. A module drawing
from a battery is both: the supply of its own consumers, and a consumer of the
battery. The balance is built and evaluated by sympy, exactly, and compared with
no allowance: the design claims these numbers, and a consumer set drawing more
than its supply is refused with the deficit in watts and the contributing nodes
(ARCH-080). A load that names the supply and states a current, a stall or an
input power but no ``power_draw`` is in no sum, so a budget that holds without it
is recorded as unchecked and names it, never passed.

A node that supplies power is either a declared source (the catalogue's
``SOURCES``: a battery declares its energy, a bench or mains supply its rated
output) or it draws what it supplies from a supply it constrains, and is held
to that: the power it supplies is at most the power it draws upstream. A node
that is neither is refused. A declared source is bounded too: its supply is at
most its output rating (a battery's maximum discharge, a supply's rated output)
plus whatever it draws upstream, and a source that declares no rating is
recorded as unchecked, its supply unbounded, never passed. Its draw counts only
where a supply it names is charged with it: a draw nothing it names could feed
adds nothing to its bound, or a battery could rate itself up by writing one.
Where the bound hinges on a draw that a node not written yet, an interface or a
module without a supply may feed, the source is recorded as unchecked. These two
relations are a node's own, so at module scope they are judged for every node the
attempt affected. Without that, two modules each supplying their
members in full while drawing almost nothing from the battery balance at every
supply, and the battery never sees what their members really draw.

Two more relations bound what a supply can be asked for. A consumer's stall current
is at most its supply's current limit, the supply's peak rating: at stall a motor has no
back-EMF and draws its whole stall current, so a driver rated below it is overrun at every
start. A node that holds both a stall current and a current limit is held to its own limit
(a consumer aggregated with the supply that carries it), and a stall current that no limit
bounds, on its node or on a node its edges name, is recorded as unchecked, never passed.
Each stall is held to the limit on its own. Where every stall on one limit fits alone and
together they exceed it, one more record names the motors and leaves their sum unchecked:
the graph does not say whether a limit is for each motor or for all of them. A motor that
several nodes write, an interface's readers or the driver it is behind, counts once.
A store's maximum continuous discharge is at most its stored energy times the
fastest rate any store class the catalogue confirms can give (the catalogue's
``STORE_CLASSES``; for a capacitor, the most power a cell can deliver into any load, from
the smallest confirmed time constant), so an invented rating cannot make a token store a
source. Named limit: a capacitor cell with a smaller time constant than any the catalogue
confirms would be refused above that bound; the bound is the catalogue's, not a law. Each
is refused with its excess, in amperes or watts.

At module scope the supplies checked are the modules of the nodes the attempt
affected (see :meth:`physgate.gate.graph.GraphView.affected`), a module a
consumer left included, and every current headroom either side of which the attempt
affected; at system scope, every supply in the graph, which is where modules that each
balance but together exceed their battery are refused.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from fractions import Fraction

from physgate.gate.catalogue import FASTEST, SOURCES
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.relations import (
    Instance,
    Scaled,
    TermRef,
    instances,
    measured,
    output,
    restates,
    scaled,
    unsaid_feeds,
    upstream,
)
from physgate.gate.result import CheckRun, Observation
from physgate.gate.symbolic import SYMPY, residual
from physgate.gate.tolerances import holds_within_rounding
from physgate.gate.units import PINT_ERRORS, UnitRefusedError
from physgate.orchestrator.protocols import PowerDetails, QuantityRef, UncheckedDetails

TOOL = f"{SYMPY}, over the graph's constrains edges"


def _magnitude(view: GraphView, ref: TermRef) -> Fraction:
    return measured(view, ref).magnitude


def _ref(view: GraphView, ref: TermRef) -> QuantityRef:
    q = view.nodes[ref.node].quantities[ref.name]
    return QuantityRef(node_id=ref.node, name=ref.name, value=q.value, unit=q.unit)


def _unchecked(
    view: GraphView, instance: Instance, why: str, names: tuple[str, ...]
) -> Observation:
    return Observation(
        outcome="unchecked",
        node=instance.subject,
        module=view.module_of(instance.subject),
        value=None,
        expected=None,
        message=f"the power budget of {instance.subject} {why}",
        details=UncheckedDetails(quantities=names),
    )


def _judge(view: GraphView, instance: Instance) -> Observation | None:
    """The finding for one supply, or ``None`` if its consumers fit within it.

    Consumers whose declared draws exceed the supply are refused whatever else is on it. Where
    they fit and another load on the supply states no draw, the budget is unchecked: the load is
    in no sum, so the consumers are not known to fit.
    """
    if instance.missing:
        return _unchecked(
            view,
            instance,
            "cannot be checked: consumers draw from it and it declares no supply",
            instance.missing,
        )
    supply = instance.right[0]
    if not isinstance(supply, TermRef):  # a power budget's right side is one supply
        msg = "a power budget's supply is a single quantity"
        raise TypeError(msg)
    try:
        consumers = [t for t in instance.left if isinstance(t, TermRef)]
        supplied = _magnitude(view, supply)
        drawn = [(c.spelled(), _magnitude(view, c)) for c in consumers]
    except (UnitRefusedError, *PINT_ERRORS):
        names = tuple(sorted({r.name for r in instance.refs()}))
        return _unchecked(view, instance, "is in a unit the unit check refuses", names)
    margin = residual([(supply.spelled(), supplied)], drawn)
    total = output(sum((w for _, w in drawn), Fraction(0)), "W")
    if margin >= 0 and instance.unsummed:
        return _unchecked(
            view,
            instance,
            f"cannot be closed: the draws declared on it come to {total.value} W of its "
            f"{output(supplied, 'W').value} W, and these loads on it declare no power_draw: "
            f"{instance.loads_unsummed()}",
            ("power_draw",),
        )
    if margin >= 0:
        return None
    deficit = output(-margin, "W")
    return Observation(
        outcome="fail",
        node=instance.subject,
        module=view.module_of(instance.subject),
        value=deficit,
        expected=f"consumers drawing at most the {output(supplied, 'W').value} W supplied",
        message=(
            f"power drawn by the consumers on {instance.subject} ({total.value} W) exceeds its "
            f"supply ({output(supplied, 'W').value} W) by {deficit.value} W; it cannot run as "
            f"designed. Consumers: {', '.join(c.node for c in consumers)}"
        ),
        details=PowerDetails(
            deficit=deficit, contributing=(instance.subject, *(c.node for c in consumers))
        ),
        quantities=tuple(_ref(view, r) for r in (supply, *consumers))[:3],
    )


def _uncounted_draw(view: GraphView, instance: Instance) -> tuple[QuantityRef, ...]:
    """The draw a source declares and its bound leaves out, because nothing it names feeds it."""
    draw = TermRef(instance.subject, "power_draw")
    declared = draw.name in view.nodes[draw.node].quantities
    return (_ref(view, draw),) if declared and draw not in instance.right else ()


def _judge_rating(view: GraphView, instance: Instance) -> Observation | None:
    """The finding for a declared source: its supply against its rating plus its draw.

    The draw counts where a supply the source names is charged with it. Where only a node that
    may supply it is named (:func:`physgate.gate.relations.unsaid_feeds`), a supply that needs
    the draw to fit is left unchecked. Where nothing it names could feed the draw, the rating
    alone bounds the supply, and a refusal says that the draw was not counted.
    """
    if instance.missing:
        return _unchecked(
            view,
            instance,
            f"cannot be bounded: it declares a source but no output rating "
            f"({', '.join(instance.missing)}); its supply is not bounded",
            instance.missing,
        )
    (supply,) = instance.left
    if not isinstance(supply, TermRef):
        msg = "a source's supply is a single quantity"
        raise TypeError(msg)
    try:
        supplied = _magnitude(view, supply)
        allowed = [
            (t.spelled(), _magnitude(view, t)) for t in instance.right if isinstance(t, TermRef)
        ]
    except (UnitRefusedError, *PINT_ERRORS):
        names = tuple(sorted({r.name for r in instance.refs()}))
        return _unchecked(view, instance, "is in a unit the unit check refuses", names)
    margin = residual(allowed, [(supply.spelled(), supplied)])
    if margin >= 0:
        rating = allowed[0][1]
        if supplied <= rating or upstream(view, instance.subject):
            return None
        return _unchecked(
            view,
            instance,
            f"cannot be settled: it supplies {output(supplied, 'W').value} W, which its rating "
            f"of {output(rating, 'W').value} W covers only with its power_draw of "
            f"{output(allowed[1][1], 'W').value} W, and what it names to feed that draw "
            f"declares no power_supply: {', '.join(unsaid_feeds(view, instance.subject))}",
            ("power_draw",),
        )
    over = output(-margin, "W")
    bound = output(sum((w for _, w in allowed), Fraction(0)), "W")
    parts = " plus ".join(
        f"{t.name} {output(w, 'W').value} W"
        for t, (_, w) in zip(instance.right, allowed, strict=True)
        if isinstance(t, TermRef)
    )
    uncounted = _uncounted_draw(view, instance)
    return Observation(
        outcome="fail",
        node=instance.subject,
        module=view.module_of(instance.subject),
        value=over,
        expected=f"a supply of at most {bound.value} W ({parts})",
        message=(
            f"{instance.subject} supplies {output(supplied, 'W').value} W, more than its "
            f"declared bound of {bound.value} W ({parts}) by {over.value} W; a source "
            f"cannot deliver more than it is rated for"
            + "".join(
                f"; its power_draw of {draw.value} {draw.unit} is not counted, because no node "
                "its constrains edges name supplies it"
                for draw in uncounted
            )
        ),
        details=PowerDetails(deficit=over, contributing=(instance.subject,)),
        quantities=(
            *(_ref(view, t) for t in (supply, *instance.right) if isinstance(t, TermRef)),
            *uncounted,
        )[:3],
    )


def _not_a_source(view: GraphView, instance: Instance, why: str) -> Observation:
    sources = " or ".join(SOURCES)
    q = view.nodes[instance.subject].quantities["power_supply"]
    return Observation(
        outcome="fail",
        node=instance.subject,
        module=view.module_of(instance.subject),
        value=output(measured(view, TermRef(instance.subject, "power_supply")).magnitude, "W"),
        expected=f"a declared source ({sources}), or a draw from a supply it constrains",
        message=(
            f"{instance.subject} supplies {q.value} {q.unit} but is not a declared source "
            f"(it declares neither {sources}) and {why}; a node that supplies power either "
            f"is a source or draws what it supplies from one"
        ),
        details=PowerDetails(
            deficit=output(
                measured(view, TermRef(instance.subject, "power_supply")).magnitude, "W"
            ),
            contributing=(instance.subject,),
        ),
        quantities=(_ref(view, TermRef(instance.subject, "power_supply")),),
    )


def _judge_covered(view: GraphView, instance: Instance) -> Observation | None:
    """The finding for a node that supplies power and is not a declared source."""
    feeds = upstream(view, instance.subject)
    try:
        if not feeds:
            return _not_a_source(view, instance, "draws from no supply")
        if instance.missing:
            return _not_a_source(view, instance, f"declares no power_draw from {', '.join(feeds)}")
    except (UnitRefusedError, *PINT_ERRORS):
        names = tuple(sorted({r.name for r in instance.refs()}))
        return _unchecked(view, instance, "is in a unit the unit check refuses", names)
    (supply,), (draw,) = instance.left, instance.right
    if not isinstance(supply, TermRef) or not isinstance(draw, TermRef):
        msg = "a covered supply compares two single quantities"
        raise TypeError(msg)
    try:
        supplied, drawn = _magnitude(view, supply), _magnitude(view, draw)
    except (UnitRefusedError, *PINT_ERRORS):
        names = tuple(sorted({r.name for r in instance.refs()}))
        return _unchecked(view, instance, "is in a unit the unit check refuses", names)
    margin = residual([(draw.spelled(), drawn)], [(supply.spelled(), supplied)])
    if margin >= 0:
        return None
    short = output(-margin, "W")
    shown_supplied, shown_drawn = output(supplied, "W").value, output(drawn, "W").value
    return Observation(
        outcome="fail",
        node=instance.subject,
        module=view.module_of(instance.subject),
        value=short,
        expected=f"a supply of at most the {shown_drawn} W it draws upstream",
        message=(
            f"{instance.subject} supplies {shown_supplied} W to what draws from it but draws "
            f"only {shown_drawn} W from its own supply, {short.value} W short: a stage cannot "
            f"hand out more power than it takes in"
        ),
        details=PowerDetails(deficit=short, contributing=(instance.subject,)),
        quantities=(_ref(view, supply), _ref(view, draw)),
    )


def _amperes(view: GraphView, instance: Instance) -> tuple[TermRef, TermRef]:
    (consumer,), (limit,) = instance.left, instance.right
    if not isinstance(consumer, TermRef) or not isinstance(limit, TermRef):
        msg = "a current headroom compares two single quantities"
        raise TypeError(msg)
    return consumer, limit


def _judge_headroom(view: GraphView, instance: Instance) -> Observation | None:
    """The finding for a consumer whose stall current its supply's current limit cannot carry.

    At stall a brushed motor has no back-EMF, so it draws its stall current, limited only by
    its winding resistance; a supply whose maximum output current is below that cannot start
    or reverse the motor without tripping or exceeding its rating. The limit is the supply's
    peak rating (the catalogue's meaning of ``current_limit``), so a motor run behind current
    limiting below its stall current is not refused by a continuous rating.

    A node holding both quantities is judged against its own limit; a stall current with no
    limit on its node or on a node its edges name is recorded as unchecked.

    A motor's peak stall current, at full duty and its supply's highest voltage, is judged the
    same way under its own relation, where a node holds it: a driver's peak rating and a fuse
    are judged at the peak, while the design sizes for the stall at the command limit's duty.
    Its records say "peak stall current" and "at full duty"; a stall current's say what they
    said before.

    Named limits:

    - **An aggregate node.** A node that holds a consumer's stall current beside some other
      supply's limit is held to that limit too: the relation still holds physically, since
      that supply must carry the stall as well.
    - **Several motors on one limit.** Each is held to the limit alone. Their sum is not
      judged here: where it exceeds the limit, :func:`_judge_together` records it as unchecked.
    - **Paralleled drivers.** A motor naming two drivers is held to each driver's limit alone;
      two 1 A drivers sharing a 1.5 A stall are each refused, though together they carry it.
      The relation does not sum the limits of the supplies one consumer names.
    - **A continuous rating written as ``current_limit``** is read as the peak rating the
      name means, so a stall above it is refused; the evaluation scores that as the stated
      limit, by the author's cited row.
    - **A supply in between.** Only the supply the motor's own edge names is read; a limit
      two hops away, past a regulator that declares none, is not.
    """
    peak = instance.relation.name == "peak_current_limit"
    said = "peak stall" if peak else "stall"
    if instance.missing:
        return Observation(
            outcome="unchecked",
            node=instance.subject,
            module=view.module_of(instance.subject),
            value=None,
            expected=None,
            message=(
                f"the {said} current of {instance.subject} cannot be "
                "checked: no current_limit "
                "is declared on its node or on a node its constrains edges name, so nothing "
                "bounds it"
            ),
            details=UncheckedDetails(quantities=instance.missing),
        )
    consumer, limit = _amperes(view, instance)
    try:
        stall, most = _magnitude(view, consumer), _magnitude(view, limit)
    except (UnitRefusedError, *PINT_ERRORS):
        names = tuple(sorted({r.name for r in instance.refs()}))
        return _unchecked(view, instance, "is in a unit the unit check refuses", names)
    if stall < 0 or most < 0:
        # A current written with a sign is a direction, not a rating: comparing it would
        # let a negative stall current pass under any limit.
        return Observation(
            outcome="unchecked",
            node=instance.subject,
            module=view.module_of(instance.subject),
            value=None,
            expected=None,
            message=(
                f"{instance.expression()} cannot be judged: a negative stall current or "
                "current limit is not a magnitude, so the headroom is not compared"
            ),
            details=UncheckedDetails(quantities=tuple(sorted({r.name for r in instance.refs()}))),
        )
    margin = residual([(limit.spelled(), most)], [(consumer.spelled(), stall)])
    if margin >= 0:
        return None
    over = output(-margin, "A")
    shown_stall, shown_limit = output(stall, "A").value, output(most, "A").value
    whose = (
        f"the {shown_limit} A current limit on its own node"
        if consumer.node == instance.subject
        else f"the {shown_limit} A current limit of {instance.subject}"
    )
    # The peak is the stall at full duty and the supply's highest voltage, and says so.
    at = " at full duty and its supply's highest voltage" if peak else ""
    return Observation(
        outcome="fail",
        node=instance.subject,
        module=view.module_of(instance.subject),
        value=over,
        expected=f"a {said} current of at most the {shown_limit} A current limit",
        message=(
            f"{consumer.node} stalls at {shown_stall} A{at}, more than {whose} by {over.value} A: "
            "at stall a motor has no back-EMF and draws its stall current, which its supply "
            "is not rated to deliver"
        ),
        details=PowerDetails(
            deficit=over,
            contributing=tuple(dict.fromkeys((instance.subject, consumer.node))),
        ),
        quantities=(_ref(view, limit), _ref(view, consumer)),
    )


def _joined_to(view: GraphView, node_id: str) -> set[str]:
    """The interfaces an edge, either way, joins ``node_id`` to."""
    named = {*view.nodes[node_id].constrains, *view.constrained_by(node_id)}
    return {t for t in named if t in view.nodes and view.nodes[t].kind == "interface"}


def _interface_of(view: GraphView, stall: TermRef) -> str | None:
    """The interface whose motor ``stall`` is written for, or ``None``.

    The stall's own node where that is an interface, else an interface that the node is joined to
    and that fixes that very stall. One that fixes another stall fixes another motor.
    """
    if view.nodes[stall.node].kind == "interface":
        return stall.node
    joined = _joined_to(view, stall.node)
    return min((t for t in joined if restates(view, stall.node, t, stall.name)), default=None)


def _names(view: GraphView, node_id: str, among: Collection[str]) -> set[str]:
    """The nodes of ``among`` that ``node_id`` names, straight or through one another."""
    found: set[str] = set()
    ahead = [node_id]
    while ahead:
        named = {t for t in view.nodes[ahead.pop()].constrains if t in among} - found
        found |= named
        ahead.extend(named)
    return found


def _each_once(view: GraphView, stalls: Mapping[TermRef, Fraction]) -> dict[TermRef, Fraction]:
    """``stalls`` without the ones that write others among them again, in the order given.

    A node's edges name what it draws from or belongs to. So a stall on a driver, a battery or a
    module that motors here name is theirs: one of them again, or all of them together. The larger
    of its figure and theirs counts, since not every motor behind it need be written. Two nodes
    that name each other are two motors. An interface takes no part: its edges join and do not
    draw, so what writes it again is told by the value (:func:`_interface_of`).
    """
    at = {t.node: t for t in stalls if view.nodes[t.node].kind != "interface"}
    names = {n: _names(view, n, at) for n in at}
    behind = {n: {m for m in at if n in names[m] and m not in names[n]} for n in at}
    # Each stall still counted, and the node whose figure counts for it: its own to begin with.
    counts_for = {n: n for n in at}
    # What is behind a node has fewer nodes behind it, so it is settled before the node is.
    for whole in sorted(at, key=lambda n: len(behind[n])):
        parts = {counts_for[m] for m in behind[whole] if m in counts_for}
        if not parts:
            continue
        if stalls[at[whole]] > sum(stalls[at[p]] for p in parts):
            counts_for = {n: whole if by in parts else by for n, by in counts_for.items()}
        else:
            del counts_for[whole]
    counted = set(counts_for.values())
    return {t: amps for t, amps in stalls.items() if t.node in counted or t.node not in at}


def _motors(view: GraphView, stalls: Mapping[TermRef, Fraction]) -> dict[TermRef, Fraction]:
    """The stalls on one limit that are loads of their own, in the order given.

    One motor is written in several nodes, and three rules count it once. Each role that reads an
    interface keeps a node joined to it that repeats its figures, so of the roles that write one
    interface's motor again, the one whose stalls come to the most stands for them all. What
    motors draw from or belong to may hold their stall too (:func:`_each_once`). And an interface
    may fix the stall of several motors together: where the other loads joined to it come to what
    is written for it, they are those motors.
    """
    alone: set[TermRef] = set()
    written: dict[str, dict[str, dict[TermRef, Fraction]]] = {}
    for stall, amps in stalls.items():
        node = view.nodes[stall.node]
        fixed_by = _interface_of(view, stall)
        if fixed_by is None:
            alone.add(stall)
        else:
            role = "" if node.kind == "interface" else node.owner_role
            written.setdefault(fixed_by, {}).setdefault(role, {})[stall] = amps
    copies: dict[str, dict[TermRef, Fraction]] = {}
    for interface, roles in written.items():
        by_role = [_each_once(view, own) for own in roles.values()]
        copies[interface] = max(by_role, key=lambda own: sum(own.values()))
    counted = alone.union(*copies.values())
    loads = _each_once(view, {t: amps for t, amps in stalls.items() if t in counted})
    for interface, own in copies.items():
        its = [amps for t, amps in loads.items() if t in own]
        others = [
            amps
            for t, amps in loads.items()
            if t not in own and interface in _joined_to(view, t.node)
        ]
        if holds_within_rounding(sum(its, Fraction(0)) - sum(others), (*its, *others)):
            loads = {t: amps for t, amps in loads.items() if t not in own}
    return loads


def _judge_together(view: GraphView, held: Sequence[Instance]) -> Observation | None:
    """The record of one current limit that covers each stall on it alone and not their sum.

    A driver's rating is often for each of its channels, while a battery or a fuse carries every
    motor at once, and the graph does not say which a limit is. So the sum is neither passed nor
    refused: the record names the motors and leaves it unchecked. ``None`` where they fit
    together, and where one does not fit alone, is in a refused unit or is negative: the record
    of its own headroom says that.
    """
    pairs = [_amperes(view, i) for i in held]
    stall, limit = pairs[0]
    subject = limit.node
    try:
        most = _magnitude(view, limit)
        stalls = {t: _magnitude(view, t) for t, _ in pairs}
    except (UnitRefusedError, *PINT_ERRORS):
        return None
    if any(not 0 <= amps <= most for amps in stalls.values()):
        return None
    motors = _motors(view, stalls)
    total = sum(motors.values(), Fraction(0))
    if total <= most:
        return None
    said = "peak stall" if held[0].relation.name == "peak_current_limit" else "stall"
    each = ", ".join(f"{t.node} {output(amps, 'A').value} A" for t, amps in motors.items())
    return Observation(
        outcome="unchecked",
        node=subject,
        module=view.module_of(subject),
        value=None,
        expected=None,
        message=(
            f"the {said} currents on {subject} cannot be judged together: {each} come to "
            f"{output(total, 'A').value} A, more than its {output(most, 'A').value} A current "
            "limit, which covers each of them alone; the graph does not say whether that limit "
            "is for each or for all of them"
        ),
        details=UncheckedDetails(quantities=(limit.name, stall.name)),
    )


def _judge_discharge(view: GraphView, instance: Instance) -> Observation | None:
    """The finding for a store rated to discharge faster than any store class can."""
    (rating,), (stored,) = instance.left, instance.right
    if not isinstance(rating, TermRef) or not isinstance(stored, Scaled):
        msg = "a discharge rate compares a rating with a scaled stored energy"
        raise TypeError(msg)
    try:
        watts = _magnitude(view, rating)
        joules = measured(view, stored.ref).magnitude
        bound = scaled(view, stored).magnitude
    except (UnitRefusedError, *PINT_ERRORS):
        names = tuple(sorted({r.name for r in instance.refs()}))
        return _unchecked(view, instance, "is in a unit the unit check refuses", names)
    margin = residual([(stored.spelled(), bound)], [(rating.spelled(), watts)])
    if margin >= 0:
        return None
    over = output(-margin, "W")
    shown_wh = output(joules / SECONDS_PER_HOUR, "W*h").value
    rate = output(watts * SECONDS_PER_HOUR / joules, "1/h").value
    return Observation(
        outcome="fail",
        node=instance.subject,
        module=view.module_of(instance.subject),
        value=over,
        expected=(
            f"a maximum continuous discharge of at most {output(bound, 'W').value} W "
            f"({stored.factor} per hour times {shown_wh} W*h)"
        ),
        message=(
            f"{instance.subject} stores {shown_wh} W*h and declares a maximum continuous "
            f"discharge of {output(watts, 'W').value} W, a rate of {rate} per hour; no class of "
            f"energy store the catalogue confirms can give more than {stored.factor} per hour "
            f"of what it stores ({FASTEST.name}), so the rating exceeds what it stores allows "
            f"by {over.value} W"
        ),
        details=PowerDetails(deficit=over, contributing=(instance.subject,)),
        quantities=tuple(_ref(view, r) for r in instance.refs()),
    )


JUDGES = {
    "power_budget": _judge,
    "supply_covered": _judge_covered,
    "source_rating": _judge_rating,
    "current_limit": _judge_headroom,
    "peak_current_limit": _judge_headroom,
    "discharge_rate": _judge_discharge,
}
#: Relations about one node's own numbers: at module scope they are judged for
#: every node the attempt affected, not only for modules.
OWN = {"supply_covered", "source_rating", "discharge_rate"}
#: Relations between two components: at module scope they are judged wherever the
#: attempt affected either side.
BETWEEN = {"current_limit", "peak_current_limit"}
SECONDS_PER_HOUR = Fraction(3600)


def _limits(formed: Iterable[Instance], reached: Iterable[Instance]) -> list[list[Instance]]:
    """Every headroom of each current limit that ``reached`` holds one of, limit by limit.

    A limit is judged together with every stall on it, those the attempt did not reach included.
    """
    held: dict[tuple[str, str], list[Instance]] = {
        (i.relation.name, i.subject): []
        for i in reached
        if i.relation.name in BETWEEN and not i.missing
    }
    for i in formed:
        if (i.relation.name, i.subject) in held:
            held[i.relation.name, i.subject].append(i)
    return list(held.values())


def run(ctx: CheckContext) -> CheckRun:
    """Balance every supply in scope against its consumers, and against what it draws."""
    view = ctx.view
    formed = [i for i in instances(view) if i.relation.name in JUDGES]
    budgets = formed
    if ctx.scope == "module":
        touched = set(view.modules_touched())
        near = touched | set(view.affected())
        budgets = [
            i
            for i in budgets
            if (i.nodes() & near if i.relation.name in BETWEEN else set())
            or i.subject in (near if i.relation.name in OWN else touched)
        ]
    judged = [(i, JUDGES[i.relation.name](view, i)) for i in budgets]
    together = [_judge_together(view, held) for held in _limits(formed, budgets)]
    observations = [o for o in (*(o for _, o in judged), *together) if o is not None]
    # Evaluated means judged: a relation with a term missing, or one left unchecked because
    # a side is in a refused unit, was recorded and not compared, so it is not counted.
    evaluated = sum(
        1 for i, o in judged if not i.missing and (o is None or o.outcome != "unchecked")
    )
    return CheckRun(tool=TOOL, evaluated=evaluated, observations=tuple(observations))
