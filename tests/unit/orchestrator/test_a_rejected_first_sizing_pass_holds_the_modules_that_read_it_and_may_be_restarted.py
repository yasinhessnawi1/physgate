"""A rejected first sizing pass holds the modules that read it, and a person may restart it.

Every module reads what sizing's first pass sizes. In a run that allows restarts, the first pass
used to be refused a restart outright, and nothing held the modules after it once it was
rejected: they were dispatched at once, so by the time the run ended a restart would have had to
run merged modules again. A run started under ``sizing_restart: hold`` (a recorded parameter,
named on the run's first line) does otherwise: once the first pass ends rejected while nothing
after it has run, the run ends there, owing the restart (``restart_owed``), and prints
``incomplete``, exit 1, naming the pass restartable. No dispatch is written while the restart is
owed, and replay refuses one.

The person restarts it with the command as any other module (``--role sizing`` names the first
pass): the restart supersedes the first pass, the closing pass and integration, and issues the
closing pass and integration again with the successor named where the first pass was. The
successor is the module's first subtask, so its attempt follows sizing's interfaces as the first
pass's did. Once the module's allowance is spent, the hold lifts and the run goes on as it always
did. Once a module after the first pass has an attempt, the hold does not apply, and the pass is
refused a restart with the words it always was.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import test_sizing_opens_and_closes_the_domain_work_and_integration_ends_it as decomposition
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from loop_fakes import FakeChanges, FakeMaterial, FakeReviewer, KilledError, Rig
from sizing_restart_rig import (
    ATTEMPTS,
    BUDGET,
    CLOSING,
    DRIVE,
    FW,
    INTEG,
    PLAN,
    first_pass_rejected,
    layer,
    reject_open_item,
    rig,
    sizing_registered,  # noqa: F401 - the fixture, by name
    stopped_before,
)
from test_a_person_restarts_a_module_that_ended_without_a_merge import Store

from physgate.contracts.pairs import ContractPair, Side
from physgate.evaluation.observe.cost import require_ended
from physgate.evaluation.observe.exceptions import NotEndedError
from physgate.orchestrator import restart_rules
from physgate.orchestrator.decompose import _closing_spec, _Issued, _line_of, respecified
from physgate.orchestrator.events import (
    DispatchHeld,
    DispatchReleased,
    Followable,
    RunStarted,
    StageEntered,
    SubtaskRestarted,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, RunConfigError
from physgate.orchestrator.plan import InterfaceConsumers, SystemRequirement
from physgate.orchestrator.ports import ChangeCheck
from physgate.orchestrator.record import DecompositionSummary, PlanEntry
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.restart import Outcome, restart_role, subtask_of_role
from physgate.orchestrator.waiting import printed_step
from physgate.series.seal import SessionSeries

pytestmark = pytest.mark.usefixtures("sizing_registered")

#: The words the first pass was refused a restart with before the hold, and still is outside it.
NEVER = "sizing's passes are never restarted: every module depends on them"
NOTE = "Size the battery for the 2 A stall current; the brief's 1 A was the running current."
#: What sizing's first pass fails with until it is restarted, and its successor passes with.
FAILS = ["fail"] * ATTEMPTS
#: The decomposition's record: the commit that issued the plan's specifications, the run
#: branch's head until something merges, and the interface sizing's opening pass follows.
DECOMPOSED = DecompositionSummary(
    session_id="decomposition",
    model="claude-sonnet-5",
    num_turns=1,
    subtasks=len(PLAN),
    interface_nodes=("iface.budget",),
    spec_commit="e" * 40,
    head_revision=1,
    followable=Followable(role="sizing", payload_sha256={"iface.budget": "0" * 64}),
)


def _state(run: Rig) -> RunState:
    return replay(read_events(run.run_dir / "events.jsonl"))


def _held(tmp_path: Path, **fields: Any) -> Rig:  # noqa: ANN401 - the rig's own
    """A run under the hold whose first pass was rejected before drive began."""
    run = rig(tmp_path / "run", hold=True, reviewer=FakeReviewer(verdicts=list(FAILS)), **fields)
    assert first_pass_rejected(run, decomposed=DECOMPOSED).kind == "restart_owed"
    return run


def test_a_run_that_ends_owing_the_restart_has_ended_and_may_be_compared(tmp_path: Path) -> None:
    """It goes no further by itself, and a run a person restarted is never made again."""
    refused: NotEndedError | None = None
    try:
        require_ended(_held(tmp_path).run_dir)
    except NotEndedError as exc:
        refused = exc
    assert refused is None, refused


def _issued(entry: PlanEntry, module: str) -> _Issued:
    return _Issued(entry=entry, module=module, spec="")


def _store(run: Rig) -> Store:
    """The run branch with the passes' specifications as the harness writes them."""
    state = _state(run)
    assert state.run_head is not None
    by_id = {one.subtask_id: one for one in PLAN}
    modules = {BUDGET: "budget", DRIVE: "drive", FW: "fw", CLOSING: "budget"}
    closing = _closing_spec(
        _issued(by_id[BUDGET], "budget"), [_issued(by_id[s], modules[s]) for s in (DRIVE, FW)]
    )
    listed = [
        f"{_line_of(_issued(by_id[s], modules[s]))}, specification `{by_id[s].spec_path}`"
        for s in (BUDGET, DRIVE, FW, CLOSING)
    ]
    integration = "\n".join(["# Integration", "", *listed, "", "## Acceptance criteria", ""])
    files = {by_id[CLOSING].spec_path: closing, by_id[INTEG].spec_path: integration}
    return Store(head_at=state.run_head, files={state.run_head: files})


