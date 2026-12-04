"""No reopen, fix or follow-up takes a subtask past the highest attempt number it can reach.

The cap is the run's repair budget and one: six in a run started now, under five, and four in a
run whose first line names no budget, under three. Every row runs under both. A module that
merged on the budget's last attempt and was followed up after sizing's closing pass merged on the
cap: the subtask's last number, though no fix a person ordered. When the follow-up's retest fails
and a person keeps the other module's work, the choice records only, as one on a module that
merged on its fix does: the item says the module has no attempt left, the run goes on to its end,
and replay accepts the line and refuses a reopen forged past the cap. Each other way to a next
attempt stops at the cap too: the fix a person orders after a review that blocked on the budget's
last attempt is at the cap and the subtask's last, and a follow-up at the cap that does not merge
ends.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from arbitration_runs import CLOSING as SLICE
from arbitration_runs import PerAttempt, events_of
from loop_fakes import FakeDispatcher, FakeReviewer, Rig, sha
from sign_off_rig import (
    before_the_sign_off_rule,  # noqa: F401 - the fixture, by name
    sign_every_open_item,
)
from test_a_blocked_review_is_a_review_that_goes_to_a_person import blocked_review
from test_a_choice_on_a_failed_contract_reopens_the_other_module import (
    ACTS,
    again,
    choose,
    of,
    requests_of,
)
from test_a_failed_contract_is_ruled_by_clause_and_goes_to_a_person_as_one_item import (
    kinds,
    lines,
    refusal,
)
from test_a_follow_up_after_the_closing_pass_is_recorded_and_replayed_as_the_record_owes import (
    ended,
    follow_ups,
    slice_rig,
)
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import (
    BUDGET,
    CLOSING,
    DRIVE,
    FW,
    hooked,
    node,
    rig_for,
    start,
)
from test_a_queue_decision_acts_at_a_boundary import _layer, _of, _resume
from test_a_reject_on_a_blocked_review_gets_one_fix import _blocked_then

from physgate.orchestrator import decisions as deciding
from physgate.orchestrator import record
from physgate.orchestrator.budget import BUDGET_BEFORE_RECORDED, REPAIR_BUDGET, attempt_limit
from physgate.orchestrator.events import EscalationDecided, SubtaskRejected, read_events
from physgate.orchestrator.queue import read_queue
from physgate.orchestrator.replay import replay

BOTH = ("iface.drive", "iface.tilt")
DECLARED = (BUDGET, DRIVE, FW)
#: The item of fw's pair with drive, the plan's second pair, once the follow-up's retest failed.
ITEM = "run-1-contract-2"


@pytest.fixture(params=[REPAIR_BUDGET, BUDGET_BEFORE_RECORDED], ids=["five", "three, unrecorded"])
def budget(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> int:
    """The repair budget each run of the row starts under: five, as now, or three, as before."""
    monkeypatch.setattr(record, "RUN_BUDGET", request.param)
    value: int = request.param
    return value


def _per_attempt(rig: Rig, target: str, by_attempt: dict[int, dict[str, Any]]) -> None:
    """``target`` writes ``by_attempt[n]`` from its attempt ``n``'s commit, else its own."""
    graph = rig.diff
    original = graph.proposals
    # The fake dispatcher names each session's commit by its subtask, attempt and call.
    commits = {sha(f"{target}-{n}-{call}"): n for n in by_attempt for call in range(1, 40)}

    def proposals(subtask_id: str, attempt_commit: str, role: str) -> list[dict[str, Any]]:
        n = commits.get(attempt_commit) if subtask_id == target else None
        if n is not None:
            return [by_attempt[n]]
        return list(original(subtask_id, attempt_commit, role))

    graph.proposals = proposals  # type: ignore[method-assign]


