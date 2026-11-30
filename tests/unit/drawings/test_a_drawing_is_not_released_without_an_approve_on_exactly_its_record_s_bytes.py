"""A drawing is not released without a person's approve on exactly its record's bytes (ARCH-110).

The signature is a decision in the approval queue, on an item that binds the sha256 of the
drawing's record. Releasing asks the queue, and refuses on anything but an approve bound to the
bytes in hand: no item, an open one, a reject, an approve of the drawing before it was made
again. The release file is a copy for whoever holds the folder; it is never the signature, so a
file nobody's approve stands behind, and one left over from an older drawing, release nothing.
The drawing's record is never written.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import PLATE_HASH, Copy

from physgate.build.drawings.record import RecordError, render
from physgate.build.drawings.release import (
    COPY_OF,
    ReleaseRefusedError,
    claim_of,
    drawing_of,
    read_release,
    release_name,
    release_of,
    why_refused,
    write_release,
)
from physgate.orchestrator.queue import (
    QUEUE_NAME,
    ApprovalQueue,
    DrawingBound,
    PersonDecision,
    QueueItem,
    ReleaseClaim,
    ReleaseState,
    ShownItem,
    drawing_release_item,
    drawing_release_item_id,
    read_queue,
    record_decision,
    released,
)
from physgate.state.write_account import ACCOUNT_NAME, WriteAccount

TS = "2026-11-30T12:00:00.000000Z"


class Bench:
    """A drawing in a folder of its own, and a queue beside it as a run's is."""

    def __init__(self, root: Path) -> None:
        self.copy = Copy(root / "drawings")
        self.record = self.copy.drawing
        self.run = root / "run"
        self.target = self.record.parent / release_name("plate")

    def sha(self) -> str:
        return drawing_of(self.record).record.sha256

    def list_item(self) -> QueueItem:
        drawing = drawing_of(self.record)
        bound = DrawingBound(
            part=drawing.part,
            record=drawing.record.file,
            record_sha256=drawing.record.sha256,
            geometry_hash=drawing.geometry_hash,
        )
        item = drawing_release_item(
            item_id=drawing_release_item_id("run-1", bound), run_id="run-1", bound=bound, ts=TS
        )
        # Listed as a run's orchestrator lists it: through the run's write account, so the
        # item's line is one the account names. The account is closed again before anything
        # is decided, as an orchestrator's is when its process has ended.
        account = WriteAccount(self.run / ACCOUNT_NAME)
        try:
            ApprovalQueue(self.run / QUEUE_NAME, account=account).add(item)
        finally:
            account.close()
        return item

    def decide(self, item: QueueItem, verb: str, note: str | None = None) -> None:
        record_decision(
            self.run,
            item.item_id,
            person=PersonDecision(verb=verb, note=note),  # type: ignore[arg-type]
            resolved_by="yasin",
            shown=ShownItem(
                item_sha256=read_queue(self.run).digests[item.item_id], trajectories=()
            ),
        )

    def standing(self) -> ReleaseState:
        """The queue's answer for the drawing as its record is now."""
        return released(self.run, "plate", self.sha())

    def make_again(self) -> None:
        """The drawing made again from a changed part: another record, other bytes."""
        self.copy.record(lambda record: record["overall"]["length_x"].update(value=120.0))

    def refused(self, why: str) -> None:
        before = self.record.read_bytes()
        with pytest.raises(ReleaseRefusedError, match=why):
            write_release(self.record, self.standing())
        assert not self.target.exists()
        assert self.record.read_bytes() == before


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


# -- released ------------------------------------------------------------------------------------


def test_an_approve_on_the_record_s_bytes_releases_the_drawing_and_the_file_names_all_three(
    bench: Bench,
) -> None:
    item = bench.list_item()
    bench.decide(item, "approve")
    before = bench.record.read_bytes()
    written = write_release(bench.record, bench.standing())
    assert written == bench.target
    release = read_release(written)
    assert (release.part, release.geometry_hash) == ("plate", PLATE_HASH)
    assert release.record.file == "plate.drawing.json"
    assert release.record.sha256 == bench.sha()
    assert release.record.size.value == len(before) and release.record.size.unit == "byte"
    digest = read_queue(bench.run).digests[item.item_id]
    assert (release.item.item_id, release.item.item_sha256) == (item.item_id, digest)
    assert (release.decision.verb, release.decision.resolved_by) == ("approve", "yasin")
    assert release.decision.shown_sha256 == digest
    assert release.copy_of == COPY_OF
    assert written.read_text(encoding="utf-8") == render(release)
    # The signature is never written into the drawing's record.
    assert bench.record.read_bytes() == before
    assert sorted(p.name for p in bench.record.parent.iterdir()) == sorted(
        [*("plate.result.json", "plate.svg", "plate.drawing.json", "plate.projection.json")]
        + ["plate.release.json"]
    )


