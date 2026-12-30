"""The raw arm's clock never ends a session a refused credential or a machine fault had ended.

Beside the account's usage limit, three more things can end a raw session's work before its wall
clock comes: its credential was refused, it met an API error it had not come back from, or no
model ever answered it. In a round begun now each is read from the session's own record by the
code the harness reads its sessions with, and has the end it has where it ended a raw session by
itself: a refused credential waits for a person, and a machine fault spends the entry's one more
go, once. A session whose record shows nothing but work, or a model's answer after the error,
stays the arm's own end, and so does one stopped at its cap.

The rule stands beside the usage limit's under a name of its own. A round that records the usage
limit's alone keeps exactly that meaning, and one that records neither goes on without either.

The rows run on the stand-in store and the stand-in raw arm of the baseline's other rows. No
session is started.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import (
    MODEL,
    RESET_EPOCH,
    RoundPlace,
    StandInArm,
    StandInStore,
    copied,
    harness_round_of,
    harness_run_spending,
    limit_lines,
    run_set,
    stand_in_store,
)
from test_the_raw_arm_s_credential_is_handled_as_a_role_session_s import (
    BOUNDS,
    TASK,
    _script,
    _setup,
)
from test_the_record_audit_re_derives_every_record_and_names_each_difference import _audit
from test_the_usage_limit_and_a_refused_credential_stop_the_round_and_spend_nothing import (
    AFTER,
    BEFORE,
    Scorer,
    _kinds,
    _ledger,
    _one,
    _refused,
    _start,
    _waits,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.gather import GatherError, gather
from physgate.evaluation.baseline.record import BASELINE_RECORD, pin_set_sha256
from physgate.evaluation.baseline.runner import (
    LEDGER,
    MACHINE_END_AT_THE_CLOCK,
    USAGE_LIMIT_AT_THE_CLOCK,
    machine_end,
)
from physgate.evaluation.per_role.arms import raw
from physgate.evaluation.per_role.dropped import Dropped
from physgate.orchestrator.usage_limit import end_at_the_clock

CLOCK, CAP = "wall_clock", "budget_exhausted"
Lines = list[dict[str, Any]]


def _retrying(status: int, error: str) -> dict[str, Any]:
    return {"type": "system", "subtype": "api_retry", "error_status": status, "error": error}


def _notice(error: str) -> dict[str, Any]:
    said = {"id": "e1", "role": "assistant", "model": "<synthetic>", "content": []}
    return {"type": "assistant", "message": said, "error": error}


def _failed(status: int) -> dict[str, Any]:
    ended = {"is_error": True, "terminal_reason": "api_error", "api_error_status": status}
    return {"type": "result", **ended}


ANSWER = {"type": "assistant", "message": {"id": "m9", "role": "assistant", "model": MODEL}}
COMPLETED = {"type": "result", "is_error": False, "terminal_reason": "completed"}
TURNS = {"type": "result", "is_error": True, "terminal_reason": "max_turns"}
NO_SANDBOX = {"type": "result", "is_error": True, "errors": ["Sandbox required but unavailable"]}
REFUSED: Lines = [_retrying(401, "authentication_failed")]
OUTAGE: Lines = [_retrying(529, "overloaded")]


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> StandInStore:
    return stand_in_store(tmp_path_factory.mktemp("store"))


@pytest.fixture
def store(tmp_path: Path, made: StandInStore) -> StandInStore:
    return copied(made, tmp_path / "store")


def _under(patched: pytest.MonkeyPatch, rule: str | None) -> None:
    """Begin rounds as they were begun under an earlier rule: the limit's alone, or none."""
    patched.setattr(runner, "AT_THE_CLOCK_IN_A_NEW_ROUND", rule)


# -- a refused credential beside the clock ---------------------------------------------------------


