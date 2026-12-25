"""Where the calls that plan a run write their streams, as the run's log names them.

Apart from the module that makes those calls: a cost, a trial record and the operator's page read
these names, and none of them may load code that makes a model call.
"""

from __future__ import annotations

from collections.abc import Sequence

from physgate.orchestrator.events import (
    Decomposed,
    DecompositionRetried,
    Event,
    PlanProposed,
    RestartReplanned,
)
from physgate.orchestrator.queue import STREAM_NAME, round_parts
from physgate.orchestrator.stop_signals import REPLAN_CALL_PREFIX

#: The directory a round's second call runs in, beneath the round's own.
RETRY_NAME = "retry"


def decomposition_streams(events: Sequence[Event]) -> list[str]:
    """Every decomposition stream the log says a call wrote, by its place beneath the run.

    Each call writes its stream where the loop puts it before its line is written: the
    decomposition line names the first round's call; a round's proposal line names its round's
    call, or that round's second call; a retried decomposition names the first round's second
    call. The loop scans none of them for held-out canaries; the evaluation's trial layer
    does, and holds one that is gone as a stream never scanned. Named here, as the one place
    that reads the rounds' lines.
    """
    named: set[tuple[str, ...]] = set()
    for event in events:
        if isinstance(event, Decomposed):
            named.add(round_parts(1))
        elif isinstance(event, PlanProposed):
            parts = round_parts(event.round)
            named.add((*parts, RETRY_NAME) if event.call == 2 else parts)
        elif isinstance(event, DecompositionRetried):
            named.add((*round_parts(1), RETRY_NAME))
        elif isinstance(event, RestartReplanned):
            # A person's restart's one call, in its own directory beside the rounds'.
            named.add((*round_parts(1), f"{REPLAN_CALL_PREFIX}{event.subtask_id}-{event.number}"))
    return sorted("/".join((*parts, STREAM_NAME)) for parts in named)
