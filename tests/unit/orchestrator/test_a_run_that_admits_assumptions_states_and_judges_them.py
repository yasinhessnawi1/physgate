"""A run that admits assumptions states each one, has its reviewer judge it, and lists what it kept.

Driven through the loop over its fakes:

- every role session is told the rule, its first attempt's too, after whatever else it is told;
- a review that finds a gap a defensible value closes rejects in place of blocking, and the next
  attempt is told to state an assumption for it, in place of being told not to supply it;
- the attempt that states one has a line per assumption after its accepted change check, and its
  reviewer is handed exactly those;
- a review that rejects a stated assumption rejects the attempt, quoting why, and a corrected one
  merges;
- an assumption over a value the decomposition gave is refused before the gate, and spends the
  attempt;
- a gap with no defensible value still blocks and goes to a person, spending nothing;
- the log replays, and what a person reads at the end is each assumption a merged attempt stated
  and its review accepted.

Where the run admits none, the same review blocks as it always did: the records of such runs are
held byte for byte to the ones written before the switch existed, in their own test.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from loop_fakes import FakeGraph, FakeReviewer, Rig, plan, usage
from orch_helpers import CLEAN_HARNESS

from physgate.orchestrator import assumptions as assumed
from physgate.orchestrator.events import (
    AssumptionStated,
    AttemptRejected,
    ProposalsChecked,
    Resumed,
    ReviewRan,
    parse_events,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError
from physgate.orchestrator.protocols import (
    Artefact,
    AssumptionVerdict,
    ItemVerdict,
    MessageUsage,
    ReviewResult,
    SpecDefect,
)
from physgate.orchestrator.record import DecompositionSummary
from physgate.orchestrator.replay import replay

NODE = "electrical.home_switch"
NAME = "contact_current_rating"
ID = f"{NODE}:{NAME}"
RECORD = {
    "basis": "conservative_bound",
    "reason": "the circuit draws 2 mA at 5 V, far below any snap-action switch's rating",
    "affects": ["ES-1"],
}
SOURCED = {
    "basis": "source",
    "reason": "the part family's datasheet rates its contacts at 0.1 A at 30 V DC",
    "affects": ["ES-1"],
}


def _payload(record: dict[str, Any] = RECORD, value: float = 0.1) -> dict[str, Any]:
    quantity = {
        "value": value,
        "unit": "A",
        "source": "assumed, not given",
        "written_by": "electrical",
        "assumed": record,
    }
    return {
        "id": NODE,
        "kind": "component",
        "domain": "electrical",
        "owner_role": "electrical",
        "quantities": {NAME: quantity},
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "sha256:" + "0" * 64,
        "updated": "2026-12-10T00:00:00Z",
    }


@dataclass
class AssumingGraph(FakeGraph):
    """A graph whose attempts propose the nodes a test scripts, in the order attempts commit."""

    script: list[list[dict[str, Any]]] = field(default_factory=list)
    commits: list[str] = field(default_factory=list)
    written: list[dict[str, Any]] = field(default_factory=list)

    def proposals(self, subtask_id: str, attempt_commit: str, role: str) -> list[dict[str, Any]]:
        if attempt_commit not in self.commits:
            self.commits.append(attempt_commit)
        n = self.commits.index(attempt_commit)
        return [json.loads(json.dumps(p)) for p in (self.script[n] if n < len(self.script) else [])]

    def write(self, payload: dict[str, Any], role: str) -> int:
        self.written.append(payload)
        return len(super().records_after(0)) + len(self.written)

    def records_after(self, revision: int) -> list[Any]:
        base = super().records_after(0)
        mine = [
            SimpleNamespace(rev=len(base) + n, op="write", node_id=p["id"], payload=p)
            for n, p in enumerate(self.written, start=1)
        ]
        return [line for line in base + mine if line.rev > revision]


@dataclass
class JudgingReviewer(FakeReviewer):
    """A reviewer whose n-th result is built from the attempt it is handed."""

    judge: dict[int, Callable[[Artefact], ReviewResult]] = field(default_factory=dict)

    def review(self, artefact: Artefact) -> ReviewResult:
        n = len(self.seen) + 1
        if n in self.judge:
            self.seen.append(artefact)
            return self.judge[n](artefact)
        return super().review(artefact)


def _result(
    verdict: str,
    n: int,
    *,
    finding: str,
    failing: str | None = None,
    items: tuple[ItemVerdict, ...] = (),
    defects: tuple[SpecDefect, ...] = (),
    lines: tuple[AssumptionVerdict, ...] = (),
) -> ReviewResult:
    return ReviewResult(
        verdict=verdict,  # type: ignore[arg-type]
        finding=finding,
        reviewer_model="claude-opus-5-5",
        session_id=f"rev-{n}",
        usage=(MessageUsage(message_id=f"r{n}", usage=usage(7)),),
        failing_item=failing,
        items=items,
        spec_defects=defects,
        assumptions=lines,
    )


NOT_EVALUABLE = ItemVerdict(
    item="ES-1",
    section="domain_standards",
    result="not evaluable",
    evidence="the issued specification names the part and no rating",
)
GAP = SpecDefect(
    finding="the switch's contact rating is given nowhere; a conservative bound would do",
    blocking=False,
    item="ES-1",
    resolve="assume",
)
NO_VALUE = SpecDefect(
    finding="the allowed fault current is the person's own threshold",
    blocking=True,
    item="ES-1",
)


def _gap(_: Artefact) -> ReviewResult:
    return _result(
        "fail",
        1,
        finding="the rating is to be assumed",
        failing="ES-1",
        items=(NOT_EVALUABLE,),
        defects=(GAP,),
    )


def _judging(result: str, n: int) -> Callable[[Artefact], ReviewResult]:
    def judge(artefact: Artefact) -> ReviewResult:
        lines = tuple(
            AssumptionVerdict(
                assumption=one.id,
                result=result,  # type: ignore[arg-type]
                reason="no datasheet is named"
                if result == "rejected"
                else "its basis holds for every check it feeds",
            )
            for one in artefact.assumptions
        )
        if result == "rejected":
            return _result(
                "fail", n, finding="an assumption is not defensible", failing=ID, lines=lines
            )
        return _result("pass", n, finding="the rating holds with the assumption", lines=lines)

    return judge


def _run(rig: Rig, run_dir: Path, *, decomposed: int | None = None, **config: object) -> list[Any]:
    rig.config_overrides = {"harness": CLEAN_HARNESS, "assumptions": "on", **config}
    loop = rig.open()
    if decomposed is None:
        loop.start(plan("s1"))
    else:
        # The decomposition's own nodes, up to its head: what the specification gave.
        summary = DecompositionSummary(
            session_id="decomposition",
            model="claude-sonnet-5",
            num_turns=1,
            subtasks=1,
            interface_nodes=("iface.switch",),
            spec_commit="e" * 40,
            head_revision=decomposed,
        )
        loop.record.start(plan("s1"), decomposed=summary)
    loop.run()
    loop.close()
    return read_events(run_dir / "events.jsonl")


def _accepted(events: list[Any]) -> list[tuple[str, float | int]]:
    """What a person reads: the run's own list, as the command builds it."""
    return [(one.id, one.value) for one, _ in assumed.accepted_of(events)]


