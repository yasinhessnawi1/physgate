"""What must hold before a module of the plan is recorded complete (ARCH-051).

Completion is a declaration, not work. Integration's accepted attempt names the modules it
declares complete, and a module is recorded complete only while every precondition here holds
for it. The preconditions are an ordered registry: each entry is a name and a function from the
run's state, as the lines before the completion line leave it, and the module, to why the
precondition is open, or ``None``. Replay asks the same registry for every completion line it
reads, so the writer and replay cannot disagree, and a line written past a precondition is
refused.

A later precondition joins as one more entry, and no entry here is edited for it. Because replay
asks the registry as it stands, and a completion line does not carry the names of the
preconditions it was held to (a forged line could otherwise name none), an entry must hold on
every run recorded before it existed: one that is open on an old run makes that run unreadable.
A test replays every recorded run that has a completion line, so such an entry fails there first.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from physgate.orchestrator.events import IntegrationGateRan, IntegrationGateSkipped

if TYPE_CHECKING:
    from physgate.orchestrator.replay import RunState


@dataclass(frozen=True)
class Precondition:
    """One precondition of completion: its name, and why it is open for a module, or ``None``."""

    name: str
    open_reason: Callable[[RunState, str], str | None]


def _merged(state: RunState, module: str) -> str | None:
    """Every subtask planned in the module's directory merged: the module and each pass over it."""
    directory = state.subtasks[module].plan.module_dir
    waiting = [
        s
        for s in state.order
        if state.subtasks[s].plan.module_dir == directory and state.subtasks[s].status != "done"
    ]
    if waiting:
        return f"not every subtask planned in {directory} merged: {', '.join(waiting)}"
    return None


def _system_scope(state: RunState, module: str) -> str | None:
    """The system-scope result passed, or the gate is off and there is none (ARCH-080).

    Under ``on`` a failed result blocks, and the run ends escalated. Under ``observe`` it blocks
    no merge, and it still withholds completion: the result says the design fails, and completion
    is a declaration about the design. Under ``off`` the call is skipped, and completion has no
    system-scope precondition. A call that found the design incomplete, or no call, gave none.
    """
    call = state.integration
    if isinstance(call, IntegrationGateRan):
        if call.result.verdict == "pass":
            return None
        result = call.result
        return f"the system-scope result failed at {result.failing_check} in {result.mode}"
    if isinstance(call, IntegrationGateSkipped):
        return None if call.reason == "gate_mode=off" else f"the call was skipped: {call.reason}"
    return "no integration call is on the record"


def _contract(state: RunState, module: str) -> str | None:
    """The latest contract result of every pair the module takes part in passed (ARCH-051).

    The latest result is current: a merge in either module of a pair owes a retest before anything
    else is dispatched. A pair with no result, or whose latest result failed, withholds completion
    from both of its modules, whatever was decided about it. A run that records no contract pairs,
    as every run recorded before they existed, has none to hold.
    """
    found: list[str] = []
    for pair in state.contract_pairs or ():
        if module not in (pair.producer.subtask_id, pair.consumer.subtask_id):
            continue
        latest = state.latest_contract(pair)
        if latest is None or latest.result.outcome != "pass":
            why = "no contract result" if latest is None else "its latest contract result failed"
            found.append(f"{pair.producer.module} to {pair.consumer.module}: {why}")
    return "; ".join(found) or None


def _open_item(state: RunState, module: str) -> str | None:
    """No item about a failed contract of a pair the module takes part in is undecided.

    In either mode: a decision recorded in a run that acts on none still closes the item, and a
    held one not yet confirmed does not. A run that raised no contract item, as every run recorded
    before they existed, has none open.
    """
    found: list[str] = []
    for item_id in state.contract_items:
        pair = state.pair_of(item_id)
        if module in (pair.producer.subtask_id, pair.consumer.subtask_id) and state.undecided(
            item_id
        ):
            about = f"{pair.producer.module} to {pair.consumer.module}"
            found.append(f"queue item {item_id} about {about} has no decision taken")
    return "; ".join(found) or None


