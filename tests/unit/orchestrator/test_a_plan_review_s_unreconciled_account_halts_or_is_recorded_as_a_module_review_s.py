"""The plan's review holds an account its totals do not bear out as an attempt's review does.

Under ``halt`` its session's account ends the run it starts with the incident and its figures,
what it spent recorded first; under ``record`` a review that came to no verdict still has its
account recorded, the difference as a line of its own and then the figures, beside why it came
to none. Either way the run that was started opens again: the review's own line is in the opening,
so a person can resolve the halt and the run then goes on, and the line that settles the account
is one the rounds' journal accounts for.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from test_decompose_reviews_the_plan_before_it_writes_anything import (
    DESIGN,
    REVIEWING,
    Calls,
    StandIn,
    _args,
    _exit,
    _log,
    _usage,
    _verdict,
    calls,  # noqa: F401 - the fixture the tests name
)

from physgate.orchestrator.events import StageEntered
from physgate.orchestrator.exceptions import (
    ReviewUnavailableError,
    RunStateError,
    UnreconciledError,
)
from physgate.orchestrator.incident import record_resolution
from physgate.orchestrator.protocols import MessageUsage, UnreconciledAccount, Usage
from physgate.orchestrator.record import RunRecord
from physgate.orchestrator.run_config import load_run_config

SESSION = "review-session-9"
STREAM = b'{"type":"result"}\n'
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
        seal_sha256=hashlib.sha256(STREAM).hexdigest(),
    )


def _open(tmp_path: Path) -> RunRecord:
    run_dir = tmp_path / "run"
    return RunRecord(load_run_config(run_dir / "run.json"), run_dir)


def _halted(tmp_path: Path) -> None:
    error = UnreconciledError(
        "the per-message account differs from the binary's own totals",
        account=_account(),
        lines=SPENT,
    )
    assert _exit(_args(tmp_path, REVIEWING), StandIn(error)) == 1


def _unavailable() -> ReviewUnavailableError:
    return ReviewUnavailableError(
        "a required file was not read in full",
        cause="reading_incomplete",
        session_id=SESSION,
        reviewer_model=DESIGN,
        usage=SPENT,
        unreconciled=_account(),
    )


def test_under_halt_the_plan_review_s_account_halts_the_run_with_its_figures(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the fixture
) -> None:
    _halted(tmp_path)
    log = _log(tmp_path)
    assert [one["kind"] for one in log[-3:]] == ["design_review_ran", "incident", "halted"]
    assert log[-3]["unavailable"]["session_id"] == SESSION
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
    params = {**REVIEWING, "accounting_mismatch": "record"}
    assert _exit(_args(tmp_path, params), StandIn(_unavailable())) == 0
    log = _log(tmp_path)
    kinds = [one["kind"] for one in log]
    assert kinds[-1] == "design_review_ran"
    assert log[-1]["unavailable"]["cause"] == "reading_incomplete"
    (recorded,) = [one for one in log if one["kind"] == "account_recorded"]
    assert recorded["account"]["attribution"] == f"reviewer:{SESSION}"
    settled = [one for one in log if one.get("message_id") == "unreconciled-1"]
    assert len(settled) == 1 and settled[0]["usage"]["input_tokens"] == 50


def test_the_halted_run_opens_takes_the_resolution_and_goes_on(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the fixture
) -> None:
    _halted(tmp_path)
    record = _open(tmp_path)
    assert record.state.next_step().kind == "halted"
    record.close()
    streams = tmp_path / "run" / "sessions" / SESSION
    streams.mkdir(parents=True)
    (streams / "stdout.jsonl").write_bytes(STREAM)
    record_resolution(
        tmp_path / "run",
        by="a person",
        reason="the binary's figure, read by hand, is the account",
        confirm=lambda _: "yes",
        notice=lambda _: None,
    )
    # No attempt is in progress for a resume to name, so the resolution itself ends the halt.
    record = _open(tmp_path)
    step = record.state.next_step()
    assert (step.kind, step.attempt) == ("attempt", 1)
    assert step.subtask_id is not None
    record.emit(
        StageEntered(**record.envelope(), subtask_id=step.subtask_id, attempt=1, stage="resolve")
    )
    record.close()
    _open(tmp_path).close()


@pytest.mark.parametrize("ending", ["no_verdict", "pass"])
def test_a_run_whose_plan_review_s_account_was_settled_opens(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the fixture
    ending: str,
) -> None:
    passed = _verdict("pass").model_copy(
        update={"session_id": SESSION, "usage": SPENT, "unreconciled": _account()}
    )
    params = {**REVIEWING, "accounting_mismatch": "record"}
    reviewer = StandIn(_unavailable() if ending == "no_verdict" else passed)
    assert _exit(_args(tmp_path, params), reviewer) == 0
    settled = [one for one in _log(tmp_path) if one.get("message_id") == "unreconciled-1"]
    assert len(settled) == 1
    record = _open(tmp_path)
    assert record.state.next_step().kind == "attempt"
    record.close()


def test_a_settling_line_the_journal_does_not_give_is_refused(
    tmp_path: Path,
    calls: Calls,  # noqa: F811 - the fixture
) -> None:
    params = {**REVIEWING, "accounting_mismatch": "record"}
    assert _exit(_args(tmp_path, params), StandIn(_unavailable())) == 0
    log = tmp_path / "run" / "events.jsonl"
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    (settled,) = [one for one in lines if one.get("message_id") == "unreconciled-1"]
    settled["usage"]["input_tokens"] += 1
    log.write_text("".join(json.dumps(one) + "\n" for one in lines))
    with pytest.raises(RunStateError) as refused:
        _open(tmp_path)
    assert refused.value.context["disagrees"] == "tokens"
