"""At level 5 a rule's line on an item of the whole run is written, and the run replays.

The queue lists some items under a name that is no subtask of the plan: the plan's review
(``plan``), a failed contract (``contract``), the integration call's failure (``integration``)
and a part (``parts``). The run's log refuses a line naming a subtask it never planned, so the
rule's line on such an item names none, as the loop's own decision line does; a line on a
module's item (an arbitration, a sign-off) names the module. Each line the rule engine writes
reads back through replay. Only the two sources a command lists after a run's end are decided by
no rule.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import plan_hold_rig
import pytest
from loop_fakes import Rig, plan
from plan_hold_rig import again, layer

from physgate.orchestrator import autonomy
from physgate.orchestrator.autonomy import decide_open_items, rule_counts, rule_for
from physgate.orchestrator.events import RuleApplied, read_events
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.queue import CONTRACT, INTEGRATION, PARTS, PLAN, read_queue
from physgate.orchestrator.replay import RunState, replay

#: Each kind the rule table decides on an item of the whole run, or of a module: its source, the
#: subtask the queue lists it under, the rule, and the subtask the rule's line names.
KINDS = [
    ("plan_review", PLAN, "plan_released", None),
    ("contract", CONTRACT, "contract_producer", None),
    ("gate_escalation", INTEGRATION, "integration_recorded", None),
    ("parts", PARTS, "part_make_and_find", None),
    ("arbitration", "s1", "arbitration_sizing", "s1"),
    ("sign_off", "s1", "sign_off_auto", "s1"),
]


def _emitter(loop: Loop) -> Any:  # noqa: ANN401 - the rule line's writer
    def emit(fields: dict[str, object]) -> RuleApplied:
        line = RuleApplied.model_validate({**loop.record.envelope(), **fields})
        loop.record.emit(line)
        return line

    return emit


def _level5(run_dir: Path) -> Rig:
    run_dir.mkdir(parents=True, exist_ok=True)
    overrides = {"autonomy": "level5", "queue_decisions": "act", "os_layer": plan_hold_rig.PRESENT}
    the_rig = Rig(run_dir, config_overrides=overrides)
    loop = the_rig.open()
    loop.start(plan("s1"))
    layer(loop)
    loop.close()
    return the_rig


@pytest.mark.parametrize(("source", "listed", "rule", "names"), KINDS)
def test_the_rule_s_line_is_written_and_replayed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    listed: str,
    rule: str,
    names: str | None,
) -> None:
    item = SimpleNamespace(
        source=source, subtask_id=listed, item_id=f"run-1-{source}", consequence=None
    )
    view = SimpleNamespace(open_items=lambda: [item], digests={item.item_id: "0" * 64})
    # The queue's own write is another test's: here, only the rule's line on the run's log.
    monkeypatch.setattr(autonomy, "read_queue", lambda _run_dir: view)
    monkeypatch.setattr(autonomy, "statuses_now", lambda _run_dir, _item: ())
    monkeypatch.setattr(autonomy, "record_decision", lambda *_a, **_k: None)
    the_rig = _level5(tmp_path / "run")
    loop = the_rig.open()
    try:
        (line,) = decide_open_items(the_rig.run_dir, loop.state, _emitter(loop))
    finally:
        loop.close()
    assert (line.rule, line.item_id, line.subtask_id) == (rule, item.item_id, names)
    state = replay(read_events(the_rig.run_dir / "events.jsonl"))
    assert [(e.rule, e.subtask_id) for e in state.rules_applied] == [(rule, names)]


def test_only_a_source_listed_after_a_run_s_end_is_decided_by_no_rule() -> None:
    from typing import get_args

    from physgate.orchestrator.queue import AFTER_RUN_SOURCES, QueueSource

    undecided = set()
    for source in get_args(QueueSource):
        item: Any = SimpleNamespace(
            source=source, subtask_id="s1", item_id=f"run-1-{source}", consequence=None
        )
        if rule_for(item, RunState()) is None:
            undecided.add(source)
    assert undecided == set(AFTER_RUN_SOURCES)


def test_a_plan_its_review_did_not_pass_is_released_by_the_rule_and_the_run_replays(
    tmp_path: Path,
) -> None:
    the_rig = plan_hold_rig.rig(tmp_path / "run")
    the_rig.config_overrides["autonomy"] = "level5"
    plan_hold_rig.opened(the_rig).close()
    assert again(the_rig) == "wait"
    (listed,) = read_queue(the_rig.run_dir).open_items()
    assert (listed.source, listed.subtask_id) == ("plan_review", PLAN)
    loop = the_rig.open()
    try:
        (line,) = decide_open_items(the_rig.run_dir, loop.state, _emitter(loop))
    finally:
        loop.close()
    assert (line.rule, line.subtask_id) == ("plan_released", None)
    again(the_rig)
    events = read_events(the_rig.run_dir / "events.jsonl")
    state = replay(events)
    assert state.taken[listed.item_id].resolved_by == autonomy.LEVEL5_BY
    assert "stage_entered" in plan_hold_rig.kinds(the_rig.run_dir)
    assert rule_counts(events) == {"plan_released": 1}
