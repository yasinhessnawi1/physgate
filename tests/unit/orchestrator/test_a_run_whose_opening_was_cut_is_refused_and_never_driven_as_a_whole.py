"""A run whose opening was cut between two of its lines is refused, never driven as a whole run.

``decompose`` writes the opening one line at a time. A process that ended between two lines left
a part of the plan, and in a run that does not review its plan nothing told it from a whole one:
the part ran, the integration call judged half a design, and the run ended ``done``. A run given
its plan directly, one with a subtask taken out, and a decomposition that failed open as before.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import pytest
from loop_fakes import KilledError, Rig, plan, usage

from physgate.contracts.pairs import ContractPair, Side
from physgate.orchestrator.events import Event, Halted, Incident, read_events
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.plan import Contribution, InterfaceConsumers, SystemRequirement
from physgate.orchestrator.protocols import MessageUsage
from physgate.orchestrator.record import (
    DecompositionCall,
    DecompositionSummary,
    PlanEntry,
    RunRecord,
)
from physgate.orchestrator.run_config import ModelStrings

CALL = DecompositionCall(session_id="d1", usage=(MessageUsage(message_id="d1-m1", usage=usage(3)),))

MODELS = ModelStrings(
    decomposition="claude-sonnet-5",
    roles={"electrical": "claude-sonnet-5", "control": "claude-sonnet-5"},
    reviewers={"electrical": "claude-opus-5-5", "control": "claude-opus-5-5"},
)


def summary(**more: object) -> DecompositionSummary:
    return DecompositionSummary.model_validate(
        {
            "session_id": "d1",
            "model": "claude-sonnet-5",
            "num_turns": 1,
            "subtasks": 4,
            "interface_nodes": ("iface.bus",),
            "spec_commit": "a" * 40,
            "head_revision": 1,
            **more,
        }
    )


def entries() -> list[PlanEntry]:
    """Four subtasks, the first two named as the harness names a module's subtask."""
    first, second, *rest = plan("one-0000a1", "two-0000a2", "s3", "s4")
    return [first, second.model_copy(update={"assigned_role": "control"}), *rest]


def kinds(run_dir: Path) -> list[str]:
    return [e.kind for e in read_events(run_dir / "events.jsonl")]


def cut_after(
    tmp_path: Path,
    lines: int,
    monkeypatch: pytest.MonkeyPatch,
    *,
    halted: bool = False,
    **more: object,
) -> tuple[Rig, list[str]]:
    """A run whose decomposition was killed once ``lines`` lines of its opening were written."""
    rig = Rig(tmp_path, config_overrides={"models": MODELS})
    loop = rig.open()
    written = RunRecord.emit
    left = [lines]

    def emit(self: RunRecord, event: Event) -> None:
        if left[0] == 0:
            raise KilledError
        left[0] -= 1
        written(self, event)

    with monkeypatch.context() as patched:
        patched.setattr(RunRecord, "emit", emit)
        with pytest.raises(KilledError):
            loop.record.start(entries(), call=CALL, decomposed=summary(**more))
    if halted:
        cause: Literal["run_records_changed"] = "run_records_changed"
        loop.record.emit(
            Incident(**loop.record.envelope(), subtask_id=None, cause=cause, detail="changed")
        )
        loop.record.emit(Halted(**loop.record.envelope(), reason="incident", detail=cause))
    loop.close()
    return rig, kinds(tmp_path)


def refused(rig: Rig, before: list[str]) -> str:
    """The refusal a cut run is opened with, or why there was none; nothing is written by it."""
    try:
        loop = rig.open()
    except RunStateError as exc:
        assert kinds(rig.run_dir) == before
        return str(exc)
    try:
        came = str(loop.run().kind)
    except ValueError as exc:
        came = f"in an error ({exc})"
    finally:
        loop.close()
    return f"not refused: ended {came} after {kinds(rig.run_dir)[len(before) :]}"


def ended(rig: Rig) -> str:
    """What a run ends in when it is opened again and driven, or the refusal it is opened with."""
    try:
        loop = rig.open()
    except RunStateError as exc:
        return str(exc)
    try:
        return str(loop.run().kind)
    finally:
        loop.close()


@pytest.mark.parametrize(("lines", "holds"), [(3, 0), (4, 1), (5, 2), (6, 3)])
def test_a_plan_cut_between_its_lines_is_refused(
    tmp_path: Path, lines: int, holds: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, before = cut_after(tmp_path, lines, monkeypatch)
    assert before.count("subtask_planned") == holds and "decomposed" in before
    assert refused(rig, before) == (
        f"the run's opening was cut in its plan: it holds {holds} of 4 planned subtasks; "
        "decompose it again into a fresh run directory"
    )


def test_a_call_that_spent_with_no_plan_after_it_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, before = cut_after(tmp_path, 2, monkeypatch)
    assert before == ["run_started", "tokens_used"]
    assert "cut before its decomposition's line; decompose it again" in refused(rig, before)


def test_a_plan_cut_before_the_contract_pairs_it_owes_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    consumers = (InterfaceConsumers(interface="iface.bus", consumers=("two",)),)
    needs = SystemRequirement(
        requirement="1", contributing=(Contribution(module="electrical", criterion="1"),)
    )
    pair = ContractPair(
        producer=Side(subtask_id="one-0000a1", module="one", role="electrical"),
        consumer=Side(subtask_id="two-0000a2", module="two", role="control"),
        interfaces=("iface.bus",),
    )
    lists: dict[str, Any] = {"interface_consumers": consumers, "system_requirements": (needs,)}
    rig, before = cut_after(tmp_path, 7, monkeypatch, contract_pairs=(pair,), **lists)
    assert before.count("subtask_planned") == 4 and "contract_pairs_planned" not in before
    assert "cut before its contract pairs; decompose it again" in refused(rig, before)


def test_a_whole_opening_is_opened_and_driven_to_its_end(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    loop = rig.open()
    loop.record.start(plan("s1", "s2", "s3", "s4"), call=CALL, decomposed=summary())
    loop.close()
    assert ended(rig) == "done"


def test_a_subtask_taken_out_of_the_plan_is_no_cut(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    loop = rig.open()
    loop.record.start(plan("s1", "s2", "s3", "s4"), call=CALL, decomposed=summary())
    loop.record.remove("s4", "not needed")
    loop.close()
    assert ended(rig) == "done"


def test_a_run_given_its_plan_directly_opens_as_before(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    loop = rig.open()
    loop.start(plan("s1"))
    loop.close()
    assert ended(rig) == "done"


def test_a_call_that_plans_a_module_again_makes_no_directly_planned_run_a_cut_one(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    loop = rig.open()
    loop.start(plan("s1"))
    for line in RunRecord._spent(CALL, loop.record.envelope, ()):
        loop.record.emit(line)
    loop.close()
    assert "decomposed" not in kinds(tmp_path) and ended(rig) == "done"


def test_a_decomposition_that_failed_opens_as_the_halt_it_ended_in(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    loop = rig.open()
    loop.record.fail_decomposition(CALL, "no plan")
    loop.close()
    assert ended(rig) == "halted"


def test_a_cut_run_that_halted_can_still_be_opened_and_drives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, before = cut_after(tmp_path, 5, monkeypatch, halted=True)
    assert before[-2:] == ["incident", "halted"]
    assert ended(rig) == "halted" and "stage_entered" not in kinds(tmp_path)
