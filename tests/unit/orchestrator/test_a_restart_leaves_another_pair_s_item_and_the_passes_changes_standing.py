"""A person's restart of one module leaves what the run holds of the others standing.

A restart puts new subtasks in the place of the module's own and of sizing's closing pass. An
open item about another pair of modules links the sessions merged when it was raised, the closing
pass's that was since replaced among them, so a decision on it is held to the same links and is
taken. And a value the replaced closing pass changed is still in the design: the module it reaches
is owed its follow-up whether or not the new closing pass writes the value again.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import test_a_choice_on_a_failed_contract_reopens_the_other_module as contract
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from loop_fakes import FakeDispatcher, FakeReviewer, Rig
from sign_off_rig import before_the_sign_off_rule  # noqa: F401 - the wait rig's runs are older
from test_a_failed_contract_is_ruled_by_clause_and_goes_to_a_person_as_one_item import lines
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import (
    BUDGET,
    DRIVE,
    FW,
    IFACE_BUDGET,
    IFACE_TILT,
    INTEG,
    entry,
    hooked,
    node,
    rig_for,
    side,
    start_with,
)
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import (
    CLOSING as SIZING_CLOSING,
)
from test_a_person_restarts_a_module_that_ended_without_a_merge import _restart, _store
from test_a_queue_decision_acts_at_a_boundary import _layer, decide
from test_a_reader_is_held_only_on_a_producer_that_is_with_a_person import HELD_FOR_GOOD
from test_a_reader_is_let_go_by_a_producer_that_waits_for_it import item_of
from test_a_restarted_designer_supersedes_the_passes_and_lets_its_builder_run import (
    Store,
    _resumed,
    _sizing_registered,  # noqa: F401 - the sizing role, registered for the run
)
from test_a_restarted_designer_supersedes_the_passes_and_lets_its_builder_run import (
    _restart as _restart_designer,
)
from wait_cycle_rig import CLOSING, CONTROL, ELECTRICAL, FIRMWARE, SIZING, first_run, resumed

from physgate.contracts.pairs import ContractPair
from physgate.orchestrator import loop as loop_module
from physgate.orchestrator import restart
from physgate.orchestrator.events import (
    ContractItemRaised,
    ContractTested,
    DecisionTaken,
    DiffChecked,
    Event,
    Incident,
    IntegrationGateRan,
    NoFollowUpOwed,
    SubtaskReopened,
    SubtaskRestarted,
    read_events,
)
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.protocols import Artefact, ReviewResult
from physgate.orchestrator.queue import QueueItem, read_queue
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.restart_rules import order_at

pytestmark = pytest.mark.usefixtures("before_the_budget_was_recorded")


def _events(rig: Rig) -> list[Event]:
    return read_events(rig.run_dir / "events.jsonl")


def _state(rig: Rig) -> RunState:
    return replay(_events(rig))


def _open(rig: Rig) -> list[QueueItem]:
    return list(read_queue(rig.run_dir).open_items())


def _an_open_contract_item_and_a_module_that_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Rig, QueueItem]:
    rig = contract.opened(
        tmp_path,
        monkeypatch,
        sizing=True,
        fw_volts=12,
        closing_volts=11,
        mended={},
        reviewer=FakeReviewer(verdicts=["pass", "pass", *["fail"] * 5]),
    )
    while theirs := [i for i in _open(rig) if i.subtask_id == FW]:
        decide(rig.run_dir, "reject", "not this way", item_id=theirs[0].item_id)
        contract.again(rig, monkeypatch)
    assert _state(rig).subtasks[FW].status == "rejected"
    (item,) = [i for i in _open(rig) if i.source == "contract"]
    return rig, item


@pytest.mark.parametrize("restarted", [False, True])
def test_a_choice_on_another_pair_s_item_is_taken_after_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, restarted: bool
) -> None:
    rig, item = _an_open_contract_item_and_a_module_that_ended(tmp_path, monkeypatch)
    if restarted:
        # The rig's specifications hold no listing lines; only the passes' text is stood in for.
        monkeypatch.setattr(restart, "respecified", lambda text, renamed: text)
        store = _store(rig)
        proposal = _restart(rig, store, subtask=FW).proposal
        _restart(rig, store, subtask=FW, dry_run=False, sha256=proposal.sha256)
    contract.choose(rig.run_dir, "producer", None, item.item_id)
    contract.again(rig, monkeypatch)
    events = _events(rig)
    assert [(e.cause, e.detail) for e in events if isinstance(e, Incident)] == []
    assert [e.effect for e in events if isinstance(e, DecisionTaken)][-1] == "reopen"


def test_an_item_whose_links_were_rewritten_still_halts_the_run_after_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, item = _an_open_contract_item_and_a_module_that_ended(tmp_path, monkeypatch)
    monkeypatch.setattr(restart, "respecified", lambda text, renamed: text)
    store = _store(rig)
    proposal = _restart(rig, store, subtask=FW).proposal
    _restart(rig, store, subtask=FW, dry_run=False, sha256=proposal.sha256)
    loop = rig.open()
    tested = loop.state.contract_items[item.item_id]
    built = loop._contract_item_for(tested, item.item_id, ts=item.ts)
    assert built == item
    fewer = item.model_copy(update={"trajectories": item.trajectories[:-1]})
    assert not loop._contract_item_holds(fewer)
    loop.close()


@dataclass
class _FailingReviewer(FakeReviewer):
    """Fails every attempt of the subtasks it names, and passes every other."""

    failing: set[str] = field(default_factory=set)

    def review(self, artefact: Artefact) -> ReviewResult:
        verdict = "fail" if artefact.subtask_id in self.failing else "pass"
        self.verdicts = [verdict] * (len(self.seen) + 1)
        return super().review(artefact)


def _an_item_raised_after_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Rig, QueueItem]:
    """A contract that failed at the closing pass's merge, its item raised after a restart.

    Firmware breaks both its contracts with sizing, and drive ends rejected. The choice on one
    item reopens firmware and sets the other aside; drive is restarted while firmware waits on a
    person; and firmware's end raises the other contract's item again, for the same result.
    """
    reviewer = _FailingReviewer(failing={DRIVE})
    rig = rig_for(
        tmp_path,
        interfaces=(IFACE_TILT, IFACE_BUDGET),
        reviewer=reviewer,
        dispatcher=FakeDispatcher(trajectories=tmp_path / "run" / "sessions"),
    )
    rig.config_overrides.update(contract.ACTS)
    both = ("iface.tilt", "iface.budget")
    supply = node("budget.supply", "sizing", *both, v=12, period=10)
    rig.diff.writes.update(  # type: ignore[attr-defined]
        {
            BUDGET: [supply],
            DRIVE: [node("drive.motor", "control")],
            FW: [node("fw.main", "firmware", *both, v=11, period=11)],
            SIZING_CLOSING: [supply],
        }
    )
    sized, coded = side(BUDGET, "sizing"), side(FW, "firmware")
    pairs = (
        ContractPair(producer=sized, consumer=coded, interfaces=("iface.budget",)),
        ContractPair(producer=coded, consumer=sized, interfaces=("iface.tilt",)),
    )
    loop = rig.open()
    hooked(monkeypatch, loop)
    order = [
        entry(BUDGET, "sizing", "budget"),
        entry(DRIVE, "control", "drive"),
        entry(FW, "firmware", "fw"),
        entry(SIZING_CLOSING, "sizing", "budget"),
        entry(INTEG, "integration", "integration"),
    ]
    start_with(loop, order, {"iface.budget": ("fw",), "iface.tilt": ("budget",)}, pairs)
    _layer(loop)
    loop.run()
    loop.close()
    while _state(rig).subtasks[SIZING_CLOSING].status != "done":
        waiting = _open(rig)
        assert waiting
        for one in waiting:
            decide(
                rig.run_dir,
                "reject" if one.subtask_id == DRIVE else "approve",
                "no design" if one.subtask_id == DRIVE else None,
                item_id=one.item_id,
            )
        contract.again(rig, monkeypatch)
    reviewer.failing.add(FW)
    chosen = next(i for i in _open(rig) if i.source == "contract")
    contract.choose(rig.run_dir, "producer", None, chosen.item_id)
    contract.again(rig, monkeypatch)
    assert _state(rig).subtasks[FW].status == "escalated"
    monkeypatch.setattr(restart, "respecified", lambda text, renamed: text)
    store = _store(rig)
    proposal = _restart(rig, store, subtask=DRIVE).proposal
    _restart(rig, store, subtask=DRIVE, dry_run=False, sha256=proposal.sha256)
    while theirs := [i for i in _open(rig) if i.subtask_id == FW]:
        decide(rig.run_dir, "reject", "no design", item_id=theirs[0].item_id)
        contract.again(rig, monkeypatch)
    events = _events(rig)
    (line,) = [e for e in events if isinstance(e, SubtaskRestarted)]
    raised = [e for e in events if isinstance(e, ContractItemRaised)][-1]
    tested = [e for e in events if isinstance(e, ContractTested)][-1]
    assert tested.seq < line.seq < raised.seq
    (item,) = [i for i in _open(rig) if i.item_id == raised.item_id]
    return rig, item


def test_an_item_raised_after_a_restart_is_built_from_the_plan_as_it_stood_then(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, item = _an_item_raised_after_a_restart(tmp_path, monkeypatch)
    # Every version before built an item from the plan as it stood when it was raised, so an
    # item that is open now links no session of the closing pass that was replaced by then.
    state = _state(rig)
    replaced = [a.session for a in state.subtasks[SIZING_CLOSING].attempts if a.merged is not None]
    (session,) = [s for s in replaced if s is not None]
    assert item.trajectories and session.trajectory not in item.trajectories
    decide(rig.run_dir, "approve", item_id=item.item_id)
    contract.again(rig, monkeypatch)
    events = _events(rig)
    assert [(e.cause, e.detail) for e in events if isinstance(e, Incident)] == []
    assert [e.item_id for e in events if isinstance(e, DecisionTaken)][-1] == item.item_id


def _plant(volts: int) -> dict[str, Any]:
    """Sizing's own node, whose value constrains electrical's."""
    return node("sz.plant", "sizing", "el.main", v=volts)


def _restarted_after_a_closing_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: int, second: int | None
) -> tuple[Rig, str, str, str]:
    """Control ended rejected, sizing's closing pass merged ``first``, and control restarted.

    The opening pass wrote 12, and the new closing pass writes ``second``, or nothing at all for
    ``None``. Gives the rig and the new control, closing and integration subtasks, not yet run.
    """
    shape = HELD_FOR_GOOD
    rig = shape.rig(tmp_path, verdicts=("fail",) * 6)
    writes: dict[str, Sequence[dict[str, Any]]] = rig.diff.writes  # type: ignore[attr-defined]
    writes[SIZING] = [*writes[SIZING], _plant(12)]
    own = list(writes[CLOSING])
    writes[CLOSING] = [*own, _plant(first)]
    first_run(rig, monkeypatch, shape)
    rows = lines(rig)
    decide(rig.run_dir, "reject", "no design", item_id=item_of(rows, CONTROL))
    decide(rig.run_dir, "approve", item_id=item_of(rows, SIZING))
    resumed(rig, monkeypatch, shape)
    state = _state(rig)
    assert state.subtasks[CLOSING].status == "done"
    assert not isinstance(state.integration, IntegrationGateRan)
    store = Store(state, state.run_head or "")
    proposal = _restart_designer(rig, store).proposal
    line = _restart_designer(rig, store, dry_run=False, sha256=proposal.sha256).line
    closing, integration = (one.successor for one in line.superseded)
    writes[line.successor] = writes[CONTROL]
    writes[closing] = [*own, _plant(second)] if second is not None else []
    return rig, line.successor, closing, integration


def test_the_plan_is_given_as_it_stood_at_a_line_before_and_after_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, successor, closing, _integration = _restarted_after_a_closing_pass(
        tmp_path, monkeypatch, 13, 13
    )
    state = _state(rig)
    (line,) = [e for e in _events(rig) if isinstance(e, SubtaskRestarted)]
    before = order_at(state, line.seq - 1)
    assert CONTROL in before and CLOSING in before
    assert successor not in before and closing not in before
    assert order_at(state, line.seq) == order_at(state, line.seq + 1) == state.order
    # A sizing sign-off raised before the restart links the replaced pass's session still.
    loop = rig.open()
    sessions = [a.session for a in state.subtasks[CLOSING].attempts if a.merged is not None]
    earlier = loop._module_sessions(SIZING, line.seq - 1)
    later = loop._module_sessions(SIZING, line.seq + 1)
    now = loop._module_sessions(SIZING)
    loop.close()
    assert sessions and all(one in earlier for one in sessions)
    assert now == later and not any(one in now for one in sessions)


def _to_the_end(rig: Rig, successor: str, integration: str) -> None:
    for _ in range(4):
        end = _resumed(rig, integration, (SIZING, successor, FIRMWARE, ELECTRICAL))
        waiting = _open(rig)
        if end != "wait" or not waiting:
            return
        for one in waiting:
            decide(rig.run_dir, "approve", item_id=one.item_id)


def _follow_ups(rig: Rig) -> list[tuple[str, list[tuple[str, str]]]]:
    return [
        (e.subtask_id, [(edge.source, edge.target) for edge in e.owed or ()])
        for e in _events(rig)
        if isinstance(e, SubtaskReopened) and e.cause == "follow_up"
    ]


@pytest.mark.parametrize(
    ("first", "second", "owed"),
    [
        (13, 13, True),  # the replaced pass changed it, the new one kept it
        (13, None, True),  # the replaced pass changed it, the new one wrote nothing
        (13, 14, True),  # each changed it
        (12, 13, True),  # the new one alone changed it
        (12, 12, False),  # none did
    ],
)
def test_a_value_any_closing_pass_of_the_run_changed_is_owed_its_follow_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: int, second: int | None, owed: bool
) -> None:
    rig, successor, _closing, integration = _restarted_after_a_closing_pass(
        tmp_path, monkeypatch, first, second
    )
    _to_the_end(rig, successor, integration)
    wanted = [(ELECTRICAL, [("sz.plant", "el.main")])] if owed else []
    assert _follow_ups(rig) == wanted
    assert [e for e in _events(rig) if isinstance(e, Incident)] == []
    state = _state(rig)
    assert isinstance(state.integration, IntegrationGateRan)
    if owed:
        # The module is told the value as the design holds it now.
        told = next(
            r for r in rig.dispatcher.requests if r.subtask_id == ELECTRICAL and r.attempt == 2
        )
        assert re.search(rf"quantity \S+ = {second or first}(\.0)? ", told.repair_instruction or "")


@pytest.mark.parametrize("last_fits", [True, False])
def test_a_module_whose_whole_order_fits_no_read_is_owed_the_last_pass_s_part_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, last_fits: bool
) -> None:
    rig, successor, closing, integration = _restarted_after_a_closing_pass(
        tmp_path, monkeypatch, 13, None
    )
    # The replaced pass changed one value that reaches the module, and the new one another.
    writes: dict[str, Sequence[dict[str, Any]]] = rig.diff.writes  # type: ignore[attr-defined]
    writes[closing] = [node("sz.rail", "sizing", "el.main", v=6)]
    read: list[bytes] = []

    def fits(text: bytes) -> bool:
        read.append(text)
        return last_fits and b"sz.plant" not in text

    monkeypatch.setattr(loop_module, "fits_one_read", fits)
    _to_the_end(rig, successor, integration)
    assert any(b"sz.plant" in text and b"sz.rail" in text for text in read)
    wanted = [(ELECTRICAL, [("sz.rail", "el.main")])] if last_fits else []
    assert _follow_ups(rig) == wanted
    assert [e for e in _events(rig) if isinstance(e, Incident)] == []
    # Read by another process, the record still holds.
    loop = rig.open()
    assert loop._follow_ups(write=False)
    loop.close()


def _as_the_version_before(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loop reading the last closing pass alone, as it did when older runs were recorded."""
    now = Loop._owed

    def before(
        self: Loop,
        events: Sequence[Event],
        *,
        every: bool = False,
        last_only: bool = False,
        dropped_before: bool = True,
    ) -> Any:  # noqa: ANN401 - what the loop's own reading gives
        return now(self, events, every=every, last_only=True, dropped_before=dropped_before)

    monkeypatch.setattr(Loop, "_owed", before)


