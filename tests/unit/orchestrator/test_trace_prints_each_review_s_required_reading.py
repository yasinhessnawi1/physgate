"""``physgate trace`` prints how much each review was required to read, by its session.

The review's packet measures its required reading (bytes by kind, the transcript's sessions and
an estimate in tokens) and the review's line carries it, a verdict's and a review with none
alike. The trace reads it from the log, so the next round can report each review's input beside
how the review ended.
"""

from __future__ import annotations

from pathlib import Path

from loop_fakes import FakeReviewer, Rig, plan

from physgate.evaluation.observe.trace import read_traces
from physgate.orchestrator.events import ReviewRan, ReviewUnavailable, read_events
from physgate.orchestrator.exceptions import ReviewUnavailableError
from physgate.orchestrator.protocols import ReadingSize, ReviewResult

SIZE = ReadingSize(
    transcript=7_000,
    earlier=0,
    diff=2_000,
    knowledge=700,
    rest=300,
    total=10_000,
    sessions=2,
    estimated_tokens=2_858,
)


class _Measured(FakeReviewer):
    def review(self, artefact: object) -> ReviewResult:  # type: ignore[override]
        n = len(self.seen) + 1
        if n == 1:
            self.seen.append(artefact)  # type: ignore[arg-type]
            raise ReviewUnavailableError(
                "no verdict", cause="no_verdict", session_id="rev-1", reading_size=SIZE
            )
        result = super().review(artefact)  # type: ignore[arg-type]
        return result.model_copy(update={"reading_size": SIZE})


def test_each_review_s_line_carries_its_reading_and_the_trace_prints_it(tmp_path: Path) -> None:
    rig = Rig(tmp_path, reviewer=_Measured())
    loop = rig.open()
    loop.record.start(plan("s1"))
    loop.close()
    loop = rig.open()
    try:
        loop.run()
    finally:
        loop.close()
    events = read_events(tmp_path / "events.jsonl")
    (unavailable,) = [e for e in events if isinstance(e, ReviewUnavailable)]
    assert unavailable.reading_size == SIZE
    ran = [e for e in events if isinstance(e, ReviewRan)]
    assert all(e.result.reading_size == SIZE for e in ran)
    traced = read_traces(tmp_path).review_reading
    assert traced["rev-1"] == SIZE
    assert all(traced[e.result.session_id] == SIZE for e in ran)
