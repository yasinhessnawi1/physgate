"""What the binary itself recorded about each call: its cache writes by time to live, and its cost.

A call is one session of the binary: the decomposition, a role session, or a
review. Its captured stream ends in the runtime's result event, whose usage says
how many of the call's cache-write tokens went to the five-minute cache and how
many to the one-hour cache (``usage.cache_creation``), and whose
``total_cost_usd`` is what the binary priced the call at, at list price. The run's
own account holds every token the call spent but not which cache each write went
to, which is billed at a different rate; so the split is read here, per call,
from the record the binary wrote, never assumed.

A stream is read up to the runtime's result and no further, as every reader of a
session's stream reads it: a line after the result is not the runtime's. A role
session and a plan call are never resumed, so each has one stream with one result
and the figure on it is the call's own.

A review whose verdict was refused for its form is resumed to repair it, and every
resume writes a stream of its own beside the first. The last stream's figure is the
call's: a resumed session's totals are the whole session's (measured of its per-model
totals; its cost is the sum of theirs). Whether the split of cache writes, which is on
another part of the result, is the whole session's as well was not measured, so both
readings are kept, the last split and the sum of them all, and the price takes the one
that adds up to what the account says the call wrote.

Where the streams are: the decomposition's in the run directory's
``decomposition/``, a restart's re-plan's in its own directory beneath it
(``restart-<subtask>-<number>``), a later round's in ``round-<k>/``, and a call made again
because its output was refused in ``retry/`` beneath its round's; each role session's under
``sessions/<id>/``, and each review's under ``<review root>/<id>/session/`` of whichever
review root it was given. The review root is not recorded in the run, so it is named by the reader.

**A stream is held to the seal its session's end recorded.** The run's account was
read from a stream's bytes as its session ended, and the end recorded their seal
(``session_ended`` and ``leftover_read``); a stream rewritten since could move writes
from the one-hour to the five-minute cache, keep them adding up, and carry a figure
that agrees with the lower price. So a stream with a recorded seal is read only if
its bytes are still the sealed ones. A stream that is not is not read at all: the call
is named as one whose seal broke, and priced as a call whose result was not read, so
its line is a lower bound and every other call of the run is still priced. A restart's
re-plan records its seal too (``restart_replanned``), which also says which directory's stream
is its own. The other plan calls' and a review's stream have no seal in the run's log; they are
read as they are. The account names a plan call by its session and not its place, so its stream
is the one, of every place a plan call writes in, that says it is that session's.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from physgate.evaluation.observe.exceptions import ManifestError
from physgate.lines import split_lines
from physgate.orchestrator.events import Event, LeftoverRead, RestartReplanned, SessionEnded
from physgate.orchestrator.protocols import Usage
from physgate.orchestrator.round_streams import RETRY_NAME, decomposition_streams
from physgate.orchestrator.stop_signals import REPLAN_CALL_PREFIX
from physgate.orchestrator.trajectory import Seal, seal

STREAM_NAME = "stdout.jsonl"
DECOMPOSITION_DIRNAME = "decomposition"
SESSIONS_DIRNAME = "sessions"
#: Where a review's own files sit under its directory in a review root.
REVIEW_SESSION_DIRNAME = "session"
#: The stream of a review's ``n``-th repair resume, beside its first (``dispatch.review_streams``).
REPAIR_STREAM_NAME = "stdout-repair-{n}.jsonl"

Count = Annotated[int, Field(ge=0)]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class CacheWrites(_Frozen):
    """One call's cache-write tokens by the cache they went to, as its result recorded them."""

    five_minute: Count
    one_hour: Count

    def total(self) -> int:
        """Every cache-write token of the call."""
        return self.five_minute + self.one_hour


class RecordedCall(_Frozen):
    """What a call's result event recorded about it, for pricing and for checking a price."""

    session_id: str
    #: ``None`` where the result records no split. Of a call that was resumed, its last result's.
    cache_writes: CacheWrites | None
    #: The binary's own figure for the call, at list price; ``None`` where it reports none.
    binary_usd: Decimal | None
    #: The call's stream is not the one sealed when its session ended, so nothing in it
    #: was read: no split and no figure.
    seal_broken: bool = False
    #: Of a call that was resumed: the splits of all its results added up, which are its writes
    #: if each result counts its own invocation's alone. ``None`` for a call with one result,
    #: or where one of them records no split.
    summed_writes: CacheWrites | None = None

    def writes_of(self, written: int) -> CacheWrites | None:
        """The reading of the split that adds up to ``written`` tokens, or ``None`` if none does.

        Where both do, the earlier results recorded no writes and the two are the same.
        """
        readings = (self.cache_writes, self.summed_writes)
        return next((w for w in readings if w is not None and w.total() == written), None)


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _own_session(text: str) -> str | None:
    """The session a stream says it is of: its result's, or its first line's where it has none.

    ``None`` where neither names one, as in a stream cut before its first whole line.
    """
    result = _runtime_result(text)
    if result is not None:
        return str(result.get("session_id"))
    for line in split_lines(text):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and (event.get("type"), event.get("subtype")) == (
            "system",
            "init",
        ):
            named = event.get("session_id")
            return named if isinstance(named, str) else None
    return None


