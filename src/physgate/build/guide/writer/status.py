"""How a run ended, worked out by replaying its event log, never read from a word in it.

A line that ends a module may carry a label or a name of who decided. Neither is repeated here:
at the highest autonomy a rule writes such lines, and its label can say that a person decided
where none did. What is said is counted from the lines: which modules were merged, how many
rounds and attempts the others had, and what their attempts recorded.

A log that cannot be followed gives no way to say that the run finished. Such a run is unfinished
here, and the guide says why.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from physgate.build.guide.schema import ModuleEnd, RunStatus
from physgate.build.guide.writer.facts import Gap, Line, OpenPointFact, Place
from physgate.orchestrator.events import (
    Event,
    IntegrationGateRan,
    Merged,
    ReviewRan,
    RuleApplied,
    SubtaskPlanned,
    SubtaskRestarted,
    parse_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError
from physgate.orchestrator.replay import RunState, SubtaskState, replay

LOG = "events.jsonl"


@dataclass(frozen=True)
class Ended:
    """How the run ended, what its log leaves open, and where that log's bytes are named."""

    status: RunStatus
    open_points: tuple[OpenPointFact, ...]
    log: Place
    gaps: tuple[Gap, ...]


def _many(n: int, what: str) -> str:
    return f"{n} {what}" if n == 1 else f"{n} {what}s"


def _chains(state: RunState) -> list[list[SubtaskState]]:
    """Each planned piece of work with the ones that took its place, in the order of the plan."""
    found: list[list[SubtaskState]] = []
    for one in state.subtasks.values():
        if one.predecessor is not None:
            continue
        chain = [one]
        while (after := chain[-1].successor) is not None:
            chain.append(state.subtasks[after])
        found.append(chain)
    return found


def _named(chain: list[SubtaskState]) -> str:
    return chain[0].plan.assigned_role


def _shows(chain: list[SubtaskState]) -> str:
    """What the log shows of work that was never merged, in counts."""
    attempts = [one for each in chain for one in each.attempts]
    if not attempts:
        return "It never started."
    disputed = [one for one in attempts if one.disputes]
    reviews = sum(len(each.reviews) for each in chain)
    said = [f"{_many(len(chain), 'round')} and {_many(len(attempts), 'attempt')}, none merged."]
    if disputed:
        about = sorted({d.position.node_id.partition(".")[0] for a in disputed for d in a.disputes})
        said.append(
            f"{len(disputed)} of the attempts recorded a dispute over values of "
            f"{' and '.join(about)}."
        )
    said.append(
        "Its work was never reviewed." if not reviews else f"It had {_many(reviews, 'review')}."
    )
    return " ".join(said)


def _why(state: RunState, chains: list[list[SubtaskState]], restarts: int) -> list[str]:
    """Why the run did not finish; empty where it did."""
    found: list[str] = []
    if not chains:
        found.append("The run planned no work.")
    for chain in chains:
        if chain[-1].status != "done":
            found.append(f"The module {_named(chain)} was never merged. {_shows(chain)}")
    if found and restarts and state.restarts:
        used = "All" if restarts >= state.restarts else f"{restarts} of"
        found.append(f"{used} {state.restarts} restarts the run allowed were used.")
    if state.halted is not None:
        # The reason is one of the log's closed list; the line's own detail is not repeated.
        reason = state.halted.reason.replace("_", " ")
        found.append(f"The run was halted ({reason}), and was not resumed.")
    if not isinstance(state.integration, IntegrationGateRan):
        found.append("The finished design was never checked as a whole.")
    elif state.integration.result.verdict != "pass":
        found.append("The check of the whole design did not pass.")
    return found


