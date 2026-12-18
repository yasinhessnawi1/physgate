"""A person resolves a halt on an unreconciled account at a terminal, bound to its figures.

``physgate incident resolve`` takes the halt of one ``account_unreconciled`` incident with the
gate it has always had: refused unless a person is at a terminal, a name, a reason and ``yes``.
It shows the session, its stream's seal, the totals, the counted lines, the cut responses kept
apart, each boundary's size and the difference; then writes the difference as a token line of
its own and the resolution, which carries the incident's figures whole, so a result file can
disclose it. The resume goes on: the account equals the binary's totals, the review the halt
cut is owed again and runs, and nothing halts again on the same session. The replay refuses a
resolution whose figures are not the incident's. A tampered stream is never resolved.
"""

from __future__ import annotations

import functools
import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from design_review_rig import outcome_of
from loop_fakes import FakeDispatcher, KilledError
from unreconciled_rig import (
    BOUNDARY_SIZE,
    DIFFERENCE,
    REVIEW_LINES,
    ROLE_LINES,
    STREAM_BYTES,
    STREAM_SEAL,
    UnreconciledDispatcher,
    UnreconciledReviewer,
    drive,
    figures,
    rig,
)

from physgate.cli import main
from physgate.orchestrator.accounting import UNRECONCILED_LINE, TokenAccount
from physgate.orchestrator.events import (
    AccountResolved,
    Incident,
    ReviewRan,
    SessionEnded,
    TokensUsed,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, RunStateError
from physgate.orchestrator.incident import record_resolution
from physgate.orchestrator.ports import Leftover
from physgate.orchestrator.replay import replay


class _Stdin(io.StringIO):
    def isatty(self) -> bool:
        return False


def _sealed_stream(tmp_path: Path) -> None:
    """The halted session's stream as its figures sealed it, where a resolution reads it again."""
    incidents = [e for e in _events(tmp_path) if isinstance(e, Incident)]
    if not incidents or incidents[-1].account is None:
        return
    session_id = incidents[-1].account.session_id or "none"
    sdir = tmp_path / "sessions" / session_id
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "stdout.jsonl").write_bytes(STREAM_BYTES)


def _resolve(tmp_path: Path, answer: str = "yes", **given: str) -> tuple[Any, list[str]]:
    _sealed_stream(tmp_path)
    shown: list[str] = []
    resolved = record_resolution(
        tmp_path,
        by=given.get("by", "a person"),
        reason=given.get("reason", "the binary's figure, read by hand, is the account"),
        confirm=lambda _: answer,
        notice=shown.append,
    )
    return resolved, shown


def _events(tmp_path: Path) -> list[Any]:
    return list(read_events(tmp_path / "events.jsonl"))


def test_the_command_refuses_unless_a_person_is_at_a_terminal_and_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert drive(rig(tmp_path, "halt")) == "halted"
    before = (tmp_path / "events.jsonl").read_bytes()
    monkeypatch.setattr(sys, "stdin", _Stdin("yes\n"))
    rc = main(["incident", "resolve", "--run-dir", str(tmp_path), "--by", "a", "--reason", "b"])
    assert rc == 2
    assert "only by a person at a terminal" in capsys.readouterr().err
    assert (tmp_path / "events.jsonl").read_bytes() == before


def test_a_role_session_s_halt_is_shown_recorded_and_the_resume_goes_on(tmp_path: Path) -> None:
    made = rig(tmp_path, "halt", dispatcher=UnreconciledDispatcher(boundary=True))
    assert drive(made) == "halted"
    early = outcome_of(lambda: drive(made, resume=True))
    assert isinstance(early, RunStateError), early
    resolved, shown = _resolve(tmp_path)
    account = figures("session:sess-1", ROLE_LINES, boundary=True)
    text = "\n".join(shown)
    assert "session sess-1 (session:sess-1)" in text
    assert f"stream sealed: {STREAM_SEAL}" in text
    assert f"compaction boundaries: 1 ({BOUNDARY_SIZE})" in text
    assert "input 5, output 3, cache read 900, cache write 40" in text
    assert isinstance(resolved, AccountResolved)
    assert resolved.account == account and resolved.by == "a person"
    events = _events(tmp_path)
    assert [e.kind for e in events][-2:] == ["tokens_used", "account_resolved"]
    line = events[-2]
    assert (line.message_id, line.usage, line.unreconciled) == (UNRECONCILED_LINE, DIFFERENCE, True)
    assert outcome_of(lambda: drive(made, resume=True)) == "done"
    events = _events(tmp_path)
    assert len([e for e in events if isinstance(e, Incident)]) == 1
    assert [e.session_id for e in events if isinstance(e, SessionEnded)] == ["sess-1"]
    spent = TokenAccount.from_events(events).by_attribution()["session:sess-1"]
    assert spent == account.totals
    replay(events)


