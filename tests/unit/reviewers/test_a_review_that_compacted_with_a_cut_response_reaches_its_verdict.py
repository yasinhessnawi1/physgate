"""A review that compacted and holds a cut response reaches its verdict, its account settled.

Two review sessions of a whole design run gave no verdict for their account alone: one compacted
once and ended in an API error, the other compacted three times and completed. Each also held a
response the binary cut short. The review's end now reads the totals as every session's end
does (``accounting.reconcile``): the cut response counted where the totals count it, the rest
the compactions' calls, at any end. The figures are the two sessions' totals, the lines made up
to sum to them (``account_shapes``).

A repair resume after an invocation that compacted and had no result: that invocation had no
totals to read its boundary's call from, so the resumed one's totals, the whole session's, count
it, once.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

import pytest
from account_shapes import (
    ONE_CALL,
    ONE_CUT_LINE,
    ONE_LINES,
    ONE_TOTALS,
    THREE_CALLS,
    THREE_CUT_LINE,
    THREE_LINES,
    THREE_TOTALS,
    _plus,
    _result,
)
from test_a_reviewer_that_compacts_carries_on_to_a_verdict import (
    COMPLETED,
    INVALID,
    VALID,
    _lines,
    _setup,
    _verdict,
    boundary,
)
from test_the_reviewer_judges_an_unissued_revision_by_the_one_line_contract import (
    MODEL,
    REPO,
    ROLE,
)

import physgate.reviewers.claude as claude
from physgate.orchestrator.dispatch import Installed
from physgate.orchestrator.exceptions import ReviewUnavailableError, UnreconciledError
from physgate.orchestrator.protocols import MessageUsage, ReviewResult, Usage
from physgate.reviewers.claude import ClaudeReviewer
from physgate.reviewers.rubric import load_rubric


def _review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    sessions: list[tuple[list[dict[str, Any]], dict[str, Any] | None, tuple[MessageUsage, ...]]],
    *,
    repairs: int = 0,
    mismatch: Literal["halt", "record"] = "halt",
    tampered: str | None = None,
) -> ReviewResult | ReviewUnavailableError:
    """A review whose invocations' boundaries, results and lines are scripted in order."""
    setup = replace(_setup(tmp_path, "on", repairs), accounting_mismatch=mismatch)
    read = tmp_path / "rs" / "review" / "read"
    read.mkdir(parents=True)
    packet = SimpleNamespace(read_root=str(read), indicators=(), sha256=lambda: "0" * 64)
    spawned: list[Path] = []

    def spawn(self: object, *args: object, **kwargs: Any) -> tuple[Path, int, bool]:  # noqa: ANN401
        events, _, _ = sessions[len(spawned)]
        path = tmp_path / f"stream-{len(spawned)}.jsonl"
        path.write_text(_lines(*events))
        spawned.append(path)
        return path, 0, False

    def captured(path: Path, data: bytes | None = None) -> object:
        _, result, usage = sessions[spawned.index(path)]
        return SimpleNamespace(result=result, usage=usage, answered={MODEL}, tampered=tampered)

    def shown() -> int:
        return sum(
            1
            for events, _, _ in sessions[: len(spawned)]
            for e in events
            if e.get("subtype") == "compact_boundary"
        )

    monkeypatch.setattr(claude, "binary_version", lambda binary: "2.1.301")
    monkeypatch.setattr(claude, "review_dir", lambda root, sid: tmp_path / "rs" / "review")
    monkeypatch.setattr(ClaudeReviewer, "_prepare", lambda self, review, a, sid: packet)
    monkeypatch.setattr(
        ClaudeReviewer,
        "_install",
        lambda *_a: Installed(settings="s", config="c", spawn_args=(), spawn_env={}),
    )
    monkeypatch.setattr(ClaudeReviewer, "_spawn", spawn)
    monkeypatch.setattr(claude, "review_prompt", lambda *a, **k: "p")
    monkeypatch.setattr(claude, "remove_secrets", lambda *a: None)
    monkeypatch.setattr(claude, "redact", lambda *a: None)
    monkeypatch.setattr(claude, "read_captured", captured)
    monkeypatch.setattr(claude, "read_in_full", lambda *a: True)
    monkeypatch.setattr(claude, "write_key_helper", lambda state, key, place: None)
    monkeypatch.setattr(claude, "compactions_seen", lambda *a: shown())
    reviewer = ClaudeReviewer(role=ROLE, setup=setup, rubric=load_rubric(REPO / "knowledge", ROLE))
    try:
        return reviewer.review(SimpleNamespace())  # type: ignore[arg-type]
    except ReviewUnavailableError as exc:
        return exc