def open_points(events: Sequence[Event], place_of: dict[int, Place]) -> list[OpenPointFact]:
    """What the log leaves open in the design that was merged."""
    found: list[OpenPointFact] = []
    role: dict[str, str] = {}
    review: dict[str, tuple[int, str]] = {}
    signed: dict[str, Place] = {}
    # Who merged a module is said only where a rule's own line names it.
    by_rule: set[str] = set()
    for event in events:
        if isinstance(event, SubtaskPlanned):
            role[event.subtask_id] = event.assigned_role
        elif isinstance(event, ReviewRan):
            review[event.subtask_id] = (event.attempt, event.result.verdict)
        elif isinstance(event, Merged):
            name = role.get(event.subtask_id, event.subtask_id)
            attempt, verdict = review.get(event.subtask_id, (None, None))
            if attempt != event.attempt or verdict is None:
                found.append(
                    OpenPointFact(
                        title=f"{name.capitalize()} was merged without a review",
                        text=f"No review of the merged work of {name} is recorded.",
                        place=place_of[event.seq],
                    )
                )
            elif verdict != "pass":
                found.append(
                    OpenPointFact(
                        title=f"{name.capitalize()} was merged though its last review did not pass",
                        text=(
                            f"The last review of {name} did not pass it. "
                            + (
                                "A fixed rule of the run merged it when no attempts were left. "
                                if event.subtask_id in by_rule
                                else ""
                            )
                            + "Its faults may still be in the design."
                        ),
                        place=place_of[event.seq],
                    )
                )
        elif isinstance(event, RuleApplied) and event.subtask_id is not None:
            if event.rule == "merge_unapproved":
                by_rule.add(event.subtask_id)
            elif event.rule == "sign_off_auto":
                signed[role.get(event.subtask_id, event.subtask_id)] = place_of[event.seq]
    found += [
        OpenPointFact(
            title=f"No person approved the values of {name}",
            text=f"A fixed rule of the run approved the values of {name} that need approval.",
            place=place,
        )
        for name, place in signed.items()
    ]
    return found


def ended(log: bytes, commit: str) -> Ended:
    """How the run whose event log is ``log`` ended, its merged work being at ``commit``."""
    sha256 = hashlib.sha256(log).hexdigest()
    whole = Place(file=LOG, line=None, sha256=sha256)
    try:
        events = parse_events(log, log=LOG)
        state = replay(events)
    except CorruptEventLogError:
        why = "The run's event log cannot be followed, so nothing says that it finished."
        return Ended(
            status=RunStatus(state="unfinished", commit=commit, modules=(), why=(why,)),
            open_points=(),
            log=whole,
            gaps=(Gap(kind="unreadable", about=LOG, text=why, places=(whole,)),),
        )
    place_of = {
        one.seq: Place(file=LOG, line=Line(value=at, unit="line"), sha256=sha256)
        for at, one in enumerate(events, start=1)
    }
    chains = _chains(state)
    restarts = sum(isinstance(one, SubtaskRestarted) for one in events)
    unfinished = _why(state, chains, restarts)
    points = open_points(events, place_of)
    # Two pieces of work of one role, such as sizing's first and closing pass, are one module.
    merged: dict[str, bool] = {}
    shows: dict[str, str] = {}
    for chain in chains:
        name, done = _named(chain), chain[-1].status == "done"
        merged[name] = merged.get(name, True) and done
        if not done:
            shows[name] = _shows(chain)
    gaps: list[Gap] = []
    if state.run_head is not None and state.run_head != commit:
        # What the log says of how the run ended is not said of this work.
        unfinished.append("The work read here is not the work the run's log last merged.")
        gaps.append(
            Gap(
                kind="conflict",
                about="commit",
                text=f"the log's last merge is {state.run_head}, and the work read is {commit}",
                places=(whole,),
            )
        )
    status = RunStatus(
        state="unfinished" if unfinished else "finished_with_open_points" if points else "finished",
        commit=commit,
        modules=tuple(
            ModuleEnd(module=name, merged=done, shows=shows.get(name))
            for name, done in merged.items()
        ),
        why=tuple(unfinished),
    )
    return Ended(status=status, open_points=tuple(points), log=whole, gaps=tuple(gaps))
