"""``physgate queue list`` says, for each open item, what each decision will do.

The sentences are made from the item's own consequence record and from nothing else: an item
whose approve only records says so, with the reason the record gives, before a person decides;
an item that states no consequence is listed exactly as before. The record is never changed.
The same sentences are read by the operator UI's own rows from one fixture, so a change to
either copy that the other does not follow fails a row.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_a_choice_on_a_failed_contract_reopens_the_other_module import (
    again,
    choose,
    opened,
)
from test_a_failed_contract_is_ruled_by_clause_and_goes_to_a_person_as_one_item import (
    ITEM,
    escaped,
)
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import FW
from test_a_reopen_supersedes_the_other_items_on_its_module import BOTH_LOW, HALF, OTHER

from physgate.cli import main
from physgate.orchestrator.exceptions import CorruptEventLogError
from physgate.orchestrator.queue import (
    QUEUE_NAME,
    ApprovalQueue,
    QueueItem,
    queue_listing,
    read_queue,
    sign_off_consequence,
)
from physgate.orchestrator.queue_words import decision_sentences
from physgate.orchestrator.repair import fix_instruction
from physgate.orchestrator.sign_off import SignOffReject
from physgate.reviewers.packet import fits_one_read

SAYS = "what_each_decision_does"
FIXTURE = Path(__file__).parents[2] / "fixtures" / "queue_sentences.json"
ROWS: list[dict[str, Any]] = json.loads(FIXTURE.read_text())


#: What an item raised after its run's end binds besides; no other item binds either.
_BOUND: dict[str, dict[str, Any]] = {
    "drawing_release": {
        "drawing": {
            "part": "plate",
            "record": "plate.drawing.json",
            "record_sha256": "a" * 64,
            "geometry_hash": "sha256:" + "b" * 64,
        }
    },
    "bom_line": {
        "bom_line": {
            "node": "electrical.motor_driver",
            "part_number": None,
            "quantity": None,
            "failed": [{"rule": "availability", "message": "none in stock"}],
            "sheet_sha256": "a" * 64,
            "role": "electrical",
            "compared_with_sheet": None,
        }
    },
}


def _item(consequence: dict[str, Any] | None, source: str = "review_unavailable") -> QueueItem:
    return QueueItem.model_validate_json(
        json.dumps(
            {
                "item_id": "run-1-s1",
                "ts": "2026-11-16T09:00:00.000000Z",
                "run_id": "run-1",
                "subtask_id": "s1",
                "source": source,
                "decision_required": "Decide.",
                "artefact_diff": "",
                "triggering_finding": "no verdict",
                "quantities": [],
                "trajectories": [] if source in _BOUND else ["sessions/s-1/stdout.jsonl"],
                "consequence": consequence,
                **_BOUND.get(source, {}),
            }
        )
    )


def _printed(run: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    capsys.readouterr()
    assert main(["queue", "list", "--run-dir", str(run)]) == 0
    printed: dict[str, Any] = json.loads(capsys.readouterr().out)
    return printed


def _as_printed(listing: dict[str, object]) -> dict[str, Any]:
    """``listing`` as the command prints it: JSON, with tuples as lists."""
    return json.loads(json.dumps(listing, sort_keys=True))  # type: ignore[no-any-return]


def _run_with(tmp_path: Path, *items: QueueItem) -> Path:
    run = tmp_path / "run"
    run.mkdir()
    queue = ApprovalQueue(run / QUEUE_NAME)
    for one in items:
        queue.add(one)
    return run


@pytest.mark.parametrize("row", ROWS, ids=[r["name"] for r in ROWS])
def test_every_sentence_is_the_one_the_shared_fixture_holds(row: dict[str, Any]) -> None:
    said = decision_sentences(_item(row["consequence"], row["source"]))
    assert said == row["sentences"]


def test_no_sentence_blames_the_note_alone_for_an_order_too_long_to_review() -> None:
    # The order quotes the reviewer's finding, or the values, whole: with a short note it is too
    # long all the same, so a person told to shorten the note would still end the subtask.
    order = fix_instruction(1, "the plant is not linear " * 900, (), "use the linear one")
    assert not fits_one_read(order.encode())
    said = [s for row in ROWS for s in (row["sentences"] or {}).values() if "too long" in s]
    assert said
    for sentence in said:
        assert "your note makes" not in sentence
        assert "the order, which quotes" in sentence or "the order to reopen it" in sentence


@pytest.mark.parametrize("reject", ["used", "spent", "closed"])
def test_a_sign_off_s_reject_that_orders_no_fix_is_not_said_to_change_nothing(
    reject: SignOffReject,
) -> None:
    # It withdraws an earlier signature of the same values, so the module is not complete on it.
    consequence = sign_off_consequence(reject).model_dump(mode="json")
    said = decision_sentences(_item(consequence, "sign_off"))
    assert said is not None
    assert "It will not change anything in the run" not in said["reject"]
    assert "No earlier signature of the values it shows counts" in said["reject"]
    assert "the module stays not complete" in said["reject"]


@pytest.mark.parametrize("row", ROWS[:3] + ROWS[10:12], ids=lambda r: r["name"])
def test_the_listing_prints_those_sentences_and_changes_nothing_else(
    row: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = _run_with(tmp_path, _item(row["consequence"], row["source"]))
    printed = _printed(run, capsys)
    (entry,) = printed["open"]
    assert entry.get(SAYS) == row["sentences"]
    # The served listing is the same lines: the sentences are all the command adds.
    served = _as_printed(queue_listing(run))
    plain = {k: v for k, v in entry.items() if k != SAYS}
    assert {**printed, "open": [plain]} == served


def test_an_item_that_states_no_consequence_is_listed_exactly_as_before(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = _run_with(tmp_path, _item(None))
    printed = _printed(run, capsys)
    assert printed == _as_printed(queue_listing(run))
    (entry,) = printed["open"]
    assert "consequence" not in entry
    assert SAYS not in entry


def test_the_record_is_not_changed_by_listing_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = _run_with(tmp_path, _item(ROWS[1]["consequence"], ROWS[1]["source"]))
    before = (run / QUEUE_NAME).read_bytes()
    _printed(run, capsys)
    assert (run / QUEUE_NAME).read_bytes() == before


def test_a_superseded_contract_item_says_nothing_of_what_a_choice_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Both of fw's pairs fail and each has an item; a choice on the first reopens fw. The
    # control module's own sign-off item sits in the same queue, so the contract items are
    # told apart by source.
    rig = opened(tmp_path, monkeypatch, writes={FW: [BOTH_LOW]}, mended={FW: HALF})
    contract = [i.item_id for i in read_queue(rig.run_dir).items if i.source != "sign_off"]
    assert contract == [ITEM, OTHER]
    choose(rig.run_dir, "producer")
    assert escaped(lambda: again(rig, monkeypatch)) is None
    stored = next(i for i in read_queue(rig.run_dir).items if i.item_id == OTHER)
    # The line still says a choice reopens a module; the run will not do that.
    assert stored.consequence is not None and stored.consequence.on_choose is not None
    assert "reopen" in stored.consequence.on_choose.values()
    entries = {e["item_id"]: e for e in _printed(rig.run_dir, capsys)["open"]}
    assert OTHER in entries
    assert SAYS not in entries[OTHER]
    assert entries[OTHER]["why_no_sentences"] == (
        "a reopen superseded this item, so a decision on it is only recorded"
    )


def test_a_log_that_cannot_be_replayed_says_why_no_item_has_sentences(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run = _run_with(tmp_path, _item(ROWS[0]["consequence"], ROWS[0]["source"]))
    (run / "events.jsonl").write_bytes(b"")

    def refuse(_events: object) -> object:
        msg = "the run-event log does not replay as a run"
        raise CorruptEventLogError(msg)

    monkeypatch.setattr("physgate.orchestrator.queue_words.replay", refuse)
    (entry,) = _printed(run, capsys)["open"]
    assert SAYS not in entry
    assert entry["why_no_sentences"] == (
        "the run's log could not be replayed, so what a decision does is not stated"
    )