def _withdrawn_by(state: RunState, module: str, signed: str) -> str | None:
    """The item whose reject withdraws the approve of ``signed``, or ``None``.

    The latest decision on a module's values stands. A digest binds the values and not the work
    that wrote them, so new work can raise an item an older approve matches; a person who rejects
    it has refused those values since. A reject counts whether it orders the fix or records only,
    and a held one once it is confirmed. One on an item a later raise superseded counts no more
    than an approve of it does: the person is told to decide the later item. An item still
    undecided when the next is raised is superseded, so the items that count were decided in the
    order they were raised.
    """
    raised = [item_id for item_id, line in state.sign_offs.items() if line.module == module]
    values = state.sign_offs[signed].values_sha256
    for item_id in raised[raised.index(signed) + 1 :]:
        if item_id in state.superseded or state.undecided(item_id):
            continue
        if (
            state.sign_offs[item_id].values_sha256 == values
            and state.taken[item_id].verb == "reject"
        ):
            return item_id
    return None


def _sign_off(state: RunState, module: str) -> str | None:
    """A person signed the module's values as they stand, where its role owes a sign-off.

    ARCH-130's standing sign-offs: a control module's stability margin, a mechanical module's
    sizing. Owed by the module's role, as its planning line names it, under the rule table the
    run's first line names, once the module merged anything. It holds where the latest approve
    that acts on one of the module's sign-off items was given on the values the module's latest
    item shows: an approve of other values no longer counts, and a decision that records only, a
    held one not yet confirmed, or one on an item a later raise superseded, is no approve. A later
    reject of the same values withdraws the approve (:func:`_withdrawn_by`), until a person
    approves them again. One taken once the module was recorded complete does not: that
    declaration was made on the approve that stood then, and no line takes it back. A run that
    names no rule table, as every run recorded before it, owes none.
    """
    rules = state.sign_off_rules
    sub = state.subtasks[module]
    rule = rules.rule_of(sub.plan.assigned_role) if rules is not None else None
    if rule is None or sub.plan.module_dir not in state.merged_at:
        return None
    raised = [line for line in state.sign_offs.values() if line.module == module]
    if not raised:
        return f"its {rule.signs} owes a person's sign-off, and no item for it is on the record"
    latest = raised[-1]
    signed = [item for item in state.signed if state.sign_offs[item].module == module]
    if signed and state.sign_offs[signed[-1]].values_sha256 == latest.values_sha256:
        withdrawn = None if module in state.completed else _withdrawn_by(state, module, signed[-1])
        if withdrawn is None:
            return None
        return (
            f"its {rule.signs} owes a person's sign-off: the reject of queue item {withdrawn} "
            f"withdrew the approve of the same values on queue item {signed[-1]}"
        )
    return (
        f"its {rule.signs} owes a person's sign-off: no approve that acts was given on the values "
        f"queue item {latest.item_id} shows"
    )


#: Asked in this order, and every open entry is named. A later precondition is one more entry
#: here, and holds on every run recorded before it.
PRECONDITIONS: tuple[Precondition, ...] = (
    Precondition("merged", _merged),
    Precondition("system_scope", _system_scope),
    Precondition("contract", _contract),
    Precondition("open_item", _open_item),
    Precondition("sign_off", _sign_off),
)


def sign_off_open(state: RunState, module: str) -> str | None:
    """Why ``module``'s sign-off is owed, or ``None``: the ``sign_off`` entry, asked alone.

    Where the integration call waits, a declaration is checked, the issued state is written and
    the run's end is named, as before a completion line.
    """
    return _sign_off(state, module)


def open_preconditions(state: RunState, module: str) -> tuple[tuple[str, str], ...]:
    """Every registered precondition open for ``module``, in the registry's order, with why.

    The registry is read on each call, so an entry added to it is asked from then on.
    """
    found: list[tuple[str, str]] = []
    for precondition in PRECONDITIONS:
        why = precondition.open_reason(state, module)
        if why is not None:
            found.append((precondition.name, why))
    return tuple(found)
