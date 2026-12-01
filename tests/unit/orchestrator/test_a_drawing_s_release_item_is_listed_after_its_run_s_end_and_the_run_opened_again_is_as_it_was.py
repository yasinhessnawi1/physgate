"""A drawing's release item is listed after its run's end, and the run opened again is as it was.

The item is raised by a command, never by the run, into the run's own queue: named in the run's
write account before it is written, listed and decided through the functions every item is, and
decided by approve or reject alone, bound to its line's digest (ARCH-133). It is listed only in
a run that is over, so no run that can still go on finds a line it did not write.

A run opened again after the item was listed, and after it was decided, ends where it ended: no
incident, no halt, nothing dispatched. A run that acts on decisions takes the decision as one
that records only; a run that only records takes nothing, as it never did.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan

from physgate.orchestrator.events import (
    DecisionTaken,
    Event,
    Halted,
    Incident,
    OsLayerChecked,
    SessionSpawned,
    read_events,
)
from physgate.orchestrator.exceptions import (
    CorruptEventLogError,
    QueueError,
    ReviewUnavailableError,
)
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.queue import (
    DECISIONS_NAME,
    QUEUE_NAME,
    DrawingBound,
    PersonDecision,
    QueueItem,
    QueueResolution,
    ShownItem,
    _require_bindable,
    drawing_release_item,
    drawing_release_item_id,
    drawing_sign_offs,
    item_view,
    queue_listing,
    raise_drawing_release,
    read_queue,
    record_decision,
    released,
    statuses_now,
)
from physgate.orchestrator.queue_words import with_what_each_decision_does
from physgate.orchestrator.stop_signals import driving
from physgate.oslayer.probe import Present
from physgate.state.write_account import ACCOUNT_NAME

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")
ACT = {"queue_decisions": "act", "os_layer": PRESENT}
SHA = "3f" * 32
AGAIN = "a7" * 32
BOUND = DrawingBound(
    part="plate",
    record="plate.drawing.json",
    record_sha256=SHA,
    geometry_hash="sha256:" + "5c" * 32,
)
MADE_AGAIN = BOUND.model_copy(update={"record_sha256": AGAIN})
RECORDS = ("events.jsonl", "ledger.jsonl", QUEUE_NAME, DECISIONS_NAME, ACCOUNT_NAME)


def _layer(loop: Loop) -> None:
    loop.record.emit(
        OsLayerChecked.model_validate(
            {**loop.record.envelope(), "state": PRESENT, "as_recorded": None}
        )
    )


def _rig(run: Path, *, act: bool, **kw: Any) -> Rig:
    run.mkdir(parents=True)
    return Rig(
        run,
        dispatcher=FakeDispatcher(trajectories=run / "sessions"),
        config_overrides=dict(ACT) if act else {},
        **kw,
    )


def _ended(run: Path, *, act: bool, **kw: Any) -> Rig:
    """A run driven to its end and closed, as the process that ran it left it."""
    rig = _rig(run, act=act, **kw)
    loop = rig.open()
    loop.start(plan("s1"))
    if act:
        _layer(loop)
    assert loop.run().kind == "done"
    loop.close()
    return rig


def _over(run: Path, *, act: bool) -> Rig:
    rig = _ended(run, act=act)
    assert read_queue(run).items == ()
    return rig


def _again(rig: Rig, *, act: bool) -> str:
    """Open the run again as a later command does, and resume it; the step it ends on."""
    loop = rig.open()
    try:
        if act:
            _layer(loop)
        return loop.resume().kind
    finally:
        loop.close()


def _events(run: Path) -> list[Event]:
    return list(read_events(run / "events.jsonl"))


def _bytes(run: Path) -> dict[str, bytes]:
    return {name: (run / name).read_bytes() for name in RECORDS if (run / name).exists()}


def _decide(run: Path, item: QueueItem, verb: str, note: str | None = None) -> QueueResolution:
    """Decide as a person does from the listing: bound to the digest and the statuses it gave."""
    view = read_queue(run)
    return record_decision(
        run,
        item.item_id,
        person=PersonDecision(verb=verb, note=note),  # type: ignore[arg-type]
        resolved_by="yasin",
        shown=ShownItem(
            item_sha256=view.digests[item.item_id], trajectories=statuses_now(run, item.item_id)
        ),
    )


def _stream(run: Path) -> str:
    (session,) = sorted((run / "sessions").iterdir())
    return str(session / "stdout.jsonl")


# -- listed and decided as every item is ---------------------------------------------------------


@pytest.mark.parametrize("act", [True, False], ids=["act", "record"])
def test_the_item_is_listed_through_the_same_functions_with_its_digest(
    tmp_path: Path, act: bool
) -> None:
    run = tmp_path / "run"
    _over(run, act=act)
    item = raise_drawing_release(run, BOUND)
    assert item.item_id == drawing_release_item_id("run-1", BOUND)
    listing = queue_listing(run)
    (listed,) = cast(list[dict[str, Any]], listing["open"])
    assert listed["item_id"] == item.item_id and listed["source"] == "drawing_release"
    assert listed["drawing"]["record_sha256"] == SHA
    assert listed["trajectory_statuses"] == []
    view = item_view(run, 0, read_stream=lambda session: None)
    assert view is not None and view.open and view.item == item
    assert view.item_sha256 == listed["item_sha256"] == read_queue(run).digests[item.item_id]
    (said,) = cast(list[dict[str, Any]], with_what_each_decision_does(listing, run)["open"])
    assert "release command" in said["what_each_decision_does"]["approve"]


def test_an_approve_is_one_bound_line_in_the_decisions_file_as_any_decision_is(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    _over(run, act=True)
    item = raise_drawing_release(run, BOUND)
    digest = read_queue(run).digests[item.item_id]
    record = _decide(run, item, "approve")
    assert (record.verb, record.shown_sha256, record.resolved_by) == ("approve", digest, "yasin")
    assert (run / DECISIONS_NAME).read_bytes() == record.model_dump_json().encode() + b"\n"
    assert queue_listing(run)["open"] == []
    (signed,) = drawing_sign_offs(run)
    assert (signed.item_id, signed.item_sha256) == (item.item_id, digest)
    assert (signed.part, signed.record, signed.record_sha256) == ("plate", BOUND.record, SHA)
    assert signed.geometry_hash == BOUND.geometry_hash
    assert signed.decision is not None
    assert (signed.decision.verb, signed.decision.shown_sha256) == ("approve", digest)
    assert (signed.decision.resolved_by, signed.decision.ts) == ("yasin", record.ts)


def test_a_reject_says_why_and_is_recorded_with_its_note(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    item = raise_drawing_release(run, BOUND)
    with pytest.raises(Exception, match="rejection says why"):
        _decide(run, item, "reject")
    assert (run / DECISIONS_NAME).read_bytes() == b""
    _decide(run, item, "reject", "the hole spacing is not dimensioned")
    (signed,) = drawing_sign_offs(run)
    assert signed.decision is not None
    assert (signed.decision.verb, signed.decision.note) == (
        "reject",
        "the hole spacing is not dimensioned",
    )


def test_an_open_item_has_no_decision(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    raise_drawing_release(run, BOUND)
    (signed,) = drawing_sign_offs(run)
    assert signed.decision is None


def test_free_text_and_a_choice_decide_no_drawing_and_write_nothing(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    item = raise_drawing_release(run, BOUND)
    with pytest.raises(QueueError, match="decided by approve or reject, and by nothing else"):
        record_decision(run, item.item_id, decision="approve", resolved_by="yasin")
    view = read_queue(run)
    with pytest.raises(QueueError, match="only on an item whose kind offers positions"):
        record_decision(
            run,
            item.item_id,
            person=PersonDecision(verb="choose", note=None, position="sizing"),
            resolved_by="yasin",
            shown=ShownItem(item_sha256=view.digests[item.item_id], trajectories=()),
        )
    assert (run / DECISIONS_NAME).read_bytes() == b""
    assert [s.decision for s in drawing_sign_offs(run)] == [None]


def test_an_approve_on_another_line_s_digest_is_refused(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    first = raise_drawing_release(run, BOUND)
    second = raise_drawing_release(run, MADE_AGAIN)
    digests = read_queue(run).digests
    with pytest.raises(QueueError, match="no longer the one that was shown"):
        record_decision(
            run,
            second.item_id,
            person=PersonDecision(verb="approve", note=None),
            resolved_by="yasin",
            shown=ShownItem(item_sha256=digests[first.item_id], trajectories=()),
        )
    assert (run / DECISIONS_NAME).read_bytes() == b""


def test_a_linked_transcript_holds_its_seal_or_the_approve_is_refused(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    stream = _stream(run)
    sealed = raise_drawing_release(run, BOUND, trajectories=(stream,))
    assert statuses_now(run, sealed.item_id) == ("holds",)
    _decide(run, sealed, "approve")
    broken = raise_drawing_release(run, MADE_AGAIN, trajectories=(stream,))
    with Path(stream).open("ab") as handle:
        handle.write(b'{"forged":true}\n')
    assert statuses_now(run, broken.item_id) == ("tampered",)
    with pytest.raises(QueueError, match="held its seal when shown"):
        _decide(run, broken, "approve")
    assert [s.decision is not None for s in drawing_sign_offs(run)] == [True, False]


def _approve_of(item: QueueItem) -> QueueResolution:
    return QueueResolution(
        item_id=item.item_id,
        ts="2026-11-30T12:00:00.000000Z",
        decision="approve",
        resolved_by="yasin",
        verb="approve",
        shown_sha256="a" * 64,
    )


def test_only_a_drawing_s_item_that_links_no_transcript_binds_an_approve_on_none_shown(
    tmp_path: Path,
) -> None:
    nothing_shown = ShownItem(item_sha256="a" * 64, trajectories=())
    bare = drawing_release_item(item_id="d1", run_id="run-1", bound=BOUND, ts=_TS)
    _require_bindable(bare, _approve_of(bare), nothing_shown)
    # One that links a transcript is held to it: a view that showed none binds no approve.
    linked = drawing_release_item(
        item_id="d2", run_id="run-1", bound=BOUND, trajectories=("sessions/a/stdout.jsonl",), ts=_TS
    )
    with pytest.raises(QueueError, match="held its seal when shown"):
        _require_bindable(linked, _approve_of(linked), nothing_shown)
    # And so is every other source's item, as before: a run's own, with no trajectory shown.
    run = tmp_path / "run"
    _ended(run, act=True, reviewer=FakeReviewer(unavailable={1: _NO_VERDICT}))
    (own,) = read_queue(run).open_items()
    assert own.source == "review_unavailable"
    with pytest.raises(QueueError, match="held its seal when shown"):
        _require_bindable(own, _approve_of(own), nothing_shown)


_TS = "2026-11-30T12:00:00.000000Z"
_NO_VERDICT = ReviewUnavailableError("no verdict", cause="invalid_verdict")


# -- raised once per drawing, and again for a drawing made again ---------------------------------


def test_the_same_drawing_raised_again_is_the_item_already_listed_and_writes_nothing(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    _over(run, act=True)
    first = raise_drawing_release(run, BOUND)
    before = _bytes(run)
    assert raise_drawing_release(run, BOUND) == first
    assert _bytes(run) == before
    _decide(run, first, "approve")
    decided = _bytes(run)
    assert raise_drawing_release(run, BOUND) == first
    assert _bytes(run) == decided


def test_a_drawing_made_again_is_a_new_open_item_and_the_old_approve_stays_on_the_old_bytes(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    _over(run, act=True)
    old = raise_drawing_release(run, BOUND)
    _decide(run, old, "approve")
    new = raise_drawing_release(run, MADE_AGAIN)
    assert new.item_id != old.item_id
    by_sha = {s.record_sha256: s for s in drawing_sign_offs(run)}
    old_decision = by_sha[SHA].decision
    assert old_decision is not None and old_decision.verb == "approve"
    assert by_sha[AGAIN].decision is None
    assert [i.item_id for i in read_queue(run).open_items()] == [new.item_id]


def test_raising_and_deciding_write_the_queue_and_its_account_and_no_other_record(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    _over(run, act=True)
    before = _bytes(run)
    item = raise_drawing_release(run, BOUND)
    _decide(run, item, "approve")
    after = _bytes(run)
    assert after["events.jsonl"] == before["events.jsonl"]
    assert after["ledger.jsonl"] == before["ledger.jsonl"]
    assert after[QUEUE_NAME] == before[QUEUE_NAME] + item.model_dump_json().encode() + b"\n"
    # The account is only appended to: an intent and a completion naming the item's line. The
    # decision is named in no account: whoever decides writes the decisions file.
    assert after[ACCOUNT_NAME].startswith(before[ACCOUNT_NAME])
    named = after[ACCOUNT_NAME][len(before[ACCOUNT_NAME]) :].splitlines()
    assert len(named) == 2 and all(QUEUE_NAME.encode() in line for line in named)


def test_no_item_is_listed_while_a_command_drives_the_run(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    before = _bytes(run)
    with driving(run), pytest.raises(QueueError, match="a command is driving the run"):
        raise_drawing_release(run, BOUND)
    assert _bytes(run) == before
    # The lock is given back: the driver gone, the item is listed, and a driver starts after it.
    item = raise_drawing_release(run, BOUND)
    with driving(run):
        assert [s.item_id for s in drawing_sign_offs(run)] == [item.item_id]


# -- the run opened again ------------------------------------------------------------------------


@pytest.mark.parametrize("act", [True, False], ids=["act", "record"])
@pytest.mark.parametrize(
    "decided", [None, "approve", "reject"], ids=["open", "approved", "rejected"]
)
def test_a_run_opened_again_ends_where_it_ended_with_no_incident_and_nothing_dispatched(
    tmp_path: Path, act: bool, decided: str | None
) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=act)
    was = _events(run)
    spawned = len(rig.dispatcher.requests)
    item = raise_drawing_release(run, BOUND)
    if decided is not None:
        _decide(run, item, decided, "the title block names the wrong scale")
    assert _again(rig, act=act) == "done"
    added = _events(run)[len(was) :]
    assert not [e for e in added if isinstance(e, Incident | Halted | SessionSpawned)]
    assert len(rig.dispatcher.requests) == spawned
    taken = [e for e in added if isinstance(e, DecisionTaken)]
    if act and decided is not None:
        # A run that acts takes it, as a decision that records only and names no subtask.
        (one,) = taken
        assert (one.item_id, one.verb, one.subtask_id) == (item.item_id, decided, None)
        assert (one.effect, one.acts, one.why_not) == ("none", False, "record_only_source")
        assert (one.attempt, one.attempt_commit, one.confirmed_by) == (None, None, None)
    else:
        assert taken == []
    # Opened a third time, nothing more is taken and the run is still at its end.
    count = len(_events(run))
    assert _again(rig, act=act) == "done"
    assert not [e for e in _events(run)[count:] if isinstance(e, DecisionTaken | Incident | Halted)]
    # The release is read the same after the run's own lines came after the item's and the
    # decision's in its records and its account.
    standing = {None: "open", "approve": "released", "reject": "rejected"}[decided]
    assert released(run, "plate", SHA).standing == standing


def test_a_run_s_own_decision_is_taken_as_before_beside_a_drawing_s(tmp_path: Path) -> None:
    # A run that only records, ended with its own item open, and a drawing's item beside it: a
    # decision on each is recorded, the run takes neither, and it ends as it did.
    run = tmp_path / "run"
    rig = _ended(run, act=False, reviewer=FakeReviewer(unavailable={1: _NO_VERDICT}))
    (own,) = read_queue(run).open_items()
    item = raise_drawing_release(run, BOUND)
    _decide(run, item, "approve")
    _decide(run, own, "reject", "review it again")
    count = len(_events(run))
    assert _again(rig, act=False) == "done"
    assert not [e for e in _events(run)[count:] if isinstance(e, DecisionTaken | Incident | Halted)]
    # The run's own decision, which no account names, lies after the drawing's in one file.
    assert released(run, "plate", SHA).released


# -- only in a run that is over ------------------------------------------------------------------


def _refused(run: Path, why: str) -> None:
    before = _bytes(run)
    with pytest.raises(QueueError) as refusal:
        raise_drawing_release(run, BOUND)
    assert why in str(refusal.value.context), refusal.value.context
    assert _bytes(run) == before


def test_no_item_is_listed_in_a_run_that_has_not_reached_its_end(tmp_path: Path) -> None:
    run = tmp_path / "run"
    rig = _rig(run, act=False)
    loop = rig.open()
    loop.start(plan("s1"))
    loop.close()
    _refused(run, "its next step is attempt")


def test_no_item_is_listed_in_a_run_that_acts_while_an_item_of_its_own_is_open_or_untaken(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    rig = _ended(run, act=True, reviewer=FakeReviewer(unavailable={1: _NO_VERDICT}))
    (own,) = read_queue(run).open_items()
    _refused(run, f"{own.item_id} is open")
    _decide(run, own, "approve")
    _refused(run, f"has not taken the one on {own.item_id}")
    assert _again(rig, act=True) == "done"
    item = raise_drawing_release(run, BOUND)
    assert [i.item_id for i in read_queue(run).open_items()] == [item.item_id]


def test_an_item_a_run_that_only_records_left_open_holds_no_drawing_back(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _ended(run, act=False, reviewer=FakeReviewer(unavailable={1: _NO_VERDICT}))
    assert len(read_queue(run).open_items()) == 1
    item = raise_drawing_release(run, BOUND)
    assert [i.source for i in read_queue(run).open_items()] == [
        "review_unavailable",
        "drawing_release",
    ]
    assert item.source == "drawing_release"


def test_no_item_is_listed_where_there_is_no_run_or_its_log_does_not_replay(
    tmp_path: Path,
) -> None:
    with pytest.raises(QueueError, match="this is no run"):
        raise_drawing_release(tmp_path / "nowhere", BOUND)
    run = tmp_path / "run"
    _over(run, act=False)
    lines = (run / "events.jsonl").read_bytes().splitlines(keepends=True)
    (run / "events.jsonl").write_bytes(b"".join(lines[1:]))
    before = _bytes(run)
    with pytest.raises(CorruptEventLogError):
        raise_drawing_release(run, BOUND)
    assert _bytes(run) == before


def test_no_item_is_listed_while_the_run_is_open_in_this_process(tmp_path: Path) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=False)
    loop = rig.open()
    try:
        _refused(run, str(run))
        with pytest.raises(QueueError, match="open in this process"):
            raise_drawing_release(run, BOUND)
    finally:
        loop.close()
    assert raise_drawing_release(run, BOUND).source == "drawing_release"


@pytest.mark.parametrize("how", ["missing", "malformed"])
def test_no_item_is_listed_where_the_write_account_cannot_name_it(tmp_path: Path, how: str) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    account = run / ACCOUNT_NAME
    if how == "missing":
        account.unlink()
    else:
        with account.open("ab") as handle:
            handle.write(b'{"not":"a line it writes"}\n')
    before = _bytes(run)
    with pytest.raises(QueueError, match="write account cannot name the item"):
        raise_drawing_release(run, BOUND)
    assert _bytes(run) == before
    assert account.exists() is (how == "malformed")


def test_an_item_written_past_the_account_halts_the_run_opened_again_and_a_halted_run_lists_none(
    tmp_path: Path,
) -> None:
    # What the account is for: the same line appended with no account line is no orchestrator's.
    run = tmp_path / "run"
    rig = _over(run, act=False)
    reference = tmp_path / "reference"
    _over(reference, act=False)
    line = raise_drawing_release(reference, BOUND).model_dump_json().encode() + b"\n"
    with (run / QUEUE_NAME).open("ab") as handle:
        handle.write(line)
    loop = rig.open()
    try:
        with pytest.raises(Exception):  # noqa: B017, PT011 - the resume refuses a halted run
            loop.resume()
    finally:
        loop.close()
    causes = [e.cause for e in _events(run) if isinstance(e, Incident)]
    assert causes == ["run_records_changed"]
    # And a halted run is not over: no drawing's item is listed in it.
    _refused(run, "its next step is halted")


# -- what replay takes of a decision on it -------------------------------------------------------


DRAWING_ID = drawing_release_item_id("run-1", BOUND)
_ITS_OWN = "a decision on a drawing's release item records only"
_RECORDS_ONLY = "a decision on the integration item records only"


def _taken(loop: Loop, **changed: Any) -> DecisionTaken:
    """A decision on the drawing's item as the loop writes it, with any field forged."""
    fields: dict[str, Any] = {
        "subtask_id": None,
        "item_id": DRAWING_ID,
        "verb": "approve",
        "note": None,
        "resolved_by": "yasin",
        "decided_ts": "2026-11-30T12:00:00.000000Z",
        "decision_offset": 0,
        "shown_sha256": "d" * 64,
        "attempt": None,
        "attempt_commit": None,
        "effect": "none",
        "acts": False,
        "why_not": "record_only_source",
    }
    return DecisionTaken(**loop.record.envelope(), **(fields | changed))


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({"acts": True, "why_not": None, "effect": "merge"}, _RECORDS_ONLY),
        ({"effect": "end_subtask"}, _RECORDS_ONLY),
        ({"attempt": 1}, _ITS_OWN),
        ({"attempt_commit": "a" * 40}, _ITS_OWN),
        ({"why_not": "legacy_item"}, _ITS_OWN),
        ({"why_not": "held_os_layer_off"}, _ITS_OWN),
        ({"why_not": "scan_hit"}, _ITS_OWN),
        ({"verb": None, "shown_sha256": None}, _ITS_OWN),
        ({"shown_sha256": None}, _ITS_OWN),
        ({"verb": "choose", "position": "sizing"}, "no position is chosen on it"),
        ({"subtask_id": "s1"}, "its subtask is not waiting on"),
        (
            {"item_id": "run-1-DRAWING-plate-" + "3f" * 7},
            "an integration item the run did not escalate",
        ),
        ({"item_id": "run-1-integration"}, "an integration item the run did not escalate"),
    ],
    ids=lambda value: ",".join(value) if isinstance(value, dict) else None,
)
def test_replay_refuses_a_line_on_a_drawing_s_item_the_loop_could_not_have_written(
    tmp_path: Path, changed: dict[str, Any], why: str
) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=True)
    loop = rig.open()
    try:
        _layer(loop)
        forged = _taken(loop, **changed)
        with pytest.raises(ValueError, match=why):
            loop.record.emit(forged)
        # The line as the loop writes it is taken, once.
        loop.record.emit(_taken(loop))
        with pytest.raises(ValueError, match="taken once"):
            loop.record.emit(_taken(loop))
    finally:
        loop.close()
    assert [e.item_id for e in _events(run) if isinstance(e, DecisionTaken)] == [DRAWING_ID]


def test_replay_takes_an_unbound_line_on_a_drawing_s_item_as_not_bound(tmp_path: Path) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=True)
    loop = rig.open()
    try:
        _layer(loop)
        loop.record.emit(_taken(loop, verb=None, shown_sha256=None, why_not="not_bound"))
    finally:
        loop.close()
    assert [e.why_not for e in _events(run) if isinstance(e, DecisionTaken)] == ["not_bound"]