def test_the_file_read_back_is_held_to_the_queue_and_then_says_released(bench: Bench) -> None:
    item = bench.list_item()
    bench.decide(item, "approve")
    release = read_release(write_release(bench.record, bench.standing()))
    item_id, sha = claim_of(release)
    state = released(
        bench.run, "plate", bench.sha(), claimed=ReleaseClaim(item_id=item_id, record_sha256=sha)
    )
    assert state.released


def test_releasing_twice_writes_the_same_bytes(bench: Bench) -> None:
    bench.decide(bench.list_item(), "approve")
    first = write_release(bench.record, bench.standing()).read_bytes()
    assert write_release(bench.record, bench.standing()).read_bytes() == first


# -- refused -------------------------------------------------------------------------------------


def test_with_no_item_the_release_is_refused(bench: Bench) -> None:
    bench.refused("holds no release item")


def test_with_the_item_open_the_release_is_refused(bench: Bench) -> None:
    bench.list_item()
    bench.refused("the release item is open")


def test_a_rejected_drawing_is_not_released(bench: Bench) -> None:
    bench.decide(bench.list_item(), "reject", "the hole spacing is not dimensioned")
    bench.refused("was rejected")


def test_a_drawing_made_again_is_not_released_by_the_approve_of_the_old_one(bench: Bench) -> None:
    old = bench.list_item()
    bench.decide(old, "approve")
    was = bench.sha()
    bench.make_again()
    assert bench.sha() != was
    bench.refused("made again")
    # Its own item, listed and approved, releases it; the old one's approve never did.
    new = bench.list_item()
    assert new.item_id != old.item_id
    bench.refused("the release item is open")
    bench.decide(new, "approve")
    assert write_release(bench.record, bench.standing()) == bench.target


def test_the_queue_s_answer_for_the_old_bytes_does_not_release_the_drawing_made_again(
    bench: Bench,
) -> None:
    # The answer is asked for one sha256 and handed over: one asked for the old record's bytes,
    # a release where it was asked, is refused for the bytes now in hand.
    bench.decide(bench.list_item(), "approve")
    for_the_old = bench.standing()
    assert for_the_old.released
    bench.make_again()
    with pytest.raises(ReleaseRefusedError, match="binds other bytes than this record's"):
        write_release(bench.record, for_the_old)
    assert not bench.target.exists()


@dataclass(frozen=True)
class _Decided:
    verb: str | None = "approve"
    shown_sha256: str | None = "b" * 64
    resolved_by: str = "yasin"
    ts: str = TS
    note: str | None = None


@dataclass(frozen=True)
class _Signed:
    record_sha256: str
    item_id: str = "run-1-DRAWING-plate-0000000000000000"
    item_sha256: str = "b" * 64
    part: str = "plate"
    geometry_hash: str = PLATE_HASH
    decision: _Decided | None = _Decided()


@dataclass(frozen=True)
class _Says:
    """An answer that says released, whatever stands behind it."""

    sign_off: _Signed | None
    released: bool = True
    why: str = "said so"


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({}, None),
        ({"record_sha256": "c" * 64}, "binds other bytes"),
        ({"part": "bracket"}, "another part or another geometry"),
        ({"geometry_hash": "sha256:" + "0" * 64}, "another part or another geometry"),
        ({"decision": None}, "names no decided item"),
        ({"decision": _Decided(verb="reject")}, "not an approve taken on the item's own line"),
        ({"decision": _Decided(verb=None)}, "not an approve taken on the item's own line"),
        (
            {"decision": _Decided(shown_sha256="c" * 64)},
            "not an approve taken on the item's own line",
        ),
        ({"decision": _Decided(shown_sha256=None)}, "not an approve taken on the item's own line"),
    ],
    ids=[
        "as the queue gives it",
        "other bytes",
        "another part",
        "another geometry",
        "no decision",
        "a reject",
        "free text",
        "another line's digest",
        "no digest",
    ],
)
def test_an_answer_that_says_released_is_still_held_to_the_bytes_in_hand(
    bench: Bench, change: dict[str, Any], why: str | None
) -> None:
    drawing = drawing_of(bench.record)
    signed = replace(_Signed(record_sha256=drawing.record.sha256), **change)
    said = why_refused(drawing, _Says(sign_off=signed))
    if why is None:
        assert said is None
        assert release_of(drawing, _Says(sign_off=signed)).item.item_id == signed.item_id
        return
    assert said is not None and why in said
    with pytest.raises(ReleaseRefusedError, match=why):
        write_release(bench.record, _Says(sign_off=signed))
    assert not bench.target.exists()


