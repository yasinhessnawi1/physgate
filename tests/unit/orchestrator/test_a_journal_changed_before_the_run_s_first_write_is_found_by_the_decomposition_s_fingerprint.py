"""The decomposition's line holds the journal's fingerprint, so a run is held to it from its start.

The decomposition writes the plan's interface nodes itself. Until the run's own first write was on
the record, only the process that drove the run knew what the journal had held, so a line changed
while none ran was taken as right by the next one: after the plan was made, after a first session
was killed, or between the first write and its line in the run log. Now the ``decomposed`` line
holds the sha256 of the journal's bytes as the decomposition left them, taken only of lines that
are the interface nodes it meant to write.

The run is started by the decomposition's own code over a real graph store and a real target; its
sessions, gate and reviewer are the loop's fakes.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import design_review_rig as opening
import pytest
from loop_fakes import KilledError, Rig
from orch_helpers import SCRIPTED_BOUNDS
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import node
from test_the_run_finds_a_journal_line_changed_at_any_time_by_its_own_fingerprint import (
    DAMAGE as LATER_DAMAGE,
)
from test_the_run_finds_a_journal_line_changed_at_any_time_by_its_own_fingerprint import (
    Kept,
    _change,
    _halted_for_the_journal,
    _journal,
    _of,
    _rows,
    _run,
)

from physgate.orchestrator import decompose
from physgate.orchestrator.events import Decomposed, WriteDone, read_events
from physgate.orchestrator.exceptions import DecompositionError
from physgate.orchestrator.git import init_repo
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import ModelStrings
from physgate.state.store import JOURNAL_NAME

#: The models the loop's fake reviewer and sessions stand for.
MODELS = ModelStrings(
    decomposition="claude-sonnet-5",
    roles=dict.fromkeys(opening.ROLES, "claude-sonnet-5"),
    reviewers=dict.fromkeys(opening.ROLES, "claude-opus-5-5"),
)
#: The one line here is the first, so a cut leaves a part of it.
DAMAGE = {
    **LATER_DAMAGE,
    "cut": (
        lambda path, _revision: path.write_bytes(path.read_bytes()[:40]) and None,
        "is missing or ends before revision",
    ),
}
BOUNDS = SCRIPTED_BOUNDS.model_copy(update={"infra_retry_delays_s": ()})


def _planned(tmp_path: Path) -> Rig:
    """A run whose plan was made by a process that ended: one interface node, at revision 1."""
    fields: dict[str, Any] = {"models": MODELS, "os_layer_absent": "allow", "gate_mode": "on"}
    run_dir = opening.started(tmp_path, None, review=None, bounds=BOUNDS, **fields)
    given = opening.config(tmp_path / "target", None, models=MODELS)
    held = {name: getattr(given, name) for name in ("run_id", "seed", "target_head", "models")}
    names = [
        row["subtask_id"] for row in opening.lines(run_dir) if row["kind"] == "subtask_planned"
    ]
    writes = {
        names[0]: [node("drive.motor", "control", "iface.drive", v=12)],
        names[1]: [node("fw.main", "firmware", "iface.drive", v=12)],
    }
    return Rig(run_dir, diff=Kept(root=run_dir / "store", writes=writes), config_overrides=held)


def test_the_decomposition_s_line_holds_the_fingerprint_of_the_interface_nodes_it_wrote(
    tmp_path: Path,
) -> None:
    rig = _planned(tmp_path)
    (line,) = _of(rig, "decomposed")
    data = _journal(rig).read_bytes()
    assert line["head_revision"] == 1 == len(data.splitlines())
    assert line.get("journal_sha256") == hashlib.sha256(data).hexdigest()
    held = replay(read_events(rig.run_dir / "events.jsonl")).journal_print
    assert held == (1, line["journal_sha256"])


@pytest.mark.parametrize("command", ["run", "resume"])
@pytest.mark.parametrize("damage", DAMAGE)
def test_a_journal_changed_after_the_plan_was_made_starts_nothing(
    tmp_path: Path, damage: str, command: str
) -> None:
    rig = _planned(tmp_path)
    before = len(_rows(rig))
    harm, says = DAMAGE[damage]
    harm(_journal(rig), 1)
    loop = rig.open()
    assert _run(loop, getattr(loop, command)) == "halted"
    assert rig.dispatcher.requests == [], "a session was started on that journal"
    assert [row["kind"] for row in _rows(rig)[before:]][:2] == ["incident", "halted"]
    _halted_for_the_journal(rig, says)


def test_a_journal_changed_after_the_first_session_was_killed_starts_nothing(
    tmp_path: Path,
) -> None:
    rig = _planned(tmp_path)
    rig.dispatcher.kill_on = 1
    loop = rig.open()
    assert _run(loop, loop.run) == "killed"
    _change(_journal(rig), 1)
    loop = rig.open()
    assert _run(loop, loop.resume) == "halted"
    assert len(rig.dispatcher.requests) == 1, "a session was started on that journal"
    _halted_for_the_journal(rig, "up to revision 1")


def test_a_first_write_that_landed_unrecorded_is_not_recorded_over_a_changed_line(
    tmp_path: Path,
) -> None:
    rig = _planned(tmp_path)
    loop = rig.open()
    emit = loop._emit  # noqa: SLF001 - the loop's own writer

    def dying(event: Any) -> None:  # noqa: ANN401 - any line
        if isinstance(event, WriteDone):
            raise KilledError
        emit(event)

    loop._emit = dying  # type: ignore[method-assign]  # noqa: SLF001
    assert _run(loop, loop.run) == "killed"
    assert len(_journal(rig).read_bytes().splitlines()) == 2
    _change(_journal(rig), 1)
    loop = rig.open()
    assert _run(loop, loop.resume) == "halted"
    assert _of(rig, "write_done") == [], "a fingerprint was taken of bytes nobody checked"
    _halted_for_the_journal(rig, "up to revision 1")


def test_a_run_whose_journal_is_as_the_decomposition_left_it_goes_on(tmp_path: Path) -> None:
    rig = _planned(tmp_path)
    loop = rig.open()
    _run(loop, loop.run)
    assert [w["revision"] for w in _of(rig, "write_done")] == [2, 3]
    assert _of(rig, "incident") == []


def test_an_older_decomposition_s_line_replays_and_its_run_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the field the run is held from each process's start only, until its next write."""
    monkeypatch.setattr(decompose, "_fingerprint_as_written", lambda *_: None)
    rig = _planned(tmp_path)
    log = rig.run_dir / "events.jsonl"
    (line,) = [e for e in read_events(log) if isinstance(e, Decomposed)]
    assert "journal_sha256" not in line.model_dump_json()
    assert replay(read_events(log)).journal_print is None
    loop = rig.open()
    _run(loop, loop.run)
    assert ["journal_sha256" in w for w in _of(rig, "write_done")] == [True, True]
    assert _of(rig, "incident") == []