@pytest.mark.parametrize("tier", ["visible", "held_out"])
@pytest.mark.parametrize(
    "lines", [REFUSED, [_failed(401)], [_notice("authentication_failed")]], ids=str
)
def test_a_credential_refused_by_the_clock_waits_for_a_person_and_is_run_again(
    tmp_path: Path, store: StandInStore, tier: str, lines: Lines
) -> None:
    out, runs, scorer = tmp_path / "round", _one(tmp_path, store, tier), Scorer()
    # It wrote an answer first: as where the refusal ended the session by itself, none is scored.
    arm = StandInArm(stopped={1: (CLOCK, lines), 2: (CLOCK, lines)}, answered_first={1})
    waits = _waits(store, runs, out, arm, at=BEFORE, scorer=scorer)
    assert (waits.status, waits.exit_code) == ("waiting_for_a_person", 77)
    assert waits.waiting == {"index": 0, "why": "credential_refused"}
    assert _kinds(out) == ["round", "started", "credential"] and scorer.scored == []
    # However often it comes, each start runs one session and the one more go is never spent.
    _waits(store, runs, out, arm, at=BEFORE, resume=True)
    assert len(arm.calls) == 2
    record = _start(store, runs, out, arm, at=BEFORE, resume=True)
    counts = record.counts[tier]  # type: ignore[index]
    assert (counts.trials, counts.passed, counts.unscored) == (1, 1, 0) and len(arm.calls) == 3
    assert counts.dropped == Dropped(count=2, tokens=800, not_known=0)
    assert _audit(store, runs, out) == []


# -- a machine fault beside the clock --------------------------------------------------------------

#: A machine fault on the record beside the clock, and whether no model answered at all.
FAULTS: dict[str, tuple[Lines, bool]] = {
    "ended on an API error": ([_failed(529)], False),
    "still retrying": (OUTAGE, False),
    "the client's notice of the error": ([_notice("server_error")], False),
    "an answer, then an error": ([*OUTAGE, ANSWER, *OUTAGE], False),
    "a refused credential, then an outage": ([*REFUSED, ANSWER, *OUTAGE], False),
    "no model answered": ([], True),
    "no model answered, still retrying": (OUTAGE, True),
    "no model answered, no sandbox": ([NO_SANDBOX], True),
    "no model answered, though its result says completed": ([COMPLETED], True),
}


@pytest.mark.parametrize("fault", list(FAULTS))
def test_a_machine_fault_beside_the_clock_gives_the_entry_its_one_more_go(
    tmp_path: Path, store: StandInStore, fault: str
) -> None:
    lines, silent = FAULTS[fault]
    out, runs, slept = tmp_path / "round", _one(tmp_path, store), []  # type: ignore[var-annotated]
    arm = StandInArm(stopped={1: (CLOCK, lines)}, unanswered={1} if silent else set())
    record = _start(store, runs, out, arm, at=BEFORE, slept=slept)
    counts = record.counts["visible"]
    assert (counts.trials, counts.passed, counts.unscored) == (1, 1, 0)
    assert len(arm.calls) == 2 and slept == [60.0], "after the run's own first delay"
    assert _kinds(out) == ["round", "started", "machine", "started", "moving", "recorded"]
    assert counts.dropped == Dropped(count=1, tokens=400, not_known=0)
    assert _audit(store, runs, out) == []