def test_an_answer_that_says_released_with_no_item_releases_nothing(bench: Bench) -> None:
    with pytest.raises(ReleaseRefusedError, match="names no decided item"):
        write_release(bench.record, _Says(sign_off=None))
    assert not bench.target.exists()


def test_an_answer_that_is_no_record_releases_nothing(bench: Bench) -> None:
    signed = _Signed(
        record_sha256=bench.sha(), item_sha256="short", decision=_Decided("approve", "short")
    )
    with pytest.raises(ReleaseRefusedError, match="is not a record"):
        write_release(bench.record, _Says(sign_off=signed))
    assert not bench.target.exists()


# -- the file is a copy, never the signature -----------------------------------------------------


def _forged_file(bench: Bench) -> None:
    """A release file as a writer of the folder could make it, with no approve behind it."""
    drawing = drawing_of(bench.record)
    release = release_of(drawing, _Says(sign_off=_Signed(record_sha256=drawing.record.sha256)))
    bench.target.write_text(render(release), encoding="utf-8")


def _asked(bench: Bench) -> ReleaseState:
    item_id, sha = claim_of(read_release(bench.target))
    return released(
        bench.run, "plate", bench.sha(), claimed=ReleaseClaim(item_id=item_id, record_sha256=sha)
    )


def test_a_forged_release_file_with_no_item_is_a_mismatch_and_releases_nothing(
    bench: Bench,
) -> None:
    _forged_file(bench)
    state = _asked(bench)
    assert (state.standing, state.released) == ("mismatch", False)
    # And the release command, which asks the queue and never the file, still refuses.
    before = bench.target.read_bytes()
    with pytest.raises(ReleaseRefusedError, match="holds no release item"):
        write_release(bench.record, bench.standing())
    assert bench.target.read_bytes() == before


def test_a_forged_file_beside_an_open_or_rejected_item_releases_nothing(bench: Bench) -> None:
    item = bench.list_item()
    _forged_file(bench)
    assert _asked(bench).standing == "mismatch"
    bench.decide(item, "reject", "not yet")
    assert not _asked(bench).released


def test_a_release_file_left_from_the_old_drawing_does_not_release_the_one_made_again(
    bench: Bench,
) -> None:
    bench.decide(bench.list_item(), "approve")
    write_release(bench.record, bench.standing())
    assert _asked(bench).released
    bench.make_again()
    state = _asked(bench)
    assert (state.standing, state.released) == ("mismatch", False)


# -- the files ----------------------------------------------------------------------------------


def test_a_release_file_s_name_that_is_a_link_is_never_written_through(bench: Bench) -> None:
    bench.decide(bench.list_item(), "approve")
    elsewhere = bench.record.parent.parent / "elsewhere.json"
    elsewhere.write_text("{}", encoding="utf-8")
    bench.target.symlink_to(elsewhere)
    with pytest.raises(ReleaseRefusedError, match="is not replaced"):
        write_release(bench.record, bench.standing())
    assert elsewhere.read_text(encoding="utf-8") == "{}"


def test_a_record_that_is_a_link_or_no_drawing_s_record_is_not_bound(bench: Bench) -> None:
    link = bench.record.parent / "linked.drawing.json"
    link.symlink_to(bench.record)
    with pytest.raises(RecordError, match="is not a file"):
        drawing_of(link)
    with pytest.raises(RecordError, match="not a drawing's record"):
        drawing_of(bench.copy.part)
    with pytest.raises(RecordError, match="is not a file"):
        drawing_of(bench.record.parent / "absent.drawing.json")


def test_a_record_of_a_later_layout_is_bound_by_its_bytes_all_the_same(bench: Bench) -> None:
    def later(record: dict[str, Any]) -> None:
        record["schema"] = 2
        record["datum"] = {"letter": "A"}

    bench.copy.record(later)
    drawing = drawing_of(bench.record)
    assert (drawing.part, drawing.geometry_hash) == ("plate", PLATE_HASH)
    bench.decide(bench.list_item(), "approve")
    assert write_release(bench.record, bench.standing()) == bench.target


def test_a_file_that_is_not_a_release_file_is_not_read_as_one(bench: Bench) -> None:
    with pytest.raises(RecordError, match="not a release file"):
        read_release(bench.record)
    bench.decide(bench.list_item(), "approve")
    written = write_release(bench.record, bench.standing())
    data = json.loads(written.read_text(encoding="utf-8"))
    data["signed"] = True
    written.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RecordError, match="not a release file"):
        read_release(written)
    with pytest.raises(RecordError, match="is not a file"):
        read_release(written.parent / "absent.release.json")
