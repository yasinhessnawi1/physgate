"""Build the runs the operator UI's browser tests read, under one root, and print that root.

Three runs made by the real loop with stand-in sessions and no model: gated on, observed and
clean (see ``ui_rig.real_runs``). Three more are the physics gate's three-mode plan, rebuilt
with the real gate in ``on``, ``observe`` and ``off`` (see ``ui_three_mode_rig``), so the gate's
own records, unchecked ones and a pass over nothing among them, reach the browser. One more,
``run-refused``, is a copy of the clean run whose ledger ends in a line no writer of this
package could have written, so the server refuses its ledger and the browser tests see the error
state render. Five more are copies of one run whose first subtask the loop escalated, for the
Queue view's tests (see ``QUEUE_RUNS``), and one more run that acts on decisions,
``run-esc-act``, whose item says what each verb will do. Two more record the OS layer and a
network with none requested, for the Settings view's tests (see ``SETTINGS_RUNS``): the layer
present, so the request is enforced, and the layer absent, so it is not. The runs whose control
sessions record simulations come after them (see ``ui_series_rig``), for the Simulation screen,
and two runs of the scripted run on the reference brief held for their parts (see
``ui_parts_rig``), for the parts decision's tests. Three of the first runs then get the design
files of a mechanical and an electrical module in their merged work, one case each (see
``ui_design_files_rig.design_file_runs``), for the Design files screen. Last, seven of the runs
get a ``drawings`` folder holding a real drawing, one case each (see
``ui_drawings_rig.drawing_runs``), for the Drawings screen, and the run whose drawing is read
as made gets the plate's real 3D view beside it, with a kit's model of the same bytes in ``kit``
beside the runs, for the 3D views' own server (see ``ui_models_rig.model_runs``).
Beside the runs, never inside them, ``live/runs`` holds one run still going whose log ends in a
line the writer has only half written, the rest of that line kept in ``live/rest-of-line``: the
browser test that follows a running log starts a server of its own over that root and finishes
the line itself, so no other screen's test sees the run (see ``live_run``).
One run, ``run-series-observe``, has a whole-design export beside it (see ``ui_what_if_rig``),
for the Simulation screen's what-if form; no other run has one.
Beside the runs, never inside them, ``knowledge`` is a curated library holding every state a
library file can be in (see ``ui_library_rig``), with two files a reader refuses: a skill file
that is a link inside the library, and a staged file not named as staging names a candidate. The
browser tests start ``physgate ui`` over the root this prints, with that library, so what they
check is the real server reading real records.

The Evidence screen's runs (see ``ui_evidence_rig``) are made under ``evidence/runs`` beside the
root, never in it, with the reportable run's held-out tier beside them: each kind of run, a
drifted run, and two the server cannot read. The Evidence screen's browser tests start a server
of their own over that root, so the other screens' tests read none of them.

The build guide's runs (see ``ui_guide_rig.guide_runs``) are made under ``guide/runs`` beside the
root: a copy of the clean run with a made-up guide that passes its rules, and one whose guide
fails one. The build guide's browser tests start a server of their own over that root.

Usage: ``uv run python tests/ui_e2e_runs.py <directory>``. The directory is emptied first.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from stand_in_roles import register
from ui_design_files_rig import design_file_runs
from ui_drawings_rig import drawing_runs
from ui_evidence_rig import evidence_runs
from ui_guide_rig import guide_runs
from ui_library_rig import build_library
from ui_models_rig import model_runs
from ui_parts_rig import parts_runs
from ui_rig import contract_run, escalated_run, evaluation_rig, real_runs, unavailable_run
from ui_series_rig import series_runs
from ui_three_mode_rig import cut_after_first_gate_stage, three_mode_runs, two_domain_run
from ui_what_if_rig import export_beside

from physgate.orchestrator import record

#: The escalated runs the Queue view's browser tests use, one per test that decides, so no test
#: depends on another's decision: shown and screenshot only; approved; decided on a view that
#: went stale; decided while a session's window is open; and the target of a forged request.
QUEUE_RUNS = (
    "run-esc-view",
    "run-esc-approve",
    "run-esc-stale",
    "run-esc-window",
    "run-esc-forged",
)


def escalated(out: Path, runs: Path) -> None:
    """One run the real loop escalated, copied once per queue test; the window run's log is cut."""
    made = escalated_run(out, "run-esc")
    for name in QUEUE_RUNS:
        shutil.copytree(
            made, runs / name, symlinks=True, ignore=shutil.ignore_patterns("worktrees")
        )
    shutil.rmtree(made)
    window = runs / "run-esc-window" / "events.jsonl"
    lines = window.read_bytes().splitlines(keepends=True)
    spawned = max(
        i
        for i, raw in enumerate(lines)
        if json.loads(raw).get("kind") == "stage_entered"
        and json.loads(raw).get("decisions_bytes") is not None
    )
    window.write_bytes(b"".join(lines[: spawned + 1]))
    # One run that acts on decisions, so its item says what approve and reject will do.
    escalated_run(out, "run-esc-act", acts=True)
    # The two kinds of item a person met in a recorded run: a failed contract's, with its two
    # positions, and a review that reached no verdict.
    contract_run(out, "run-contract")
    unavailable_run(out, "run-unavailable")


