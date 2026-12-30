"""The raw arm's clock is not the end of a session the account's usage limit had blocked.

A session the raw arm's wall clock stopped is the arm's own end, a scored fail. But a client that
met the account's usage limit can stand still until the clock comes, and then the limit, and not
the arm, ended its work. In a round begun now the round asks the session's record the question the
harness asks of its own sessions, with the same code: where the limit had blocked the session the
round waits for the reset and runs the entry again, as for a limit that ended a session by itself.
A session stopped at its cap keeps its own end.

Under this rule alone nothing else beside the clock changes its end. A round begun now records a
second rule beside it, for a refused credential and a machine fault, with rows of its own; the
rows here that hold the first to its own meaning begin their rounds as they were begun before it.

The rule is recorded as the round begins. A round that records none goes on without it, and raw
rounds that differ in it are not gathered into one cell.

The rows run on the stand-in store and the stand-in raw arm of the baseline's other rows. No
session is started.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import (
    MODEL,
    RESET_EPOCH,
    RESET_STAMP,
    RoundPlace,
    StandInArm,
    StandInStore,
    copied,
    harness_round_of,
    harness_run,
    harness_run_spending,
    limit_lines,
    limit_result,
    run_set,
    setup_for,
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
    _snapshot,
    _start,
    _waits,
)

from physgate.evaluation.baseline import runner
from physgate.evaluation.baseline.gather import GatherError, gather
from physgate.evaluation.baseline.record import BASELINE_RECORD, BaselineRecord, pin_set_sha256
from physgate.evaluation.baseline.runner import (
    LEDGER,
    TRIALS,
    USAGE_LIMIT_AT_THE_CLOCK,
    machine_end,
)
from physgate.evaluation.per_role.arms import raw
from physgate.evaluation.per_role.dropped import Dropped
from physgate.orchestrator.run_config import load_run_config
from physgate.orchestrator.usage_limit import end_at_the_clock

CLOCK, CAP = "wall_clock", "budget_exhausted"
ANSWER = {"type": "assistant", "message": {"id": "m9", "role": "assistant", "model": MODEL}}
LIMIT = limit_lines(RESET_EPOCH)
SPENDING = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}
COMPLETED = {"type": "result", "is_error": False, "terminal_reason": "completed"}


def _retrying(status: int, error: str) -> dict[str, Any]:
    return {"type": "system", "subtype": "api_retry", "error_status": status, "error": error}


def _failed(status: int) -> dict[str, Any]:
    ended = {"is_error": True, "terminal_reason": "api_error", "api_error_status": status}
    return {"type": "result", **ended}


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> StandInStore:
    return stand_in_store(tmp_path_factory.mktemp("store"))


@pytest.fixture
def store(tmp_path: Path, made: StandInStore) -> StandInStore:
    return copied(made, tmp_path / "store")


def _before_the_rule(patched: pytest.MonkeyPatch) -> None:
    """Begin rounds as they were begun before the rule existed: none is recorded."""
    patched.setattr(runner, "AT_THE_CLOCK_IN_A_NEW_ROUND", None)


@pytest.fixture
def the_limit_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Begin rounds under the usage limit's rule alone, as before the second one existed."""
    monkeypatch.setattr(runner, "AT_THE_CLOCK_IN_A_NEW_ROUND", "wait")


# -- the limit beside the clock --------------------------------------------------------------------


