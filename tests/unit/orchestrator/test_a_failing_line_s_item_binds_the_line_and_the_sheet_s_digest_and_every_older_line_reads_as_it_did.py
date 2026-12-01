"""A failing line's item binds its line and the sheet's digest; every older line reads as it did.

ARCH-120 sends a line of the bill of materials that fails its check back to the electrical role.
The item such a line waits on is of a source of its own, which no run raises: it carries the
line's plan node id, the plan's part number and count, the rules it failed and the sha256 of the
price sheet as data in its line, so the digest a decision is bound to (ARCH-133) covers them.
The same line checked against another sheet, or failing otherwise, is another item.

Nothing an older run wrote changes: an item of any other source, a drawing's among them, is
written in exactly the bytes it had, links a trajectory as it always did, and binds no line.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from physgate.orchestrator.exceptions import QueueError
from physgate.orchestrator.plan import PieceCount
from physgate.orchestrator.queue import (
    AFTER_RUN_SOURCES,
    BOM,
    INTEGRATION,
    QUEUE_NAME,
    ApprovalQueue,
    BomLineBound,
    DrawingBound,
    FailedRule,
    ItemConsequence,
    QueueItem,
    QueueSource,
    bom_line_consequence,
    bom_line_item,
    bom_line_item_id,
    bom_line_sha256,
    drawing_release_item,
    drawing_release_item_id,
    is_bom_line_id,
    is_drawing_release_id,
    item_sha256,
    parts_consequence,
    read_queue,
    sign_off_consequence,
)
from physgate.orchestrator.queue_words import NOTE, decision_sentences

TS = "2026-12-01T12:00:00.000000Z"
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
STREAM = "sessions/sess-1/stdout.jsonl"
DRAWING = DrawingBound(
    part="plate",
    record="plate.drawing.json",
    record_sha256="3f" * 32,
    geometry_hash="sha256:" + "5c" * 32,
)

#: Five lines in the form the code before a failing line had an item wrote them (its keys, their
#: order, what it leaves out), taken from that code's own output: an item that states no
#: consequence, a sign-off's, an integration failure's, a part's and a drawing's release item.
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
    '{"item_id":"run-1-DRAWING-plate-3f3f3f3f3f3f3f3f","ts":"2026-11-30T12:00:00.000000Z",'
    '"kind":"item","run_id":"run-1","subtask_id":"integration","source":"drawing_release",'
    '"decision_required":"Sign the drawing.","artefact_diff":"The drawing\'s record.",'
    '"triggering_finding":"A drawing is not released without a signature.","quantities":[],'
    '"trajectories":[],"consequence":{"attempt":null,"attempt_commit":null,'
    '"on_approve":"record_only","on_reject":"record_only","why_record_only":"source",'
    '"confirmed_indicators":[],"scan_hits":[]},"drawing":{"part":"plate",'
    '"record":"plate.drawing.json","record_sha256":"' + "3f" * 32 + '",'
    '"geometry_hash":"sha256:' + "5c" * 32 + '"}}',
)
OLDER_IDS = ["legacy", "sign_off", "integration", "parts", "drawing"]
#: Every source a run raises: each links a trajectory and binds neither a drawing nor a line.
RUN_SOURCES: tuple[QueueSource, ...] = (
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


def line_item(bound: BomLineBound = BOUND, run_id: str = "run-1") -> QueueItem:
    return bom_line_item(item_id=bom_line_item_id(run_id, bound), run_id=run_id, bound=bound, ts=TS)


def drawing_item() -> QueueItem:
    return drawing_release_item(
        item_id=drawing_release_item_id("run-1", DRAWING), run_id="run-1", bound=DRAWING, ts=TS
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


def test_the_item_names_the_line_the_failing_fact_and_the_sheet_and_carries_them_as_data() -> None:
    item = line_item()
    assert item.source == "bom_line" and item.bom_line == BOUND
    assert item.item_id == f"run-1-{BOM}-{bom_line_sha256(BOUND)[:16]}"
    # Addressed to the electrical role, with the failing fact named (ARCH-120).
    assert item.decision_required.startswith("For the electrical role: ")
    assert "electrical.motor_driver" in item.decision_required
    assert "DRV8833PWPR" in item.decision_required and "2 needed" in item.decision_required
    assert "lead time: 9 week to Norway is above the four-week limit" in item.artefact_diff
    assert SHEET in item.artefact_diff
    assert "ARCH-120" in item.triggering_finding and "lead time" in item.triggering_finding
    # Nothing is ordered, and the item says so where the person reads it.
    assert "neither orders a part" in item.decision_required
    assert "cannot order (ARCH-121)" in item.triggering_finding
    assert item.quantities == () and item.trajectories == ()
    # About no one subtask of the run, by the marker a run already reads so.
    assert item.subtask_id == INTEGRATION
    line = json.loads(item.model_dump_json())
    assert line["bom_line"] == {
        "node": "electrical.motor_driver",
        "part_number": "DRV8833PWPR",
        "quantity": {"value": 2, "unit": "1"},
        "failed": [
            {"rule": "lead_time", "message": "9 week to Norway is above the four-week limit"}
        ],
        "sheet_sha256": SHEET,
        "role": "electrical",
        "compared_with_sheet": "same",
    }
    assert "drawing" not in line


def test_a_line_with_no_part_number_and_no_count_says_so_and_is_still_an_item() -> None:
    bare = BOUND.model_copy(
        update={"part_number": None, "quantity": None, "compared_with_sheet": "not chosen"}
    )
    item = line_item(bare)
    assert "no part number chosen" in item.decision_required
    assert "needed" not in item.decision_required
    line = json.loads(item.model_dump_json())["bom_line"]
    assert line["part_number"] is None and line["quantity"] is None


def test_its_line_is_read_back_as_written_and_its_digest_moves_with_the_sheet_it_binds(
    tmp_path: Path,
) -> None:
    path = tmp_path / QUEUE_NAME
    queue = ApprovalQueue(path)
    first, second = line_item(), line_item(BOUND.model_copy(update={"sheet_sha256": OTHER_SHEET}))
    queue.add(first)
    queue.add(second)
    view = read_queue(tmp_path)
    assert view.items == (first, second)
    lines = path.read_bytes().splitlines()
    assert [view.digests[i.item_id] for i in view.items] == [item_sha256(line) for line in lines]
    assert view.digests[first.item_id] != view.digests[second.item_id]
    forged = lines[0].replace(SHEET.encode(), OTHER_SHEET.encode())
    assert item_sha256(forged) != view.digests[first.item_id]


@pytest.mark.parametrize(
    "changed",
    [
        {"sheet_sha256": OTHER_SHEET},
        {"failed": (GONE,)},
        {"failed": (LATE, GONE)},
        {"node": "electrical.battery_pack"},
        {"part_number": "DRV8833PWP"},
        {"part_number": None},
        {"quantity": PieceCount(value=3, unit="1")},
    ],
    ids=["sheet", "rule", "more_rules", "node", "part_number", "no_number", "count"],
)
def test_a_line_that_binds_anything_else_is_another_item_and_the_same_one_is_the_same(
    changed: dict[str, Any],
) -> None:
    other = BOUND.model_copy(update=changed)
    assert bom_line_item_id("run-1", other) != bom_line_item_id("run-1", BOUND)
    assert bom_line_item_id("run-1", BOUND) == line_item().item_id


def test_the_same_line_is_never_listed_twice(tmp_path: Path) -> None:
    queue = ApprovalQueue(tmp_path / QUEUE_NAME)
    queue.add(line_item())
    with pytest.raises(QueueError, match="listed twice"):
        queue.add(line_item())


HEX = "0123456789abcdef"


@pytest.mark.parametrize(
    ("item_id", "is_one"),
    [
        (f"run-1-{BOM}-{HEX}", True),
        (f"a-b_c-{BOM}-{HEX}", True),
        ("run-1-integration", False),
        ("run-1-SIGNOFF-m1", False),
        (f"run-1-{BOM}-{HEX[:15]}", False),
        (f"run-1-{BOM}-{HEX}-r2", False),
        (f"run-1-{BOM.lower()}-{HEX}", False),
        (f"run-1-{BOM}-{HEX.upper()}", False),
        (f"{BOM}-{HEX}", False),
        # A drawing's id is never a failing line's, and a failing line's never a drawing's.
        (f"run-1-DRAWING-plate-{HEX}", False),
        (f"run-1-DRAWING-bom-{HEX}", False),
    ],
)
def test_a_failing_line_s_item_id_is_told_by_its_form(item_id: str, is_one: bool) -> None:
    assert is_bom_line_id(item_id) is is_one


def test_a_failing_line_s_id_and_a_drawing_s_never_read_as_each_other() -> None:
    assert is_bom_line_id(line_item().item_id) and not is_drawing_release_id(line_item().item_id)
    assert is_drawing_release_id(drawing_item().item_id)
    assert not is_bom_line_id(drawing_item().item_id)
    # Even in a run whose own id holds the other's marker.
    odd = line_item(run_id="run-DRAWING-plate")
    assert is_bom_line_id(odd.item_id) and not is_drawing_release_id(odd.item_id)


def test_an_item_id_is_made_of_a_plain_run_id() -> None:
    with pytest.raises(QueueError, match="plain identifiers"):
        bom_line_item_id("run/../1", BOUND)


@pytest.mark.parametrize(
    "changed",
    [
        {"node": "../motor"},
        {"node": ""},
        {"part_number": " DRV8833"},
        {"part_number": "DRV\n8833"},
        {"part_number": ""},
        {"quantity": 2},
        {"quantity": {"value": 2, "unit": "kg"}},
        {"quantity": {"value": 0, "unit": "1"}},
        {"failed": ()},
        {"failed": [{"rule": "region", "message": "not judged"}]},
        {"failed": [{"rule": "lead_time", "message": "two\nlines"}]},
        {"failed": [{"rule": "lead_time", "message": ""}]},
        {"sheet_sha256": SHEET[:-1]},
        {"sheet_sha256": SHEET.upper()},
        {"role": "mechanical"},
        {"price": {"value": 12.5, "unit": "NOK"}},
        # A failing line's number stood one of three ways, and as its number is: never another
        # part's, never compared where it has none, never left unsaid where it has one.
        {"compared_with_sheet": "another part"},
        {"compared_with_sheet": "not in sheet"},
        {"compared_with_sheet": "not chosen"},
        {"compared_with_sheet": None},
        {"part_number": None},
        {"part_number": None, "compared_with_sheet": "sheet names none"},
    ],
    ids=str,
)
def test_what_an_item_binds_is_held_to_its_form(changed: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        BomLineBound.model_validate_json(json.dumps(BOUND.model_dump(mode="json") | changed))


def test_the_count_an_item_binds_is_a_value_with_its_unit_and_never_a_bare_number() -> None:
    line = json.loads(line_item().model_dump_json())["bom_line"]
    assert line["quantity"] == {"value": 2, "unit": "1"}
    line["quantity"] = 2
    with pytest.raises(ValidationError):
        BomLineBound.model_validate_json(json.dumps(line))


# -- what each verb does, as the item and the words say it --------------------------------------


def test_both_verbs_record_only_in_the_run_and_the_words_say_what_each_means() -> None:
    item = line_item()
    assert item.consequence == bom_line_consequence()
    assert (item.consequence.on_approve, item.consequence.on_reject) == (
        "record_only",
        "record_only",
    )
    assert item.consequence.why_record_only == "source"
    said = decision_sentences(item)
    assert said is not None and set(said) == {"approve", "reject", "note"}
    assert "accepts this line as it is" in said["approve"] and "required" in said["approve"]
    assert "returns this line to the electrical role" in said["reject"]
    assert "recorded for the next run" in said["reject"]
    for verb in ("approve", "reject"):
        assert "nothing is ordered" in said[verb]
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
def test_a_failing_line_s_item_never_says_a_verb_acts_in_the_run(
    consequence: ItemConsequence,
) -> None:
    fields = line_item().model_dump() | {"consequence": consequence}
    with pytest.raises(ValidationError, match="nothing in a run acts"):
        QueueItem(**fields)


def test_a_failing_line_s_item_without_what_it_binds_is_no_item() -> None:
    fields = line_item().model_dump() | {"bom_line": None}
    with pytest.raises(ValidationError, match="binds its line"):
        QueueItem(**fields)


def test_a_failing_line_s_item_links_no_trajectory() -> None:
    fields = line_item().model_dump() | {"trajectories": (STREAM,)}
    with pytest.raises(ValidationError, match="links no trajectory"):
        QueueItem(**fields)


def test_the_two_sources_no_run_raises_are_named_once() -> None:
    assert frozenset({"drawing_release", "bom_line"}) == AFTER_RUN_SOURCES


# -- every older line and every older rule, as they were -----------------------------------------


@pytest.mark.parametrize("line", OLDER_LINES, ids=OLDER_IDS)
def test_an_older_item_s_line_is_read_and_written_back_in_exactly_its_bytes(
    tmp_path: Path, line: str
) -> None:
    (tmp_path / QUEUE_NAME).write_bytes(line.encode() + b"\n")
    view = read_queue(tmp_path)
    (item,) = view.items
    assert item.bom_line is None
    assert item.model_dump_json() == line
    assert view.digests[item.item_id] == item_sha256(line.encode())
    assert '"bom_line"' not in item.model_dump_json()


def test_a_drawing_s_item_is_written_today_in_the_bytes_it_had() -> None:
    # The drawing's item as today's code builds it holds no key a failing line's item brought.
    written = json.loads(drawing_item().model_dump_json())
    assert list(written) == list(json.loads(OLDER_LINES[4]))
    assert "bom_line" not in written


def test_the_older_lines_and_a_failing_line_s_item_are_read_from_one_file(tmp_path: Path) -> None:
    path = tmp_path / QUEUE_NAME
    path.write_bytes("".join(line + "\n" for line in OLDER_LINES).encode())
    queue = ApprovalQueue(path)
    queue.add(line_item())
    view = read_queue(tmp_path)
    assert [i.source for i in view.items] == [
        "repair_budget_exhausted",
        "sign_off",
        "gate_escalation",
        "parts",
        "drawing_release",
        "bom_line",
    ]
    assert path.read_bytes().splitlines()[:5] == [line.encode() for line in OLDER_LINES]


@pytest.mark.parametrize("source", [*RUN_SOURCES, "drawing_release"])
def test_no_other_source_s_item_binds_a_line(source: QueueSource) -> None:
    fields = drawing_item().model_dump() if source == "drawing_release" else older_item(source)
    QueueItem(**fields)
    with pytest.raises(ValidationError, match="binds its line"):
        QueueItem(**(fields | {"bom_line": BOUND}))


@pytest.mark.parametrize("source", RUN_SOURCES)
def test_an_item_of_every_source_a_run_raises_is_written_with_no_key_of_a_failing_line(
    source: QueueSource,
) -> None:
    written = json.loads(QueueItem(**older_item(source)).model_dump_json())
    assert "bom_line" not in written and "drawing" not in written
    assert list(written)[:10] == [
        "item_id",
        "ts",
        "kind",
        "run_id",
        "subtask_id",
        "source",
        "decision_required",
        "artefact_diff",
        "triggering_finding",
        "quantities",
    ]


@pytest.mark.parametrize("source", RUN_SOURCES)
def test_every_source_a_run_raises_links_a_trajectory_as_it_always_did(
    source: QueueSource,
) -> None:
    with pytest.raises(ValidationError, match="links at least one trajectory"):
        QueueItem(**older_item(source, trajectories=()))


@pytest.mark.parametrize("source", RUN_SOURCES)
def test_a_line_with_no_trajectory_is_still_refused_where_it_is_read(
    tmp_path: Path, source: QueueSource
) -> None:
    line = json.loads(QueueItem(**older_item(source)).model_dump_json())
    line["trajectories"] = []
    (tmp_path / QUEUE_NAME).write_bytes(json.dumps(line, separators=(",", ":")).encode() + b"\n")
    with pytest.raises(QueueError, match="could not have written"):
        read_queue(tmp_path)


def test_the_words_of_a_drawing_s_item_and_of_an_older_item_are_as_they_were() -> None:
    said = decision_sentences(drawing_item())
    assert said is not None and "signs off this drawing" in said["approve"]
    older = decision_sentences(QueueItem.model_validate_json(OLDER_LINES[2]))
    assert older is not None and older["approve"].startswith(
        "Approving records your decision and closes this item for good."
    )