def test_a_record_the_version_before_wrote_after_a_restart_is_carried_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, successor, closing, integration = _restarted_after_a_closing_pass(
        tmp_path, monkeypatch, 13, 13
    )
    with monkeypatch.context() as older:
        _as_the_version_before(older)
        _to_the_end(rig, successor, integration)
    assert _follow_ups(rig) == []  # the reading that lost it
    events = _events(rig)
    (merged,) = [e for e in events if isinstance(e, DiffChecked) and e.subtask_id == closing]
    loop = rig.open()
    try:
        # Such a record may also hold the line that none is owed: it stands, and nothing halts.
        loop.state.no_follow_up = NoFollowUpOwed(
            seq=merged.seq + 1, ts=merged.ts, run_id=merged.run_id, gate_mode=merged.gate_mode
        )
        assert loop._owed(events[: merged.seq + 1]) and loop._follow_ups(write=False)
        assert loop.state.halted is None
        # Where the last pass itself owed one, the same line is refused as before.
        monkeypatch.setattr(loop, "_owed", lambda *a, **kw: {ELECTRICAL: ()})
        assert not loop._follow_ups(write=False)
        assert loop.state.halted is not None
    finally:
        loop.close()


#: A reading: whether the last pass counts alone, and whether an edge dropped earlier is owed.
WRITTEN_BY = {
    "today": (False, True),
    "the last pass alone": (True, True),
    "the last pass alone, its edges as they stood": (True, False),
}


