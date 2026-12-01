"""A failing line's item is listed after its run's end, and the run opened again is as it was.

A line of the bill of materials that fails its check goes back to the electrical role
(ARCH-120). One item per failing line is listed by a command once the run is over, in the run's
own queue: shown and decided through the functions every item goes through. A reject returns
the line, recorded for the next run; an approve accepts the line as it is and must say why.
Nothing is ordered by either.

What could change for a run with no failing line is held here too: a raise that names no line
writes nothing; a run opened again with such an item in its queue ends where it ended, with no
incident and nothing dispatched; and a drawing's item and a failing line's neither hold each
other back.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan

from physgate.orchestrator import queue as queue_module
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
from physgate.orchestrator.plan import PieceCount
from physgate.orchestrator.queue import (
    DECISIONS_NAME,
    QUEUE_NAME,
    BomLineBound,
    DrawingBound,
    FailedRule,
    PersonDecision,
    QueueItem,
    QueueResolution,
    ShownItem,
    bom_line_item_id,
    bom_line_returns,
    drawing_sign_offs,
    item_view,
    queue_listing,
    raise_bom_lines,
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
SHEET = "9b" * 32
OTHER_SHEET = "c4" * 32
LATE = FailedRule(rule="lead_time", message="9 week to Norway is above the four-week limit")
GONE = FailedRule(rule="availability", message="the part is not purchasable")
BOUND = BomLineBound(
    node="electrical.motor_driver",
    part_number="DRV8833PWPR",
    quantity=PieceCount(value=2, unit="1"),
    failed=(LATE,),
    sheet_sha256=SHEET,
    role="electrical",
    compared_with_sheet="same",
)
SECOND = BomLineBound(
    node="electrical.wheel_encoder",
    part_number=None,
    quantity=None,
    failed=(GONE,),
    sheet_sha256=SHEET,
    role="electrical",
    compared_with_sheet="not chosen",
)
ON_ANOTHER_SHEET = BOUND.model_copy(update={"sheet_sha256": OTHER_SHEET})
DRAWING = DrawingBound(
    part="plate",
    record="plate.drawing.json",
    record_sha256="3f" * 32,
    geometry_hash="sha256:" + "5c" * 32,
)
RECORDS = ("events.jsonl", "ledger.jsonl", QUEUE_NAME, DECISIONS_NAME, ACCOUNT_NAME)
WHY = "the driver is already on the shelf from the last build"
CHANGE = "pick a driver that ships to Norway within four weeks"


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


def _raise(run: Path, bound: BomLineBound = BOUND) -> QueueItem:
    (item,) = raise_bom_lines(run, [bound])
    return item


# -- a run with no failing line ------------------------------------------------------------------


@pytest.mark.parametrize("act", [True, False], ids=["act", "record"])
def test_a_run_with_no_failing_line_is_left_byte_for_byte_as_it_was(
    tmp_path: Path, act: bool
) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=act)
    before = _bytes(run)
    listing = queue_listing(run)
    assert raise_bom_lines(run, []) == ()
    assert bom_line_returns(run) == ()
    assert _bytes(run) == before
    assert queue_listing(run) == listing
    # Opened again, it ends where it ended and writes what it wrote before this code existed:
    # nothing of a decision, an incident or a session.
    count = len(_events(run))
    assert _again(rig, act=act) == "done"
    added = _events(run)[count:]
    assert not [
        e for e in added if isinstance(e, DecisionTaken | Incident | Halted | SessionSpawned)
    ]
    assert (run / QUEUE_NAME).read_bytes() == before[QUEUE_NAME]
    assert (run / DECISIONS_NAME).read_bytes() == before[DECISIONS_NAME]


def test_reading_the_returns_of_a_run_with_no_failing_line_never_reads_its_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = tmp_path / "run"
    _over(run, act=False)

    def never(path: Path) -> Any:  # noqa: ANN401 - never returns
        raise AssertionError(f"the write account was read: {path}")

    monkeypatch.setattr(queue_module, "read_account", never)
    assert bom_line_returns(run) == ()
    # With an item listed it is read: the same reader, held to the account.
    monkeypatch.undo()
    _raise(run)
    monkeypatch.setattr(queue_module, "read_account", never)
    with pytest.raises(AssertionError, match="the write account was read"):
        bom_line_returns(run)


def test_a_raise_that_lists_nothing_new_opens_neither_the_queue_nor_its_account(
    tmp_path: Path,
) -> None:
    # A run whose account is gone refuses a new item; a raise with nothing new to list never
    # gets that far, with no line named and with a line already listed.
    run = tmp_path / "run"
    _over(run, act=False)
    listed = _raise(run)
    (run / ACCOUNT_NAME).unlink()
    before = _bytes(run)
    assert raise_bom_lines(run, []) == ()
    assert raise_bom_lines(run, [BOUND]) == (listed,)
    assert _bytes(run) == before and not (run / ACCOUNT_NAME).exists()
    with pytest.raises(QueueError, match="write account cannot name a failing line's item"):
        _raise(run, SECOND)


def test_a_raise_that_names_no_line_is_still_held_to_a_run_that_is_over(tmp_path: Path) -> None:
    run = tmp_path / "run"
    rig = _rig(run, act=False)
    loop = rig.open()
    loop.start(plan("s1"))
    loop.close()
    before = _bytes(run)
    with pytest.raises(QueueError, match="once its run is over"):
        raise_bom_lines(run, [])
    assert _bytes(run) == before
    with pytest.raises(QueueError, match="this is no run"):
        raise_bom_lines(tmp_path / "nowhere", [])


# -- listed and decided as every item is ---------------------------------------------------------


@pytest.mark.parametrize("act", [True, False], ids=["act", "record"])
def test_one_item_per_failing_line_is_listed_through_the_same_functions_with_its_digest(
    tmp_path: Path, act: bool
) -> None:
    run = tmp_path / "run"
    _over(run, act=act)
    items = raise_bom_lines(run, [BOUND, SECOND])
    assert [item.item_id for item in items] == [
        bom_line_item_id("run-1", BOUND),
        bom_line_item_id("run-1", SECOND),
    ]
    listing = queue_listing(run)
    first, second = cast(list[dict[str, Any]], listing["open"])
    assert (first["item_id"], first["source"]) == (items[0].item_id, "bom_line")
    assert first["bom_line"]["node"] == "electrical.motor_driver"
    assert first["bom_line"]["sheet_sha256"] == SHEET and first["bom_line"]["role"] == "electrical"
    assert list(second["bom_line"]["failed"]) == [
        {"rule": "availability", "message": "the part is not purchasable"}
    ]
    assert first["trajectory_statuses"] == []
    view = item_view(run, 0, read_stream=lambda session: None)
    assert view is not None and view.open and view.item == items[0]
    assert view.item_sha256 == first["item_sha256"] == read_queue(run).digests[items[0].item_id]
    said = cast(list[dict[str, Any]], with_what_each_decision_does(listing, run)["open"])
    assert (
        "returns this line to the electrical role" in said[0]["what_each_decision_does"]["reject"]
    )
    assert [one.standing for one in bom_line_returns(run)] == ["open", "open"]


def test_a_reject_returns_the_line_to_electrical_with_its_note_for_the_next_run(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    _over(run, act=True)
    item = _raise(run)
    digest = read_queue(run).digests[item.item_id]
    with pytest.raises(Exception, match="rejection says why"):
        _decide(run, item, "reject")
    assert (run / DECISIONS_NAME).read_bytes() == b""
    record = _decide(run, item, "reject", CHANGE)
    assert (record.verb, record.shown_sha256, record.note) == ("reject", digest, CHANGE)
    assert (run / DECISIONS_NAME).read_bytes() == record.model_dump_json().encode() + b"\n"
    assert queue_listing(run)["open"] == []
    (found,) = bom_line_returns(run)
    assert (found.item_id, found.item_sha256, found.bound) == (item.item_id, digest, BOUND)
    assert found.standing == "returned" and "electrical role" in found.why
    assert (found.note, found.resolved_by, found.ts) == (CHANGE, "yasin", record.ts)


def test_an_approve_accepts_the_line_as_it_is_only_with_its_reason(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    item = _raise(run)
    with pytest.raises(QueueError, match="carries the reason, in its note"):
        _decide(run, item, "approve")
    assert (run / DECISIONS_NAME).read_bytes() == b""
    assert [one.standing for one in bom_line_returns(run)] == ["open"]
    _decide(run, item, "approve", WHY)
    (found,) = bom_line_returns(run)
    assert (found.standing, found.note) == ("accepted", WHY)


def test_free_text_and_a_choice_decide_no_line_and_write_nothing(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    item = _raise(run)
    with pytest.raises(QueueError, match="decided by approve or reject, and by nothing else"):
        record_decision(run, item.item_id, decision="return it", resolved_by="yasin")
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
    assert [one.standing for one in bom_line_returns(run)] == ["open"]


def test_a_decision_on_another_line_s_digest_is_refused(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    first, second = raise_bom_lines(run, [BOUND, SECOND])
    view = read_queue(run)
    with pytest.raises(QueueError):
        record_decision(
            run,
            first.item_id,
            person=PersonDecision(verb="reject", note=CHANGE),
            resolved_by="yasin",
            shown=ShownItem(item_sha256=view.digests[second.item_id], trajectories=()),
        )
    assert (run / DECISIONS_NAME).read_bytes() == b""


def test_a_decision_written_by_hand_with_no_reason_or_on_no_view_is_not_bound(
    tmp_path: Path,
) -> None:
    # The decisions file is whoever decides' to write, so the reader holds each line itself.
    run = tmp_path / "run"
    _over(run, act=False)
    first, second = raise_bom_lines(run, [BOUND, SECOND])
    digests = read_queue(run).digests
    lines = [
        QueueResolution(
            item_id=first.item_id,
            ts="2026-12-01T12:00:00.000000Z",
            decision="approve",
            resolved_by="someone",
            verb="approve",
            shown_sha256=digests[first.item_id],
        ),
        QueueResolution(
            item_id=second.item_id,
            ts="2026-12-01T12:00:01.000000Z",
            decision=f"reject: {CHANGE}",
            resolved_by="someone",
            verb="reject",
            note=CHANGE,
            shown_sha256=digests[first.item_id],
        ),
    ]
    with (run / DECISIONS_NAME).open("ab") as handle:
        for line in lines:
            handle.write(line.model_dump_json().encode() + b"\n")
    found = bom_line_returns(run)
    assert [one.standing for one in found] == ["not_bound", "not_bound"]
    assert "approve that says why" in found[0].why
    assert "the item's own line" in found[1].why


# -- raised once per verdict, and again against another sheet ------------------------------------


def test_the_same_line_raised_again_is_the_item_already_listed_and_writes_nothing(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    _over(run, act=True)
    first = _raise(run)
    before = _bytes(run)
    assert _raise(run) == first
    assert raise_bom_lines(run, [BOUND, BOUND]) == (first,)
    assert _bytes(run) == before
    _decide(run, first, "reject", CHANGE)
    decided = _bytes(run)
    assert _raise(run) == first
    assert _bytes(run) == decided


def test_an_item_of_the_same_id_that_binds_another_line_is_refused_and_never_read_as_this_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two lines whose digests begin alike: the id is cut from the digest, so the second line's
    # id is the first's. The queue already lists the first line under it; the second is refused,
    # never answered with the item of another line.
    run = tmp_path / "run"
    _over(run, act=False)
    monkeypatch.setattr(
        queue_module, "bom_line_item_id", lambda run_id, _: f"{run_id}-BOM-{'0' * 16}"
    )
    listed = _raise(run, SECOND)
    before = _bytes(run)
    with pytest.raises(
        QueueError, match="already lists an item of this id that binds another line"
    ):
        _raise(run)
    assert _bytes(run) == before
    assert [item.bom_line for item in read_queue(run).items] == [listed.bom_line]


def test_a_line_named_twice_in_one_raise_is_one_item(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    items = raise_bom_lines(run, [BOUND, SECOND, BOUND])
    assert [item.bom_line for item in items] == [BOUND, SECOND]
    assert len(read_queue(run).items) == 2


def test_a_line_checked_against_another_sheet_is_a_new_item_and_the_old_decision_stays(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    _over(run, act=True)
    old = _raise(run)
    _decide(run, old, "approve", WHY)
    new = _raise(run, ON_ANOTHER_SHEET)
    assert new.item_id != old.item_id
    by_sheet = {one.bound.sheet_sha256: one.standing for one in bom_line_returns(run)}
    assert by_sheet == {SHEET: "accepted", OTHER_SHEET: "open"}
    assert [i.item_id for i in read_queue(run).open_items()] == [new.item_id]


def test_raising_and_deciding_write_the_queue_and_its_account_and_no_other_record(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    _over(run, act=True)
    before = _bytes(run)
    files = sorted(str(p.relative_to(run)) for p in run.rglob("*") if p.is_file())
    first, second = raise_bom_lines(run, [BOUND, SECOND])
    _decide(run, first, "reject", CHANGE)
    after = _bytes(run)
    assert after["events.jsonl"] == before["events.jsonl"]
    assert after["ledger.jsonl"] == before["ledger.jsonl"]
    assert after[QUEUE_NAME] == before[QUEUE_NAME] + b"".join(
        item.model_dump_json().encode() + b"\n" for item in (first, second)
    )
    # The account is only appended to: an intent and a completion for each item's line. The
    # decision is named in no account: whoever decides writes the decisions file.
    assert after[ACCOUNT_NAME].startswith(before[ACCOUNT_NAME])
    named = after[ACCOUNT_NAME][len(before[ACCOUNT_NAME]) :].splitlines()
    assert len(named) == 4 and all(QUEUE_NAME.encode() in line for line in named)
    # No file the raise or the decision made beside the run's records.
    assert sorted(str(p.relative_to(run)) for p in run.rglob("*") if p.is_file()) == files


def test_no_item_is_listed_while_a_command_drives_the_run(tmp_path: Path) -> None:
    run = tmp_path / "run"
    _over(run, act=False)
    before = _bytes(run)
    with driving(run), pytest.raises(QueueError, match="a command is driving the run"):
        _raise(run)
    assert _bytes(run) == before
    # The lock is given back: the driver gone, the item is listed, and a driver starts after it.
    item = _raise(run)
    with driving(run):
        assert [one.item_id for one in bom_line_returns(run)] == [item.item_id]


# -- the run opened again ------------------------------------------------------------------------


@pytest.mark.parametrize("act", [True, False], ids=["act", "record"])
@pytest.mark.parametrize(
    "decided", [None, "approve", "reject"], ids=["open", "accepted", "returned"]
)
def test_a_run_opened_again_ends_where_it_ended_with_no_incident_and_nothing_dispatched(
    tmp_path: Path, act: bool, decided: str | None
) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=act)
    was = _events(run)
    spawned = len(rig.dispatcher.requests)
    item = _raise(run)
    if decided is not None:
        _decide(run, item, decided, WHY)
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
    # The return is read the same after the run's own lines came after the item's and the
    # decision's in its records and its account.
    standing = {None: "open", "approve": "accepted", "reject": "returned"}[decided]
    assert [one.standing for one in bom_line_returns(run)] == [standing]


_NO_VERDICT = ReviewUnavailableError("no verdict", cause="invalid_verdict")


def test_a_run_s_own_decision_is_taken_as_before_beside_a_failing_line_s(tmp_path: Path) -> None:
    run = tmp_path / "run"
    rig = _ended(run, act=False, reviewer=FakeReviewer(unavailable={1: _NO_VERDICT}))
    (own,) = read_queue(run).open_items()
    item = _raise(run)
    _decide(run, item, "reject", CHANGE)
    _decide(run, own, "reject", "review it again")
    count = len(_events(run))
    assert _again(rig, act=False) == "done"
    assert not [e for e in _events(run)[count:] if isinstance(e, DecisionTaken | Incident | Halted)]
    assert [one.standing for one in bom_line_returns(run)] == ["returned"]


# -- beside a drawing's item ---------------------------------------------------------------------


def test_an_open_drawing_s_item_holds_no_failing_line_back_in_a_run_that_acts(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=True)
    drawing = raise_drawing_release(run, DRAWING)
    item = _raise(run)
    assert [i.source for i in read_queue(run).open_items()] == ["drawing_release", "bom_line"]
    # Each is read as it was beside the other, and the run opened again ends where it ended.
    assert released(run, "plate", DRAWING.record_sha256).standing == "open"
    assert [s.item_id for s in drawing_sign_offs(run)] == [drawing.item_id]
    assert [one.item_id for one in bom_line_returns(run)] == [item.item_id]
    assert _again(rig, act=True) == "done"


def test_an_open_failing_line_s_item_holds_no_drawing_back_in_a_run_that_acts(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=True)
    item = _raise(run)
    drawing = raise_drawing_release(run, DRAWING)
    _decide(run, drawing, "approve")
    assert released(run, "plate", DRAWING.record_sha256).released
    # A second failing line is listed too, while the first is still open.
    _raise(run, SECOND)
    assert [one.standing for one in bom_line_returns(run)] == ["open", "open"]
    assert item.item_id in {i.item_id for i in read_queue(run).open_items()}
    assert _again(rig, act=True) == "done"


# -- only in a run that is over ------------------------------------------------------------------


def _refused(run: Path, why: str) -> None:
    before = _bytes(run)
    with pytest.raises(QueueError) as refusal:
        _raise(run)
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
    item = _raise(run)
    assert [i.item_id for i in read_queue(run).open_items()] == [item.item_id]


def test_no_item_is_listed_where_there_is_no_run_or_its_log_does_not_replay(
    tmp_path: Path,
) -> None:
    with pytest.raises(QueueError, match="this is no run"):
        _raise(tmp_path / "nowhere")
    run = tmp_path / "run"
    _over(run, act=False)
    lines = (run / "events.jsonl").read_bytes().splitlines(keepends=True)
    (run / "events.jsonl").write_bytes(b"".join(lines[1:]))
    before = _bytes(run)
    with pytest.raises(CorruptEventLogError):
        _raise(run)
    assert _bytes(run) == before


def test_no_item_is_listed_while_the_run_is_open_in_this_process(tmp_path: Path) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=False)
    loop = rig.open()
    try:
        _refused(run, str(run))
        with pytest.raises(QueueError, match="open in this process"):
            _raise(run)
    finally:
        loop.close()
    assert _raise(run).source == "bom_line"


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
    with pytest.raises(QueueError, match="write account cannot name a failing line's item"):
        _raise(run)
    assert _bytes(run) == before
    assert account.exists() is (how == "malformed")


def test_an_item_appended_past_the_account_never_reads_as_returned_and_halts_the_run_opened_again(
    tmp_path: Path,
) -> None:
    # What the account is for: the same line appended with no account line is no orchestrator's.
    run = tmp_path / "run"
    rig = _over(run, act=False)
    reference = tmp_path / "reference"
    _over(reference, act=False)
    forged = _raise(reference)
    with (run / QUEUE_NAME).open("ab") as handle:
        handle.write(forged.model_dump_json().encode() + b"\n")
    _decide(run, forged, "reject", CHANGE)
    (found,) = bom_line_returns(run)
    assert found.standing == "unaccounted" and "write account" in found.why
    loop = rig.open()
    try:
        with pytest.raises(Exception):  # noqa: B017, PT011 - the resume refuses a halted run
            loop.resume()
    finally:
        loop.close()
    causes = [e.cause for e in _events(run) if isinstance(e, Incident)]
    assert causes == ["run_records_changed"]
    _refused(run, "its next step is halted")


# -- what replay takes of a decision on it -------------------------------------------------------


BOM_ID = bom_line_item_id("run-1", BOUND)
_ITS_OWN = "a decision on a failing bill-of-materials line's item records only"
_RECORDS_ONLY = "a decision on the integration item records only"


def _taken(loop: Loop, **changed: Any) -> DecisionTaken:
    """A decision on the failing line's item as the loop writes it, with any field forged."""
    fields: dict[str, Any] = {
        "subtask_id": None,
        "item_id": BOM_ID,
        "verb": "reject",
        "note": CHANGE,
        "resolved_by": "yasin",
        "decided_ts": "2026-12-01T12:00:00.000000Z",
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
        ({"verb": None, "note": None, "shown_sha256": None}, _ITS_OWN),
        ({"shown_sha256": None}, _ITS_OWN),
        ({"verb": "choose", "note": None, "position": "sizing"}, "no position is chosen on it"),
        ({"subtask_id": "s1"}, "its subtask is not waiting on"),
        ({"item_id": "run-1-BOM-" + "3f" * 7}, "an integration item the run did not escalate"),
        ({"item_id": "run-1-integration"}, "an integration item the run did not escalate"),
    ],
    ids=lambda value: ",".join(value) if isinstance(value, dict) else None,
)
def test_replay_refuses_a_line_on_a_failing_line_s_item_the_loop_could_not_have_written(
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
    assert [e.item_id for e in _events(run) if isinstance(e, DecisionTaken)] == [BOM_ID]


def test_replay_takes_an_unbound_line_on_a_failing_line_s_item_as_not_bound(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    rig = _over(run, act=True)
    loop = rig.open()
    try:
        _layer(loop)
        loop.record.emit(_taken(loop, verb=None, note=None, shown_sha256=None, why_not="not_bound"))
    finally:
        loop.close()
    assert [e.why_not for e in _events(run) if isinstance(e, DecisionTaken)] == ["not_bound"]
