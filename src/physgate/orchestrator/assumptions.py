"""What a run that admits assumptions tells its sessions, refuses before the gate, and lists after.

A role whose issued specification lacks an input a check needs may, in such a run, state an
assumption for it: a quantity on a node of its own under the reserved source, with the record of
why the value is defensible (:class:`~physgate.state.schema.Assumed`). Its reviewer accepts or
rejects each one; a person owns every one the run kept, and nothing marks one verified.

This module holds the parts that are code's alone, each a pure function the loop calls:

- :data:`RULE`, joined to every role session's instruction in such a run, the first attempt's
  too (:func:`with_rule`);
- the refusals made before the gate (:func:`refusals`, :func:`too_many`, :func:`repeats`), each
  spending an attempt as any refused change does, of what the run's records identify: an
  assumed quantity on an interface node, or under a name an interface the node is joined to
  holds; on a cross node, unless the role owns the cross nodes; over a quantity a person
  declared or the decomposition's graph holds; under a catalogued result's name or one the
  role's sign-off binds; a value once assumed in the run written back without its record; one
  stated again as its review rejected it; more than one attempt may state. Whether any other
  assumed quantity is an input or a result is the paired reviewer's judgement, and a person
  sees every one the run kept. A run that admits none refuses every assumed quantity where it
  always did (``apply.read_proposals``, the store's write), so its records read as before;
- the stated list an attempt's reviewer judges (:func:`stated`);
- the list a person reads at the end (:func:`kept`): every assumed value the merged graph holds,
  with how it got there.

Nothing here changes what the gate or a contract reads: an assumed value is a value.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import ValidationError

from physgate.hooks.graph import CROSS_DOMAIN, INTERFACE_KIND
from physgate.orchestrator.protocols import (
    MAX_STATED,
    AssumptionClass,
    AssumptionVerdict,
    ReturnedPlain,
    StatedAssumption,
)
from physgate.state.schema import ASSUMED_SOURCE, Quantity

#: What every role session of a run that admits assumptions is told, after anything else it is.
RULE = (
    "This run admits assumptions. Where the issued specification lacks an input a check of your "
    "work needs and a defensible value for it exists, you may state an assumption in place of "
    "stopping: write the quantity on a node of your own, under the source "
    f'"{ASSUMED_SOURCE}", with an "assumed" record of "basis", "reason", "affects" and, for a '
    'deferred measurement, "acceptance_test". The basis is one of "source" (a cited document '
    'other than the specification, named in the reason), "conservative_bound" (a value on the '
    'safe side of every check it feeds, with why) or "deferred_measurement" (a value to be '
    "measured at integration, with the test that will measure it). The reason is one line; "
    '"affects" names the criteria, rubric items or node ids the value feeds, at least one. Your '
    "reviewer accepts or rejects each assumption, and a person owns every one the run keeps. "
    "Assume only an input: never a value the specification or the design state gives, a "
    "quantity of an interface node or one an interface your node joins holds, a quantity of a "
    "cross node unless your role owns the cross nodes, a value a person declared or a sign-off "
    "of your role binds, a result your work computes or measures, a limit, or a quantity an "
    "acceptance criterion's evidence rests on. Code refuses those its records identify; your "
    "reviewer rejects the rest, and a deferred measurement is never one of your work's own "
    "figures. Where no defensible value exists, where the specification contradicts "
    "itself, or where the value is a threshold or a margin only the person sets, assume nothing: "
    "say so in your limits statement, and it goes to a person."
)

#: A quantity name a finding may quote.
_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
#: The refusal's words, for a finding's text: each names its rule.
_ON_AN_INTERFACE = "is assumed on an interface node: an interface holds only what the plan gave"
_UNDER_AN_INTERFACE = (
    "is assumed under the name of a quantity interface {interface} holds, which the node "
    "constrains: an assumption never stands in for what an interface gives"
)
_ON_A_CROSS_NODE = "is assumed on a cross node, whose quantities only {owner} assumes"
_DECLARED = "is assumed over a value a person declared"
_DROPPED = (
    "is held as assumed, or was in this run, and the proposal writes it without a real "
    "assumption record: within a run an assumed value stays assumed, stated again with its "
    "record or deleted, until a person declares it"
)
_REPEATED = (
    "is stated again as a review rejected it, with the same value, unit and basis: change what "
    "the rejection names, or decide the value"
)
_A_RESULT = (
    "is assumed, and its name is a result: a value read off the work's own analysis or "
    "simulation is computed, never assumed"
)
_SIGNED = (
    "is assumed, and a person's sign-off of this role shows it: a value a person signs is "
    "decided, never assumed"
)
_GIVEN = (
    "is assumed over a value the decomposition's graph already holds: the specification gives "
    "it, so the work uses it"
)
_MALFORMED = "carries an assumption record that is not one: {why}"


def with_rule(instruction: str | None) -> str:
    """``instruction`` with :data:`RULE` after it, or the rule alone where there is none."""
    return RULE if instruction is None else f"{instruction}\n\n{RULE}"


def assumed_in(payload: Mapping[str, Any]) -> list[tuple[str, Mapping[str, Any]]]:
    """Every quantity of ``payload`` that carries an assumption record, by name, sorted."""
    quantities = payload.get("quantities")
    if not isinstance(quantities, Mapping):
        return []
    return sorted(
        (str(name), q)
        for name, q in quantities.items()
        if isinstance(q, Mapping) and ("assumed" in q or q.get("source") == ASSUMED_SOURCE)
    )


def refusals(
    proposals: Sequence[Mapping[str, Any]],
    *,
    role: str,
    cross_owners: tuple[str, ...],
    given: Iterable[tuple[str, str]],
    declared: Iterable[tuple[str, str]],
    interfaces: Mapping[str, Mapping[str, Any]],
    nodes: Mapping[str, Mapping[str, Any]] | None = None,
    signed: Iterable[str] = (),
    ever: Iterable[tuple[str, str]] = (),
) -> list[tuple[str, str]]:
    """Each assumed quantity of ``proposals`` refused before the gate: ``(node id, reason)``.

    Each record is held whole first, with its node id, quantity name and unit, which its reviewer is
    shown. ``given`` names each ``(node, quantity)`` the decomposition's graph holds, ``declared``
    each a person declared, and ``interfaces`` each interface node as the run holds it, by its id;
    ``cross_owners`` is who owns the cross nodes. ``nodes`` is the graph as the run holds it, by id:
    a node the graph holds is judged by its held kind, domain and edges as well as the proposal's,
    so a proposal that drops an edge or changes its kind does not slip an assumption past them. In
    order of the proposals, then of the quantities' names; empty when nothing is refused.
    """
    held, owned, shown = set(given), set(declared), set(signed)
    assumed_ever = set(ever)
    found: list[tuple[str, str]] = []
    for payload in proposals:
        node_id = str(payload.get("id"))
        before = (nodes or {}).get(node_id, {})
        found += _dropped(payload, before, node_id, assumed_ever, owned)
        for name, quantity in assumed_in(payload):
            where = f"{_shown_node(node_id)}: quantity {_shown(name)} "
            why = _refusal(payload, before, node_id, name, quantity, role, cross_owners, interfaces)
            if why is None and is_result(name):
                why = _A_RESULT
            if why is None and name in shown:
                why = _SIGNED
            if why is None and (node_id, name) in owned:
                why = _DECLARED
            if why is None and (node_id, name) in held:
                why = _GIVEN
            if why is not None:
                found.append((node_id, where + why))
    return found


def _results() -> frozenset[str]:
    """The names the gate's catalogue reads off an analysis record: each a computed result."""
    from physgate.gate.catalogue import EXTRACTORS, QUANTITIES
    from physgate.state.schema import FREQUENCY_EXTRACTORS

    read = {name for name, entry in QUANTITIES.items() if entry.source == EXTRACTORS}
    return frozenset(read | set(FREQUENCY_EXTRACTORS))


