"""The account's usage limit, read from a session's stream as its own cause.

When the account a run's sessions spend from reaches its usage limit, every session ends at
once with an API error. The stream names the cause: a ``rate_limit_event`` whose state is
``rejected``, an assistant message whose error is ``rate_limit``, and a result whose text names
the limit and when it resets ("You've hit your session limit · resets 1:20pm (Europe/Oslo)").

The limit is a session's cause only where it is what ended the session, so it is read from the
session's last words: a session that ended in an API error ended on the limit where its result's
text names the limit, or where the last error an assistant message gave is ``rate_limit``; and
never where the result gives an HTTP status other than the limit's 429. A refusal met on the way
to another end, a 503 among them, is that other end's, with its retries.

The refusal event says when the limit resets, as an exact instant (``resetsAt``, epoch
seconds), and what kind of limit it is (``rateLimitType``: ``five_hour`` for the session window,
``seven_day`` for the weekly one, which resets days later). That instant is the reset; a kind
not known here is recorded as given and waited for all the same. The event is taken only where it
agrees with the end: where it is the account's last rate-limit state the stream gave. A refusal
the account's state moved on from says nothing of the limit the session ended on. The event also
says how full each of the account's windows was (``unifiedWindows``), recorded with the limit,
and every session's end records the same figures from its stream's last rate-limit event, of any
state, so a run's analysis can say how near the limit each session ended.

That is neither a fault of the attempt nor a transient error: a retry inside the limit's window
cannot succeed, and a review that could not run is no reason to send its attempt to a person.
So the loop spends no retry on it and halts the run waiting for the reset (ARCH-030's
infrastructure outcomes, one more cause). Every other API error, a 503 among them, keeps its
retries.

Where the stream gave no instant, the result's text is the fallback. It has no date and names a
zone: the reset is the next time that wall time comes in that zone after the session ended. A
text that does not parse is recorded as it is, with no instant, and a resume then waits for the
operator's word or :data:`UNREAD_RESET_WAIT`. So is a zone this machine cannot look up, as on one
with no time-zone database; the event's epoch needs no zone and is exact all the same.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
)

from physgate.orchestrator.budget import (
    CREDENTIAL_REFUSED_STATUSES,
    InfraCause,
    SessionEnd,
    classify_session_end,
)
from physgate.orchestrator.common import NonEmptyStr, Timestamp, utc_stamp
from physgate.reviewers.transcript import SYNTHETIC_MODEL, parse_event

#: How long a run waits after a halt whose reset could not be read, before a resume is allowed
#: without the operator's word that the limit has reset: the account's session window.
UNREAD_RESET_WAIT = timedelta(hours=5)
#: The furthest a read reset may lie after the moment it is read. The longest window is seven
#: days; a reset further out is a malformed field, not a limit, and is taken as not read.
MAX_RESET_AHEAD = timedelta(days=8)

#: The state a ``rate_limit_event`` gives when the account may not spend any more.
REJECTED = "rejected"
#: The error an assistant message carries when the binary was refused for the account's limit.
RATE_LIMIT = "rate_limit"
#: The error an assistant message, or an announced retry, carries for a refused credential.
AUTHENTICATION_FAILED = "authentication_failed"
#: The ``system`` event the binary writes before it sends a failed request again.
API_RETRY = "api_retry"
#: The HTTP status of a request the account's limit refused; a result that gives another status
#: did not end on the limit.
LIMIT_STATUS = 429
#: The result text that names the limit ("You've hit your session limit"), in any of its kinds.
_NAMES_THE_LIMIT = re.compile(r"\bhit your (?:[\w-]+ )*limit\b|\busage limit reached\b", re.I)
#: The reset, as the result's text gives it: everything after "resets" to the end of the text.
_RESETS = re.compile(r"\bresets\s+(\S.*?)\s*$", re.I | re.S)
#: A reset that parses: a twelve-hour wall time and a zone, and nothing else.
_WALL_TIME = re.compile(
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<half>am|pm)\s*\((?P<zone>[A-Za-z0-9_+\-/]+)\)",
    re.I,
)
_STAMP = "%Y-%m-%dT%H:%M:%S.%fZ"


class AccountWindow(BaseModel):
    """How full one of the account's usage windows was, as a rate-limit event gave it."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    #: The window, as the stream names it: ``five_hour`` (the session window), ``seven_day``.
    window: NonEmptyStr
    #: The share of the window's allowance spent: 0 none of it, 1 all of it.
    used_fraction: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    #: When the window resets.
    resets_at: Timestamp


