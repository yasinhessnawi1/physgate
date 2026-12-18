"""Two sessions' account shapes: their binary's totals, a cut response and made-up lines.

The token figures are the binary's totals of two review sessions of a whole design run, each of
which compacted and held a response the binary cut short; the lines are made up to sum to them,
so no message of either stream is copied.
"""

from __future__ import annotations

import json
from typing import Any

from physgate.orchestrator.protocols import MessageUsage, Usage

MODEL = "claude-sonnet-5"


def _usage(i: int, o: int, r: int, w: int) -> Usage:
    return Usage(
        input_tokens=i, output_tokens=o, cache_read_input_tokens=r, cache_creation_input_tokens=w
    )


def _result(totals: Usage, *, terminal: str) -> dict[str, Any]:
    return {
        "type": "result",
        "is_error": terminal != "completed",
        "terminal_reason": terminal,
        "modelUsage": {
            MODEL: {
                "inputTokens": totals.input_tokens,
                "outputTokens": totals.output_tokens,
                "cacheReadInputTokens": totals.cache_read_input_tokens,
                "cacheCreationInputTokens": totals.cache_creation_input_tokens,
                "contextWindow": 1_000_000,
            }
        },
    }


def _lines(count: int, each: Usage, last: Usage) -> list[MessageUsage]:
    lines = [MessageUsage(message_id=f"msg_{n:03d}", usage=each) for n in range(count - 1)]
    return [*lines, MessageUsage(message_id=f"msg_{count - 1:03d}", usage=last)]


def _plus(*usages: Usage) -> Usage:
    return _usage(
        sum(u.input_tokens for u in usages),
        sum(u.output_tokens for u in usages),
        sum(u.cache_read_input_tokens for u in usages),
        sum(u.cache_creation_input_tokens for u in usages),
    )


def _read(u: Usage) -> int:
    return u.input_tokens + u.cache_read_input_tokens + u.cache_creation_input_tokens


# One boundary, an API error's end.
# ----------------------------------------------------------

ONE_TOTALS = _usage(179_089, 75_567, 7_834_168, 1_155_834)
ONE_CUT = _usage(2, 3, 261_580, 2_879)
ONE_CALL = _usage(5, 20_000, 930_000, 10_950)
ONE_LINES = _lines(
    23, _usage(7_000, 2_000, 280_000, 49_000), _usage(25_082, 11_564, 482_588, 64_005)
)
ONE_CUT_LINE = MessageUsage(message_id="msg_cut", usage=ONE_CUT, abandoned=True)


# --- three boundaries, a completed end ----------------------------------------------------------

THREE_TOTALS = _usage(305_302, 204_279, 20_290_037, 3_190_305)
THREE_CUT = _usage(2, 3, 670_000, 11_345)
THREE_CALLS = _usage(9, 60_000, 2_700_000, 73_877)
THREE_LINES = _lines(
    42, _usage(7_000, 3_000, 400_000, 70_000), _usage(18_291, 21_276, 520_037, 235_083)
)
THREE_CUT_LINE = MessageUsage(message_id="msg_cut", usage=THREE_CUT, abandoned=True)


def _usage_of(u: Usage) -> dict[str, int]:
    return {
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_read_input_tokens": u.cache_read_input_tokens,
        "cache_creation_input_tokens": u.cache_creation_input_tokens,
    }


def stream_of(
    lines: list[MessageUsage],
    sizes: tuple[int, ...],
    result: dict[str, Any] | None,
) -> str:
    """A stand-in stream that reads back as ``lines``, with a boundary per size, then ``result``.

    Each complete line is a ``message_start``, its ``message_delta`` and ``message_stop``; a cut
    one is a ``message_start`` closed by a ``message_stop`` that marks it, as the binary writes
    them. The boundaries come after the lines; the account does not read where they stand.
    """
    events: list[dict[str, Any]] = [
        {"type": "system", "subtype": "init", "model": MODEL, "session_id": "s"}
    ]
    for line in lines:
        start = {"id": line.message_id, "usage": _usage_of(line.usage)}
        events.append(
            {
                "type": "stream_event",
                "event": {"type": "message_start", "message": start},
                "parent_tool_use_id": None,
            }
        )
        if line.abandoned:
            marked = {"api_message_id": line.message_id, "from_block_index": 0}
            events.append(
                {
                    "type": "stream_event",
                    "event": {"type": "message_stop"},
                    "parent_tool_use_id": None,
                    "api_message_id": line.message_id,
                    "abandoned_blocks": marked,
                }
            )
            continue
        for inner in ({"type": "message_delta", "usage": _usage_of(line.usage)},):
            events.append({"type": "stream_event", "event": inner, "parent_tool_use_id": None})
        events.append(
            {
                "type": "assistant",
                "message": {
                    "id": line.message_id,
                    "model": MODEL,
                    "role": "assistant",
                    "content": [{"type": "text", "text": "x"}],
                    "usage": _usage_of(line.usage),
                },
                "parent_tool_use_id": None,
            }
        )
        events.append(
            {
                "type": "stream_event",
                "event": {"type": "message_stop"},
                "parent_tool_use_id": None,
            }
        )
    for size in sizes:
        metadata = {"trigger": "auto", "pre_tokens": size}
        events.append(
            {"type": "system", "subtype": "compact_boundary", "compact_metadata": metadata}
        )
    if result is not None:
        events.append(result)
    return "".join(json.dumps(e) + "\n" for e in events)
