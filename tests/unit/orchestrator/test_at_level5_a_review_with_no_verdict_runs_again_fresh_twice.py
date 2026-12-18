"""At level 5 a review with no verdict is run again fresh, twice, before the attempt is rejected.

The level 5 ladder: a review that comes to no verdict for the reviewer's own reasons has its
repair resumes (the run's ``review_repair_resumes``, inside the reviewer); then the review runs
again fresh, at most twice, each try ending on a ``review_unavailable`` line marked ``fresh``; if
there is still no verdict, the attempt goes to its item and the rule counts it rejected, cause
``no_verdict``, and the next attempt follows. A kill between tries leaves the count on the log.
At level 4 nothing changes: the first review with no verdict goes to a person, as before.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from loop_fakes import FakeDispatcher, FakeReviewer, KilledError, Rig, plan
from sizing_restart_rig import layer

from physgate.orchestrator.autonomy import decide_open_items
from physgate.orchestrator.events import (
    LEVEL5_FRESH_REVIEWS,
    ReviewUnavailable,
    RuleApplied,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, ReviewUnavailableError
from physgate.orchestrator.replay import replay
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")


def _none(n: int) -> ReviewUnavailableError:
    return ReviewUnavailableError(
        "the verdict was refused (after 3 repair resumes)",
        cause="invalid_verdict",
        session_id=f"rev-{n}",
        reviewer_model="claude-opus-5-5",
    )


def _rig(tmp_path: Path, reviewer: FakeReviewer, *, level5: bool = True) -> Rig:
    overrides: dict[str, object] = {"os_layer": PRESENT}
    if level5:
        overrides |= {"autonomy": "level5", "queue_decisions": "act"}
    return Rig(
        tmp_path,
        reviewer=reviewer,
        dispatcher=FakeDispatcher(trajectories=tmp_path / "sessions"),
        config_overrides=overrides,
    )


def _run(rig: Rig) -> None:
    loop = rig.open()
    loop.start(plan("s1"))
    layer(loop)
    loop.run()
    loop.close()


def _unavailable(tmp_path: Path) -> list[ReviewUnavailable]:
    return [e for e in read_events(tmp_path / "events.jsonl") if isinstance(e, ReviewUnavailable)]


def test_two_fresh_reviews_then_the_rule_rejects_the_attempt_with_no_verdict(
    tmp_path: Path,
) -> None:
    reviewer = FakeReviewer(unavailable={n: _none(n) for n in (1, 2, 3)})
    rig = _rig(tmp_path, reviewer)
    _run(rig)
    assert len(reviewer.seen) == 1 + LEVEL5_FRESH_REVIEWS
    assert [u.fresh for u in _unavailable(tmp_path)] == [True, True, None]
    loop = rig.open()
    (item,) = loop.queue.open_items()
    assert item.source == "review_unavailable"

    def emit(fields: dict[str, object]) -> RuleApplied:
        line = RuleApplied.model_validate({**loop.record.envelope(), **fields})
        loop.record.emit(line)
        return line

    (applied,) = decide_open_items(tmp_path, loop.state, emit)
    assert applied.rule == "no_verdict_rejected"
    loop.close()
    loop = rig.open()
    layer(loop)
    loop.resume()
    loop.close()
    events = read_events(tmp_path / "events.jsonl")
    state = replay(events)
    first = state.subtasks["s1"].attempts[0]
    assert first.unavailable_final is not None
    assert len(state.subtasks["s1"].attempts) >= 2, "the next attempt follows"
    assert any(isinstance(e, RuleApplied) and e.rule == "no_verdict_rejected" for e in events)


def test_a_fresh_review_that_gives_a_verdict_ends_the_ladder(tmp_path: Path) -> None:
    reviewer = FakeReviewer(unavailable={1: _none(1)})
    rig = _rig(tmp_path, reviewer)
    _run(rig)
    assert len(reviewer.seen) == 2
    assert [u.fresh for u in _unavailable(tmp_path)] == [True]
    loop = rig.open()
    assert loop.queue.open_items() == []
    assert loop.state.subtasks["s1"].status == "done"
    loop.close()


def test_a_kill_between_tries_keeps_the_ladder_s_count(tmp_path: Path) -> None:
    reviewer = FakeReviewer(unavailable={n: _none(n) for n in (1, 3, 4)}, kill_on=2)
    rig = _rig(tmp_path, reviewer)
    with pytest.raises(KilledError):
        _run(rig)
    assert [u.fresh for u in _unavailable(tmp_path)] == [True]
    loop = rig.open()
    layer(loop)
    loop.resume()
    loop.close()
    # One fresh try before the kill, one after it: then the ladder is spent.
    assert [u.fresh for u in _unavailable(tmp_path)] == [True, True, None]


def test_at_level4_the_first_review_with_no_verdict_goes_to_a_person(tmp_path: Path) -> None:
    reviewer = FakeReviewer(unavailable={1: _none(1)})
    rig = _rig(tmp_path, reviewer, level5=False)
    _run(rig)
    assert len(reviewer.seen) == 1
    (line,) = _unavailable(tmp_path)
    assert line.fresh is None and "fresh" not in line.model_dump_json()


def test_replay_refuses_a_fresh_review_at_level4_or_past_the_ladder(tmp_path: Path) -> None:
    reviewer = FakeReviewer(unavailable={n: _none(n) for n in (1, 2, 3)})
    _run(_rig(tmp_path / "five", reviewer))
    raw = (tmp_path / "five" / "events.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in raw]
    final = next(
        n for n, r in enumerate(rows) if r["kind"] == "review_unavailable" and "fresh" not in r
    )
    # A third fresh try is past the ladder.
    forged = [*raw[:final], json.dumps({**rows[final], "fresh": True}), *raw[final + 1 :]]
    path = tmp_path / "forged.jsonl"
    path.write_text("\n".join(forged[: final + 1]) + "\n")
    with pytest.raises(CorruptEventLogError):
        replay(read_events(path))
