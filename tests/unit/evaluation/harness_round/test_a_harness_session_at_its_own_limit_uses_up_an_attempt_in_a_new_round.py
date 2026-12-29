"""A round begun now counts a role session at its own limit as a used attempt, in every trial.

A raw session at its limit is the raw arm's own end: a scored fail, with no second go. A harness
session at its limit was run again and again, and the trial ended unscored. So a new round sets
``session_limit_end: attempt`` for every trial, whatever its parameters say, and records it in the
inputs its ledger and its record hold. A module that uses up its attempts so ends its trial as a
scored fail. A round begun before the setting existed records none and goes on without it, and a
run that counts otherwise than its round is refused.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from round_rig import SCORED, Killed, Rig, StandInDriver, make_rig

from physgate.evaluation.harness_round import (
    HARNESS_ROUNDS,
    LEDGER,
    ROUND_RECORD,
    RoundError,
    run_round,
)
from physgate.evaluation.tiers.store import withheld_root
from physgate.evaluation.tiers.task import canonical_json
from physgate.orchestrator.budget import REPAIR_BUDGET
from physgate.orchestrator.events import AttemptRejected, Halted, read_events
from physgate.orchestrator.run_config import load_run_config


def _score(_task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
    return dict(SCORED)


def _round(rig: Rig, driver: StandInDriver, *, trials: int = 1, resume: bool = False) -> Any:  # noqa: ANN401
    return run_round(
        rig.inputs(trials=trials),
        driver=driver,
        scorer=_score,
        resume=resume,
        sleep=lambda _: None,
    )


def _name(rig: Rig) -> str:
    return str(json.loads((rig.root / "out" / ROUND_RECORD).read_bytes())["round"])


def _place(rig: Rig) -> Path:
    return withheld_root(rig.made.store, "control") / HARNESS_ROUNDS / _name(rig)


def _inputs(rig: Rig) -> dict[str, Any]:
    first = (_place(rig) / LEDGER).read_bytes().splitlines()[0]
    return dict(json.loads(first)["inputs"])


def _outcomes(rig: Rig) -> list[str]:
    lines = (rig.root / "out" / "visible.trials.jsonl").read_text().splitlines()
    return [str(json.loads(line)["outcome"]) for line in lines]


def test_a_trial_whose_attempts_all_met_their_limit_is_a_scored_fail(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    every = set(range(1, REPAIR_BUDGET + 1))
    driver = rig.driver(at_limit=every)
    status, summary = _round(rig, driver)
    assert status == "done"
    assert (_outcomes(rig), summary["tiers"]["visible"]["unscored"]) == (["fail"], 0)
    assert [d.resume for d in driver.drives] == [False]  # driven once: no more go, no resume
    events = read_events(rig.run_root / _name(rig) / "0000-1" / "events.jsonl")
    assert [e.attempt for e in events if isinstance(e, AttemptRejected)] == sorted(every)
    assert not [e for e in events if isinstance(e, Halted)]


def test_a_trial_goes_on_from_a_session_at_its_limit_and_may_still_pass(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    _round(rig, rig.driver(at_limit={1, 2}))
    assert _outcomes(rig) == ["pass"]


def test_a_new_round_sets_it_for_every_trial_and_records_it(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    driver = rig.driver()
    _round(rig, driver, trials=2)
    assert json.loads(rig.inputs().params.read_bytes()).get("session_limit_end") is None
    assert [c.session_limit_end for c in driver.decomposed] == ["attempt", "attempt"]
    assert _inputs(rig)["session_limit_end"] == "attempt"
    record = json.loads((_place(rig) / ROUND_RECORD).read_bytes())
    assert record["inputs"]["session_limit_end"] == "attempt"
    runs = [load_run_config(c.run_dir / "run.json") for c in driver.decomposed]
    assert [c.session_limit_end for c in runs] == ["attempt", "attempt"]


def _begun_before_the_setting(rig: Rig) -> None:
    """Cut the round's ledger back to a first line as a round wrote it before the setting."""
    ledger = _place(rig) / LEDGER
    first, *rest = [json.loads(x) for x in ledger.read_bytes().splitlines()]
    del first["inputs"]["session_limit_end"]
    first["inputs_sha256"] = hashlib.sha256(canonical_json(first["inputs"])).hexdigest()
    ledger.write_bytes(b"".join(canonical_json(x) for x in (first, *rest)))


def test_a_round_begun_before_it_goes_on_without_it(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    with pytest.raises(Killed):
        _round(rig, rig.driver(killed_in_decompose={1}), trials=2)
    _begun_before_the_setting(rig)
    # Its first trial's session meets its limit each time it is run, as the machine's end.
    driver = rig.driver(at_limit=set(range(1, 9)))
    _round(rig, driver, resume=True, trials=2)
    assert {c.session_limit_end for c in driver.decomposed} == {None}
    assert "session_limit_end" not in _inputs(rig)
    assert "unscored" in _outcomes(rig)


def test_a_round_killed_after_it_began_keeps_it(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    with pytest.raises(Killed):
        _round(rig, rig.driver(killed_in_decompose={2}), trials=2)
    driver = rig.driver()
    assert _round(rig, driver, resume=True, trials=2)[0] == "done"
    assert {c.session_limit_end for c in driver.decomposed} == {"attempt"}


def test_a_run_that_counts_otherwise_than_its_round_is_refused(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    with pytest.raises(Killed):
        _round(rig, rig.driver(killed={1}))
    _begun_before_the_setting(rig)
    with pytest.raises(RoundError) as refused:
        _round(rig, rig.driver(), resume=True)
    assert refused.value.context["refused_because"] == "session_limit_end_differs"


def test_two_runs_that_count_it_differently_are_never_compared() -> None:
    from physgate.evaluation.observe.compare import DRIFT, REPORTED

    assert "session_limit_end" in DRIFT and "session_limit_end" not in REPORTED
