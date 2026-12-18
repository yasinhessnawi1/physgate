"""The plan's review holds an account its totals do not bear out as an attempt's review does.

Under ``halt`` its session's account ends the run it starts with the incident and its figures,
what it spent recorded first; under ``record`` a review that came to no verdict still has its
account recorded, the difference as a line of its own and then the figures, beside why it came
to none.
"""

from __future__ import annotations

from pathlib import Path

from test_decompose_reviews_the_plan_before_it_writes_anything import (
    DESIGN,
    REVIEWING,
    Calls,
    StandIn,
    _args,
    _exit,
    _log,
    _usage,
    calls,  # noqa: F401 - the fixture the tests name
)

from physgate.orchestrator.exceptions import ReviewUnavailableError, UnreconciledError
from physgate.orchestrator.protocols import MessageUsage, UnreconciledAccount, Usage

SESSION = "review-session-9"
SPENT = (MessageUsage(message_id="r9", usage=_usage(3)),)


def _account() -> UnreconciledAccount:
    lines = _usage(3)
    return UnreconciledAccount(
        totals=Usage(
            input_tokens=lines.input_tokens + 50,
            output_tokens=lines.output_tokens,
            cache_read_input_tokens=lines.cache_read_input_tokens,
            cache_creation_input_tokens=lines.cache_creation_input_tokens,
        ),
        lines=lines,
        cut=_usage(0),
        compactions=0,
        reason="the per-message account differs from the binary's own totals",
        session_id=SESSION,
        attribution=f"reviewer:{SESSION}",
        seal_sha256="c" * 64,
    )


def test_under_halt_the_plan_review_s_account_halts_the_run_with_its_figures(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the fixture
) -> None:
    error = UnreconciledError(
        "the per-message account differs from the binary's own totals",
        account=_account(),
        lines=SPENT,
    )
    assert _exit(_args(tmp_path, REVIEWING), StandIn(error)) == 1
    log = _log(tmp_path)
    assert [one["kind"] for one in log[-2:]] == ["incident", "halted"]
    assert log[-2]["cause"] == "account_unreconciled"
    assert log[-2]["account"]["attribution"] == f"reviewer:{SESSION}"
    assert log[-1]["detail"] == "account_unreconciled"
    spent = [one for one in log if one["kind"] == "tokens_used"]
    assert spent[-1]["attribution"] == f"reviewer:{SESSION}"
    assert spent[-1]["message_id"] == "r9"


def test_under_record_a_plan_review_with_no_verdict_has_its_account_recorded(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the fixture
) -> None:
    error = ReviewUnavailableError(
        "a required file was not read in full",
        cause="reading_incomplete",
        session_id=SESSION,
        reviewer_model=DESIGN,
        usage=SPENT,
        unreconciled=_account(),
    )
    params = {**REVIEWING, "accounting_mismatch": "record"}
    assert _exit(_args(tmp_path, params), StandIn(error)) == 0
    log = _log(tmp_path)
    kinds = [one["kind"] for one in log]
    assert kinds[-1] == "design_review_ran"
    assert log[-1]["unavailable"]["cause"] == "reading_incomplete"
    (recorded,) = [one for one in log if one["kind"] == "account_recorded"]
    assert recorded["account"]["attribution"] == f"reviewer:{SESSION}"
    settled = [one for one in log if one.get("message_id") == "unreconciled-1"]
    assert len(settled) == 1 and settled[0]["usage"]["input_tokens"] == 50
