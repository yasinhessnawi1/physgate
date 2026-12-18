"""At level 5 the plan's reviewer may not block either, and each refused ``blocked`` is a rule line.

The design reviewer of a run at level 5 is given its promoted rubric with the level 5 section set
before its first required section, as every role reviewer is: a missing input is assumed at a
defensible value and judged. A review that gave ``blocked`` and had it refused for its form (and
was asked again) is the rule's application: a ``blocked_refused`` line on the run's record,
before the review's own line, whether the review then gave a verdict or none. At level 4 the
design rubric is its own and no such line is written.
"""

from __future__ import annotations

from pathlib import Path

from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan, usage
from orch_helpers import make_config

from physgate.orchestrator.events import ReviewRan, ReviewUnavailable, RuleApplied, read_events
from physgate.orchestrator.exceptions import ReviewUnavailableError
from physgate.orchestrator.protocols import MessageUsage, ReviewResult
from physgate.orchestrator.run_config import ModelStrings
from physgate.oslayer.probe import Present
from physgate.reviewers.claude import ReviewerSetup, design_reviewer
from physgate.reviewers.rubric import LEVEL5_SECTION, load_rubric

REPO = Path(__file__).resolve().parents[3]
PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")
MODELS = ModelStrings(
    decomposition="claude-sonnet-5",
    roles={"electrical": "claude-sonnet-5"},
    reviewers={"electrical": "claude-opus-5-5", "design": "claude-opus-5-5"},
)


def _plan_rubric(tmp_path: Path, autonomy: str) -> str:
    from physgate.orchestrator.credentials import Credential

    level5 = {"autonomy": autonomy, "queue_decisions": "act", "os_layer": PRESENT}
    extra = level5 if autonomy == "level5" else {}
    config = make_config(models=MODELS, design_review="on", **extra)
    setup = ReviewerSetup.of_run(
        config,
        review_root=tmp_path / "rs",
        repo=tmp_path / "repo",
        install_bin=tmp_path / "install" / "bin" / "x",
        binary="/nonexistent/claude",
        base_url=None,
        credential=Credential(mode="api_key", secret="not-a-key"),
        library=REPO,
    )
    built = design_reviewer(setup, config)
    assert built is not None
    return built._rubric.text  # noqa: SLF001 - the rubric it was given


def test_the_plan_reviewer_at_level5_is_told_it_may_not_block(tmp_path: Path) -> None:
    own = load_rubric(REPO / "knowledge", "design").text
    given = _plan_rubric(tmp_path, "level5")
    assert LEVEL5_SECTION in given
    assert given.replace(LEVEL5_SECTION, "") == own
    assert _plan_rubric(tmp_path / "four", "level4") == own


def _refused(n: int) -> ReviewResult:
    return ReviewResult(
        verdict="pass",
        finding="the change is sound",
        reviewer_model="claude-opus-5-5",
        session_id=f"rev-{n}",
        usage=(MessageUsage(message_id=f"r{n}", usage=usage(7)),),
        blocked_refused=2,
    )


def _run(tmp_path: Path, reviewer: FakeReviewer, *, level5: bool) -> list[object]:
    overrides: dict[str, object] = {"os_layer": PRESENT}
    if level5:
        overrides |= {"autonomy": "level5", "queue_decisions": "act"}
    rig = Rig(
        tmp_path,
        reviewer=reviewer,
        dispatcher=FakeDispatcher(trajectories=tmp_path / "sessions"),
        config_overrides=overrides,
    )
    loop = rig.open()
    loop.start(plan("s1"))
    from sizing_restart_rig import layer

    layer(loop)
    loop.run()
    loop.close()
    return list(read_events(tmp_path / "events.jsonl"))


def test_a_refused_blocked_verdict_is_a_rule_line_before_the_review_s_line(
    tmp_path: Path,
) -> None:
    events = _run(tmp_path, FakeReviewer(results={1: _refused(1)}), level5=True)
    kinds = [e.kind for e in events]  # type: ignore[attr-defined]
    (rule,) = [e for e in events if isinstance(e, RuleApplied)]
    assert rule.rule == "blocked_refused" and rule.subtask_id == "s1"
    assert "gave blocked 2 times" in rule.detail
    review = next(n for n, e in enumerate(events) if isinstance(e, ReviewRan))
    assert kinds.index("rule_applied") == review - 1
    (ran,) = [e for e in events if isinstance(e, ReviewRan)]
    assert ran.result.blocked_refused == 2


def test_a_review_that_ended_with_no_verdict_after_refusals_is_a_rule_line_too(
    tmp_path: Path,
) -> None:
    none = ReviewUnavailableError(
        "this run is at level 5: blocked is not a verdict here",
        cause="invalid_verdict",
        session_id="rev-1",
        reviewer_model="claude-opus-5-5",
        blocked_refused=4,
    )
    events = _run(tmp_path, FakeReviewer(unavailable={1: none}), level5=True)
    rules = [e for e in events if isinstance(e, RuleApplied) and e.rule == "blocked_refused"]
    assert len(rules) == 1 and "4 times" in rules[0].detail
    first = next(n for n, e in enumerate(events) if isinstance(e, ReviewUnavailable))
    assert events.index(rules[0]) < first


def test_a_review_with_no_refusal_writes_no_rule_and_keeps_its_bytes(tmp_path: Path) -> None:
    events = _run(tmp_path, FakeReviewer(), level5=True)
    assert not any(isinstance(e, RuleApplied) and e.rule == "blocked_refused" for e in events)
    (ran,) = [e for e in events if isinstance(e, ReviewRan)]
    assert "blocked_refused" not in ran.model_dump_json()


def test_the_plan_s_refused_blocked_verdict_is_a_rule_line_after_its_review(
    tmp_path: Path,
) -> None:
    from design_review_rig import kinds, lines, reviewed, started
    from design_review_rig import result as plan_result

    from physgate.orchestrator.events import read_events
    from physgate.orchestrator.replay import replay

    def refused(run_dir: Path) -> object:
        return reviewed(
            run_dir, result=plan_result("pass").model_copy(update={"blocked_refused": 1})
        )

    level5 = {"autonomy": "level5", "queue_decisions": "act", "os_layer": PRESENT}
    run_dir = started(tmp_path / "five", "on", review=refused, **level5)
    order = kinds(run_dir)
    at = order.index("design_review_ran")
    assert order[at + 1] == "rule_applied"
    rule = lines(run_dir)[at + 1]
    assert rule["rule"] == "blocked_refused" and "the plan gave blocked once" in rule["detail"]
    replay(read_events(run_dir / "events.jsonl"))
    # At level 4 the count is kept on the review's line, and no rule is written.
    run_dir = started(tmp_path / "four", "on", review=refused)
    assert "rule_applied" not in kinds(run_dir)