def followed_up_at_the_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: int) -> Rig:
    """The run until it waits: fw merged on its budget's last; its follow-up merged deviating."""
    rig = rig_for(tmp_path, dispatcher=FakeDispatcher(trajectories=tmp_path / "run" / "sessions"))
    rig.config_overrides.update(ACTS)
    # The closing pass changes the supply's period and constrains fw's node: a follow-up is owed.
    closing = node("budget.supply", "sizing", "iface.drive", "fw.main", v=12, period=20)
    rig.diff.writes[CLOSING] = [closing]  # type: ignore[attr-defined]
    # Reviews: budget, drive, then fw's every attempt but the budget's last rejected; every later
    # one passes.
    rig.reviewer.verdicts[:] = ["pass", "pass"] + ["fail"] * (budget - 1)
    cap = attempt_limit(budget)
    _per_attempt(rig, FW, {cap: node("fw.main", "firmware", *BOTH, v=11, period=10)})
    loop = rig.open()
    hooked(monkeypatch, loop, declared=DECLARED)
    start(loop, sizing=True)
    _layer(loop)
    assert loop.run().kind == "wait"  # the integration call waits for the contract's item
    loop.close()
    return rig


@pytest.mark.usefixtures("before_the_sign_off_rule")
def test_a_choice_that_would_reopen_a_module_at_the_cap_records_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: int
) -> None:
    cap = attempt_limit(budget)
    rig = followed_up_at_the_cap(tmp_path, monkeypatch, budget)
    rows = lines(rig)
    (followed,) = of(rows, "subtask_reopened", cause="follow_up")
    assert (followed["subtask_id"], followed["attempt"]) == (FW, cap)
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    choices = deciding.contract_choices(state, state.contract_items[ITEM])
    assert (choices["producer"].why, choices["producer"].subtask) == ("spent", FW)
    (item,) = (i for i in read_queue(rig.run_dir).items if i.item_id == ITEM)
    assert item.consequence is not None
    assert item.consequence.on_choose == {"producer": "record_only", "consumer": "record_only"}
    assert 'Choosing the producer records only: module "fw" has no attempt left.' in (
        item.decision_required
    )
    choose(rig.run_dir, "producer", item_id=ITEM)
    assert again(rig, monkeypatch, declared=DECLARED) == "done"
    rows = lines(rig)
    (taken,) = of(rows, "decision_taken", item_id=ITEM)
    assert (taken["effect"], taken["acts"], taken.get("reopens")) == ("none", False, None)
    assert taken["why_not"] == "record_only_source"
    assert [r["attempt"] for r in of(rows, "subtask_reopened", subtask_id=FW)] == [cap]
    assert [r.attempt for r in requests_of(rig, FW)] == [*range(1, budget + 1), cap]
    # The run goes on to its end: integration runs, and the pair that failed completes neither.
    assert "integration_gate_ran" in kinds(rows)
    assert [r["subtask_id"] for r in of(rows, "module_completed")] == [BUDGET]
    assert refusal(rows) is None


def test_a_choice_at_the_cap_records_only_and_the_run_ends_once_the_sign_off_it_owes_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: int
) -> None:
    cap = attempt_limit(budget)
    rig = followed_up_at_the_cap(tmp_path, monkeypatch, budget)
    choose(rig.run_dir, "producer", item_id=ITEM)
    # Nothing reopens; integration waits for the signature the merged control module owes.
    assert again(rig, monkeypatch, declared=DECLARED) == "wait"
    assert "integration_gate_ran" not in kinds(lines(rig))
    assert sign_every_open_item(rig.run_dir)
    assert again(rig, monkeypatch, declared=DECLARED) == "done"
    rows = lines(rig)
    (taken,) = of(rows, "decision_taken", item_id=ITEM)
    assert (taken["effect"], taken["why_not"]) == ("none", "record_only_source")
    assert [r["attempt"] for r in of(rows, "subtask_reopened", subtask_id=FW)] == [cap]
    assert "integration_gate_ran" in kinds(rows)
    assert refusal(rows) is None


