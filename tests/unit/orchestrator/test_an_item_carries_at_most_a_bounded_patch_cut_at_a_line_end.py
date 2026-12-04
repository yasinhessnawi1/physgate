"""An item carries at most a bounded patch, cut at a line end, and the queue stays readable.

Four builders put an attempt's patch into the item they list, and an attempt that was refused
can hold exports of megabytes. Every reader refuses the items file past its cap, so a few such
items would leave a queue that can be neither read nor decided. The patch is therefore carried
whole only within a bound, and otherwise as its whole lines within it and one line that counts
what is left out. The bound is the builders', never a rule of the item as read: a line listed
earlier with a longer patch reads and is decided as it was written.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from orch_helpers import ticking_clock

from physgate.orchestrator.arbitration import Held, Standing
from physgate.orchestrator.budget import BUDGET_BEFORE_RECORDED
from physgate.orchestrator.escalation import TO_THE_QUEUE, Decision
from physgate.orchestrator.protocols import QuantityRef
from physgate.orchestrator.queue import (
    MAX_ITEM_DIFF_BYTES,
    QUEUE_NAME,
    QUEUE_READ_CAP,
    ApprovalQueue,
    QueueItem,
    arbitration_item,
    bounded_diff,
    decided_item,
    escalation_item,
    read_queue,
    record_decision,
    unavailable_item,
)
from physgate.orchestrator.repair import Finding

TS = "2026-11-30T12:00:00.000000Z"
FINDINGS = tuple(Finding(source="review", text=f"finding {n}") for n in range(3))
TRAJECTORIES = tuple(f"sessions/{n}/stdout.jsonl" for n in "abc")
NET_LINE = "(net (code 17) (name /power/VBUS) (node (ref U3) (pin 4)))\n"
CLOSING = (
    "[the patch is cut here: {bytes} more bytes in {lines} more lines are left out; the whole "
    "patch is the attempt's commit on the run's branch]\n"
)


BUS = QuantityRef(node_id="sizing.bus", name="peak_current", value=3, unit="A")


def _netlist(size: int) -> str:
    """Netlist text of exactly ``size`` bytes, in whole lines but for its last."""
    text = NET_LINE * (size // len(NET_LINE) + 1)
    return text[:size]


def _escalation(diff: str, item_id: str = "run-1-s1") -> QueueItem:
    return escalation_item(
        item_id=item_id,
        run_id="run-1",
        subtask_id="s1",
        findings=FINDINGS,
        artefact_diff=diff,
        trajectories=TRAJECTORIES,
        ts=TS,
        budget=BUDGET_BEFORE_RECORDED,
    )


def _decided(diff: str) -> QueueItem:
    decision = Decision.model_validate(
        {
            "question": TO_THE_QUEUE,
            "answer": "no",
            "confidence": 0.5,
            "backend_id": "stand_in",
            "backend_version": "s/1",
            "latency_ms": 0.0,
            "forced": False,
            "basis": "floor",
        }
    )
    return decided_item(
        item_id="run-1-s1",
        run_id="run-1",
        subtask_id="s1",
        decision=decision,
        findings=FINDINGS[:1],
        artefact_diff=diff,
        trajectories=TRAJECTORIES[:1],
        ts=TS,
        budget=BUDGET_BEFORE_RECORDED,
    )


def _arbitration(diff: str) -> QueueItem:
    return arbitration_item(
        item_id="run-1-s1",
        run_id="run-1",
        subtask_id="s1",
        attempt=1,
        fix=True,
        rulings=(
            (
                BUS,
                Held(position=BUS, source="datasheet", written_by="sizing", revision=1),
                None,
                "queue",
                Standing(gate_refused=False, counted_before=1, attempt_left=True),
            ),
        ),
        artefact_diff=diff,
        trajectories=TRAJECTORIES[:1],
        ts=TS,
        budget=BUDGET_BEFORE_RECORDED,
    )


def _unavailable(diff: str) -> QueueItem:
    return unavailable_item(
        item_id="run-1-s1",
        run_id="run-1",
        subtask_id="s1",
        attempt=1,
        source="review_unavailable",
        cause="invalid_verdict",
        detail="the verdict did not validate",
        spec_defects=(),
        artefact_diff=diff,
        trajectory=TRAJECTORIES[0],
        ts=TS,
    )


def test_a_patch_of_a_megabyte_of_netlist_text_is_cut_at_a_line_end_and_says_what_is_left_out() -> (
    None
):
    patch = _netlist(1_000_001)
    carried = _escalation(patch).artefact_diff
    body, closing = carried[: carried.rindex("[the patch is cut here")], carried.splitlines()[-1]
    assert len(body.encode()) <= MAX_ITEM_DIFF_BYTES
    # Whole lines of the patch from its start, and as many as the bound holds.
    assert patch.startswith(body) and body.endswith("\n")
    assert len(body.encode()) + len(NET_LINE) > MAX_ITEM_DIFF_BYTES
    left = patch[len(body) :]
    assert closing + "\n" == CLOSING.format(bytes=len(left.encode()), lines=len(left.splitlines()))
    assert carried == body + closing + "\n"


def test_a_patch_of_exactly_the_bound_is_carried_byte_for_byte_and_one_byte_more_is_cut() -> None:
    exact = _netlist(MAX_ITEM_DIFF_BYTES)
    assert _escalation(exact).artefact_diff == exact
    assert bounded_diff(exact) == exact
    over = _escalation(exact + "x").artefact_diff
    assert over != exact + "x"
    assert over.splitlines()[-1].startswith("[the patch is cut here: ")
    assert len(over.encode()) < len(exact.encode()) + 200


@pytest.mark.parametrize(
    "build",
    [_escalation, _decided, _arbitration, _unavailable],
    ids=["budget exhausted", "sent early", "arbitration", "review unavailable"],
)
def test_each_builder_that_carries_an_attempt_s_patch_bounds_it(
    build: Callable[[str], QueueItem],
) -> None:
    short = "diff --git a/modules/power/x.py b/modules/power/x.py\n"
    assert build(short).artefact_diff == short
    carried = build(_netlist(4 * MAX_ITEM_DIFF_BYTES)).artefact_diff
    assert len(carried.encode()) <= MAX_ITEM_DIFF_BYTES + 200
    assert carried.splitlines()[-1].startswith("[the patch is cut here: ")


def test_a_character_of_several_bytes_across_the_bound_is_not_split() -> None:
    # A first line that ends well inside the bound, then one line of three-byte characters that
    # runs across it: no character boundary of that line falls on the bound.
    first = "a" * (MAX_ITEM_DIFF_BYTES - 101) + "\n"
    patch = first + "€" * 100 + "\n"
    assert (MAX_ITEM_DIFF_BYTES - len(first.encode())) % 3 != 0
    carried = bounded_diff(patch)
    carried.encode().decode()
    assert carried.startswith(first) and "€" not in carried
    assert carried == first + CLOSING.format(bytes=301, lines=1)
    # A text with no line end within the bound keeps none of it, and still decodes.
    assert bounded_diff("€" * MAX_ITEM_DIFF_BYTES).startswith("[the patch is cut here: ")


def test_three_items_of_a_sixteen_megabyte_patch_each_leave_a_queue_that_reads_and_decides(
    tmp_path: Path,
) -> None:
    # Seven control bytes a line, which the line's JSON writes as six bytes each: unbounded,
    # each item's line is about 25 MiB and three are past the cap every reader holds the file to.
    patch = ("\x01" * 7 + "x" * 56 + "\n") * (16 << 14)
    assert len(patch.encode()) == 16 << 20
    queue = ApprovalQueue(tmp_path / QUEUE_NAME, clock=ticking_clock())
    for n in range(3):
        queue.add(_escalation(patch, item_id=f"run-1-s{n}"))
    assert (tmp_path / QUEUE_NAME).stat().st_size < QUEUE_READ_CAP
    assert len(read_queue(tmp_path).items) == 3
    record_decision(tmp_path, "run-1-s0", decision="split the subtask", resolved_by="yasin")
    assert [i.item_id for i in read_queue(tmp_path).open_items()] == ["run-1-s1", "run-1-s2"]


def test_an_item_listed_earlier_with_a_longer_patch_still_reads_and_is_decided(
    tmp_path: Path,
) -> None:
    long = _netlist(1 << 20)
    earlier = _escalation("short\n").model_copy(update={"artefact_diff": long})
    queue = ApprovalQueue(tmp_path / QUEUE_NAME, clock=ticking_clock())
    queue.add(earlier)
    (read,) = read_queue(tmp_path).items
    assert read.artefact_diff == long
    record_decision(tmp_path, earlier.item_id, decision="accept", resolved_by="yasin")
    assert read_queue(tmp_path).open_items() == []
    assert ApprovalQueue(tmp_path / QUEUE_NAME).items()[0].artefact_diff == long
