"""Mechanical and electrical are dispatched, each with its own reviewer; a planning-only row halts.

Both roles ship built: a plan may name either, ``decompose`` has the design reviewer judge it with
the design rubric, and the run dispatches the role's sessions on the model the run pins for it and
reviews each attempt with that role's own reviewer, never another role's. A run is refused at its
start when either role has no reviewer, a reviewer on another string than the pinned one, or a
reviewer on the role's own model, however it is spelt. Each reviewer is built with its own
promoted rubric.

The halt for a role registered for planning only is still there for a role that is not built: a
run whose plan names such a role halts at its first dispatch, with the cause named, before any
session of any role is spawned, and is not resumed. No shipped role is registered so, so the rows
that hold the halt register one for the length of a test.

Each row takes the suite's stand-ins out of the register and puts the shipped rows back, so it
sees what a real run sees.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeReviewer, Rig
from orch_helpers import SCRIPTED_BOUNDS, make_config, ticking_clock
from plan_hold_rig import outcome_of
from test_decompose_reviews_the_plan_before_it_writes_anything import (
    BRIEF,
    REVIEWING,
    Calls,
    StandIn,
    _args,
    _exit,
    _verdict,
    calls,  # noqa: F401 - the fixture, by name
)

from physgate import roles
from physgate.knowledge.library import read_library
from physgate.orchestrator import sign_off
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.decompose import Outcome
from physgate.orchestrator.events import Halted, SignOffsRaised, read_events
from physgate.orchestrator.exceptions import ModelSeparationError, ReviewerNotRegisteredError
from physgate.orchestrator.loop import Loop, refuse_unregistered
from physgate.orchestrator.plan import Plan
from physgate.orchestrator.record import PlanEntry
from physgate.orchestrator.run_config import ModelStrings, RunBounds
from physgate.reviewers.claude import ClaudeReviewer, ReviewerSetup, claude_reviewers
from physgate.reviewers.rubric import ITEM_PREFIXES

NEWLY_BUILT = ("mechanical", "electrical")
MODEL, REVIEWER = "claude-sonnet-5", "claude-opus-5-5"
REPO = Path(__file__).resolve().parents[3]


@pytest.fixture
def shipped(monkeypatch: pytest.MonkeyPatch) -> None:
    """The register as it ships: the suite's stand-ins taken out, the shipped rows back."""
    for name in NEWLY_BUILT:
        monkeypatch.delitem(roles.ROLES, name, raising=False)
    for row in roles.SHIPPED:
        monkeypatch.setitem(roles.ROLES, row.name, row)


def _node(owner: str) -> dict[str, Any]:
    return {
        "id": f"iface.{owner}",
        "kind": "interface",
        "domain": owner,
        "owner_role": owner,
        "quantities": {"v": {"value": 12, "unit": "V", "source": "brief", "written_by": owner}},
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "sha256:0",
        "updated": "2026-10-31T00:00:00Z",
    }


def _plan() -> Plan:
    spec = "Do it.\n\n## Acceptance criteria\n\n1. It is done.\n"
    answer = {
        "modules": [
            {"name": "frame", "role": "mechanical", "module_dir": "modules/frame", "spec": spec},
            {"name": "power", "role": "electrical", "module_dir": "modules/power", "spec": spec},
        ],
        "interface_nodes": [_node("mechanical"), _node("electrical")],
    }
    return Plan.model_validate_json(json.dumps(answer))


class PlannedCalls(Calls):
    """The call, answering a plan with a mechanical and an electrical module."""

    def __call__(self, brief: str, *, workdir: Path, **given: Any) -> Outcome:  # noqa: ANN401
        made = super().__call__(brief, workdir=workdir, **given)
        return made.model_copy(update={"plan": _plan()})