def test_a_gap_rejects_and_the_next_attempt_states_an_assumption_that_merges(
    tmp_path: Path,
) -> None:
    graph = AssumingGraph(script=[[], [_payload()]])
    reviewer = JudgingReviewer(judge={1: _gap, 2: _judging("accepted", 2)})
    rig = Rig(tmp_path, reviewer=reviewer, diff=graph)
    events = _run(rig, tmp_path)

    told = [request.repair_instruction for request in rig.dispatcher.requests]
    assert told[0] == assumed.RULE, "the first attempt is told the rule too"
    assert told[1] is not None and told[1].endswith(assumed.RULE)
    assert "State an assumption for each" in told[1]
    assert "Do not supply the missing input" not in told[1]

    rejected = [e for e in events if isinstance(e, AttemptRejected)]
    assert [r.finding.source for r in rejected] == ["review"]
    stated = [e for e in events if isinstance(e, AssumptionStated)]
    assert [(e.attempt, e.assumption.id) for e in stated] == [(2, ID)]
    assert [a.id for a in reviewer.seen[1].assumptions] == [ID]
    assert reviewer.seen[0].assumptions == ()
    assert graph.written and graph.written[0]["quantities"][NAME]["assumed"] == RECORD

    state = replay(events)
    assert state.assumptions == "on"
    assert _accepted(events) == [(ID, 0.1)]


def test_a_rejected_assumption_rejects_and_a_corrected_one_is_the_one_kept(
    tmp_path: Path,
) -> None:
    graph = AssumingGraph(script=[[_payload()], [_payload(SOURCED, 0.1)]])
    reviewer = JudgingReviewer(judge={1: _judging("rejected", 1), 2: _judging("accepted", 2)})
    rig = Rig(tmp_path, reviewer=reviewer, diff=graph)
    events = _run(rig, tmp_path)

    (rejected,) = [e for e in events if isinstance(e, AttemptRejected)]
    assert rejected.finding.failing_check == ID
    assert f"rejected a stated assumption: {ID}: no datasheet is named" in rejected.finding.text
    reviews = [e for e in events if isinstance(e, ReviewRan)]
    assert [r.result.verdict for r in reviews] == ["fail", "pass"]
    (kept,) = assumed.accepted_of(events)
    assert kept[0].assumed.basis == "source"


