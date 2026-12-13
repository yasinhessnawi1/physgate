"""A restart in a run that admits assumptions keeps each stated assumption with its attempt.

A plain restart and a re-plan restart, in a run with ``assumptions: on``: the module's stated
assumptions and their reviews' lines stay with the subtask and attempt that stated them, across
the restart; the successor's attempts state and are judged on their own; and of the
predecessor's assumptions only what the code carries reaches the successor:

- one its reviewer rejected may not be stated again by the successor (``restart_rules``), and is
  sent to a re-plan's call by the record's fields;
- one the successor writes plain is shown to the successor's reviewer as returned plain, as an
  earlier attempt's of the same subtask is;
- one its reviewer accepted is carried nowhere: the successor's review judges it again, the
  re-plan is not told of it, and what a person reads as kept (``physgate assumptions``) names the
  successor's review and no other.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan
from orch_helpers import CLEAN_HARNESS
from test_a_person_restarts_a_module_that_ended_without_a_merge import ACT, _layer, _reject
from test_a_person_s_restart_may_re_plan_its_module_once import (
    ANSWER,
    BRIEF_SHA256,
    Endpoint,
    _replan,
    _restart,
    _store,
)
from test_a_run_that_admits_assumptions_states_and_judges_them import (
    ID,
    NAME,
    SOURCED,
    AssumingGraph,
    _graph,
    _payload,
    _result,
)

from physgate.orchestrator import assumptions as assumed
from physgate.orchestrator.events import (
    AssumptionStated,
    DecisionsSealed,
    ProposalsChecked,
    RestartReplanned,
    ReviewRan,
    SubtaskRestarted,
    read_events,
)
from physgate.orchestrator.protocols import Artefact, AssumptionVerdict, ReviewResult
from physgate.orchestrator.replay import replay

#: Each reason the reviewer gives, by the subtask it judges, so a line names whose review it is.
REASONS = {"s2": "the predecessor's review", "successor": "the successor's own review"}


@dataclass
class ModuleGraph(AssumingGraph):
    """A graph of s0, which assumes nothing, s2 and s2's successor.

    s2 states the unsourced value every attempt; its successor states it first and the sourced
    one after, unless ``same`` has it state the unsourced value throughout.
    """

    same: bool = False
    #: The successor writes the value plain, from a datasheet, at its every attempt.
    plain: bool = False
    by: dict[str, list[str]] = field(default_factory=dict)

    def proposals(self, subtask_id: str, attempt_commit: str, role: str) -> list[dict[str, Any]]:
        own = self.by.setdefault(subtask_id, [])
        if attempt_commit not in own:
            own.append(attempt_commit)
        if subtask_id == "s0":
            return []
        if subtask_id == "s2" or self.same or own.index(attempt_commit) == 0:
            if subtask_id != "s2" and self.plain:
                written = _payload()
                written["quantities"][NAME] = {
                    "value": 0.1,
                    "unit": "A",
                    "source": "datasheet",
                    "written_by": "electrical",
                }
                return [written]
            return [_payload()]
        return [_payload(SOURCED, 0.1)]


@dataclass
class ModuleReviewer(FakeReviewer):
    """A reviewer that passes s0, fails s2 and passes s2's successor.

    s2's assumptions are judged ``on_s2``; the successor's accepted. Each line's reason says
    whose review it is.
    """

    on_s2: str = "rejected"

    def review(self, artefact: Artefact) -> ReviewResult:
        self.seen.append(artefact)
        n = len(self.seen)
        if artefact.subtask_id == "s0":
            return _result("pass", n, finding="the change is sound")
        own = artefact.subtask_id == "s2"
        lines = tuple(
            AssumptionVerdict(
                assumption=one.id,
                classed_as="input",
                result=self.on_s2 if own else "accepted",  # type: ignore[arg-type]
                reason=REASONS["s2" if own else "successor"],
            )
            for one in artefact.assumptions
        )
        if own:
            return _result("fail", n, finding="the gain changed silently", lines=lines)
        return _result("pass", n, finding="the change is sound", lines=lines)


def _ended(run_dir: Path, graph: ModuleGraph, reviewer: ModuleReviewer) -> Rig:
    """s0 merges; s2 ends rejected by a person, in a run that admits assumptions."""
    run_dir.mkdir(parents=True)
    rig = Rig(
        run_dir,
        reviewer=reviewer,
        diff=graph,
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={
            **ACT,
            "harness": CLEAN_HARNESS,
            "assumptions": "on",
            "brief_sha256": BRIEF_SHA256,
        },
    )
    loop = rig.open()
    loop.start(plan("s0", "s2"))
    _layer(loop)
    loop.run()
    loop.close()
    _reject(run_dir)
    loop = rig.open()
    _layer(loop)
    loop.resume()
    assert loop.state.subtasks["s2"].status == "rejected"
    loop.close()
    return rig


def _restarted(rig: Rig, replanned: bool) -> tuple[SubtaskRestarted, Endpoint]:
    """The restart of s2, plain or on a re-plan, and the endpoint its call (if any) went to."""
    store, endpoint = _store(rig), Endpoint()
    if replanned:
        shown = _replan(rig, store, endpoint)
        made = _replan(rig, store, endpoint, dry_run=False, sha256=shown.bound.sha256)
        assert made.restart is not None and len(endpoint.sent) == 1
        done = _restart(rig, store, dry_run=False, sha256=made.restart.sha256).line
    else:
        proposal = _restart(rig, store, replan=False).proposal
        done = _restart(rig, store, replan=False, dry_run=False, sha256=proposal.sha256).line
    assert isinstance(done, SubtaskRestarted)
    assert (done.replanned is not None) == replanned
    return done, endpoint


def _stated(events: list[Any], subtask_id: str) -> list[tuple[int, str, str]]:
    """Each assumption ``subtask_id``'s attempts stated: attempt, id and basis, in log order."""
    return [
        (e.attempt, e.assumption.id, e.assumption.assumed.basis)
        for e in events
        if isinstance(e, AssumptionStated) and e.subtask_id == subtask_id
    ]


