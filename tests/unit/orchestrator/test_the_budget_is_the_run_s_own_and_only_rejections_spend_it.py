"""The repair budget stops at the run's own; infrastructure failures never spend from it.

Five for a run started now, three for a run whose first line names none (ARCH-030).
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from physgate.orchestrator.budget import (
    ATTEMPT_LIMIT,
    BUDGET_BEFORE_RECORDED,
    REPAIR_BUDGET,
    SessionEnd,
    after_rejection,
    attempt_limit,
    classify_session_end,
    infra_retry_delay,
    require_within_budget,
)
from physgate.orchestrator.exceptions import RepairBudgetExhaustedError


@pytest.mark.parametrize(("budget", "made"), [(3, [1, 2, 3]), (5, [1, 2, 3, 4, 5])])
def test_the_run_s_budget_of_rejections_and_the_subtask_escalates_with_no_attempt_past_it(
    budget: int, made: list[int]
) -> None:
    attempts = [1]
    while (following := after_rejection(attempts[-1], budget=budget)) is not None:
        attempts.append(following)
    assert attempts == made
    with pytest.raises(RepairBudgetExhaustedError):
        require_within_budget(budget + 1, budget=budget)
    with pytest.raises(RepairBudgetExhaustedError):
        after_rejection(budget + 1, budget=budget)
    with pytest.raises(RepairBudgetExhaustedError):
        require_within_budget(0, budget=budget)


def test_a_run_started_now_has_five_attempts_and_its_one_fix_is_the_sixth() -> None:
    assert REPAIR_BUDGET == 5
    assert attempt_limit(REPAIR_BUDGET) == 6
    # The schemas hold the largest budget a run may name and its one fix.
    assert ATTEMPT_LIMIT == attempt_limit(10) == 11
    # A run whose first line names no budget ran under three, and its one fix was the fourth.
    assert BUDGET_BEFORE_RECORDED == 3
    assert attempt_limit(BUDGET_BEFORE_RECORDED) == 4


# The binary's result objects as measured on 2.1.272 against the scripted endpoint.
COMPLETED = {"subtype": "success", "is_error": False, "terminal_reason": "completed"}
MAX_TURNS = {"subtype": "error_max_turns", "is_error": True, "terminal_reason": "max_turns"}
OVERLOADED = {
    "subtype": "success",
    "is_error": True,
    "terminal_reason": "api_error",
    "api_error_status": 529,
}
INTERRUPTED = {"subtype": "error_during_execution", "is_error": True}

CASES: list[tuple[str, dict[str, object] | None, int | None, bool, SessionEnd]] = [
    ("a clean finish", COMPLETED, 0, False, SessionEnd(outcome="completed", cause=None)),
    (
        "a hit turn limit",
        MAX_TURNS,
        1,
        False,
        SessionEnd(outcome="infrastructure", cause="turn_limit"),
    ),
    ("an HTTP 529", OVERLOADED, 1, False, SessionEnd(outcome="infrastructure", cause="api_error")),
    (
        "stopped at the wall clock",
        COMPLETED,
        0,
        True,
        SessionEnd(outcome="infrastructure", cause="wall_clock"),
    ),
    ("killed, no result", None, -9, False, SessionEnd(outcome="infrastructure", cause="no_result")),
    (
        "interrupted",
        INTERRUPTED,
        0,
        False,
        SessionEnd(outcome="infrastructure", cause="unexpected_exit"),
    ),
    (
        "completed but a non-zero exit",
        COMPLETED,
        1,
        False,
        SessionEnd(outcome="infrastructure", cause="unexpected_exit"),
    ),
]


@pytest.mark.parametrize(
    ("result", "exit_code", "wall_clock", "expected"),
    [case[1:] for case in CASES],
    ids=[case[0] for case in CASES],
)
def test_how_a_session_ended_is_read_from_is_error_and_terminal_reason(
    result: dict[str, object] | None, exit_code: int | None, wall_clock: bool, expected: SessionEnd
) -> None:
    got = classify_session_end(result, exit_code=exit_code, stopped_at_wall_clock=wall_clock)
    assert got == expected


def test_a_success_subtype_with_an_error_is_never_a_completed_session() -> None:
    measured = {"subtype": "success", "is_error": True, "terminal_reason": "api_error"}
    assert classify_session_end(measured, exit_code=1, stopped_at_wall_clock=False).outcome == (
        "infrastructure"
    )


def test_an_infrastructure_outcome_always_carries_its_cause() -> None:
    with pytest.raises(ValidationError):
        SessionEnd(outcome="infrastructure", cause=None)
    with pytest.raises(ValidationError):
        SessionEnd(outcome="completed", cause="api_error")


def test_the_infrastructure_schedule_is_the_run_parameter_and_then_stops() -> None:
    assert [infra_retry_delay((60.0, 300.0), n) for n in range(4)] == [60.0, 300.0, None, None]
    assert infra_retry_delay((), 0) is None
    assert infra_retry_delay((60.0,), -1) is None


@pytest.mark.parametrize(
    ("status", "cause"),
    [
        (401, "credential_refused"),
        (403, "credential_refused"),
        (500, "api_error"),
        (None, "api_error"),
    ],
)
def test_a_refused_credential_is_its_own_cause(status: int | None, cause: str) -> None:
    # Measured on 2.1.272 against a local endpoint answering 401: this result, exit 1.
    measured = {
        "subtype": "success",
        "is_error": True,
        "terminal_reason": "api_error",
        "api_error_status": status,
        "result": "Failed to authenticate. API Error: 401 invalid token",
    }
    got = classify_session_end(measured, exit_code=1, stopped_at_wall_clock=False)
    assert got == SessionEnd(outcome="infrastructure", cause=cause)  # type: ignore[arg-type]


def test_a_session_whose_required_sandbox_would_not_start_is_its_own_cause() -> None:
    # Measured on 2.1.301 on Linux without bubblewrap, sandbox required: exit 1, no request.
    measured = {
        "type": "result",
        "subtype": "error_during_execution",
        "is_error": True,
        "num_turns": 0,
        "errors": [
            "Sandbox required but unavailable: sandbox is enabled but dependencies are "
            "missing: bubblewrap (bwrap) not installed, socat not installed"
        ],
    }
    got = classify_session_end(measured, exit_code=1, stopped_at_wall_clock=False)
    assert got == SessionEnd(outcome="infrastructure", cause="sandbox_unavailable")
    other = {**measured, "errors": ["something else went wrong"]}
    assert classify_session_end(other, exit_code=1, stopped_at_wall_clock=False).cause == (
        "unexpected_exit"
    )
