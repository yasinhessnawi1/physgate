"""A compaction's call is bounded by the context size its own stream names, not by the window.

The call that writes a compaction's summary reads the conversation it summarises: the size the
stream's boundary names (``pre_tokens``). The difference the totals leave beyond the lines is
taken as those calls' usage only where its input classes are within the sum of the sizes the
boundaries name, never within a flat window per boundary that names one. A boundary that names
none is held to the window, as every boundary was before the sizes were read, and the line it
allows says the account fell back on it. The two real review sessions' figures still fit:
940,955 against a boundary of 988,451, and 2,773,886 against three that sum to 3,035,293. What
the account's own check accepts and what ``explained`` calls explained are one reading: the cut
responses' reads count only where the totals count them.
"""

from __future__ import annotations

import pytest
from account_shapes import (
    ONE_CUT_LINE,
    ONE_LINES,
    ONE_TOTALS,
    THREE_CUT_LINE,
    THREE_LINES,
    THREE_TOTALS,
    _plus,
    _result,
    _usage,
)

from physgate.orchestrator.accounting import reconcile
from physgate.orchestrator.exceptions import UnreconciledError
from physgate.orchestrator.protocols import UnreconciledAccount

THREE_SIZES = (942_153, 1_078_589, 1_014_551)


def test_a_difference_past_the_boundary_s_own_size_is_refused() -> None:
    totals = _plus(*(m.usage for m in ONE_LINES), _usage(0, 0, 900_000, 0))
    with pytest.raises(UnreconciledError) as caught:
        reconcile(
            _result(totals, terminal="completed"),
            list(ONE_LINES),
            compactions=1,
            message_id="compaction-1",
            pre_tokens=(150_000,),
        )
    assert not caught.value.account.explained(output_bound=64_000)


def test_a_boundary_that_names_no_size_is_held_to_the_window_and_the_line_says_so() -> None:
    # The stream's boundary names no context size: the call is held to the window, as every
    # boundary was before the sizes were read, and the line it allows says it fell back on it.
    for pre_tokens in ((None,), ()):
        totals = _plus(*(m.usage for m in ONE_LINES), _usage(0, 0, 900_000, 0))
        held = reconcile(
            _result(totals, terminal="completed"),
            list(ONE_LINES),
            compactions=1,
            message_id="compaction-1",
            pre_tokens=pre_tokens,
        )
        (call,) = [m for m in held if m.compaction]
        assert call.window_bound, pre_tokens
        assert '"window_bound":true' in call.model_dump_json()


def test_past_the_window_a_boundary_that_names_no_size_is_still_refused() -> None:
    totals = _plus(*(m.usage for m in ONE_LINES), _usage(0, 0, 1_000_001, 0))
    with pytest.raises(UnreconciledError) as caught:
        reconcile(
            _result(totals, terminal="completed"),
            list(ONE_LINES),
            compactions=1,
            message_id="compaction-1",
            pre_tokens=(None,),
        )
    assert not caught.value.account.explained(output_bound=64_000)


def test_a_named_size_that_fits_says_nothing_of_the_window() -> None:
    totals = _plus(*(m.usage for m in ONE_LINES), _usage(0, 0, 100_000, 0))
    held = reconcile(
        _result(totals, terminal="completed"),
        list(ONE_LINES),
        compactions=2,
        message_id="compaction-1",
        pre_tokens=(150_000, None),
    )
    (call,) = [m for m in held if m.compaction]
    assert not call.window_bound
    assert "window_bound" not in call.model_dump_json()


@pytest.mark.parametrize(
    ("totals", "lines", "cut", "sizes"),
    [
        pytest.param(ONE_TOTALS, ONE_LINES, ONE_CUT_LINE, (988_451,), id="one"),
        pytest.param(THREE_TOTALS, THREE_LINES, THREE_CUT_LINE, THREE_SIZES, id="three"),
    ],
)
def test_the_real_sessions_figures_still_fit_their_own_sizes(
    totals: object, lines: object, cut: object, sizes: tuple[int, ...]
) -> None:
    held = reconcile(
        _result(totals, terminal="completed"),  # type: ignore[arg-type]
        [*lines, cut],  # type: ignore[misc,list-item]
        compactions=len(sizes),
        message_id="compaction-1",
        pre_tokens=sizes,
    )
    assert any(m.compaction for m in held)


def test_the_cut_reads_explain_only_where_the_totals_count_the_cut() -> None:
    # Counting the cut response leaves a negative class, so the totals left it out: its read
    # explains nothing, and past the boundary's own size the difference is not explained.
    account = UnreconciledAccount(
        totals=_usage(0, 1_000, 50_000, 1_050_000),
        lines=_usage(0, 0, 0, 0),
        cut=_usage(0, 0, 300_000, 0),
        compactions=1,
        pre_tokens=(990_000,),
        reason="r",
    )
    assert not account.explained(output_bound=64_000)
    # Counted where it can be: the difference less the cut is within the size.
    counted = account.model_copy(update={"totals": _usage(0, 1_000, 350_000, 600_000)})
    assert counted.explained(output_bound=64_000)
