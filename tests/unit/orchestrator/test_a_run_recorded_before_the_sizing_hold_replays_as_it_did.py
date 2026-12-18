"""A run recorded before the sizing hold existed replays as it did, step for step.

The recorded log is the shape a real run left: sizing's first pass failed every attempt, went to
a person and was rejected before drive's first attempt began; drive, firmware and the closing
pass then ran and merged, a person signed drive off, and the run ended ``incomplete`` with sizing
not restartable. It was written by the code before the hold, over the loop's stand-in ports, and
that code's ledger and its next step after every line are kept beside it.

Its first line names no ``sizing_restart``, so it replays under today's rules: the same next step
after every line, the same ledger, byte for byte, the same printed end, and sizing's first pass
still refused a restart with the words it had. The same log with the hold on its first line is a
different run's, and replay refuses its first dispatch after the rejection.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from sizing_restart_rig import BUDGET, CLOSING, DRIVE

from physgate.orchestrator import restart_rules
from physgate.orchestrator.events import RunStarted, read_events
from physgate.orchestrator.exceptions import CorruptEventLogError
from physgate.orchestrator.replay import replay
from physgate.orchestrator.waiting import printed_step

RECORDED = Path(__file__).parent / "recorded" / "run_incomplete_after_a_rejected_first_sizing_pass"
#: The digest of the ledger the code before the hold projected from the recorded log.
LEDGER_SHA256 = "988b3d5c450f0d7c447500214e4730856d3add11dedeaed5073ada44787272a1"
#: The words a first pass was refused a restart with before the hold existed.
NEVER = "sizing's passes are never restarted: every module depends on them"


def _recorded() -> dict[str, object]:
    found: dict[str, object] = json.loads((RECORDED / "steps.json").read_text())
    return found


def test_the_log_names_no_hold_and_every_line_reads_back_as_written() -> None:
    events = read_events(RECORDED / "events.jsonl")
    first = events[0]
    assert isinstance(first, RunStarted)
    assert "sizing_restart" not in json.loads(first.model_dump_json())
    assert first.restarts == 2
    for line, event in zip(
        (RECORDED / "events.jsonl").read_text().splitlines(), events, strict=True
    ):
        assert json.loads(event.model_dump_json()) == json.loads(line)


def test_every_line_is_followed_by_the_step_the_code_before_the_hold_took() -> None:
    events = read_events(RECORDED / "events.jsonl")
    kinds = [replay(events[:n]).next_step().kind for n in range(1, len(events) + 1)]
    assert kinds == _recorded()["next_steps"]
    assert "restart_owed" not in kinds


def test_the_ledger_and_the_printed_end_are_the_ones_it_had() -> None:
    state = replay(read_events(RECORDED / "events.jsonl"))
    projected = b"".join(line.model_dump_json().encode() + b"\n" for line in state.ledger)
    assert hashlib.sha256(projected).hexdigest() == LEDGER_SHA256
    assert projected == (RECORDED / "ledger.jsonl").read_bytes()
    recorded = _recorded()
    assert printed_step(state.next_step().kind, state) == (recorded["printed"], recorded["exit"])
    assert state.subtasks[BUDGET].status == "rejected"
    assert all(state.subtasks[s].status == "done" for s in (DRIVE, CLOSING))


def test_the_first_pass_is_still_refused_a_restart_with_the_words_it_had() -> None:
    state = replay(read_events(RECORDED / "events.jsonl"))
    assert restart_rules.refusal(state, BUDGET) == NEVER
    assert restart_rules.refusal(state, CLOSING) == NEVER


def test_the_same_log_under_the_hold_is_refused_at_its_first_dispatch_after_the_rejection(
    tmp_path: Path,
) -> None:
    rows = (RECORDED / "events.jsonl").read_text().splitlines()
    first = json.loads(rows[0]) | {"sizing_restart": "hold"}
    held = tmp_path / "events.jsonl"
    held.write_text("\n".join([json.dumps(first), *rows[1:]]) + "\n")
    with pytest.raises(CorruptEventLogError) as caught:
        replay(read_events(held))
    assert "restart" in caught.value.context["reason"]
    assert DRIVE in caught.value.context["reason"]
