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
from collections.abc import Sequence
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
    Drop,
    run_round,
)
from physgate.evaluation.tiers.store import withheld_root  # noqa: E402
from physgate.evaluation.tiers.task import id_digest  # noqa: E402
from physgate.orchestrator.budget import REPAIR_BUDGET  # noqa: E402
from physgate.orchestrator.events import RunStarted  # noqa: E402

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


def _arm_file(rig: Any) -> Path:  # noqa: ANN401 - the round rig
    arm: Path = rig.root / "params.reviewers_off.json"
    if not arm.exists():
        arm.write_bytes(
            derive_params.canonical(derive_params.derive(json.loads(rig.params.read_bytes())))
        )
    return arm


def _round(rig: Any, **how: Any) -> tuple[str, dict[str, Any]]:  # noqa: ANN401 - the round rig
    return run_round(
        rig.inputs(
            trials=2,
            tasks=2,
            seed_base=1,
            order_seed=1124,
            ablation=Ablation("reviewers_off", _arm_file(rig)),
        ),
        driver=how.pop("driver"),
        scorer=lambda _task, _answer: dict(SCORED),
        sleep=lambda _: None,
        **how,
    )


def _rig_tasks(rig: Any) -> list[str]:  # noqa: ANN401 - the round rig
    """The rig's cell: the first two visible tasks by the digest of their ids, as the round runs."""
    return sorted((t.id for t in rig.made.tasks["visible"]), key=id_digest)[:2]


def test_the_derived_arm_runs_beside_its_reference_and_its_records_read_as_registered(
    tmp_path: Path,
) -> None:
    rig = make_rig(tmp_path)
    status, summary = _round(rig, driver=rig.driver())
    assert status == "done", summary
    out = rig.root / "out"
    text = analyse.analyse(
        (out / "ablation.reviewers_off.trials.jsonl").read_text().splitlines(),
        (out / "visible.trials.jsonl").read_text().splitlines(),
        trials=2,
        tasks=_rig_tasks(rig),
    )
    record = json.loads((_place(rig) / "round.json").read_bytes())
    logs = analyse.log_lines(record)
    # Each trial's one attempt merged: the arm's on the gate alone, the reference's reviewed.
    # The runs record the budget the loop ran under on their first line.
    assert (
        f"- reviewers off, from the runs' logs (B = {REPAIR_BUDGET}): extraction endings "
        "found: 4; 4" in logs[1]
    )
    assert "0 attempts merged on the gate alone" in logs[0]
    assert all(
        "0/4 had their third attempt rejected; 0/4 reached the queue with the repair budget "
        "spent (repair_budget_exhausted)." in x
        for x in logs
    )
    # Both arms pass every trial on the stand-in: the difference is 0 and holds 0.
    assert "| harness (gate on) - reviewers off | +0.0 points | [+0.0, +0.0] points |" in text
    assert "Reading: not resolved." in text


def _place(rig: Any) -> Path:  # noqa: ANN401 - the round rig
    summary = json.loads((rig.root / "out" / ROUND_RECORD).read_bytes())
    return withheld_root(rig.made.store, "control") / HARNESS_ROUNDS / str(summary["round"])


def _main_args(rig: Any, tmp_path: Path) -> list[str]:  # noqa: ANN401 - the round rig
    out = rig.root / "out"
    design = _design(tmp_path / "design.visible.json", _rig_tasks(rig), 2)
    return [
        *("--arm", str(out / "ablation.reviewers_off.trials.jsonl")),
        *("--reference", str(out / "visible.trials.jsonl")),
        *("--design", str(design)),
        *("--round-record", str(_place(rig) / ROUND_RECORD)),
    ]


def test_the_drop_is_read_from_the_round_s_own_record_and_never_typed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = make_rig(tmp_path)
    driver = rig.driver()
    _round(rig, driver=driver, only=0)
    _round(rig, driver=driver, only=1, resume=True)
    word = Drop(by="time_rule", why="the remaining hours of the block no longer fit")
    status, _summary = _round(rig, driver=driver, resume=True, drop=word)
    assert status == "done"
    argv = _main_args(rig, tmp_path)
    assert analyse.main(argv) == 1
    assert json.loads(capsys.readouterr().out)["refused_because"] == "arm_dropped"
    # No word typed on the command line says whether the arm was dropped.
    with pytest.raises(SystemExit):
        analyse.main([*argv, "--dropped"])