def _runtime_result(text: str) -> dict[str, Any] | None:
    """The stream's first result event: the runtime's own. Lines after it are not read."""
    for line in split_lines(text):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            return event
    return None


def stream_seals(events: Iterable[Event]) -> dict[str, Seal]:
    """The seal each session's end, or a re-plan's line, recorded for its stream, by session id."""
    found: dict[str, Seal] = {}
    for e in events:
        if isinstance(e, SessionEnded | LeftoverRead) and e.trajectory_seal is not None:
            found[e.session_id] = e.trajectory_seal
        elif isinstance(e, RestartReplanned):
            found[e.session_id] = e.stream_seal
    return found


def read_call(stream: Path, session_id: str, sealed: Seal | None = None) -> RecordedCall | None:
    """What the call's result event recorded, or ``None`` if its stream holds no result.

    ``sealed`` is the seal the call's end recorded for its stream, if it recorded one. A
    stream that is not the sealed one is not read: the call is returned with nothing read
    and ``seal_broken`` set.

    Raises:
        ManifestError: the result is another session's than the call it is read for.
    """
    data = Path(stream).read_bytes()
    if sealed is not None and seal(data) != sealed:
        return RecordedCall(
            session_id=session_id, cache_writes=None, binary_usd=None, seal_broken=True
        )
    result = _runtime_result(data.decode(errors="replace"))
    if result is None:
        return None
    if result.get("session_id") != session_id:
        msg = "the stream at the call's place records another session's result"
        raise ManifestError(
            msg, stream=str(stream), call=session_id, found=str(result.get("session_id"))
        )
    usage = result.get("usage")
    split = usage.get("cache_creation") if isinstance(usage, dict) else None
    writes = None
    if isinstance(split, dict):
        five = _count(split.get("ephemeral_5m_input_tokens"))
        hour = _count(split.get("ephemeral_1h_input_tokens"))
        if five is not None and hour is not None:
            writes = CacheWrites(five_minute=five, one_hour=hour)
    cost = result.get("total_cost_usd")
    binary = (
        Decimal(repr(cost))
        if isinstance(cost, int | float) and not isinstance(cost, bool) and cost >= 0
        else None
    )
    return RecordedCall(session_id=session_id, cache_writes=writes, binary_usd=binary)


def _later_plan_calls(run_dir: Path) -> list[Path]:
    """Every directory a plan call after the first may have run in: a link is never one.

    Nor is any beneath a ``decomposition/`` that is a link itself. Each restart's re-plan's, each
    later round's, and the second call's of any round, made once more because the first's output
    was refused.
    """
    top = Path(run_dir) / DECOMPOSITION_DIRNAME
    if top.is_symlink():
        return []
    patterns = (f"{REPLAN_CALL_PREFIX}*", "round-*", RETRY_NAME, f"round-*/{RETRY_NAME}")
    return [
        place
        for pattern in patterns
        for place in sorted(top.glob(pattern))
        if not (place.is_symlink() or place.parent.is_symlink())
        and not (place / STREAM_NAME).is_symlink()
    ]


def call_streams(run_dir: Path, attribution: str, review_roots: Sequence[Path] = ()) -> list[Path]:
    """Every place the stream of the call ``attribution`` names may be, in the order tried.

    A decomposition call's attribution names its session and not its place: every later plan
    call's, a link never followed, then the first call's.
    """
    kind, who = attribution.split(":", 1)
    if kind == "decomposition":
        top = Path(run_dir) / DECOMPOSITION_DIRNAME
        return [*(place / STREAM_NAME for place in _later_plan_calls(run_dir)), top / STREAM_NAME]
    if kind == "session":
        return [Path(run_dir) / SESSIONS_DIRNAME / who / STREAM_NAME]
    if kind == "reviewer":
        return [Path(root) / who / REVIEW_SESSION_DIRNAME / STREAM_NAME for root in review_roots]
    return []


def _plan_call(
    places: Sequence[Path],
    session_id: str,
    sealed: Seal | None,
    resolve: Callable[[Path], Path],
) -> RecordedCall | None:
    """What the plan call ``session_id`` recorded, read from the one stream of ``places`` its own.

    A stream is the call's by its seal where the log holds one, and by the session it names
    otherwise. The call is unread (``None``) where its own stream holds no result, or is not
    there. ``places`` ends with the first call's.

    Raises:
        ManifestError: none is the call's own and the first call's place holds another session's
            result, or two say they are this one's.
    """
    there = [path for path in map(resolve, places) if path.is_file()]
    if sealed is not None:
        own = [path for path in there if seal(path.read_bytes()) == sealed]
        # With none the sealed one, any of them is read as what it is: a stream whose seal broke.
        return read_call((own or there)[0], session_id, sealed) if there else None
    said = {path: _own_session(path.read_bytes().decode(errors="replace")) for path in there}
    own = [path for path in there if said[path] == session_id]
    if len(own) > 1:
        msg = "two streams of the run's plan calls say they are one session's"
        raise ManifestError(msg, call=session_id, streams=", ".join(map(str, own)))
    # With none its own, the first call's place is read, and refused where it is another's.
    first = own[0] if own else resolve(places[-1])
    return read_call(first, session_id) if first.is_file() else None