class UsageLimit(BaseModel):
    """The account's usage limit as a session's stream named it, and when it resets."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    #: The reset as the result's text gave it ("1:20pm (Europe/Oslo)"), or ``None``.
    resets: NonEmptyStr | None
    #: The reset as an instant: the refusal event's own, where it gave one; otherwise the text's,
    #: where it parses; ``None`` where neither does.
    resets_at: Timestamp | None = None
    #: The kind of limit, as the refusal event named it (``five_hour``, ``seven_day``, or a kind
    #: not known here, recorded as given); ``None`` where the stream gave no refusal event.
    limit_type: NonEmptyStr | None = None
    #: How full each of the account's windows was when the limit refused the session.
    windows: tuple[AccountWindow, ...] = ()
    #: Every window that refused the session: the refusal's own kind, and each other window the
    #: refusal gave as spent. The wait is for the latest of their resets.
    rejected_windows: tuple[NonEmptyStr, ...] = ()
    #: A reset the stream gave further out than :data:`MAX_RESET_AHEAD` after it was read: not
    #: taken, so the reset is as if not read; ``None`` where none was out of range.
    out_of_range_reset: Timestamp | None = None

    @model_serializer(mode="wrap")
    def _omit_absent(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        # A limit that has neither is written as before they were read.
        data: dict[str, Any] = handler(self)
        if not self.rejected_windows:
            data.pop("rejected_windows", None)
        if self.out_of_range_reset is None:
            data.pop("out_of_range_reset", None)
        return data


def _events(data: bytes | str) -> list[dict[str, object]]:
    """Every event line of a session's stream, in order."""
    text = data.decode(errors="replace") if isinstance(data, bytes) else data
    return [event for line in text.splitlines() if (event := parse_event(line)) is not None]


def _limit_state(event: Mapping[str, object]) -> Mapping[str, object] | None:
    """The account's rate-limit state an event gives, if it is a ``rate_limit_event``."""
    if event.get("type") != "rate_limit_event":
        return None
    info = event.get("rate_limit_info")
    return info if isinstance(info, Mapping) else None


def _instant(epoch: object) -> str | None:
    """An instant the stream gives as whole epoch seconds, as a record stamps it; or ``None``."""
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch <= 0:
        return None
    try:
        return utc_stamp(datetime.fromtimestamp(epoch, UTC))
    except (OverflowError, OSError, ValueError):
        return None


def _share(used: object) -> float | None:
    """A window's ``utilization`` as the share spent, where it is a finite number not below 0."""
    if isinstance(used, bool) or not isinstance(used, int | float):
        return None
    share = float(used)
    return share if math.isfinite(share) and share >= 0 else None


def _windows(state: Mapping[str, object]) -> tuple[AccountWindow, ...]:
    """How full each window was, as one rate-limit state gives it; a malformed window left out."""
    given = state.get("unifiedWindows")
    if not isinstance(given, Mapping):
        return ()
    windows = []
    for name, window in given.items():
        if not isinstance(name, str) or not name or not isinstance(window, Mapping):
            continue
        share, at = _share(window.get("utilization")), _instant(window.get("resetsAt"))
        if share is not None and at is not None:
            windows.append(AccountWindow(window=name, used_fraction=share, resets_at=at))
    return tuple(windows)


def account_windows(data: bytes | str) -> tuple[AccountWindow, ...]:
    """How full the account's windows were at the last rate-limit event a session's stream gave.

    The last event of any state that gives them; empty where the stream gave none.
    """
    for event in reversed(_events(data)):
        state = _limit_state(event)
        windows = _windows(state) if state is not None else ()
        if windows:
            return windows
    return ()