def _judged(events: list[Any], subtask_id: str) -> list[tuple[int, str, str, str]]:
    """Each line ``subtask_id``'s reviews wrote on an assumption: attempt, id, result, reason."""
    return [
        (e.attempt, line.assumption, line.result, line.reason)
        for e in events
        if isinstance(e, ReviewRan) and e.subtask_id == subtask_id
        for line in e.result.assumptions
    ]


@pytest.mark.parametrize("replanned", [False, True], ids=["plain", "replan"])
def test_a_rejected_assumption_stays_the_predecessor_s_and_is_refused_to_its_successor(
    tmp_path: Path, replanned: bool
) -> None:
    graph, reviewer = ModuleGraph(), ModuleReviewer(on_s2="rejected")
    rig = _ended(tmp_path / "run", graph, reviewer)
    before = read_events(rig.run_dir / "events.jsonl")
    predecessor = (_stated(before, "s2"), _judged(before, "s2"))
    assert predecessor[1] and {r for _, _, r, _ in predecessor[1]} == {"rejected"}

    restart, endpoint = _restarted(rig, replanned)
    if replanned:
        # The call is told the rejected assumption by the record's fields, and nothing else of
        # what the module assumed.
        prompt = endpoint.sent[0]["input"]
        assert "Each assumption a review of this module rejected" in prompt
        assert f"{ID} = 0.1 A (basis: conservative_bound)" in prompt
        assert REASONS["s2"] not in prompt

    loop = rig.open()
    _layer(loop)
    loop.resume()
    successor = loop.state.subtasks[restart.successor]
    assert successor.status == "done"
    assert successor.predecessor == "s2"
    loop.close()
    events = read_events(rig.run_dir / "events.jsonl")
    replay(events)

    # The predecessor's lines are as they were: the restart rewrote none of them.
    assert (_stated(events, "s2"), _judged(events, "s2")) == predecessor
    # The successor's first attempt restates the rejected value and is refused by code before
    # its reviewer; its second states the sourced one, judged by its own review.
    checks = [
        c for c in events if isinstance(c, ProposalsChecked) and c.subtask_id == restart.successor
    ]
    assert [c.refused_by for c in checks] == ["assumption", None]
    assert _stated(events, restart.successor) == [(2, ID, "source")]
    assert _judged(events, restart.successor) == [(2, ID, "accepted", REASONS["successor"])]
    # Its reviewer is handed its own attempt's assumption alone.
    (handed,) = [a for a in reviewer.seen if a.subtask_id == restart.successor]
    assert [(one.id, one.assumed.basis) for one in handed.assumptions] == [(ID, "source")]
    # What a person reads as kept is the successor's value, under the successor's review.
    (kept,) = assumed.kept(_graph(graph), events)
    assert (kept.assumption.assumed.basis, kept.how, kept.reason) == (
        "source",
        "accepted",
        REASONS["successor"],
    )
    # Every decisions seal of the successor is its own, numbered from its first attempt.
    sealed = [(d.subtask_id, d.attempt) for d in events if isinstance(d, DecisionsSealed)]
    assert [a for s, a in sealed if s == restart.successor] == [1, 2]
    assert replanned == any(isinstance(e, RestartReplanned) for e in events)


