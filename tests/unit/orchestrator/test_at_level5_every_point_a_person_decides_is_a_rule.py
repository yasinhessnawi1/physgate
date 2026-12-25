"""At level 5 every point a person decides is a fixed rule, each application a line on the log.

A run at level 5 keeps the person's queue, and no item in it waits: each open item is decided
by its rule, written as the rule's decision (no person signed), and taken by the loop as any
decision is. Each application is a ``rule_applied`` line written before the decision. A run at
level 4 refuses such a line. The driver waits out the account's limit to its reset, applies the
rules and restarts between drives, and stops once nothing is left to decide.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, FakeGate, Rig, plan
from sizing_restart_rig import layer

from physgate.orchestrator.autonomy import (
    LEVEL5_BY,
    Driven,
    combined_verdict,
    decide_open_items,
    drive,
    owed_restarts,
    rule_counts,
    unapproved_modules,
)
from physgate.orchestrator.events import DecisionTaken, Event, Merged, RuleApplied, read_events
from physgate.orchestrator.exceptions import CorruptEventLogError
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.queue import read_queue, record_decision
from physgate.orchestrator.replay import replay
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")


def _emitter(loop: Loop) -> Any:  # noqa: ANN401 - the rule line's writer
    def emit(fields: dict[str, object]) -> RuleApplied:
        line = RuleApplied.model_validate({**loop.record.envelope(), **fields})
        loop.record.emit(line)
        return line

    return emit


def _exhausted(tmp_path: Path, **overrides: object) -> Rig:
    fields = {"autonomy": "level5", "queue_decisions": "act", "os_layer": PRESENT, **overrides}
    rig = Rig(
        tmp_path,
        gate=FakeGate(verdicts=["fail"] * 5),
        config_overrides=fields,
        dispatcher=FakeDispatcher(trajectories=tmp_path / "sessions"),
    )
    loop = rig.open()
    loop.start(plan("s1"))
    layer(loop)
    loop.run()
    loop.close()
    return rig


def test_the_last_attempt_rejected_with_a_restart_left_ends_the_module_by_the_rule(
    tmp_path: Path,
) -> None:
    rig = _exhausted(tmp_path)
    loop = rig.open()
    (item,) = loop.queue.open_items()
    assert item.source == "repair_budget_exhausted"
    applied = decide_open_items(tmp_path, loop.state, _emitter(loop))
    assert [(a.rule, a.verb, a.item_id) for a in applied] == [
        ("ended_to_restart", "reject", item.item_id)
    ]
    loop.close()
    loop = rig.open()
    layer(loop)
    loop.resume()
    loop.close()
    events = read_events(tmp_path / "events.jsonl")
    taken = [e for e in events if isinstance(e, DecisionTaken)]
    assert len(taken) == 1 and taken[0].item_id == item.item_id
    (decision,) = read_queue(tmp_path).decisions
    assert decision[1].resolved_by == LEVEL5_BY
    state = replay(events)
    assert state.subtasks["s1"].status == "rejected"
    assert owed_restarts(state, events) == ["s1"]
    assert rule_counts(events) == {"ended_to_restart": 1}
    assert unapproved_modules(events) == ()


def test_with_no_restart_left_and_a_gate_that_failed_the_module_ends_unmerged(
    tmp_path: Path,
) -> None:
    # No restart allowance (none named, and the run is measured): and the gate failed, so no
    # approve may merge the attempt: the module ends without a merge, and the run goes on.
    rig = _exhausted(tmp_path, held_out=("/held",))
    loop = rig.open()
    (applied,) = decide_open_items(tmp_path, loop.state, _emitter(loop))
    loop.close()
    assert (applied.rule, applied.verb) == ("ended_unmerged", "reject")


def test_a_level4_run_refuses_a_rule_line(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    loop = rig.open()
    loop.start(plan("s1"))
    with pytest.raises((ValueError, CorruptEventLogError)):
        loop.log.emit(RuleApplied, rule="sign_off_auto", detail="sign_off: approve")
    loop.close()


def test_reject_wins_when_reviewers_disagree() -> None:
    assert combined_verdict(["pass", "fail"]) == "fail"
    assert combined_verdict(["blocked", "fail"]) == "fail"
    assert combined_verdict(["pass", "blocked"]) == "blocked"
    assert combined_verdict(["pass", "pass"]) == "pass"


def test_the_driver_waits_out_the_limit_then_applies_the_rules_until_nothing_is_left() -> None:
    start = datetime(2026, 12, 18, 12, tzinfo=UTC)
    clock = [start]
    slept: list[float] = []
    ends = iter(
        [
            Driven(75, resume_after=start + timedelta(hours=2)),
            Driven(0),
            Driven(0),
        ]
    )
    decided = iter([["one rule"], []])
    resumed: list[int] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        clock[0] += timedelta(seconds=seconds)

    code = drive(
        run_once=lambda: next(ends),
        level5=True,
        decide=lambda: next(decided),  # type: ignore[arg-type]
        restart=lambda: [],
        now=lambda: clock[0],
        sleep=sleep,
        limit_resumed=lambda: resumed.append(1),
    )
    assert code == 0
    assert slept == [7_200.0]
    assert resumed == [1]


def test_at_level4_the_driver_only_waits_out_the_limit() -> None:
    ends = iter([Driven(75, resume_after=datetime(2000, 1, 1, tzinfo=UTC)), Driven(3)])
    code = drive(
        run_once=lambda: next(ends),
        level5=False,
        decide=lambda: pytest.fail("a level 4 run decides nothing"),
        restart=lambda: [],
        now=lambda: datetime(2026, 1, 1, tzinfo=UTC),
        sleep=lambda _: pytest.fail("a reset already past is not waited for"),
    )
    assert code == 3


def test_a_refused_resume_stops_the_driver_before_any_rule_or_restart() -> None:
    # Two is how a resume says it was refused (another review root, account or binary, a missing
    # credential): what may not go on under these conditions is not decided or restarted either.
    said: list[tuple[str, int]] = []
    ends = iter([Driven(1), Driven(2), Driven(0)])
    decided: list[str] = []

    def decide() -> list[str]:
        decided.append("asked")
        return ["one rule"] if len(decided) == 1 else []

    code = drive(
        run_once=lambda: next(ends),
        level5=True,
        decide=decide,  # type: ignore[arg-type]
        restart=lambda: [],
        now=lambda: datetime(2026, 1, 1, tzinfo=UTC),
        stopped=lambda reason, drives: said.append((reason, drives)),
    )
    assert decided == ["asked"]
    assert code == 2
    assert said == [("resume_refused", 2)]


def _merged(subtask_id: str, attempt: int) -> Event:
    fields: dict[str, Any] = {"subtask_id": subtask_id, "attempt": attempt}
    return Merged.model_construct(**fields)


def _approved_by_the_rule_at(attempt: int) -> list[Event]:
    """The rule's line on ``s1``'s last attempt, and its decision as the loop took it."""
    rule: dict[str, Any] = {"rule": "merge_unapproved", "verb": "approve", "position": None}
    by: dict[str, Any] = {"verb": "approve", "position": None, "resolved_by": LEVEL5_BY}
    return [
        RuleApplied.model_construct(subtask_id="s1", item_id="i", **rule),
        DecisionTaken.model_construct(subtask_id="s1", item_id="i", attempt=attempt, **by),
    ]


def test_a_module_is_unapproved_only_while_the_merge_the_rule_made_is_its_last() -> None:
    line, decision = _approved_by_the_rule_at(5)
    by_rule = [line, decision, _merged("s1", 5)]
    assert unapproved_modules(by_rule) == ("s1",)
    # Another module's merge after it, or an earlier merge of its own, changes nothing.
    assert unapproved_modules([*by_rule, _merged("s2", 6)]) == ("s1",)
    assert unapproved_modules([_merged("s1", 4), *by_rule]) == ("s1",)
    # Reopened, and merged once its review passed: what stands is work a reviewer accepted.
    assert unapproved_modules([*by_rule, _merged("s1", 6)]) == ()
    # Approved by the rule and never merged (the merge conflicted): nothing of it stands.
    assert unapproved_modules([line, decision]) == ()
    assert unapproved_modules([_merged("s1", 4), line, decision]) == ()
    assert unapproved_modules([line, _merged("s1", 5)]) == ()


def test_the_command_drives_resume_with_the_run_s_own_arguments(tmp_path: Path) -> None:
    import argparse

    from orch_helpers import make_config

    from physgate.orchestrator.autopilot import autopilot
    from physgate.orchestrator.run_config import write_run_config

    write_run_config(tmp_path / "run.json", make_config())
    seen: list[list[str]] = []

    def main(argv: Sequence[str]) -> int:
        seen.append(list(argv))
        return 0

    args = argparse.Namespace(
        run_dir=tmp_path, target=tmp_path, brief=None, rest=["--", "--install", "x"]
    )
    assert autopilot(args, main) == 0
    assert seen == [["resume", "--run-dir", str(tmp_path.resolve()), "--install", "x"]]


def test_a_rule_whose_decision_was_never_taken_is_not_counted(tmp_path: Path) -> None:
    rig = _exhausted(tmp_path)
    loop = rig.open()
    decide_open_items(tmp_path, loop.state, _emitter(loop))
    loop.close()
    # Killed before the loop took the decision: the line stands, and counts for nothing yet.
    events = read_events(tmp_path / "events.jsonl")
    assert any(isinstance(e, RuleApplied) for e in events)
    assert rule_counts(events) == {}


def test_the_last_attempt_ending_on_no_verdict_restarts_or_merges_as_a_rejection_does() -> None:
    from types import SimpleNamespace

    from physgate.orchestrator.autonomy import rule_for
    from physgate.orchestrator.replay import RunState

    ending = SimpleNamespace(on_reject="end_subtask", on_approve="record_only")
    item: Any = SimpleNamespace(source="review_unavailable", subtask_id="s9", consequence=ending)
    decided = rule_for(item, RunState())
    assert decided is not None and decided.rule == "ended_unmerged"
    retrying = SimpleNamespace(on_reject="retry", on_approve="record_only")
    item.consequence = retrying
    decided = rule_for(item, RunState())
    assert decided is not None and decided.rule == "no_verdict_rejected"


def test_unbuilt_decomposition_retries_are_refused() -> None:
    from orch_helpers import make_config
    from pydantic import ValidationError

    from physgate.orchestrator.run_config import RunLimits

    with pytest.raises(ValidationError, match="not built"):
        make_config(limits=RunLimits(decomposition_retries=2))


def test_a_halted_run_still_restarts_a_rejected_last_attempt_with_restarts_left(
    tmp_path: Path,
) -> None:
    from physgate.orchestrator.autonomy import may_restart, rule_for
    from physgate.orchestrator.events import Halted

    rig = _exhausted(tmp_path)
    loop = rig.open()
    (item,) = loop.queue.open_items()
    state = loop.state
    state.halted = Halted.model_validate(
        {**loop.record.envelope(), "reason": "incident", "detail": "a halt the decision ends"}
    )
    assert may_restart(state, "s1")
    decided = rule_for(item, state)
    assert decided is not None and (decided.rule, decided.verb) == ("ended_to_restart", "reject")
    loop.close()


def test_a_rule_line_is_written_once_per_item_however_often_the_rules_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.orchestrator import autonomy

    rig = _exhausted(tmp_path)
    loop = rig.open()
    real = record_decision

    def killed(*_: object, **__: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(autonomy, "record_decision", killed)
    with pytest.raises(KeyboardInterrupt):
        decide_open_items(tmp_path, loop.state, _emitter(loop))
    loop.close()
    # The next round reads the line already written and writes the decision under it.
    monkeypatch.setattr(autonomy, "record_decision", real)
    loop = rig.open()
    (again,) = decide_open_items(tmp_path, loop.state, _emitter(loop))
    loop.close()
    lines = [e for e in read_events(tmp_path / "events.jsonl") if isinstance(e, RuleApplied)]
    assert len(lines) == 1 and again == lines[0]


def test_a_refused_decision_falls_back_to_the_next_rule_and_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.orchestrator import autonomy
    from physgate.orchestrator.exceptions import QueueError

    rig = _exhausted(tmp_path)
    loop = rig.open()
    real = record_decision
    refused: list[str] = []

    def refuse_first(run_dir: Path, item_id: str, **kwargs: Any) -> object:  # noqa: ANN401
        if not refused:
            refused.append(item_id)
            msg = "the view is stale"
            raise QueueError(msg, item=item_id)
        return real(run_dir, item_id, **kwargs)

    monkeypatch.setattr(autonomy, "record_decision", refuse_first)
    (applied,) = decide_open_items(tmp_path, loop.state, _emitter(loop))
    loop.close()
    assert applied.rule != "ended_to_restart"
    assert "the queue refused ended_to_restart" in applied.detail
    loop = rig.open()
    layer(loop)
    loop.resume()
    loop.close()
    events = read_events(tmp_path / "events.jsonl")
    # Both lines stand; only the one the decision was written under counts.
    assert [e.rule for e in events if isinstance(e, RuleApplied)] == [
        "ended_to_restart",
        applied.rule,
    ]
    assert rule_counts(events) == {applied.rule: 1}


def test_a_rule_taken_in_a_later_round_is_the_one_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.orchestrator import autonomy
    from physgate.orchestrator.exceptions import QueueError

    rig = _exhausted(tmp_path)
    real = record_decision

    def refuse(_run_dir: Path, item_id: str, **_: Any) -> object:  # noqa: ANN401
        msg = "the view is stale"
        raise QueueError(msg, item=item_id)

    monkeypatch.setattr(autonomy, "record_decision", refuse)
    loop = rig.open()
    assert decide_open_items(tmp_path, loop.state, _emitter(loop)) == []
    loop.close()
    written = [e.rule for e in read_events(tmp_path / "events.jsonl") if isinstance(e, RuleApplied)]
    assert written[0] == "ended_to_restart" and len(written) >= 2
    # The next round takes the first rule after all: its line is reused, and it is the one counted.
    monkeypatch.setattr(autonomy, "record_decision", real)
    loop = rig.open()
    (applied,) = decide_open_items(tmp_path, loop.state, _emitter(loop))
    loop.close()
    assert applied.rule == "ended_to_restart"
    loop = rig.open()
    layer(loop)
    loop.resume()
    loop.close()
    events = read_events(tmp_path / "events.jsonl")
    assert rule_counts(events) == {"ended_to_restart": 1}
