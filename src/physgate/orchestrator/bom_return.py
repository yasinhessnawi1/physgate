"""A failing line of the bill of materials goes back to the electrical role, through the queue.

``python -m physgate.orchestrator.bom_return`` is the command; two actions, each on a run that
is over:

- ``raise RUN [--sheet SHEET]``: check the run's lines against the price sheet, and list one
  item in the run's approval queue for each line that fails, addressed to the electrical role
  (ARCH-120). An item binds the line, the rules it failed and the sha256 of the sheet's bytes
  as they were read: the same failure on the same sheet is the item already listed, and a line
  checked against another sheet is a new one.
- ``status RUN``: what the queue holds for each failing line: open, accepted as it is with the
  person's reason, or returned to the electrical role with their note, recorded for the next
  run.

A person decides an item through the queue's own functions and the operator UI, as any item: a
reject returns the line, an approve accepts it and must say why. Neither changes the run, which
is over. **Nothing is ordered, ever**: the check reads a sheet, this command lists items, and
no decision on one reaches a seller (ARCH-121).

The check's package only reads; listing an item writes a run's queue. This module is where the
two meet, so it lives beside the queue. No run reads the returns yet: they are the record a
person, or a later planning step, reads before the next run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from physgate.build.bom.check import LineResult, PartNumberStanding, check_log
from physgate.build.bom.sheet import EXAMPLE_SHEET, SheetError, sheet_bytes, sheet_of
from physgate.orchestrator.events import Event
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.plan import PieceCount
from physgate.orchestrator.queue import (
    BomCompared,
    BomLineBound,
    BomLineReturn,
    FailedRule,
    QueueItem,
    bom_line_returns,
    raise_bom_lines,
)

EVENTS = "events.jsonl"
EXIT_DONE = 0
EXIT_REFUSED = 2

#: Said with every answer: what this command can and cannot do.
NOTHING_ORDERED = (
    "nothing is ordered: the check reads a price sheet, this command lists items for a person "
    "to decide, and no decision reaches a seller"
)
#: Said where the sheet is the committed example.
EXAMPLE_PRICES = "example prices: the sheet is an example fixture, not live distributor data"


class BomReturnError(OrchestratorError):
    """The run or the sheet cannot be read as this command needs it."""


#: How a failing line's part number can stand against the sheet, as the check says it and as
#: its item binds it.
_BOUND_STANDING: Mapping[PartNumberStanding | None, BomCompared | None] = {
    None: None,
    "same": "same",
    "sheet names none": "sheet names none",
    "not chosen": "not chosen",
}


def bound_of(result: LineResult, sheet_sha256: str) -> BomLineBound:
    """What the item of the failing line ``result`` binds, for the sheet with ``sheet_sha256``.

    The count is the plan's own, and left out where the quantity came from anywhere else. How
    the plan's part number stood against the sheet's entry is bound with it, so an item never
    reads as about the plan's part where the sheet's figures were the node's.
    """
    line = result.line
    counted = result.quantity is not None and result.quantity_by == "plan"
    if result.part_number not in _BOUND_STANDING:
        # A number the sheet does not hold is never judged, so no such line fails.
        msg = "a failing line's part number stands as no failing line's can"
        raise BomReturnError(msg, node=line.node, compared=str(result.part_number))
    return BomLineBound(
        node=line.node,
        part_number=line.part_number,
        quantity=(
            PieceCount(value=result.quantity.value, unit="1")
            if counted and result.quantity is not None
            else None
        ),
        failed=tuple(
            FailedRule.model_validate({"rule": one.rule, "message": one.message})
            for one in result.findings
            if one.outcome == "fails"
        ),
        sheet_sha256=sheet_sha256,
        role="electrical",
        compared_with_sheet=_BOUND_STANDING[result.part_number],
    )


def list_failing(
    run_dir: Path, sheet_path: Path
) -> tuple[tuple[QueueItem, ...], tuple[LineResult, ...], str]:
    """List one item for each line of the run that fails against the sheet.

    Returns the items (already listed ones as they are), every line's result, and the sheet's
    sha256. A run with no failing line lists nothing and writes nothing. The verdicts are the
    check's over the run's log as the queue reads it under the run directory's lock, the same
    read the run's id and whether it is over come from.

    Raises:
        BomReturnError: the run has no log.
        SheetError: the sheet cannot be read as one.
        OrchestratorError: the log does not replay, or the run asks and is not released.
        QueueError: the run is not over, or an item cannot be listed in it.
    """
    if not (run_dir / EVENTS).is_file():
        msg = "no run-event log in the run directory"
        raise BomReturnError(msg, run_dir=str(run_dir))
    raw = sheet_bytes(sheet_path)
    sheet = sheet_of(raw)
    sha = hashlib.sha256(raw).hexdigest()
    seen: list[tuple[LineResult, ...]] = []

    def failing(log: Sequence[Event]) -> list[BomLineBound]:
        results = check_log(log, sheet)
        seen.append(results)
        return [bound_of(one, sha) for one in results if one.verdict == "fails"]

    items = raise_bom_lines(run_dir, failing)
    return items, seen[-1], sha


def _item_said(item: QueueItem) -> dict[str, object]:
    return {"item_id": item.item_id, "binds": item.model_dump(mode="json")["bom_line"]}


def _return_said(found: BomLineReturn) -> dict[str, object]:
    return {
        "item_id": found.item_id,
        "item_sha256": found.item_sha256,
        "binds": found.bound.model_dump(mode="json"),
        "standing": found.standing,
        "why": found.why,
        "note": found.note,
        "resolved_by": found.resolved_by,
        "ts": found.ts,
    }


def main(argv: list[str] | None = None) -> int:
    """Run the command; ``argv`` is everything after the module's name."""
    parser = argparse.ArgumentParser(
        prog="python -m physgate.orchestrator.bom_return",
        description=(
            "A failing line of the bill of materials, sent back to the electrical role through "
            "the approval queue of the run it was checked for. raise checks the run's lines "
            "against the price sheet and lists one item for each line that fails; status says "
            "what the queue holds for each: open, accepted as it is with a reason, or returned "
            f"to the electrical role, recorded for the next run. The run must be over. "
            f"{NOTHING_ORDERED[0].upper()}{NOTHING_ORDERED[1:]}."
        ),
    )
    parser.add_argument("action", choices=("raise", "status"))
    parser.add_argument("run_dir", type=Path, help="the run's directory")
    parser.add_argument(
        "--sheet",
        type=Path,
        default=EXAMPLE_SHEET,
        help="the price sheet for raise (default: the committed example fixture)",
    )
    args = parser.parse_args(argv)
    run_dir = args.run_dir.resolve()
    try:
        if args.action == "raise":
            items, results, sha = list_failing(run_dir, args.sheet)
            said: dict[str, object] = {
                "listed": [_item_said(item) for item in items],
                "lines": len(results),
                "failing": len(items),
                "sheet_sha256": sha,
                "addressed_to": "electrical",
                "ordered": NOTHING_ORDERED,
            }
            # However the path is spelled: the label says what the sheet is, not how it was named.
            if args.sheet.resolve() == EXAMPLE_SHEET:
                said["prices"] = EXAMPLE_PRICES
        else:
            found = bom_line_returns(run_dir)
            said = {
                "items": [_return_said(one) for one in found],
                "returned_to_electrical": [
                    one.bound.node for one in found if one.standing == "returned"
                ],
                "ordered": NOTHING_ORDERED,
            }
    except SheetError as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return EXIT_REFUSED
    except OrchestratorError as exc:
        print(json.dumps({"error": str(exc), **exc.context}, sort_keys=True), file=sys.stderr)
        return EXIT_REFUSED
    print(json.dumps(said, sort_keys=True))
    return EXIT_DONE


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
