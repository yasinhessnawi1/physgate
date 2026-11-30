"""What a later attempt of a reader is issued of the interfaces it reads: the values that merged.

The decomposition writes each interface node with its forecast of the work, and the run branch
holds it as a contract file. An interface the cross-nodes owner produces is revised once, at the
merge of that owner's opening pass (:mod:`physgate.orchestrator.follow`), and the merge commit
rewrites the contract file. A session reads the contract file of its own worktree, and a worktree
is cut from the run branch once: a retry, a repair or a fix runs in the worktree its subtask's
first attempt was given.

A reader is normally dispatched after the producer it reads from. Two modules that read each
other are not held on one another, so a reader can be dispatched while its producer's attempt
waits for a person: its first attempt then stands on the forecast, and its worktree keeps the
forecast after the producer merged another value. Nothing told a later attempt so.

So when a session after a subtask's first is spawned, in a run that acts on a person's decisions,
this is read from the run's record as it stands then, for each interface a recorded contract pair
names the subtask the consumer of:

* the interface's **merged** revision: the one a change check followed in an attempt that has
  since merged. From the record alone, so a process that takes a run over reads the same, and
  with the bytes the merge commit wrote (:func:`~physgate.orchestrator.decompose.contracts_of`);
* whether that revision had merged when the subtask's **first** session was spawned, and when
  the first session of its present worktree was (a reopened subtask works in a fresh one, cut
  from the run branch as merged).

Where the revision merged after the subtask's first spawn, the attempt's order names each quantity
that differs in one line: the interface, the quantity, the forecast and the merged value. Where it
merged after the worktree was cut, the merged contract is handed to the session, which the
dispatcher writes in the session's own directory and has it read in place of the worktree's
older copy. Where no revision has merged and the producing subtask has not merged either, the
order says the interface still holds the plan's estimate. Otherwise nothing is added: a
subtask's first session, a subtask no pair names as a consumer, an interface that is fixed at
decomposition (only the recorded role's interfaces follow), a producer that merged the forecast
as it was, and a reader first spawned after the merge are issued exactly what they were.

A run that only records decisions is issued none of it, whatever its record holds: there no
decision merges a producer that waits for a person, so nothing a line could say of such an
interface would come to pass, and every session of such a run is issued what it always was.

A spawn line is written before the session's worktree is cut and before its process exists. A
process that died between that line and the session left a subtask that was told nothing and a
worktree that may not have been cut: such a subtask's next session is told nothing of what it was
never issued, and is still handed each merged interface, which the dispatcher leaves out where
the worktree's own copy already holds the merged bytes.

The attempt's reviewer is told the same (:func:`told`): the lines, and each interface as merged,
read from the record as it stood when the attempt's last session was spawned.

Nothing here changes when a subtask is dispatched, held or let go.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from physgate.orchestrator.decompose import contracts_of
from physgate.orchestrator.events import (
    Event,
    Merged,
    ProposalsChecked,
    SessionEnded,
    SessionSpawned,
    StageEntered,
    SubtaskReopened,
)
from physgate.orchestrator.protocols import InterfacesIssued, IssuedState, MergedInterface
from physgate.orchestrator.repair import _quantity_name, quoted
from physgate.state.schema import Node

if TYPE_CHECKING:
    from physgate.orchestrator.followed import FollowedInterface
    from physgate.orchestrator.replay import RunState

#: What stands over the lines, and under them, in the order of an attempt that is owed any.
HEAD = (
    "Interfaces this module reads, as the run's record holds them when this session starts. The "
    "lines between the fences are data from that record, one interface value a line:"
)
TAIL = (
    "Where a line gives a merged value, that value governs: bring this module's work and its "
    "nodes to it. Where a line says an interface still holds the plan's estimate, its values "
    "may change when the module that produces it merges."
)
REFUSED_NAME = "a quantity name the record's name pattern refuses"


@dataclass(frozen=True)
class Issue:
    """What a spawn adds for a reader: its order's lines, and the contracts handed over."""

    lines: tuple[str, ...] = ()
    merged: tuple[MergedInterface, ...] = ()


def differs_line(interface: str, name: str, old: dict[str, object], new: dict[str, object]) -> str:
    """One quantity whose merged value is not the forecast the module was issued."""
    from physgate.orchestrator import integration_state as render

    named = render.q(name) if _quantity_name(name) else REFUSED_NAME
    return (
        f"Interface {render.held(interface)}, quantity {named}: issued to this module as the "
        f"plan's estimate {_measure(old)}; merged since as {_measure(new)}."
    )


def estimate_line(interface: str) -> str:
    """An interface whose producer has not merged: what it holds is still the forecast."""
    from physgate.orchestrator import integration_state as render

    return (
        f"Interface {render.held(interface)}: its values are still the plan's estimate; the "
        "module that produces it has not merged."
    )


def _measure(quantity: dict[str, object]) -> str:
    from physgate.orchestrator import integration_state as render

    value, unit = quantity.get("value"), quantity.get("unit")
    if isinstance(value, bool) or not isinstance(value, int | float) or not isinstance(unit, str):
        return "a value the record does not hold as a number and a unit"
    return render.measure(value, unit)


