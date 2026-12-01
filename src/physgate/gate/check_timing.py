"""Check 9, the firmware timing budget: declared timing figures against their period and ceiling.

A firmware module declares how long one update takes, how often it runs, how much of the
processor its tasks use and how long a sample waits before its command is applied; a plan
declares the ceilings. This check compares those declared numbers, exactly, in fractions,
with no allowance:

- **an update fits its period**: ``update_execution_time * update_rate <= 1`` on one node;
- **the utilisation covers the update**: ``update_execution_time * update_rate <=
  cpu_utilisation`` on one node, so a declared total never undercounts the update's own share;
- **the utilisation is within its limit** and **the delay is within its budget**:
  ``cpu_utilisation <= cpu_utilisation_limit`` and ``computation_delay <=
  computation_delay_budget``, the ceiling read on the same node and on every node its
  ``constrains`` edges name. A ceiling on an interface node is judged like any other: that is
  where a plan writes one. The figure is what a finding asks to be repaired; the finding says
  which node holds the ceiling and who wrote it, as recorded, never assuming it is the plan's;
- **the rate-monotonic bound**, where a node declares ``periodic_task_count`` n beside its
  utilisation U: U above 1 fails; ``(1 + U/n)**n <= 2``, which is the bound
  ``U <= n(2**(1/n) - 1)`` with no root taken, passes; anything between is recorded as
  unchecked, because the bound is sufficient and not necessary.

**An instance it cannot judge is recorded unchecked, naming the rule and why, and never
passed:** an input the graph does not give, a ceiling nothing is held to, a figure no ceiling
bounds, an input in a unit the unit check refuses, a negative time (the catalogue reads these
names as times, which it holds to no sign, and no execution time, delay or budget is below
zero), an update rate of zero (an update that never runs has no period to fit), a task count
that is not a whole number of at least 1 or is above :data:`MAX_TASKS`, and a utilisation the
bound does not decide.

**What a pass means.** The declared numbers fit the declared budget, and nothing more. The
gate runs no program and reads only the journal: it does not read a simulator, it does not
know whether a declared figure was measured, and a measured maximum covers only the paths
that were run, so no worst-case execution time is bounded here and no schedule is proven.

The instances are formed here and nowhere else. The unit check never reads them: it holds
each name to its kind, as it does every catalogued name, and a refusal there is its own.
This check never decides whether its failure blocks; the registry's table does, and it warns.

At module scope an instance is judged where it reads a node the attempt could have changed,
or where its anchor's edges name one; at system scope everywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import get_args

from physgate.gate.catalogue import KINDS, QUANTITIES, RELATIONS
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.relations import TermRef, measured, output
from physgate.gate.result import CheckRun, Observation, RuleCount
from physgate.gate.units import PINT, PINT_ERRORS, UnitRefusedError
from physgate.orchestrator.protocols import (
    LawInput,
    NumericOutput,
    QuantityRef,
    TimingDetails,
    TimingRule,
    UncheckedDetails,
)

TOOL = f"exact rational arithmetic on the declared timing figures; {PINT}"

#: The rules, in the order their records are written.
RULES: tuple[TimingRule, ...] = get_args(TimingRule)

EXECUTION_TIME = "update_execution_time"
RATE = "update_rate"
UTILISATION = "cpu_utilisation"
TASK_COUNT = "periodic_task_count"

#: Each declared figure held to a declared ceiling: the figure, its ceiling, and the rule.
CEILINGS: tuple[tuple[str, str, TimingRule], ...] = (
    (UTILISATION, "cpu_utilisation_limit", "utilisation_within_limit"),
    ("computation_delay", "computation_delay_budget", "delay_within_budget"),
)

#: The most periodic tasks the bound is evaluated for. The power is taken exactly, so its cost
#: grows with the count, the count is a number a session wrote, and the gate runs on every
#: call; a larger count is recorded as unchecked, never judged by an approximation.
MAX_TASKS = 256

#: The unit both sides of each rule are shown in.
_UNITS: dict[TimingRule, str] = {
    "update_fits_period": "dimensionless",
    "utilisation_covers_update": "dimensionless",
    "utilisation_within_limit": "dimensionless",
    "delay_within_budget": "s",
    "rate_monotonic_bound": "dimensionless",
}


@dataclass(frozen=True)
class TimingInstance:
    """One timing rule at one place in the graph.

    ``inputs`` are the quantities the rule reads here that the graph gives, the left side's
    first; ``missing`` are the names it needs here and the graph does not give, with ``why``
    saying where they were looked for.
    """

    rule: TimingRule
    #: The node the instance is about: the one that declares the figure, or a ceiling alone.
    anchor: str
    inputs: tuple[TermRef, ...]
    missing: tuple[str, ...] = ()
    why: str | None = None

    def nodes(self) -> frozenset[str]:
        """Every node the instance reads, its anchor included."""
        return frozenset({self.anchor, *(r.node for r in self.inputs)})

    def names(self) -> tuple[str, ...]:
        """Every quantity name the instance reads or needs, each once."""
        return tuple(dict.fromkeys([*(r.name for r in self.inputs), *self.missing]))


def _ceilings(view: GraphView, node_id: str, limit: str) -> tuple[str, ...]:
    """The nodes that hold ``limit`` for ``node_id``: itself, then each node its edges name."""
    node = view.nodes[node_id]
    held = [node_id, *node.constrains]
    return tuple(
        dict.fromkeys(n for n in held if n in view.nodes and limit in view.nodes[n].quantities)
    )


def _held_to(view: GraphView, node_id: str, value: str) -> bool:
    """Whether any figure is held to the ceiling on ``node_id``: its own, or a constrainer's."""
    if value in view.nodes[node_id].quantities:
        return True
    return any(value in view.nodes[n].quantities for n in view.constrained_by(node_id))


