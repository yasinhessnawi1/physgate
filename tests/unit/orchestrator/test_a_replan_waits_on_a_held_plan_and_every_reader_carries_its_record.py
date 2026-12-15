"""A re-plan waits on the plan's review, and every reader of the run carries the re-plan's record.

A run whose plan's review holds it (the review failed, or reached no verdict, and no person has
decided the plan's item) has run no module: a re-plan of one is refused before anything is read
for its call, nothing is written and no call is made, and replay refuses a re-plan's line in
such a run. A run whose plan a person rejected re-plans nothing either. Once a person approved
the plan, a module that then ended without a merge is re-planned and restarted as in any run,
and the plan's item is not held again.

What reads a run with a re-plan: replay, the cost reader (the call priced at the decomposition's
model, read from its own stream), the trace (its tokens among the decomposition's), the per-role
stream check (its stream named and there), the variance and sequence readers (they read the
module's attempts, the re-plan no attempt).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import plan_hold_rig
import pytest
from journal_helper import rounds
from loop_fakes import FakeReviewer, Rig
from plan_hold_rig import again, decide, kinds, opened, outcome_of, rig
from test_a_person_restarts_a_module_that_ended_without_a_merge import _layer, _reject
from test_a_person_s_restart_may_re_plan_its_module_once import (
    BRIEF_SHA256,
    MODEL,
    Endpoint,
    _made,
    _refused,
    _rejected,
    _replan,
    _restart,
    _store,
)
from test_a_replanned_restart_is_bound_and_priced import SessionEndpoint

from physgate.evaluation.observe import cost, sequence, variance
from physgate.evaluation.observe.calls import run_calls, stream_seals
from physgate.evaluation.observe.manifest import manifest_id_of
from physgate.evaluation.observe.trace import read_traces
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.budget import REPAIR_BUDGET
from physgate.orchestrator.design_rounds import decomposition_streams
from physgate.orchestrator.events import RestartReplanned, SubtaskRestarted, read_events
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import load_run_config
from physgate.orchestrator.stop_signals import REPLAN_CALL_PREFIX


def _one_round(
    run_dir: Path, *, session: str, plan: bytes, reviewed: Any, spent: Any, **kw: Any
) -> Any:  # noqa: ANN401 - the round's proposals
    """Round 1 as the rig journals it, naming the brief the re-plan is given."""
    return rounds(run_dir, [(session, plan, reviewed, spent)], brief_sha256=BRIEF_SHA256, **kw)


def _held_rig(run_dir: Path, review: str | None, **kw: Any) -> Rig:
    """A run that acts, its plan's review ``review`` (``None``: no verdict), held on its item."""
    the_rig = rig(run_dir, **kw)
    # The run's brief is the one the re-plan is given: its round journal names that brief too.
    the_rig.config_overrides["brief_sha256"] = BRIEF_SHA256
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(plan_hold_rig, "one_round", _one_round)
        loop = outcome_of(lambda: opened(the_rig, review=review))
    assert not isinstance(loop, Exception), loop
    loop.close()
    assert again(the_rig) == "wait"
    assert replay(read_events(run_dir / "events.jsonl")).plan_hold() is not None
    return the_rig


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


# -- the plan's review -------------------------------------------------------------------------


@pytest.mark.parametrize("review", ["fail", None], ids=["failed", "no-verdict"])
def test_no_replan_while_the_plan_s_review_holds_the_run(
    tmp_path: Path, review: str | None
) -> None:
    the_rig = _held_rig(tmp_path / "run", review)
    store, endpoint = _store(the_rig), Endpoint()
    before = _files(the_rig.run_dir)
    for dry_run, sha256 in ((True, None), (False, "0" * 64)):
        with pytest.raises(RunStateError, match="has not run yet"):
            _replan(the_rig, store, endpoint, subtask="s1", dry_run=dry_run, sha256=sha256)
    assert endpoint.sent == []
    assert _files(the_rig.run_dir) == before
    assert not (the_rig.run_dir / "decomposition" / "restart-s1-1").exists()

    # Nor does replay take a re-plan's line in such a run: one made in another run, at its end.
    other = _rejected(tmp_path / "other")
    made = _made(other, _store(other), Endpoint())
    assert made.line is not None
    lines = (the_rig.run_dir / "events.jsonl").read_text().splitlines()
    tokens, line = (json.loads(one) for one in _lines_of(other)[-2:])
    n = len(lines)
    forged = [
        *lines,
        json.dumps(tokens | {"seq": n}),
        json.dumps(line | {"seq": n + 1, "subtask_id": "s1"}),
    ]
    assert "has not run yet" in _refused(tmp_path, forged)


def _lines_of(the_rig: Rig) -> list[str]:
    return (the_rig.run_dir / "events.jsonl").read_text().splitlines()


