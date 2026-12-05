"""R-ROLE-01's secondaries: D without unscored pairs, blocked and unscored counts, the sign-flip p.

Read from a whole cell's gathered records on invented tasks: the cell is held to the design's
denominator, a pair with an unscored trial is dropped from both arms, the interval draws from its
own label's generator, and the sign-flip p is exact over every sign assignment.
"""

from __future__ import annotations

import json
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_role_01"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import secondaries  # noqa: E402

from physgate.evaluation.tiers.task import id_digest  # noqa: E402

TASKS = sorted((f"control.held.{i}" for i in range(7)), key=id_digest)


def _record(task: str, arm: str, trial: int, outcome: str, blocked: int = 0) -> dict[str, Any]:
    record: dict[str, Any] = {
        "suite": "control_held_out",
        "task": task,
        "arm": arm,
        "trial": trial,
        "outcome": outcome,
        "cost": {"tokens": 1, "usd": "0.01", "basis": "list_price_estimate", "lower_bound": False},
        "wall_clock_s": 1.0,
        "control": {"no_gain_crossover": False},
    }
    if arm == "harness":
        record["gate"] = {"checks_run": 7, "artefacts_caught": 0, "caught_after_reviewer_passed": 0}
        record["review"] = {"reviews": 1, "failed": 0, "blocked": blocked}
    return record


def _cell(ahead: int = 3) -> list[dict[str, Any]]:
    """The worked figure: the harness one trial ahead on ``ahead`` tasks, tied elsewhere."""
    records = []
    for i, task in enumerate(TASKS):
        for trial in range(3):
            harness = "pass" if trial == 0 or (trial == 1 and i < ahead) else "fail"
            records.append(_record(task, "harness", trial, harness))
            records.append(_record(task, "raw", trial, "pass" if trial == 0 else "fail"))
    return records


def _run(records: list[dict[str, Any]], tasks: int = 7) -> str:
    return secondaries.secondaries(
        (json.dumps(r) for r in records), suite="control_held_out", tasks=tasks, trials=3
    )


def test_the_worked_figure_s_sign_flip_p_is_one_in_eight() -> None:
    assert "1/8 (0.1250)" in _run(_cell())
    assert secondaries.sign_flip_p([1 / 3] * 3 + [0.0] * 4) == Fraction(1, 8)


def test_a_pair_with_an_unscored_trial_is_dropped_from_both_arms() -> None:
    records = _cell()
    whole = _run(records)
    assert "(0 dropped): D +14.3 points" in whole
    # The harness's passing second trial on the first task, unscored in the raw arm instead.
    target = next(
        r for r in records if r["task"] == TASKS[0] and r["arm"] == "raw" and r["trial"] == 1
    )
    target["outcome"] = "unscored"
    text = _run(records)
    assert "(1 dropped):" in text
    assert "- raw: 1 unscored" in text


def test_blocked_reviews_are_counted_for_the_harness_arm_alone() -> None:
    records = _cell()
    records[0]["review"]["blocked"] = 1
    text = _run(records)
    assert "- harness: 0 unscored; 1 ended with a review blocked." in text
    assert "- raw: 0 unscored; 0 ended with a review blocked." in text


@pytest.mark.parametrize("hole", ["missing", "repeated", "task_gone"])
def test_a_cell_that_is_not_whole_prints_no_secondary(hole: str) -> None:
    records = _cell()
    if hole == "missing":
        records.pop()
    elif hole == "repeated":
        records.append(records[0])
    else:
        records = [r for r in records if r["task"] != TASKS[0]]
    with pytest.raises(secondaries.SecondariesError):
        _run(records)


def test_the_command_writes_the_secondaries_or_one_refusal_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gathered = tmp_path / "gathered.jsonl"
    gathered.write_text("\n".join(json.dumps(r) for r in _cell()))
    fills = tmp_path / "fills.json"
    fills.write_text(json.dumps({"rule_two": {"plan": "both"}}))
    argv = ["--gathered", str(gathered), "--suite", "control_held_out", "--trials", "3"]
    argv += ["--fills", str(fills)]
    assert secondaries.main([*argv, "--tasks", "7"]) == 0
    printed = capsys.readouterr().out
    assert "sign-flip" in printed and not any(t in printed for t in TASKS)
    assert secondaries.main([*argv, "--tasks", "8"]) == 1


def test_the_held_out_secondaries_print_only_once_the_second_application_is_committed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Held-out D and its p are figures of Q1's cell: none is read before the time rule's last
    # application is committed, so no outcome can bear on it.
    gathered = tmp_path / "gathered.jsonl"
    gathered.write_text("\n".join(json.dumps(r) for r in _cell()))
    argv = ["--gathered", str(gathered), "--suite", "control_held_out", "--trials", "3"]
    argv += ["--tasks", "7"]
    assert secondaries.main(argv) == 1
    assert json.loads(capsys.readouterr().out)["refused_because"] == "rule_two_not_committed"
    fills = tmp_path / "fills.json"
    fills.write_text(json.dumps({"rule_two": None}))
    assert secondaries.main([*argv, "--fills", str(fills)]) == 1
    printed = capsys.readouterr().out
    assert json.loads(printed)["refused_because"] == "rule_two_not_committed"
    assert "sign-flip" not in printed