def instances(view: GraphView) -> list[TimingInstance]:
    """Every timing instance in the graph, in node order and, on a node, in rule order."""
    found: list[TimingInstance] = []
    for node_id, node in view.nodes.items():
        q = node.quantities
        here = [TermRef(node_id, name) for name in (EXECUTION_TIME, RATE) if name in q]
        absent = tuple(name for name in (EXECUTION_TIME, RATE) if name not in q)
        if EXECUTION_TIME in q:
            found.append(
                TimingInstance(
                    rule="update_fits_period",
                    anchor=node_id,
                    inputs=tuple(here),
                    missing=absent,
                    why=_on_the_node(absent),
                )
            )
        if UTILISATION in q:
            found.append(
                TimingInstance(
                    rule="utilisation_covers_update",
                    anchor=node_id,
                    inputs=(*here, TermRef(node_id, UTILISATION)),
                    missing=absent,
                    why=_on_the_node(absent),
                )
            )
        for value, limit, rule in CEILINGS:
            if value in q:
                holders = _ceilings(view, node_id, limit)
                found.extend(
                    TimingInstance(
                        rule=rule,
                        anchor=node_id,
                        inputs=(TermRef(node_id, value), TermRef(holder, limit)),
                    )
                    for holder in holders
                )
                if not holders:
                    found.append(
                        TimingInstance(
                            rule=rule,
                            anchor=node_id,
                            inputs=(TermRef(node_id, value),),
                            missing=(limit,),
                            why=(
                                f"no {limit} is declared on its node or on a node its "
                                "constrains edges name"
                            ),
                        )
                    )
            if limit in q and not _held_to(view, node_id, value):
                found.append(
                    TimingInstance(
                        rule=rule,
                        anchor=node_id,
                        inputs=(TermRef(node_id, limit),),
                        missing=(value,),
                        why=(
                            f"no {value} is declared on its node or on a node whose "
                            "constrains edge names it, so nothing is held to the ceiling yet"
                        ),
                    )
                )
        if TASK_COUNT in q:
            has = UTILISATION in q
            found.append(
                TimingInstance(
                    rule="rate_monotonic_bound",
                    anchor=node_id,
                    inputs=(
                        *((TermRef(node_id, UTILISATION),) if has else ()),
                        TermRef(node_id, TASK_COUNT),
                    ),
                    missing=() if has else (UTILISATION,),
                    why=_on_the_node(() if has else (UTILISATION,)),
                )
            )
    return found