def _with_totals(answer: dict[str, Any], totals: Usage, terminal: str) -> dict[str, Any]:
    return {**_verdict(answer), **_result(totals, terminal=terminal)}


@pytest.mark.parametrize(
    ("totals", "lines", "cut", "call", "sizes", "terminal"),
    [
        pytest.param(
            ONE_TOTALS, ONE_LINES, ONE_CUT_LINE, ONE_CALL, (988_451,), "api_error", id="one"
        ),
        pytest.param(
            THREE_TOTALS,
            THREE_LINES,
            THREE_CUT_LINE,
            THREE_CALLS,
            (942_153, 1_078_589, 1_014_551),
            "completed",
            id="three",
        ),
    ],
)
def test_the_review_reaches_its_verdict_with_its_account_settled(  # noqa: PLR0913
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    totals: Usage,
    lines: list[MessageUsage],
    cut: MessageUsage,
    call: Usage,
    sizes: tuple[int, ...],
    terminal: str,
) -> None:
    result = _with_totals(VALID, totals, terminal)
    # A verdict is read from a completed end; the API error's figures are held the same way.
    result = {**result, "is_error": False, "terminal_reason": "completed"}
    events = [*(boundary(size) for size in sizes), COMPLETED]
    reviewed = _review(tmp_path, monkeypatch, [(events, result, (*lines, cut))])
    assert isinstance(reviewed, ReviewResult), reviewed
    by_id = {m.message_id: m for m in reviewed.usage}
    assert by_id["msg_cut"].in_binary_totals
    assert by_id["compaction-1"].usage == call
    assert _plus(*(m.usage for m in reviewed.usage if m.counted)) == totals


def test_a_boundary_of_an_invocation_with_no_result_is_counted_once_by_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tuple(ONE_LINES[:10])
    resumed = tuple(ONE_LINES[10:])
    totals = _plus(*(m.usage for m in ONE_LINES), ONE_CALL, ONE_CALL)
    sessions: list[tuple[list[dict[str, Any]], dict[str, Any] | None, tuple[MessageUsage, ...]]]
    sessions = [
        # A refused answer with no totals: its boundary's call is in no figure yet.
        ([boundary(988_451), COMPLETED], {**_verdict(INVALID), "modelUsage": {}}, first),
        ([boundary(988_451), COMPLETED], _with_totals(VALID, totals, "completed"), resumed),
    ]
    reviewed = _review(tmp_path, monkeypatch, sessions, repairs=1)
    assert isinstance(reviewed, ReviewResult), reviewed
    calls = [m for m in reviewed.usage if m.compaction]
    assert len(calls) == 1
    assert calls[0].usage == _plus(ONE_CALL, ONE_CALL)
    assert _plus(*(m.usage for m in reviewed.usage if m.counted)) == totals


def _past_the_bound() -> tuple[list[dict[str, Any]], dict[str, Any], tuple[MessageUsage, ...]]:
    # Two calls' worth past one boundary: no reading explains it.
    totals = _plus(*(m.usage for m in ONE_LINES), ONE_CALL, ONE_CALL)
    return (
        [boundary(988_451), COMPLETED],
        _with_totals(VALID, totals, "completed"),
        tuple(ONE_LINES),
    )


def test_under_halt_an_unreconciled_review_raises_its_figures_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(UnreconciledError) as caught:
        _review(tmp_path, monkeypatch, [_past_the_bound()])
    account = caught.value.account
    assert account.attribution == f"reviewer:{account.session_id}"
    assert account.seal_sha256 is not None and account.pre_tokens == (988_451,)
    assert account.settling() == _plus(ONE_CALL, ONE_CALL)


def test_under_record_an_unreconciled_review_keeps_its_verdict_and_carries_its_figures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reviewed = _review(tmp_path, monkeypatch, [_past_the_bound()], mismatch="record")
    assert isinstance(reviewed, ReviewResult), reviewed
    assert reviewed.verdict == "pass"
    assert reviewed.unreconciled is not None
    assert reviewed.unreconciled.settling() == _plus(ONE_CALL, ONE_CALL)
    assert not any(m.compaction for m in reviewed.usage)


def test_a_tampered_stream_wins_over_its_unreconciled_account_under_halt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A stream something else wrote is no account at all: the review ends as a tampered one's
    # does, never as an unreconciled account a person may resolve.
    ended = _review(tmp_path, monkeypatch, [_past_the_bound()], tampered="a line after its result")
    assert isinstance(ended, ReviewUnavailableError), ended
    assert ended.cause == "infrastructure"
    assert "not the runtime's alone" in str(ended)