@pytest.mark.parametrize("tier", ["visible", "held_out"])
def test_a_session_the_limit_had_blocked_when_the_clock_came_waits_and_is_run_again(
    tmp_path: Path, store: StandInStore, tier: str
) -> None:
    out, runs, scorer = tmp_path / "round", _one(tmp_path, store, tier), Scorer()
    # It wrote an answer first: a blocked session's is never scored, as where the limit ended it.
    arm = StandInArm(stopped={1: (CLOCK, LIMIT)}, answered_first={1})
    waits = _waits(store, runs, out, arm, at=BEFORE, scorer=scorer)
    assert (waits.status, waits.exit_code) == ("waiting_for_limit", 75)
    assert waits.waiting["resume_after"] == RESET_STAMP
    assert _kinds(out) == ["round", "started", "limit"] and scorer.scored == []

    # The bound a usage limit has: no session before the reset, and one for each start after it.
    stood = _snapshot(out, store.store)
    assert _waits(store, runs, out, arm, at=BEFORE, resume=True).printed() == waits.printed()
    assert len(arm.calls) == 1 and _snapshot(out, store.store) == stood

    record = _start(store, runs, out, arm, at=AFTER, resume=True)
    counts = record.counts[tier]  # type: ignore[index]
    assert (counts.trials, counts.passed, counts.failed, counts.spent) == (1, 1, 0, 400)
    assert counts.dropped == Dropped(count=1, tokens=400, not_known=0)
    assert len(arm.calls) == 2
    assert _audit(store, runs, out) == []


def test_a_limit_that_blocks_every_session_is_waited_for_each_time_one_session_a_start(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    later = limit_lines(RESET_EPOCH + 3600)
    arm = StandInArm(stopped={1: (CLOCK, LIMIT), 2: (CLOCK, later), 3: (CLOCK, [])})
    _waits(store, runs, out, arm, at=BEFORE)
    second = _waits(store, runs, out, arm, at=AFTER, resume=True)
    assert second.waiting["resume_after"] == "2026-11-13T13:20:00.000000Z" and len(arm.calls) == 2
    end = datetime(2026, 11, 13, 13, 21, tzinfo=UTC)
    record = _start(store, runs, out, arm, at=end, resume=True)
    assert len(arm.calls) == 3 and record.counts["visible"].failed == 1
    assert record.counts["visible"].dropped == Dropped(count=2, tokens=800, not_known=0)


#: What stands on the record beside the clock, and whether the usage limit had blocked it.
BESIDE_THE_CLOCK: dict[str, tuple[list[dict[str, Any]], bool]] = {
    "nothing": ([], False),
    "the limit": (LIMIT, True),
    "the limit, in the result": ([*LIMIT, {"type": "result", **limit_result(RESET_EPOCH)}], True),
    "the limit, then an answer": ([*LIMIT, ANSWER], False),
    "the limit, then an answer and the limit": ([*LIMIT, ANSWER, *LIMIT], True),
    "a refusal the account moved on from": ([LIMIT[0], SPENDING], False),
    "a refused credential": ([_failed(401)], False),
    "a credential refused on a retry": ([_retrying(401, "authentication_failed")], False),
    "an API error": ([_failed(529)], False),
    "an API error on a retry": ([_retrying(529, "overloaded")], False),
    "a finished session": ([COMPLETED], False),
    "its turns": ([{"type": "result", "is_error": True, "terminal_reason": "max_turns"}], False),
}


@pytest.mark.usefixtures("the_limit_alone")
@pytest.mark.parametrize("beside", list(BESIDE_THE_CLOCK))
def test_the_clock_stays_the_end_beside_anything_but_the_limit_that_blocked_the_session(
    tmp_path: Path, store: StandInStore, beside: str
) -> None:
    lines, blocked = BESIDE_THE_CLOCK[beside]
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, lines)})
    if blocked:
        _waits(store, runs, out, arm, at=BEFORE)
    else:
        record = _start(store, runs, out, arm, at=BEFORE)
        counts = record.counts["visible"]
        assert (counts.failed, counts.unscored) == (1, 0)
        assert counts.dropped == Dropped(count=0, tokens=0, not_known=0)
    assert len(arm.calls) == 1
    # The harness reads the same record as the limit in the same cases.
    stream = next(out.glob("work/*/*/session/stdout.jsonl")).read_bytes()
    result = next((x for x in lines if x["type"] == "result"), None)
    end, _ = end_at_the_clock(stream, result, exit_code=1)
    assert (end.cause == "usage_limit") is blocked


