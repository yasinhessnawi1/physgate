"""An account the binary's totals do not bear out is its own finding, never a tampered stream.

After every reading the account takes, a session's or a review's lines may still differ from
its binary's totals. That is arithmetic on a stream the runtime alone wrote, and is named
``account_unreconciled``, not ``trajectory_tampered``. The run's ``accounting_mismatch`` says
what it does:

- ``halt``: an incident with the figures, recorded at the first stop: a role session's end, a
  review's end (the review owed again at the resume), or a leftover's read. A person may resolve
  it at a terminal;
- ``record``: the difference as a token line of its own, so the account still equals the
  binary's totals, then a line with the figures, and the run goes on; a review keeps its verdict.

A stream something else wrote still halts as ``trajectory_tampered`` in both.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from loop_fakes import FakeDispatcher
from orch_helpers import make_config
from unreconciled_rig import (
    DIFFERENCE,
    REVIEW_LINES,
    ROLE_LINES,
    UnreconciledDispatcher,
    UnreconciledReviewer,
    drive,
    figures,
    plus,
    rig,
)

from physgate.orchestrator.accounting import (
    UNRECONCILED_LINE,
    TokenAccount,
    unreconciled_words,
)
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.dispatch import ClaudeDispatcher
from physgate.orchestrator.events import (
    AccountRecorded,
    Halted,
    Incident,
    ReviewUnavailable,
    TokensUsed,
    read_events,
)
from physgate.orchestrator.merge import RunGit
from physgate.orchestrator.ports import Leftover


def _events(tmp_path: Path) -> list[object]:
    return list(read_events(tmp_path / "events.jsonl"))


# --- halt ---------------------------------------------------------------------------------------


def test_a_role_session_s_unreconciled_account_halts_at_its_end_with_its_figures(
    tmp_path: Path,
) -> None:
    made = rig(tmp_path, "halt")
    assert drive(made) == "halted"
    events = _events(tmp_path)
    (incident,) = [e for e in events if isinstance(e, Incident)]
    account = figures("session:sess-1", ROLE_LINES)
    assert (incident.cause, incident.subtask_id) == ("account_unreconciled", "s1")
    assert incident.account == account
    assert incident.detail == unreconciled_words(account)
    (halted,) = [e for e in events if isinstance(e, Halted)]
    assert halted.detail == "account_unreconciled in s1"
    # What it spent is on the record, the difference not yet: a person's resolution writes it.
    spent = TokenAccount.from_events(events).by_attribution()["session:sess-1"]
    assert spent == plus(*(m.usage for m in ROLE_LINES))
    assert not any(isinstance(e, TokensUsed) and e.unreconciled for e in events)


def test_a_review_s_unreconciled_account_halts_at_its_end_and_the_review_is_owed_again(
    tmp_path: Path,
) -> None:
    made = rig(tmp_path, "halt", dispatcher=FakeDispatcher(), reviewer=UnreconciledReviewer())
    assert drive(made) == "halted"
    events = _events(tmp_path)
    tail = [e.kind for e in events][-4:]
    assert tail == ["tokens_used", "review_unavailable", "incident", "halted"]
    (unavailable,) = [e for e in events if isinstance(e, ReviewUnavailable)]
    assert unavailable.retry and unavailable.session_id == "rev-1"
    (incident,) = [e for e in events if isinstance(e, Incident)]
    assert incident.account == figures("reviewer:rev-1", REVIEW_LINES)


def test_a_leftover_s_unreconciled_account_halts_at_the_resume_that_reads_it(
    tmp_path: Path,
) -> None:
    account = figures("session:left-1", ROLE_LINES)
    leftover = Leftover(
        session_id="left-1",
        pid=1,
        killed=0,
        stopped=False,
        kind="session",
        usage=ROLE_LINES,
        complete=True,
        unreconciled=account,
    )
    made = rig(tmp_path, "halt", dispatcher=UnreconciledDispatcher(unreconciled_on=0))
    made.dispatcher.leftover = leftover  # type: ignore[attr-defined]
    assert drive(made) == "halted"
    events = _events(tmp_path)
    (incident,) = [e for e in events if isinstance(e, Incident)]
    assert (incident.cause, incident.subtask_id, incident.account) == (
        "account_unreconciled",
        None,
        account,
    )


def test_a_forged_tail_is_still_a_tampered_stream_whatever_the_rule(tmp_path: Path) -> None:
    for mode in ("halt", "record"):
        here = tmp_path / mode
        made = rig(here, mode, dispatcher=FakeDispatcher(tampered={1: "a tail after the result"}))
        assert drive(made) == "halted"
        (incident,) = [e for e in _events(here) if isinstance(e, Incident)]
        assert incident.cause == "trajectory_tampered"


# --- record -------------------------------------------------------------------------------------


def _held_to_totals(tmp_path: Path, attribution: str, lines: tuple[object, ...]) -> None:
    events = _events(tmp_path)
    (recorded,) = [e for e in events if isinstance(e, AccountRecorded)]
    assert recorded.settled and recorded.account.attribution == attribution
    (line,) = [e for e in events if isinstance(e, TokensUsed) and e.unreconciled]
    assert (line.attribution, line.message_id, line.usage) == (
        attribution,
        UNRECONCILED_LINE,
        DIFFERENCE,
    )
    account = TokenAccount.from_events(events)
    assert account.by_attribution()[attribution] == recorded.account.totals
    assert account.unreconciled() == {attribution: DIFFERENCE}
    assert not any(isinstance(e, Incident) for e in events)


def test_under_record_a_role_session_s_account_is_recorded_and_the_run_goes_on(
    tmp_path: Path,
) -> None:
    made = rig(tmp_path, "record")
    assert drive(made) == "done"
    _held_to_totals(tmp_path, "session:sess-1", ROLE_LINES)


def test_under_record_a_review_keeps_its_verdict_and_its_account_is_recorded(
    tmp_path: Path,
) -> None:
    reviewer = UnreconciledReviewer(record=True)
    made = rig(tmp_path, "record", dispatcher=FakeDispatcher(), reviewer=reviewer)
    assert drive(made) == "done"
    assert reviewer.calls == [1]
    _held_to_totals(tmp_path, "reviewer:rev-1", REVIEW_LINES)


def test_under_record_a_leftover_s_account_is_recorded_beside_its_lines(tmp_path: Path) -> None:
    leftover = Leftover(
        session_id="left-1",
        pid=1,
        killed=0,
        stopped=False,
        kind="session",
        usage=ROLE_LINES,
        complete=True,
        unreconciled=figures("session:left-1", ROLE_LINES),
    )
    made = rig(tmp_path, "record", dispatcher=UnreconciledDispatcher(unreconciled_on=0))
    made.dispatcher.leftover = leftover  # type: ignore[attr-defined]
    assert drive(made) == "done"
    _held_to_totals(tmp_path, "session:left-1", ROLE_LINES)


def test_under_record_totals_short_of_the_lines_are_recorded_unsettled(tmp_path: Path) -> None:
    made = rig(tmp_path, "record", dispatcher=UnreconciledDispatcher(short=True))
    assert drive(made) == "done"
    events = _events(tmp_path)
    (recorded,) = [e for e in events if isinstance(e, AccountRecorded)]
    assert not recorded.settled
    assert not any(isinstance(e, TokensUsed) and e.unreconciled for e in events)


# --- the dispatcher's reading: a finding of its own, not a tampered stream ----------------------


@pytest.mark.parametrize("terminal", ["completed", "api_error"])
def test_the_leftover_reader_names_an_unreconciled_account_and_not_a_tampered_stream(
    tmp_path: Path, terminal: str
) -> None:
    from account_shapes import ONE_LINES, _plus, _result, _usage, stream_of

    totals = _plus(*(m.usage for m in ONE_LINES), _usage(0, 0, 0, 7))
    sdir = tmp_path / "run" / "sessions" / "left"
    sdir.mkdir(parents=True)
    (sdir / "stdout.jsonl").write_text(stream_of(ONE_LINES, (), _result(totals, terminal=terminal)))
    dispatcher = ClaudeDispatcher(
        config=make_config(),
        run=RunGit(repo=tmp_path / "run", run_dir=tmp_path / "run", run_id="run-1"),
        store_root=tmp_path / "run" / "store",
        install_bin=Path("/nonexistent/install/bin/x"),
        binary="/nonexistent/claude",
        base_url=None,
        credential=Credential("api_key", "sk-ant-test-dummy-not-a-credential"),
        review_root=Path("/nonexistent/review-scratch"),
    )
    left = dispatcher._read_leftover(  # noqa: SLF001 - the one reader of a leftover's streams
        sdir, "left", 1, 0, False, "session"
    )
    assert left.tampered is None
    assert left.unreconciled is not None
    assert left.unreconciled.attribution == "session:left"
    assert left.unreconciled.seal_sha256 == left.seal.sha256  # type: ignore[union-attr]
    assert left.unreconciled.settling() == _usage(0, 0, 0, 7)


def test_the_cost_reader_lists_the_recorded_difference_apart(tmp_path: Path) -> None:
    from physgate.evaluation.observe import cost

    made = rig(tmp_path, "record")
    assert drive(made) == "done"
    assert "unreconciled" in cost.CostLine.model_fields
    account = TokenAccount.from_events(_events(tmp_path))
    assert account.unreconciled() == {"session:sess-1": DIFFERENCE}