def test_no_replan_once_a_person_rejected_the_plan(tmp_path: Path) -> None:
    the_rig = _held_rig(tmp_path / "run", "fail")
    decide(the_rig.run_dir, "reject", note="not this plan")
    again(the_rig)
    assert "stage_entered" not in kinds(the_rig.run_dir)
    store, endpoint = _store(the_rig), Endpoint()
    before = _files(the_rig.run_dir)
    with pytest.raises(RunStateError, match="has not run yet"):
        _replan(the_rig, store, endpoint, subtask="s2")
    assert endpoint.sent == [] and _files(the_rig.run_dir) == before


def test_a_module_of_a_released_plan_is_replanned_and_the_plan_is_not_held_again(
    tmp_path: Path,
) -> None:
    # s1 passes; s2 fails each of its attempts, escalates, and a person rejects it.
    reviewer = FakeReviewer(verdicts=["pass", *["fail"] * REPAIR_BUDGET, "pass"])
    the_rig = _held_rig(tmp_path / "run", "fail", reviewer=reviewer)
    decide(the_rig.run_dir, "approve")
    again(the_rig)
    _reject(the_rig.run_dir)
    again(the_rig)
    state = replay(read_events(the_rig.run_dir / "events.jsonl"))
    assert state.subtasks["s2"].status == "rejected" and state.plan_hold() is None
    decided = state.plan_decision()
    assert decided is not None

    store, endpoint = _store(the_rig), Endpoint()
    made = _made(the_rig, store, endpoint)
    assert made.line is not None and made.restart is not None and len(endpoint.sent) == 1
    done = _restart(the_rig, store, dry_run=False, sha256=made.restart.sha256).line
    assert isinstance(done, SubtaskRestarted) and done.replanned == made.line.seq
    assert again(the_rig) == "done"

    events = read_events(the_rig.run_dir / "events.jsonl")
    state = replay(events)
    # The plan's item is held no more, and the person's decision on it is the one it was.
    assert state.plan_hold() is None and state.plan_decision() == decided
    assert state.subtasks[done.successor].status == "done"
    assert len(endpoint.sent) == 1


# -- the readers -------------------------------------------------------------------------------


def test_every_reader_of_the_run_carries_the_replan_s_record(tmp_path: Path) -> None:
    the_rig = _rejected(tmp_path / "run")
    store = _store(the_rig)
    made = _made(the_rig, store, SessionEndpoint())
    line = made.line
    assert line is not None and made.restart is not None
    _restart(the_rig, store, dry_run=False, sha256=made.restart.sha256)
    loop = the_rig.open()
    _layer(loop)
    assert loop.resume().kind == "done"
    loop.close()
    run_dir = the_rig.run_dir
    events = read_events(run_dir / "events.jsonl")
    replay(events)
    own = f"decomposition:{line.session_id}"
    spent = TokenAccount.from_events(events).by_attribution()[own]

    # Cost: the re-plan's call is priced at the decomposition's model, from its own stream, held
    # to its seal; it is no session's and no review's.
    config = load_run_config(run_dir / "run.json")
    assert config.models.decomposition == MODEL
    sheet = cost.load_price_sheet("2026-10-16")
    calls = run_calls(run_dir, [own], seals=stream_seals(events))
    priced = cost.price_events(config, manifest_id_of(run_dir, events), events, sheet, calls=calls)
    (call,) = [c for c in priced.calls if c.attribution == own]
    assert call.model == MODEL and not call.seal_broken
    assert MODEL in {row.model for row in priced.rows}
    assert not any(line.session_id in key for key in priced.review_tokens)

    # The trace counts its tokens among the decomposition's: the rig's opening spent none.
    trace = read_traces(run_dir)
    assert trace.decomposition_tokens == spent
    assert all(s.session_id != line.session_id for s in trace.sessions)

    # Its stream is named among the decomposition's, and is there.
    named = decomposition_streams(events)
    assert f"decomposition/{REPLAN_CALL_PREFIX}s2-1/stdout.jsonl" in named
    assert all((run_dir / place).is_file() for place in named)

    # The variance and sequence readers read the module's attempts: the re-plan is no attempt,
    # and the successor's attempt is its own.
    raw = [json.loads(one) for one in (run_dir / "events.jsonl").read_text().splitlines()]
    successor = next(e for e in events if isinstance(e, SubtaskRestarted)).successor
    order = variance.dispatch_order(raw)
    assert (successor, 1) in order and all(s != line.session_id for s, _ in order)
    assert variance.attempt_ends(raw)[(successor, 1)] == "merged"
    steps = sequence.decisions(raw)
    assert not any(
        step.get("step") == RestartReplanned.model_fields["kind"].default for step in steps
    )