@pytest.mark.parametrize("silent", [False, True])
@pytest.mark.parametrize("second", ["clock", "by itself"])
def test_a_second_machine_fault_is_recorded_unscored_and_never_run_again(
    tmp_path: Path, store: StandInStore, second: str, silent: bool
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    lines = [] if silent else OUTAGE
    arm = StandInArm(stopped={1: (CLOCK, lines)}, unanswered={1, 2} if silent else set())
    if second == "clock":
        arm.stopped[2] = (CLOCK, lines)
    else:
        arm.ended[2] = {k: v for k, v in _failed(529).items() if k != "type"}
    record = _start(store, runs, out, arm, at=BEFORE)
    counts = record.counts["visible"]
    assert (counts.trials, counts.passed, counts.unscored) == (1, 0, 1) and len(arm.calls) == 2
    assert _audit(store, runs, out) == []


@pytest.mark.parametrize("step", ["_after_session", "_record_line"])
def test_a_fault_beside_the_clock_a_kill_left_with_its_record_is_read_by_the_same_rule(
    tmp_path: Path, store: StandInStore, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """Killed before the round read the session, or once it was moved and before its line."""

    class Killed(BaseException):
        pass

    def killed(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise Killed

    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, OUTAGE), 2: (CLOCK, OUTAGE)})
    with monkeypatch.context() as patched:
        patched.setattr(runner, step, killed)
        with pytest.raises(Killed):
            _start(store, runs, out, arm, at=BEFORE)
    record = _start(store, runs, out, arm, at=BEFORE, resume=True)
    assert record.counts["visible"].unscored == 1 and len(arm.calls) == 2
    assert _kinds(out).count("machine") == 1
    assert _audit(store, runs, out) == []


def test_a_fault_that_ended_a_session_by_itself_spent_the_go_the_clock_s_would_take(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    by_itself = {k: v for k, v in _failed(529).items() if k != "type"}
    arm = StandInArm(ended={1: by_itself}, stopped={2: (CLOCK, OUTAGE)})
    record = _start(store, runs, out, arm, at=BEFORE)
    assert record.counts["visible"].unscored == 1 and len(arm.calls) == 2


def test_an_answer_written_before_the_fault_is_scored_as_where_the_fault_ended_the_session(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs, scorer = tmp_path / "round", _one(tmp_path, store), Scorer()
    arm = StandInArm(stopped={1: (CLOCK, OUTAGE)}, answered_first={1})
    record = _start(store, runs, out, arm, at=BEFORE, scorer=scorer)
    assert record.counts["visible"].passed == 1
    assert len(arm.calls) == 1 and len(scorer.scored) == 1
    assert _audit(store, runs, out) == []


# -- what stays the arm's own end ------------------------------------------------------------------

OWN: dict[str, Lines] = {
    "nothing but work": [],
    "a refused credential, then an answer": [*REFUSED, ANSWER],
    "an API error, then an answer": [*OUTAGE, ANSWER],
    "a notice, then an answer": [_notice("server_error"), ANSWER],
    "a finished session": [COMPLETED],
    "its turns": [*OUTAGE, TURNS],
    "no sandbox, though a model answered": [NO_SANDBOX],
}


@pytest.mark.parametrize("beside", list(OWN))
def test_a_session_at_work_when_the_clock_came_is_a_scored_fail(
    tmp_path: Path, store: StandInStore, beside: str
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, OWN[beside])})
    counts = _start(store, runs, out, arm, at=BEFORE).counts["visible"]
    assert (counts.failed, counts.unscored) == (1, 0) and len(arm.calls) == 1
    assert counts.dropped == Dropped(count=0, tokens=0, not_known=0)


@pytest.mark.parametrize("lines", [REFUSED, OUTAGE], ids=["credential", "outage"])
def test_a_session_stopped_at_its_cap_keeps_that_end(
    tmp_path: Path, store: StandInStore, lines: Lines
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CAP, lines)})
    record = _start(store, runs, out, arm, at=BEFORE)
    assert record.counts["visible"].failed == 1 and len(arm.calls) == 1


@pytest.mark.parametrize("lines", [[], REFUSED, OUTAGE], ids=["work", "credential", "outage"])
def test_a_wrong_model_that_did_answer_is_refused_whatever_the_clock_fell_beside(
    tmp_path: Path, store: StandInStore, lines: Lines
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, lines)}, answered={1: "claude-other-1"})
    refused = _refused(store, runs, out, arm, at=BEFORE)
    assert refused.context["refused_because"] == "pair_differs" and len(arm.calls) == 1


def test_a_silent_session_that_used_up_its_turns_keeps_the_clock_and_stops_the_round(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, [TURNS])}, unanswered={1})
    refused = _refused(store, runs, out, arm, at=BEFORE)
    assert refused.context["refused_because"] == "pair_differs" and len(arm.calls) == 1