#: The runs the Settings view's browser tests read, beside the ones made above: the OS layer
#: present with no network requested, which the layer enforces, and absent, where nothing does.
SETTINGS_RUNS = ("set-present-none", "set-absent-none")


def settings_runs(out: Path, runs: Path) -> None:
    """Two real-loop runs that record the OS layer and a network with none requested."""
    from physgate.oslayer.probe import Absent, Present  # noqa: PLC0415 - as the rig imports it

    rig = evaluation_rig()
    present, absent = SETTINGS_RUNS
    rig.fake_run(
        runs,
        present,
        rig.target_repo(out / present),
        overrides={
            "os_layer": Present(mechanism="seatbelt", claude_version="2.1.301"),
            "network": "none",
            "network_enforced": True,
        },
    )
    rig.fake_run(
        runs,
        absent,
        rig.target_repo(out / absent),
        overrides={
            "os_layer": Absent(reason="macOS: sandbox-exec is missing"),
            "network": "none",
            "network_enforced": False,
        },
    )


#: The run the following test reads, in a root of its own beside the runs.
LIVE_RUN = "drive-live"


def live_run(out: Path, runs: Path) -> Path:
    """A copy of the gated run cut after its first gate stage, then half of the gate's result.

    What a reader meets while the run's process writes the gate's result line: the stage entered,
    the result line begun and not ended. The rest of that line is kept beside the root, for the
    browser test to append as the writer would. Returns the root the run lies under.
    """
    root = out / "live" / "runs"
    run = cut_after_first_gate_stage(runs / "drive-on", root / LIVE_RUN)
    whole = (runs / "drive-on" / "events.jsonl").read_bytes().splitlines(keepends=True)
    log = run / "events.jsonl"
    cut = len(log.read_bytes().splitlines(keepends=True))
    result = whole[cut]
    assert json.loads(result)["kind"] == "gate_ran", "the line after the gate stage is its result"
    half = len(result) // 2
    with log.open("ab") as handle:
        handle.write(result[:half])
    (out / "live" / "rest-of-line").write_bytes(result[half:])
    return root


def library(out: Path) -> Path:
    """The fixture library beside the runs, with a row each listing must keep as an error."""
    root = build_library(out).root
    # A skill file that links to another file of the library: refused, never followed.
    (root / "electrical" / "skill.md").symlink_to(Path("..") / "control" / "skill.md")
    # A staged file whose name is not a candidate's: its own row, never the whole list.
    (root / "staging" / "standards" / "bad name.json").write_text("{}\n")
    return root


def main(argv: list[str]) -> int:
    """Build the runs under ``argv[1]`` and print the root that holds them."""
    # The runs plan the suite's stand-in roles, which the shipped register does not hold.
    register()
    # What the browser tests read is each screen over the item or the end it was written for: the
    # runs start as runs recorded before the sign-off rule table, so no run plans a control
    # module that owes a person's signature and puts its own item before the one tested.
    record.SIGN_OFF_RULES = None
    out = Path(argv[1])
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    runs = real_runs(out)
    three_mode_runs(out, runs)
    two_domain_run(out, runs)
    cut_after_first_gate_stage(runs / "drive-on", runs / "drive-cut")
    refused = runs / "run-refused"
    shutil.copytree(runs / "run-clean", refused, symlinks=True)
    with (refused / "ledger.jsonl").open("ab") as ledger:
        ledger.write(b'{"not": "a ledger line"}\n')
    escalated(out, runs)
    settings_runs(out, runs)
    series_runs(out, runs)
    parts_runs(out, runs)
    design_file_runs(runs)
    drawing_runs(runs)
    model_runs(runs, out)
    evidence_runs(out / "evidence")
    guide_runs(runs / "run-clean", out / "guide" / "runs")
    live_run(out, runs)
    # One run with a whole-design export beside it, never in it, for the what-if form.
    export_beside(runs / "run-series-observe")
    library(out)
    print(runs, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
