"""Repair instructions: attempt 1 the finding, each later one but the last plus check and number.

The last attempt the run's budget allows is not repaired: five for a run started now, three for
a run whose first line names none.
"""

from __future__ import annotations

import re

import pytest
from orch_helpers import gate_records

from physgate.orchestrator.budget import BUDGET_BEFORE_RECORDED, REPAIR_BUDGET
from physgate.orchestrator.exceptions import RepairBudgetExhaustedError
from physgate.orchestrator.protocols import GateResult, NumericOutput, QuantityRef, ReviewResult
from physgate.orchestrator.repair import Finding, repair_instruction

GATE = Finding.from_gate(
    GateResult(
        verdict="fail",
        mode="on",
        finding="the power budget does not balance",
        failing_check="power",
        numeric_output=NumericOutput(value=-1.25, unit="W"),
        quantities=(QuantityRef(node_id="power.budget", name="margin", value=-1.25, unit="W"),),
        checks=gate_records("on", "power"),
        catalogue_sha256="c" * 64,
    )
)
REVIEW = Finding.from_review(
    ReviewResult(
        verdict="fail",
        finding="the loop gain was changed without saying why",
        reviewer_model="claude-opus-5-5",
        session_id="rev-1",
        usage=(),
    )
)


def test_the_first_rejection_returns_the_finding_and_nothing_more() -> None:
    text = repair_instruction(1, GATE, budget=BUDGET_BEFORE_RECORDED)
    assert "the power budget does not balance" in text
    assert "the physics gate" in text
    assert "Failing check" not in text
    assert "-1.25 W" not in text
    assert "Attempt 1 of 3 " in text
    assert "2 attempts remain" in text


def test_the_second_rejection_adds_the_failing_check_and_its_number_with_unit() -> None:
    text = repair_instruction(2, GATE, budget=BUDGET_BEFORE_RECORDED)
    assert "Finding: the power budget does not balance" in text
    assert "Failing check: power" in text
    assert "Computed value: -1.25 W" in text
    assert "Quantity: power.budget margin = -1.25 W" in text
    assert "1 attempt remains" in text


def test_a_reviewers_rejection_says_there_was_no_check() -> None:
    text = repair_instruction(2, REVIEW, budget=REPAIR_BUDGET)
    assert "the reviewer" in text
    assert "Failing check: none named" in text
    assert "Computed value: none" in text


@pytest.mark.parametrize("attempt", [3, 4, 0])
def test_the_last_attempt_is_escalated_and_never_repaired(attempt: int) -> None:
    with pytest.raises(RepairBudgetExhaustedError):
        repair_instruction(attempt, GATE, budget=BUDGET_BEFORE_RECORDED)


# --- the ladder under five, the budget a run records now ----------------------------------------


def test_under_five_the_first_rejection_returns_the_finding_and_nothing_more() -> None:
    text = repair_instruction(1, GATE, budget=REPAIR_BUDGET)
    assert "Attempt 1 of 5 was rejected by the physics gate." in text
    assert "Finding: the power budget does not balance" in text
    assert "Failing check" not in text
    assert "Computed value" not in text
    assert "4 attempts remain" in text


@pytest.mark.parametrize(
    ("attempt", "left"),
    [(2, "3 attempts remain"), (3, "2 attempts remain"), (4, "1 attempt remains")],
)
def test_under_five_rejections_two_to_four_each_return_the_check_and_its_number(
    attempt: int, left: str
) -> None:
    text = repair_instruction(attempt, GATE, budget=REPAIR_BUDGET)
    assert f"Attempt {attempt} of 5 was rejected by the physics gate." in text
    assert "Finding: the power budget does not balance" in text
    assert "Failing check: power" in text
    assert "Computed value: -1.25 W" in text
    assert "Quantity: power.budget margin = -1.25 W" in text
    assert left in text


@pytest.mark.parametrize("attempt", [5, 6, 0])
def test_under_five_the_fifth_attempt_is_escalated_and_never_repaired(attempt: int) -> None:
    with pytest.raises(RepairBudgetExhaustedError):
        repair_instruction(attempt, GATE, budget=REPAIR_BUDGET)


def test_the_same_finding_always_gives_the_same_words() -> None:
    for budget in (BUDGET_BEFORE_RECORDED, REPAIR_BUDGET):
        assert repair_instruction(2, GATE, budget=budget) == repair_instruction(
            2, GATE, budget=budget
        )


PROCESS_WORDS = re.compile(
    r"spec_[A-Z][0-9]|\bD-[A-Z0-9]+-[0-9]|\bRQ-|\bM-[0-9]{1,3}\b|\bV-[0-9]|\.docs",
    re.IGNORECASE,
)


@pytest.mark.parametrize("source", ["gate", "review", "write_scope", "proposal", "reading"])
def test_what_an_agent_reads_carries_reasons_not_process_identifiers(source: str) -> None:
    finding = Finding(source=source, text="a reason")  # type: ignore[arg-type]
    for attempt in range(1, REPAIR_BUDGET):
        assert not PROCESS_WORDS.search(repair_instruction(attempt, finding, budget=REPAIR_BUDGET))
