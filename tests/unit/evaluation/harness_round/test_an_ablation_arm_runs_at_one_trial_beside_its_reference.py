"""The visible cell and its ablation arm run at one trial, one place at a time, in one order.

A one-trial rung of R-ROLE-01's time rule calls the round driver with ``--trials 1`` and the
reviewers-off arm: the registered order is then the shuffle over the cell's (id digest, trial 0)
pairs, each a unit of a harness place and an arm place. On the scripted endpoint, through every
place one at a time as the launch takes them, the round assembles each place of both arms once and
ends done, with the arm's trials in its own files and no raw pair for any of them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from round_rig import SCORED, make_rig

from physgate.evaluation.harness_round import Ablation, run_round

TASKS = 2


def _score(_task: Any, _answer: Path) -> dict[str, Any]:  # noqa: ANN401
    return dict(SCORED)


def test_one_trial_of_the_cell_and_of_its_arm_runs_place_by_place_and_ends_done(
    tmp_path: Path,
) -> None:
    rig = make_rig(tmp_path)
    inputs = rig.inputs(
        trials=1,
        tasks=TASKS,
        seed_base=1,
        order_seed=1124,
        ablation=Ablation("reviewers_off", rig.arm_params()),
    )
    arms = []
    status = ""
    for place in range(2 * TASKS):
        status, summary = run_round(
            inputs,
            driver=rig.driver(),
            scorer=_score,
            sleep=lambda _: None,
            only=place,
            resume=place > 0,
        )
        trial = summary["trial"]
        arms.append(trial["arm"])
        if trial["arm"] == "ablation":
            assert trial["raw_pair"] == "never"
    assert status == "done"
    assert sorted(arms) == ["ablation"] * TASKS + ["harness"] * TASKS
    out = rig.root / "out"
    arm_records = (out / "ablation.reviewers_off.trials.jsonl").read_text().splitlines()
    harness_records = (out / "visible.trials.jsonl").read_text().splitlines()
    assert len(arm_records) == len(harness_records) == TASKS
    assert {json.loads(x)["trial"] for x in arm_records + harness_records} == {0}
