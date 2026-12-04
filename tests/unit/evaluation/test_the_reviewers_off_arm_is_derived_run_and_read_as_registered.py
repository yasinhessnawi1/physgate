"""R-ABL-01's arm: its parameters derived by three changes, run by the round, read as registered.

The arm's parameter file is R-ROLE-01's harness parameters with ``ablation: true``,
``reportable: false`` and ``reviewers: off`` and nothing else; a base that is not a reportable
harness run with the paired reviewers on is refused. On the scripted endpoint the round driver
runs the derived arm beside its reference (its own refusals of an arm's parameters are the proof
the file passes), and the analysis reads the two arms' records the round wrote. The analysis is
held to its registered rule: the per-task difference reference minus arm, the bootstrap seed and
label, the index rule, each end read as printed, and no verdict where a record is missing,
excluded, of another arm, or the arm was dropped.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path
from typing import Any

import pytest

ROUND_TESTS = Path(__file__).resolve().parent / "harness_round"
SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_abl_01"
for _where in (ROUND_TESTS, SCRIPTS):
    if str(_where) not in sys.path:
        sys.path.insert(0, str(_where))

import analyse  # noqa: E402
import derive_params  # noqa: E402
from round_rig import SCORED, make_rig  # noqa: E402

from physgate.evaluation.harness_round import (  # noqa: E402
    HARNESS_ROUNDS,
    ROUND_RECORD,
    Ablation,
    run_round,
)
from physgate.evaluation.tiers.store import withheld_root  # noqa: E402
from physgate.evaluation.tiers.task import id_digest  # noqa: E402

TASKS = [f"control.seen.{i}" for i in range(8)]


# ------------------------------------------------------------------------- the parameters


def test_the_arm_differs_from_its_base_in_the_three_registered_fields_alone() -> None:
    base = {"ablation": False, "reportable": True, "reviewers": "paired", "gate_mode": "on"}
    base |= {"skills": "on", "hooks": "on", "effort": "high", "bounds": {"x": 1}}
    arm = derive_params.derive(base)
    changed = {k for k in arm if arm[k] != base[k]}
    assert changed == {"ablation", "reportable", "reviewers"}
    assert (arm["ablation"], arm["reportable"], arm["reviewers"]) == (True, False, "off")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("ablation", True),
        ("reportable", False),
        ("reviewers", "generalist"),
        ("gate_mode", "observe"),
        ("skills", "off"),
        ("hooks", "off"),
    ],
)
def test_a_base_that_is_not_the_measured_harness_s_is_refused(field: str, value: Any) -> None:  # noqa: ANN401
    base = {"ablation": False, "reportable": True, "reviewers": "paired", "gate_mode": "on"}
    base |= {"skills": "on", "hooks": "on", field: value}
    with pytest.raises(derive_params.DeriveError, match=field):
        derive_params.derive(base)


def test_the_command_writes_the_arm_s_file_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = tmp_path / "params.json"
    base.write_text(
        json.dumps(
            {"ablation": False, "reportable": True, "reviewers": "paired", "gate_mode": "on"}
            | {"skills": "on", "hooks": "on"}
        )
    )
    out = tmp_path / "params.reviewers_off.json"
    assert derive_params.main([str(base), str(out)]) == 0
    digests = json.loads(capsys.readouterr().out)
    assert set(digests) == {"base_sha256", "arm_sha256"}
    assert derive_params.main([str(base), str(out)]) == 1


def test_the_derived_arm_runs_beside_its_reference_and_its_records_read_as_registered(
    tmp_path: Path,
) -> None:
    rig = make_rig(tmp_path)
    arm = tmp_path / "params.reviewers_off.json"
    arm.write_bytes(
        derive_params.canonical(derive_params.derive(json.loads(rig.params.read_bytes())))
    )
    status, summary = run_round(
        rig.inputs(
            trials=2,
            tasks=2,
            seed_base=1,
            order_seed=1124,
            ablation=Ablation("reviewers_off", arm),
        ),
        driver=rig.driver(),
        scorer=lambda _task, _answer: dict(SCORED),
        sleep=lambda _: None,
    )
    assert status == "done", summary
    out = rig.root / "out"
    text = analyse.analyse(
        (out / "ablation.reviewers_off.trials.jsonl").read_text().splitlines(),
        (out / "visible.trials.jsonl").read_text().splitlines(),
        trials=2,
        tasks=2,
    )
    record = json.loads((_place(rig) / "round.json").read_bytes())
    logs = analyse.log_lines(record)
    # Each trial's one attempt merged: the arm's on the gate alone, the reference's reviewed.
    assert (
        "- reviewers off, from the runs' logs: extraction endings found: 4; 4 attempts" in logs[1]
    )
    assert "0 attempts merged on the gate alone" in logs[0]
    assert all("0/4 spent the repair budget; 0/4 started a fourth attempt." in x for x in logs)
    # Both arms pass every trial on the stand-in: the difference is 0 and holds 0.
    assert "| harness (gate on) - reviewers off | +0.0 points | [+0.0, +0.0] points |" in text
    assert "Reading: not resolved." in text


def _place(rig: Any) -> Path:  # noqa: ANN401 - the round rig
    summary = json.loads((rig.root / "out" / ROUND_RECORD).read_bytes())
    return withheld_root(rig.made.store, "control") / HARNESS_ROUNDS / str(summary["round"])


def test_the_logs_count_attempts_the_budget_and_a_fourth_attempt_as_stated(tmp_path: Path) -> None:
    def run(name: str, lines: list[dict[str, Any]]) -> str:
        where = tmp_path / name
        where.mkdir()
        (where / "events.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
        return str(where)

    spent = run(
        "spent",
        [
            {"kind": "run_started", "repair_budget": 5},
            *({"kind": "session_ended", "subtask_id": "s", "attempt": n} for n in range(1, 6)),
            {"kind": "escalated", "subtask_id": "s", "item_id": "i"},
        ],
    )
    gate = run(
        "gate",
        [
            {"kind": "run_started"},
            {"kind": "review_skipped", "subtask_id": "s", "attempt": 1},
            {"kind": "merged", "subtask_id": "s", "attempt": 1},
        ],
    )
    counts = analyse.count_runs(
        [{"answer": "contract_lost", "run_dir": spent}, {"answer": "found", "run_dir": gate}]
    )
    assert dict(counts.endings) == {"contract_lost": 1, "found": 1}
    assert (counts.subtasks, counts.attempts) == (2, 6)
    assert (counts.exhausted, counts.fourth, counts.merged_on_the_gate) == (1, 1, 1)
    with pytest.raises(analyse.AnalysisError):
        analyse.count_runs([{"answer": "found", "run_dir": str(tmp_path / "gone")}])


# --------------------------------------------------------------------------- the analysis


def _record(task: str, trial: int, outcome: str, arm: bool, blocked: int = 0) -> str:
    record: dict[str, Any] = {
        "suite": "control_visible",
        "task": task,
        "arm": "harness",
        "trial": trial,
        "outcome": outcome,
        "cost": {"tokens": 10, "usd": "0.10", "basis": "list_price_estimate", "lower_bound": False},
        "wall_clock_s": 60.0,
        "gate": {"checks_run": 7, "artefacts_caught": 0, "caught_after_reviewer_passed": 0},
        "review": {"reviews": 0 if arm else 1, "failed": 0, "blocked": blocked},
        "control": {"no_gain_crossover": False},
    }
    if arm:
        record["ablation"] = "reviewers=off"
    return json.dumps(record)


def _arms(
    worse: int, *, better: int = 0, blocked: frozenset[str] = frozenset()
) -> tuple[list[str], list[str]]:
    """The reference passes every trial; the arm fails every trial on ``worse`` tasks.

    On ``better`` further tasks the reference fails every trial and the arm passes them.
    """
    ordered = sorted(TASKS, key=id_digest)
    reference, arm = [], []
    for i, task in enumerate(ordered):
        for trial in range(2):
            ref = "fail" if worse <= i < worse + better else "pass"
            mine = "fail" if i < worse else "pass"
            reference.append(_record(task, trial, ref, False, int(task in blocked)))
            arm.append(_record(task, trial, mine, True))
    return arm, reference


def _row(text: str) -> list[str]:
    row = next(x for x in text.splitlines() if x.startswith("| harness (gate on) - reviewers off"))
    return [c.strip() for c in row.strip("|").split("|")]


def test_the_interval_is_the_registered_rule_computed_again() -> None:
    arm, reference = _arms(3)
    row = _row(analyse.analyse(arm, reference, trials=2, tasks=8))
    assert row[1] == "+37.5 points"
    d = [1.0] * 3 + [0.0] * 5
    rng = random.Random(f"20261124:{analyse.LABEL}")  # noqa: S311 - the registered bootstrap
    means = sorted(statistics.fmean(d[rng.randrange(8)] for _ in d) for _ in range(10_000))
    assert row[2] == f"[{100 * means[250]:+.1f}, {100 * means[9749]:+.1f}] points"
    assert analyse.LABEL == "paired:control_visible:harness-reviewers_off"


def test_four_tasks_worse_without_the_reviewers_is_the_supported_reading() -> None:
    arm, reference = _arms(4)
    assert "Reading: supported: removing the reviewers lowers the pass rate." in analyse.analyse(
        arm, reference, trials=2, tasks=8
    )


def test_the_other_direction_is_labelled_with_the_reference_s_blocked_trials() -> None:
    ordered = sorted(TASKS, key=id_digest)
    arm, reference = _arms(0, better=5, blocked=frozenset(ordered[:2]))
    text = analyse.analyse(arm, reference, trials=2, tasks=8)
    assert "raises the pass rate under the rule that no person answers a blocked review" in text
    assert "(4 reference trials ended blocked for a person)" in text
    assert "Without the 2 tasks with a reference trial blocked for a person" in text


def test_an_end_printed_as_zero_is_zero() -> None:
    assert analyse.reading(1e-17, 0.2, 0) == "not resolved"
    assert analyse.reading(-0.1, -1e-17, 0) == "not resolved"


@pytest.mark.parametrize("hole", ["missing", "excluded", "unmarked", "repeated", "task_gone"])
def test_a_hole_in_either_arm_leaves_the_primary_with_no_verdict(hole: str) -> None:
    arm, reference = _arms(2)
    if hole == "missing":
        reference.pop()
    elif hole == "excluded":
        first = json.loads(arm[0])
        arm[0] = json.dumps(
            {k: first[k] for k in ("suite", "task", "arm", "trial", "ablation")}
            | {"reason": "events: cut off"}
        )
    elif hole == "task_gone":
        # A task absent from both files: the design's denominator still counts it.
        gone = json.loads(arm[0])["task"]
        arm = [x for x in arm if json.loads(x)["task"] != gone]
        reference = [x for x in reference if json.loads(x)["task"] != gone]
    elif hole == "unmarked":
        arm[0] = reference[0]
    else:
        arm.append(arm[0])
    with pytest.raises(analyse.AnalysisError):
        analyse.analyse(arm, reference, trials=2, tasks=8)


def test_the_command_says_no_verdict_where_the_arm_was_dropped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arm, reference = _arms(2)
    (tmp_path / "arm.jsonl").write_text("\n".join(arm))
    (tmp_path / "ref.jsonl").write_text("\n".join(reference))
    argv = ["--arm", str(tmp_path / "arm.jsonl"), "--reference", str(tmp_path / "ref.jsonl")]
    assert analyse.main([*argv, "--trials", "2", "--tasks", "8"]) == 0
    assert "Reading:" in capsys.readouterr().out
    assert analyse.main([*argv, "--trials", "2", "--tasks", "8", "--dropped"]) == 1
    assert json.loads(capsys.readouterr().out)["refused_because"] == "arm_dropped"
