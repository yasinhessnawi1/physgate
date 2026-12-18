"""A person's resolution of an unreconciled account is bound to its line and its sealed stream.

- Replay takes an ``account_resolved`` line only right after the token line that settles the
  difference, under the incident's attribution and with exactly the usage the figures give; a
  resolution with no such line before it is one no code wrote. A process killed between the line
  and the resolution leaves the line, and the next resolution writes it again: the account still
  counts it once.
- The figures name the seal the session's stream was read under; without one there is nothing to
  hold the stream to, and nothing is resolved. At the resolution the stream is read again and held
  to that seal: a stream that changed since is refused, with nothing written.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from design_review_rig import outcome_of
from unreconciled_rig import ROLE_LINES, STREAM_BYTES, UnreconciledDispatcher, drive, figures, rig

from physgate.orchestrator.accounting import UNRECONCILED_LINE, TokenAccount
from physgate.orchestrator.events import AccountResolved, TokensUsed, read_events
from physgate.orchestrator.exceptions import CorruptEventLogError, RunStateError
from physgate.orchestrator.incident import record_resolution
from physgate.orchestrator.replay import replay


def _stream(tmp_path: Path, data: bytes = STREAM_BYTES) -> None:
    sdir = tmp_path / "sessions" / "sess-1"
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "stdout.jsonl").write_bytes(data)


def _resolve(tmp_path: Path) -> Any:  # noqa: ANN401 - the resolution, or why none
    return outcome_of(
        lambda: record_resolution(
            tmp_path, by="a person", reason="read by hand", confirm=lambda _: "yes", notice=print
        )
    )


def _halted(tmp_path: Path) -> Any:  # noqa: ANN401 - the rig
    made = rig(tmp_path, "halt", dispatcher=UnreconciledDispatcher())
    assert drive(made) == "halted"
    return made


def test_a_resolution_with_no_settling_line_before_it_is_refused(tmp_path: Path) -> None:
    _halted(tmp_path)
    _stream(tmp_path)
    assert isinstance(_resolve(tmp_path), AccountResolved)
    events = list(read_events(tmp_path / "events.jsonl"))
    assert isinstance(events[-2], TokensUsed) and events[-2].message_id == UNRECONCILED_LINE
    without = [*events[:-2], events[-1]]
    with pytest.raises(CorruptEventLogError):
        replay(without)
    wrong = events[-2].model_copy(
        update={"usage": events[-2].usage.model_copy(update={"input_tokens": 1})}
    )
    with pytest.raises(CorruptEventLogError):
        replay([*events[:-2], wrong, events[-1]])


def test_a_resolution_killed_after_its_line_is_written_again_and_counted_once(
    tmp_path: Path,
) -> None:
    _halted(tmp_path)
    _stream(tmp_path)
    assert isinstance(_resolve(tmp_path), AccountResolved)
    events = list(read_events(tmp_path / "events.jsonl"))
    line, resolved = events[-2], events[-1]
    assert isinstance(line, TokensUsed) and isinstance(resolved, AccountResolved)
    # The process was killed after the line: the log ends on it, and the run is still halted.
    log = tmp_path / "events.jsonl"
    log.write_bytes(b"".join(raw + b"\n" for raw in log.read_bytes().splitlines()[:-1]))
    again = _resolve(tmp_path)
    assert isinstance(again, AccountResolved)
    events = list(read_events(log))
    assert [e.kind for e in events][-3:] == ["tokens_used", "tokens_used", "account_resolved"]
    first, second = events[-3], events[-2]
    assert isinstance(first, TokensUsed) and isinstance(second, TokensUsed)
    assert first.usage == second.usage == line.usage
    assert again.account == resolved.account
    replay(events)
    spent = TokenAccount.from_events(events).by_attribution()["session:sess-1"]
    assert spent == figures("session:sess-1", ROLE_LINES).totals


def test_figures_with_no_seal_are_not_resolved(tmp_path: Path) -> None:
    from physgate.orchestrator.accounting import unreconciled_words
    from physgate.orchestrator.incident import unreconciled_shown
    from physgate.orchestrator.record import RunRecord
    from physgate.orchestrator.run_config import load_run_config

    _halted(tmp_path)
    record = RunRecord(load_run_config(tmp_path / "run.json"), tmp_path)
    try:
        state = record.state
        incident = state.incident
        assert incident is not None and incident.account is not None
        unsealed = incident.account.model_copy(update={"seal_sha256": None})
        # Its words those figures give, so nothing but the missing seal is wrong with it.
        state.incident = incident.model_copy(
            update={"account": unsealed, "detail": unreconciled_words(unsealed)}
        )
        state.open_incidents = [state.incident]
        got = outcome_of(lambda: unreconciled_shown(state))
    finally:
        record.close()
    assert isinstance(got, RunStateError), got


def test_a_stream_that_changed_since_its_seal_is_refused_with_nothing_written(
    tmp_path: Path,
) -> None:
    _halted(tmp_path)
    _stream(tmp_path, STREAM_BYTES + b"{}\n")
    before = (tmp_path / "events.jsonl").read_bytes()
    got = _resolve(tmp_path)
    assert isinstance(got, RunStateError), got
    assert "seal" in str(got)
    assert (tmp_path / "events.jsonl").read_bytes() == before


def test_the_rig_s_seal_is_its_stream_s() -> None:
    assert (
        figures("session:sess-1", ROLE_LINES).seal_sha256
        == hashlib.sha256(STREAM_BYTES).hexdigest()
    )