def _restart(run: Rig, store: Store) -> SubtaskRestarted:
    """A person restarts sizing by its role: the dry run, then the real call with its digest."""
    args: dict[str, Any] = {
        "store_for": lambda _config: store,
        "subtask": None,
        "role": "sizing",
        "note": NOTE,
        "by": "a person",
        "os_user": "person",
        "material": FakeMaterial(),
    }
    shown: Outcome = restart_role(run.run_dir, dry_run=True, sha256=None, **args)
    done = restart_role(run.run_dir, dry_run=False, sha256=shown.proposal.sha256, **args)
    assert done.line is not None
    return done.line


# -- the hold ----------------------------------------------------------------------------------


def test_under_the_hold_the_run_ends_owing_the_restart_and_dispatches_nothing_after_it(
    tmp_path: Path,
) -> None:
    run = _held(tmp_path)
    state = _state(run)
    assert state.subtasks[BUDGET].status == "rejected"
    assert state.next_step().kind == "restart_owed"
    assert all(not state.subtasks[s].attempts for s in (DRIVE, FW, CLOSING, INTEG))
    # A fresh process finds the same end, and writes nothing of drive.
    loop = run.open()
    layer(loop)
    stopped_before(loop, DRIVE)
    assert loop.resume().kind == "restart_owed"
    loop.close()


def test_no_dispatch_line_is_allowed_while_the_restart_is_owed(tmp_path: Path) -> None:
    events = read_events(_held(tmp_path).run_dir / "events.jsonl")
    last = events[-1]
    dispatch = StageEntered(
        seq=len(events),
        ts=last.ts,
        run_id=last.run_id,
        gate_mode=last.gate_mode,
        subtask_id=DRIVE,
        attempt=1,
        stage="resolve",
        decisions_bytes=None,
    )
    with pytest.raises(CorruptEventLogError) as caught:
        replay([*events, dispatch])
    reason = caught.value.context["reason"]
    assert DRIVE in reason and BUDGET in reason and "restart" in reason


def test_the_end_prints_incomplete_naming_the_first_pass_restartable(tmp_path: Path) -> None:
    state = _state(_held(tmp_path))
    assert printed_step(state.next_step().kind, state) == (
        {
            "step": "incomplete",
            "complete_except": [
                {
                    "subtask": BUDGET,
                    "role": "sizing",
                    "why": f"rejected by a person, attempt {ATTEMPTS}",
                    "restartable": True,
                }
            ],
        },
        1,
    )