@pytest.mark.usefixtures("the_limit_alone")
def test_a_session_no_model_answered_waits_only_where_the_limit_refused_it(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    _waits(store, runs, out, StandInArm(stopped={1: (CLOCK, LIMIT)}, unanswered={1}), at=BEFORE)
    # With nothing on its record that says why, it is no limit: the round stops on the pair, whose
    # pinned model did not answer, as it did before.
    out, runs = tmp_path / "silent", _one(tmp_path / "silent-run", store)
    silent = StandInArm(stopped={1: (CLOCK, [])}, unanswered={1})
    refused = _refused(store, runs, out, silent, at=BEFORE)
    assert refused.context["refused_because"] == "pair_differs"


def test_a_session_stopped_at_its_cap_keeps_that_end_whatever_its_record_shows(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CAP, LIMIT)})
    record = _start(store, runs, out, arm, at=BEFORE)
    assert record.counts["visible"].failed == 1 and len(arm.calls) == 1


def test_a_blocked_session_a_kill_left_with_its_record_is_read_by_the_same_rule(
    tmp_path: Path, store: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Killed(BaseException):
        pass

    def killed(*_a: Any, **_k: Any) -> None:  # noqa: ANN401
        raise Killed

    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, LIMIT)})
    with monkeypatch.context() as patched:
        patched.setattr(runner, "_after_session", killed)
        with pytest.raises(Killed):
            _start(store, runs, out, arm, at=BEFORE)
    waits = _waits(store, runs, out, arm, at=BEFORE, resume=True)
    assert waits.waiting["resume_after"] == RESET_STAMP and len(arm.calls) == 1


def test_the_real_arm_s_own_record_of_a_session_its_clock_stopped_is_read_by_the_rule(
    tmp_path: Path,
) -> None:
    """The raw arm itself, with a stand-in client that is refused and then stands still."""
    said = tmp_path / "said.jsonl"
    said.write_text("".join(json.dumps(line) + "\n" for line in LIMIT))
    client = _script(tmp_path / "claude", f"cat '{said}'\nexec sleep 60\n")
    bounds = BOUNDS.model_copy(update={"session_wall_clock_s": 1.0})
    record = raw.run_raw(
        TASK, replace(_setup(tmp_path, client), bounds=bounds), tmp_path / "work", cap=10**9
    )
    stream = tmp_path / "work" / "session" / "stdout.jsonl"
    assert record["end"] == CLOCK and record["tokens"] == 0
    assert machine_end(record, stream, TASK) == (None, None)
    end, limit = machine_end(record, stream, TASK, at_the_clock="wait")
    assert end == "usage_limit" and limit is not None and limit.resets_at == RESET_STAMP


@pytest.mark.parametrize(("version", "end"), [("2.1.301", "usage_limit"), ("2.1.322", None)])
def test_an_end_the_session_s_client_names_itself_is_read_as_that_client_s(
    tmp_path: Path, store: StandInStore, version: str, end: str | None
) -> None:
    """As the harness reads it: by the version the session ran on."""
    task = store.tasks["visible"][0]
    config = load_run_config(harness_run(tmp_path / "runs", task, store) / "run.json")
    named = {"type": "result", "is_error": True, "terminal_reason": "prompt_too_long"}
    arm = StandInArm(stopped={1: (CLOCK, [*LIMIT, named])})
    record = arm(task, setup_for(config, "control"), tmp_path / "work", cap=1000)
    record["pins"]["claude_version"] = version
    stream = tmp_path / "work" / "session" / "stdout.jsonl"
    assert machine_end(record, stream, task, at_the_clock="wait")[0] == end


# -- the rule is the round's, recorded as it begins ------------------------------------------------


def test_a_new_round_records_the_rule_on_its_first_line_and_in_its_pin_set(
    tmp_path: Path, store: StandInStore
) -> None:
    out = tmp_path / "round"
    record = _start(store, _one(tmp_path, store), out, StandInArm(), at=BEFORE)
    assert _ledger(out)[0][USAGE_LIMIT_AT_THE_CLOCK] == "wait"
    assert record.pins[USAGE_LIMIT_AT_THE_CLOCK] == "wait"
    assert record.pin_set_sha256 == pin_set_sha256(record.pins)
    without = {k: v for k, v in record.pins.items() if k != USAGE_LIMIT_AT_THE_CLOCK}
    assert record.pin_set_sha256 != pin_set_sha256(without)


