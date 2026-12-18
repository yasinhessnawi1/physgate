"""A session that compacted and holds a cut response is settled against its compaction's call.

The call that writes a compaction's summary is in the binary's per-model totals and in no line,
so the totals less the lines is that call's usage. A response the binary cut short is in the
stream with the usage it started with, and the totals may count it or leave it out. With a
boundary the two cannot be told apart by a plain sum, so the check reads the difference both
ways: with the cut responses counted (``D_in``) and with them kept apart (``D_out``). The first
that is non-negative in every class and within what the boundaries' calls could spend is taken;
neither refuses, with both figures on the refusal. That holds at any end of the session: the
check no longer refuses a cut response for the session's end alone.

The two shapes below are the ones two review sessions of a whole design run ended with. Their
token figures are the binary's, as read from the sessions' streams; the lines are made up to
sum to them, so no message of either stream is copied:

- one boundary, an API error's end: the totals less every line is 940,955 of input, one call;
  less the lines without the cut one it is 1,205,416, more than one call can read;
- three boundaries, a completed end: 2,773,886 with the cut response counted, inside three
  calls' bound; 3,455,233 without it, past it.
"""

from __future__ import annotations

import pytest
from account_shapes import (
    ONE_CALL,
    ONE_CUT,
    ONE_CUT_LINE,
    ONE_LINES,
    ONE_TOTALS,
    THREE_CALLS,
    THREE_CUT,
    THREE_CUT_LINE,
    THREE_LINES,
    THREE_TOTALS,
    _plus,
    _read,
    _result,
    _usage,
)

from physgate.orchestrator.accounting import COMPACTION_INPUT_BOUND, held_to_totals, reconcile
from physgate.orchestrator.exceptions import AccountingError, UnreconciledError
from physgate.orchestrator.protocols import MessageUsage, Usage


def test_the_one_boundary_fixture_has_the_binary_s_figures() -> None:
    assert len([*ONE_LINES, ONE_CUT_LINE]) == 24
    assert _plus(*(m.usage for m in ONE_LINES), ONE_CUT, ONE_CALL) == ONE_TOTALS
    every = _plus(*(m.usage for m in ONE_LINES), ONE_CUT)
    assert _read(ONE_TOTALS) - _read(every) == 940_955
    assert _read(ONE_TOTALS) - _read(_plus(*(m.usage for m in ONE_LINES))) == 1_205_416


def test_the_three_boundary_fixture_has_the_binary_s_figures() -> None:
    assert len([*THREE_LINES, THREE_CUT_LINE]) == 43
    assert _plus(*(m.usage for m in THREE_LINES), THREE_CUT, THREE_CALLS) == THREE_TOTALS
    every = _plus(*(m.usage for m in THREE_LINES), THREE_CUT)
    assert _read(THREE_TOTALS) - _read(every) == 2_773_886
    assert _read(THREE_TOTALS) - _read(_plus(*(m.usage for m in THREE_LINES))) == 3_455_233


#: The context size each boundary of the two sessions' streams names (``pre_tokens``).
ONE_SIZES = (988_451,)
THREE_SIZES = (942_153, 1_078_589, 1_014_551)
SHAPES = [
    pytest.param(ONE_TOTALS, ONE_LINES, ONE_CUT_LINE, ONE_CALL, ONE_SIZES, id="one boundary"),
    pytest.param(
        THREE_TOTALS, THREE_LINES, THREE_CUT_LINE, THREE_CALLS, THREE_SIZES, id="three boundaries"
    ),
]


@pytest.mark.parametrize("terminal", ["api_error", "completed"])
@pytest.mark.parametrize(("totals", "lines", "cut", "call", "sizes"), SHAPES)
def test_the_cut_response_is_counted_and_the_rest_is_the_compaction_s_call(  # noqa: PLR0913
    totals: Usage,
    lines: list[MessageUsage],
    cut: MessageUsage,
    call: Usage,
    sizes: tuple[int, ...],
    terminal: str,
) -> None:
    result = _result(totals, terminal=terminal)
    held = held_to_totals(
        result,
        [*lines, cut],
        compactions=len(sizes),
        message_id="compaction-1",
        pre_tokens=sizes,
    )
    by_id = {m.message_id: m for m in held}
    assert by_id["msg_cut"].abandoned and by_id["msg_cut"].in_binary_totals
    assert by_id["compaction-1"].compaction and by_id["compaction-1"].usage == call
    assert _plus(*(m.usage for m in held if m.counted)) == totals


