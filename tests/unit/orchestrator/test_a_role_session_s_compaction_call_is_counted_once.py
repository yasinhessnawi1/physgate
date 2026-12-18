"""A role session's, the plan call's and a re-plan's compaction call is counted once, as a review's.

A real run's role session ran 2 h 48 min and compacted once: its stream held one
``compact_boundary``, its result's ``modelUsage`` 2,501 input tokens, its messages 392, the other
three classes equal. The call that writes a compaction's summary is in the binary's totals and
is no message of the stream, so the role session's end refused the account, and the resume read
the same stream as a tampered one. Every path that holds a session's messages to the binary's
totals now does what the review's does: where the stream shows a boundary, the difference is the
compaction's call, one line of its own marked as one; where it shows none, any difference still
refuses.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, Rig, plan

from physgate.orchestrator.accounting import (
    TokenAccount,
    held_to_totals,
    require_matching_totals,
)
from physgate.orchestrator.decompose import boundary_sizes, compact_boundaries, read_stream
from physgate.orchestrator.dispatch import captured_from, session_lines
from physgate.orchestrator.events import Incident, TokensUsed, read_events
from physgate.orchestrator.exceptions import AccountingError
from physgate.orchestrator.ports import SessionReport, SessionRequest, SpawnHook
from physgate.orchestrator.protocols import MessageUsage, Usage

MODEL = "claude-sonnet-5"
#: The real run's figures: what the messages show, and what the binary's totals add to them.
MESSAGES_INPUT = 392
TOTALS_INPUT = 2_501
COMPACTION_INPUT = TOTALS_INPUT - MESSAGES_INPUT
BOUNDARY = {
    "type": "system",
    "subtype": "compact_boundary",
    "compact_metadata": {"trigger": "auto", "pre_tokens": 167_000},
}


def _message(message_id: str, input_tokens: int) -> list[dict[str, Any]]:
    usage = {"input_tokens": input_tokens, "output_tokens": 7}
    return [
        {
            "type": "stream_event",
            "event": {"type": "message_start", "message": {"id": message_id, "usage": usage}},
        },
        {"type": "assistant", "message": {"id": message_id, "model": MODEL, "usage": usage}},
        {"type": "stream_event", "event": {"type": "message_delta", "usage": usage}},
    ]


def _stream(*, boundaries: int) -> str:
    events = [
        *_message("msg_before", 200),
        *([BOUNDARY] * boundaries),
        *_message("msg_after", MESSAGES_INPUT - 200),
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "modelUsage": {MODEL: {"inputTokens": TOTALS_INPUT, "outputTokens": 14}},
        },
    ]
    return "".join(json.dumps(e) + "\n" for e in events)


def _held(stream: str) -> tuple[MessageUsage, ...]:
    """The role session's end as the dispatcher reads it: captured, then held to the totals."""
    return session_lines(captured_from(stream.encode()))


def test_a_role_session_s_stream_counts_the_compaction_boundaries_it_shows() -> None:
    assert captured_from(_stream(boundaries=1).encode()).compactions == 1
    assert captured_from(_stream(boundaries=0).encode()).compactions == 0
    assert captured_from(_stream(boundaries=2).encode()).compactions == 2


def test_a_role_session_that_compacted_once_is_accepted_with_one_compaction_line() -> None:
    lines = _held(_stream(boundaries=1))
    (line,) = [m for m in lines if m.compaction]
    assert line.message_id == "compaction-1"
    assert line.usage == Usage(
        input_tokens=COMPACTION_INPUT,
        output_tokens=0,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
    )
    assert [m.message_id for m in lines if not m.compaction] == ["msg_before", "msg_after"]
    # With its line, the account is the binary's totals exactly, each token counted once.
    result = captured_from(_stream(boundaries=1).encode()).result
    require_matching_totals(result, lines)


def test_the_same_difference_with_no_boundary_still_refuses_the_account() -> None:
    with pytest.raises(AccountingError) as refused:
        _held(_stream(boundaries=0))
    assert refused.value.context["field"] == "input_tokens"


def test_a_role_session_with_no_boundary_and_matching_totals_is_held_as_before() -> None:
    captured = captured_from(_stream(boundaries=0).encode())
    usage = (
        *captured.usage,
        MessageUsage(
            message_id="msg_unseen",
            usage=Usage(
                input_tokens=COMPACTION_INPUT,
                output_tokens=0,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
            ),
        ),
    )
    lines = held_to_totals(captured.result, usage, compactions=0, message_id="compaction-1")
    assert lines == require_matching_totals(captured.result, usage)
    assert not any(m.compaction for m in lines)


def test_a_stream_read_as_the_plan_call_and_a_re_plan_read_theirs_is_held_with_its_line() -> None:
    # Both read their stream with ``read_stream``, count its boundaries on the same text and
    # hold it with ``held_to_totals``: the reading is driven here, not either call.
    stdout = _stream(boundaries=1)
    result, usage, _ = read_stream(stdout)
    assert compact_boundaries(stdout) == 1
    lines = held_to_totals(
        result,
        usage,
        compactions=compact_boundaries(stdout),
        message_id="compaction-1",
        pre_tokens=boundary_sizes(stdout),
    )
    assert [m.usage.input_tokens for m in lines if m.compaction] == [COMPACTION_INPUT]
    with pytest.raises(AccountingError):
        held_to_totals(
            result,
            usage,
            compactions=compact_boundaries(_stream(boundaries=0)),
            message_id="compaction-1",
        )


def test_a_boundary_after_the_result_is_not_counted() -> None:
    # A tail after the result is never read, its boundary included.
    stdout = _stream(boundaries=0) + json.dumps(BOUNDARY) + "\n"
    assert captured_from(stdout.encode()).compactions == 0


class _Compacted(FakeDispatcher):
    """Completes every session, its report carrying one compaction line beside its messages."""

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        report = super().run(request, on_spawn)
        line = MessageUsage(
            message_id="compaction-1",
            usage=Usage(
                input_tokens=COMPACTION_INPUT,
                output_tokens=0,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
            ),
            compaction=True,
        )
        return report.model_copy(update={"usage": (*report.usage, line)})


def test_a_role_session_s_compaction_line_is_on_the_log_marked_and_counted_once(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, dispatcher=_Compacted())
    loop = rig.open()
    loop.start(plan("s1"))
    assert loop.run().kind == "done"
    loop.close()
    events = read_events(tmp_path / "events.jsonl")
    assert not [e for e in events if isinstance(e, Incident)]
    marked = [
        e
        for e in events
        if isinstance(e, TokensUsed) and e.attribution == "session:sess-1" and e.compaction
    ]
    assert [e.message_id for e in marked] == ["compaction-1"]
    spent = TokenAccount.from_events(events).by_attribution()["session:sess-1"]
    # The fake's two messages (10 and 20 input tokens, the first reported twice) and the line.
    assert spent.input_tokens == 10 + 20 + COMPACTION_INPUT
