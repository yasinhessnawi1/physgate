"""R-ROLE-02's scripts: the two parameter files, the slices' places, and the two primaries.

The derivation loosens the limits and nothing else, and the skills-off arm differs from the
harness in its three fields alone. A slot's slice holds two places a unit. The analysis counts a
task where all three arms hold its one trial, reads both contrasts by the registered rule, and
leaves out, by cause, a task a record is missing, repeated or excluded for; a reversed reading
is said with the harness trials that ended blocked for a person. A slot the last launch ends
runs its deferred raw round before it records the stop; one the hard stop ends does not.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from physgate.evaluation.tiers.task import id_digest

HERE = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_role_02"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


analyse = _load("analyse_r_role_02")
derive = _load("derive_r_role_02_params")
slot = _load("r_role_02_slot")

TASKS = [f"control.new.{i}" for i in range(10)]


def _base() -> dict[str, Any]:
    return {
        "ablation": False,
        "reportable": True,
        "reviewers": "paired",
        "skills": "on",
        "hooks": "on",
        "gate_mode": "on",
        "token_ceiling": 2_000_000,
        "bounds": {"session_wall_clock_s": 7200.0, "session_max_turns": 150, "x": 1},
        "review_compaction": "off",
        "models": {"roles": {"control": "m"}},
    }


def test_the_harness_file_loosens_the_limits_and_the_arm_differs_in_three_fields_alone() -> None:
    harness, arm = derive.derive(_base())
    assert harness["token_ceiling"] == 20_000_000
    assert harness["bounds"] == {"session_wall_clock_s": 14_400.0, "session_max_turns": 400, "x": 1}
    assert harness["review_repair_resumes"] == 1
    assert harness["review_compaction"] == "on" and harness["assumptions"] == "off"
    assert harness["models"] == _base()["models"]
    changed = {k for k in arm if arm[k] != harness.get(k)}
    assert changed == {"ablation", "reportable", "skills"}
    assert (arm["ablation"], arm["reportable"], arm["skills"]) == (True, False, "off")


@pytest.mark.parametrize("field", ["reportable", "reviewers", "skills", "hooks", "gate_mode"])
def test_a_base_that_is_not_the_harness_as_measured_is_refused(field: str) -> None:
    with pytest.raises(derive.DeriveError):
        derive.derive({**_base(), field: "something else"})


def test_the_files_are_written_once_outside_the_checkout(tmp_path: Path) -> None:
    base = tmp_path / "base.json"
    base.write_text(json.dumps(_base()))
    out = [str(base), str(tmp_path / "h.json"), str(tmp_path / "a.json")]
    assert derive.main(out) == 0
    assert derive.main(out) == 1  # written once
    inside = [str(base), str(HERE / "h.json"), str(tmp_path / "a2.json")]
    assert derive.main(inside) == 1
    assert not (HERE / "h.json").exists()


@pytest.mark.parametrize(("k", "n", "places"), [(0, 1, 80), (0, 3, 28), (1, 3, 26), (2, 3, 26)])
def test_a_slice_holds_two_places_a_unit(k: int, n: int, places: int) -> None:
    assert slot.places_of(40, (k, n)) == places


def test_no_outcome_count_is_shown_before_the_analysis() -> None:
    line = {
        "status": "trial_assembled",
        "tiers": {"visible": {"pass": 1, "fail": 0, "flaky": 0, "unscored": 0}},
        "arms": {"skills_off": {"pass": 1, "excluded": 0}},
        "counts": {"visible": {"passed": 1, "failed": 0, "run": 1}},
        "trial": {"arm": "harness", "raw_pair": "now", "outcome": "pass"},
    }
    shown = slot.strip_outcomes(line)
    text = json.dumps(shown)
    for word in ('"pass"', '"fail"', '"flaky"', '"passed"', '"failed"', '"outcome"'):
        assert word not in text
    assert shown["tiers"]["visible"]["unscored"] == 0 and shown["trial"]["raw_pair"] == "now"


def _record(task: str, outcome: str, arm: str, *, blocked: int = 0) -> str:
    record: dict[str, Any] = {
        "suite": "control_visible",
        "task": task,
        "arm": "raw" if arm == "raw" else "harness",
        "trial": 0,
        "outcome": outcome,
        "cost": {"tokens": 10, "usd": "0.10", "basis": "list_price_estimate", "lower_bound": False},
        "wall_clock_s": 60.0,
        "control": {"no_gain_crossover": False},
    }
    if arm != "raw":
        record["gate"] = {"checks_run": 7, "artefacts_caught": 0, "caught_after_reviewer_passed": 0}
        record["review"] = {"reviews": 1, "failed": 0, "blocked": blocked}
    if arm == "skills_off":
        record["ablation"] = "skills=off"
    return json.dumps(record)


def _records(lines: list[str], reader: Any) -> list[Any]:  # noqa: ANN401
    return list(reader(lines))


def test_both_primaries_are_read_over_the_tasks_complete_in_all_three_arms() -> None:
    order = sorted(TASKS, key=id_digest)
    harness = [_record(t, "pass", "harness") for t in order]
    raw = [_record(t, "fail" if i < 6 else "pass", "raw") for i, t in enumerate(order)]
    # The skills-off arm misses its record of the last task: that task is left out of N.
    arm = [_record(t, "pass", "skills_off") for t in order[:-1]]
    text = analyse.analyse(
        analyse.read_harness(harness), analyse.read_raw(raw), analyse.read_arm(arm), TASKS
    )
    assert "N = 9 of 10" in text
    assert "| harness - bare Claude Code (raw)" in text and "+66.7 points" in text
    assert "supported: the harness raises the pass rate" in text
    assert "| harness - skills off" in text and "+0.0 points" in text
    assert "not resolved" in text
    assert "without a counted skills_off trial: missing 1" in text


def test_an_arm_record_without_the_skills_off_mark_is_refused() -> None:
    other = json.loads(_record("control.new.0", "pass", "skills_off"))
    other["ablation"] = "reviewers=off"
    with pytest.raises(analyse.AnalysisError):
        analyse.read_arm([json.dumps(other)])


def test_a_repeated_record_leaves_its_task_out_and_no_task_complete_is_no_verdict() -> None:
    task = TASKS[0]
    harness = analyse.read_harness([_record(task, "pass", "harness")] * 2)
    raw = analyse.read_raw([_record(task, "pass", "raw")])
    arm = analyse.read_arm([_record(task, "pass", "skills_off")])
    with pytest.raises(analyse.AnalysisError) as refused:
        analyse.analyse(harness, raw, arm, [task])
    assert refused.value.reason == "no_task_complete"


def test_an_entry_excluded_and_run_once_more_counts_its_once_more_record() -> None:
    task = TASKS[0]
    excluded = json.dumps(
        {"suite": "control_visible", "task": task, "arm": "raw", "trial": 0, "reason": "x: y"}
    )
    raw = analyse.read_raw([excluded, _record(task, "fail", "raw")])
    harness = analyse.read_harness([_record(task, "pass", "harness")])
    arm = analyse.read_arm([_record(task, "pass", "skills_off")])
    text = analyse.analyse(harness, raw, arm, [task])
    assert "N = 1 of 1" in text and "1/1 trials passed" in text


def test_a_reversed_reading_is_said_with_the_harness_trials_ended_blocked_for_a_person() -> None:
    order = sorted(TASKS, key=id_digest)
    harness = [
        _record(t, "fail", "harness", blocked=1 if i < 3 else 0) for i, t in enumerate(order)
    ]
    raw = [_record(t, "pass", "raw") for t in order]
    arm = [_record(t, "pass", "skills_off") for t in order]
    text = analyse.analyse(
        analyse.read_harness(harness), analyse.read_raw(raw), analyse.read_arm(arm), TASKS
    )
    said = "reversed: the other arm passes more (3 harness trials ended blocked for a person)"
    assert said in text
    assert "ended blocked for a person (a review blocked): 3 of 10." in text


def test_the_blocked_count_is_printed_where_the_reading_is_not_reversed() -> None:
    order = sorted(TASKS, key=id_digest)
    harness = [_record(t, "pass", "harness") for t in order]
    others = [_record(t, "pass", "raw") for t in order]
    arm = [_record(t, "pass", "skills_off") for t in order]
    text = analyse.analyse(
        analyse.read_harness(harness), analyse.read_raw(others), analyse.read_arm(arm), TASKS
    )
    assert "ended blocked for a person (a review blocked): 0 of 10." in text


def _slot_at(tmp_path: Path, *, last_launch: str, hard_stop: str) -> Any:  # noqa: ANN401
    """A slot of four places whose first unit is assembled, its raw pair deferred."""
    base = tmp_path / "slot"
    base.mkdir()
    runs = tmp_path / "0000.runs.json"
    runs.write_text(json.dumps({"format": 1, "trials": [{"entry": 0}]}))
    lines = [
        {
            "kind": "assembled",
            "place": 0,
            "arm": "harness",
            "runs": str(runs),
            "raw_pair": "at_cell_end",
        },
        {"kind": "assembled", "place": 1, "arm": "ablation", "runs": str(runs), "raw_pair": None},
    ]
    (base / "ledger.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    args = argparse.Namespace(
        base=base,
        store=tmp_path / "store",
        version="v",
        params=tmp_path / "h.json",
        params_sha256="0" * 64,
        arm_params=tmp_path / "a.json",
        run_root=tmp_path / "runs",
        target_from=tmp_path / "target",
        install=tmp_path / "install",
        prices="2026-10-16",
        part=(0, 1),
        tasks=2,
        tasks_limit=None,
        shakedown=False,
        hard_stop=hard_stop,
        last_launch=last_launch,
        min_free_gb=0.0,
        min_mem_gb=0.0,
        physgate="physgate",
    )
    return slot.Slot(args)


def test_a_slot_the_last_launch_ends_runs_its_deferred_raw_round_before_it_records_the_stop(
    tmp_path: Path,
) -> None:
    s = _slot_at(tmp_path, last_launch="2000-01-01T00:00:00Z", hard_stop="2999-01-01T00:00:00Z")
    calls: list[tuple[str, int | None, list[str]]] = []

    def call(what: str, place: int | None, argv: list[str]) -> tuple[int, dict[str, Any]]:
        calls.append((what, place, list(argv)))
        return 0, {"counts": {"visible": {"run": 1, "excluded": 0}}}

    s.call = call
    assert s.run() == 1
    assert [(w, p) for w, p, _ in calls] == [("raw", -1)]
    argv = calls[0][2]
    assert argv[argv.index("--runs") + 1] == str(s.base / "deferred.runs.json")
    assert argv[argv.index("--cell") + 1] == str(s.base / "round" / "visible.runs.json")
    assert json.loads((s.base / "deferred.runs.json").read_text())["trials"] == [{"entry": 0}]
    kinds = [x["kind"] for x in s.ledger.lines]
    assert kinds.index("last_launch_reached") < kinds.index("raw_ended") < kinds.index("stopped")
    assert s.ledger.lines[-1]["kind"] == "stopped"
    assert s.ledger.lines[-1]["because"] == "last_launch"
    # A start after it runs the deferred round no more: its raw pair has ended.
    calls.clear()
    assert s.run() == 1 and calls == []


def test_the_deferred_round_s_own_stop_is_the_one_recorded_after_the_last_launch(
    tmp_path: Path,
) -> None:
    s = _slot_at(tmp_path, last_launch="2000-01-01T00:00:00Z", hard_stop="2999-01-01T00:00:00Z")

    def call(what: str, place: int | None, argv: list[str]) -> tuple[int, dict[str, Any]]:
        return 1, {"refused_because": "raw_refused"}

    s.call = call
    assert s.run() == 1
    assert s.ledger.lines[-1]["kind"] == "stopped"
    assert s.ledger.lines[-1]["because"] == "raw_refused"
    assert any(x["kind"] == "last_launch_reached" for x in s.ledger.lines)


def test_a_slot_the_hard_stop_ends_runs_no_deferred_round(tmp_path: Path) -> None:
    s = _slot_at(tmp_path, last_launch="2999-01-01T00:00:00Z", hard_stop="2999-01-01T00:00:00Z")
    calls: list[str] = []

    def call(what: str, place: int | None, argv: list[str]) -> tuple[int, dict[str, Any]]:
        calls.append(what)
        raise slot.SlotStopError("hard_stop", f"{what} at place {place} was stopped")

    s.call = call
    assert s.run() == 1
    assert calls == ["harness"]
    assert s.ledger.lines[-1]["because"] == "hard_stop"
    assert not any(x["kind"] in ("last_launch_reached", "raw_started") for x in s.ledger.lines)