@pytest.mark.parametrize("replanned", [False, True], ids=["plain", "replan"])
def test_an_assumption_the_predecessor_s_review_accepted_is_judged_again_by_the_successor_s(
    tmp_path: Path, replanned: bool
) -> None:
    graph, reviewer = ModuleGraph(same=True), ModuleReviewer(on_s2="accepted")
    rig = _ended(tmp_path / "run", graph, reviewer)
    before = read_events(rig.run_dir / "events.jsonl")
    predecessor = (_stated(before, "s2"), _judged(before, "s2"))
    assert predecessor[1] and {r for _, _, r, _ in predecessor[1]} == {"accepted"}
    # Nothing merged of s2's: no assumed value is kept yet.
    assert assumed.kept(_graph(graph), before) == []

    restart, endpoint = _restarted(rig, replanned)
    if replanned:
        # An accepted assumption is no rejected one: the call is not told of it.
        prompt = endpoint.sent[0]["input"]
        assert "Each assumption a review of this module rejected" not in prompt
        assert ID not in prompt.split(ANSWER)[0].split("The person's change:")[-1]

    loop = rig.open()
    _layer(loop)
    loop.resume()
    assert loop.state.subtasks[restart.successor].status == "done"
    loop.close()
    events = read_events(rig.run_dir / "events.jsonl")
    replay(events)

    assert (_stated(events, "s2"), _judged(events, "s2")) == predecessor
    # The successor states the same value; no code refuses it, and its own review judges it.
    checks = [
        c for c in events if isinstance(c, ProposalsChecked) and c.subtask_id == restart.successor
    ]
    assert [c.refused_by for c in checks] == [None]
    assert _stated(events, restart.successor) == [(1, ID, "conservative_bound")]
    assert _judged(events, restart.successor) == [(1, ID, "accepted", REASONS["successor"])]
    # Kept under the successor's review, never the predecessor's acceptance.
    (kept,) = assumed.kept(_graph(graph), events)
    assert (kept.how, kept.reason) == ("accepted", REASONS["successor"])


@pytest.mark.parametrize("replanned", [False, True], ids=["plain", "replan"])
def test_the_successor_s_reviewer_is_shown_a_value_its_predecessor_assumed_and_it_writes_plain(
    tmp_path: Path, replanned: bool
) -> None:
    # The successor is the same module: a value the predecessor assumed, and the successor writes
    # with no record, is shown to its reviewer as one an earlier attempt assumed.
    graph, reviewer = ModuleGraph(plain=True), ModuleReviewer(on_s2="rejected")
    rig = _ended(tmp_path / "run", graph, reviewer)
    restart, _ = _restarted(rig, replanned)
    loop = rig.open()
    _layer(loop)
    loop.resume()
    assert loop.state.subtasks[restart.successor].status == "done"
    loop.close()
    events = read_events(rig.run_dir / "events.jsonl")
    replay(events)
    (handed,) = [a for a in reviewer.seen if a.subtask_id == restart.successor]
    assert handed.assumptions == ()
    assert [(r.id, r.classed_as) for r in handed.returned_plain] == [(ID, "input")]
    assert _stated(events, restart.successor) == []
