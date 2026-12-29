"""A role session that met its own turn limit or wall clock spends its attempt, where a run says so.

The raw arm's one session at its limit is the raw arm's own end. A harness session at its limit
was the machine's: run again along the retry schedule, and then the run halted. A run recorded
with ``session_limit_end: attempt`` takes it as the role's own end: the attempt is rejected for the
limit it met, nothing it left is checked, gated or reviewed, the next attempt is told so in one
sentence, and the last one goes the way of any used-up budget. A run that records nothing goes on
exactly as before, and so does every other cause in a run that does.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from arbitration_runs import driven, events_of, resume, rig_of
from escalation_states import STAND_IN, register_stand_in
from loop_fakes import FakeChanges, FakeDispatcher, FakeGate, FakeReviewer, KilledError, Rig, plan
from orch_helpers import make_config
from pydantic import ValidationError
from sizing_restart_rig import layer
from test_a_change_of_policy_limits_is_resolved_on_the_record import NOT_THE_RULE, _resolve
from test_a_change_of_policy_limits_is_resolved_on_the_record import _rig as _limits_rig
from test_a_queue_decision_acts_at_a_boundary import _resume, _start, decide

from physgate import roles
from physgate.orchestrator.budget import REPAIR_BUDGET, InfraCause
from physgate.orchestrator.escalation import BackendAnswer, EscalationInterface
from physgate.orchestrator.events import (
    AttemptRejected,
    Escalated,
    Event,
    GateRan,
    Halted,
    Incident,
    InfraRetryScheduled,
    ProposalsChecked,
    ReviewRan,
    RunStarted,
    SessionEnded,
    StageEntered,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, RunConfigError
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.replan import last_findings
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import load_run_config, write_run_config
from physgate.oslayer.probe import Present

TOLD = {
    "turn_limit": "The last session reached its turn limit before it finished.",
    "wall_clock": "The last session reached its time limit before it finished.",
}
LIMITS: list[InfraCause] = ["turn_limit", "wall_clock"]
ON = {"session_limit_end": "attempt"}


def _rig(tmp_path: Path, infra: dict[int, InfraCause], **config: object) -> Rig:
    spent = {n for n, cause in infra.items() if cause in TOLD}
    return Rig(
        tmp_path,
        dispatcher=FakeDispatcher(infra=infra, spent=spent, trajectories=tmp_path / "streams"),
        delays=(1.0, 2.0),
        config_overrides=config,
    )


def _drive(rig: Rig) -> list[Event]:
    loop = rig.open()
    loop.start(plan("s1"))
    loop.run()
    loop.close()
    return read_events(rig.run_dir / "events.jsonl")


def _of(events: list[Event], kind: Any) -> list[Any]:
    return [e for e in events if isinstance(e, kind)]


def _rejected(events: list[Event]) -> list[int]:
    return [e.attempt for e in events if isinstance(e, AttemptRejected)]


@pytest.mark.parametrize("cause", LIMITS)
def test_the_attempt_is_rejected_for_the_limit_and_the_next_is_told_so(
    tmp_path: Path, cause: InfraCause
) -> None:
    rig = _rig(tmp_path, {1: cause}, **ON)
    events = _drive(rig)
    (rejected,) = _of(events, AttemptRejected)
    assert isinstance(rejected, AttemptRejected)
    assert (rejected.attempt, rejected.finding.source) == (1, "session_limit")
    assert (rejected.finding.text, rejected.finding.subject) == (TOLD[cause], cause)
    assert [r.attempt for r in rig.dispatcher.requests] == [1, 2]
    told = rig.dispatcher.requests[1].repair_instruction
    assert told is not None and told.count(TOLD[cause]) == 1
    assert "4 attempts remain" in told
    assert rig.slept == [] and not _of(events, InfraRetryScheduled) and not _of(events, Halted)
    # The cause of the session's end is the one it always had.
    ended = _of(events, SessionEnded)[0]
    assert isinstance(ended, SessionEnded)
    assert (ended.outcome, ended.cause) == ("infrastructure", cause)


def test_nothing_the_session_left_reaches_the_change_check_the_gate_or_a_reviewer(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path, {1: "turn_limit"}, **ON)
    events = _drive(rig)
    for kind in (ProposalsChecked, GateRan, ReviewRan):
        assert [getattr(e, "attempt", None) for e in _of(events, kind)] == [2]
    assert [a.attempt for a in rig.gate.seen if a.subtask_id == "s1"] == [2]  # type: ignore[union-attr]
    assert [a.attempt for a in rig.reviewer.seen] == [2]


def test_the_last_attempt_at_its_limit_goes_the_way_of_a_used_up_budget(tmp_path: Path) -> None:
    every: dict[int, InfraCause] = {n: LIMITS[n % 2] for n in range(1, REPAIR_BUDGET + 1)}
    rig = _rig(tmp_path, every, **ON)
    events = _drive(rig)
    assert _rejected(events) == list(range(1, 6))
    assert len(_of(events, Escalated)) == 1 and not _of(events, Halted)
    # The run ends where one whose gate refused every attempt ends.
    (tmp_path / "gated").mkdir()
    gated = _rig(tmp_path / "gated", {}, **ON)
    gated.gate = FakeGate(verdicts=["fail"] * REPAIR_BUDGET)
    assert replay(events).next_step() == replay(_drive(gated)).next_step()
    (item,) = [json.loads(x) for x in (tmp_path / "queue.jsonl").read_text().splitlines()]
    assert item["source"] == "repair_budget_exhausted"
    assert TOLD["wall_clock"] in json.dumps(item)


def test_what_an_earlier_attempt_was_refused_for_still_stands_after_a_limit(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path, {2: "turn_limit", 3: "wall_clock"}, **ON)
    rig.gate = FakeGate(verdicts=["fail"])
    _drive(rig)
    first, second, third, fourth = [r.repair_instruction for r in rig.dispatcher.requests]
    assert first is None and second is not None and third is not None and fourth is not None
    assert "the stall current exceeds the driver's rating" in second
    # Quoted once, whole, however many sessions in a row met their limit.
    assert second in third and third.count(TOLD["turn_limit"]) == 1
    assert second in fourth and fourth.count(TOLD["wall_clock"]) == 1
    assert TOLD["turn_limit"] not in fourth


@pytest.mark.parametrize("cause", LIMITS)
def test_a_run_that_records_nothing_runs_it_again_and_halts_as_before(
    tmp_path: Path, cause: InfraCause
) -> None:
    rig = _rig(tmp_path, {1: cause, 2: cause, 3: cause})
    events = _drive(rig)
    assert [r.attempt for r in rig.dispatcher.requests] == [1, 1, 1]
    assert rig.slept == [1.0, 2.0] and not _of(events, AttemptRejected)
    (halt,) = _of(events, Halted)
    assert isinstance(halt, Halted) and halt.reason == "infrastructure_exhausted"
    first = json.loads((tmp_path / "events.jsonl").read_text().splitlines()[0])
    assert "session_limit_end" not in first


@pytest.mark.parametrize(
    "cause",
    ["api_error", "no_result", "unexpected_exit", "sentinel_lockout", "stalled_on_refusals"],
)
def test_every_other_end_of_the_machine_s_is_run_again_and_spends_nothing(
    tmp_path: Path, cause: InfraCause
) -> None:
    rig = _rig(tmp_path, {1: cause}, **ON)
    events = _drive(rig)
    assert [r.attempt for r in rig.dispatcher.requests] == [1, 1]
    assert len(_of(events, InfraRetryScheduled)) == 1 and not _of(events, AttemptRejected)


@pytest.mark.parametrize("cause", ["credential_refused", "disk_full", "sandbox_unavailable"])
def test_a_cause_that_halts_the_run_at_once_still_does(tmp_path: Path, cause: InfraCause) -> None:
    events = _drive(_rig(tmp_path, {1: cause}, **ON))
    assert len(_of(events, Halted)) == 1 and not _of(events, AttemptRejected)


def test_a_limit_after_a_machine_s_end_of_the_same_attempt_spends_that_attempt(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path, {1: "api_error", 2: "wall_clock"}, **ON)
    events = _drive(rig)
    assert [r.attempt for r in rig.dispatcher.requests] == [1, 1, 2]
    assert _rejected(events) == [1]


@pytest.mark.parametrize("after", [SessionEnded, StageEntered])
def test_a_process_killed_before_the_rejection_writes_it_once_when_it_is_taken_up(
    tmp_path: Path, after: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _rig(tmp_path, {1: "turn_limit"}, **ON)
    loop = rig.open()
    emit = Loop._emit

    def killed(self: Loop, event: Event) -> None:
        emit(self, event)
        decide = isinstance(event, StageEntered) and event.stage == "decide"
        if isinstance(event, after) and (after is SessionEnded or decide):
            raise KilledError

    loop.start(plan("s1"))
    monkeypatch.setattr(Loop, "_emit", killed)
    with pytest.raises(KilledError):
        loop.run()
    monkeypatch.setattr(Loop, "_emit", emit)
    loop.close()
    again = rig.open()
    again.resume()
    again.close()
    events = read_events(tmp_path / "events.jsonl")
    assert _rejected(events) == [1]
    assert [r.attempt for r in rig.dispatcher.requests] == [1, 2]
    assert replay(events).next_step().kind == "done"


def _lines(tmp_path: Path) -> list[dict[str, object]]:
    return [json.loads(x) for x in (tmp_path / "events.jsonl").read_text().splitlines()]


def _again(tmp_path: Path, lines: list[dict[str, object]]) -> None:
    where = tmp_path / "changed.jsonl"
    where.write_text("".join(json.dumps(x) + "\n" for x in lines))
    replay(read_events(where))


def test_replay_holds_the_rejection_to_the_setting_and_to_the_limit_met(tmp_path: Path) -> None:
    _drive(_rig(tmp_path, {1: "turn_limit"}, **ON))
    lines = _lines(tmp_path)
    _again(tmp_path, lines)
    # The same lines in a run that records no such setting are no run's.
    with pytest.raises(CorruptEventLogError):
        _again(
            tmp_path, [{k: v for k, v in lines[0].items() if k != "session_limit_end"}, *lines[1:]]
        )
    # Nor is a rejection that names the other limit.
    at = next(n for n, x in enumerate(lines) if x["kind"] == "attempt_rejected")
    finding = {**lines[at]["finding"], "text": TOLD["wall_clock"]}  # type: ignore[dict-item]
    with pytest.raises(CorruptEventLogError):
        _again(tmp_path, [*lines[:at], {**lines[at], "finding": finding}, *lines[at + 1 :]])


def test_replay_refuses_a_retry_of_a_session_that_spent_its_attempt(tmp_path: Path) -> None:
    _drive(_rig(tmp_path, {1: "turn_limit"}))
    lines = _lines(tmp_path)
    _again(tmp_path, lines)
    with pytest.raises(CorruptEventLogError):
        _again(tmp_path, [{**lines[0], **ON}, *lines[1:]])


def test_the_setting_is_recorded_only_where_it_is_named(tmp_path: Path) -> None:
    before = make_config()
    assert "session_limit_end" not in json.loads(before.canonical_bytes())
    named = make_config(**ON)
    assert named.sha256() != before.sha256()
    write_run_config(tmp_path / "run.json", named)
    assert load_run_config(tmp_path / "run.json") == named
    (tmp_path / "old.json").write_bytes(before.canonical_bytes())
    assert load_run_config(tmp_path / "old.json").session_limit_end is None
    with pytest.raises(ValidationError):
        make_config(session_limit_end="retry")


def test_a_run_whose_first_line_says_other_than_its_configuration_is_not_opened(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path, {}, **ON)
    _drive(rig)
    first = read_events(tmp_path / "events.jsonl")[0]
    assert isinstance(first, RunStarted) and first.session_limit_end == "attempt"
    config = json.loads((tmp_path / "run.json").read_text())
    lines = _lines(tmp_path)
    del lines[0]["session_limit_end"]
    (tmp_path / "events.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    assert config["session_limit_end"] == "attempt"
    with pytest.raises(RunConfigError, match="a session at its limit"):
        rig.open()


def test_a_reviewer_s_session_at_its_limit_is_still_the_machine_s(tmp_path: Path) -> None:
    from physgate.orchestrator.exceptions import ReviewUnavailableError

    cut = ReviewUnavailableError("cut", cause="infrastructure", session_id="rev-1")
    cut.session_cause = "wall_clock"
    rig = _rig(tmp_path, {}, **ON)
    rig.reviewer = FakeReviewer(unavailable={1: cut})
    events = _drive(rig)
    assert not _of(events, AttemptRejected) and [r.attempt for r in rig.dispatcher.requests] == [1]


def test_a_refused_change_after_a_limit_is_told_alone(tmp_path: Path) -> None:
    rig = _rig(tmp_path, {1: "turn_limit"}, **ON)
    rig.changes = FakeChanges(refuse={1: ("write_scope", "x.py lies outside the module")})
    _drive(rig)
    third = rig.dispatcher.requests[2].repair_instruction
    assert third is not None and "x.py lies outside the module" in third
    assert TOLD["turn_limit"] not in third


def test_a_run_halted_beside_a_session_that_met_its_limit_still_spends_it_once_resumed(
    tmp_path: Path,
) -> None:
    removed = NOT_THE_RULE["a restriction removed"]
    files = dict.fromkeys((1, 2, 3), removed)
    rig = _limits_rig(tmp_path, files, ON, infra={1: "turn_limit"}, spent={1})
    loop = rig.open()
    assert loop.run().kind == "halted"
    loop.close()
    assert not _of(read_events(tmp_path / "events.jsonl"), AttemptRejected)
    _resolve(tmp_path)
    again = rig.open()
    again.resume()
    again.close()
    events = read_events(tmp_path / "events.jsonl")
    assert _rejected(events) == [1]
    assert [r.attempt for r in rig.dispatcher.requests][:2] == [1, 2]


def test_a_person_may_not_approve_what_a_limit_left_and_the_item_says_why(tmp_path: Path) -> None:
    every: dict[int, InfraCause] = dict.fromkeys(range(1, REPAIR_BUDGET + 1), "turn_limit")
    layered = Present(mechanism="seatbelt", claude_version="2.1.301")
    rig = _rig(tmp_path, every, **ON, queue_decisions="act", os_layer=layered)
    loop = rig.open()
    loop.start(plan("s1"))
    layer(loop)
    loop.run()
    loop.close()
    (item,) = [json.loads(x) for x in (tmp_path / "queue.jsonl").read_text().splitlines()]
    said = item["consequence"]
    assert (said["on_approve"], said["why_record_only"]) == ("record_only", "session_limit")


def test_a_replan_is_given_the_limits_met_and_the_finding_before_them(tmp_path: Path) -> None:
    rig = _rig(tmp_path, dict.fromkeys(range(2, 6), "turn_limit"), **ON)
    rig.gate = FakeGate(verdicts=["fail"])
    found = last_findings(replay(_drive(rig)), "s1")
    assert found is not None
    assert found.index("the stall current exceeds the driver's rating") < found.index(
        TOLD["turn_limit"]
    )
    assert found.count(TOLD["turn_limit"]) == 4 and "no check rejected it" not in found


@pytest.mark.parametrize("call", [1, REPAIR_BUDGET])
def test_a_line_of_another_writer_in_the_journal_halts_at_the_spent_session_it_came_with(
    tmp_path: Path, call: int
) -> None:
    every: dict[int, InfraCause] = dict.fromkeys(range(1, call + 1), "turn_limit")
    rig = _rig(tmp_path, every, **ON)
    planted = {"id": "motor.left", "stall_current": 9}
    rig.dispatcher.during = {call: lambda: rig.diff.declared.append(planted)}
    rig.dispatcher.appends = {call: ("bytes 12 after Bash",)}
    events = _drive(rig)
    (incident,) = _of(events, Incident)
    assert incident.cause == "foreign_journal_line" and "motor.left" in incident.detail
    assert "bytes 12 after Bash" in incident.detail
    # Before another session ran, and before the attempt was decided.
    assert len(rig.dispatcher.requests) == call and _rejected(events) == list(range(1, call))
    assert len(_of(events, Halted)) == 1 and not _of(events, Escalated)


def test_a_line_planted_before_a_kill_is_found_before_the_spent_attempt_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _rig(tmp_path, {1: "turn_limit"}, **ON)
    planted = {"id": "motor.left", "stall_current": 9}
    rig.dispatcher.during = {1: lambda: rig.diff.declared.append(planted)}
    emit = Loop._emit

    def killed(self: Loop, event: Event) -> None:
        emit(self, event)
        if isinstance(event, SessionEnded):
            raise KilledError

    loop = rig.open()
    loop.start(plan("s1"))
    monkeypatch.setattr(Loop, "_emit", killed)
    with pytest.raises(KilledError):
        loop.run()
    monkeypatch.setattr(Loop, "_emit", emit)
    loop.close()
    again = rig.open()
    assert again.resume().kind == "halted"
    again.close()
    events = read_events(tmp_path / "events.jsonl")
    assert [e.cause for e in _of(events, Incident)] == ["foreign_journal_line"]
    assert not _of(events, AttemptRejected) and len(rig.dispatcher.requests) == 1


class _YesOnAttempt:
    """Sends the attempt ``at`` to a person, and lets every other go on."""

    def __init__(self, at: int) -> None:
        self.asked, self.at = 0, at

    def decide(self, question: object, state: object) -> BackendAnswer:
        self.asked += 1
        return BackendAnswer(answer="yes" if self.asked == self.at else "no", confidence=1.0)


def test_a_person_s_retry_after_a_limit_still_tells_the_finding_nothing_has_answered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    register_stand_in(monkeypatch)
    limits: dict[int, InfraCause] = {2: "turn_limit", 3: "wall_clock", 4: "turn_limit"}
    layered = Present(mechanism="seatbelt", claude_version="2.1.301")
    acts = {"queue_decisions": "act", "os_layer": layered, "escalation_backend": "stand_in"}
    rig = _rig(tmp_path, limits, **ON, **acts)
    rig.gate = FakeGate(verdicts=["fail"])
    rig.escalation = EscalationInterface(_YesOnAttempt(3), STAND_IN)
    loop = _start(rig, "s1")
    loop.run()
    loop.close()
    decide(tmp_path, "reject", "use the smaller motor")
    again, _ = _resume(rig)
    again.close()
    told = [r.repair_instruction or "" for r in rig.dispatcher.requests]
    assert len(told) == 5
    # The person's order first, then the gate's finding, which no attempt has answered yet.
    assert "use the smaller motor" in told[3] and "the stall current exceeds" in told[3]
    assert told[3].index("use the smaller motor") < told[3].index("the stall current exceeds")
    # And after one more limit the order and the finding both still stand.
    assert told[4].count("use the smaller motor") == 1
    assert "the stall current exceeds" in told[4]
    # What the reviewer is shown as the person's order is the order alone.
    (seen,) = rig.reviewer.seen
    assert seen.ordered_by_person is not None
    assert "the stall current exceeds" not in seen.ordered_by_person.instruction


def test_the_rulings_a_person_s_retry_after_a_limit_quotes_are_held_to_the_journal_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    register_stand_in(monkeypatch)
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)
    # Sizing's own session, then the module's: ruled for sizing, then at its limit.
    rig = rig_of(tmp_path / "run")
    rig.dispatcher.infra, rig.dispatcher.spent = {3: "turn_limit"}, {3}
    rig.config_overrides |= {**ON, "escalation_backend": "stand_in"}
    rig.escalation = EscalationInterface(_YesOnAttempt(2), STAND_IN)
    driven(rig)
    sources = [e.finding.source for e in _of(events_of(rig), AttemptRejected)]
    assert sources == ["arbitration", "session_limit"]
    decide(rig.run_dir, "reject", "use the graph's value")
    held: list[int] = []
    holds = Loop._held_holds

    def noted(self: Loop, subtask_id: str, now: Any = None) -> bool:
        if now is not None:
            held.append(now.number)
        return holds(self, subtask_id, now)

    monkeypatch.setattr(Loop, "_held_holds", noted)
    driven(rig, resume)
    assert held and held[0] == 1
    assert "use the graph's value" in (rig.dispatcher.requests[3].repair_instruction or "")
