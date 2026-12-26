"""A restart of a rejected designer supersedes the passes, closes holds, and lets its builder run.

A run of sizing, control (a designer), firmware (control's builder, read by electrical) and
electrical, with sizing's closing pass and integration: control fails every attempt and a
person rejects it, so firmware is held for good and the run ends ``unrun``, naming control as
restartable. A person restarts control: the line supersedes sizing's closing pass and
integration's subtask by successors issued the listing lines written again, re-points the
design pair to control's successor, and the run, resumed, builds control's successor, then
firmware, and ends ``done`` with the integration call run.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from loop_fakes import FakeChanges, FakeMaterial, Rig
from sign_off_rig import before_the_sign_off_rule  # noqa: F401 - the fixture, by name
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import INTEG
from test_a_queue_decision_acts_at_a_boundary import _layer, decide
from test_a_reader_is_held_only_on_a_producer_that_is_with_a_person import held_for_good_run
from wait_cycle_rig import (
    CLOSING,
    CONTROL,
    ELECTRICAL,
    FIRMWARE,
    SIZING,
    Shape,
    bounded,
    first_run,
    resumed,
)

from physgate import roles
from physgate.orchestrator.cli import module_dirs_of
from physgate.orchestrator.declaration import Declaration, DeclarationError, parse
from physgate.orchestrator.decompose import _Issued, _line_of
from physgate.orchestrator.events import (
    Event,
    IntegrationGateRan,
    SubtaskPlanned,
    SubtaskRestarted,
    read_events,
)
from physgate.orchestrator.queue import read_queue
from physgate.orchestrator.record import PlanEntry
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.restart import restart_role
from physgate.orchestrator.restart_rules import refusal
from physgate.orchestrator.waiting import printed_step

#: The logs of runs older versions recorded, each to be read as it always was.
RECORDED = Path(__file__).resolve().parent

pytestmark = pytest.mark.usefixtures("before_the_budget_was_recorded")


@pytest.fixture(autouse=True)
def _sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def _line(state: RunState, subtask_id: str, *, spec: bool = False) -> str:
    plan = state.subtasks[subtask_id].plan
    entry = PlanEntry(
        subtask_id=plan.subtask_id,
        spec_path=plan.spec_path,
        assigned_role=plan.assigned_role,
        module_dir=plan.module_dir,
    )
    line = _line_of(_Issued(entry=entry, module=f"m {subtask_id}", spec=""))
    return f"{line}, specification `{plan.spec_path}`" if spec else line


@dataclass
class Store:
    """The run branch: the passes' texts list the modules as the decomposition's writer does."""

    state: RunState
    head_at: str
    files: dict[str, dict[str, str]] = field(default_factory=dict)

    def head(self) -> str:
        return self.head_at

    def read(self, commit: str, path: str) -> str:
        criteria = "\n## Acceptance criteria\n\n1. Holds.\n"
        if path == self.state.subtasks[CLOSING].plan.spec_path:
            listed = [_line(self.state, s) for s in (CONTROL, FIRMWARE, ELECTRICAL)]
            return "Close sizing.\n\n" + "\n".join(listed) + "\n" + criteria
        if path == self.state.subtasks[INTEG].plan.spec_path:
            order = (SIZING, CONTROL, FIRMWARE, ELECTRICAL, CLOSING)
            listed = [_line(self.state, s, spec=True) for s in order]
            return "Integrate.\n\n" + "\n".join(listed) + "\n" + criteria
        return "Design the controller.\n" + criteria

    def commit(self, parent: str, files: Mapping[str, str], message: str) -> str:
        sha = hashlib.sha1(f"{parent}{sorted(files.items())}".encode()).hexdigest()
        self.files[sha] = dict(files)
        return sha

    def move(self, parent: str, commit: str) -> None:
        assert self.head_at == parent
        self.head_at = commit

    def unmovable(self) -> str | None:
        return None


def _restart(rig: Rig, store: Store, **kw: Any) -> Any:
    args: dict[str, Any] = {
        "store_for": lambda _config: store,
        "subtask": CONTROL,
        "role": None,
        "note": "Design for a 2 ms loop period; the brief's 20 ms is a typo.",
        "by": "a person",
        "os_user": "person",
        "material": FakeMaterial(),
        "dry_run": True,
        "sha256": None,
    }
    args.update(kw)
    return restart_role(rig.run_dir, **args)


def test_a_restarted_designer_supersedes_the_passes_and_its_builder_runs(
    tmp_path: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rig, step, _ = held_for_good_run(tmp_path, monkeypatch)
    assert step == "unrun"
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert state.subtasks[CONTROL].status == "rejected"
    assert state.subtasks[FIRMWARE].status == "planned"
    printed, status = printed_step(step, state)
    assert status == 1
    assert [(u["subtask"], u["restartable"]) for u in printed["complete_except"]] == [  # type: ignore[attr-defined]
        (CONTROL, True),
        (FIRMWARE, False),
    ]
    # A module that never ran is not restarted: it is no rejected module.
    with pytest.raises(Exception, match="cannot be restarted"):
        _restart(rig, Store(state, state.run_head or ""), subtask=FIRMWARE)

    assert state.run_head is not None
    store = Store(state, state.run_head)
    proposal = _restart(rig, store).proposal
    assert [old for old, _, _ in proposal.superseded] == [CLOSING, INTEG]
    line = _restart(rig, store, dry_run=False, sha256=proposal.sha256).line
    assert line is not None
    successor = line.successor
    # Firmware's hold on control's design is closed by the line; it holds again on the successor.
    assert [h.model_dump() for h in line.holds_closed] == [
        {"wait": "builder", "subtask_id": FIRMWARE, "on": CONTROL}
    ]
    closing_new, integ_new = (p.successor for p in line.superseded)
    # The passes' successors are issued the old texts with the replaced listing lines alone.
    issued = store.files[line.commit]
    closing_text = issued[line.superseded[0].spec_path]
    assert f"`{CONTROL}`" not in closing_text and f"`{successor}`" in closing_text
    integ_text = issued[line.superseded[1].spec_path]
    assert f"`{CLOSING}`" not in integ_text and f"`{closing_new}`" in integ_text

    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert [state.subtasks[s].status for s in (CONTROL, CLOSING, INTEG)] == ["superseded"] * 3
    assert state.order == [SIZING, successor, FIRMWARE, ELECTRICAL, closing_new, integ_new]
    assert state.completion_subtask == integ_new
    assert state.closing_pass() == closing_new
    assert [(p.designer, p.builder) for p in state.design_pairs or ()] == [(successor, FIRMWARE)]

    # The successors write what their predecessors wrote; integration declares the new order.
    rig.diff.writes[successor] = rig.diff.writes[CONTROL]
    rig.diff.writes[closing_new] = rig.diff.writes[CLOSING]
    declared = (SIZING, successor, FIRMWARE, ELECTRICAL)
    # Control's successor merged, so its sign-off is owed: the run waits for the person.
    assert _resumed(rig, integ_new, declared) == "wait"
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert state.sign_offs_open() == [successor]
    assert all(state.subtasks[s].status == "done" for s in state.order if s != integ_new)
    (item,) = [i for i in read_queue(rig.run_dir).open_items() if i.subtask_id == successor]
    decide(rig.run_dir, "approve", item_id=item.item_id)
    end = _resumed(rig, integ_new, declared)
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    statuses = {s: state.subtasks[s].status for s in state.order}
    assert statuses == dict.fromkeys(state.order, "done"), (end, statuses)
    assert isinstance(state.integration, IntegrationGateRan)
    assert end == "done"
    assert printed_step(end, state) == ({"step": "done"}, 0)


def test_the_change_check_and_the_record_take_the_same_name_for_a_restarted_module(
    tmp_path: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The map ``run`` and ``resume`` give the change check, over a real restart's log: the module
    # is named by its successor in both readers, and its old id is a module in neither.
    rig, _, _ = held_for_good_run(tmp_path, monkeypatch)
    before = read_events(rig.run_dir / "events.jsonl")
    state = replay(before)
    assert list(module_dirs_of(before)) == state.order  # with no restart, the plan's own order
    store = Store(state, state.run_head or "")
    proposal = _restart(rig, store).proposal
    line = _restart(rig, store, dry_run=False, sha256=proposal.sha256).line
    assert line is not None
    log = read_events(rig.run_dir / "events.jsonl")
    state = replay(log)
    planned = module_dirs_of(log)
    assert list(planned) == state.order
    assert planned == {s: state.subtasks[s].plan.module_dir for s in state.order}

    integration = state.completion_subtask
    assert integration is not None
    # In any order in the file, read in the record's order: the successor in its module's place.
    data = json.dumps({"complete": sorted(state.modules(), reverse=True)}).encode()
    assert parse(data, planned, integration).modules == tuple(state.modules())
    assert line.successor in state.modules()
    # The record refuses the old id, so the change check does, before a line is written.
    assert CONTROL not in state.modules()
    with pytest.raises(DeclarationError, match=f"names {CONTROL}, which is no subtask"):
        parse(json.dumps({"complete": [CONTROL]}).encode(), planned, integration)
    # The closing pass's successor is still a later pass over sizing's module.
    closing = state.closing_pass()
    assert closing is not None
    with pytest.raises(DeclarationError, match=f"name that module by {SIZING}"):
        parse(json.dumps({"complete": [closing]}).encode(), planned, integration)


@pytest.mark.parametrize("log", sorted(RECORDED.rglob("events.jsonl")), ids=lambda p: p.parent.name)
def test_a_recorded_log_without_a_restart_gives_the_map_it_always_gave(log: Path) -> None:
    events = read_events(log)
    planned = [(e.subtask_id, e.module_dir) for e in events if isinstance(e, SubtaskPlanned)]
    assert planned
    assert list(module_dirs_of(events).items()) == planned
    assert [subtask_id for subtask_id, _ in planned] == replay(events).order


def test_a_module_restarted_twice_is_named_by_its_last_successor(
    tmp_path: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rig, _, _ = held_for_good_run(tmp_path, monkeypatch)
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    store = Store(state, state.run_head or "")
    proposal = _restart(rig, store).proposal
    line = _restart(rig, store, dry_run=False, sha256=proposal.sha256).line
    assert line is not None
    log: list[Event] = list(read_events(rig.run_dir / "events.jsonl"))
    once = list(module_dirs_of(log))
    # A second restart of the same module, its line made from the first's.
    again = SubtaskRestarted.model_construct(
        **{
            **dict(line),
            "subtask_id": line.successor,
            "successor": "control-again",
            "number": 2,
            "superseded": (),
        }
    )
    twice = module_dirs_of([*log, again])
    assert list(twice) == ["control-again" if s == line.successor else s for s in once]
    assert twice["control-again"] == state.subtasks[CONTROL].plan.module_dir


def _resumed(rig: Rig, integration: str, declared: tuple[str, ...]) -> str:
    """A fresh process takes the run over, integration's successor declaring ``declared``."""
    loop = bounded(rig.open())
    changes = loop._changes  # noqa: SLF001 - the rig's checker
    assert isinstance(changes, FakeChanges)
    changes.declares[integration] = Declaration(modules=declared, sha256="d" * 64)
    _layer(loop)
    try:
        return str(loop.resume().kind)
    finally:
        loop.close()


