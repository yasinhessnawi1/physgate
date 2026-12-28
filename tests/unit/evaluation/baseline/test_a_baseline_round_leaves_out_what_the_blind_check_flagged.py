"""A baseline round leaves out what its version's blind check flagged, and is refused without it.

A round on a version whose check is not recorded is refused before any session: a held-out tier
nobody checked is not scored. A new round is refused too while another version of the role can
still get its blind check, which a protected trial's record would end. A harness trial of a
held-out task the check flagged is not run; the round's held-out count leaves it out, and its tiers
record says how many, with the check record's digest and its source: never which, since a run's
directory may be published and a task's id may be guessed. The visible and validation trials are
run whole.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import (
    PRICES,
    SCORED,
    StandInArm,
    StandInStore,
    harness_run,
    run_set,
    setup_for,
    stand_in_store,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "exposure"))
from exposure_fixtures import second_version  # noqa: E402

from physgate.evaluation.baseline.record import TIERS_RECORD, BaselineRecord
from physgate.evaluation.baseline.runner import BaselineError, RunSet, run_baseline
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.tiers.checks import check_path, read_check
from physgate.evaluation.tiers.exposure import results_refusal
from physgate.evaluation.tiers.task import Task, id_digest

_slept: list[float] = []


def _score(task: Task, answer: Path) -> dict[str, object]:
    return dict(SCORED)


def _round(
    made: StandInStore,
    runs: RunSet,
    out: Path,
    arm: StandInArm,
    *,
    version: str | None = None,
    resume: bool = False,
) -> BaselineRecord:
    return run_baseline(
        store=made.store,
        role="control",
        version=version or made.version,
        runs=runs,
        out=out,
        setup_for=setup_for,
        score=_score,
        prices=load_price_sheet(PRICES),
        arm=arm,
        sleep=_slept.append,
        resume=resume,
    )


def _runs(tmp_path: Path, made: StandInStore) -> RunSet:
    tasks = [made.tasks["visible"][0], made.tasks["validation"][0], *made.tasks["held_out"][:3]]
    return run_set(*((harness_run(tmp_path / "runs", task, made), 0) for task in tasks))


def test_a_round_on_a_version_with_no_check_record_is_refused_before_any_session(
    tmp_path: Path,
) -> None:
    made = stand_in_store(tmp_path / "u", checked=False)
    arm = StandInArm()
    with pytest.raises(BaselineError) as refused:
        _round(made, _runs(tmp_path, made), tmp_path / "round", arm)
    assert refused.value.context.get("refused_because") == "held_out_unchecked"
    assert arm.calls == [], "a session ran on a version nobody checked"


def test_a_flagged_held_out_task_is_not_run_and_the_round_says_what_it_left_out(
    tmp_path: Path,
) -> None:
    made = stand_in_store(tmp_path / "s", flagged=(0,))
    flagged = made.tasks["held_out"][0]
    arm = StandInArm()
    out = tmp_path / "round"
    record = _round(made, _runs(tmp_path, made), out, arm)
    ran = [task for task, _, _ in arm.calls]
    assert flagged.id not in ran, "a flagged task was run"
    assert len(ran) == 4
    assert record.counts["held_out"].trials == 2, "a flagged task was counted"
    assert record.counts["visible"].trials == 1 and record.counts["validation"].trials == 1
    tiers = json.loads((out / TIERS_RECORD).read_text())
    check = read_check(made.store, "control", made.version)
    assert check is not None
    assert tiers["held_out_left_out"] == {
        "count": 1,
        "check_sha256": check.sha256,
        "source": "check",
    }, "the tiers record does not say how many were left out, or says which"
    assert record.tiers is not None and record.tiers.held_out_left_out is not None
    assert record.tiers.held_out_left_out.count == 1
    for task in made.tasks["held_out"]:
        text = (out / TIERS_RECORD).read_text() + (out / "baseline.json").read_text()
        assert task.id not in text and id_digest(task.id) not in text, "a held-out task is named"


@pytest.mark.parametrize("second", [{"checked": False}, {"checked": False, "practice": True}, {}])
def test_a_new_round_waits_for_the_check_of_another_version_unless_it_is_a_practice_one(
    tmp_path: Path, second: dict[str, Any]
) -> None:
    made = stand_in_store(tmp_path / "s")
    both = second_version(made, **second)
    # Its harness run lies outside the role's run roots, so it ended no check.
    runs = run_set((harness_run(tmp_path / "runs", made.tasks["validation"][0], both), 0))
    assert results_refusal(made.store, "control", both.version) is None
    arm, out = StandInArm(), tmp_path / "round"
    if second != {"checked": False}:
        _round(made, runs, out, arm)
        assert len(arm.calls) == 1
        return
    with pytest.raises(BaselineError, match=f"the check of {both.version[:8]} comes first") as no:
        _round(made, runs, out, arm)
    assert no.value.context.get("refused_because") == "held_out_unchecked"
    assert arm.calls == [] and not out.exists(), "the refused round made something"
    assert results_refusal(made.store, "control", both.version) is None


def test_a_round_that_goes_on_is_not_asked_whether_another_version_waits(tmp_path: Path) -> None:
    from physgate.evaluation.tiers import exposure

    class Killed(BaseException):
        pass

    def killed(*_: object, **__: object) -> None:
        raise Killed

    made = stand_in_store(tmp_path / "s")
    both = second_version(made)
    runs = run_set((harness_run(tmp_path / "runs", made.tasks["visible"][0], both), 0))
    arm, out = StandInArm(), tmp_path / "round"
    with pytest.raises(Killed):
        _round(made, runs, out, killed)  # type: ignore[arg-type]
    check_path(made.store, "control", both.version).unlink()
    assert exposure.waiting_beside(made.store, "control", made.version)
    refused = None
    try:
        _round(made, runs, out, arm, resume=True)
    except BaselineError as exc:
        refused = str(exc)
    assert refused is None and len(arm.calls) == 1, refused
