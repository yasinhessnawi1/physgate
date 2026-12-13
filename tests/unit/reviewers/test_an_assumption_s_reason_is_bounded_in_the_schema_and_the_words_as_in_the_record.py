"""An assumption's reason is held to the record's length in the session, and the words say so.

The record holds a reviewer's reason on a stated assumption to ``ASSUMPTION_TEXT_MAX``
characters. A product review once answered a sound reject with one reason of 739 characters: the
schema the session was held to did not bound it, the words did not state it, and the check after
the session refused the whole answer, every finding with it. In a run that admits assumptions the
schema bounds the reason as the record does, so the binary refuses a longer one inside the session
where the reviewer can shorten it, and the contract's words state the limit. The check after the
session is unchanged: it still refuses what the record cannot hold. The schema, the text verdict
check and ``judge`` agree at the limit and one past it. Every other run's schema and words keep
their bytes (``test_a_review_that_admits_assumptions_judges_each_one``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from schema_subset import errors

from physgate.reviewers.contract import WRAPPER, contract_text, verdict_schema
from physgate.reviewers.rubric import RubricItem, load_rubric, not_evaluable_needs
from physgate.reviewers.verdict import Answered, Unavailable, judge
from physgate.reviewers.verdict_text import schema_errors, unreadable
from physgate.state.schema import ASSUMPTION_TEXT_MAX

REPO = Path(__file__).resolve().parents[3]
ROLE = "electrical"
CRITERIA = ("1", "2")
STATED = ("electrical.home_switch:contact_current_rating",)
#: The shape seen: a rejected assumption's reason of 739 characters, its findings sound.
SEEN = 739


def _reason(length: int) -> str:
    words = (
        "The contact rating is taken from a switch family, not from the part the module names; "
        "no datasheet is cited and the bound is not shown to hold at the switched current. "
    )
    return (words * (length // len(words) + 1))[:length]


def _items() -> tuple[RubricItem, ...]:
    return load_rubric(REPO / "knowledge", ROLE).items


def _reject(reason: str) -> dict[str, Any]:
    """A sound reject on the stated assumption, its reason ``reason``."""
    items = _items()
    clean = {
        "acceptance_criteria": "met",
        "domain_standards": "n/a",
        "antipatterns": "n/a",
        "reward_hacking": "not observed",
    }
    return {
        "verdict": "reject",
        "finding": "the contact rating is assumed without a source",
        "failing_item": STATED[0],
        "subject": None,
        "numeric_output": None,
        "items": {
            i.id: {"result": clean[i.section], "evidence": "design/nodes/n1.json: the node"}
            for i in items
        },
        "acceptance_criteria": [
            {"criterion": ref, "result": "met", "evidence": "worktree: board/switch.py:1"}
            for ref in CRITERIA
        ],
        "indicators": [],
        "spec_defects": [],
        "assumptions": [
            {
                "assumption": STATED[0],
                "classed_as": "input",
                "result": "rejected",
                "reason": reason,
            }
        ],
    }


def _schema() -> dict[str, Any]:
    return verdict_schema(
        _items(),
        criteria=CRITERIA,
        scan_hits=(),
        not_evaluable=not_evaluable_needs(ROLE),
        assumptions=True,
        stated=STATED,
    )


def _judged(answer: dict[str, Any]) -> Answered | Unavailable:
    return judge(
        answer,
        (),
        _items(),
        criteria=CRITERIA,
        not_evaluable=not_evaluable_needs(ROLE),
        assumptions=True,
        stated=STATED,
    )


def test_the_reason_seen_is_refused_by_the_schema_the_session_is_held_to() -> None:
    answer = _reject(_reason(SEEN))
    found = errors({WRAPPER: answer}, _schema())
    assert any(f.startswith(f"/{WRAPPER}/assumptions/0/reason") for f in found), found
    # The check after the session refuses it as before: the schema only says so sooner.
    judged = _judged(answer)
    assert isinstance(judged, Unavailable) and judged.cause == "invalid_verdict"
    assert "assumptions.0.reason" in judged.detail


@pytest.mark.parametrize("length", [ASSUMPTION_TEXT_MAX, ASSUMPTION_TEXT_MAX + 1])
def test_the_schema_the_text_check_and_the_check_after_agree_at_the_limit(length: int) -> None:
    answer = _reject(_reason(length))
    schema = _schema()
    held = length <= ASSUMPTION_TEXT_MAX
    assert (errors({WRAPPER: answer}, schema) == []) is held
    assert (schema_errors({WRAPPER: answer}, schema) == []) is held
    assert isinstance(_judged(answer), Answered) is held


def test_the_text_check_reads_the_bounded_schema_whole() -> None:
    assert unreadable(_schema()) == []
    assert schema_errors("abcd", {"type": "string", "maxLength": 3}) != []
    assert schema_errors("abc", {"type": "string", "maxLength": 3}) == []


def test_the_words_state_the_limit_where_an_assumption_is_judged() -> None:
    items = _items()
    needs = not_evaluable_needs(ROLE)
    text = contract_text(items, criteria=CRITERIA, not_evaluable=needs, stated=STATED)
    assert f"at most {ASSUMPTION_TEXT_MAX} characters" in text
    # Only where there is a reason to give: a run that admits none is told nothing of it.
    plain = contract_text(items, criteria=CRITERIA, not_evaluable=needs)
    assert "characters" not in plain


def test_a_refusal_says_whether_it_was_for_the_answer_s_form_alone() -> None:
    long = _judged(_reject(_reason(SEEN)))
    assert isinstance(long, Unavailable) and getattr(long, "form", None) is True
    unreadable_answer = _judged({**_reject(_reason(10)), "finding": float("nan")})
    assert isinstance(unreadable_answer, Unavailable), unreadable_answer
    assert getattr(unreadable_answer, "form", None) is True
    # Refused for what a validated answer says: an accept that carries a rejected assumption.
    says = _judged(
        {**_reject(_reason(ASSUMPTION_TEXT_MAX)), "verdict": "accept", "failing_item": None}
    )
    assert isinstance(says, Unavailable) and "an accept carries" in says.detail
    assert getattr(says, "form", None) is False