def test_the_hold_is_on_the_first_line_and_a_resume_under_another_config_is_refused(
    tmp_path: Path,
) -> None:
    run = _held(tmp_path)
    first = read_events(run.run_dir / "events.jsonl")[0]
    assert isinstance(first, RunStarted) and first.sizing_restart == "hold"
    assert json.loads((run.run_dir / "run.json").read_text())["sizing_restart"] == "hold"
    other = Rig(run.run_dir, reviewer=run.reviewer, config_overrides=dict(run.config_overrides))
    other.config_overrides.pop("sizing_restart")
    with pytest.raises(RunConfigError):
        other.open()
    # A first line that does not name the hold its configuration records is no line of this run.
    log = run.run_dir / "events.jsonl"
    rows = log.read_text().splitlines()
    log.write_text(
        "\n".join([json.dumps(json.loads(rows[0]) | {"sizing_restart": None}), *rows[1:]]) + "\n"
    )
    with pytest.raises(RunConfigError, match="sizing hold"):
        run.open()


def test_a_run_that_allows_no_restart_cannot_name_the_hold(tmp_path: Path) -> None:
    recording = rig(tmp_path / "run", hold=True, reviewer=FakeReviewer())
    recording.config_overrides["queue_decisions"] = "record"
    with pytest.raises(ValueError, match="sizing_restart"):
        recording.open()


# -- the restart -------------------------------------------------------------------------------


def test_the_first_pass_may_be_restarted_and_the_restart_supersedes_both_passes(
    tmp_path: Path,
) -> None:
    run = _held(tmp_path)
    state = _state(run)
    assert restart_rules.refusal(state, BUDGET) is None
    assert restart_rules.place_refusal(state, BUDGET) is None
    assert restart_rules.refusal(state, CLOSING) == NEVER
    assert subtask_of_role(state, "sizing") == BUDGET
    line = _restart(run, _store(run))
    assert line.subtask_id == BUDGET
    assert [one.subtask_id for one in line.superseded] == [CLOSING, INTEG]
    after = _state(run)
    assert all(after.subtasks[s].status == "superseded" for s in (BUDGET, CLOSING, INTEG))
    successors = [line.successor, *(one.successor for one in line.superseded)]
    assert [after.order[i] for i in (0, 3, 4)] == successors
    assert after.closing_pass() == line.superseded[0].successor
    assert after.completion_subtask == line.superseded[1].successor
    step = after.next_step()
    assert (step.kind, step.subtask_id) == ("attempt", line.successor)


def test_the_passes_are_issued_again_naming_the_first_pass_s_successor(tmp_path: Path) -> None:
    # The texts the real decomposition writes: the closing pass names the first pass in its
    # opening paragraph, and integration lists it with the other modules.
    modules = [decomposition.BUDGET, decomposition.DRIVE, decomposition.FW]
    run_dir, repo = decomposition.started(
        tmp_path, decomposition.integrated(modules), decomposition.BOTH
    )
    budget, _, _, closing, integration = decomposition.planned(run_dir)
    branch = "physgate/run-a/run"

    def issued(path: str) -> str:
        shown = subprocess.run(
            ["git", "-C", str(repo), "show", f"{branch}:{path}"],
            check=True,
            capture_output=True,
            text=True,
        )
        return shown.stdout

    def entry(one: Any, new: str | None = None) -> PlanEntry:  # noqa: ANN401 - a planned line
        subtask = new or one.subtask_id
        return PlanEntry(
            subtask_id=subtask,
            spec_path=f".physgate/specs/{subtask}.md" if new else one.spec_path,
            assigned_role=one.assigned_role,
            module_dir=one.module_dir,
        )

    successor = "budget-0a0b0c"
    renamed = {budget.subtask_id: (entry(budget), entry(budget, new=successor))}
    closing_was = issued(closing.spec_path)
    closing_now = respecified(closing_was, renamed)
    assert f"`{budget.subtask_id}`" in closing_was and f"`{budget.subtask_id}`" not in closing_now
    changed = [
        (a, b)
        for a, b in zip(closing_was.split("\n"), closing_now.split("\n"), strict=True)
        if a != b
    ]
    assert len(changed) == 1
    assert (
        f"`{successor}`" in changed[0][1] and f"`.physgate/specs/{successor}.md`" in changed[0][1]
    )
    # Integration lists the closing pass too, which the restart supersedes before it.
    closing_new = "budget-0d0e0f"
    renamed[closing.subtask_id] = (entry(closing), entry(closing, new=closing_new))
    integration_was = issued(integration.spec_path)
    integration_now = respecified(integration_was, renamed)
    changed = [
        (a, b)
        for a, b in zip(integration_was.split("\n"), integration_now.split("\n"), strict=True)
        if a != b
    ]
    assert len(changed) == 2