#: Every name that is a computed result, from the catalogue's own entries, never listed here.
RESULTS = _results()


def is_result(name: str) -> bool:
    """Whether ``name`` is a result the catalogue's records identify, as the gate reads names.

    The name itself, or the name with the catalogue's qualifier words taken off its end one at a
    time (``phase_margin_min``, ``gain_margin_upper_max``, ``stability_margin_measured``), or a
    longer name one of those ends (``loop_phase_margin``). Only what the records identify: the
    catalogue marks no entry a result, a margin or a limit but by the extractors' source, and a
    relation names its bound side only in its statement's words, so any other name is the
    reviewer's to judge.
    """
    from physgate.gate.catalogue import QUALIFIERS

    rest = name
    while True:
        if rest in RESULTS or any(rest.endswith(f"_{result}") for result in RESULTS):
            return True
        stripped = next(
            (rest[: -len(q)] for q in QUALIFIERS if rest.endswith(q) and len(rest) > len(q)), None
        )
        if stripped is None:
            return False
        rest = stripped


def _dropped(
    payload: Mapping[str, Any],
    before: Mapping[str, Any],
    node_id: str,
    ever: set[tuple[str, str]],
    declared: set[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Each quantity once assumed in the run that ``payload`` writes without a real record.

    Within a run a value once held as assumed stays assumed: a session states it again with its
    record (its value, basis and reason may change, and its reviewer judges it again) or deletes
    it, and a deleted one does not come back plain. Only a person's declaration writes it as
    decided. ``ever`` is each ``(node, quantity)`` the run's journal has held with a record, and
    ``before`` the node as held now. A record is real only where the quantity validates as one
    with the reserved source: a key that is null, empty or of another type is no record.
    """
    kept = payload.get("quantities")
    if not isinstance(kept, Mapping):
        return []
    names = {name for name, _ in assumed_in(before)} | {q for n, q in ever if n == node_id}
    return [
        (node_id, f"{_shown_node(node_id)}: quantity {_shown(name)} {_DROPPED}")
        for name in sorted(names)
        if name in kept and (node_id, name) not in declared and not _a_record(kept[name])
    ]


def returned_plain(
    proposals: Sequence[Mapping[str, Any]], earlier: Mapping[str, AssumptionClass | None]
) -> tuple[ReturnedPlain, ...]:
    """Each quantity of ``proposals`` an earlier attempt stated as assumed, now written plain.

    ``earlier`` is each earlier stated assumption's id with its review's class. Not refused: the
    attempt may have computed or sourced the value since; its reviewer is shown it to check.
    Sorted by node and quantity.
    """
    found: list[ReturnedPlain] = []
    for payload in proposals:
        node_id = str(payload.get("id"))
        quantities = payload.get("quantities")
        if not isinstance(quantities, Mapping):
            continue
        for name, quantity in quantities.items():
            key = f"{node_id}:{name}"
            if key in earlier and not _a_record(quantity):
                try:
                    found.append(
                        ReturnedPlain(node_id=node_id, quantity=str(name), classed_as=earlier[key])
                    )
                except ValidationError:
                    continue  # an id that is not one is shown nowhere
    return tuple(sorted(found, key=lambda one: (one.node_id, one.quantity)))


def _a_record(quantity: object) -> bool:
    """Whether ``quantity`` is a whole quantity with a real assumption record."""
    if not isinstance(quantity, Mapping):
        return False
    try:
        whole = Quantity.model_validate(dict(quantity))
    except ValidationError:
        return False
    return whole.assumed is not None and whole.source == ASSUMED_SOURCE


def _shown_node(node_id: str) -> str:
    """A node id as a finding may quote it: only a node id is quoted."""
    from physgate.state.schema import NODE_ID_PATTERN

    return node_id if NODE_ID_PATTERN.fullmatch(node_id) else "(an id that is not a node id)"


#: The assumptions one attempt states at most where its run names no number.
EARLIER_STATED = 16


def too_many(
    stated_now: Sequence[StatedAssumption], *, limit: int = EARLIER_STATED
) -> list[tuple[str, str]]:
    """The refusal of an attempt that states more assumptions than its run allows, or none.

    ``limit`` is the run's ``limits.assumptions_per_change``, at most :data:`MAX_STATED`. Every
    place that shows an attempt's assumptions shows them all, so an attempt over the limit is
    refused whole, before the gate and before any reviewer, and spends the attempt.
    """
    limit = min(limit, MAX_STATED)
    if len(stated_now) <= limit:
        return []
    nodes = sorted({one.node_id for one in stated_now})
    why = (
        f"states {len(stated_now)} assumptions, and an attempt states at most {limit}: "
        "decide the values the work rests on, or state fewer"
    )
    return [(node_id, f"{node_id}: {why}") for node_id in nodes]


def repeats(
    stated_now: Sequence[StatedAssumption], rejected: Iterable[StatedAssumption]
) -> list[tuple[str, str]]:
    """Each assumption stated again unchanged after an earlier attempt's review rejected it.

    Unchanged is the same quantity of the same node, with the same value, unit and basis: a
    repeat spends the attempt without asking the reviewer again. ``rejected`` holds earlier
    attempts' alone, so an attempt taken over at a resume, which states its own again, is no
    repeat. ``(node id, reason)`` each, in the order stated.
    """
    seen = {(one.id, one.value, one.unit, one.assumed.basis) for one in rejected}
    return [
        (one.node_id, f"{one.id}: {_REPEATED}")
        for one in stated_now
        if (one.id, one.value, one.unit, one.assumed.basis) in seen
    ]


def _shown(name: str) -> str:
    """A quantity's name as a finding may quote it: only a plain identifier is quoted."""
    return repr(name) if _NAME.fullmatch(name) else "(a name that is not an identifier)"


def _problem(exc: ValidationError) -> str:
    """Where a record breaks the schema and how, in code's words alone.

    A finding a later session and a person read quotes nothing the session wrote: a field name
    the session chose (an extra key) is shown only when it is an identifier, a list index as a
    number, and the schema's own message, which can repeat the value it refused, is never shown;
    its error kind is, a fixed code of the validator.
    """
    first = exc.errors()[0]
    parts = [
        str(part)
        if isinstance(part, int) or _NAME.fullmatch(str(part))
        else "(a key that is not an identifier)"
        for part in first["loc"]
    ]
    kind = str(first["type"])
    shown = _KINDS.get(kind, kind if _NAME.fullmatch(kind) else "a rule of the record")
    return f"{'.'.join(parts) or 'the record'}: {shown}"


#: The schema's error kinds a refusal names in words; any other is named by its code.
_KINDS = {
    "extra_forbidden": "a field the record does not have",
    "missing": "a field the record requires is missing",
    "value_error": "a rule of the record does not hold (see the rule sessions are told)",
    "literal_error": "not one of the values the field takes",
    "string_pattern_mismatch": "not of the characters the field takes",
    "too_short": "too few entries",
    "too_long": "too long",
    "string_too_long": "too long",
}


def _joined(
    contract: Mapping[str, Any],
    node_id: str,
    payload: Mapping[str, Any],
    before: Mapping[str, Any],
) -> bool:
    """Whether the node is joined to the interface ``contract``, as the contract clause joins one.

    The clause's own join (:func:`~physgate.contracts.clause.joined`), over the node as proposed
    with every edge it holds and every edge it proposes: a node names the interface in its
    ``constrains``, or the interface names the node in its own. One join, so this check and the
    clause never disagree on which value an interface takes.
    """
    from physgate.contracts.clause import joined
    from physgate.state.schema import Node

    edges = [*(payload.get("constrains") or ()), *(before.get("constrains") or ())]
    node = {**payload, "constrains": list(dict.fromkeys(str(edge) for edge in edges))}
    try:
        interface = Node.model_validate(dict(contract))
        mine = Node.model_validate(node)
    except ValidationError:
        # A node that does not validate is joined wherever either side names the other.
        named = contract.get("constrains") or ()
        return str(contract.get("id")) in node["constrains"] or node_id in named
    return node_id in joined(interface, mine.owner_role, {node_id: mine})


def _refusal(  # noqa: PLR0913 - the rules read the node as proposed and as held, and the run
    payload: Mapping[str, Any],
    before: Mapping[str, Any],
    node_id: str,
    name: str,
    quantity: Mapping[str, Any],
    role: str,
    cross_owners: tuple[str, ...],
    interfaces: Mapping[str, Mapping[str, Any]],
) -> str | None:
    try:
        whole = Quantity.model_validate(dict(quantity))
        if whole.assumed is not None:
            StatedAssumption(
                node_id=node_id,
                quantity=name,
                value=whole.value,
                unit=whole.unit,
                assumed=whole.assumed,
            )
    except ValidationError as exc:
        return _MALFORMED.format(why=_problem(exc))
    if INTERFACE_KIND in (payload.get("kind"), before.get("kind")):
        return _ON_AN_INTERFACE
    for interface in sorted(interfaces):
        contract = interfaces[interface]
        if name in (contract.get("quantities") or {}) and _joined(
            contract, node_id, payload, before
        ):
            return _UNDER_AN_INTERFACE.format(interface=interface)
    cross = CROSS_DOMAIN in (payload.get("domain"), before.get("domain"))
    if cross and role not in cross_owners:
        return _ON_A_CROSS_NODE.format(owner=", ".join(cross_owners) or "no role")
    return None


def stated(proposals: Sequence[Mapping[str, Any]]) -> tuple[StatedAssumption, ...]:
    """Each assumption ``proposals`` state, sorted by node and quantity, for the reviewer to judge.

    Read only after the change check accepted them, so every record is whole.
    """
    found: list[StatedAssumption] = []
    for payload in proposals:
        node_id = str(payload.get("id"))
        for name, raw in assumed_in(payload):
            quantity = Quantity.model_validate(dict(raw))
            if quantity.assumed is None:  # pragma: no cover - the check refused it before
                continue
            found.append(
                StatedAssumption(
                    node_id=node_id,
                    quantity=name,
                    value=quantity.value,
                    unit=quantity.unit,
                    assumed=quantity.assumed,
                )
            )
    return tuple(sorted(found, key=lambda one: (one.node_id, one.quantity)))


def text_of(one: StatedAssumption) -> str:
    """Every word a session wrote into ``one``, for the canaries to be held to."""
    record = one.assumed
    return "\n".join(
        [
            one.node_id,
            one.quantity,
            repr(one.value),
            one.unit,
            record.basis,
            record.reason,
            record.acceptance_test or "",
            *record.affects,
        ]
    )


#: How an assumed value came to be in the merged graph: its review accepted it, a person's
#: approve merged it over its review's rejection, or it merged with no line of its review on it.
How = Literal["accepted", "merged_over_rejection", "merged_unjudged"]


@dataclass(frozen=True)
class Kept:
    """One assumed value the merged graph holds, and how it got there."""

    assumption: StatedAssumption
    how: How
    #: The review's reason for its line on the assumption, where it judged it.
    reason: str | None


def kept(graph: Mapping[str, Mapping[str, Any]], events: Iterable[object]) -> list[Kept]:
    """Every assumed value ``graph`` holds, with how it got there: what a person owns.

    ``graph`` is the run's merged graph, each node's head payload by id: a value a later merge
    wrote without its record, or over it with a given one, is no longer assumed and is not
    listed. How each got there is read from ``events``: the review line of the last merged
    attempt that stated that value, after its last change check. A value no merged attempt's
    line judged is listed as merged unjudged. Sorted by node and quantity.
    """
    # Read here: the event module reads the run's whole vocabulary, and this one is read by it.
    from physgate.orchestrator.events import AssumptionStated, Merged, ProposalsChecked, ReviewRan

    stated: dict[tuple[str, int], list[StatedAssumption]] = {}
    judged: dict[tuple[str, int], tuple[AssumptionVerdict, ...]] = {}
    last: dict[str, tuple[StatedAssumption, AssumptionVerdict | None]] = {}
    for event in events:
        if isinstance(event, ProposalsChecked):
            # A check made again after a resume states its assumptions again: those count.
            stated[(event.subtask_id, event.attempt)] = []
        elif isinstance(event, AssumptionStated):
            stated.setdefault((event.subtask_id, event.attempt), []).append(event.assumption)
        elif isinstance(event, ReviewRan):
            judged[(event.subtask_id, event.attempt)] = event.result.assumptions
        elif isinstance(event, Merged):
            key = (event.subtask_id, event.attempt)
            lines = {line.assumption: line for line in judged.get(key, ())}
            for one in stated.get(key, ()):
                last[one.id] = (one, lines.get(one.id))
    found: list[Kept] = []
    for node_id in sorted(graph):
        for name, raw in assumed_in(graph[node_id]):
            try:
                whole = Quantity.model_validate(dict(raw))
                if whole.assumed is None:  # pragma: no cover - assumed_in reads the record
                    continue
                held = StatedAssumption(
                    node_id=node_id,
                    quantity=name,
                    value=whole.value,
                    unit=whole.unit,
                    assumed=whole.assumed,
                )
            except ValidationError:
                continue  # the store holds only what it validated; nothing else is listed
            merged = last.get(held.id)
            line = merged[1] if merged is not None and merged[0] == held else None
            how: How = (
                "merged_unjudged"
                if line is None
                else "accepted"
                if line.result == "accepted"
                else "merged_over_rejection"
            )
            found.append(Kept(held, how, None if line is None else line.reason))
    return found
