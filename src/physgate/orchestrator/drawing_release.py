"""A drawing's sign-off and release, wired to the run's approval queue (ARCH-110).

``python -m physgate.orchestrator.drawing_release`` is the command; three actions, each on one
drawing of a run that is over:

- ``raise RUN RECORD``: list the drawing's release item in the run's queue. It binds the sha256
  of the record's bytes as they are read now; a drawing made again is a new item.
- ``status RUN RECORD``: what the queue says of the drawing as its record is now. A release file
  beside the record is read and held to the queue; it is never the answer.
- ``release RUN RECORD``: write ``<part>.release.json`` beside the record, refused unless the
  queue holds an approve bound to exactly this record's bytes.

The drawing package reads a record and writes the release file, and reaches nothing that runs a
session; the queue answers whether a drawing is released (:func:`queue.released`). This module
is where the two meet, so it lives beside the queue.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from physgate.build.drawings.record import RecordError
from physgate.build.drawings.release import (
    Drawing,
    ReleaseRefusedError,
    claim_of,
    drawing_of,
    read_release,
    release_name,
    write_release,
)
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.queue import (
    DrawingBound,
    QueueItem,
    ReleaseClaim,
    ReleaseState,
    raise_drawing_release,
    released,
)

EXIT_DONE = 0
#: The drawing is not released (``status``), as a checker's failing line is told from a refusal.
EXIT_NOT_RELEASED = 1
EXIT_REFUSED = 2


def bound_of(drawing: Drawing) -> DrawingBound:
    """What a release item binds of ``drawing``: its part, its record's bytes and its geometry."""
    return DrawingBound(
        part=drawing.part,
        record=drawing.record.file,
        record_sha256=drawing.record.sha256,
        geometry_hash=drawing.geometry_hash,
    )


def list_item(run_dir: Path, record_path: Path) -> QueueItem:
    """List the release item of the drawing whose record is at ``record_path`` in the run's queue.

    Raises:
        RecordError: the record cannot be read as a drawing's.
        QueueError: the run is not over, or the item cannot be listed in it.
    """
    return raise_drawing_release(run_dir, bound_of(drawing_of(record_path)))


def standing_of(run_dir: Path, record_path: Path) -> ReleaseState:
    """What the run's queue says of the drawing as its record is now.

    A release file beside the record is read, and what it says is handed to the queue as a
    claim: one the queue does not bear out is a mismatch, and so is one that cannot be read.

    Raises:
        RecordError: the drawing's record cannot be read as one.
        QueueError: the queue cannot be read.
    """
    drawing = drawing_of(record_path)
    beside = record_path.parent / release_name(drawing.part)
    claimed: ReleaseClaim | None = None
    if beside.is_symlink() or beside.exists():
        try:
            item_id, sha = claim_of(read_release(beside))
        except RecordError as exc:
            why = f"the release file beside the record is not read: {exc}"
            return ReleaseState("mismatch", why)
        claimed = ReleaseClaim(item_id=item_id, record_sha256=sha)
    return released(run_dir, drawing.part, drawing.record.sha256, claimed=claimed)


def release(run_dir: Path, record_path: Path) -> Path:
    """Release the drawing whose record is at ``record_path``, by what the run's queue holds.

    The queue is asked about the record's bytes as they are now, and never about a release file
    already there, which this replaces.

    Raises:
        RecordError: the record cannot be read as a drawing's.
        QueueError: the queue cannot be read.
        ReleaseRefusedError: the queue holds no approve bound to exactly this record's bytes.
    """
    drawing = drawing_of(record_path)
    return write_release(record_path, released(run_dir, drawing.part, drawing.record.sha256))


def _said(state: ReleaseState) -> dict[str, object]:
    signed = state.sign_off
    return {
        "released": state.released,
        "standing": state.standing,
        "why": state.why,
        "item_id": None if signed is None else signed.item_id,
        "item_sha256": None if signed is None else signed.item_sha256,
    }


def main(argv: list[str] | None = None) -> int:
    """Run the command; ``argv`` is everything after the module's name."""
    parser = argparse.ArgumentParser(
        prog="python -m physgate.orchestrator.drawing_release",
        description=(
            "A drawing's sign-off through the approval queue of the run it was made from. "
            "raise lists the item a person decides; status says what the queue holds; release "
            "writes the release file, refused without an approve bound to exactly the record's "
            "bytes. The queue is the authority: a release file is a copy and is held to it."
        ),
    )
    parser.add_argument("action", choices=("raise", "status", "release"))
    parser.add_argument("run_dir", type=Path, help="the run's directory")
    parser.add_argument("record", type=Path, help="the drawing's record, <part>.drawing.json")
    args = parser.parse_args(argv)
    run_dir, record = args.run_dir.resolve(), args.record
    try:
        if args.action == "raise":
            item = list_item(run_dir, record)
            said: dict[str, object] = {
                "listed": item.item_id,
                "binds": item.model_dump()["drawing"],
            }
            status = EXIT_DONE
        elif args.action == "status":
            state = standing_of(run_dir, record)
            said = _said(state)
            status = EXIT_DONE if state.released else EXIT_NOT_RELEASED
        else:
            said = {"released": str(release(run_dir, record))}
            status = EXIT_DONE
    except (RecordError, ReleaseRefusedError) as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return EXIT_REFUSED
    except OrchestratorError as exc:
        print(json.dumps({"error": str(exc), **exc.context}, sort_keys=True), file=sys.stderr)
        return EXIT_REFUSED
    print(json.dumps(said, sort_keys=True))
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