def test_a_whole_round_s_own_record_gives_the_primary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = make_rig(tmp_path)
    status, _summary = _round(rig, driver=rig.driver())
    assert status == "done"
    assert analyse.main(_main_args(rig, tmp_path)) == 0
    text = capsys.readouterr().out
    assert "Reading: not resolved." in text
    assert f"- reviewers off, from the runs' logs (B = {REPAIR_BUDGET})" in text
    # The output directory's summary counts the drop (0 here); it is not the round's record.
    summary = [*_main_args(rig, tmp_path)[:-1], str(rig.root / "out" / ROUND_RECORD)]
    assert analyse.main(summary) == 1
    assert _refusal(capsys) == "round_record"


def _run(tmp_path: Path, name: str, lines: list[dict[str, Any]], queue: Any = ()) -> str:  # noqa: ANN401
    where = tmp_path / name
    where.mkdir()
    (where / "events.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    if queue:
        (where / "queue.jsonl").write_text("\n".join(json.dumps(x) for x in queue) + "\n")
    return str(where)


def _opening(budget: int | None) -> dict[str, Any]:
    """A run's first line as the loop writes it: the budget it ran under, or none before."""
    line = RunStarted(
        seq=0,
        ts="2026-12-05T00:00:00.000000Z",
        run_id="r",
        gate_mode="on",
        config_sha256="0" * 64,
        repair_budget=budget,
    )
    return dict(json.loads(line.model_dump_json()))


def test_the_budget_is_read_from_the_first_line_as_the_loop_writes_it(tmp_path: Path) -> None:
    def budgets(name: str, first: dict[str, Any]) -> set[int]:
        run = _run(tmp_path, name, [first, *_rejected("a", 1)])
        return analyse.count_runs([{"answer": "found", "run_dir": run}]).budgets

    assert "repair_budget" not in _opening(None)
    assert budgets("before", _opening(None)) == {3}
    assert budgets("now", _opening(REPAIR_BUDGET)) == {REPAIR_BUDGET}
    # A budget no run may name (one to ten), or a first line that is no run's opening, does not
    # read.
    from physgate.orchestrator.budget import MAX_REPAIR_BUDGET

    for name, first in (
        ("eleven", _opening(REPAIR_BUDGET) | {"repair_budget": MAX_REPAIR_BUDGET + 1}),
        ("bare", {"kind": "run_started", "repair_budget": REPAIR_BUDGET}),
    ):
        with pytest.raises(analyse.AnalysisError):
            budgets(name, first)


def _rejected(sub: str, *attempts: int) -> list[dict[str, Any]]:
    return [
        line
        for n in attempts
        for line in (
            {"kind": "session_ended", "subtask_id": sub, "attempt": n},
            {"kind": "attempt_rejected", "subtask_id": sub, "attempt": n},
        )
    ]


def test_the_logs_count_attempts_and_the_two_budget_shares_as_registered(tmp_path: Path) -> None:
    # At B = 5: "a" is rejected five times and reaches the queue with its budget spent; "b" has
    # its third attempt rejected and merges on its fourth; "c" has its third attempt rejected and
    # is sent to a person by the escalation decision with attempts left.
    five = _run(
        tmp_path,
        "five",
        [
            _opening(REPAIR_BUDGET),
            *_rejected("a", 1, 2, 3, 4, 5),
            {"kind": "escalated", "subtask_id": "a", "item_id": "ia"},
            *_rejected("b", 1, 2, 3),
            {"kind": "session_ended", "subtask_id": "b", "attempt": 4},
            {"kind": "merged", "subtask_id": "b", "attempt": 4},
            *_rejected("c", 1, 2, 3),
            {"kind": "escalated", "subtask_id": "c", "item_id": "ic"},
        ],
        queue=[
            {"kind": "item", "item_id": "ia", "subtask_id": "a", "source": analyse.EXHAUSTED},
            {"kind": "item", "item_id": "ic", "subtask_id": "c", "source": "escalation_decision"},
            {"kind": "resolution", "item_id": "ic", "verb": "approve"},
        ],
    )
    # A first line naming no budget reads as three: "d"'s third attempt is blocked by its
    # reviewer, not rejected, and reaches the queue as a blocked review; "e" merges on the gate
    # alone; "f" is planned and never started, so it is not in the denominator.
    three = _run(
        tmp_path,
        "three",
        [
            _opening(None),
            {"kind": "subtask_planned", "subtask_id": "f"},
            *_rejected("d", 1, 2),
            {"kind": "session_ended", "subtask_id": "d", "attempt": 3},
            {"kind": "escalated", "subtask_id": "d", "item_id": "id"},
            {"kind": "review_skipped", "subtask_id": "e", "attempt": 1},
            {"kind": "merged", "subtask_id": "e", "attempt": 1},
        ],
        queue=[{"kind": "item", "item_id": "id", "subtask_id": "d", "source": "review_blocked"}],
    )
    counts = analyse.count_runs(
        [{"answer": "contract_lost", "run_dir": five}, {"answer": "found", "run_dir": three}]
    )
    assert dict(counts.endings) == {"contract_lost": 1, "found": 1}
    assert (counts.subtasks, counts.attempts) == (5, 5 + 4 + 3 + 3 + 1)
    assert counts.budgets == {3, 5}
    assert (counts.third_rejected, counts.exhausted, counts.merged_on_the_gate) == (3, 1, 1)
    with pytest.raises(analyse.AnalysisError):
        analyse.count_runs([{"answer": "found", "run_dir": str(tmp_path / "gone")}])


def test_an_escalation_whose_item_is_not_in_the_run_s_queue_does_not_read(tmp_path: Path) -> None:
    lost = _run(
        tmp_path,
        "lost",
        [
            _opening(None),
            *_rejected("a", 1, 2, 3),
            {"kind": "escalated", "subtask_id": "a", "item_id": "ia"},
        ],
    )
    with pytest.raises(analyse.AnalysisError):
        analyse.count_runs([{"answer": "found", "run_dir": lost}])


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
    row = _row(analyse.analyse(arm, reference, trials=2, tasks=TASKS))
    assert row[1] == "+37.5 points"
    d = [1.0] * 3 + [0.0] * 5
    rng = random.Random(f"20261124:{analyse.LABEL}")  # noqa: S311 - the registered bootstrap
    means = sorted(statistics.fmean(d[rng.randrange(8)] for _ in d) for _ in range(10_000))
    assert row[2] == f"[{100 * means[250]:+.1f}, {100 * means[9749]:+.1f}] points"
    assert analyse.LABEL == "paired:control_visible:harness-reviewers_off"


def test_four_tasks_worse_without_the_reviewers_is_the_supported_reading() -> None:
    arm, reference = _arms(4)
    assert "Reading: supported: removing the reviewers lowers the pass rate." in analyse.analyse(
        arm, reference, trials=2, tasks=TASKS
    )


def test_the_other_direction_is_labelled_with_the_reference_s_blocked_trials() -> None:
    ordered = sorted(TASKS, key=id_digest)
    arm, reference = _arms(0, better=5, blocked=frozenset(ordered[:2]))
    text = analyse.analyse(arm, reference, trials=2, tasks=TASKS)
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
        analyse.analyse(arm, reference, trials=2, tasks=TASKS)


def test_a_cell_of_other_tasks_than_the_design_s_has_no_verdict() -> None:
    arm, reference = _arms(2)
    swapped = [*TASKS[:-1], "control.seen.other"]
    with pytest.raises(analyse.AnalysisError) as refused:
        analyse.analyse(arm, reference, trials=2, tasks=swapped)
    assert refused.value.reason == "tasks"


# ------------------------------------------------------------------------- the command


def _design(path: Path, tasks: Sequence[str], trials: int, suite: str = "control_visible") -> Path:
    """A visible design as ``physgate per-role design`` writes one: the suite, its tasks, trials."""
    path.write_text(
        json.dumps(
            {
                "experiment": "R-ROLE-01, the visible cell",
                "seed": 20261124,
                "suites": [
                    {
                        "name": suite,
                        "label": "the visible cell",
                        "role": "control",
                        "tier": "visible",
                        "tasks": list(tasks),
                        "arms": ["harness", "raw"],
                        "trials": trials,
                    }
                ],
            }
        )
    )
    return path


def _files(
    tmp_path: Path,
    *,
    dropped: dict[str, Any] | None = None,
    arms: bool = True,
    run_dir: str | None = None,
) -> list[str]:
    """The command's files for a cell the arm makes worse on two tasks."""
    arm, reference = _arms(2)
    (tmp_path / "arm.jsonl").write_text("\n".join(arm))
    (tmp_path / "ref.jsonl").write_text("\n".join(reference))
    gone = run_dir or str(tmp_path / "gone")
    entry = {"tier": "visible", "answer": "found", "run_dir": gone}
    record: dict[str, Any] = {"format": 1, "trials": [entry]}
    if arms:
        record["arms"] = {"reviewers_off": {"trials": [entry], "dropped": dropped}}
    (tmp_path / "round.json").write_text(json.dumps(record))
    return [
        *("--arm", str(tmp_path / "arm.jsonl")),
        *("--reference", str(tmp_path / "ref.jsonl")),
        *("--round-record", str(tmp_path / "round.json")),
    ]


def _refusal(capsys: pytest.CaptureFixture[str]) -> str:
    return str(json.loads(capsys.readouterr().out)["refused_because"])


def test_the_tasks_and_the_trials_are_the_design_s_never_typed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _files(tmp_path)
    good = _design(tmp_path / "good.json", sorted(TASKS, key=id_digest), 2)
    assert analyse.main([*argv, "--design", str(good)]) == 0
    assert "Reading:" in capsys.readouterr().out
    for name, tasks, trials, suite, reason in (
        ("more.json", [*TASKS, "control.seen.8"], 2, "control_visible", "tasks"),
        # As many tasks as the cell holds, one of them another: the ids are held, not a count.
        ("swapped.json", [*TASKS[:-1], "control.seen.other"], 2, "control_visible", "tasks"),
        ("three.json", TASKS, 3, "control_visible", "missing"),
        ("held_out.json", TASKS, 2, "control_held_out", "design"),
    ):
        design = _design(tmp_path / name, tasks, trials, suite)
        assert analyse.main([*argv, "--design", str(design)]) == 1
        assert _refusal(capsys) == reason
    (tmp_path / "not.json").write_text("{}")
    assert analyse.main([*argv, "--design", str(tmp_path / "not.json")]) == 1
    assert _refusal(capsys) == "design"
    with pytest.raises(SystemExit):
        analyse.main([*argv, "--design", str(good), "--trials", "2", "--tasks", "8"])


@pytest.mark.parametrize(
    ("dropped", "arms", "reason"),
    [
        ({"kind": "arm_dropped", "by": "time_rule", "why": "late", "places": [3]}, True, None),
        (None, False, "round_record"),
    ],
)
def test_the_round_s_own_record_says_whether_the_arm_was_dropped(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    dropped: dict[str, Any] | None,
    arms: bool,
    reason: str | None,
) -> None:
    argv = _files(tmp_path, dropped=dropped, arms=arms)
    design = _design(tmp_path / "design.json", TASKS, 2)
    assert analyse.main([*argv, "--design", str(design)]) == 1
    assert _refusal(capsys) == (reason or "arm_dropped")


def test_a_round_record_that_does_not_read_leaves_no_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _files(tmp_path)
    (tmp_path / "round.json").write_text("{torn")
    design = _design(tmp_path / "design.json", TASKS, 2)
    assert analyse.main([*argv, "--design", str(design)]) == 1
    assert _refusal(capsys) == "round_record"


def test_an_unreadable_event_log_leaves_the_primary_and_marks_the_secondaries_not_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "events.jsonl").write_text("{not a line\n")
    for run_dir in (str(tmp_path / "gone"), str(broken)):
        argv = _files(tmp_path, run_dir=run_dir)
        design = _design(tmp_path / "design.json", TASKS, 2)
        assert analyse.main([*argv, "--design", str(design)]) == 0
        text = capsys.readouterr().out
        assert "| harness (gate on) - reviewers off | +25.0 points |" in text
        assert "Reading: " in text
        assert "- Not read: the runs' logs did not read" in text
        assert "Errno" not in text
        assert "from the runs' logs (B =" not in text