@pytest.mark.usefixtures("calls")
def test_a_plan_naming_mechanical_and_electrical_decomposes_and_is_reviewed_by_design(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shipped: None
) -> None:
    import physgate.orchestrator.cli as orchestrator_cli

    planned = PlannedCalls()
    monkeypatch.setattr(orchestrator_cli, "call", planned)
    params = {
        **REVIEWING,
        "design_review": "on",
        "parts_on_hand": "off",
        "review_compaction": "off",
        "assumptions": "off",
        "models": {
            "decomposition": MODEL,
            "roles": dict.fromkeys(NEWLY_BUILT, MODEL),
            "reviewers": {**dict.fromkeys(NEWLY_BUILT, REVIEWER), "design": REVIEWER},
        },
    }
    reviewer = StandIn(_verdict("pass"))
    found = _exit(_args(tmp_path, params), reviewer)
    assert found == 0, f"decompose refused a plan of the two roles: {found!r}"
    [under] = reviewer.seen
    assert under.brief == BRIEF
    assert {m.role for m in under.plan.modules} == set(NEWLY_BUILT)
    log = list(read_events(tmp_path / "run" / "events.jsonl"))
    assert {e.assigned_role for e in log if e.kind == "subtask_planned"} == set(NEWLY_BUILT)
    assert log[-1].kind == "design_review_ran"


def test_the_real_library_holds_both_roles_curated_reading() -> None:
    assert read_library(REPO, NEWLY_BUILT)


def test_every_role_that_ships_is_dispatched_by_its_row(shipped: None) -> None:
    for row in roles.SHIPPED:
        assert roles.ROLES[row.name] is row
        assert roles.dispatchable(row.name), f"{row.name} ships and is not dispatched"
    assert not roles.dispatchable("hydraulic")


# -- the loop dispatches each role and reviews it with its own reviewer ---------------------------


def _entry(subtask_id: str, role: str) -> PlanEntry:
    return PlanEntry(
        subtask_id=subtask_id,
        spec_path=f"specs/{subtask_id}.md",
        assigned_role=role,
        module_dir=f"modules/{subtask_id}",
    )


def _models(planned: tuple[str, ...]) -> ModelStrings:
    named = sorted(set(planned))
    return ModelStrings(
        decomposition=MODEL,
        # A string of its own per role, so a session on another role's pin would show.
        roles={role: f"{MODEL}-{role}" for role in named},
        reviewers=dict.fromkeys(named, REVIEWER),
    )


def _rig(tmp_path: Path, planned: tuple[str, ...]) -> Rig:
    tmp_path.mkdir(parents=True, exist_ok=True)
    return Rig(tmp_path, config_overrides={"models": _models(planned)})


def _open(rig: Rig, reviewers: dict[str, FakeReviewer]) -> Loop:
    """The rig's loop, with a reviewer of its own per role in place of one for every role."""
    rig.merger.ledger_path = rig.run_dir / "ledger.jsonl"
    config = make_config(
        gate_mode=rig.gate_mode,
        bounds=SCRIPTED_BOUNDS,
        os_layer_absent="allow",
        **rig.config_overrides,
    )
    return Loop(
        config=config,
        run_dir=rig.run_dir,
        gate=rig.gate,
        reviewers=dict(reviewers),
        dispatcher=rig.dispatcher,
        changes=rig.changes,
        merger=rig.merger,
        graph=rig.diff,
        escalation=rig.escalation,
        material=rig.material,
        sleep=rig.slept.append,
        clock=ticking_clock(),
    )


@pytest.mark.parametrize(
    "planned",
    [
        ("mechanical",),
        ("electrical",),
        ("control", "mechanical"),
        ("electrical", "control"),
        ("mechanical", "electrical", "firmware"),
    ],
)
def test_a_run_whose_plan_names_either_role_dispatches_it_and_reviews_it_with_its_own_reviewer(
    tmp_path: Path, shipped: None, planned: tuple[str, ...]
) -> None:
    rig = _rig(tmp_path / "run", planned)
    reviewers = {role: FakeReviewer() for role in planned}
    loop = _open(rig, reviewers)
    by_subtask = {f"s{i}": role for i, role in enumerate(planned, 1)}
    try:
        loop.start([_entry(subtask, role) for subtask, role in by_subtask.items()])
        step = outcome_of(loop.run)
    finally:
        loop.close()
    assert not isinstance(step, Exception), step
    log = list(read_events(tmp_path / "run" / "events.jsonl"))
    assert not [e for e in log if isinstance(e, Halted) and e.reason == "role_not_built"]
    # Every planned role had a session, on the model the run pins for that role.
    asked = {(r.subtask_id, r.assigned_role, r.model) for r in rig.dispatcher.requests}
    assert asked == {(s, role, f"{MODEL}-{role}") for s, role in by_subtask.items()}
    assert {e.subtask_id for e in log if e.kind == "session_ended"} == set(by_subtask)
    # And each role's attempt was judged by that role's reviewer alone.
    for role, reviewer in reviewers.items():
        subtasks = {s for s, r in by_subtask.items() if r == role}
        assert {a.subtask_id for a in reviewer.seen} == subtasks, role
    assert {m[0] for m in rig.merger.merges} == set(by_subtask)
    # The sign-off rules hold these roles as they are written: a merge of a role that owes a
    # person's sign-off raises its item, and a merge of one that owes none raises nothing.
    owing = {rule.role for rule in sign_off.CURRENT.rules}
    assert "mechanical" in owing and "electrical" not in owing
    raised = {e.subtask_id for e in log if isinstance(e, SignOffsRaised)}
    assert raised == {s for s, role in by_subtask.items() if role in owing}


