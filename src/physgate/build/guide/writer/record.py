"""What one attempt at a guide cost: ``guide_cost.json`` in its work folder.

Written whole, by rename, before every call and after it, so a process killed in a call leaves
the call it was in. The cost is what each call's own result states, never worked out here: a call
that stated none is counted beside the sum and not taken for free. The tokens of a call that was
cut off are the ones its stream shows, which may be fewer than were spent.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from physgate.collaborator.record import write_whole
from physgate.concepts.record import Bytes, Cost, Count, Tokens, TokenUsage
from physgate.orchestrator.trajectory import Seal

COST_NAME = "guide_cost.json"

#: Why no further call is made for this guide.
Stop = Literal["calls", "time", "tokens", "usage_limit", "canary_seen", "call_refused"]


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Seconds(_Closed):
    """A time."""

    value: Annotated[float, Field(ge=0)]
    unit: Literal["s"]


class Dollars(_Closed):
    """A sum of money, at list price."""

    value: Annotated[float, Field(ge=0)]
    unit: Literal["USD"]


class Limits(_Closed):
    """The most one guide may take. Every one is a parameter and is recorded."""

    tries_per_section: Count
    calls: Count
    time: Seconds
    #: Held before each call to the tokens the calls before it are known to have spent, so the
    #: last call may go past it.
    tokens: Tokens


class CallMade(_Closed):
    """One call: what it was for, what it was sent, and how it ended."""

    index: Annotated[int, Field(ge=1)]
    section: str
    attempt: Annotated[int, Field(ge=1)]
    session_id: str
    prompt_sha256: str
    prompt_bytes: Bytes
    #: ``started``: it was sent and nothing says how it ended. ``accepted`` and ``refused``: its
    #: answer passed the section's rules or did not. ``no_answer``: it gave none. ``withheld``:
    #: its stream shows material no guide may hold, and its answer was not read.
    state: Literal["started", "accepted", "refused", "no_answer", "withheld"]
    #: Why it gave no answer, from the call's own closed list.
    cause: str | None = None
    #: The program's own error line, where it ended before it wrote: no credential is in it.
    said: str | None = None
    #: What the section's rules said of the answer.
    refusals: tuple[str, ...] = ()
    #: What of the answer is not shown though the rest of it stands, and why.
    left_out: tuple[str, ...] = ()
    answered_by: str | None = None
    tokens: TokenUsage | None = None
    cost: Cost | None = None
    time: Seconds | None = None
    stream: Seal | None = None


class GuideCost(_Closed):
    """Every call one attempt at a guide made, and what they came to."""

    schema_version: Literal[1]
    kind: Literal["guide_cost"]
    model: str
    effort: str
    claude_version: str
    seed: int
    limits: Limits
    calls: tuple[CallMade, ...]
    tokens: Tokens
    #: The sum of the costs that were stated, and how many calls stated none.
    cost: Dollars
    calls_without_a_cost: Count
    time: Seconds
    stopped_on: Stop | None
    #: When the account's usage limit resets, as the stream gave it.
    resets: str | None


def write_cost(folder: Path, cost: GuideCost) -> None:
    """Write the record whole into ``folder``."""
    write_whole(folder / COST_NAME, (cost.model_dump_json(indent=1) + "\n").encode("utf-8"))


def read_cost(folder: Path) -> GuideCost:
    """The record in ``folder``, held to its form."""
    return GuideCost.model_validate_json((folder / COST_NAME).read_bytes())
