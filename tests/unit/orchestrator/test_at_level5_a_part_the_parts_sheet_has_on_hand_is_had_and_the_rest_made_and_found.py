"""At level 5 a part the run's parts sheet lists as on hand is had; every other is made and found.

The parts sheet is the owner's list of the parts they already have: an entry that answers the
plan's node (or states the plan's part number) and carries ``on_hand`` with the part's values.
At level 5 such a part is decided by rule as a person choosing have decides it, through the same
decision path, signed by no person, its ``rule_applied`` line naming the sheet and the entry; it
then needs no find record. Every other part is made and found with its find record, as before. A
run with no sheet, and a run at level 4, are as they were. Replay takes the rule's have, at level
5 only, and the run's state is the one replay rebuilds. Where the release raises a had part again
(its gate, or an interface, refused the sheet's values), nothing waits for a person: the part is
made and found after all, its declared values taken off its nodes by the store's one withdrawal,
under a rule line naming why; a run at level 4 may not find such a part.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import plan_hold_rig
import pytest
from loop_fakes import FakeDispatcher, Rig
from parts_rig import COMPONENTS, IMU, MODELS, MOTOR, opened, parts_items
from plan_hold_rig import again

from physgate.build.bom.sheet import sheet_of
from physgate.orchestrator.autonomy import (
    LEVEL5_BY,
    PartsSheet,
    decide_open_items,
    read_parts_sheet,
    rule_counts,
)
from physgate.orchestrator.change_sets import stated_by, stated_writes
from physgate.orchestrator.events import DecisionTaken, RuleApplied, read_events
from physgate.orchestrator.exceptions import CorruptEventLogError, OrchestratorError
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.queue import parts_sha256, read_queue
from physgate.orchestrator.replay import replay

READ = {"kind": "read", "where": "the owner's shelf list", "read_on": "2026-12-18"}


def _entry(answers: list[str], on_hand: dict[str, Any] | None = None) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "answers": answers,
        "description": "a part on the owner's list",
        "maker": {"value": "an example maker", "source": {"kind": "example"}},
        "maker_part_number": None,
        "facts": {},
    }
    if on_hand is not None:
        entry["on_hand"] = on_hand
    return entry


def _sheet_bytes() -> bytes:
    """The motor on hand (two values the plan lists, one it does not); the IMU priced only."""
    owned = {
        "declared": {
            "mass": {"value": 0.1, "unit": "kg", "source": READ},
            "stall_current": {"value": 1.5, "unit": "A", "source": READ},
            "rated_voltage": {"value": 6, "unit": "V", "source": READ},
        }
    }
    sheet = {
        "header": {
            "kind": "example fixture",
            "statement": "the owner's parts, for a test",
            "written_for": "the parts rig's plan",
            "written_on": "2026-12-18",
        },
        "entries": [_entry([MOTOR.node], owned), _entry([IMU.node])],
    }
    return json.dumps(sheet).encode()


def _sheet(tmp_path: Path) -> PartsSheet:
    path = tmp_path / "parts_sheet.json"
    path.write_bytes(_sheet_bytes())
    return read_parts_sheet(path)


def _rig(run_dir: Path, autonomy: str = "level5") -> Rig:
    run_dir.mkdir(parents=True, exist_ok=True)
    overrides: dict[str, Any] = {
        "design_review": "off",
        "models": MODELS,
        "queue_decisions": "act",
        "os_layer": plan_hold_rig.PRESENT,
        "parts_on_hand": "on",
        "review_compaction": "off",
        "assumptions": "off",
        "autonomy": autonomy,
    }
    return Rig(
        run_dir,
        config_overrides=overrides,
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
    )


def _emitter(loop: Loop) -> Any:  # noqa: ANN401 - the rule line's writer
    def emit(fields: dict[str, object]) -> RuleApplied:
        line = RuleApplied.model_validate({**loop.record.envelope(), **fields})
        loop.record.emit(line)
        return line

    return emit


def _waiting(run_dir: Path, autonomy: str = "level5") -> Rig:
    """A run that asks, its parts listed and none decided."""
    the_rig = _rig(run_dir, autonomy)
    loop = plan_hold_rig.outcome_of(lambda: opened(the_rig))
    assert isinstance(loop, Loop), loop
    loop.close()
    assert again(the_rig) == "wait"
    assert len(parts_items(run_dir)) == len(COMPONENTS)
    return the_rig


def _decided(tmp_path: Path, sheet: PartsSheet | None) -> tuple[Rig, list[RuleApplied]]:
    """Every part decided by its rule, and the run driven on past the release."""
    run_dir = tmp_path / "run"
    the_rig = _waiting(run_dir)
    loop = the_rig.open()
    applied = decide_open_items(run_dir, loop.state, _emitter(loop), sheet)
    loop.close()
    again(the_rig)
    return the_rig, applied


def _chosen(run_dir: Path) -> dict[str, str]:
    state = replay(read_events(run_dir / "events.jsonl"))
    released = state.parts_released
    assert released is not None, "the run was not released"
    return {part.node: part.choice for part in released.components}


def _found(the_rig: Rig) -> frozenset[str]:
    loop = the_rig.open()
    try:
        nodes = Loop._find_nodes(loop, "control")  # noqa: SLF001
    finally:
        loop.close()
    return nodes.get("find_nodes", frozenset())


def test_a_part_the_sheet_has_on_hand_is_had_and_the_rest_are_made_and_found(
    tmp_path: Path,
) -> None:
    sheet = _sheet(tmp_path)
    the_rig, applied = _decided(tmp_path, sheet)
    run_dir = the_rig.run_dir
    motor, imu, bracket = (one.node for one in COMPONENTS)
    by_rule = {line.item_id: line for line in applied}
    have = by_rule["run-1-parts-1"]
    assert (have.rule, have.verb, have.position) == ("part_have_from_sheet", "choose", "have")
    # The line names the sheet by its digest, and the entry by what it answers.
    assert sheet.sha256 in have.detail and f"the entry answering {motor}" in have.detail
    assert "mass = 0.1 kg" in have.detail and "stall_current = 1.5 A" in have.detail
    # Only what the plan lists for the part is declared: the sheet's rated voltage is not.
    assert "rated_voltage" not in have.detail
    assert [by_rule[f"run-1-parts-{n}"].rule for n in (2, 3)] == ["part_make_and_find"] * 2
    # The decision is the one a person choosing have writes, signed by no person.
    decisions = {said.item_id: said for _, said in read_queue(run_dir).decisions}
    owned = decisions["run-1-parts-1"]
    assert owned.resolved_by == LEVEL5_BY and owned.position == "have"
    assert owned.parts is not None
    assert {n: (v.value, v.unit) for n, v in owned.parts.declared.items()} == {
        "mass": (0.1, "kg"),
        "stall_current": (1.5, "A"),
    }
    assert _chosen(run_dir) == {motor: "have", imu: "find", bracket: "find"}
    # The had part needs no find record; every other part of the role is made and found.
    assert _found(the_rig) == frozenset({imu, bracket})
    events = read_events(run_dir / "events.jsonl")
    assert rule_counts(events) == {"part_have_from_sheet": 1, "part_make_and_find": 2}


def test_replay_of_the_run_takes_the_rule_s_have_and_rebuilds_its_state(tmp_path: Path) -> None:
    the_rig, _ = _decided(tmp_path, _sheet(tmp_path))
    events = read_events(the_rig.run_dir / "events.jsonl")
    state = replay(events)
    taken = {e.item_id: e for e in events if isinstance(e, DecisionTaken)}
    have = taken["run-1-parts-1"]
    decisions = {said.item_id: said for _, said in read_queue(the_rig.run_dir).decisions}
    owned = decisions["run-1-parts-1"].parts
    assert owned is not None
    assert (have.position, have.resolved_by) == ("have", LEVEL5_BY)
    assert have.parts_sha256 == parts_sha256(owned)
    assert state.taken["run-1-parts-1"] == have
    # Replay rebuilds the release from the lines: the motor had with the sheet's values, written
    # onto the graph as a person's have is, and the other two parts to be found.
    released = state.parts_released
    assert released is not None
    motor = released.components[0]
    assert (motor.node, motor.choice) == (MOTOR.node, "have")
    assert motor.parts is not None
    assert {n: (v.value, v.unit) for n, v in motor.parts.declared.items()} == {
        "mass": (0.1, "kg"),
        "stall_current": (1.5, "A"),
    }
    assert [(p.node, p.choice, p.parts) for p in released.components[1:]] == [
        (IMU.node, "find", None),
        (COMPONENTS[2].node, "find", None),
    ]
    assert (MOTOR.node, "mass") in state.declared_heads()
    assert [line.rule for line in state.rules_applied] == [
        "part_have_from_sheet",
        "part_make_and_find",
        "part_make_and_find",
    ]


def test_a_had_part_is_told_apart_from_those_a_session_finds() -> None:
    from physgate.orchestrator.find import FIND_INSTRUCTION

    # The session is told that a part the parts record says the person has gets no find record,
    # as the change check, which expects a record only of the parts not had, holds it.
    assert "the parts record says the person has" in FIND_INSTRUCTION
    assert "it gets no find record" in FIND_INSTRUCTION


SIZING_NODE = "sizing.control_motor_left"


def _blocked(tmp_path: Path) -> Rig:
    """A level 5 run whose release gate blocks the had motor once, its parts decided by rule."""
    from release_rig import failing

    sheet = _sheet(tmp_path)
    run_dir = tmp_path / "run"
    the_rig = _waiting(run_dir)
    assert the_rig.gate is not None
    the_rig.gate.release_results = [lambda mode: failing(mode, [("magnitude", MOTOR.node)])]
    for _ in range(2):
        loop = the_rig.open()
        decide_open_items(run_dir, loop.state, _emitter(loop), sheet)
        loop.close()
        again(the_rig)
    return the_rig


def test_a_had_part_the_release_blocks_is_made_and_found_its_values_taken_off(
    tmp_path: Path,
) -> None:
    the_rig = _blocked(tmp_path)
    run_dir = the_rig.run_dir
    events = read_events(run_dir / "events.jsonl")
    lines = [e for e in events if isinstance(e, RuleApplied)]
    blocked = lines[-1]
    assert (blocked.rule, blocked.item_id, blocked.position) == (
        "part_blocked_make_and_find",
        "run-1-parts-1-r2",
        "find",
    )
    # The line names the gate's reason.
    assert "the release raised it again" in blocked.detail
    assert f"efficiency 1.5 on {MOTOR.node}" in blocked.detail
    # The second round writes the motor's nodes again, its declared values taken off them.
    state = replay(events)
    released = state.parts_released
    assert released is not None, "the run was not released"
    assert {p.node: p.choice for p in released.components} == {
        one.node: "find" for one in COMPONENTS
    }
    assert state.declared_heads() == frozenset()
    assert state.parts_holder == {}
    written = [one for one in the_rig.diff.declared if one["id"] in (MOTOR.node, SIZING_NODE)]
    assert [(one["id"], bool(one["quantities"])) for one in written] == [
        (MOTOR.node, True),
        (SIZING_NODE, True),
        (MOTOR.node, False),
        (SIZING_NODE, False),
    ]
    # Every part of the role is now made and found, the motor with them.
    assert _found(the_rig) == frozenset(one.node for one in COMPONENTS)
    assert rule_counts(events) == {
        "part_have_from_sheet": 1,
        "part_make_and_find": 2,
        "part_blocked_make_and_find": 1,
    }


def test_the_values_a_rule_took_from_the_sheet_are_never_said_to_be_a_person_s(
    tmp_path: Path,
) -> None:
    the_rig = _blocked(tmp_path)
    events = read_events(the_rig.run_dir / "events.jsonl")
    stated = stated_writes(events)
    assert sorted(stated.values()) == sorted([MOTOR.node, SIZING_NODE])
    # The writes that took the values off again state nothing, so nobody is named for them.
    assert stated_by(events) == dict.fromkeys(stated, "rule")


def test_a_part_found_after_its_values_were_written_is_refused_at_level4(
    tmp_path: Path,
) -> None:
    from physgate.orchestrator.events import RunStarted

    events = list(read_events(_blocked(tmp_path).run_dir / "events.jsonl"))
    # The same lines, as a level 4 run would have them: no rule line, and no level on the start.
    kept = [e for e in events if not isinstance(e, RuleApplied)]
    renumbered = [
        e.model_copy(update={"seq": n} | ({"autonomy": None} if isinstance(e, RunStarted) else {}))
        for n, e in enumerate(kept)
    ]
    with pytest.raises(CorruptEventLogError) as refused:
        replay(renumbered)
    assert "found only at level 5" in refused.value.context["reason"]


def test_a_part_raised_again_at_level4_may_not_be_found(tmp_path: Path) -> None:
    from release_rig import failing

    from physgate.orchestrator.exceptions import QueueError
    from physgate.orchestrator.queue import (
        PartsBody,
        PersonDecision,
        ShownItem,
        record_decision,
        statuses_now,
    )

    the_rig = _waiting(tmp_path / "run", autonomy="level4")
    assert the_rig.gate is not None
    the_rig.gate.release_results = [lambda mode: failing(mode, [("magnitude", MOTOR.node)])]
    run_dir = the_rig.run_dir

    def choose(item_id: str, position: str, parts: PartsBody | None = None) -> object:
        view = read_queue(run_dir)
        return record_decision(
            run_dir,
            item_id,
            person=PersonDecision(verb="choose", note=None, position=position, parts=parts),  # type: ignore[arg-type]
            resolved_by="operator",
            shown=ShownItem(
                item_sha256=view.digests[item_id], trajectories=statuses_now(run_dir, item_id)
            ),
        )

    body = PartsBody.model_validate(
        {"declared": {"mass": {"value": 0.1, "unit": "kg"}}, "texts": ()}
    )
    choose("run-1-parts-1", "have", body)
    choose("run-1-parts-2", "find")
    choose("run-1-parts-3", "find")
    assert again(the_rig) == "wait"
    with pytest.raises(QueueError, match="choosing find is refused"):
        choose("run-1-parts-1-r2", "find")


def test_the_store_takes_off_only_declared_values_of_a_node_it_holds(tmp_path: Path) -> None:
    from physgate.state.store import Store

    declared = {
        "value": 0.1,
        "unit": "kg",
        "source": "declared by the person",
        "written_by": "control",
        "declared": {"item_id": "run-1-parts-1", "decision_sha256": "a" * 64, "operator": "x"},
    }
    own = {"value": 2.0, "unit": "A", "source": "datasheet", "written_by": "control"}
    node: dict[str, Any] = {
        "id": MOTOR.node,
        "kind": "component",
        "domain": "control",
        "owner_role": "control",
        "quantities": {"mass": declared},
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "sha256:" + "0" * 64,
        "updated": "2026-12-18T10:00:00.000000Z",
    }
    store = Store(tmp_path / "graph")
    try:
        assert not store.withdraw(node).accepted  # not held yet
        assert store.declare(node, ["run-1-parts-1"]).accepted
        assert store.write_node(
            {**node, "quantities": {"mass": declared, "stall_current": own}}, "control"
        ).accepted
        later = "2026-12-18T11:00:00.000000Z"
        # A role's own quantity is never taken, and nothing is added or changed.
        assert not store.withdraw({**node, "quantities": {}, "updated": later}).accepted
        changed = {**own, "value": 3.0}
        assert not store.withdraw(
            {**node, "quantities": {"stall_current": changed}, "updated": later}
        ).accepted
        assert not store.withdraw(
            {**node, "quantities": {"stall_current": own}, "owner_role": "x"}
        ).accepted
        taken = store.withdraw({**node, "quantities": {"stall_current": own}, "updated": later})
        assert taken.accepted
        assert store.read_node(MOTOR.node)["quantities"] == {"stall_current": own}
        # Nothing declared is left to take off.
        assert not store.withdraw(
            {**node, "quantities": {"stall_current": own}, "updated": later}
        ).accepted
    finally:
        store.close()


def test_without_a_sheet_every_part_is_made_and_found_as_before(tmp_path: Path) -> None:
    the_rig, applied = _decided(tmp_path, None)
    assert [(a.rule, a.position, a.detail) for a in applied] == [
        ("part_make_and_find", "find", "parts: choose find")
    ] * 3
    assert set(_chosen(the_rig.run_dir).values()) == {"find"}
    assert _found(the_rig) == frozenset(one.node for one in COMPONENTS)


def test_an_entry_with_no_value_the_plan_lists_is_made_and_found_and_says_why(
    tmp_path: Path,
) -> None:
    raw = json.loads(_sheet_bytes())
    raw["entries"][0]["on_hand"]["declared"] = {
        "rated_voltage": {"value": 6, "unit": "V", "source": READ}
    }
    sheet = PartsSheet(sheet=sheet_of(json.dumps(raw).encode()), sha256="f" * 64)
    _, applied = _decided(tmp_path, sheet)
    first = next(a for a in applied if a.item_id == "run-1-parts-1")
    assert (first.rule, first.position) == ("part_make_and_find", "find")
    assert "states none of the quantities the plan lists" in first.detail


def test_a_rule_have_line_is_refused_at_level4(tmp_path: Path) -> None:
    the_rig = _waiting(tmp_path / "run", autonomy="level4")
    loop = the_rig.open()
    with pytest.raises((ValueError, CorruptEventLogError)):
        loop.log.emit(
            RuleApplied,
            rule="part_have_from_sheet",
            item_id="run-1-parts-1",
            verb="choose",
            position="have",
            detail="parts: choose have",
        )
    loop.close()


def test_at_level4_a_part_waits_for_a_person_and_a_sheet_is_refused(tmp_path: Path) -> None:
    the_rig = _waiting(tmp_path / "run", autonomy="level4")
    # Driven again with nothing decided, the run still waits on every part.
    assert again(the_rig) == "wait"
    open_ids = [one.item_id for one in read_queue(the_rig.run_dir).open_items()]
    assert open_ids == [one.item_id for one in parts_items(the_rig.run_dir)]
    sheet = tmp_path / "parts_sheet.json"
    sheet.write_bytes(_sheet_bytes())
    from physgate.orchestrator.autopilot import autopilot

    drives: list[list[str]] = []

    def main(argv: Sequence[str]) -> int:
        drives.append(list(argv))
        return 0

    args = argparse.Namespace(
        run_dir=the_rig.run_dir, target=tmp_path, brief=None, parts_sheet=sheet, rest=[]
    )
    with pytest.raises(OrchestratorError, match="only at level 5"):
        autopilot(args, main)
    assert drives == []
    # Nothing was decided: no rule line, and every part still waits for a person.
    events = read_events(the_rig.run_dir / "events.jsonl")
    assert not any(isinstance(e, RuleApplied) for e in events)
    assert [one.item_id for one in read_queue(the_rig.run_dir).open_items()] == open_ids


def test_a_sheet_that_is_not_one_is_refused_before_the_first_drive(tmp_path: Path) -> None:
    from physgate.orchestrator.autopilot import autopilot

    the_rig = _waiting(tmp_path / "run")
    bad = tmp_path / "parts_sheet.json"
    bad.write_text('{"entries": []}')
    brief = tmp_path / "brief.md"
    brief.write_text("a brief")
    args = argparse.Namespace(
        run_dir=the_rig.run_dir, target=tmp_path, brief=brief, parts_sheet=bad, rest=[]
    )
    with pytest.raises(OrchestratorError, match="not one this check reads"):
        autopilot(args, lambda _argv: pytest.fail("nothing is driven"))
