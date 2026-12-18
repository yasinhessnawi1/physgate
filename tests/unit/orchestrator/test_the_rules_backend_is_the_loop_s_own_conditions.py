"""The default binding answers yes exactly where the loop already sends a subtask to a person.

ARCH-131's ``rules`` binding is the loop's own conditions through the interface, at
confidence 1.0: the last rejection the run's repair budget allows (ARCH-030), a blocked
review and a review with no verdict. Anywhere else it answers no. Through the interface it
therefore never routes by its answer or by the floor, only where the route is forced,
which is what makes the queue the same as before the interface existed. The budget is the
run's own, as the state carries it: five for a run started now, three for one whose first
line names none.
"""

from __future__ import annotations

from typing import get_args

import pytest
from escalation_states import ended

from physgate.orchestrator.budget import BUDGET_BEFORE_RECORDED, MAX_REPAIR_BUDGET, REPAIR_BUDGET
from physgate.orchestrator.escalation import (
    TO_THE_QUEUE,
    RulesBackend,
    bind,
)
from physgate.orchestrator.escalation_state import AttemptEnd

#: Each budget a state can carry: the one a run records now, and none (three).
BUDGETS: list[int | None] = [REPAIR_BUDGET, None]

CASES = [
    (end, attempt, budget)
    for budget in BUDGETS
    for end in get_args(AttemptEnd)
    for attempt in range(1, (budget or BUDGET_BEFORE_RECORDED) + 1)
]


def expected(end: str, attempt: int, budget: int | None) -> str:
    """ARCH-030 and the two review outcomes with no verdict to act on, spelled out here."""
    if end == "rejected":
        return "yes" if attempt == (5 if budget == 5 else 3) else "no"
    return "yes"


@pytest.mark.parametrize(("end", "attempt", "budget"), CASES)
def test_rules_answers_yes_exactly_where_the_loop_has_nothing_else_to_do(
    end: AttemptEnd, attempt: int, budget: int | None
) -> None:
    answered = RulesBackend().decide(TO_THE_QUEUE, ended(end, attempt, budget))
    assert answered.answer == expected(end, attempt, budget)
    assert answered.confidence == 1.0


@pytest.mark.parametrize(("end", "attempt", "budget"), CASES)
def test_through_the_interface_rules_routes_only_where_the_route_is_forced(
    end: AttemptEnd, attempt: int, budget: int | None
) -> None:
    decision = bind("rules").decide(TO_THE_QUEUE, ended(end, attempt, budget))
    assert decision.backend_id == "rules"
    assert decision.backend_version == "rules/1"
    assert decision.basis in ("forced", None)
    assert decision.routed is (expected(end, attempt, budget) == "yes")
    assert decision.forced is decision.routed


def test_the_budget_the_rules_read_is_five_and_three_where_a_run_records_none() -> None:
    assert REPAIR_BUDGET == 5
    assert [expected("rejected", a, 5) for a in range(1, 6)] == ["no"] * 4 + ["yes"]
    assert [expected("rejected", a, None) for a in (1, 2, 3)] == ["no", "no", "yes"]
    # A run at five is not escalated by a third rejection, as a run at three is.
    assert RulesBackend().decide(TO_THE_QUEUE, ended("rejected", 3, 5)).answer == "no"
    assert RulesBackend().decide(TO_THE_QUEUE, ended("rejected", 3)).answer == "yes"


def test_a_state_carries_the_budget_only_where_the_run_records_one() -> None:
    assert ended("rejected", 1, 5).model_dump(mode="json")["repair_budget"] == 5
    assert "repair_budget" not in ended("rejected", 1).model_dump(mode="json")
    assert ended("rejected", 1).budget == BUDGET_BEFORE_RECORDED
    # Only a budget a run may name may be carried (one to ten); none reads as three.
    for refused in (0, MAX_REPAIR_BUDGET + 1):
        with pytest.raises(ValueError, match="repair_budget"):
            ended("rejected", 1, refused)
