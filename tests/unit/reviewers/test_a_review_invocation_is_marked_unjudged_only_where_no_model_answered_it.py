"""The reviewer marks an invocation whose limits are not to be judged, only on three conditions.

It ended for the machine, no model answered it, and it left no policy limits. A connection that
drops before the binary fetched the limits leaves exactly that. An invocation a model answered,
one that left limits, one whose stream something else wrote to and one whose stop was not
confirmed carry no mark, so the run holds them to its limits as before.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_a_review_session_on_the_new_pin_records_the_conditions_it_ran_under import (
    FIRST,
    SECOND,
    _review,
)
from test_the_reviewer_judges_an_unissued_revision_by_the_one_line_contract import MODEL

import physgate.reviewers.claude as claude
from physgate.orchestrator.exceptions import ReviewUnavailableError
from physgate.orchestrator.managed import SessionManaged
from physgate.reviewers.transcript import SYNTHETIC_MODEL

UNREAD = FIRST.model_copy(update={"observed_traffic": None})


def _dropped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    seen: SessionManaged = FIRST,
    answered: frozenset[str] = frozenset({SYNTHETIC_MODEL}),
    tampered: str | None = None,
    end: tuple[str, str] = ("infrastructure", "the session ended with api_error"),
) -> SessionManaged:
    stated = claude.ClaudeReviewer._stated

    def ends(self: claude.ClaudeReviewer, packet: Any) -> tuple[str, ...] | None:  # noqa: ANN401
        # The shared rig answers every invocation; this end is set over it once the review runs.
        stream = SimpleNamespace(
            result={"type": "result", "is_error": True},
            usage=(),
            answered=set(answered),
            tampered=tampered,
        )
        monkeypatch.setattr(claude, "unavailable_end", lambda *a, **k: end)
        monkeypatch.setattr(claude, "read_captured", lambda *a, **k: stream)
        return stated(self, packet)

    monkeypatch.setattr(claude.ClaudeReviewer, "_stated", ends)
    (out,) = _review(tmp_path, monkeypatch, [{}], [seen], repairs=0)
    assert isinstance(out, ReviewUnavailableError), out
    (managed,) = out.managed
    return managed


def test_an_invocation_the_machine_ended_before_any_answer_and_without_limits_is_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    managed = _dropped(tmp_path, monkeypatch)
    assert managed.limits_unjudged is not None
    assert "before any model answered it" in managed.limits_unjudged
    # The rest of what it saw is carried as it was read.
    assert managed.model_copy(update={"limits_unjudged": None}) == FIRST


@pytest.mark.parametrize(
    "given",
    [
        {"answered": frozenset({MODEL})},
        {"answered": frozenset({MODEL, SYNTHETIC_MODEL})},
        {"seen": SECOND},
        {"seen": UNREAD},
        {"tampered": "a line after the result"},
        {"end": ("no_verdict", "the session ran out of turns before a verdict")},
    ],
    ids=["answered", "answered-then-dropped", "limits", "stop", "tampered", "not-the-machine"],
)
def test_an_invocation_without_every_condition_is_not_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, given: dict[str, Any]
) -> None:
    managed = _dropped(tmp_path, monkeypatch, **given)
    assert managed == given.get("seen", FIRST)
    assert "limits_unjudged" not in json.loads(managed.model_dump_json())