@dataclass
class Following(FakeChanges):
    """The change check's stand-in, recording the attempt each check was told to follow."""

    told: list[tuple[str, int | None]] = field(default_factory=list)

    def check(
        self,
        subtask_id: str,
        attempt_commit: str,
        role: str,
        *,
        series: SessionSeries | None = None,
        follows: int | None = None,
        find_nodes: frozenset[str] = frozenset(),
    ) -> ChangeCheck:
        self.told.append((subtask_id, follows))
        return super().check(subtask_id, attempt_commit, role, series=series, follows=follows)


def test_the_successor_is_the_module_s_first_subtask_and_follows_sizing_s_interfaces(
    tmp_path: Path,
) -> None:
    changes = Following()
    run = rig(
        tmp_path / "run", hold=True, reviewer=FakeReviewer(verdicts=list(FAILS)), changes=changes
    )
    assert first_pass_rejected(run, decomposed=DECOMPOSED).kind == "restart_owed"
    assert changes.told == [(BUDGET, n) for n in range(1, ATTEMPTS + 1)]
    line = _restart(run, _store(run))
    loop = run.open()
    layer(loop)
    stopped_before(loop, DRIVE)
    with pytest.raises(KilledError):
        loop.resume()
    loop.close()
    # The successor's first attempt was told to follow, as the first pass's own were, and it
    # merged: its merge is the opening pass's, which writes the interfaces it followed.
    assert changes.told[ATTEMPTS:] == [(line.successor, 1)]
    state = _state(run)
    assert state.subtasks[line.successor].status == "done"
    assert line.successor in state.modules()
    assert state.follows(line.successor) == 1
    step = state.next_step()
    assert (step.kind, step.subtask_id) == ("attempt", DRIVE)


def test_with_the_allowance_spent_the_hold_lifts_and_drive_is_dispatched(tmp_path: Path) -> None:
    # The first pass and its two successors each fail every attempt; the third is rejected with
    # the allowance spent, and the run goes on as it always did.
    run = rig(tmp_path / "run", hold=True, reviewer=FakeReviewer(verdicts=FAILS * 3))
    assert first_pass_rejected(run, decomposed=DECOMPOSED).kind == "restart_owed"
    store = _store(run)
    first = _restart(run, store)
    assert first_pass_rejected(run, start=False).kind == "restart_owed"
    assert _state(run).subtasks[first.successor].status == "rejected"
    second = _restart(run, store)
    loop = run.open()
    layer(loop)
    stopped_before(loop, DRIVE)
    with pytest.raises(KilledError):
        loop.resume()
    loop.close()
    reject_open_item(run.run_dir)
    loop = run.open()
    layer(loop)
    stopped_before(loop, DRIVE)
    with pytest.raises(KilledError):  # the hold lifted: drive's dispatch is written next
        loop.resume()
    loop.close()
    state = _state(run)
    assert state.subtasks[second.successor].status == "rejected"
    why = restart_rules.refusal(state, second.successor)
    assert why == "its module was restarted 2 times, the run's allowance per module"
    step = state.next_step()
    assert (step.kind, step.subtask_id) == ("attempt", DRIVE)


def test_with_the_allowance_spent_after_the_hold_no_restart_is_owed(tmp_path: Path) -> None:
    # The hold owed each restart while the allowance lasted; the last successor rejected with
    # the allowance spent owes none, and holds no dispatch, though nothing after it has run.
    run = rig(tmp_path / "run", hold=True, reviewer=FakeReviewer(verdicts=FAILS * 3))
    assert first_pass_rejected(run, decomposed=DECOMPOSED).kind == "restart_owed"
    store = _store(run)
    first = _restart(run, store)
    owed = first_pass_rejected(run, start=False)
    assert owed.kind == "restart_owed"
    assert restart_rules.restart_owed(_state(run)) == first.successor
    second = _restart(run, store)
    loop = run.open()
    layer(loop)
    stopped_before(loop, DRIVE)
    with pytest.raises(KilledError):
        loop.resume()
    loop.close()
    reject_open_item(run.run_dir)
    loop = run.open()
    layer(loop)
    stopped_before(loop, DRIVE)
    with pytest.raises(KilledError):  # the decision is taken, and drive's dispatch is next
        loop.resume()
    loop.close()
    state = _state(run)
    assert state.subtasks[second.successor].status == "rejected"
    assert restart_rules.restart_owed(state) is None
    assert restart_rules.held_dispatch(state, DRIVE) is None


