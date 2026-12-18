"""A cut response the binary's totals leave out is accepted at any end of the session.

The binary's totals were seen to leave a cut response out at an API error's end, and to count
it at the scripted endpoint. Nothing ties either to the end: the session's end says why it
ended, not what the totals count. So with no compaction boundary the harness's paths read the
totals both ways. Totals equal to every line count the cut responses; totals equal to the lines
without them keep them apart, listed by the account and in no sum. Totals equal to neither
still refuse, as any difference without a boundary does. A session that ended any way at all is
read so; the words that refused a cut response for its end alone are no longer raised there.
"""

from __future__ import annotations

from typing import Any

import pytest

from physgate.orchestrator.accounting import TokenAccount, held_to_totals, reconcile
from physgate.orchestrator.exceptions import AccountingError
from physgate.orchestrator.protocols import MessageUsage, Usage

MODEL = "claude-sonnet-5"
FIRST = MessageUsage(
    message_id="msg_01",
    usage=Usage(
        input_tokens=2,
        output_tokens=180,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=46_710,
    ),
)
CUT = MessageUsage(
    message_id="msg_02",
    usage=Usage(
        input_tokens=2,
        output_tokens=1,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=55_515,
    ),
    abandoned=True,
)
ENDS = [
    ("completed", False),
    ("max_turns", True),
    ("prompt_too_long", True),
    ("api_error", True),
    ("api_error", False),
]


def _result(totals: Usage, terminal: str, is_error: bool) -> dict[str, Any]:  # noqa: FBT001
    return {
        "type": "result",
        "is_error": is_error,
        "terminal_reason": terminal,
        "modelUsage": {
            MODEL: {
                "inputTokens": totals.input_tokens,
                "outputTokens": totals.output_tokens,
                "cacheReadInputTokens": totals.cache_read_input_tokens,
                "cacheCreationInputTokens": totals.cache_creation_input_tokens,
            }
        },
    }


def _sum(*lines: MessageUsage) -> Usage:
    return Usage(
        input_tokens=sum(m.usage.input_tokens for m in lines),
        output_tokens=sum(m.usage.output_tokens for m in lines),
        cache_read_input_tokens=sum(m.usage.cache_read_input_tokens for m in lines),
        cache_creation_input_tokens=sum(m.usage.cache_creation_input_tokens for m in lines),
    )


@pytest.mark.parametrize(("terminal", "is_error"), ENDS)
def test_totals_without_the_cut_response_keep_it_apart_at_any_end(
    terminal: str, is_error: bool
) -> None:
    result = _result(_sum(FIRST), terminal, is_error)
    held = held_to_totals(result, [FIRST, CUT], compactions=0, message_id="compaction-1")
    assert held == (FIRST, CUT)
    account = TokenAccount()
    for line in held:
        account.add(
            "reviewer:r",
            line.message_id,
            line.usage,
            abandoned=line.abandoned,
            in_binary_totals=line.in_binary_totals,
        )
    assert account.total() == _sum(FIRST)
    assert account.abandoned() == {"reviewer:r": CUT.usage}


@pytest.mark.parametrize(("terminal", "is_error"), ENDS)
def test_totals_with_the_cut_response_count_it_at_any_end(terminal: str, is_error: bool) -> None:
    result = _result(_sum(FIRST, CUT), terminal, is_error)
    held = reconcile(result, [FIRST, CUT], compactions=0, message_id="compaction-1")
    assert held[1].in_binary_totals
    assert _sum(*held) == _sum(FIRST, CUT)


@pytest.mark.parametrize(("terminal", "is_error"), ENDS)
def test_totals_equal_to_neither_still_refuse(terminal: str, is_error: bool) -> None:
    short = _sum(FIRST).model_copy(update={"input_tokens": 1})
    with pytest.raises(AccountingError) as caught:
        held_to_totals(
            _result(short, terminal, is_error),
            [FIRST, CUT],
            compactions=0,
            message_id="compaction-1",
        )
    assert "differs from the binary's own totals" in str(caught.value)


@pytest.mark.parametrize(("terminal", "is_error"), ENDS)
def test_the_harness_s_paths_never_refuse_a_cut_response_for_its_end(
    terminal: str, is_error: bool
) -> None:
    for totals in (_sum(FIRST), _sum(FIRST, CUT)):
        try:
            held_to_totals(
                _result(totals, terminal, is_error),
                [FIRST, CUT],
                compactions=0,
                message_id="compaction-1",
            )
        except AccountingError as exc:  # pragma: no cover - the failure is the message
            assert "did not end in an API error" not in str(exc)
            raise


def test_a_result_without_totals_checks_nothing_and_adds_no_line() -> None:
    assert reconcile(None, [FIRST, CUT], compactions=2, message_id="compaction-1") == (FIRST, CUT)
