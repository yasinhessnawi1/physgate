"""At level 5 a reviewer may not block: a missing input is assumed and judged, accept or reject.

Its rubric carries one section, set by code before the first required section, saying so; every
other byte is the promoted rubric's. A ``blocked`` verdict is refused for its form, so the run's
repair resume asks the same session for an accept or a reject. At level 4 nothing changes.
"""

from __future__ import annotations

from pathlib import Path

import pytest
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


def test_each_refused_blocked_verdict_is_counted_on_the_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_a_run_that_names_a_repair_resume_repairs_a_refused_review_once import (
        SHORT,
        _config,
        _review,
    )

    import physgate.reviewers.claude as claude
    from physgate.orchestrator.exceptions import ReviewUnavailableError
    from physgate.orchestrator.protocols import ReviewResult
    from physgate.oslayer.probe import Present
    from physgate.reviewers.verdict import LEVEL5_REFUSAL

    present = Present(mechanism="seatbelt", claude_version="2.1.301")
    config = _config(
        review_repair_resumes=3, autonomy="level5", queue_decisions="act", os_layer=present
    )
    real = claude.judge
    calls: list[int] = []

    def blocked_twice(*args: object, **kwargs: object) -> object:
        calls.append(1)
        if len(calls) <= 2:
            return Unavailable(cause="invalid_verdict", detail=LEVEL5_REFUSAL, form=True)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(claude, "judge", blocked_twice)
    result, spawns = _review(tmp_path / "answered", monkeypatch, config, [SHORT] * 3)
    assert isinstance(result, ReviewResult), result
    assert result.blocked_refused == 2 and len(spawns) == 3
    # Every resume spent on blocked: no verdict, the refusals counted on the error.
    calls.clear()
    monkeypatch.setattr(
        claude,
        "judge",
        lambda *a, **k: Unavailable(cause="invalid_verdict", detail=LEVEL5_REFUSAL, form=True),
    )
    none, _ = _review(tmp_path / "none", monkeypatch, config, [SHORT] * 4)
    assert isinstance(none, ReviewUnavailableError), none
    assert none.blocked_refused == 4