def test_an_assumption_over_a_value_the_decomposition_gave_is_refused_before_the_gate(
    tmp_path: Path,
) -> None:
    given = _payload()
    given["quantities"][NAME] = {
        "value": 0.1,
        "unit": "A",
        "source": "brief",
        "written_by": "electrical",
    }
    interface = {
        **_payload(),
        "id": "iface.switch",
        "kind": "interface",
        "quantities": {"supply_voltage": {**given["quantities"][NAME], "unit": "V", "value": 5}},
    }
    graph = AssumingGraph(script=[[_payload()], []], before=[given, interface])
    reviewer = JudgingReviewer()
    rig = Rig(tmp_path, reviewer=reviewer, diff=graph)
    events = _run(rig, tmp_path, decomposed=2)

    checks = [e for e in events if isinstance(e, ProposalsChecked)]
    assert checks[0].refused_by == "assumption" and checks[0].subject == NODE
    assert "already holds" in (checks[0].reason or "")
    assert checks[1].refused_by is None
    (rejected,) = [e for e in events if isinstance(e, AttemptRejected)]
    assert rejected.finding.source == "assumption"
    assert len(reviewer.seen) == 1, "the refused attempt was never reviewed"
    assert not [e for e in events if isinstance(e, AssumptionStated)]
    replay(events)


def test_a_gap_with_no_defensible_value_still_goes_to_a_person(tmp_path: Path) -> None:
    def blocked(_: Artefact) -> ReviewResult:
        return _result(
            "blocked",
            1,
            finding="the allowed fault current is the person's to set",
            items=(NOT_EVALUABLE,),
            defects=(NO_VALUE,),
        )

    reviewer = JudgingReviewer(judge={1: blocked})
    rig = Rig(tmp_path, reviewer=reviewer, diff=AssumingGraph())
    events = _run(rig, tmp_path)
    assert not [e for e in events if isinstance(e, AttemptRejected)]
    assert len(rig.dispatcher.requests) == 1, "no attempt is spent on a block"
    queue = (tmp_path / "queue.jsonl").read_text()
    assert "fault current" in queue
    replay(events)


def test_a_log_of_a_run_that_admits_none_refuses_a_stated_assumption(tmp_path: Path) -> None:
    graph = AssumingGraph(script=[[], [_payload()]])
    reviewer = JudgingReviewer(judge={1: _gap, 2: _judging("accepted", 2)})
    events = _run(Rig(tmp_path, reviewer=reviewer, diff=graph), tmp_path)
    lines = (tmp_path / "events.jsonl").read_text().splitlines()
    first = json.loads(lines[0])
    assert first["assumptions"] == "on"
    del first["assumptions"]
    off = "\n".join([json.dumps(first), *lines[1:]]) + "\n"
    with pytest.raises(CorruptEventLogError):
        replay(parse_events(off.encode(), log="events.jsonl"))
    assert len(events) == len(lines)


def test_the_command_lists_what_the_run_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from physgate.cli import main

    graph = AssumingGraph(script=[[], [_payload()]])
    reviewer = JudgingReviewer(judge={1: _gap, 2: _judging("accepted", 2)})
    _run(Rig(tmp_path, reviewer=reviewer, diff=graph), tmp_path)
    capsys.readouterr()
    assert main(["assumptions", "--run-dir", str(tmp_path)]) == 0
    (row,) = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert row == {
        "assumption": ID,
        "value": 0.1,
        "unit": "A",
        **RECORD,
        "accepted_because": "its basis holds for every check it feeds",
    }


