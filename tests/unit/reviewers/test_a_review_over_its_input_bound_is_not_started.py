"""A review whose required reading is over the run's bound is not started, and spends nothing.

Under the run parameter ``review_input_bound`` (estimated tokens), the packet is built and
measured as always; where its estimate is over the bound no session is spawned, and the review
ends with no verdict, its cause ``input_over_bound`` and its reading's size on it. A review
that would outgrow its context for hours ends at once, in a way the decision rules already
handle. Without the parameter every review is started as before.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from knowledge_fixture import write_fixture
from packet_fixture import ISSUED, SPEC, artefact_of, make_attempt, stream
from rubric_fixture import PLACEHOLDER

import physgate.reviewers.claude as claude
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.dispatch import Installed
from physgate.orchestrator.exceptions import ReviewUnavailableError
from physgate.orchestrator.protocols import IssuedSpec
from physgate.orchestrator.run_config import RunBounds
from physgate.oslayer.session_temp import make_session_temp
from physgate.reviewers.claude import ClaudeReviewer, ReviewerSetup
from physgate.reviewers.rubric import Rubric, parse_rubric


class _SpawnedError(Exception):
    """The review reached its spawn."""


def _review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bound: int | None
) -> ReviewUnavailableError | None:
    """Review an attempt under ``bound``; the error it ends with, or ``None`` if it spawned."""
    monkeypatch.setattr(claude, "binary_version", lambda binary: "2.1.301")
    temps = tmp_path / "session-temps"
    monkeypatch.setattr(claude, "make_session_temp", lambda: make_session_temp(str(temps)))
    attempt = make_attempt(tmp_path, stream())
    library = tmp_path / "harness"
    write_fixture(library, ("cross", "control"))
    digest = hashlib.sha256(ISSUED.encode()).hexdigest()
    artefact = artefact_of(attempt).model_copy(
        update={
            "base_commit": attempt.spec_commit,
            "issued_spec": IssuedSpec(commit=attempt.spec_commit, path=SPEC, sha256=digest),
            "repository": str(attempt.worktree),
        }
    )

    def spawn(self: object, *a: Any, **kw: Any) -> Any:  # noqa: ANN401
        raise _SpawnedError

    installed = Installed(settings="s", config="c", spawn_args=(), spawn_env={})
    monkeypatch.setattr(ClaudeReviewer, "_install", lambda self, packet, sdir, temp: installed)
    monkeypatch.setattr(ClaudeReviewer, "_spawn", spawn)
    rubric = Rubric(
        role="control",
        text=PLACEHOLDER,
        sha256=hashlib.sha256(PLACEHOLDER.encode()).hexdigest(),
        items=parse_rubric(PLACEHOLDER),
    )
    (tmp_path / "reviews").mkdir()
    setup = ReviewerSetup(
        run_id="run-1",
        models={"control": "claude-sonnet-5"},
        claude_version="2.1.301",
        bounds=RunBounds(
            binary_max_retries=0,
            session_wall_clock_s=60.0,
            session_max_turns=20,
            infra_retry_delays_s=(),
        ),
        effort="high",
        max_output_tokens=64000,
        token_ceiling=100_000,
        review_root=tmp_path / "reviews",
        repo=None,
        install_bin=tmp_path / "install" / "bin" / "x",
        binary="claude",
        base_url=None,
        credential=Credential(mode="api_key", secret="not-a-key"),
        library=library,
        review_input_bound=bound,
    )
    reviewer = ClaudeReviewer(role="control", setup=setup, rubric=rubric)
    try:
        reviewer.review(artefact)
    except _SpawnedError:
        return None
    except ReviewUnavailableError as exc:
        return exc
    pytest.fail("the review neither spawned nor ended")


def test_over_the_bound_no_session_is_started_and_nothing_is_spent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ended = _review(tmp_path, monkeypatch, bound=1)
    assert ended is not None, "the review was started over its bound"
    assert ended.cause == "input_over_bound"
    assert ended.usage == () and ended.session_id is None
    assert ended.reading_size is not None and ended.reading_size.estimated_tokens > 1
    assert "over the run's bound of 1" in str(ended)


def test_without_the_parameter_or_within_the_bound_the_review_is_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _review(tmp_path / "unbounded", monkeypatch, bound=None) is None
    assert _review(tmp_path / "bounded", monkeypatch, bound=10_000_000) is None