def test_a_review_s_halt_is_resolved_and_the_review_runs_again_at_the_resume(
    tmp_path: Path,
) -> None:
    reviewer = UnreconciledReviewer()
    made = rig(tmp_path, "halt", dispatcher=FakeDispatcher(), reviewer=reviewer)
    assert drive(made) == "halted"
    _resolve(tmp_path)
    assert outcome_of(lambda: drive(made, resume=True)) == "done"
    events = _events(tmp_path)
    assert reviewer.calls == [1, 2]
    assert len([e for e in events if isinstance(e, Incident)]) == 1
    assert [e.result.session_id for e in events if isinstance(e, ReviewRan)] == ["rev-2"]
    account = TokenAccount.from_events(events).by_attribution()
    assert account["reviewer:rev-1"] == figures("reviewer:rev-1", REVIEW_LINES).totals
    # Each line once: the first review's lines were not written again.
    ids = [e.message_id for e in events if isinstance(e, TokensUsed) and "rev-1" in e.attribution]
    assert ids == ["r1", UNRECONCILED_LINE]
    replay(events)


def test_a_leftover_s_halt_is_resolved_and_the_leftover_is_not_read_again(
    tmp_path: Path,
) -> None:
    # The first session is killed with its orchestrator; the resume finds it left.
    dispatcher = UnreconciledDispatcher(unreconciled_on=0, kill_on=1)
    made = rig(tmp_path, "halt", dispatcher=dispatcher)
    with pytest.raises(KilledError):
        drive(made)
    dispatcher.leftover = Leftover(
        session_id="left-1",
        pid=1,
        killed=0,
        stopped=False,
        kind="session",
        usage=ROLE_LINES,
        complete=True,
        unreconciled=figures("session:left-1", ROLE_LINES),
    )
    # The resume reads the leftover first, records the incident and its halt, and goes no further.
    stopped = outcome_of(lambda: drive(made, resume=True))
    assert isinstance(stopped, RunStateError), stopped
    _resolve(tmp_path)
    assert outcome_of(lambda: drive(made, resume=True)) == "done"
    events = _events(tmp_path)
    assert len([e for e in events if isinstance(e, Incident)]) == 1
    assert len([e for e in events if e.kind == "leftover_read"]) == 1
    spent = TokenAccount.from_events(events).by_attribution()["session:left-1"]
    assert spent == figures("session:left-1", ROLE_LINES).totals
    replay(events)


def test_a_resolution_not_confirmed_or_without_a_name_records_nothing(tmp_path: Path) -> None:
    assert drive(rig(tmp_path, "halt")) == "halted"
    log = tmp_path / "events.jsonl"
    before = log.read_bytes()
    for answer, given, words in (
        ("no", {}, "not confirmed"),
        ("yes", {"by": " "}, "by name and with a reason"),
        ("yes", {"reason": " "}, "by name and with a reason"),
        ("yes", {"by": "rule"}, "is the rule's"),
    ):
        got = outcome_of(functools.partial(_resolve, tmp_path, answer, **given))
        assert isinstance(got, RunStateError), (answer, given, got)
        assert words in str(got)
        assert log.read_bytes() == before


def test_a_resolution_is_taken_once(tmp_path: Path) -> None:
    assert drive(rig(tmp_path, "halt")) == "halted"
    _resolve(tmp_path)
    with pytest.raises(RunStateError, match="resolved already"):
        _resolve(tmp_path)


def test_totals_short_of_the_lines_are_not_resolved_here(tmp_path: Path) -> None:
    assert drive(rig(tmp_path, "halt", dispatcher=UnreconciledDispatcher(short=True))) == "halted"
    with pytest.raises(RunStateError, match="no line settles"):
        _resolve(tmp_path)


def test_a_tampered_stream_is_never_resolved_here(tmp_path: Path) -> None:
    tampered = FakeDispatcher(tampered={1: "a tail after the result"})
    assert drive(rig(tmp_path, "halt", dispatcher=tampered)) == "halted"
    with pytest.raises(RunStateError, match="only a run halted on one managed-settings"):
        _resolve(tmp_path)


def test_the_replay_refuses_a_resolution_whose_figures_are_not_the_incident_s(
    tmp_path: Path,
) -> None:
    assert drive(rig(tmp_path, "halt")) == "halted"
    _resolve(tmp_path)
    log = tmp_path / "events.jsonl"
    lines = log.read_text().splitlines()
    last = json.loads(lines[-1])
    assert last["kind"] == "account_resolved"
    last["account"]["totals"]["input_tokens"] += 1
    log.write_text("\n".join([*lines[:-1], json.dumps(last)]) + "\n")
    with pytest.raises((CorruptEventLogError, RunStateError, ValueError)):
        replay(read_events(log))