def test_a_round_begun_before_the_rule_goes_on_without_it_and_audits_clean(
    tmp_path: Path, store: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(limited={1: RESET_EPOCH}, stopped={2: (CLOCK, LIMIT)})
    with monkeypatch.context() as patched:
        _before_the_rule(patched)
        _waits(store, runs, out, arm, at=BEFORE)
    assert USAGE_LIMIT_AT_THE_CLOCK not in _ledger(out)[0]
    record = _start(store, runs, out, arm, at=AFTER, resume=True)
    assert record.counts["visible"].failed == 1 and len(arm.calls) == 2
    assert _kinds(out) == ["round", "started", "limit", "started", "moving", "recorded"]
    assert USAGE_LIMIT_AT_THE_CLOCK not in record.pins
    assert _audit(store, runs, out) == []


@pytest.mark.usefixtures("the_limit_alone")
@pytest.mark.parametrize(
    ("named", "because"), [(None, "inputs_changed"), ("never", "ledger_unread")]
)
def test_a_round_whose_first_line_says_another_rule_than_it_began_with_is_refused(
    tmp_path: Path, store: StandInStore, named: str | None, because: str
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(stopped={1: (CLOCK, LIMIT)})
    _waits(store, runs, out, arm, at=BEFORE)
    first, *rest = [json.loads(line) for line in (out / LEDGER).read_text().splitlines()]
    del first[USAGE_LIMIT_AT_THE_CLOCK]
    if named is not None:
        first[USAGE_LIMIT_AT_THE_CLOCK] = named
    (out / LEDGER).write_text("".join(json.dumps(line) + "\n" for line in (first, *rest)))
    refused = _refused(store, runs, out, arm, at=AFTER, resume=True)
    assert refused.context["refused_because"] == because and len(arm.calls) == 1


def test_the_audit_names_a_record_whose_rule_is_not_its_ledger_s(
    tmp_path: Path, store: StandInStore
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    _start(store, runs, out, StandInArm(), at=BEFORE)
    written = json.loads((out / BASELINE_RECORD).read_text())
    del written["pins"][USAGE_LIMIT_AT_THE_CLOCK]
    (out / BASELINE_RECORD).write_text(json.dumps(written))
    found = _audit(store, runs, out)
    assert {(d.kind, d.field) for d in found} == {("ledger", USAGE_LIMIT_AT_THE_CLOCK)}


def test_the_audit_reads_a_clock_s_end_by_the_rule_the_round_recorded(
    tmp_path: Path, store: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    with monkeypatch.context() as patched:
        _before_the_rule(patched)
        _start(store, runs, out, StandInArm(stopped={1: (CLOCK, LIMIT)}), at=BEFORE)
    assert len((out / TRIALS).read_text().splitlines()) == 1
    assert _audit(store, runs, out) == []


# -- rounds that differ in it are no one cell ------------------------------------------------------


@pytest.mark.parametrize("older", [(), (0,), (0, 1)])
def test_raw_rounds_that_differ_in_the_rule_are_not_gathered_into_one_cell(
    tmp_path: Path, store: StandInStore, monkeypatch: pytest.MonkeyPatch, older: tuple[int, ...]
) -> None:
    tasks = store.tasks["visible"][:2]
    harness = [
        harness_run_spending(tmp_path / "runs", task, store, 1500 + i)
        for i, task in enumerate(tasks)
    ]
    harness_round_of(store, [RoundPlace(r, 0, t) for r, t in zip(harness, tasks, strict=True)])
    for i, run in enumerate(harness):
        with monkeypatch.context() as patched:
            if i in older:
                _before_the_rule(patched)
            made_of = _start(
                store, run_set((run, 0)), tmp_path / f"raw{i}", StandInArm(), at=BEFORE
            )
        assert isinstance(made_of, BaselineRecord)
    cell = run_set(*((run, 0) for run in harness))
    refused = None
    try:
        gather(store.store, "control", store.version, cell)
    except GatherError as exc:
        refused = exc.context["refused_because"]
    assert refused == ("raw_rounds_differ" if len(older) == 1 else None)