def _last_error(events: list[dict[str, object]]) -> object:
    """The error the session's last assistant message gave; ``None`` if it gave none.

    Only the last assistant message belongs to the session's end: an error an earlier one gave,
    with messages after it that gave none, is one the session went on from.
    """
    for event in reversed(events):
        if event.get("type") == "assistant":
            return event.get("error")
    return None


def _from_refusal(limit: UsageLimit, events: list[dict[str, object]]) -> UsageLimit:
    """``limit`` with what the account's last rate-limit state says of it, where a refusal.

    Its instant, kind and windows. A last state that is not a refusal, or none, adds nothing:
    the limit is then as the session's last words gave it.

    The refusal names one kind and its reset; it gives every window's share beside it. Each
    other window it gives as spent (a share of 1 or more) refuses the session too, so the reset
    is the latest among the refusal's own and theirs, and each is named. Where the refusal's own
    reset is not an instant, none is taken from the windows either: the text is the fallback.
    """
    states = [state for event in events if (state := _limit_state(event)) is not None]
    if not states or states[-1].get("status") != REJECTED:
        return limit
    refusal = states[-1]
    given = refusal.get("rateLimitType")
    kind = given if isinstance(given, str) and given else None
    windows = _windows(refusal)
    spent = [window for window in windows if window.used_fraction >= 1]
    resets_at = _instant(refusal.get("resetsAt"))
    if resets_at is not None:
        resets_at = max([resets_at, *(window.resets_at for window in spent)], key=stamped)
    named = ([kind] if kind is not None else []) + [window.window for window in spent]
    return limit.model_copy(
        update={
            "resets_at": resets_at,
            "limit_type": kind,
            "windows": windows,
            "rejected_windows": tuple(dict.fromkeys(named)),
        }
    )


def usage_limit_of(data: bytes | str, result: Mapping[str, object] | None) -> UsageLimit | None:
    """The usage limit a session's stream says it ended on, or ``None``.

    Only a session that ended in an API error ended on the limit: one that completed, ran out
    of turns, or left no result did not, whatever its stream holds. Of those, one whose result
    gives no status or the limit's, and whose result's text names the limit or whose last
    assistant error is ``rate_limit``, did. The reset's text is the result's; its instant, the
    limit's kind and the windows are the refusal event's, where the account's last rate-limit
    state is that refusal.
    """
    if result is None or result.get("is_error") is not True:
        return None
    if result.get("terminal_reason") != "api_error":
        return None
    status = result.get("api_error_status")
    if status is not None and status != LIMIT_STATUS:
        return None
    events = _events(data)
    said = result.get("result")
    said = said if isinstance(said, str) else ""
    if _NAMES_THE_LIMIT.search(said) is None and _last_error(events) != RATE_LIMIT:
        return None
    resets = _RESETS.search(said)
    return _from_refusal(UsageLimit(resets=resets.group(1) if resets else None), events)


def _text(event: Mapping[str, object]) -> str:
    """The text an assistant message's event carries; empty where it carries none."""
    message = event.get("message")
    content = message.get("content") if isinstance(message, Mapping) else None
    blocks = content if isinstance(content, list) else []
    return "\n".join(str(b.get("text") or "") for b in blocks if isinstance(b, Mapping))


def _answered(event: Mapping[str, object]) -> bool:
    """Whether an assistant message is a model's answer, and not the binary's own notice."""
    message = event.get("message")
    model = message.get("model") if isinstance(message, Mapping) else None
    return isinstance(model, str) and model != SYNTHETIC_MODEL and not event.get("error")