def _with_repairs(
    first: RecordedCall | None, place: Path, session_id: str, resolve: Callable[[Path], Path]
) -> RecordedCall | None:
    """A review's call read whole: its ``first`` stream's record with every repair resume's.

    The last invocation's result speaks for the call; where it has none, as in a resume that
    was killed, the call's result is unread, whatever the earlier ones say.
    """
    if first is not None and first.seal_broken:
        return first
    read = [first]
    while True:
        path = resolve(place.with_name(REPAIR_STREAM_NAME.format(n=len(read))))
        if not path.is_file():
            break
        read.append(read_call(path, session_id))
    last = read[-1]
    if len(read) == 1 or last is None:
        return last
    splits = [one.cache_writes for one in read if one is not None and one.cache_writes is not None]
    if len(splits) < len(read):
        return last
    summed = CacheWrites(
        five_minute=sum(w.five_minute for w in splits), one_hour=sum(w.one_hour for w in splits)
    )
    return last.model_copy(update={"summed_writes": summed})


def run_calls(
    run_dir: Path,
    attributions: Iterable[str],
    review_roots: Sequence[Path] = (),
    resolve: Callable[[Path], Path] = Path,
    *,
    seals: Mapping[str, Seal],
) -> dict[str, RecordedCall]:
    """What each call's result recorded, by its attribution, for every call whose result is read.

    ``resolve`` is how a path is opened: a reader that may open only some paths (the
    operator UI's server) passes its own check, which refuses the others. ``seals`` is
    the seal each session's end recorded for its stream (``stream_seals``), by session
    id; a stream it names is held to it, and a call whose stream does not hold is
    returned with nothing read and ``seal_broken`` set.

    Raises:
        ManifestError: a result is another session's than its call's, or two plan calls' streams
            say they are one session's.
    """
    found: dict[str, RecordedCall] = {}
    for attribution in attributions:
        who = attribution.split(":", 1)[1]
        sealed = seals.get(who)
        places = call_streams(run_dir, attribution, review_roots)
        if attribution.startswith("decomposition:"):
            planned = _plan_call(places, who, sealed, resolve)
            if planned is not None:
                found[attribution] = planned
            continue
        for place in places:
            path = resolve(place)
            if not path.is_file():
                continue
            recorded = read_call(path, who, sealed)
            if attribution.startswith("reviewer:"):
                recorded = _with_repairs(recorded, place, who, resolve)
            if recorded is not None:
                found[attribution] = recorded
                break
    return found


def unnamed_plan_calls(
    run_dir: Path,
    events: Sequence[Event],
    attributions: Iterable[str],
    resolve: Callable[[Path], Path] = Path,
) -> tuple[str, ...]:
    """The plan calls that were started and whose spend is on no line, by place beneath the run.

    A plan call, the first or a later one, or a restart's re-plan that was killed, or whose
    account did not add up, leaves its directory and no line. What it spent is in no figure, so
    the run's cost is a lower bound and names the directory. A directory the log names is not
    one, nor is one whose stream is of a session the account holds, nor one no call was started
    in, nor the first call's where its result says it spent nothing: no line names a first call
    that failed so. A link is never followed, and a stream is opened as ``resolve`` gives it
    (:func:`run_calls`).
    """
    top = Path(run_dir) / DECOMPOSITION_DIRNAME
    if top.is_symlink():
        return ()
    named = set(decomposition_streams(events))
    counted = set(attributions)
    found: list[str] = []
    first = [] if (top / STREAM_NAME).is_symlink() else [top]
    for place in (*first, *_later_plan_calls(run_dir)):
        where = place.relative_to(run_dir).as_posix()
        stream = place / STREAM_NAME
        started = stream.is_file() or (place / "settings.json").is_file()
        if not started or f"{where}/{STREAM_NAME}" in named:
            continue
        data = resolve(stream).read_bytes() if stream.is_file() else b""
        text = data.decode(errors="replace")
        if f"decomposition:{_own_session(text)}" in counted:
            continue
        if place == top and _spent_nothing(text):
            continue
        found.append(where)
    return tuple(found)


def _spent_nothing(text: str) -> bool:
    """Whether the stream's result says its call spent nothing: no token and no cost.

    As a call whose credential was refused may: the account then holds no line of it to find.
    """
    result = _runtime_result(text)
    if result is None:
        return False
    usage, cost = result.get("usage"), result.get("total_cost_usd")
    counts = [usage.get(name) for name in Usage.model_fields] if isinstance(usage, dict) else [None]
    return cost == 0 and not isinstance(cost, bool) and all(_count(n) == 0 for n in counts)
