"""The raw arm reads a session's totals as it always did; only the harness's paths changed.

The harness's session ends now settle a cut response against a compaction's call at any end
(``accounting.reconcile``). The raw arm and the per-role trials keep their own reading
(``accounting.compaction_of``), so an arm's record is what it was: the same refusal, in the same
words, for each shape that refused before.
"""

from __future__ import annotations

from account_shapes import (
    ONE_CUT_LINE,
    ONE_LINES,
    ONE_TOTALS,
    THREE_CUT_LINE,
    THREE_LINES,
    THREE_TOTALS,
    _result,
)

from physgate.orchestrator.accounting import compaction_of, held_to_totals


def test_a_cut_response_at_a_completed_end_that_compacted_is_still_refused_by_the_arm() -> None:
    result = _result(THREE_TOTALS, terminal="completed")
    line, refused = compaction_of(result, [*THREE_LINES, THREE_CUT_LINE], compactions=3)
    assert line is None
    assert refused is not None
    assert refused.startswith(
        "a response the binary cut short, in a session that did not end in an API error: "
    )
    assert "msg_cut" in refused and "completed" in refused
    # The harness's own path reads the same session.
    held_to_totals(
        result,
        [*THREE_LINES, THREE_CUT_LINE],
        compactions=3,
        message_id="compaction-1",
        pre_tokens=(942_153, 1_078_589, 1_014_551),
    )


def test_a_difference_past_one_call_at_an_api_error_is_still_refused_by_the_arm() -> None:
    result = _result(ONE_TOTALS, terminal="api_error")
    line, refused = compaction_of(result, [*ONE_LINES, ONE_CUT_LINE], compactions=1)
    assert line is None
    assert refused is not None
    assert refused.startswith("more input than the compactions the stream shows could have read")
    assert "'difference': '1205416'" in refused
    held_to_totals(
        result,
        [*ONE_LINES, ONE_CUT_LINE],
        compactions=1,
        message_id="compaction-1",
        pre_tokens=(988_451,),
    )