def _cut_by_the_machine(data: bytes | str) -> tuple[InfraCause | None, UsageLimit | None]:
    """What of the machine's a session was cut by when it was stopped with no named end.

    Read from what follows the last message a model answered. ``usage_limit``: the account's last
    state is a refusal, or the binary's notice names the limit. ``credential_refused`` or
    ``api_error``: the last error, on a notice or on a retry the binary announced
    (``api_retry``), was one the session had not come back from. ``no_result``: no model ever
    answered, so there was no work for a limit to cut. ``None``: the session was at work.
    """
    events = _events(data)
    answered = refused = False
    named: str | None = None
    failed: Mapping[str, object] | None = None
    for event in events:
        kind, state = event.get("type"), _limit_state(event)
        if state is not None:
            refused = state.get("status") == REJECTED
        elif kind == "system" and event.get("subtype") == API_RETRY:
            failed = event
        elif kind == "assistant" and _answered(event):
            answered, refused, named, failed = True, False, None, None
        elif kind == "assistant" and event.get("error"):
            failed, text = event, _text(event)
            limited = event.get("error") == RATE_LIMIT
            refused = refused and limited
            named = text if limited and _NAMES_THE_LIMIT.search(text) else None
    if refused or named is not None:
        resets = _RESETS.search(named or "")
        limit = UsageLimit(resets=resets.group(1) if resets else None)
        return "usage_limit", _from_refusal(limit, events)
    if failed is not None:
        credential = (
            failed.get("error") == AUTHENTICATION_FAILED
            or failed.get("error_status") in CREDENTIAL_REFUSED_STATUSES
        )
        return ("credential_refused" if credential else "api_error"), None
    return (None if answered else "no_result"), None


def end_at_the_clock(
    data: bytes | str,
    result: Mapping[str, object] | None,
    *,
    exit_code: int | None,
    claude_version: str | None = None,
) -> tuple[SessionEnd, UsageLimit | None]:
    """How a session stopped at its wall clock ended, where that would spend its attempt.

    An end of the machine's that the session's own record shows wins over the clock that fell
    beside it: the account's usage limit first, then any other error its result names (an API
    error, a refused credential, a sandbox that would not start). A session with no result, or
    with one that names no end, is read from its stream: a client still retrying through an
    outage when its clock came met the outage, and not its limit (:func:`_cut_by_the_machine`).
    Only a session whose record shows none of them met its own limit. A run where a limit spends
    nothing never asks this: its session's end is the clock's, as :func:`session_end` reads it.
    """
    if result is not None:
        end, limit = session_end(
            data,
            result,
            exit_code=exit_code,
            stopped_at_wall_clock=False,
            claude_version=claude_version,
        )
        if end.cause not in (None, "turn_limit", "unexpected_exit"):
            return end, limit
        if end.cause != "unexpected_exit":
            return SessionEnd(outcome="infrastructure", cause="wall_clock"), None
    cause, limit = _cut_by_the_machine(data)
    return SessionEnd(outcome="infrastructure", cause=cause or "wall_clock"), limit


def reset_instant(resets: str, *, after: datetime) -> datetime | None:
    """The next instant after ``after`` at the wall time ``resets`` names, in its zone; or ``None``.

    ``resets`` parses only as a twelve-hour time and a zone ("1:20pm (Europe/Oslo)", "3am
    (Europe/Oslo)"); a date, a word, an hour or minute out of range, or a zone the system does not
    know gives ``None``, never a guess.
    """
    found = _WALL_TIME.fullmatch(resets.strip())
    if found is None:
        return None
    hour, minute = int(found["hour"]), int(found["minute"] or 0)
    if not 1 <= hour <= 12 or not 0 <= minute <= 59:  # noqa: PLR2004 - a twelve-hour clock
        return None
    hour = hour % 12 + (12 if found["half"].lower() == "pm" else 0)
    try:
        zone = ZoneInfo(found["zone"])
    except (ZoneInfoNotFoundError, ValueError):
        return None
    local = after.astimezone(zone)
    day = local.date()
    for days in (0, 1, 2):
        wall = datetime.combine(day + timedelta(days=days), datetime.min.time(), zone)
        instant = wall.replace(hour=hour, minute=minute).astimezone(UTC)
        if instant > after:
            return instant
    return None


