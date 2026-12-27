"""What ends a role session early: a sentinel that refuses every call, or a run of refusals.

A session's hooks can leave it with nothing it may do. When the sentinel halts (a protected path
changed and could not be put back, the code the hooks run from changed, the store's journal was
rewritten), every later call of the session is refused for good; a session that keeps calling
spends its turns and its tokens to the turn limit for nothing (measured in a shakedown run: over
900 refused calls in three hours and more). A session can also loop on refusals the hooks give
one by one, each of which it could have avoided.

The dispatcher polls a :class:`SessionWatch` while it waits for the session (``await_session``'s
``stop_when``), and stops the session's whole tree as it stops one at its wall clock, the moment
the watch names a cause:

- ``sentinel_lockout``: the hook log holds a sentinel line that halts the session
  (:data:`physgate.hooks.sentinel.HALTING`). The hook log is in the session's hook state, which no
  tool of the session reads or writes, so a session cannot write that line itself.
- ``stalled_on_refusals``: the last ``stall_after`` tool results in the session's stream are all
  refusals of a hook (the run's ``limits.stall_refusals``). The stream is the binary's, but a
  result's text is partly the session's own output, so a session could print a refusal's words.
  Only a result the binary marked as an error and that begins as the binary begins a hook's
  refusal (``PreToolUse:Bash hook error: ...``) counts; at worst a session that prints those
  words ends itself, as infrastructure.

Either is the session's end as infrastructure, with that cause; nothing else of its end changes.
The loop retries such an end as any of the machine's, except where the sentinel halted on the
store's journal: that is an incident, and the run halts for a person.
The watch never raises: a file it cannot read is read again at its next poll, and a session whose
files cannot be read is waited for as before.
"""

from __future__ import annotations

import json
import os
import re
import stat
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from physgate.hooks.sentinel import HALTING
from physgate.orchestrator.budget import SessionEnd

#: Why the orchestrator stopped a session before its own end.
WatchCause = Literal["sentinel_lockout", "stalled_on_refusals"]
LOCKOUT: WatchCause = "sentinel_lockout"
STALLED: WatchCause = "stalled_on_refusals"

#: How often the watch reads the session's files, at most: a poll in between returns at once.
EVERY_S = 2.0
#: The most of a file one poll reads; the rest is read at the polls after it.
CHUNK = 8 << 20

#: How the binary begins a tool result a hook refused: the hook's event, the tool, then these words.
_REFUSED = re.compile(r"^(PreToolUse|PostToolUse|PostToolUseFailure):[^\s:]+ hook error: ")


def watched_end(cause: str) -> SessionEnd:
    """The end of a session the watch stopped for ``cause``: infrastructure, with that cause.

    Raises:
        ValueError: ``cause`` is none the watch names.
    """
    if cause == LOCKOUT:
        return SessionEnd(outcome="infrastructure", cause="sentinel_lockout")
    if cause == STALLED:
        return SessionEnd(outcome="infrastructure", cause="stalled_on_refusals")
    msg = f"no watch stops a session for {cause!r}"
    raise ValueError(msg)


def is_hook_refusal(block: object) -> bool:
    """Whether a tool result block is a hook's refusal, as the binary reports one."""
    if not isinstance(block, dict) or block.get("type") != "tool_result":
        return False
    if block.get("is_error") is not True:
        return False
    content = block.get("content")
    if isinstance(content, list):
        texts = [str(b.get("text", "")) for b in content if isinstance(b, dict)]
        content = texts[0] if texts else ""
    return isinstance(content, str) and _REFUSED.match(content) is not None


def tool_results(event: object) -> list[dict[str, object]]:
    """The tool result blocks of one stream event; none for any other event."""
    if not isinstance(event, dict) or event.get("type") != "user":
        return []
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]


class _Tail:
    """A file read on from where the last read stopped, a line at a time, never following a link."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.offset = 0
        self.partial = b""

    def lines(self) -> list[bytes]:
        """Every whole line written since the last call; ``[]`` where the file cannot be read."""
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except OSError:
            return []
        try:
            held = os.fstat(fd)
            if not stat.S_ISREG(held.st_mode) or held.st_size < self.offset:
                return []
            os.lseek(fd, self.offset, os.SEEK_SET)
            data = os.read(fd, CHUNK)
        except OSError:
            return []
        finally:
            os.close(fd)
        self.offset += len(data)
        *whole, self.partial = (self.partial + data).split(b"\n")
        return whole


def _records(lines: list[bytes]) -> list[object]:
    found: list[object] = []
    for line in lines:
        try:
            found.append(json.loads(line))
        except ValueError:
            continue
    return found


class SessionWatch:
    """Polled while a role session runs: the cause to stop it for, or ``None`` to wait on.

    ``hook_log`` is the session's hook log, ``stream`` its captured stream, ``session_id`` the id
    a hook line names it by, and ``stall_after`` how many refusals in a row stop it.
    """

    def __init__(
        self,
        *,
        stream: Path,
        hook_log: Path,
        session_id: str,
        stall_after: int,
        halting: frozenset[str] = HALTING,
        every_s: float = EVERY_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Watch ``stream`` and ``hook_log`` for ``session_id`` (see the class)."""
        self._stream = _Tail(stream)
        self._log = _Tail(hook_log)
        self._session_id = session_id
        self._stall_after = stall_after
        self._halting = halting
        self._every_s = every_s
        self._clock = clock
        self._next = clock()
        #: Hook refusals among the session's last tool results, counted from the newest back.
        self.refused_in_a_row = 0
        #: The cause, once one was found: every later poll names it again.
        self.cause: WatchCause | None = None

    def __call__(self) -> WatchCause | None:
        """The cause to stop the session for, or ``None``."""
        if self.cause is not None:
            return self.cause
        now = self._clock()
        if now < self._next:
            return None
        self._next = now + self._every_s
        for record in _records(self._log.lines()):
            if (
                isinstance(record, dict)
                and record.get("hook") == "sentinel"
                and record.get("session") == self._session_id
                and record.get("decision") in self._halting
            ):
                self.cause = LOCKOUT
                return self.cause
        for event in _records(self._stream.lines()):
            for block in tool_results(event):
                self.refused_in_a_row = self.refused_in_a_row + 1 if is_hook_refusal(block) else 0
        if self.refused_in_a_row >= self._stall_after:
            self.cause = STALLED
        return self.cause
