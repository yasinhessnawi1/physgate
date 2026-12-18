"""A run whose plan opens with sizing, for the rows on a rejected first sizing pass.

The plan is the harness's order: sizing's first pass, control's drive, firmware, sizing's closing
pass over the first pass's module and directory, and integration. The run acts on decisions over
the loop's stand-in ports. Sizing's first pass fails every attempt of its repair budget and goes to
a person; the process is stopped before anything of drive is written, as a person who reads the
item before the next module starts would find it, and the person rejects the item. That is the
order a real run recorded: the first pass rejected before the next module's first attempt began.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import pytest
from loop_fakes import FakeDispatcher, FakeReviewer, KilledError, Rig

from physgate import roles
from physgate.orchestrator.events import Event, OsLayerChecked
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.queue import (
    PersonDecision,
    ShownItem,
    read_queue,
    record_decision,
    statuses_now,
)
from physgate.orchestrator.record import DecompositionSummary, PlanEntry
from physgate.orchestrator.replay import Step
from physgate.orchestrator.run_config import ModelStrings
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")
BUDGET, DRIVE, FW, CLOSING, INTEG = (
    "budget-6a7b8c",
    "drive-0a1b2c",
    "fw-3d4e5f",
    "budget-c-9d0e1f",
    "integ",
)
ROLES = ("control", "firmware", "integration", "sizing")
#: The attempts a module is given before it goes to a person: the budget a run records today.
ATTEMPTS = 5


def entry(subtask_id: str, role: str, module: str) -> PlanEntry:
    return PlanEntry(
        subtask_id=subtask_id,
        spec_path=f"specs/{subtask_id}.md",
        assigned_role=role,
        module_dir=f"modules/{module}",
    )


#: Sizing's first pass, drive, firmware, sizing's closing pass in the first pass's directory,
#: and integration.
PLAN = [
    entry(BUDGET, "sizing", "budget"),
    entry(DRIVE, "control", "drive"),
    entry(FW, "firmware", "fw"),
    entry(CLOSING, "sizing", "budget"),
    entry(INTEG, "integration", "integration"),
]


@pytest.fixture
def sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sizing is a role of the register for the row, as a run that plans it needs."""
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def rig(run_dir: Path, *, hold: bool, reviewer: FakeReviewer, **fields: Any) -> Rig:  # noqa: ANN401
    """A rig over the plan's roles in a run that acts; under ``hold`` the run names the hold."""
    run_dir.mkdir(parents=True, exist_ok=True)
    models = ModelStrings(
        decomposition="claude-sonnet-5",
        roles=dict.fromkeys(ROLES, "claude-sonnet-5"),
        reviewers=dict.fromkeys(ROLES, "claude-opus-5-5"),
    )
    overrides: dict[str, Any] = {"queue_decisions": "act", "os_layer": PRESENT, "models": models}
    if hold:
        overrides["sizing_restart"] = "hold"
    fields.setdefault("dispatcher", FakeDispatcher(trajectories=run_dir / "sessions"))
    return Rig(run_dir, reviewer=reviewer, config_overrides=overrides, **fields)


def layer(loop: Loop) -> None:
    """The OS layer's line a process of a run that acts writes before it drives."""
    loop.record.emit(
        OsLayerChecked.model_validate(
            {**loop.record.envelope(), "state": PRESENT, "as_recorded": None}
        )
    )


def stopped_before(loop: Loop, subtask_id: str) -> None:
    """Stop the process before it writes the first line that names ``subtask_id``."""
    emit: Callable[[Event], None] = loop._emit  # noqa: SLF001 - the loop's own writer

    def emitting(event: Event) -> None:
        if getattr(event, "subtask_id", None) == subtask_id:
            raise KilledError
        emit(event)

    loop._emit = emitting  # type: ignore[method-assign] # noqa: SLF001 - the stop


def decide(run_dir: Path, item_id: str, verb: Literal["approve", "reject"]) -> None:
    """A person's decision on ``item_id``, bound to the line the listing gives."""
    view = read_queue(run_dir)
    shown = ShownItem(
        item_sha256=view.digests[item_id], trajectories=statuses_now(run_dir, item_id)
    )
    note = "not this way" if verb == "reject" else None
    record_decision(
        run_dir,
        item_id,
        person=PersonDecision(verb=verb, note=note),
        resolved_by="person",
        shown=shown,
    )


def reject_open_item(run_dir: Path) -> None:
    """A person rejects the one open item that is no sign-off: the first pass's, at its last."""
    (item,) = [i for i in read_queue(run_dir).open_items() if i.source != "sign_off"]
    decide(run_dir, item.item_id, "reject")


def sign_open_items(run_dir: Path) -> list[str]:
    """A person approves every open sign-off item; their ids, in order."""
    signed = [i.item_id for i in read_queue(run_dir).open_items() if i.source == "sign_off"]
    for item_id in signed:
        decide(run_dir, item_id, "approve")
    return signed


def first_pass_rejected(
    run: Rig,
    *,
    before: str = DRIVE,
    start: bool = True,
    decomposed: DecompositionSummary | None = None,
) -> Step:
    """Run until the first pass waits on a person, reject it, and resume: the step it ends on.

    With ``start`` the plan is started first, with ``decomposed`` as the decomposition's record
    where one is given; otherwise the run is resumed. The process is stopped before ``before``
    writes a line; a person rejects the item; the run is resumed and driven to where it stops.
    """
    loop = run.open()
    if start:
        loop.record.start(PLAN, decomposed=decomposed)
    layer(loop)
    stopped_before(loop, before)
    with pytest.raises(KilledError):
        loop.resume() if not start else loop.run()
    loop.close()
    reject_open_item(run.run_dir)
    loop = run.open()
    layer(loop)
    step = loop.resume()
    loop.close()
    return step