def with_instant(limit: UsageLimit, *, after: datetime) -> UsageLimit:
    """``limit`` with its reset parsed to an instant after ``after``, where it parses."""
    instant = reset_instant(limit.resets, after=after) if limit.resets is not None else None
    if instant is None:
        return limit
    return limit.model_copy(update={"resets_at": utc_stamp(instant)})


def session_end(
    data: bytes | str,
    result: Mapping[str, object] | None,
    *,
    exit_code: int | None,
    stopped_at_wall_clock: bool,
    lost: str | None = None,
    claude_version: str | None = None,
) -> tuple[SessionEnd, UsageLimit | None]:
    """How a role session ended, a usage limit named as its own cause.

    As :func:`~physgate.orchestrator.budget.classify_session_end`, but an API error the stream
    names as the account's usage limit is ``usage_limit``, with the limit as the stream gave it.
    Every other end, a refused credential and a 503 among them, is classified as before.
    """
    end = classify_session_end(
        result,
        exit_code=exit_code,
        stopped_at_wall_clock=stopped_at_wall_clock,
        lost=lost,
        claude_version=claude_version,
    )
    limit = usage_limit_of(data, result) if end.cause == "api_error" else None
    if limit is None:
        return end, None
    return SessionEnd(outcome="infrastructure", cause="usage_limit"), limit


def stamped(stamp: str) -> datetime:
    """A record's timestamp as an instant."""
    return datetime.strptime(stamp, _STAMP).replace(tzinfo=UTC)


def bounded(limit: UsageLimit, *, read_at: datetime) -> UsageLimit:
    """``limit`` with a reset further out than :data:`MAX_RESET_AHEAD` after ``read_at`` not taken.

    Such a reset is recorded as out of range and the limit's reset is as if not read: the text,
    where it parses, and otherwise the operator's word or the default wait. A reset at the bound
    or before it, a past one included, is kept as read.
    """
    if limit.resets_at is None or stamped(limit.resets_at) <= read_at + MAX_RESET_AHEAD:
        return limit
    return limit.model_copy(update={"resets_at": None, "out_of_range_reset": limit.resets_at})


def held_at(limit: UsageLimit | None, ts: str) -> UsageLimit | None:
    """``limit`` as a line stamped ``ts`` holds it: its reset read as the next instant after ``ts``.

    A reset the stream gave further out than any window after ``ts`` is not taken (:func:`bounded`);
    a reset the stream gave no instant for is read from its text (:func:`with_instant`).
    """
    if limit is None:
        return None
    limit = bounded(limit, read_at=stamped(ts))
    if limit.resets_at is not None:
        return limit
    return with_instant(limit, after=stamped(ts))


def resume_after(halted_at: str, limit: UsageLimit | None) -> str:
    """The instant after which a run halted on the limit at ``halted_at`` may be resumed.

    The reset's instant, where it was read; otherwise :data:`UNREAD_RESET_WAIT` after the halt.
    """
    if limit is not None and limit.resets_at is not None:
        return limit.resets_at
    return utc_stamp(stamped(halted_at) + UNREAD_RESET_WAIT)


def resume_refusal(
    halted_at: str, limit: UsageLimit | None, now: datetime, *, limit_reset: bool
) -> str | None:
    """Why a resume of a run waiting for the limit is refused at ``now``; ``None`` if it goes on.

    A reset that was read is waited for, whatever the operator says. A reset that could not be
    read is waited for until the default wait has passed, or until the operator says it has
    reset (``limit_reset``).
    """
    after = resume_after(halted_at, limit)
    if now >= stamped(after):
        return None
    read = limit is not None and limit.resets_at is not None
    if not read and limit_reset:
        return None
    resets = limit.resets if limit is not None and limit.resets is not None else "not given"
    how = (
        "its reset was read"
        if read
        else "its reset could not be read; the operator may say it has reset (--limit-reset)"
    )
    return (
        f"the run waits for the account's usage limit (resets {resets}): resume after {after}; "
        f"{how}"
    )