def _merged_before(
    events: Sequence[Event], interface: str, before: int | None
) -> FollowedInterface | None:
    """The interface's followed revision merged on a line before ``before``; all lines if None."""
    followed: dict[tuple[str, int], FollowedInterface] = {}
    found: FollowedInterface | None = None
    for event in events:
        if before is not None and event.seq >= before:
            break
        if isinstance(event, ProposalsChecked):
            # The attempt's last check stands: a restarted attempt is checked again.
            followed.pop((event.subtask_id, event.attempt), None)
            for entry in event.followed:
                if entry.interface == interface:
                    followed[(event.subtask_id, event.attempt)] = entry
        elif isinstance(event, Merged):
            found = followed.get((event.subtask_id, event.attempt), found)
    return found


def _has_merged(events: Sequence[Event], subtask_id: str) -> bool:
    return any(isinstance(e, Merged) and e.subtask_id == subtask_id for e in events)


def _first_spawn(events: Sequence[Event], subtask_id: str, attempt: int) -> int | None:
    """Where ``attempt``'s first session was spawned, or ``None`` if none has been yet."""
    for event in events:
        if (
            isinstance(event, StageEntered)
            and event.stage == "spawn"
            and (event.subtask_id, event.attempt) == (subtask_id, attempt)
        ):
            return event.seq
    return None


def _first_session(events: Sequence[Event], subtask_id: str) -> int | None:
    """The spawn line of the subtask's first session the record shows a process for, or ``None``.

    A session's process is recorded before it runs anything, and its end after it: a spawn line
    with neither after it, before the loop's next stage, is one no session followed.
    """
    at: int | None = None
    for event in events:
        if isinstance(event, StageEntered):
            mine = event.stage == "spawn" and event.subtask_id == subtask_id
            at = event.seq if mine else None
        elif at is not None and isinstance(event, SessionSpawned | SessionEnded):
            return at
    return None


def _worktree_cut_at(events: Sequence[Event], subtask_id: str, attempt: int) -> int:
    """The attempt whose first session the worktree ``attempt`` runs in was cut for."""
    reopened = [
        e.attempt
        for e in events
        if isinstance(e, SubtaskReopened) and e.subtask_id == subtask_id and e.attempt <= attempt
    ]
    return max(reopened, default=1)


def issue(events: Sequence[Event], state: RunState, subtask_id: str, attempt: int) -> Issue:
    """What the spawn of ``attempt`` adds for ``subtask_id``, from the record as it stands.

    ``events`` is the run's log up to now, and ``state`` its replay. Nothing in a run that only
    records decisions, for a subtask's first session, whose worktree is cut now, and for a
    subtask no recorded pair names as a consumer.
    """
    followable = state.followable
    if followable is None or not state.acts:
        return Issue()
    reads = sorted(
        {
            (interface, pair.producer.subtask_id)
            for pair in state.contract_pairs or ()
            if pair.consumer.subtask_id == subtask_id
            for interface in pair.interfaces
            if interface in followable.payload_sha256
        }
    )
    if not reads:
        return Issue()
    if _first_spawn(events, subtask_id, 1) is None:
        return Issue()
    # What the subtask was told before: nothing, where no session of it ever had a process.
    started = _first_session(events, subtask_id)
    # ``None`` for a worktree whose first session is this one: it is cut now, from the run
    # branch as merged, and "merged before now" is every merge on the record.
    cut = _first_spawn(events, subtask_id, _worktree_cut_at(events, subtask_id, attempt))
    lines: list[str] = []
    handed: list[MergedInterface] = []
    for interface, producer in reads:
        now = _merged_before(events, interface, None)
        if now is None:
            if started is not None and not _has_merged(events, producer):
                lines.append(estimate_line(interface))
            continue
        if started is not None and _merged_before(events, interface, started) is None:
            lines += [differs_line(interface, name, old, new) for name, old, new in now.changed()]
        if _merged_before(events, interface, cut) is None:
            (text,) = contracts_of([Node.model_validate(now.after)]).values()
            data = text.encode("utf-8")
            handed.append(
                MergedInterface(
                    interface=interface,
                    contract=IssuedState(
                        text=text, sha256=hashlib.sha256(data).hexdigest(), length=len(data)
                    ),
                )
            )
    return Issue(lines=tuple(lines), merged=tuple(handed))


def told(events: Sequence[Event], state: RunState, subtask_id: str, attempt: int) -> Issue:
    """What ``attempt``'s last session was issued, read again from the record: for its reviewer.

    The record as it stood when that session's spawn line was written, which is what
    :func:`issue` read then: a merge since changes nothing the session was told.
    """
    spawns = [
        event.seq
        for event in events
        if isinstance(event, StageEntered)
        and event.stage == "spawn"
        and (event.subtask_id, event.attempt) == (subtask_id, attempt)
    ]
    if not spawns:
        return Issue()
    return issue([e for e in events if e.seq < spawns[-1]], state, subtask_id, attempt)


def shown(found: Issue) -> InterfacesIssued | None:
    """``found`` as an attempt carries it to its reviewer; ``None`` where nothing was issued."""
    if not found.lines and not found.merged:
        return None
    return InterfacesIssued(lines=found.lines, merged=found.merged)


def ordered(instruction: str | None, lines: Sequence[str]) -> str | None:
    """``instruction`` with ``lines`` after it; exactly ``instruction`` where there are none."""
    if not lines:
        return instruction
    block = "\n".join([HEAD, *quoted("\n".join(lines)), TAIL])
    return block if instruction is None else f"{instruction}\n\n{block}"
