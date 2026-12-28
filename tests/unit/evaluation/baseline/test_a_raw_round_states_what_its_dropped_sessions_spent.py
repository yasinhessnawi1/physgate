"""A raw round's records state what the sessions it dropped and ran again spent.

A raw session the usage limit, a refused credential or the machine ended is run again as if it had
not run: the trial's cost and the tier's ``spent`` are the recorded session's alone. The tokens of
the ones before it are on the round's ledger. They now stand beside: on the trial's record and in
the round's counts per tier, a killed session's as not known.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import RESET_EPOCH, StandInArm, StandInStore, copied, stand_in_store
from test_a_killed_baseline_round_goes_on_from_its_own_files_and_spends_nothing import (
    Killed,
    KilledInTheSession,
)
from test_a_killed_baseline_round_goes_on_from_its_own_files_and_spends_nothing import (
    _outcome as _killed_outcome,
)
from test_the_usage_limit_and_a_refused_credential_stop_the_round_and_spend_nothing import (
    AFTER,
    API_ERROR,
    BEFORE,
    _one,
    _start,
    _waits,
)

from physgate.evaluation.baseline.record import BASELINE_RECORD, BaselineRecord
from physgate.evaluation.baseline.runner import NO_SESSION, READ, TRIALS, dropped_sessions
from physgate.evaluation.per_role.dropped import Dropped

NOTHING = Dropped(count=0, tokens=0, not_known=0)


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> StandInStore:
    return stand_in_store(tmp_path_factory.mktemp("store"))


@pytest.fixture
def store(tmp_path: Path, made: StandInStore) -> StandInStore:
    return copied(made, tmp_path / "store")


def _line(out: Path) -> dict[str, Any]:
    (line,) = (out / TRIALS).read_text().splitlines()
    return dict(json.loads(line))


def test_the_limit_s_and_the_machine_s_sessions_are_stated_and_the_trial_s_own_cost_is_its_own(
    tmp_path: Path, store: StandInStore
) -> None:
    clean = tmp_path / "clean"
    plain = _start(store, _one(tmp_path, store), clean, StandInArm(), at=AFTER)
    out, runs = tmp_path / "round", _one(tmp_path / "again", store)
    arm = StandInArm(limited={1: RESET_EPOCH}, ended={2: API_ERROR})
    _waits(store, runs, out, arm, at=BEFORE)
    record = _start(store, runs, out, arm, at=AFTER, resume=True)
    counts = record.counts["visible"]
    assert counts.dropped == Dropped(count=2, tokens=800, not_known=0)
    assert _line(out)["dropped"] == {"count": 2, "tokens": 800, "not_known": 0}
    # Beside the cost, and in no part of it: what one clean session gives.
    assert counts.spent == plain.counts["visible"].spent == 400
    assert _line(out)["cost"] == _line(clean)["cost"]
    assert plain.counts["visible"].dropped == NOTHING


def test_a_refused_credential_s_session_is_stated(tmp_path: Path, store: StandInStore) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    arm = StandInArm(refused={1})
    _waits(store, runs, out, arm, at=BEFORE)
    record = _start(store, runs, out, arm, at=AFTER, resume=True)
    dropped = record.counts["visible"].dropped
    assert dropped is not None and (dropped.count, dropped.not_known) == (1, 0)


def test_a_killed_session_s_tokens_are_not_known(tmp_path: Path, store: StandInStore) -> None:
    out, runs = tmp_path / "round", _one(tmp_path, store)
    with pytest.raises(Killed):
        _killed_outcome(store, runs, out, KilledInTheSession())
    record = _killed_outcome(store, runs, out, StandInArm(), resume=True)
    assert isinstance(record, BaselineRecord)
    assert record.counts["visible"].dropped == Dropped(count=1, tokens=0, not_known=1)


def test_a_place_no_session_ran_in_dropped_nothing() -> None:
    lines: list[dict[str, Any]] = [
        {"kind": "started"},
        {"kind": "killed", READ: NO_SESSION},
        {"kind": "killed"},
        {"kind": "limit", "tokens": 3},
        {"kind": "stopped", "tokens": 9},
        {"kind": "recorded"},
    ]
    assert dropped_sessions(lines) == Dropped(count=2, tokens=3, not_known=1)


def test_a_round_s_record_written_before_reads_as_not_stated_and_keeps_its_bytes(
    tmp_path: Path, store: StandInStore
) -> None:
    out = tmp_path / "round"
    _start(store, _one(tmp_path, store), out, StandInArm(), at=AFTER)
    before = json.loads((out / BASELINE_RECORD).read_text())
    for counts in before["counts"].values():
        del counts["dropped"]
    again = BaselineRecord.model_validate_json(json.dumps(before))
    assert again.counts["visible"].dropped is None
    assert json.loads(again.model_dump_json()) == before
