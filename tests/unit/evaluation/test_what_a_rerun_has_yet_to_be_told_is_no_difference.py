"""Where a person or a resume comes between two runs' steps, only whole steps of both are compared.

What the loop does next after a person's decision depends on when it was given, and a resume takes
an attempt again from its checkpoint. Logs here are the lines the comparison reads and no more.
"""

from __future__ import annotations

from typing import Any

import pytest

from physgate.evaluation.observe.sequence import (
    decisions,
    parted_before_stop,
    same_beside_stops,
    settled_steps,
)

Line = dict[str, Any]


def log(*lines: Line, run_id: str = "run-a") -> list[Line]:
    return [{"seq": i, "run_id": run_id, **line} for i, line in enumerate(lines)]


def gate(subtask: str, attempt: int = 1, verdict: str = "pass") -> Line:
    result = {"verdict": verdict, "failing_check": None if verdict == "pass" else "magnitude"}
    return {"kind": "gate_ran", "subtask_id": subtask, "attempt": attempt, "result": result}


def review(subtask: str, attempt: int = 1, verdict: str = "pass") -> Line:
    at = {"subtask_id": subtask, "attempt": attempt}
    return {"kind": "review_ran", **at, "result": {"verdict": verdict}}


def merged(subtask: str, attempt: int = 1) -> Line:
    return {"kind": "merged", "subtask_id": subtask, "attempt": attempt}


def whole(subtask: str, attempt: int = 1) -> tuple[Line, ...]:
    return gate(subtask, attempt), review(subtask, attempt), merged(subtask, attempt)


def blocked(subtask: str) -> tuple[Line, ...]:
    """An attempt whose review was blocked, sent to a person."""
    decision = {"answer": "yes", "confidence": 1.0, "backend_id": "rules", "basis": "forced"}
    asked = {"kind": "escalation_decided", "subtask_id": subtask, "attempt": 1}
    return (
        gate(subtask),
        review(subtask, verdict="blocked"),
        {**asked, "decision": decision},
        {"kind": "escalated", "subtask_id": subtask, "item_id": "run-a-item"},
    )


DECIDED: Line = {"kind": "decision_taken", "subtask_id": "s1"}
HALT: Line = {"kind": "halted", "reason": "usage_limit"}


def raises(kind: str, subtask: str) -> Line:
    item = {"item_id": "run-a-SIGNOFF", "module": "m"}
    at = {"subtask_id": subtask, "attempt": 1}
    return (
        {"kind": kind, **at, "raised": [item]}
        if kind == "sign_offs_raised"
        else {"kind": kind, **at, "raised": item, "found": "merge"}
    )


def resumed(subtask: str, point: str) -> Line:
    return {"kind": "resumed", "subtask_id": subtask, "attempt": 1, "point": point}


def test_a_rerun_still_waiting_for_a_person_goes_on_elsewhere_and_that_is_no_difference() -> None:
    told = log(*blocked("s1"), DECIDED, merged("s1"), *whole("s2"))
    waits = log(*blocked("s1"), *whole("s2"))
    for recorded, rerun in ((told, waits), (waits, told)):
        assert parted_before_stop(recorded, rerun)[0] is None


def test_a_module_that_came_out_otherwise_after_a_person_s_decision_is_found() -> None:
    told = log(*blocked("s1"), DECIDED, merged("s1"), *whole("s2"))
    waits = log(*blocked("s1"), *blocked("s2"))
    parted, compared = parted_before_stop(told, waits)
    assert parted is not None
    assert (parted.subtask_id, parted.field, parted.recorded, parted.rerun) == (
        "s2",
        "verdict",
        '"pass"',
        '"blocked"',
    )
    at = parted.index
    assert decisions(told)[at]["step"] == "review" and decisions(told)[at]["subtask_id"] == "s2"
    assert parted.seq == decisions(told)[at]["seq"]
    assert compared == len(blocked("s1")) + 2