def _on_the_node(absent: tuple[str, ...]) -> str | None:
    if not absent:
        return None
    return f"it declares no {', '.join(absent)}, which the rule reads on the same node"


def _in_scope(view: GraphView, instance: TimingInstance, near: set[str]) -> bool:
    """An instance reading a node the attempt affected, or anchored on one whose edges do."""
    return bool(near & instance.nodes()) or bool(near & set(view.nodes[instance.anchor].constrains))


def _canonical(name: str) -> str:
    return KINDS[QUANTITIES[name].kind].canonical


def _unchecked(
    view: GraphView, instance: TimingInstance, why: str, names: tuple[str, ...]
) -> Observation:
    return Observation(
        outcome="unchecked",
        node=instance.anchor,
        module=view.module_of(instance.anchor),
        value=None,
        expected=None,
        message=f"the timing rule {instance.rule} cannot be judged at {instance.anchor}: {why}",
        details=UncheckedDetails(quantities=names, rule=instance.rule),
    )


@dataclass(frozen=True)
class _Sides:
    """Both sides of one judged instance, and the instance as an expression over nodes."""

    left: Fraction
    right: Fraction
    expression: str
    #: Every input in its kind's canonical unit, as the sides were evaluated.
    values: dict[TermRef, Fraction]


def _sides(instance: TimingInstance, values: dict[TermRef, Fraction]) -> _Sides | str:
    """Both sides of the instance, or why the rule decides nothing here.

    Every comparison is ``left <= right``. For the rate-monotonic bound the sides returned
    are the utilisation and 1, the one comparison whose failure is a finding; the sufficient
    bound itself either holds, and the instance passes, or decides nothing.
    """
    refs = instance.inputs
    if instance.rule in ("update_fits_period", "utilisation_covers_update"):
        time, rate = refs[0], refs[1]
        load = values[time] * values[rate]
        product = f"{time.spelled()} * {rate.spelled()}"
        if instance.rule == "update_fits_period":
            return _Sides(load, Fraction(1), f"{product} <= 1", values)
        total = refs[2]
        return _Sides(load, values[total], f"{product} <= {total.spelled()}", values)
    if instance.rule in ("utilisation_within_limit", "delay_within_budget"):
        figure, ceiling = refs
        return _Sides(
            values[figure],
            values[ceiling],
            f"{figure.spelled()} <= {ceiling.spelled()}",
            values,
        )
    utilisation, tasks = refs
    used, count = values[utilisation], values[tasks]
    if count.denominator != 1 or count < 1:
        return f"{TASK_COUNT} is {float(count):g}, not a whole number of at least 1"
    if count > MAX_TASKS:
        return (
            f"{TASK_COUNT} is {int(count)}, above the {MAX_TASKS} tasks the bound is "
            "evaluated exactly for"
        )
    if used > 1 or (1 + used / count) ** int(count) <= 2:
        return _Sides(used, Fraction(1), f"{utilisation.spelled()} <= 1", values)
    return (
        f"{UTILISATION} {float(used):g} is above the rate-monotonic bound for {int(count)} "
        "task(s) and at most 1: the bound is sufficient, not necessary, so it decides nothing "
        "here, and an exact response-time test is needed"
    )


def _inputs(
    view: GraphView, instance: TimingInstance, values: dict[TermRef, Fraction]
) -> tuple[LawInput, ...]:
    """Every input of the instance as declared and as evaluated, with its own provenance."""
    found = []
    for ref in instance.inputs:
        q = view.nodes[ref.node].quantities[ref.name]
        found.append(
            LawInput(
                node_id=ref.node,
                name=ref.name,
                declared=NumericOutput(value=q.value, unit=q.unit),
                canonical=output(values[ref], _canonical(ref.name)),
                source=q.source,
                written_by=q.written_by,
            )
        )
    return tuple(found)