@pytest.mark.parametrize("recorded", [*WRITTEN_BY, "a reading no version had", "none"])
def test_the_follow_ups_on_a_record_are_held_to_each_version_s_reading_and_to_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: str
) -> None:
    rig, successor, _closing, integration = _restarted_after_a_closing_pass(
        tmp_path, monkeypatch, 13, 14
    )
    _to_the_end(rig, successor, integration)
    assert len(_follow_ups(rig)) == 1
    loop = rig.open()
    now = Loop._owed
    gives = {**WRITTEN_BY, "a reading no version had": (False, False)}.get(recorded)
    try:

        def reads(
            events: Sequence[Event],
            *,
            every: bool = False,
            last_only: bool = False,
            dropped_before: bool = True,
        ) -> Any:  # noqa: ANN401
            found = now(loop, events, every=every)
            if (last_only, dropped_before) == gives:
                return found
            return {**found, FIRMWARE: found[ELECTRICAL]}

        monkeypatch.setattr(loop, "_owed", reads)
        assert loop._follow_ups(write=False) is (recorded in WRITTEN_BY)
    finally:
        loop.close()


@pytest.mark.parametrize("owes_none", [*WRITTEN_BY, "no reading"])
def test_a_line_that_none_is_owed_stands_where_one_version_s_reading_owes_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owes_none: str
) -> None:
    rig, _successor, _closing, _integration = _restarted_after_a_closing_pass(
        tmp_path, monkeypatch, 13, 13
    )
    last = _events(rig)[-1]
    loop = rig.open()
    try:
        loop.state.no_follow_up = NoFollowUpOwed(
            seq=last.seq + 1, ts=last.ts, run_id=last.run_id, gate_mode=last.gate_mode
        )

        def reads(
            events: Sequence[Event], *, last_only: bool = False, dropped_before: bool = True
        ) -> Any:  # noqa: ANN401
            none = WRITTEN_BY.get(owes_none) == (last_only, dropped_before)
            return {} if none else {ELECTRICAL: ()}

        monkeypatch.setattr(loop, "_owed", reads)
        assert loop._follow_ups(write=False) is (owes_none in WRITTEN_BY)
    finally:
        loop.close()
