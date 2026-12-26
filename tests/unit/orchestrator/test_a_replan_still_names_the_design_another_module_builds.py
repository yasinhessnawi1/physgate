"""A re-planned specification still names each design node another module's specification names.

A run records which module builds what another designs, and on which nodes. A restart keeps those
pairs, and the other module's specification is not written again: a re-plan that renamed the node
would leave the builder looking for a design no module writes. So an answer that no longer names
such a node is refused, on either side of the pair, and the call is told which nodes they are. At
level 5 an answer an earlier version took is held to the same before it is used.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan
from test_a_person_restarts_a_module_that_ended_without_a_merge import ACT, _layer
from test_a_person_s_restart_may_re_plan_its_module_once import BRIEF_SHA256, Endpoint
from test_at_level5_a_replan_keeps_every_criterion_of_the_old_specification import (
    Issued,
    _head,
    _issued,
    _line,
    _ports,
)
from test_autopilot_restarts_a_module_at_level5_and_stops_cleanly import (
    _command,
    _killed,
    _restarts,
    _said,
)

import physgate.orchestrator.replan as replan
from physgate.orchestrator import autopilot as autopilot_module
from physgate.orchestrator import restart as restart_module
from physgate.orchestrator.design_pairs import DesignPair
from physgate.orchestrator.events import read_events
from physgate.orchestrator.record import DecompositionSummary
from physgate.orchestrator.replay import replay

CRITERIA = "\n\n## Acceptance criteria\n\n1. The gain is stated with its unit.\n"
OLD = f"Write the law on control.law and the filter on control.filter.{CRITERIA}"
KEPT = f"Write a slower law on `Control.law`.{CRITERIA}"
RENAMED = f"Write a slower law on control.gains.{CRITERIA}"
#: The one pair: s2 designs, s3 builds. ``control.filter`` is s2's own business.
PAIR = DesignPair(designer="s2", builder="s3", nodes=("control.law",))
#: The part of the prompt that names the nodes.
TOLD = "Another module's specification names each of these design nodes too"


def _paired(run_dir: Path, *, pairs: Sequence[DesignPair] = (PAIR,)) -> Rig:
    """s2 fails its every attempt at level 5, in a run whose plan recorded ``pairs``."""
    run_dir.mkdir(parents=True)
    rig = Rig(
        run_dir,
        reviewer=FakeReviewer(verdicts=["pass", *["fail"] * 5]),
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={**ACT, "brief_sha256": BRIEF_SHA256, "autonomy": "level5"},
    )
    loop = rig.open()
    loop.record.start(
        plan("s1", "s2", "s3"),
        decomposed=DecompositionSummary(
            session_id="decomposition",
            model="claude-sonnet-5",
            num_turns=1,
            subtasks=3,
            interface_nodes=("iface.tilt",),
            spec_commit="e" * 40,
            head_revision=1,
            design_pairs=tuple(pairs) or None,
        ),
    )
    _layer(loop)
    loop.run()
    loop.close()
    return rig


def test_a_replan_that_renames_the_node_another_module_builds_is_refused(tmp_path: Path) -> None:
    rig = _paired(tmp_path / "run")
    store = Issued(head_at=_head(rig), old=OLD)
    endpoint = Endpoint(answers=[{"spec": RENAMED}])
    assert _command(rig, tmp_path, _ports(rig, endpoint, store)) == 0
    line = _line(rig)
    assert (line.spec, line.cause) == (None, "answer_refused")
    assert "no longer names design node control.law," in (line.detail or "")
    # Restarted once, under the old specification, and the pair follows it: its builder ran.
    assert _issued(rig, store).startswith(OLD)
    (restarted,) = _restarts(rig)
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert state.design_pairs is not None and state.design_pairs[0].designer == restarted.successor
    assert [state.subtasks[s].status for s in (restarted.successor, "s3")] == ["done", "done"]


def test_a_replan_that_names_the_node_still_is_taken_and_was_told_to(tmp_path: Path) -> None:
    rig = _paired(tmp_path / "run")
    store = Issued(head_at=_head(rig), old=OLD)
    endpoint = Endpoint(answers=[{"spec": KEPT}])
    assert _command(rig, tmp_path, _ports(rig, endpoint, store)) == 0
    # The node is read in its id's own form, and the module's own other node is its own to drop.
    assert _line(rig).spec == KEPT
    assert _said(rig) == [("restart_replan", "re-planned")]
    prompt = endpoint.sent[0]["input"]
    (told,) = [part for part in prompt.split("\n\n") if part.startswith(TOLD)]
    assert "control.law" in told and "control.filter" not in told


@pytest.mark.parametrize(
    ("pairs", "old"),
    [
        pytest.param((), OLD, id="a run with no pair"),
        pytest.param(
            (DesignPair(designer="s1", builder="s3", nodes=("control.law",)),),
            OLD,
            id="two other modules' pair",
        ),
        pytest.param((PAIR,), RENAMED, id="a node the old specification did not name"),
    ],
)
def test_a_module_in_no_pair_is_held_to_no_node_and_told_of_none(
    tmp_path: Path, pairs: tuple[DesignPair, ...], old: str
) -> None:
    rig = _paired(tmp_path / "run", pairs=pairs)
    endpoint = Endpoint(answers=[{"spec": RENAMED}])
    _command(rig, tmp_path, _ports(rig, endpoint, Issued(head_at=_head(rig), old=old)))
    assert _line(rig).spec == RENAMED
    assert TOLD not in endpoint.sent[0]["input"]


def test_a_builder_s_replan_is_held_to_the_design_it_builds(tmp_path: Path) -> None:
    # The restarted module is the pair's builder: what it builds is another module's design.
    rig = _paired(
        tmp_path / "run",
        pairs=(DesignPair(designer="s1", builder="s2", nodes=("control.law",)),),
    )
    endpoint = Endpoint(answers=[{"spec": RENAMED}])
    store = Issued(head_at=_head(rig), old=OLD)
    assert _command(rig, tmp_path, _ports(rig, endpoint, store)) == 0
    assert "design node control.law" in (_line(rig).detail or "")


def test_a_node_only_constrained_is_not_named() -> None:
    assert replan.lost_nodes("Its node constrains control.law.", ("control.law",)) == (
        "control.law",
    )
    assert replan.lost_nodes("Write control.law.", ("control.law",)) == ()


@pytest.mark.parametrize("answer", [RENAMED, RENAMED.replace("The gain", "Some gain")])
def test_an_answer_an_earlier_version_took_is_held_to_the_nodes_before_its_restart(
    tmp_path: Path, answer: str
) -> None:
    rig = _paired(tmp_path / "run")
    store = Issued(head_at=_head(rig), old=OLD)
    first = Endpoint(answers=[{"spec": answer}])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replan, "lost_nodes", lambda _answer, _nodes: ())
        patch.setattr(replan, "lost_criteria", lambda _old, _new: ())
        patch.setattr(restart_module, "restart_role", _killed)
        with pytest.raises(KeyboardInterrupt):
            _command(rig, tmp_path, _ports(rig, first, store))
    assert _line(rig).spec == answer and _restarts(rig) == []

    second = Endpoint()
    assert _command(rig, tmp_path, _ports(rig, second, store)) == 0
    ((rule, said),) = _said(rig)
    assert rule == "restart_replan" and "no longer names design node control.law" in said
    assert ("criterion 1 of the issued" in said) is (answer != RENAMED)
    assert _issued(rig, store).startswith(OLD) and second.sent == []
    assert json.dumps(autopilot_module.UNCHANGED_NOTE) in _issued(rig, store)
