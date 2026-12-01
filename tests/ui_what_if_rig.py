"""Runs with a whole-design export beside them, for the what-if routes' rows.

The export is the real one the what-if rows use (``unit/whatif/whole_design_export``): the
exporter's own answer and record for a recorded design's law. Two ways of putting it beside a
run, each named for what it is:

- :func:`exported_run` makes the run the export is of, the way the exporter's own rows make it:
  a recorded run's event log with its last merge set to the commit the export's record names.
  The export's two files are placed unedited.
- :func:`export_beside` places the export beside a run that already exists, for the browser
  rows, whose runs the real loop made. The answer is the exporter's bytes; the record's commit
  is set to that run's last merge, which is what the routes hold an export to. So the browser
  sees the real model on the real answer, beside a run the answer was not exported from.
"""

from __future__ import annotations

import json
from pathlib import Path

from ui_rig import write_run

from physgate.orchestrator.events import Merged, read_events
from physgate.ui.whatif import ANSWER_NAME, EXPORT_SUFFIX, RECORD_NAME

TESTS = Path(__file__).resolve().parent
EXPORT = TESTS / "unit" / "whatif" / "whole_design_export"
#: A recorded run's log, and the last merge it records, as the exporter's own rows name them.
RECORDED = (
    TESTS / "unit" / "evaluation" / "whole" / "recorded_runs" / "records_a_sign_off_owed.jsonl"
)
RECORDED_LAST_MERGE = "d4f71d6277580641385da872befcfa3ffac222bc"


def export_folder(run_dir: Path) -> Path:
    """Where the routes look for the export of the run at ``run_dir``."""
    return run_dir.parent / f"{run_dir.name}{EXPORT_SUFFIX}"


def place_export(run_dir: Path, *, law_commit: str | None = None) -> Path:
    """The export's two files beside ``run_dir``; the record's commit replaced when one is given."""
    folder = export_folder(run_dir)
    folder.mkdir()
    (folder / ANSWER_NAME).write_bytes((EXPORT / ANSWER_NAME).read_bytes())
    record = (EXPORT / RECORD_NAME).read_bytes()
    if law_commit is not None:
        stated = json.loads(record)
        stated["law_commit"] = law_commit
        record = (json.dumps(stated, indent=2, sort_keys=True) + "\n").encode()
    (folder / RECORD_NAME).write_bytes(record)
    return folder


def exported_run(root: Path, name: str = "run-exported") -> Path:
    """The run the export is of, with the export's own files beside it."""
    run_dir = root / name
    write_run(run_dir, name)
    commit = json.loads((EXPORT / RECORD_NAME).read_bytes())["law_commit"]
    log = RECORDED.read_text(encoding="utf-8")
    assert log.count(RECORDED_LAST_MERGE) == 1
    (run_dir / "events.jsonl").write_text(
        log.replace(RECORDED_LAST_MERGE, commit), encoding="utf-8"
    )
    place_export(run_dir)
    return run_dir


def export_beside(run_dir: Path) -> Path:
    """The export beside a run the loop made, its record naming that run's last merge."""
    merges = [
        e.merge_commit for e in read_events(run_dir / "events.jsonl") if isinstance(e, Merged)
    ]
    assert merges, "the run records no merge, so no export could be its"
    return place_export(run_dir, law_commit=merges[-1])
