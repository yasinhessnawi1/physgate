"""A scripted run carries one mechanical and one electrical module through the whole loop.

``physgate decompose``, ``physgate run``, ``physgate queue`` and a second ``physgate run``,
with the pinned binary against the scripted endpoint, inside the OS layer with no network,
on a provisioned tool environment and KiCad root (``scripted_design_slice`` says what is real
and what is canned). No model is called. Every step is asserted from what the run left: its
event log, its queue, the target repository's commits, the review packets and the store.

- **Mechanical.** The session writes a part script and runs it: the geometry helper builds a
  flat bracket with four holes, writes its STEP and STL and its result record. The attempt
  holds exactly those files; the mass in the record is the plate's volume less its holes at
  the stated density; the node it proposes carries that mass and the record's geometry hash.
  The gate passes, the mechanical reviewer's packet names each export on one line in place of
  its bytes, the review accepts, the module merges, and a sign-off item is raised showing the
  mass. Approved as the queue's listing shows it, the decision is taken, acting.
- **Electrical.** The session draws a one-sheet schematic and runs KiCad's rules check and
  exports through the circuit helper. One attempt holds the schematic with its report,
  netlist and parts list; the change check makes the three again from the committed
  schematic and finds them equal; the report holds no error; the electrical reviewer's packet
  shows the three in full; the review accepts and the module merges. No sign-off is raised
  for it: electrical owes none.

Neither tool root is changed by the run. ``PHYSGATE_TOOL_ENVIRONMENT`` and
``PHYSGATE_KICAD_ROOT`` name the two provisioned roots; without both the row skips.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import pytest
from gate_run import build_install
from git_rig import recorded_version
from scripted_design_slice import (
    BOARD,
    BRACKET_DIR,
    BRACKET_ID,
    BRACKET_NODE,
    BY,
    COMPLETE_RUN_ID,
    DENSITY_KG_M3,
    INTERFACE,
    LENGTH_MM,
    MASS_LIMIT_KG,
    PART,
    PIN_HOLE_MM,
    REVIEWER_MODEL,
    SCREW_HOLE_MM,
    THICK_MM,
    WIDTH_MM,
    WIRING_DIR,
    WIRING_ID,
    WIRING_NODE,
    Slice,
    refusal,
    run_slice,
)

from physgate.knowledge.promote import KNOWLEDGE_ROOT
from physgate.orchestrator.declaration import DECLARATION_PATH
from physgate.orchestrator.events import (
    CompletionDeclared,
    ContractPairsPlanned,
    ContractTested,
    DecisionTaken,
    Event,
    GateRan,
    IntegrationGateRan,
    Merged,
    ModuleCompleted,
    ProposalsChecked,
    ReviewRan,
    SessionEnded,
    SignOffsRaised,
    SubtaskPlanned,
    read_events,
)
from physgate.orchestrator.git import git, git_blob, verified_git_dir
from physgate.orchestrator.invocation import claude_binary
from physgate.orchestrator.merge import admitted_exports
from physgate.orchestrator.run_config import harness_root
from physgate.oslayer.probe import Present, judge_here
from physgate.reviewers import packet
from physgate.reviewers.rubric import load_rubric
from physgate.state.store import Store
from physgate.toolenv.manifest import scan

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (os.environ.get("PHYSGATE_CLAUDE_BIN") or shutil.which("claude")),
        reason="no Claude Code binary on this machine",
    ),
]

PROVISIONED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
KICAD = os.environ.get("PHYSGATE_KICAD_ROOT", "")
LIBRARY = Path(__file__).resolve().parents[3] / KNOWLEDGE_ROOT

BRACKET_FILES = (
    "bracket.py",
    f"{PART}.result.json",
    f"exports/{PART}.step",
    f"exports/{PART}.stl",
)
WIRING_EXPORTS = tuple(f"exports/{BOARD}{suffix}" for suffix in (".csv", ".erc.json", ".net"))
WIRING_FILES = ("check.py", f"{BOARD}.kicad_sch", *WIRING_EXPORTS)


@pytest.fixture(scope="module")
def install(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_install(tmp_path_factory)


def _roots() -> tuple[Path, Path]:
    if not (PROVISIONED and KICAD):
        pytest.skip("PHYSGATE_TOOL_ENVIRONMENT and PHYSGATE_KICAD_ROOT name no provisioned roots")
    path = f"{Path(claude_binary()).parent}:/usr/bin:/bin:/usr/sbin:/sbin"
    layer = judge_here(claude_version=recorded_version(), search_path=path)
    if not isinstance(layer, Present):
        pytest.skip("the OS layer cannot run here")
    return Path(PROVISIONED), Path(KICAD)


def _one(events: list[Event], kind: type[Any], subtask: str) -> Any:  # noqa: ANN401 - an event
    """The one line of ``kind`` the log holds for ``subtask``."""
    (found,) = [
        e for e in events if isinstance(e, kind) and getattr(e, "subtask_id", "") == subtask
    ]
    return found


def _committed(repo: Path, commit: str, module: str) -> dict[str, bytes]:
    """Every file the attempt's own change holds in ``module``, by its path there."""
    changed = git(repo, "diff", "--name-only", f"{commit}^", commit).splitlines()
    held: dict[str, bytes] = {}
    for path in changed:
        if path.startswith(f"{module}/"):
            held[path.removeprefix(f"{module}/")] = git_blob(repo, f"{commit}:{path}")
    return held