@pytest.mark.parametrize("damage", DAMAGE)
def test_no_run_is_started_over_interface_nodes_that_are_not_the_ones_the_plan_gave(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    """The fingerprint is of bytes that were checked, never of whatever is there."""
    _meanwhile(monkeypatch, lambda path: DAMAGE[damage][0](path, 1))
    refused = opening.outcome_of(lambda: opening.started(tmp_path, None, review=None))
    assert isinstance(refused, DecompositionError), refused
    assert "the interface nodes the plan gave" in str(refused)
    assert not [
        row
        for row in (tmp_path / "run").glob("events.jsonl")
        if b'"decomposed"' in row.read_bytes()
    ]


def test_a_journal_that_only_grew_before_the_plan_was_recorded_is_judged_by_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def grow(path: Path) -> None:
        line = json.loads(path.read_bytes().splitlines()[-1])
        line |= {"rev": 2, "version": 2, "op": "write"}
        with path.open("ab") as handle:
            handle.write(json.dumps(line).encode() + b"\n")

    _meanwhile(monkeypatch, grow)
    rig = opening.outcome_of(lambda: _planned(tmp_path))
    assert isinstance(rig, Rig), rig
    loop = rig.open()
    assert _run(loop, loop.run) == "halted"
    assert rig.dispatcher.requests == []
    _halted_for_the_journal(rig, "journal revision 2, a write of iface.drive, was not written")


def _meanwhile(monkeypatch: pytest.MonkeyPatch, harm: Callable[[Path], None]) -> None:
    """Have something change the journal once its nodes are written and before the run's line."""

    def committing(root: Path) -> None:
        init_repo(root)
        harm(root / JOURNAL_NAME)

    monkeypatch.setattr("physgate.orchestrator.decompose.init_repo", committing)