@pytest.mark.parametrize("role", NEWLY_BUILT)
def test_a_run_naming_either_role_without_its_reviewer_is_refused_at_its_start(
    shipped: None, role: str
) -> None:
    config = make_config(gate_mode="off", models=_models((role, "control")))
    paired = {"control": FakeReviewer(), role: FakeReviewer()}
    refuse_unregistered(config, None, paired)  # not vacuous: paired, the run is accepted
    # No reviewer for the role, though control's is there.
    with pytest.raises(ReviewerNotRegisteredError) as refused:
        refuse_unregistered(config, None, {"control": FakeReviewer()})
    assert refused.value.context["role"] == role
    # A reviewer on another string than the one the run pins for the role.
    other = {**paired, role: FakeReviewer(model="claude-haiku-5")}
    with pytest.raises(ReviewerNotRegisteredError) as refused:
        refuse_unregistered(config, None, other)
    assert refused.value.context["role"] == role


@pytest.mark.parametrize("role", NEWLY_BUILT)
@pytest.mark.parametrize("spelling", ["{m}", "{m}-20260101", "anthropic/{m}"])
def test_a_reviewer_on_either_role_s_own_model_is_refused_however_it_is_spelt(
    shipped: None, role: str, spelling: str
) -> None:
    implementer = "claude-sonnet-5"
    same = spelling.format(m=implementer)
    models = ModelStrings.model_construct(
        decomposition=MODEL, roles={role: implementer}, reviewers={role: same}
    )
    config = make_config(gate_mode="off").model_copy(update={"models": models})
    with pytest.raises(ModelSeparationError) as refused:
        refuse_unregistered(config, None, {role: FakeReviewer(model=same)})
    assert refused.value.context == {"implementer": implementer, "reviewer": same}


def _setup(tmp_path: Path, models: dict[str, str]) -> ReviewerSetup:
    return ReviewerSetup(
        run_id="run-1",
        models=models,
        claude_version="2.1.301",
        bounds=RunBounds(
            binary_max_retries=0,
            session_wall_clock_s=60.0,
            session_max_turns=20,
            infra_retry_delays_s=(),
        ),
        effort="high",
        max_output_tokens=64000,
        token_ceiling=100_000,
        review_root=tmp_path / "rs",
        repo=None,
        install_bin=tmp_path / "install" / "bin" / "x",
        binary="claude",
        base_url=None,
        credential=Credential(mode="api_key", secret="not-a-key"),
        library=REPO,
    )


def test_each_role_s_reviewer_is_built_on_its_pin_with_its_own_promoted_rubric(
    tmp_path: Path, shipped: None
) -> None:
    pins = {"mechanical": "claude-opus-5-5", "electrical": "claude-opus-5-5-20261001"}
    built = claude_reviewers(_setup(tmp_path, pins))
    assert sorted(built) == ["electrical", "mechanical"]
    for role, pinned in pins.items():
        reviewer = built[role]
        assert isinstance(reviewer, ClaudeReviewer)
        assert reviewer.model == pinned
        assert reviewer.rubric.role == role and reviewer.rubric.kind == "paired"
        # The rubric's own items, by the prefixes no other role's rubric uses.
        prefixes = {item.id.rstrip("0123456789").rstrip("-") for item in reviewer.rubric.items}
        assert prefixes and prefixes <= set(ITEM_PREFIXES[role]), (role, prefixes)
        # And accepted by the run's own start check as the role's registered reviewer.
        config = make_config(gate_mode="off").model_copy(
            update={
                "models": ModelStrings(
                    decomposition=MODEL, roles={role: MODEL}, reviewers={role: pinned}
                )
            }
        )
        refuse_unregistered(config, None, {role: reviewer})


