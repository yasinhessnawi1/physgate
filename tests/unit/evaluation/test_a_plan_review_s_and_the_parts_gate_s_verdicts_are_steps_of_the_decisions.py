"""The verdict on the plan and the verdict on the declared parts are steps of a run's decisions.

A rerun on a real model is judged on the sequence of decisions. The sequence named the gate's and
the reviewer's verdict on an attempt and left out the two verdicts given before any attempt, so
where those only observe, a rerun in which one came out the other way was called reproduced.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

TESTS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TESTS / "unit" / "orchestrator"))

import design_review_rig as rig  # noqa: E402

from physgate.evaluation.observe.rerun import compare_runs  # noqa: E402
from physgate.evaluation.observe.sequence import decisions  # noqa: E402

#: Every recorded log the tests keep, with the digest of its decisions as they were read before
#: the two verdicts were steps: every other step of an older log reads as it did.
RECORDED = {
    path: digest
    for path, digest in json.loads(
        (Path(__file__).parent / "decisions_of_the_recorded_logs.json").read_text()
    ).items()
}
NEW = ("plan_review", "parts_gate")


def _log(path: str) -> list[dict[str, Any]]:
    return [json.loads(raw) for raw in (TESTS / path).read_text().splitlines()]


def _steps(found: list[dict[str, Any]], *names: str) -> list[dict[str, Any]]:
    return [one for one in found if one["step"] in names]


@pytest.mark.parametrize("path", RECORDED)
def test_every_other_step_of_a_recorded_log_reads_as_before(path: str) -> None:
    kept = [one for one in decisions(_log(path)) if one["step"] not in NEW]
    assert kept, "the log has no decision"
    assert hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest() == RECORDED[path]


def test_the_parts_gate_s_verdict_of_a_recorded_log_is_one_step() -> None:
    log = _log("unit/manual/assembly_fixture/events.jsonl")
    (line,) = [one for one in log if one["kind"] == "parts_gate_ran"]
    expected = {"step": "parts_gate", "verdict": "pass", "failing_check": None, "seq": line["seq"]}
    assert _steps(decisions(log), "parts_gate") == [expected]


def test_a_parts_gate_that_came_out_the_other_way_is_another_sequence() -> None:
    log = _log("unit/manual/assembly_fixture/events.jsonl")
    other = copy.deepcopy(log)
    (line,) = [one for one in other if one["kind"] == "parts_gate_ran"]
    line["result"].update(verdict="fail", failing_check="magnitude")
    found = [(s["verdict"], s["failing_check"]) for s in _steps(decisions(other), "parts_gate")]
    assert found == [("fail", "magnitude")]
    assert decisions(other) != decisions(log)


def test_a_parts_gate_that_was_off_gave_no_verdict_and_is_no_step() -> None:
    log = _log("unit/manual/assembly_fixture/events.jsonl")
    (line,) = [one for one in log if one["kind"] == "parts_gate_ran"]
    line["result"] = None
    assert _steps(decisions(log), "parts_gate") == []


@pytest.mark.parametrize("verdict", ["pass", "fail", "blocked"])
def test_the_plan_review_s_verdict_is_a_step(tmp_path: Path, verdict: str) -> None:
    run = rig.started(
        tmp_path, "observe", review=lambda where: rig.reviewed(where, result=rig.result(verdict))
    )
    (line,) = [one for one in rig.lines(run) if one["kind"] == "design_review_ran"]
    assert _steps(decisions(rig.lines(run)), "plan_review") == [
        {"step": "plan_review", "verdict": verdict, "seq": line["seq"]}
    ]


def test_a_plan_review_that_reached_no_verdict_is_a_step_that_says_so(tmp_path: Path) -> None:
    unavailable = {
        "cause": "reading_incomplete",
        "detail": "a required file was not read in full",
        "session_id": rig.REVIEW_SESSION,
        "reviewer_model": rig.REVIEWER,
    }
    run = rig.started(
        tmp_path, "observe", review=lambda where: rig.reviewed(where, unavailable=unavailable)
    )
    found = [step["verdict"] for step in _steps(decisions(rig.lines(run)), "plan_review")]
    assert found == [None]


def test_a_real_run_s_rerun_whose_plan_review_came_out_the_other_way_is_not_reproduced(
    tmp_path: Path,
) -> None:
    """Both runs are held on their plan and end there, so nothing but the verdict differs."""

    def held(name: str, verdict: str) -> Path:
        root = tmp_path / name
        root.mkdir()
        return rig.started(
            root,
            "on",
            review=lambda where: rig.reviewed(where, result=rig.result(verdict)),
            endpoint="default",
            claude_version="2.1.301",  # one whose request defaults are recorded for the model
        )

    first, same, other = held("a", "fail"), held("b", "fail"), held("c", "blocked")
    assert compare_runs(first, same).reproduced
    parted = compare_runs(first, other)
    assert parted.level == "decisions" and not parted.reproduced
    assert parted.decisions is not None
    assert (parted.decisions.field, parted.decisions.recorded, parted.decisions.rerun) == (
        "verdict",
        '"fail"',
        '"blocked"',
    )