def test_once_another_module_ran_the_hold_does_not_apply(tmp_path: Path) -> None:
    # Nothing stops the process before drive: drive is dispatched while the first pass waits on
    # a person, and its rejection comes after drive ran.
    run = rig(tmp_path / "run", hold=True, reviewer=FakeReviewer(verdicts=list(FAILS)))
    loop = run.open()
    loop.start(PLAN)
    layer(loop)
    stopped_before(loop, FW)
    with pytest.raises(KilledError):
        loop.run()
    loop.close()
    state = _state(run)
    assert state.subtasks[DRIVE].attempts
    reject_open_item(run.run_dir)
    loop = run.open()
    layer(loop)
    stopped_before(loop, FW)
    with pytest.raises(KilledError):
        loop.resume()
    loop.close()
    state = _state(run)
    assert state.subtasks[BUDGET].status == "rejected"
    assert restart_rules.refusal(state, BUDGET) == NEVER
    assert state.next_step().kind != "restart_owed"


def _side(subtask_id: str, role: str) -> Side:
    return Side(module=subtask_id.rsplit("-", 1)[0], subtask_id=subtask_id, role=role)


#: The plan's record where drive and firmware read what sizing's first pass produces: each is
#: held while the first pass waits on a person, with no process stopped.
READ_FROM_SIZING = DECOMPOSED.model_copy(
    update={
        "interface_consumers": (
            InterfaceConsumers(interface="iface.budget", consumers=("drive", "fw")),
        ),
        "system_requirements": (
            SystemRequirement.model_validate_json(
                '{"requirement": "1", "contributing": [{"module": "drive", "criterion": "1"}]}'
            ),
        ),
        "contract_pairs": tuple(
            ContractPair(
                producer=_side(BUDGET, "sizing"),
                consumer=_side(reader, role),
                interfaces=("iface.budget",),
            )
            for reader, role in ((DRIVE, "control"), (FW, "firmware"))
        ),
    }
)


def test_readers_held_on_the_first_pass_stay_held_and_the_restart_closes_their_holds(
    tmp_path: Path,
) -> None:
    run = rig(tmp_path / "run", hold=True, reviewer=FakeReviewer(verdicts=list(FAILS)))
    loop = run.open()
    loop.record.start(PLAN, decomposed=READ_FROM_SIZING)
    layer(loop)
    assert (
        loop.run().kind == "wait"
    )  # drive and firmware held while the first pass is with a person
    loop.close()
    state = _state(run)
    assert sorted(state.producer_waits.open) == [(DRIVE, BUDGET), (FW, BUDGET)]
    reject_open_item(run.run_dir)
    loop = run.open()
    layer(loop)
    assert loop.resume().kind == "restart_owed"  # not the readers' release: the restart is owed
    loop.close()
    events = read_events(run.run_dir / "events.jsonl")
    state = replay(events)
    assert sorted(state.producer_waits.open) == [(DRIVE, BUDGET), (FW, BUDGET)]
    assert all(not state.subtasks[s].attempts for s in (DRIVE, FW, CLOSING, INTEG))
    # A release of a held reader is no line the record owes while the restart is.
    held = next(e for e in events if isinstance(e, DispatchHeld) and e.subtask_id == DRIVE)
    release = DispatchReleased(
        seq=len(events),
        ts=events[-1].ts,
        run_id=held.run_id,
        gate_mode=held.gate_mode,
        subtask_id=DRIVE,
        producer=BUDGET,
        item_id=held.item_id,
        outcome="ended_unmerged",
    )
    with pytest.raises(CorruptEventLogError):
        replay([*events, release])
    line = _restart(run, _store(run))
    assert [(h.wait, h.subtask_id, h.on) for h in line.holds_closed] == [
        ("reader", DRIVE, BUDGET),
        ("reader", FW, BUDGET),
    ]
