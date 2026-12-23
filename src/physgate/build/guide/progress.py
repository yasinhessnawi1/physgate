"""How the writing of a run's guide stands: ``status.json`` in its ``build_guide`` folder.

Written by the writer and read by the operator UI. The writer may be killed at any moment, so
"being written" is believed for the time the writer gave itself and no longer: after that it is
shown as a failure.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

STATUS_FILE = "status.json"
MAX_STATUS_BYTES = 256 * 1024
#: How long after its limit a writer is still given: its last call is ended there, not before.
GRACE = timedelta(minutes=5)

Stage = Literal["reading", "places", "assembly", "wiring", "texts", "checking"]
GONE = "The writer stopped without saying why. It may have been closed or killed."

_Why = Annotated[tuple[Annotated[str, Field(max_length=2000)], ...], Field(max_length=50)]


#: A folder of the computer the writer ran on, from its root or from a home folder.
_LOCAL = re.compile(
    r"(?:(?<![\w/.:-])(?:file://)?/(?:Users|home|private|tmp|var|root|opt|mnt|media|srv|data|Volumes"
    r"|workspace|workspaces|Library|Applications|usr|etc)(?=/)|(?<![\w/])~[\w.-]*(?=/)|\b[A-Z]:\\)"
    r"[^\s\"'“”‘’<>|;,)]*"
)
A_FOLDER = "(a folder of the computer it was written on)"


def cleaned(text: str) -> str:
    """``text`` without the folders of the computer it was written on: a page may be passed on."""
    return _LOCAL.sub(A_FOLDER, text)


class _Held(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class TimeLimit(_Held):
    """How long the writer may take."""

    value: Annotated[float, Field(gt=0, le=1e6)]
    unit: Literal["s"]


class Failed(_Held):
    """A section no answer passed for, and why, in plain words."""

    section: Literal["assembly", "wiring", "texts", "guide"]
    why: _Why


class Progress(_Held):
    """How the writing stands."""

    schema_version: Literal[1]
    kind: Literal["guide_progress"]
    state: Literal["writing", "ready", "failed", "waiting"]
    #: What is being done now, while it is being written.
    stage: Stage | None = None
    #: When it was started, in UTC.
    started: Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")]
    limit: TimeLimit
    #: The commit of the design it is written from, once that is known.
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")] | None = None
    failed: Annotated[tuple[Failed, ...], Field(max_length=10)] = ()
    #: Whether the guide that stands is the one from before: this attempt was not put in its place.
    kept: bool = False
    #: When the usage limit ends, as the limit's own message gave it.
    resets: Annotated[str, Field(max_length=200)] | None = None


def stamp(now: datetime) -> str:
    """``now`` as the record writes a time."""
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def rendered(progress: Progress) -> bytes:
    """The record's bytes, with no folder of this computer in them."""
    return (cleaned(progress.model_dump_json(indent=1)) + "\n").encode("utf-8")


def read_progress(data: bytes) -> Progress | None:
    """The record in ``data``, or none where it is no such record."""
    try:
        return Progress.model_validate_json(data)
    except (ValidationError, json.JSONDecodeError):
        return None


def as_seen(progress: Progress, now: datetime) -> Progress:
    """The record as it is shown at ``now``: a writer past its time is one that failed."""
    if progress.state != "writing" or not over(progress, now):
        return progress
    return progress.model_copy(
        update={"state": "failed", "failed": (Failed(section="guide", why=(GONE,)),)}
    )


def over(progress: Progress, now: datetime) -> bool:
    """Whether the writer's time is up."""
    began = datetime.strptime(progress.started, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return now > began + timedelta(seconds=progress.limit.value) + GRACE