# -- a role registered for planning only still halts the run that names it ------------------------


#: Each of the two roles as a row registered for planning only, which neither ships as.
FOR_PLANNING_ONLY = {
    "mechanical": roles.Role(
        name="mechanical", domain="mechanical", architecture="ARCH-050", planning_only=True
    ),
    "electrical": roles.Role(
        name="electrical", domain="electrical", architecture="ARCH-050", planning_only=True
    ),
}


@pytest.fixture
def unbuilt(monkeypatch: pytest.MonkeyPatch, shipped: None, request: pytest.FixtureRequest) -> str:
    """One of the two roles registered for planning only again, as a role not yet built is."""
    name = str(getattr(request, "param", "mechanical"))
    monkeypatch.setitem(roles.ROLES, name, FOR_PLANNING_ONLY[name])
    return name


@pytest.mark.parametrize(
    ("unbuilt", "planned"),
    [
        ("mechanical", ("mechanical",)),
        ("electrical", ("electrical",)),
        ("mechanical", ("control", "mechanical")),
        ("electrical", ("electrical", "control")),
    ],
    indirect=["unbuilt"],
)
def test_a_run_whose_plan_names_a_role_for_planning_only_halts_before_any_dispatch(
    tmp_path: Path, unbuilt: str, planned: tuple[str, ...]
) -> None:
    assert not roles.dispatchable(unbuilt)
    rig = _rig(tmp_path / "run", planned)
    loop = outcome_of(rig.open)
    assert not isinstance(loop, Exception), f"the run was refused at its start: {loop!r}"
    try:
        loop.start([_entry(f"s{i}", role) for i, role in enumerate(planned, 1)])
        step = outcome_of(loop.run)
    finally:
        loop.close()
    assert not isinstance(step, Exception), step
    assert step.kind == "halted"
    log = list(read_events(tmp_path / "run" / "events.jsonl"))
    halts = [e for e in log if isinstance(e, Halted)]
    assert [h.reason for h in halts] == ["role_not_built"]
    assert unbuilt in halts[0].detail, halts[0].detail
    assert not [r for r in planned if r != unbuilt and f"({r})" in halts[0].detail]
    assert not [e for e in log if e.kind in ("stage_entered", "session_spawned")]
    assert rig.dispatcher.requests == []


def test_a_run_halted_on_a_role_for_planning_only_is_not_resumed(
    tmp_path: Path, unbuilt: str
) -> None:
    rig = _rig(tmp_path / "run", (unbuilt,))
    loop = outcome_of(rig.open)
    assert not isinstance(loop, Exception), f"the run was refused at its start: {loop!r}"
    try:
        loop.start([_entry("s1", unbuilt)])
        outcome_of(loop.run)
    finally:
        loop.close()
    again = rig.open()
    try:
        refused = outcome_of(again.resume)
    finally:
        again.close()
    assert isinstance(refused, Exception)
    assert "role_not_built" in str(refused)
    assert rig.dispatcher.requests == []


def test_the_halt_reads_the_row_and_never_the_role_s_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shipped: None
) -> None:
    # Control registered for planning only halts; mechanical, as it ships, does not.
    row = roles.Role(name="control", domain="control", architecture="ARCH-050", planning_only=True)
    monkeypatch.setitem(roles.ROLES, "control", row)
    assert not roles.dispatchable("control")
    assert roles.dispatchable("mechanical") and roles.dispatchable("electrical")
    rig = _rig(tmp_path / "run", ("mechanical", "control"))
    loop = rig.open()
    try:
        loop.start([_entry("s1", "mechanical"), _entry("s2", "control")])
        step = outcome_of(loop.run)
    finally:
        loop.close()
    assert not isinstance(step, Exception), step
    halts = [e for e in read_events(tmp_path / "run" / "events.jsonl") if isinstance(e, Halted)]
    assert [h.reason for h in halts] == ["role_not_built"]
    assert "s2 (control)" in halts[0].detail and "mechanical" not in halts[0].detail