def test_the_command_prints_nothing_for_a_run_that_admits_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from physgate.cli import main

    rig = Rig(tmp_path)
    rig.config_overrides = {"harness": CLEAN_HARNESS, "assumptions": "off"}
    loop = rig.open()
    loop.start(plan("s1"))
    loop.run()
    loop.close()
    capsys.readouterr()
    assert main(["assumptions", "--run-dir", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


# --- the reviewers of such a run --------------------------------------------------------------


def _setup(tmp: Path, value: str) -> Any:  # noqa: ANN401 - the reviewer setup
    from orch_helpers import make_config
    from test_the_physgate_command_starts_and_decides import _promoted

    from physgate.knowledge.promote import KNOWLEDGE_ROOT
    from physgate.orchestrator.credentials import Credential
    from physgate.orchestrator.run_config import ModelStrings
    from physgate.reviewers.claude import ReviewerSetup

    library = tmp / "harness"
    if not (library / KNOWLEDGE_ROOT).exists():
        for role in ("control", "firmware"):
            _promoted(library, role)
    models = ModelStrings(
        decomposition="claude-sonnet-5",
        roles=dict.fromkeys(("control", "firmware"), "claude-opus-5-5"),
        reviewers=dict.fromkeys(("control", "firmware"), "claude-sonnet-5"),
    )
    config = make_config(models=models, harness=CLEAN_HARNESS, assumptions=value)
    return ReviewerSetup.of_run(
        config,
        review_root=tmp / "rs",
        repo=tmp / "target",
        install_bin=tmp / "install" / "bin" / "physgate",
        binary="/nonexistent/claude",
        base_url=None,
        credential=Credential("api_key", "sk-ant-test-dummy-not-a-credential"),
        library=library,
    )


def test_each_reviewer_of_such_a_run_judges_with_the_rubric_s_assumptions_section(
    tmp_path: Path,
) -> None:
    from physgate.knowledge.promote import KNOWLEDGE_ROOT
    from physgate.reviewers.claude import claude_reviewers
    from physgate.reviewers.rubric import load_rubric, with_assumptions

    on = _setup(tmp_path, "on")
    assert on.assumptions == "on"
    for role, reviewer in claude_reviewers(on).items():
        promoted = load_rubric(tmp_path / "harness" / KNOWLEDGE_ROOT, role)
        assert reviewer.rubric == with_assumptions(promoted)  # type: ignore[attr-defined]
    off = _setup(tmp_path, "off")
    assert off.assumptions == "off"
    for role, reviewer in claude_reviewers(off).items():
        promoted = load_rubric(tmp_path / "harness" / KNOWLEDGE_ROOT, role)
        assert reviewer.rubric == promoted  # type: ignore[attr-defined]


# --- a process killed between the change check and the stated lines ----------------------------


@dataclass
class DyingMaterial:
    """Kills the process the first time it is shown an assumption's words."""

    shown: list[str] = field(default_factory=list)
    killed: bool = False

    def seen(self, text: str) -> None:
        self.shown.append(text)
        if not self.killed and "snap-action" in text:
            from loop_fakes import KilledError

            self.killed = True
            raise KilledError
        return None


def _die(mode: object) -> Any:  # noqa: ANN401 - never returns
    from loop_fakes import KilledError

    raise KilledError


@pytest.mark.parametrize("where", ["before_the_lines", "after_the_lines"])
def test_a_resume_after_a_kill_states_every_assumption_again_and_the_review_judges_all(
    tmp_path: Path, where: str
) -> None:
    from loop_fakes import FakeGate, KilledError

    two = _payload()
    two["quantities"]["bounce_time"] = {
        "value": 5,
        "unit": "ms",
        "source": "assumed, not given",
        "written_by": "electrical",
        "assumed": {
            "basis": "deferred_measurement",
            "reason": "the switch's bounce is not given; 5 ms is long for a snap-action part",
            "acceptance_test": "scope the switch's bounce at integration",
            "affects": ["ES-2"],
        },
    }
    graph = AssumingGraph(script=[[two]])
    reviewer = JudgingReviewer(judge={1: _judging("accepted", 1)})
    rig = Rig(tmp_path, reviewer=reviewer, diff=graph)
    if where == "before_the_lines":
        rig.material = DyingMaterial()  # type: ignore[assignment]
    else:
        rig.gate = FakeGate(results={1: _die})
    rig.config_overrides = {"harness": CLEAN_HARNESS, "assumptions": "on"}
    loop = rig.open()
    loop.start(plan("s1"))
    with pytest.raises(KilledError):
        loop.run()
    loop.close()
    killed = read_events(tmp_path / "events.jsonl")
    lines = [e for e in killed if isinstance(e, AssumptionStated)]
    assert len(lines) == (0 if where == "before_the_lines" else 2)
    again = rig.open()
    again.resume()
    again.close()
    events = read_events(tmp_path / "events.jsonl")
    (resumed,) = [e for e in events if isinstance(e, Resumed)]
    stated = [
        e.assumption.id for e in events if isinstance(e, AssumptionStated) and e.seq > resumed.seq
    ]
    assert stated == [f"{NODE}:bounce_time", ID]
    assert [a.id for a in reviewer.seen[-1].assumptions] == stated
    replay(events)
    assert [one.id for one, _ in assumed.accepted_of(events)] == stated
