"""A drawing's release item binds the bytes of its record, and every older line reads as it did.

ARCH-110 asks a person's signature before a drawing is released. The item a drawing waits on is
of a source of its own, which no run raises: it carries the part, the record's file name, the
sha256 of the record's bytes and the geometry hash as data in its line, so the digest a decision
is bound to (ARCH-133) covers them. A drawing made again has another sha256 and another item.

Nothing an older run wrote changes: an item of any other source is written in exactly the bytes
it had, links at least one trajectory as it always did, and binds no drawing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from physgate.orchestrator.exceptions import QueueError
from physgate.orchestrator.queue import (
    DRAWING,
    INTEGRATION,
    QUEUE_NAME,
    ApprovalQueue,
    DrawingBound,
    ItemConsequence,
    QueueItem,
    QueueSource,
    drawing_release_consequence,
    drawing_release_item,
    drawing_release_item_id,
    is_drawing_release_id,
    item_sha256,
    parts_consequence,
    read_queue,
    sign_off_consequence,
)
from physgate.orchestrator.queue_words import NOTE, decision_sentences

TS = "2026-11-30T12:00:00.000000Z"
SHA = "3f" * 32
AGAIN = "a7" * 32
GEOMETRY = "sha256:" + "5c" * 32
BOUND = DrawingBound(
    part="plate", record="plate.drawing.json", record_sha256=SHA, geometry_hash=GEOMETRY
)
STREAM = "sessions/sess-1/stdout.jsonl"

#: Four lines in the form the code before drawings had items wrote them (its keys, their order,
#: what it leaves out), taken from that code's own output: an item that states no consequence, a
#: sign-off's with its words shortened, an integration failure's and a part's.
OLDER_LINES = (
    '{"item_id":"run-1-s1","ts":"2026-09-26T12:00:00.000000Z","kind":"item","run_id":"run-1",'
    '"subtask_id":"s1","source":"repair_budget_exhausted","decision_required":"Subtask s1 was '
    "rejected on all 3 attempts. Decide whether to accept the last attempt as it stands, rewrite "
    'the subtask\'s specification, or split the subtask.","artefact_diff":"diff --git a/x b/x\\n",'
    '"triggering_finding":"third","quantities":[{"node_id":"motor.left","name":"stall_current",'
    '"value":3.1,"unit":"A"}],"trajectories":["sessions/a/stdout.jsonl","sessions/b/stdout.jsonl",'
    '"sessions/c/stdout.jsonl"]}',
    '{"item_id":"run-1-SIGNOFF-m1","ts":"2026-09-26T12:00:00.000000Z","kind":"item",'
    '"run_id":"run-1","subtask_id":"m1","source":"sign_off","decision_required":"Module m1 of '
    'the control role owes a sign-off.","artefact_diff":"Node n (revision 3): no quantity.",'
    '"triggering_finding":"The module merged its subtask m1 at attempt 1.","quantities":[],'
    '"trajectories":["sessions/a/stdout.jsonl"],"consequence":{"attempt":null,'
    '"attempt_commit":null,"on_approve":"sign","on_reject":"reopen_fix","why_record_only":null,'
    '"confirmed_indicators":[],"scan_hits":[]}}',
    '{"item_id":"run-1-integration","ts":"2026-09-26T12:00:00.000000Z","kind":"item",'
    '"run_id":"run-1","subtask_id":"integration","source":"gate_escalation",'
    '"decision_required":"Decide.","artefact_diff":"The run branch.",'
    '"triggering_finding":"power is not balanced","quantities":[],'
    '"trajectories":["sessions/a/stdout.jsonl","sessions/b/stdout.jsonl"],"consequence":'
    '{"attempt":null,"attempt_commit":null,"on_approve":"record_only","on_reject":"record_only",'
    '"why_record_only":"source","confirmed_indicators":[],"scan_hits":[]}}',
    '{"item_id":"run-1-parts-1","ts":"2026-09-26T12:00:00.000000Z","kind":"item",'
    '"run_id":"run-1","subtask_id":"parts","source":"parts","decision_required":"Part 1 of 1.",'
    '"artefact_diff":"The plan.","triggering_finding":"The run asks.","quantities":[],'
    '"trajectories":["decomposition/stdout.jsonl"],"consequence":{"attempt":null,'
    '"attempt_commit":null,"on_approve":"record_only","on_reject":"record_only",'
    '"why_record_only":"source","confirmed_indicators":[],"scan_hits":[],'
    '"on_choose":{"have":"declare","make":"declare","find":"find"}}}',
)
OLDER_SOURCES: tuple[QueueSource, ...] = (
    "gate_escalation",
    "repair_budget_exhausted",
    "review_unavailable",
    "review_blocked",
    "arbitration",
    "escalation_decision",
    "contract",
    "plan_review",
    "parts",
    "sign_off",
)


def drawing_item(
    bound: DrawingBound = BOUND, trajectories: tuple[str, ...] = (), run_id: str = "run-1"
) -> QueueItem:
    return drawing_release_item(
        item_id=drawing_release_item_id(run_id, bound),
        run_id=run_id,
        bound=bound,
        trajectories=trajectories,
        ts=TS,
    )


def older_item(source: QueueSource, **changed: Any) -> dict[str, Any]:
    """An item of ``source`` as data, with the consequence its kind needs to be read at all."""
    consequence: ItemConsequence | None = None
    if source == "parts":
        consequence = parts_consequence()
    elif source == "sign_off":
        consequence = sign_off_consequence("reopen")
    fields: dict[str, Any] = {
        "item_id": f"run-1-{source}",
        "ts": TS,
        "run_id": "run-1",
        "subtask_id": "s1",
        "source": source,
        "decision_required": "Decide.",
        "artefact_diff": "a diff",
        "triggering_finding": "a finding",
        "quantities": (),
        "trajectories": (STREAM,),
        "consequence": consequence,
    }
    return fields | changed


# -- what the item is --------------------------------------------------------------------------


def test_the_item_names_the_part_the_record_and_its_sha256_and_carries_them_as_data() -> None:
    item = drawing_item()
    assert item.source == "drawing_release"
    assert item.drawing == BOUND
    assert item.item_id == f"run-1-{DRAWING}-plate-{SHA[:16]}"
    for said in (item.decision_required, item.artefact_diff):
        assert "plate" in said and SHA in said
    assert "plate.drawing.json" in item.artefact_diff and GEOMETRY in item.artefact_diff
    assert "ARCH-110" in item.triggering_finding
    assert item.quantities == () and item.trajectories == ()
    # About no one subtask of the run, by the marker a run already reads so.
    assert item.subtask_id == INTEGRATION
    line = json.loads(item.model_dump_json())
    assert line["drawing"] == {
        "part": "plate",
        "record": "plate.drawing.json",
        "record_sha256": SHA,
        "geometry_hash": GEOMETRY,
    }


def test_its_line_is_read_back_as_written_and_its_digest_moves_with_the_bytes_it_binds(
    tmp_path: Path,
) -> None:
    path = tmp_path / QUEUE_NAME
    queue = ApprovalQueue(path)
    first, second = drawing_item(), drawing_item(BOUND.model_copy(update={"record_sha256": AGAIN}))
    queue.add(first)
    queue.add(second)
    view = read_queue(tmp_path)
    assert view.items == (first, second)
    lines = path.read_bytes().splitlines()
    assert [view.digests[i.item_id] for i in view.items] == [item_sha256(line) for line in lines]
    # The record's sha256 is in the line, so the digest a decision binds covers it.
    assert view.digests[first.item_id] != view.digests[second.item_id]
    forged = lines[0].replace(SHA.encode(), AGAIN.encode())
    assert item_sha256(forged) != view.digests[first.item_id]


def test_a_drawing_made_again_is_another_item_and_the_same_drawing_is_the_same_one() -> None:
    again = BOUND.model_copy(update={"record_sha256": AGAIN})
    assert drawing_release_item_id("run-1", again) != drawing_release_item_id("run-1", BOUND)
    assert drawing_release_item_id("run-1", BOUND) == drawing_item().item_id
    other_part = BOUND.model_copy(update={"part": "bracket"})
    assert drawing_release_item_id("run-1", other_part) != drawing_release_item_id("run-1", BOUND)


def test_the_same_drawing_is_never_listed_twice(tmp_path: Path) -> None:
    queue = ApprovalQueue(tmp_path / QUEUE_NAME)
    queue.add(drawing_item())
    with pytest.raises(QueueError, match="listed twice"):
        queue.add(drawing_item())


@pytest.mark.parametrize(
    ("item_id", "is_one"),
    [
        (f"run-1-{DRAWING}-plate-{SHA[:16]}", True),
        (f"a-b_c-{DRAWING}-wheel-hub_2-{AGAIN[:16]}", True),
        ("run-1-integration", False),
        ("run-1-SIGNOFF-m1", False),
        (f"run-1-{DRAWING}-plate-{SHA[:15]}", False),
        (f"run-1-{DRAWING}-plate-{SHA[:16]}-r2", False),
        (f"run-1-{DRAWING.lower()}-plate-{SHA[:16]}", False),
        (f"run-1-{DRAWING}-Plate-{SHA[:16]}", False),
        (f"{DRAWING}-plate-{SHA[:16]}", False),
    ],
)
def test_a_drawing_s_item_id_is_told_by_its_form(item_id: str, is_one: bool) -> None:
    assert is_drawing_release_id(item_id) is is_one


def test_an_item_id_is_made_of_a_plain_run_id() -> None:
    with pytest.raises(QueueError, match="plain identifiers"):
        drawing_release_item_id("run/../1", BOUND)


@pytest.mark.parametrize(
    "changed",
    [
        {"part": "Plate"},
        {"part": "../plate"},
        {"part": ""},
        {"record": "../plate.drawing.json"},
        {"record": "plate\n.drawing.json"},
        {"record_sha256": SHA[:-1]},
        {"record_sha256": SHA.upper()},
        {"geometry_hash": "5c" * 32},
    ],
)
def test_what_an_item_binds_is_held_to_its_form(changed: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        DrawingBound.model_validate(BOUND.model_dump() | changed)


def test_a_transcript_the_command_names_is_linked_and_none_is_needed() -> None:
    assert drawing_item(trajectories=(STREAM,)).trajectories == (STREAM,)
    assert drawing_item().trajectories == ()


# -- what each verb does, as the item and the words say it --------------------------------------


def test_both_verbs_record_only_in_the_run_and_the_words_say_what_reads_the_signature() -> None:
    item = drawing_item()
    assert item.consequence == drawing_release_consequence()
    assert (item.consequence.on_approve, item.consequence.on_reject) == (
        "record_only",
        "record_only",
    )
    assert item.consequence.why_record_only == "source"
    said = decision_sentences(item)
    assert said is not None and set(said) == {"approve", "reject", "note"}
    assert "signs off this drawing" in said["approve"] and "sha256" in said["approve"]
    assert "release command" in said["approve"] and "Nothing in the run changes" in said["approve"]
    assert "not released" in said["reject"] and "release command refuses" in said["reject"]
    assert said["note"] == NOTE


@pytest.mark.parametrize(
    "consequence",
    [
        sign_off_consequence("reopen"),
        ItemConsequence(
            attempt=1,
            attempt_commit="a" * 40,
            on_approve="merge_attempt",
            on_reject="end_subtask",
            why_record_only=None,
            confirmed_indicators=(),
            scan_hits=(),
        ),
        ItemConsequence(
            attempt=None,
            attempt_commit=None,
            on_approve="release",
            on_reject="end_run",
            why_record_only=None,
            confirmed_indicators=(),
            scan_hits=(),
        ),
    ],
    ids=["sign", "merge", "release"],
)
def test_a_drawing_s_item_never_says_a_verb_acts_in_the_run(consequence: ItemConsequence) -> None:
    fields = drawing_item().model_dump() | {"consequence": consequence}
    with pytest.raises(ValidationError, match="nothing in a run acts"):
        QueueItem(**fields)


def test_a_drawing_s_item_without_what_it_binds_is_no_item() -> None:
    fields = drawing_item().model_dump() | {"drawing": None}
    with pytest.raises(ValidationError, match="binds its drawing"):
        QueueItem(**fields)


# -- every older line and every older rule, as they were -----------------------------------------


@pytest.mark.parametrize("line", OLDER_LINES, ids=["legacy", "sign_off", "integration", "parts"])
def test_an_older_item_s_line_is_read_and_written_back_in_exactly_its_bytes(
    tmp_path: Path, line: str
) -> None:
    (tmp_path / QUEUE_NAME).write_bytes(line.encode() + b"\n")
    view = read_queue(tmp_path)
    (item,) = view.items
    assert item.drawing is None
    assert item.model_dump_json() == line
    assert view.digests[item.item_id] == item_sha256(line.encode())
    assert '"drawing"' not in item.model_dump_json()


def test_the_older_lines_and_a_drawing_s_item_are_read_from_one_file(tmp_path: Path) -> None:
    path = tmp_path / QUEUE_NAME
    path.write_bytes("".join(line + "\n" for line in OLDER_LINES).encode())
    queue = ApprovalQueue(path)
    queue.add(drawing_item())
    view = read_queue(tmp_path)
    assert [i.source for i in view.items] == [
        "repair_budget_exhausted",
        "sign_off",
        "gate_escalation",
        "parts",
        "drawing_release",
    ]
    assert path.read_bytes().splitlines()[:4] == [line.encode() for line in OLDER_LINES]


@pytest.mark.parametrize("source", OLDER_SOURCES)
def test_an_item_of_another_source_is_written_with_no_drawing_field(source: QueueSource) -> None:
    # Made here, not read from a file: the line it is written as holds no field for a drawing,
    # not even an empty one, so it is the line a writer before the binding wrote.
    written = QueueItem(**older_item(source)).model_dump_json()
    assert '"drawing"' not in written
    assert "drawing" not in json.loads(written)


@pytest.mark.parametrize("source", OLDER_SOURCES)
def test_no_other_source_s_item_binds_a_drawing(source: QueueSource) -> None:
    QueueItem(**older_item(source))
    with pytest.raises(ValidationError, match="binds its drawing"):
        QueueItem(**older_item(source, drawing=BOUND))


@pytest.mark.parametrize("source", OLDER_SOURCES)
def test_every_other_source_s_item_links_a_trajectory_as_it_always_did(
    source: QueueSource,
) -> None:
    with pytest.raises(ValidationError, match="links at least one trajectory"):
        QueueItem(**older_item(source, trajectories=()))


@pytest.mark.parametrize("source", OLDER_SOURCES)
def test_a_line_with_no_trajectory_is_still_refused_where_it_is_read(
    tmp_path: Path, source: QueueSource
) -> None:
    line = json.loads(QueueItem(**older_item(source)).model_dump_json())
    line["trajectories"] = []
    (tmp_path / QUEUE_NAME).write_bytes(json.dumps(line, separators=(",", ":")).encode() + b"\n")
    with pytest.raises(QueueError, match="could not have written"):
        read_queue(tmp_path)


def test_the_words_of_an_older_record_only_item_are_as_they_were() -> None:
    (item,) = [QueueItem.model_validate_json(OLDER_LINES[2])]
    said = decision_sentences(item)
    assert said == {
        "approve": (
            "Approving records your decision and closes this item for good. It will not merge "
            "or change anything, because for an item of this kind a decision is recorded and "
            "changes nothing in the run."
        ),
        "reject": (
            "Rejecting records your decision and closes this item for good. It will not change "
            "anything in the run, because for an item of this kind a decision is recorded and "
            "changes nothing in the run."
        ),
        "note": NOTE,
    }