def test_replay_refuses_a_choice_that_reopens_a_module_at_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: int
) -> None:
    cap = attempt_limit(budget)
    rig = followed_up_at_the_cap(tmp_path, monkeypatch, budget)
    choose(rig.run_dir, "producer", item_id=ITEM)
    again(rig, monkeypatch, declared=DECLARED)
    rows = lines(rig)
    at = next(i for i, r in enumerate(rows) if r["kind"] == "decision_taken")
    forged = {**rows[at], "effect": "reopen", "acts": True, "why_not": None, "reopens": FW}
    said = refusal([*rows[:at], forged])
    assert said is not None and "does other than the record allows" in said, said
    # Nor does a reopen past the cap replay after it: under five its attempt is outside the
    # schema, and under three replay holds it to the cap the run's own budget gives.
    reopen = {
        **{k: rows[at][k] for k in ("ts", "run_id", "gate_mode", "shown_sha256")},
        "kind": "subtask_reopened",
        "subtask_id": FW,
        "item_id": ITEM,
        "merge_commit": of(rows, "merged", subtask_id=FW)[-1]["merge_commit"],
        "attempt": cap + 1,
    }
    said = refusal([*rows[: at + 1], reopen])
    if budget == BUDGET_BEFORE_RECORDED:
        # Inside the schema's bound, so replay holds it to the cap the run's own budget gives.
        assert said == "a reopen past the last attempt number the run's repair budget allows"
    else:
        assert said is not None and "subtask_reopened.attempt" in said, said
        assert f"less than or equal to {cap}" in said, said


# --- each other way to a next attempt stops at the cap ------------------------------------------


@pytest.mark.parametrize("how", ["review blocked", "review fail"])
def test_the_fix_after_a_block_on_the_budget_s_last_attempt_is_the_last_attempt(
    tmp_path: Path, how: str, budget: int
) -> None:
    run_dir = tmp_path / "run"
    cap = attempt_limit(budget)
    # Every review before the budget's last rejects, that one blocks, and the fix's own review is
    # not accepted.
    verdicts = ["fail"] * (budget - 1) + ["pass", "pass" if how == "review blocked" else "fail"]
    results = {budget: blocked_review()} | (
        {cap: blocked_review()} if how == "review blocked" else {}
    )
    reviewer = FakeReviewer(verdicts=verdicts, results=results)
    rig = _blocked_then(run_dir, on=budget, reviewer=reviewer)
    after, kind = _resume(rig)
    assert kind == "done"
    assert [(r.attempt, r.kind) for r in rig.dispatcher.requests] == [
        *((n, "attempt") for n in range(1, budget + 1)),
        (cap, "fix"),
    ]
    ended_by = _of(run_dir, SubtaskRejected)
    assert [(e.by, e.attempt) for e in ended_by] == [("fix_not_accepted", cap)]
    assert cap not in [e.attempt for e in _of(run_dir, EscalationDecided)]
    assert len(read_queue(run_dir).items) == 1
    assert after.state.subtasks["s1"].status == "rejected"


@pytest.mark.parametrize("how", ["review fail", "review blocked"])
def test_a_follow_up_at_the_cap_that_does_not_merge_ends(
    tmp_path: Path, how: str, budget: int
) -> None:
    # s1 merges on its budget's last attempt (the gate failed every one before); its follow-up, at
    # the cap, is not accepted. The reviews are z0's, s1's last attempt's, the closing pass's, then
    # the follow-up's.
    cap = attempt_limit(budget)
    rig = slice_rig(tmp_path)
    rig.gate = PerAttempt(verdicts=["fail"] * (budget - 1))
    rig.reviewer = FakeReviewer(
        verdicts=["pass", "pass", "pass", "fail"],
        results={4: blocked_review()} if how == "review blocked" else {},
    )
    assert ended(rig, plan=SLICE) == "done"
    events = events_of(rig)
    assert [f["attempt"] for f in follow_ups(events)] == [cap]
    rows = [e.model_dump(mode="json") for e in events]
    (end,) = of(rows, "follow_up_ended", subtask_id="s1")
    assert (end["attempt"], end["why"]) == (
        cap,
        "blocked" if how == "review blocked" else "rejected",
    )
    assert max(r.attempt for r in rig.dispatcher.requests if r.subtask_id == "s1") == cap
    assert of(rows, "escalation_decided", subtask_id="s1", attempt=cap) == []
    assert replay(events).subtasks["s1"].status == "done"
    assert refusal(rows) is None
