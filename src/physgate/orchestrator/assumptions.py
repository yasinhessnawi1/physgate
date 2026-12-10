"""What a run that admits assumptions tells its sessions, refuses before the gate, and lists after.

A role whose issued specification lacks an input a check needs may, in such a run, state an
assumption for it: a quantity on a node of its own under the reserved source, with the record of
why the value is defensible (:class:`~physgate.state.schema.Assumed`). Its reviewer accepts or
rejects each one; a person owns every one the run kept, and nothing marks one verified.

This module holds the parts that are code's alone, each a pure function the loop calls:

- :data:`RULE`, joined to every role session's instruction in such a run, the first attempt's
  too (:func:`with_rule`);
- the refusals made before the gate (:func:`refusals`), each spending an attempt as any refused
  change does: an assumed quantity on an interface node, or under the name of a quantity an
  interface the node constrains holds; on a cross node, unless the role owns the cross nodes;
  over a quantity a person declared; or over one the decomposition's graph already holds, which
  the specification gave. A run that admits none refuses every assumed quantity where it always
  did, as an invalid node (``apply.read_proposals``), so its change check reads as before;
- the stated list an attempt's reviewer judges (:func:`stated`);
- the list a person reads at the end (:func:`accepted`): every assumption stated in an attempt
  that merged and accepted by its review, the latest attempt's where a quantity was assumed
  more than once.

Nothing here changes what the gate or a contract reads: an assumed value is a value.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from physgate.hooks.graph import CROSS_DOMAIN, INTERFACE_KIND
from physgate.orchestrator.protocols import AssumptionVerdict, StatedAssumption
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
    "Never assume a value the specification or the design state gives, a quantity of an "
    "interface node or one an interface your node constrains holds, a quantity of a cross node "
    "unless your role owns the cross nodes, a value a person declared, or a value read off a "
    "simulation record. Where no defensible value exists, where the specification contradicts "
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
    found: list[tuple[str, str]] = []
    for payload in proposals:
        node_id = str(payload.get("id"))
        before = (nodes or {}).get(node_id, {})
        for name, quantity in assumed_in(payload):
            where = f"{node_id}: quantity {_shown(name)} "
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
    """Whether ``name`` is a result, as the catalogue reads it.

    The name itself, or a name the catalogue reads as one: a result with qualifier words after
    it (``phase_margin_min``), or a name a result's word ends (``loop_phase_margin``).
    """
    from physgate.gate.catalogue import inferred_by

    if name in RESULTS:
        return True
    reading = inferred_by(name)
    if reading is not None and reading.base.lstrip("_") in RESULTS:
        return True
    return any(name.endswith(f"_{result}") for result in RESULTS)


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


def accepted(
    merged: Iterable[tuple[tuple[StatedAssumption, ...], tuple[AssumptionVerdict, ...]]],
) -> list[tuple[StatedAssumption, AssumptionVerdict]]:
    """Every assumption a merged attempt stated and its review accepted: what a person owns.

    ``merged`` is each merged attempt, in the run's order: what it stated, and its review's
    lines. A quantity assumed again by a later merged attempt is listed as that attempt left it.
    Sorted by node and quantity.
    """
    kept: dict[str, tuple[StatedAssumption, AssumptionVerdict]] = {}
    for stated_here, lines in merged:
        verdicts = {line.assumption: line for line in lines}
        for one in stated_here:
            line = verdicts.get(one.id)
            if line is not None and line.result == "accepted":
                kept[one.id] = (one, line)
            else:
                kept.pop(one.id, None)
    return [kept[key] for key in sorted(kept)]


def accepted_of(events: Iterable[object]) -> list[tuple[StatedAssumption, AssumptionVerdict]]:
    """:func:`accepted` read from a run's events: each merged attempt's stated lines and review.

    An attempt's assumptions are the ``assumption_stated`` lines after its last change check, and
    its review's lines are those of its last review; an attempt merged with no review (a run
    whose reviewers are off, which admits none) keeps nothing.
    """
    # Read here: the event module reads the run's whole vocabulary, and this one is read by it.
    from physgate.orchestrator.events import AssumptionStated, Merged, ProposalsChecked, ReviewRan

    stated: dict[tuple[str, int], list[StatedAssumption]] = {}
    judged: dict[tuple[str, int], tuple[AssumptionVerdict, ...]] = {}
    merged: list[tuple[tuple[StatedAssumption, ...], tuple[AssumptionVerdict, ...]]] = []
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
            merged.append((tuple(stated.get(key, ())), judged.get(key, ())))
    return accepted(merged)
