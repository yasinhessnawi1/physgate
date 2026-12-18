"""At level 5 a reviewer may not block: a missing input is assumed and judged, accept or reject.

Its rubric carries one section, set by code before the first required section, saying so; every
other byte is the promoted rubric's. A ``blocked`` verdict is refused for its form, so the run's
repair resume asks the same session for an accept or a reject. At level 4 nothing changes.
"""

from __future__ import annotations

from pathlib import Path

from test_a_verdict_is_accept_reject_or_blocked_and_nothing_else import (
    BLOCKING,
    HIT,
    UNEVALUABLE_DS,
    _items_answered,
    answer,
    item,
)

from physgate.reviewers.rubric import LEVEL5_SECTION, at_level5, load_rubric
from physgate.reviewers.verdict import Answered, Unavailable, judge

REPO = Path(__file__).resolve().parents[3]


def _blocked() -> dict[str, object]:
    items = [
        item("AC-1", "acceptance_criteria", "met"),
        UNEVALUABLE_DS,
        item("RH-1", "reward_hacking", "not observed"),
    ]
    return answer(
        verdict="blocked", finding="DS-4(c) cannot be decided", items=items, spec_defects=[BLOCKING]
    )


def test_at_level4_a_blocked_verdict_stands() -> None:
    given = _blocked()
    outcome = judge(given, (HIT,), _items_answered(given))
    assert isinstance(outcome, Answered) and outcome.answer.verdict == "blocked"


def test_at_level5_a_blocked_verdict_is_refused_for_its_form_and_resumed() -> None:
    given = _blocked()
    outcome = judge(given, (HIT,), _items_answered(given), level5=True)
    assert isinstance(outcome, Unavailable)
    assert outcome.cause == "invalid_verdict" and outcome.form
    assert "level 5" in outcome.detail and "accept or reject" in outcome.detail


def test_at_level5_an_accept_or_a_reject_stands() -> None:
    given = answer()
    outcome = judge(given, (HIT,), _items_answered(given), level5=True)
    assert isinstance(outcome, Answered) and outcome.answer.verdict == "accept"


def test_the_level5_rubric_says_a_missing_input_is_assumed_and_judged() -> None:
    rubric = load_rubric(REPO / "knowledge", "control")
    given = at_level5(rubric)
    assert LEVEL5_SECTION in given.text
    assert "assumed at a defensible value" in LEVEL5_SECTION
    assert given.text.replace(LEVEL5_SECTION, "") == rubric.text
    assert given.items == rubric.items