def test_totals_that_leave_the_cut_response_out_make_the_rest_the_call_and_keep_it_apart() -> None:
    # The totals count the lines and the call; the cut response read more cache than the call,
    # so counting it would leave a negative class.
    cut = MessageUsage(message_id="msg_cut", usage=_usage(2, 3, 950_000, 0), abandoned=True)
    totals = _plus(*(m.usage for m in ONE_LINES), ONE_CALL)
    held = reconcile(
        _result(totals, terminal="completed"),
        [*ONE_LINES, cut],
        compactions=1,
        message_id="compaction-1",
        pre_tokens=ONE_SIZES,
    )
    by_id = {m.message_id: m for m in held}
    assert by_id["msg_cut"].abandoned and not by_id["msg_cut"].in_binary_totals
    assert by_id["compaction-1"].usage == ONE_CALL
    assert _plus(*(m.usage for m in held if m.counted)) == totals


def test_both_figures_past_the_bound_refuse_with_both_on_the_refusal() -> None:
    # Less the lines without the cut one: past one call's bound; less every line: past it too.
    totals = _plus(*(m.usage for m in ONE_LINES), ONE_CUT, _usage(0, 0, 990_000, 20_000))
    with pytest.raises(UnreconciledError) as caught:
        reconcile(
            _result(totals, terminal="api_error"),
            [*ONE_LINES, ONE_CUT_LINE],
            compactions=1,
            message_id="compaction-1",
            pre_tokens=(988_451,),
        )
    context = caught.value.context
    assert int(context["counted_read"]) == 1_010_000
    assert int(context["apart_read"]) == 1_010_000 + _read(ONE_CUT)
    assert context["cut_read"] == str(_read(ONE_CUT))
    assert context["pre_tokens"] == "988451"
    account = caught.value.account
    assert account.totals == totals and account.cut == ONE_CUT
    assert account.compactions == 1 and account.pre_tokens == (988_451,)
    # The lines it would record: every line, the cut one kept apart, and no compaction line.
    assert [m.message_id for m in caught.value.lines] == [
        *(m.message_id for m in ONE_LINES),
        "msg_cut",
    ]
    assert not any(m.in_binary_totals for m in caught.value.lines)
    assert account.lines == _plus(*(m.usage for m in ONE_LINES))
    assert account.settling() == _usage(*(
        getattr(totals, f) - getattr(account.lines, f)
        for f in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                  "cache_creation_input_tokens")
    ))  # fmt: skip
    assert _read(totals) - _read(account.lines) > COMPACTION_INPUT_BOUND


def test_a_negative_class_both_ways_refuses() -> None:
    totals = _plus(*(m.usage for m in ONE_LINES[:-1]))
    with pytest.raises(AccountingError):
        reconcile(
            _result(totals, terminal="completed"),
            [*ONE_LINES, ONE_CUT_LINE],
            compactions=1,
            message_id="compaction-1",
        )


def test_an_output_past_the_bound_both_ways_refuses() -> None:
    totals = _plus(*(m.usage for m in ONE_LINES), ONE_CUT, _usage(0, 70_000, 0, 0))
    with pytest.raises(UnreconciledError):
        reconcile(
            _result(totals, terminal="completed"),
            [*ONE_LINES, ONE_CUT_LINE],
            compactions=1,
            message_id="compaction-1",
        )


def test_a_cut_response_an_earlier_invocation_counted_stays_counted() -> None:
    earlier = ONE_CUT_LINE.model_copy(update={"in_binary_totals": True})
    totals = _plus(*(m.usage for m in ONE_LINES), ONE_CUT, ONE_CALL)
    held = reconcile(
        _result(totals, terminal="completed"),
        [*ONE_LINES, earlier],
        compactions=1,
        message_id="compaction-2",
        pre_tokens=ONE_SIZES,
    )
    assert {m.message_id: m for m in held}["msg_cut"].in_binary_totals
    assert _plus(*(m.usage for m in held if m.counted)) == totals