def _tool_results(run_dir: Path, session_id: str) -> str:
    """Everything the session's tools answered, as its own stream holds it."""
    told: list[str] = []
    for line in (run_dir / "sessions" / session_id / "stdout.jsonl").read_text().splitlines():
        event: dict[str, Any] = json.loads(line)
        for block in (event.get("message") or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                inner = block.get("content")
                told.append(inner if isinstance(inner, str) else json.dumps(inner))
    return "\n".join(told)


def _diff_shown(made: Slice, session_id: str) -> list[str]:
    """The diff a review read, every part of it in order, by line."""
    place = made.review_root / session_id
    record = json.loads((place / packet.RECORD_NAME).read_text())
    parts = [(place / "read" / part["name"]).read_text() for part in record["diff_parts"]]
    return "".join(parts).splitlines()


def _exports_admitted(made: Slice, commit: str, module: str) -> dict[str, str]:
    """Each export of the attempt a review names on one line, by path, with its digest."""
    pinned = verified_git_dir(made.repo, linked=False)
    base = git(made.repo, "rev-parse", f"{commit}^").strip()
    admitted = admitted_exports(made.repo, base, commit, module, git_dir=pinned)
    return {a.path: a.sha256 for a in admitted}


def _judged_without_a_failure(result: Any) -> None:  # noqa: ANN401 - a gate result
    assert result.verdict == "pass", result.finding
    assert not [c for c in result.checks if c.outcome == "fail"], result.checks
    units = [c for c in result.checks if c.name == "units" and c.outcome == "pass"]
    assert units and getattr(units[0].details, "evaluated", 0) >= 1, result.checks


def test_a_bracket_and_a_sensor_s_wiring_are_built_checked_reviewed_signed_and_merged(  # noqa: PLR0915
    tmp_path: Path, install: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    environment, kicad = _roots()
    # The real library, which holds both roles' curated files and their promoted rubrics: the
    # suite's fixture library has neither rubric.
    monkeypatch.setattr("physgate.orchestrator.cli._library_root", harness_root)
    before = scan([environment, kicad])
    made = run_slice(tmp_path / "slice", environment=environment, kicad=kicad, install=install)
    said = "\n".join(f"{' '.join(c.argv[:2])}: {c.code}\n{c.err[-3000:]}" for c in made.commands)
    assert made.endpoint_failures == [], made.endpoint_failures

    # ---- the commands: a run that waits for its one sign-off, then ends done ------------------
    words = [(c.argv[0], c.argv[1] if c.argv[0] == "queue" else "") for c in made.commands]
    assert words == [
        ("decompose", ""),
        ("run", ""),
        ("queue", "list"),
        ("queue", "resolve"),
        ("run", ""),
    ], said
    first, second = (c for c in made.commands if c.argv[0] == "run")
    assert made.commands[0].code == 0, said
    waiting = first.printed()
    item_id = f"{made.run_dir.name}-SIGNOFF-{BRACKET_ID}"
    assert (first.code, waiting["step"], waiting["open_queue_items"]) == (1, "wait", [item_id]), (
        said
    )
    assert set(waiting["subtasks"].values()) == {"done"}, said
    assert made.last("queue", "resolve").code == 0, said
    ended = second.printed()
    assert (second.code, ended["step"], ended["open_queue_items"]) == (0, "done", []), said
    assert ended["subtasks"] == {BRACKET_ID: "done", WIRING_ID: "done"}, said
    assert ended["tokens"]["routing"] == 0

    events = read_events(made.run_dir / "events.jsonl")

    # ---- mechanical: the part, its exports and its result record ------------------------------
    built = _one(events, SessionEnded, BRACKET_ID)
    assert built.outcome == "completed" and built.attempt_commit is not None
    bracket = _committed(made.repo, built.attempt_commit, BRACKET_DIR)
    assert sorted(bracket) == sorted(BRACKET_FILES), sorted(bracket)
    result = json.loads(bracket[f"{PART}.result.json"])
    assert (result["kind"], result["part"]) == ("geometry", PART)
    holes = math.pi * THICK_MM / 4 * (3 * SCREW_HOLE_MM**2 + PIN_HOLE_MM**2)
    volume_m3 = (LENGTH_MM * WIDTH_MM * THICK_MM - holes) * 1e-9
    mass = result["values"]["mass"]
    assert mass["unit"] == "kg"
    assert mass["value"] == pytest.approx(volume_m3 * DENSITY_KG_M3, rel=1e-6)
    assert mass["value"] <= MASS_LIMIT_KG
    assert result["values"]["volume"]["value"] == pytest.approx(volume_m3, rel=1e-6)
    centre = result["values"]["centre_of_mass"]
    assert centre["unit"] == "m" and abs(centre["value"][0]) < 0.2e-3, centre
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", result["geometry_hash"]), result["geometry_hash"]
    # The record names each export by the bytes the attempt holds.
    named = {entry["file"]: entry for entry in result["exports"]}
    assert sorted(named) == [f"exports/{PART}.step", f"exports/{PART}.stl"]
    for name, entry in named.items():
        assert entry["sha256"] == hashlib.sha256(bracket[name]).hexdigest(), name
        assert entry["size"] == {"value": len(bracket[name]), "unit": "byte"}, name
    assert bracket[f"exports/{PART}.step"].startswith(b"ISO-10303-21")
    # What the session was told when it ran the script is what the record holds.
    answered = _tool_results(made.run_dir, built.session_id).splitlines()
    (printed,) = [line for line in answered if line.startswith("RESULT ")]
    assert json.loads(printed.removeprefix("RESULT ")) == mass, printed

    # ---- mechanical: the change check, the gate, the review, the merge ------------------------
    checked = _one(events, ProposalsChecked, BRACKET_ID)
    assert (checked.refused_by, checked.proposed) == (None, (BRACKET_NODE,)), checked
    assert checked.checked_commit == built.attempt_commit
    # A part's exports have no source the harness makes them from again: none is regenerated.
    assert checked.exports_regenerated == 0
    _judged_without_a_failure(_one(events, GateRan, BRACKET_ID).result)
    admitted = _exports_admitted(made, built.attempt_commit, BRACKET_DIR)
    assert admitted == {
        f"{BRACKET_DIR}/{name}": entry["sha256"] for name, entry in named.items()
    }, admitted
    reviewed = _one(events, ReviewRan, BRACKET_ID).result
    rubric = load_rubric(LIBRARY, "mechanical")
    assert (reviewed.verdict, reviewed.rubric_kind) == ("pass", "paired")
    assert (reviewed.rubric_sha256, reviewed.reviewer_model) == (rubric.sha256, REVIEWER_MODEL)
    assert reviewed.reading_verified is True and len(reviewed.items) == len(rubric.items)
    shown = _diff_shown(made, reviewed.session_id)
    assert shown.count(packet.EXPORTS_HEADER) == 1
    lines = [line for line in shown if line.startswith("exported file ")]
    assert len(lines) == len(admitted), lines
    for path, digest in admitted.items():
        (line,) = [one for one in lines if one.startswith(f"exported file {json.dumps(path)}: ")]
        assert ": added, " in line and f"sha256 {digest}" in line, line
    assert "ISO-10303-21" not in "\n".join(shown)
    assert not [line for line in shown if line.startswith("diff --git") and "/exports/" in line]
    merged = _one(events, Merged, BRACKET_ID)
    assert merged.attempt_commit == built.attempt_commit

    # ---- mechanical: the sign-off, raised by the merge and signed by a person -----------------
    (raised,) = [e for e in events if isinstance(e, SignOffsRaised)]
    assert raised.subtask_id == BRACKET_ID
    assert [(r.item_id, r.module) for r in raised.raised] == [(item_id, BRACKET_ID)]
    assert [b.node_id for b in raised.raised[0].bound] == [BRACKET_NODE]
    (listed,) = made.listed
    assert (listed["item_id"], listed["subtask_id"]) == (item_id, BRACKET_ID)
    assert listed["consequence"]["on_approve"] == "sign"
    assert listed["quantities"] == [
        {"name": "mass", "node_id": BRACKET_NODE, "unit": "kg", "value": mass["value"]}
    ], listed["quantities"]
    (taken,) = [e for e in events if isinstance(e, DecisionTaken)]
    assert (taken.item_id, taken.verb, taken.resolved_by) == (item_id, "approve", BY)
    assert (taken.effect, taken.acts) == ("sign", True), taken
    order = [e.kind for e in events]
    assert order.index("sign_offs_raised") < order.index("decision_taken")
    assert order.index("decision_taken") < order.index("integration_gate_ran")

    # ---- electrical: the schematic, checked and exported, committed together ------------------
    drawn = _one(events, SessionEnded, WIRING_ID)
    assert drawn.outcome == "completed" and drawn.attempt_commit is not None
    wiring = _committed(made.repo, drawn.attempt_commit, WIRING_DIR)
    assert sorted(wiring) == sorted(WIRING_FILES), sorted(wiring)
    report = json.loads(wiring[f"exports/{BOARD}.erc.json"])
    (sheet,) = report["sheets"]
    errors = [v for v in sheet["violations"] if v["severity"] == "error"]
    assert errors == [], errors
    told = _tool_results(made.run_dir, drawn.session_id)
    (erc_line,) = [line for line in told.splitlines() if line.startswith("ERC ")]
    said_by_helper = json.loads(erc_line.removeprefix("ERC "))
    assert said_by_helper["counts"]["total"]["value"] == len(sheet["violations"]), erc_line
    netlist = wiring[f"exports/{BOARD}.net"].decode()
    assert netlist.startswith("(export") and f'(source "{BOARD}.kicad_sch")' in netlist
    for net in ("/SENSOR_OUT", "/GND", "/5V"):
        assert f'(name "{net}")' in netlist, net
    rows = list(csv.DictReader(io.StringIO(wiring[f"exports/{BOARD}.csv"].decode())))
    assert {(row["Reference"], row["Value"], row["Quantity"]) for row in rows} == {
        ("C1", "10u", "1"),
        ("J1", "S3B-PH-K-S", "1"),
        ("J2", "A0_GND_5V", "1"),
    }, rows

    # ---- electrical: the change check, the gate, the review, the merge ------------------------
    held = _one(events, ProposalsChecked, WIRING_ID)
    assert (held.refused_by, held.proposed) == (None, (WIRING_NODE,)), held
    # The one set (the schematic and its three exports) was made again and found equal.
    assert held.exports_regenerated == 1
    _judged_without_a_failure(_one(events, GateRan, WIRING_ID).result)
    # A circuit's text exports are never named on one line in place of their bytes.
    assert _exports_admitted(made, drawn.attempt_commit, WIRING_DIR) == {}
    judged = _one(events, ReviewRan, WIRING_ID).result
    circuit_rubric = load_rubric(LIBRARY, "electrical")
    assert (judged.verdict, judged.rubric_kind) == ("pass", "paired")
    assert (judged.rubric_sha256, judged.reviewer_model) == (circuit_rubric.sha256, REVIEWER_MODEL)
    assert judged.reading_verified is True and len(judged.items) == len(circuit_rubric.items)
    read = _diff_shown(made, judged.session_id)
    # A circuit's exports are the reviewer's evidence: each is in the diff in full.
    for name in WIRING_EXPORTS:
        path = f"{WIRING_DIR}/{name}"
        assert f"diff --git a/{path} b/{path}" in read, path
    assert not [line for line in read if line.startswith("exported file ")]
    assert [line for line in read if line.startswith("+") and '(name "/5V")' in line]
    assert _one(events, Merged, WIRING_ID).attempt_commit == drawn.attempt_commit

    # ---- the whole: the system-scope result, the graph, and the tool roots --------------------
    (system,) = [e for e in events if isinstance(e, IntegrationGateRan)]
    _judged_without_a_failure(system.result)
    store = Store(made.run_dir / "store")
    try:
        part_node = store.read_node(BRACKET_NODE)
        circuit_node = store.read_node(WIRING_NODE)
    finally:
        store.close()
    assert part_node["quantities"]["mass"]["value"] == mass["value"]
    assert part_node["geometry_hash"] == result["geometry_hash"]
    assert circuit_node["quantities"]["supply_voltage"]["unit"] == "V"
    assert scan([environment, kicad]) == before


def test_with_integration_planned_both_modules_are_recorded_complete_once_the_sign_off_is_signed(
    tmp_path: Path, install: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The same bracket and wiring in a run that also has the integration role: the wiring's
    # module reads the interface the bracket's role owns, so the two are a pair whose contract
    # is tested; integration's session, issued the run's state after the sign-off was signed,
    # declares both modules complete, and each is recorded complete at its merge.
    environment, kicad = _roots()
    monkeypatch.setattr("physgate.orchestrator.cli._library_root", harness_root)
    made = run_slice(
        tmp_path / "slice", environment=environment, kicad=kicad, install=install, complete=True
    )
    said = "\n".join(f"{' '.join(c.argv[:2])}: {c.code}\n{c.err[-3000:]}" for c in made.commands)
    assert made.endpoint_failures == [], made.endpoint_failures
    assert made.run_dir.name == COMPLETE_RUN_ID
    first, second = (c for c in made.commands if c.argv[0] == "run")
    item_id = f"{COMPLETE_RUN_ID}-SIGNOFF-{BRACKET_ID}"
    waiting = first.printed()
    assert (first.code, waiting["step"], waiting["open_queue_items"]) == (1, "wait", [item_id]), (
        said
    )
    ended = second.printed()
    assert (second.code, ended["step"], ended["open_queue_items"]) == (0, "done", []), said
    assert set(ended["subtasks"].values()) == {"done"} and len(ended["subtasks"]) == 3, said

    events = read_events(made.run_dir / "events.jsonl")
    # The harness planned integration after the two modules, as the subtask that owns completion.
    planned = [e for e in events if isinstance(e, SubtaskPlanned)]
    assert [e.assigned_role for e in planned] == ["mechanical", "electrical", "integration"]
    closing = planned[-1].subtask_id
    assert planned[-1].owns_completion is True
    # The pair the plan's consumers give, tested once both merged: joined on both sides.
    (pairs,) = [e for e in events if isinstance(e, ContractPairsPlanned)]
    (pair,) = pairs.pairs
    assert (pair.producer.subtask_id, pair.consumer.subtask_id) == (BRACKET_ID, WIRING_ID)
    (tested,) = [e for e in events if isinstance(e, ContractTested)]
    (interface,) = tested.result.interfaces
    assert (tested.result.outcome, interface.not_joined) == ("pass", ())
    assert interface.producer_nodes == (BRACKET_NODE,)
    assert interface.consumer_nodes == (WIRING_NODE,)
    # While the sign-off waited, the first run dispatched no session of integration's.
    order = [e.kind for e in events]
    taken = order.index("decision_taken")
    ended_sessions = [e for e in events if isinstance(e, SessionEnded) and e.subtask_id == closing]
    (declaring,) = ended_sessions
    assert events.index(declaring) > taken
    assert declaring.outcome == "completed" and declaring.attempt_commit is not None
    # The attempt holds the declaration alone, naming both modules.
    changed = git(
        made.repo, "diff", "--name-only", f"{declaring.attempt_commit}^", declaring.attempt_commit
    ).splitlines()
    assert changed == [DECLARATION_PATH], changed
    written = git_blob(made.repo, f"{declaring.attempt_commit}:{DECLARATION_PATH}")
    assert json.loads(written) == {"complete": [BRACKET_ID, WIRING_ID]}
    (declared,) = [e for e in events if isinstance(e, CompletionDeclared)]
    assert (declared.subtask_id, declared.modules) == (closing, (BRACKET_ID, WIRING_ID))
    assert declared.declaration_sha256 == hashlib.sha256(written).hexdigest()
    judged = _one(events, ReviewRan, closing).result
    rubric = load_rubric(LIBRARY, "integration")
    assert (judged.verdict, judged.rubric_sha256) == ("pass", rubric.sha256)
    assert judged.reading_verified is True
    # Each module is recorded complete, by integration's accepted attempt, after its merge.
    completed = [e for e in events if isinstance(e, ModuleCompleted)]
    assert [(e.subtask_id, e.declared_by) for e in completed] == [
        (BRACKET_ID, closing),
        (WIRING_ID, closing),
    ]
    merged = _one(events, Merged, closing)
    assert events.index(merged) < events.index(completed[0])
    assert order.index("sign_offs_raised") < taken < order.index("completion_declared")
    # One sign-off still, for the bracket; both nodes are joined to the interface.
    (raised,) = [e for e in events if isinstance(e, SignOffsRaised)]
    assert [r.module for r in raised.raised] == [BRACKET_ID]
    store = Store(made.run_dir / "store")
    try:
        joined = [store.read_node(node)["constrains"] for node in (BRACKET_NODE, WIRING_NODE)]
    finally:
        store.close()
    assert joined == [[INTERFACE["id"]], [INTERFACE["id"]]]


def test_the_slice_refuses_a_folder_it_cannot_keep_its_record_in(tmp_path: Path) -> None:
    # The record is written only into a folder the caller names, and never into one that
    # exists, one a sandboxed session's worktree may not lie in, or one whose path would tell
    # a reviewer what it reads.
    assert refusal(tmp_path / "slice") is None
    assert "exists already" in (refusal(tmp_path) or "")
    in_temp = Path(tempfile.gettempdir()) / "slice-of-nothing"
    assert "the OS layer makes writable" in (refusal(in_temp) or "")
    assert refusal(tmp_path / "physgate" / "slice") is not None
    with pytest.raises(SystemExit, match="exists already"):
        run_slice(tmp_path, environment=tmp_path, kicad=tmp_path)
    assert list(tmp_path.iterdir()) == []
