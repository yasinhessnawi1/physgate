"""A plan's review records the conditions its own sessions ran under, never an earlier round's.

One design reviewer reviews every round of a plan. An attempt's review starts with an empty list
of what its invocations saw; a plan's review went on with the round before's, so its record held
sessions that were not its own.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from plan_fixture import REVIEWER, under_review
from test_a_design_review_call_on_the_decomposition_model_is_refused import _design

from physgate.orchestrator.managed import SessionManaged
from physgate.reviewers.claude import ClaudeReviewer


def _saw(drift: str) -> SessionManaged:
    return SessionManaged(observed_traffic=None, managed_drift=drift, policy_limits_sha256=None)


def test_a_second_round_s_review_holds_none_of_the_first_round_s_sessions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = iter((("round 1", "round 1 resumed"), ("round 2",)))

    def in_session(self: ClaudeReviewer, *_: Any, **__: Any) -> tuple[SessionManaged, ...]:
        # As each invocation's end does, and then what the result is given of them.
        for one in next(ran):
            self._seen.append(_saw(one))
        return tuple(self._seen)

    monkeypatch.setattr(ClaudeReviewer, "_require_binary", lambda self: None)
    monkeypatch.setattr(ClaudeReviewer, "_in_session", in_session)
    reviewer = _design(tmp_path, REVIEWER)
    first: Any = reviewer.review_plan(under_review(tmp_path / "one"))
    second: Any = reviewer.review_plan(under_review(tmp_path / "two"))
    assert [one.managed_drift for one in first] == ["round 1", "round 1 resumed"]
    assert [one.managed_drift for one in second] == ["round 2"]
