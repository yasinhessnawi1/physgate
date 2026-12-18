"""A review the run's input bound ended is a no-verdict line, never retried, with nothing spent.

The reviewer refuses a packet over ``review_input_bound`` before any session runs
(``input_over_bound``). The loop records it as any review with no verdict for the review's own
reasons: one ``review_unavailable`` line, not retried, its reading's size on it, no token line,
and the attempt goes to a person. A run's bound reaches its reviewers; without one none is set.
"""

from __future__ import annotations

from pathlib import Path

from loop_fakes import FakeReviewer, Rig, plan
from orch_helpers import make_config

from physgate.orchestrator.events import ReviewUnavailable, TokensUsed, read_events
from physgate.orchestrator.exceptions import ReviewUnavailableError
from physgate.orchestrator.protocols import ReadingSize
from physgate.reviewers.claude import ReviewerSetup

SIZE = ReadingSize(
    transcript=3_000_000,
    earlier=0,
    diff=10_000,
    knowledge=20_000,
    rest=5_000,
    total=3_035_000,
    sessions=2,
    estimated_tokens=867_143,
)


def test_the_loop_records_it_once_unretried_and_unspent(tmp_path: Path) -> None:
    over = ReviewUnavailableError(
        "over the bound", cause="input_over_bound", reviewer_model="claude-opus-5-5",
        reading_size=SIZE,
    )  # fmt: skip
    rig = Rig(tmp_path, reviewer=FakeReviewer(unavailable={1: over}))
    loop = rig.open()
    loop.record.start(plan("s1"))
    loop.close()
    loop = rig.open()
    try:
        step = loop.run()
    finally:
        loop.close()
    events = read_events(tmp_path / "events.jsonl")
    (line,) = [e for e in events if isinstance(e, ReviewUnavailable)]
    assert (line.cause, line.retry, line.reading_size) == ("input_over_bound", False, SIZE)
    assert not any(isinstance(e, TokensUsed) and e.attribution.startswith("reviewer:")
                   for e in events)  # fmt: skip
    assert len(rig.reviewer.seen) == 1
    assert step.kind != "halted"


def _setup(**overrides: object) -> ReviewerSetup:
    from physgate.orchestrator.credentials import Credential

    return ReviewerSetup.of_run(
        make_config(**overrides),
        review_root=Path("/nonexistent/reviews"),
        repo=Path("/nonexistent/repo"),
        install_bin=Path("/nonexistent/bin"),
        binary="claude",
        base_url=None,
        credential=Credential("api_key", "not-a-key"),
        library=Path("/nonexistent/harness"),
    )


def test_a_run_s_bound_reaches_its_reviewers_and_none_is_set_by_default() -> None:
    assert _setup().review_input_bound is None
    assert _setup(review_input_bound=600_000).review_input_bound == 600_000


def test_a_run_s_reading_of_earlier_sessions_reaches_its_reviewers() -> None:
    assert _setup().review_earlier_sessions is None
    assert _setup(review_earlier_sessions="markers").review_earlier_sessions == "markers"
