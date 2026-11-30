"""A drawing is released only by an approve in the run's queue, bound to its record's bytes.

One function answers, from the queue alone: the items file, which only an orchestrator writes,
and the decisions file. A file beside the drawing that says it is released is a copy a session
could have written, so it is never the authority: what it says is held to the queue, and one
that names an item the queue does not hold, or other bytes, is a mismatch and never a release.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from loop_fakes import FakeDispatcher, Rig, plan

from physgate.orchestrator.queue import (
    DECISIONS_NAME,
    QUEUE_NAME,
    DrawingBound,
    PersonDecision,
    QueueItem,
    QueueResolution,
    ReleaseClaim,
    ShownItem,
    raise_drawing_release,
    read_queue,
    record_decision,
    released,
)

SHA = "3f" * 32
AGAIN = "a7" * 32
BOUND = DrawingBound(
    part="plate",
    record="plate.drawing.json",
    record_sha256=SHA,
    geometry_hash="sha256:" + "5c" * 32,
)
MADE_AGAIN = BOUND.model_copy(update={"record_sha256": AGAIN})


@pytest.fixture
def run(tmp_path: Path) -> Path:
    """A run that is over, with nothing in its queue."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    loop = Rig(run_dir, dispatcher=FakeDispatcher(trajectories=run_dir / "sessions")).open()
    loop.start(plan("s1"))
    assert loop.run().kind == "done"
    loop.close()
    return run_dir


def _decide(run: Path, item: QueueItem, verb: str, note: str | None = None) -> QueueResolution:
    return record_decision(
        run,
        item.item_id,
        person=PersonDecision(verb=verb, note=note),  # type: ignore[arg-type]
        resolved_by="yasin",
        shown=ShownItem(item_sha256=read_queue(run).digests[item.item_id], trajectories=()),
    )


def _forge(run: Path, item: QueueItem, **fields: str) -> None:
    """A decision line no decision function wrote, in the writer's form, appended as a file is."""
    line = QueueResolution.model_validate(
        {"item_id": item.item_id, "ts": "2026-11-30T12:00:00.000000Z", "resolved_by": "x"} | fields
    )
    with (run / DECISIONS_NAME).open("ab") as handle:
        handle.write(line.model_dump_json().encode() + b"\n")


def test_with_no_item_nothing_is_released_and_a_file_that_says_so_is_a_mismatch(run: Path) -> None:
    state = released(run, "plate", SHA)
    assert (state.standing, state.released, state.sign_off) == ("no_item", False, None)
    forged = ReleaseClaim(item_id="run-1-DRAWING-plate-" + SHA[:16], record_sha256=SHA)
    claimed = released(run, "plate", SHA, claimed=forged)
    assert (claimed.standing, claimed.released) == ("mismatch", False)


def test_an_open_item_releases_nothing(run: Path) -> None:
    item = raise_drawing_release(run, BOUND)
    state = released(run, "plate", SHA)
    assert (state.standing, state.released) == ("open", False)
    assert state.sign_off is not None and state.sign_off.item_id == item.item_id
    claim = ReleaseClaim(item_id=item.item_id, record_sha256=SHA)
    assert released(run, "plate", SHA, claimed=claim).standing == "open"


def test_an_approve_bound_to_the_item_releases_exactly_that_record(run: Path) -> None:
    item = raise_drawing_release(run, BOUND)
    record = _decide(run, item, "approve")
    state = released(run, "plate", SHA)
    assert (state.standing, state.released) == ("released", True)
    assert state.sign_off is not None and state.sign_off.decision is not None
    assert state.sign_off.item_sha256 == record.shown_sha256
    assert state.sign_off.decision.resolved_by == "yasin"
    # No other bytes, and no other part, are released by it.
    assert released(run, "plate", AGAIN).standing == "stale_item"
    assert released(run, "bracket", SHA).standing == "no_item"


def test_a_reject_releases_nothing(run: Path) -> None:
    item = raise_drawing_release(run, BOUND)
    _decide(run, item, "reject", "the hole spacing is not dimensioned")
    state = released(run, "plate", SHA)
    assert (state.standing, state.released) == ("rejected", False)
    claim = ReleaseClaim(item_id=item.item_id, record_sha256=SHA)
    assert released(run, "plate", SHA, claimed=claim).standing == "rejected"


def test_an_approve_of_an_older_record_does_not_release_the_drawing_made_again(run: Path) -> None:
    old = raise_drawing_release(run, BOUND)
    _decide(run, old, "approve")
    state = released(run, "plate", AGAIN)
    assert (state.standing, state.released, state.sign_off) == ("stale_item", False, None)
    assert "made again" in state.why
    # A file carried over from the old drawing names the old item: a mismatch.
    carried = ReleaseClaim(item_id=old.item_id, record_sha256=SHA)
    assert released(run, "plate", AGAIN, claimed=carried).standing == "mismatch"
    # Its own item, once listed, is open; the old approve is still only the old bytes'.
    new = raise_drawing_release(run, MADE_AGAIN)
    assert released(run, "plate", AGAIN).standing == "open"
    assert released(run, "plate", SHA).released
    _decide(run, new, "approve")
    assert released(run, "plate", AGAIN).released


@pytest.mark.parametrize(
    "claim",
    [
        ReleaseClaim(item_id="run-1-DRAWING-plate-" + "0" * 16, record_sha256=SHA),
        ReleaseClaim(item_id="run-1-DRAWING-plate-" + SHA[:16], record_sha256=AGAIN),
        ReleaseClaim(item_id="another-run-DRAWING-plate-" + SHA[:16], record_sha256=SHA),
    ],
    ids=["another item", "another digest", "another run's item"],
)
def test_a_file_that_names_another_item_or_digest_is_a_mismatch_even_where_the_queue_approves(
    run: Path, claim: ReleaseClaim
) -> None:
    item = raise_drawing_release(run, BOUND)
    _decide(run, item, "approve")
    assert released(run, "plate", SHA).released
    state = released(run, "plate", SHA, claimed=claim)
    assert (state.standing, state.released) == ("mismatch", False)
    true_claim = ReleaseClaim(item_id=item.item_id, record_sha256=SHA)
    assert released(run, "plate", SHA, claimed=true_claim).released


def test_a_decision_line_not_bound_to_the_item_s_own_line_releases_nothing(run: Path) -> None:
    first = raise_drawing_release(run, BOUND)
    second = raise_drawing_release(run, MADE_AGAIN)
    # Free text that says approve, and an approve that names another line's digest: lines the
    # decision function refuses, appended as a writer of the file could.
    _forge(run, first, decision="approve")
    _forge(
        run,
        second,
        decision="approve",
        verb="approve",
        shown_sha256=read_queue(run).digests[first.item_id],
    )
    assert released(run, "plate", SHA).standing == "not_bound"
    assert released(run, "plate", AGAIN).standing == "not_bound"
    assert not released(run, "plate", SHA).released
    assert not released(run, "plate", AGAIN).released


def test_asking_writes_nothing(run: Path) -> None:
    item = raise_drawing_release(run, BOUND)
    _decide(run, item, "approve")
    names = sorted(p.name for p in run.iterdir())
    before = {n: (run / n).read_bytes() for n in (QUEUE_NAME, DECISIONS_NAME, "writes.jsonl")}
    released(run, "plate", SHA, claimed=ReleaseClaim(item_id=item.item_id, record_sha256=SHA))
    released(run, "plate", AGAIN)
    assert sorted(p.name for p in run.iterdir()) == names
    assert {n: (run / n).read_bytes() for n in before} == before