@pytest.mark.parametrize(("status", "end"), [(0, None), (1, "machine"), (-15, "machine")])
def test_a_silent_session_s_completed_result_counts_only_with_exit_status_0(
    tmp_path: Path, status: int, end: str | None
) -> None:
    arm, work = StandInArm(stopped={1: (CLOCK, [COMPLETED])}, unanswered={1}), tmp_path / "work"
    record = arm(TASK, _setup(tmp_path, _script(tmp_path / "claude", "exit 0\n")), work, cap=10**9)
    stream = work / "session" / "stdout.jsonl"
    read = machine_end({**record, "exit_code": status}, stream, TASK, at_the_clock="run_again")
    assert read == (end, None)


@pytest.mark.parametrize("beside", [*FAULTS, *OWN])
def test_the_harness_reads_a_machine_fault_on_the_same_record_wherever_the_raw_arm_does(
    tmp_path: Path, store: StandInStore, beside: str
) -> None:
    lines, silent = FAULTS.get(beside) or (OWN[beside], False)
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, lines)}, unanswered={1} if silent else set())
    _start(store, runs, out, arm, at=BEFORE)
    stream = (out / "work" / "0000-1" / "place" / "session" / "stdout.jsonl").read_bytes()
    result = next((x for x in lines if x["type"] == "result"), None)
    end, _ = end_at_the_clock(stream, result, exit_code=1)
    if beside != "no sandbox, though a model answered":  # the one case the raw arm leaves out
        assert (end.cause != CLOCK) is (len(arm.calls) == 2)


@pytest.mark.parametrize(
    ("said", "end"), [([], "machine"), (REFUSED, "credential_refused"), (OUTAGE, "machine")]
)
def test_the_real_arm_s_own_record_of_a_session_its_clock_stopped_is_read_by_the_rule(
    tmp_path: Path, said: Lines, end: str
) -> None:
    """The raw arm itself, with a stand-in client that says so much and then stands still."""
    kept = tmp_path / "said.jsonl"
    kept.write_text("".join(json.dumps(line) + "\n" for line in said))
    client = _script(tmp_path / "claude", f"cat '{kept}'\nexec sleep 60\n")
    bounds = BOUNDS.model_copy(update={"session_wall_clock_s": 1.0})
    record = raw.run_raw(
        TASK, replace(_setup(tmp_path, client), bounds=bounds), tmp_path / "work", cap=10**9
    )
    stream = tmp_path / "work" / "session" / "stdout.jsonl"
    assert record["end"] == CLOCK
    assert machine_end(record, stream, TASK) == (None, None)
    assert machine_end(record, stream, TASK, at_the_clock="wait") == (None, None)
    assert machine_end(record, stream, TASK, at_the_clock="run_again") == (end, None)


# -- the rule is the round's, recorded as it begins ------------------------------------------------


def test_a_new_round_records_both_names_on_its_first_line_and_in_its_pin_set(
    tmp_path: Path, store: StandInStore
) -> None:
    out = tmp_path / "round"
    record = _start(store, _one(tmp_path, store), out, StandInArm(), at=BEFORE)
    for said in (_ledger(out)[0], record.pins):
        assert said[USAGE_LIMIT_AT_THE_CLOCK] == "wait"
        assert said[MACHINE_END_AT_THE_CLOCK] == "run_again"
    without = {k: v for k, v in record.pins.items() if k != MACHINE_END_AT_THE_CLOCK}
    assert record.pin_set_sha256 == pin_set_sha256(record.pins) != pin_set_sha256(without)