# ------------------------------------------------------------------- the parameters' command


def _harness_base(tmp_path: Path, **changes: Any) -> Path:  # noqa: ANN401
    base = tmp_path / "params.json"
    fields = {"ablation": False, "reportable": True, "reviewers": "paired", "gate_mode": "on"}
    base.write_text(json.dumps(fields | {"skills": "on", "hooks": "on"} | changes))
    return base


def test_the_arm_s_file_is_never_written_inside_the_checkout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = _harness_base(tmp_path)
    inside = SCRIPTS / "params.reviewers_off.test-only.json"
    link = tmp_path / "into_the_checkout"
    link.symlink_to(SCRIPTS, target_is_directory=True)
    try:
        for out in (inside, link / "params.reviewers_off.test-only.json"):
            assert derive_params.main([str(base), str(out)]) == 1
            assert _refusal(capsys) == "out_in_checkout"
            assert not inside.exists()
    finally:
        inside.unlink(missing_ok=True)


def test_a_base_that_does_not_read_is_refused_in_fixed_words(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out.json"
    (tmp_path / "list.json").write_text("[1, 2]")
    (tmp_path / "torn.json").write_text('{"ablation": fal')
    for base, reason in (
        (tmp_path / "absent.json", "base_unreadable"),
        (tmp_path, "base_unreadable"),
        (tmp_path / "torn.json", "base_not_json"),
        (tmp_path / "list.json", "base_not_json"),
    ):
        assert derive_params.main([str(base), str(out)]) == 1
        said = capsys.readouterr().out
        assert json.loads(said)["refused_because"] == reason
        assert "Errno" not in said
        assert str(tmp_path) not in said
        assert not out.exists()


def test_a_refused_base_s_value_is_never_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = _harness_base(tmp_path, reviewers="CANARY-7f3a-never-printed")
    assert derive_params.main([str(base), str(tmp_path / "out.json")]) == 1
    said = capsys.readouterr().out
    assert json.loads(said)["refused_because"] == "base"
    assert "reviewers" in said
    assert "CANARY" not in said