def _judge(view: GraphView, instance: TimingInstance) -> Observation | _Sides:
    """An unchecked record, or both sides of an instance that was judged."""
    if instance.missing:
        why = instance.why or f"it declares no {', '.join(instance.missing)}"
        return _unchecked(view, instance, why, instance.names())
    values: dict[TermRef, Fraction] = {}
    refused: list[str] = []
    for ref in instance.inputs:
        try:
            values[ref] = measured(view, ref).magnitude
        except (UnitRefusedError, *PINT_ERRORS):
            refused.append(ref.name)
    if refused:
        names = tuple(dict.fromkeys(refused))
        why = f"{', '.join(names)} is in a unit or of a sign the unit check refuses"
        return _unchecked(view, instance, why, names)
    negative = tuple(dict.fromkeys(ref.name for ref in instance.inputs if values[ref] < 0))
    if negative:
        why = f"{', '.join(negative)} is negative, which no such figure is"
        return _unchecked(view, instance, why, negative)
    # A rate of zero would make the update's share zero and pass both rules on a loop that never
    # runs: like a negative time, a figure no running update has.
    reads_rate = instance.rule in ("update_fits_period", "utilisation_covers_update")
    if reads_rate and values[instance.inputs[1]] == 0:
        why = f"{RATE} is 0, so the update has no period"
        return _unchecked(view, instance, why, (RATE,))
    sides = _sides(instance, values)
    if isinstance(sides, str):
        return _unchecked(view, instance, sides, instance.names())
    return sides


def _failure(view: GraphView, instance: TimingInstance, sides: _Sides, judged: int) -> Observation:
    """The record of a timing rule that does not hold at one instance."""
    relation = RELATIONS[instance.rule]
    unit = _UNITS[instance.rule]
    inputs = _inputs(view, instance, sides.values)
    left, right = output(sides.left, unit), output(sides.right, unit)
    excess = output(sides.left - sides.right, unit)
    declared = "; ".join(
        f"{i.name} of {i.node_id} is declared as {i.declared.value} {i.declared.unit}"
        for i in inputs
    )
    repair = ""
    if instance.rule in ("utilisation_within_limit", "delay_within_budget"):
        held = inputs[1]
        where = "the figure's own node" if held.node_id == instance.anchor else held.node_id
        repair = (
            f" The ceiling is held on {where} and was written by {held.written_by}; "
            f"{instance.anchor}, which declares the figure, repairs it."
        )
    return Observation(
        outcome="fail",
        node=instance.anchor,
        module=view.module_of(instance.anchor),
        value=excess,
        expected=sides.expression,
        message=(
            f"the timing rule {instance.rule} does not hold at {instance.anchor}: "
            f"{sides.expression}, and {left.value} {unit} <= {right.value} {unit} is false, by "
            f"{excess.value} {unit}; {declared}. These are the declared numbers, compared with "
            f"no allowance.{repair}"
        ),
        details=TimingDetails(
            rule=instance.rule,
            statement=relation.statement,
            source=relation.source,
            expression=sides.expression,
            inputs=inputs,
            left=left,
            right=right,
            excess=excess,
            evaluated=judged,
        ),
        quantities=tuple(
            QuantityRef(
                node_id=i.node_id, name=i.name, value=i.declared.value, unit=i.declared.unit
            )
            for i in inputs[:3]
        ),
    )


def run(ctx: CheckContext) -> CheckRun:
    """Judge every timing instance in scope, each rule counted on its own."""
    view = ctx.view
    near = None if ctx.scope == "system" else set(view.affected()) | set(view.modules_touched())
    in_scope = [i for i in instances(view) if near is None or _in_scope(view, i, near)]
    observations: list[Observation] = []
    counts: list[RuleCount] = []
    for rule in RULES:
        of_rule = [i for i in in_scope if i.rule == rule]
        if not of_rule:
            continue
        judged = 0
        failed: list[tuple[TimingInstance, _Sides]] = []
        for instance in of_rule:
            verdict = _judge(view, instance)
            if isinstance(verdict, Observation):
                observations.append(verdict)
                continue
            judged += 1
            if verdict.left > verdict.right:
                failed.append((instance, verdict))
        observations.extend(_failure(view, i, sides, judged) for i, sides in failed)
        counts.append(RuleCount(rule=rule, evaluated=judged))
    return CheckRun(
        tool=TOOL,
        evaluated=sum(c.evaluated for c in counts),
        observations=tuple(observations),
        rule_evaluated=tuple(counts),
    )