@pytest.mark.parametrize("rule", ["wait", None])
@pytest.mark.parametrize("lines", [REFUSED, OUTAGE], ids=["credential", "outage"])
def test_a_round_begun_under_an_earlier_rule_goes_on_with_it_and_audits_clean(
    tmp_path: Path,
    store: StandInStore,
    monkeypatch: pytest.MonkeyPatch,
    rule: str | None,
    lines: Lines,
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(limited={1: RESET_EPOCH}, stopped={2: (CLOCK, lines)})
    with monkeypatch.context() as patched:
        _under(patched, rule)
        _waits(store, runs, out, arm, at=BEFORE)
    assert MACHINE_END_AT_THE_CLOCK not in _ledger(out)[0]
    record = _start(store, runs, out, arm, at=AFTER, resume=True)
    assert record.counts["visible"].failed == 1 and len(arm.calls) == 2
    assert MACHINE_END_AT_THE_CLOCK not in record.pins
    assert record.pins.get(USAGE_LIMIT_AT_THE_CLOCK) == rule
    assert _audit(store, runs, out) == []


@pytest.mark.parametrize(
    ("change", "because"),
    [
        ({MACHINE_END_AT_THE_CLOCK: None}, "inputs_changed"),
        ({MACHINE_END_AT_THE_CLOCK: "twice"}, "ledger_unread"),
        ({USAGE_LIMIT_AT_THE_CLOCK: None}, "ledger_unread"),
        ({USAGE_LIMIT_AT_THE_CLOCK: "run_again"}, "ledger_unread"),
    ],
    ids=str,
)
def test_a_first_line_that_says_another_rule_than_the_round_began_with_is_refused(
    tmp_path: Path, store: StandInStore, change: dict[str, str | None], because: str
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, REFUSED)})
    _waits(store, runs, out, arm, at=BEFORE)
    first, *rest = [json.loads(line) for line in (out / LEDGER).read_text().splitlines()]
    first = {k: v for k, v in {**first, **change}.items() if v is not None or k not in change}
    (out / LEDGER).write_text("".join(json.dumps(line) + "\n" for line in (first, *rest)))
    refused = _refused(store, runs, out, arm, at=AFTER, resume=True)
    assert refused.context["refused_because"] == because and len(arm.calls) == 1


def test_the_audit_names_a_record_whose_rule_is_not_its_ledger_s(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    _start(store, runs, out, StandInArm(), at=BEFORE)
    written = json.loads((out / BASELINE_RECORD).read_text())
    del written["pins"][MACHINE_END_AT_THE_CLOCK]
    (out / BASELINE_RECORD).write_text(json.dumps(written))
    found = _audit(store, runs, out)
    assert {(d.kind, d.field) for d in found} == {("ledger", MACHINE_END_AT_THE_CLOCK)}


@pytest.mark.parametrize("earlier", ["wait", None])
def test_raw_rounds_that_differ_in_the_rule_are_not_gathered_into_one_cell(
    tmp_path: Path, store: StandInStore, monkeypatch: pytest.MonkeyPatch, earlier: str | None
) -> None:
    tasks = store.tasks["visible"][:2]
    harness = [
        harness_run_spending(tmp_path / "runs", task, store, 1500 + i)
        for i, task in enumerate(tasks)
    ]
    harness_round_of(store, [RoundPlace(r, 0, t) for r, t in zip(harness, tasks, strict=True)])
    for i, run in enumerate(harness):
        with monkeypatch.context() as patched:
            if i == 0:
                _under(patched, earlier)
            _start(store, run_set((run, 0)), tmp_path / f"raw{i}", StandInArm(), at=BEFORE)
    with pytest.raises(GatherError) as refused:
        gather(store.store, "control", store.version, run_set(*((run, 0) for run in harness)))
    assert refused.value.context["refused_because"] == "raw_rounds_differ"
    named = refused.value.context["field"].split(",")
    assert MACHINE_END_AT_THE_CLOCK in named
    assert (USAGE_LIMIT_AT_THE_CLOCK in named) is (earlier is None)


def test_the_usage_limit_beside_the_clock_still_waits_for_its_reset(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, [*OUTAGE, *limit_lines(RESET_EPOCH)])})
    assert _waits(store, runs, out, arm, at=BEFORE).status == "waiting_for_limit"