def test_integration_s_subtask_is_never_dispatched_beside_a_rejected_module(
    tmp_path: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Even under gate mode off, where the call is skipped whether or not every module merged,
    # integration's subtask waits for a design every module merged, so the rule refusing a
    # restart once it was dispatched is not reached here: the module stays restartable.
    shape = Shape(order=(SIZING, CONTROL, ELECTRICAL), reads=((SIZING, ELECTRICAL),))
    rig = shape.rig(tmp_path, verdicts=("pass", "fail", "fail", "fail"))
    rig.gate_mode = "off"
    first_run(rig, monkeypatch, shape)
    (item,) = [i for i in read_queue(rig.run_dir).open_items() if i.subtask_id == CONTROL]
    decide(rig.run_dir, "reject", "no design", item_id=item.item_id)
    assert resumed(rig, monkeypatch, shape) == "done"
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert state.subtasks[CONTROL].status == "rejected"
    assert state.subtasks[INTEG].attempts == []
    assert refusal(state, CONTROL) is None
    # Were it dispatched, by a path the loop does not have today, the restart would be refused.
    state.subtasks[INTEG].attempts.append(state.subtasks[CONTROL].attempts[-1])
    assert refusal(state, CONTROL) == (
        "integration's subtask was dispatched: restarting after it is designed, not built"
    )