def test_an_order_is_a_difference_where_no_person_decided_anything() -> None:
    """One attempt at a time: the order is the plan's, as the comparison of whole runs has it."""
    parted, _ = parted_before_stop(log(*whole("s1"), *whole("s2")), log(*whole("s2"), *whole("s1")))
    assert parted is not None and (parted.index, parted.field) == (0, "subtask_id")


@pytest.mark.parametrize("longer", ["recorded", "rerun"])
def test_a_step_only_one_of_the_two_holds_is_no_difference(longer: str) -> None:
    one, two = log(*whole("s1")), log(*whole("s1"), *whole("s2"))
    recorded, rerun = (two, one) if longer == "recorded" else (one, two)
    assert parted_before_stop(recorded, rerun) == (None, 3)


@pytest.mark.parametrize(
    ("point", "first", "places"),
    [
        ("resolve", "fail", [2, 3, 4]),
        ("verify_reading", "fail", [2, 3, 4]),
        ("diff", "pass", [0, 3, 4]),
    ],
)
def test_an_attempt_a_resume_took_again_counts_as_it_came_out_then(
    point: str, first: str, places: list[int]
) -> None:
    """At the diff nothing is taken again, and what the attempt had decided stands."""
    again = (review("s1"), merged("s1")) if point == "diff" else whole("s1")
    lines = log(gate("s1", verdict=first), HALT, resumed("s1", point), *again)
    steps = decisions(lines)
    kept = settled_steps(lines, ended=True)
    assert [s["step"] for _, s in kept] == ["gate", "review", "merged"]
    assert [steps[i]["seq"] for i, _ in kept] == [p if point == "diff" else p + 1 for p in places]
    assert same_beside_stops(log(*whole("s1")), lines) is True
    assert parted_before_stop(log(*whole("s1")), lines)[0] is None


def test_an_open_attempt_is_left_out_and_one_sent_to_a_person_is_not() -> None:
    recorded = log(*whole("s1"), *whole("s2"))
    still_open = log(*whole("s1"), gate("s2", verdict="fail"), HALT)
    assert parted_before_stop(recorded, still_open)[0] is None
    ended = log(*whole("s1"), *blocked("s2"), HALT)
    parted, _ = parted_before_stop(recorded, ended)
    assert parted is not None and parted.rerun == '"blocked"'


def test_a_sign_off_raised_again_after_a_halt_is_no_difference() -> None:
    recorded = log(*whole("s1"), raises("sign_offs_raised", "s1"), *whole("s2"))
    lost = log(*whole("s1"), HALT, raises("sign_off_raised_again", "s1"), *whole("s2"))
    assert parted_before_stop(recorded, lost)[0] is None
    parted = parted_before_stop(recorded, log(*whole("s1"), *whole("s2")))[0]
    assert parted is not None and (parted.field, parted.recorded) == ("step", '"sign_offs_raised"')


def test_two_runs_that_never_stopped_are_not_said_to_part_by_a_stop() -> None:
    assert same_beside_stops(log(*whole("s1")), log(*whole("s1"))) is None
    incident = {"kind": "incident", "subtask_id": "s1", "cause": "held_out_read"}
    assert same_beside_stops(log(*whole("s1")), log(*whole("s1"), incident)) is True
    assert same_beside_stops(log(*whole("s1")), log(gate("s1", verdict="fail"), HALT)) is False


def test_the_run_s_own_id_is_taken_from_an_item_s_id_and_from_nothing_else() -> None:
    lines = log(
        {
            **raises("sign_offs_raised", "x-run-a-s1"),
            "raised": [{"item_id": "run-a-SIGNOFF", "module": "run-ab"}],
        }
    )
    ((_, step),) = settled_steps(lines, ended=True)
    assert step["raised"] == [{"item_id": "<run>-SIGNOFF", "module": "run-ab"}]
    assert step["subtask_id"] == "x-run-a-s1"
