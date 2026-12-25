"""At level 5 no person reads a re-planned specification, so it may not lose or reword a criterion.

Code compares the numbered acceptance criteria of the answer with those of the specification
issued before, by number and as text, its white space evened out. One that is gone or reads
otherwise refuses the answer: the module's one re-plan is spent, the module restarts under its old
specification, and the rule's line names the criterion. A criterion may be added. At level 4 the
person reads the difference and confirms it, and the answer is taken as before.

Also here, what the re-plan's prompt is told: why the last attempt was refused, by the gate or
another check as well as by a review; and each interface contract as the run branch holds it now.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from loop_fakes import FakeDispatcher, FakeGate, FakeMaterial, FakeReviewer, Rig, plan
from test_a_person_restarts_a_module_that_ended_without_a_merge import ACT, _layer
from test_a_person_s_restart_may_re_plan_its_module_once import (
    BRIEF_SHA256,
    Endpoint,
    ReplanStore,
    _made,
    _rejected,
    _replan,
)
from test_autopilot_restarts_a_module_at_level5_and_stops_cleanly import (
    _command,
    _ended_and_owed,
    _killed,
    _level5,
    _restarts,
    _said,
)

import physgate.orchestrator.replan as replan
from physgate.orchestrator import restart as restart_module
from physgate.orchestrator.autopilot import Ports
from physgate.orchestrator.events import RestartReplanned, read_events
from physgate.orchestrator.exceptions import ReviewUnavailableError
from physgate.orchestrator.replay import replay

HEAD = "Hold the reset line high.\n\n## Acceptance criteria\n\n"
#: The specification issued before: its second criterion runs over two lines and a paragraph, and
#: the sentence below its list belongs to no criterion.
OLD = (
    f"{HEAD}1. The gain is stated with its unit.\n"
    "2. The driver stays below 100 degC\n   at full load.\n\n   Measured at the tab.\n"
    "3. The bus holds 12 V.\n\nEach is judged at 25 degC.\n\n## Notes\n\nNothing more.\n"
)
#: The same criteria with other line breaks, under other words, and one more criterion.
KEPT = (
    "Hold the reset line high through a 10 kOhm pull-up.\n\n## Acceptance criteria\n\n"
    "1.  The gain is stated\n    with its unit.\n"
    "2. The driver stays below 100 degC at full load.\n\n   Measured at\n   the tab.\n\n"
    "3. The bus holds 12 V.\n4. The pull-up is 10 kOhm.\n"
)


@dataclass
class Issued(ReplanStore):
    """The run branch: ``old`` issued for every module, and contracts that change with it."""

    old: str = OLD
    #: Every commit a contract was read at.
    read_at: list[str] = field(default_factory=list)

    def read(self, commit: str, path: str) -> str:
        return self.files.get(commit, {}).get(path, self.old)

    def contracts(self, commit: str) -> dict[str, str]:
        self.read_at.append(commit)
        return {"interfaces/power.bus.json": f"the bus as commit {commit} holds it"}


def _head(rig: Rig) -> str:
    head = replay(read_events(rig.run_dir / "events.jsonl")).run_head
    assert head is not None
    return head


def _ports(rig: Rig, endpoint: Endpoint, store: Issued) -> Ports:
    def store_for(_config: object) -> Issued:
        store.head_at = _head(rig)
        return store

    return Ports(
        store_for=store_for, caller=endpoint.caller, material=lambda _config: FakeMaterial()
    )


def _line(rig: Rig) -> RestartReplanned:
    events = read_events(rig.run_dir / "events.jsonl")
    (line,) = [e for e in events if isinstance(e, RestartReplanned)]
    return line


def _issued(rig: Rig, store: Issued) -> str:
    (restarted,) = _restarts(rig)
    return store.files[restarted.commit][restarted.spec_path]


LOST = [
    pytest.param(KEPT.replace("3. The bus holds 12 V.\n", ""), "3", id="dropped"),
    pytest.param(KEPT.replace("100 degC", "125 degC"), "2", id="a limit raised"),
    pytest.param(KEPT.replace("at full load", "at half load"), "2", id="its second line"),
    pytest.param(KEPT.replace("the tab", "the case"), "2", id="its own paragraph"),
    pytest.param(KEPT.replace("The gain is", "The gain is, where known,"), "1", id="words added"),
    pytest.param(KEPT.replace("The bus", "the bus"), "3", id="one letter's case"),
    pytest.param(
        KEPT.replace("1.  The", "9. The").replace("3. The", "8. The"), "1, 3", id="numbers changed"
    ),
    pytest.param(KEPT + "3. The bus holds 10 V.\n", "3", id="a second text under its number"),
    pytest.param(KEPT.replace("## Acceptance criteria", "## Aims"), "1, 2, 3", id="its heading"),
]


@pytest.mark.parametrize(("answer", "named"), LOST)
def test_at_level5_a_replan_that_drops_or_rewords_a_criterion_is_refused(
    tmp_path: Path, answer: str, named: str
) -> None:
    rig = _level5(tmp_path / "run")
    store = Issued(head_at=_head(rig))
    endpoint = Endpoint(answers=[{"spec": answer}])
    assert _command(rig, tmp_path, _ports(rig, endpoint, store)) == 0

    # Spent, and said why on its own line.
    line = _line(rig)
    assert (line.spec, line.cause) == (None, "answer_refused")
    assert f"criterion {named} of the issued specification" in (line.detail or "")
    assert len(endpoint.sent) == 1
    # The module restarts once under its old specification, and the rule's line says why.
    ((rule, said),) = _said(rig)
    assert rule == "restart_replan" and (line.detail or "none") in said
    assert "restarts under its old specification" in said
    (restarted,) = _restarts(rig)
    assert restarted.replanned is None
    issued = _issued(rig, store)
    assert issued.startswith(OLD)
    # Its successor is not told that a specification it never saw was written.
    assert "is written again" not in issued and "Its specification is unchanged" in issued
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert state.subtasks[restarted.successor].status == "done"


def test_at_level5_a_replan_that_keeps_every_criterion_and_adds_one_is_taken(
    tmp_path: Path,
) -> None:
    rig = _level5(tmp_path / "run")
    store = Issued(head_at=_head(rig))
    endpoint = Endpoint(answers=[{"spec": KEPT}])
    assert _command(rig, tmp_path, _ports(rig, endpoint, store)) == 0
    assert _line(rig).spec == KEPT
    assert _said(rig) == [("restart_replan", "re-planned")]
    assert _issued(rig, store).startswith(KEPT)
    # The model is told the rule it is held to.
    assert "word for word" in endpoint.sent[0]["input"]


LIST = "## Acceptance criteria\n\n"
THERMAL = f"{LIST}1. The gain has a unit.\n\n### Thermal\n\n2. Tj stays below 100 degC.\n"
FENCED = (
    f"{LIST}1. The log reads:\n\n```sh\n# one line a second\n\nlimit 100 degC\n```\n\n"
    "2. The bus holds 12 V.\n"
)
BULLETS = f"{LIST}1. The driver keeps:\n\n- Tj below 100 degC\n- its fault pin low\n"
TABLE = f"{LIST}1. The driver keeps:\n\n| Tj | 100 degC |\n|----|----|\n"
PLAIN = f"{LIST}1. The gain has a unit.\n2. The bus holds 12 V.\n"


@pytest.mark.parametrize(
    ("old", "answer", "lost"),
    [
        pytest.param(THERMAL, THERMAL.replace("100", "150"), ("2",), id="under a sub-heading"),
        pytest.param(THERMAL, THERMAL.split("###")[0], ("2",), id="a sub-heading's, dropped"),
        pytest.param(
            f"{LIST}### Thermal\n\n1. Tj stays below 100 degC.\n",
            f"{LIST}### Thermal\n\n1. Tj stays below 150 degC.\n",
            ("1",),
            id="every one under a sub-heading",
        ),
        pytest.param(
            PLAIN,
            PLAIN.replace("2. The", "\n### Bus\n\n2. The"),
            ("2",),
            id="moved to where a reviewer is not told to count it",
        ),
        pytest.param(
            PLAIN, PLAIN.replace("2. ", "\n## Bus\n\n2. "), ("2",), id="moved out of the section"
        ),
        pytest.param(FENCED, FENCED.replace("12 V", "10 V"), ("2",), id="after a fenced comment"),
        pytest.param(FENCED, FENCED.replace("100", "150"), ("1",), id="inside a fence"),
        pytest.param(FENCED, FENCED.replace("# one", "# no"), ("1",), id="a fenced comment"),
        pytest.param(
            f"```md\n{PLAIN}```\n",
            f"```md\n{PLAIN}```\n".replace("12 V", "10 V"),
            ("2",),
            id="the whole section inside a fence",
        ),
        pytest.param(
            FENCED + "\n## Notes\n\n1. Old.\n",
            FENCED + "\n## Notes\n\n1. New.\n",
            (),
            id="a list of the next section, after a closed fence",
        ),
        pytest.param(BULLETS, BULLETS.replace("100", "150"), ("1",), id="a bullet not indented"),
        pytest.param(BULLETS, BULLETS.replace("pin low", "pin"), ("1",), id="the next bullet"),
        pytest.param(TABLE, TABLE.replace("100", "150"), ("1",), id="a table not indented"),
        pytest.param(PLAIN, PLAIN + "---\n\nMore.\n", (), id="a line drawn under the list"),
        pytest.param(PLAIN, PLAIN + "* * *\n", (), id="another line drawn under it"),
        pytest.param(PLAIN, PLAIN + "---\nat no load\n", ("2",), id="words under a drawn line"),
        pytest.param(THERMAL, THERMAL.replace("###", "####"), (), id="another sub-heading level"),
        pytest.param(
            f"#{LIST}3. The bus holds 12 V.\n\n{THERMAL}",
            f"#{LIST}3. The bus holds 12 V.\n\n{THERMAL}".replace("100", "150"),
            ("2",),
            id="under a sub-heading of a second, higher section",
        ),
    ],
)
def test_a_criterion_is_compared_wherever_its_list_holds_it(
    old: str, answer: str, lost: tuple[str, ...]
) -> None:
    assert replan.lost_criteria(old, old) == ()
    assert replan.lost_criteria(old, answer) == lost


def test_at_level5_a_criterion_under_a_sub_heading_is_kept_too(tmp_path: Path) -> None:
    rig = _level5(tmp_path / "run")
    store = Issued(head_at=_head(rig), old=THERMAL)
    endpoint = Endpoint(answers=[{"spec": THERMAL.replace("100", "150")}])
    assert _command(rig, tmp_path, _ports(rig, endpoint, store)) == 0
    ((_, said),) = _said(rig)
    assert "criterion 2 of the issued specification" in said
    assert _issued(rig, store).startswith(THERMAL)


@pytest.mark.parametrize("answer", [p.values[0] for p in LOST], ids=[p.id for p in LOST])
def test_at_level4_the_person_reads_the_difference_and_the_answer_is_taken(
    tmp_path: Path, answer: str
) -> None:
    rig = _rejected(tmp_path / "run")
    endpoint = Endpoint(answers=[{"spec": answer}])
    made = _made(rig, Issued(head_at=_head(rig)), endpoint)
    assert made.line is not None and made.line.spec == answer
    assert made.restart is not None and made.difference
    assert "word for word" not in endpoint.sent[0]["input"]


def test_an_answer_an_earlier_command_took_is_held_to_the_criteria_before_its_restart(
    tmp_path: Path,
) -> None:
    # A version without the rule wrote the answer's line, and was killed before the restart.
    rig = _level5(tmp_path / "run")
    store = Issued(head_at=_head(rig))
    weaker = KEPT.replace("100 degC", "125 degC")
    first = Endpoint(answers=[{"spec": weaker}])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replan, "lost_criteria", lambda _old, _new: ())
        patch.setattr(restart_module, "restart_role", _killed)
        with pytest.raises(KeyboardInterrupt):
            _command(rig, tmp_path, _ports(rig, first, store))
    assert _line(rig).spec == weaker and _restarts(rig) == []

    second = Endpoint()
    assert _command(rig, tmp_path, _ports(rig, second, store)) == 0
    ((rule, said),) = _said(rig)
    assert rule == "restart_replan" and "criterion 2 of the issued specification" in said
    assert _issued(rig, store).startswith(OLD) and second.sent == []


def test_a_refused_answer_s_module_killed_before_its_restart_is_restarted_with_the_reason(
    tmp_path: Path,
) -> None:
    rig = _level5(tmp_path / "run")
    store = Issued(head_at=_head(rig))
    first = Endpoint(answers=[{"spec": KEPT.replace("100 degC", "125 degC")}])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(restart_module, "restart_role", _killed)
        with pytest.raises(KeyboardInterrupt):
            _command(rig, tmp_path, _ports(rig, first, store))
    assert _line(rig).cause == "answer_refused" and _restarts(rig) == []

    second = Endpoint()
    assert _command(rig, tmp_path, _ports(rig, second, store)) == 0
    ((rule, said),) = _said(rig)
    assert rule == "restart_replan" and "criterion 2 of the issued specification" in said
    assert _issued(rig, store).startswith(OLD) and second.sent == []


def test_a_person_s_own_earlier_answer_is_still_left_for_them_to_confirm(tmp_path: Path) -> None:
    # Taken by a version without the rule. The rule neither uses it nor restarts the module.
    rig = _level5(tmp_path / "run")
    store = Issued(head_at=_head(rig))
    weaker = KEPT.replace("100 degC", "125 degC")
    endpoint = Endpoint(answers=[{"spec": weaker}])
    ports = _ports(rig, endpoint, store)
    _ended_and_owed(rig, tmp_path, ports)
    store.head_at = _head(rig)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replan, "lost_criteria", lambda _old, _new: ())
        _made(rig, store, endpoint)
    assert _line(rig).spec == weaker

    assert _command(rig, tmp_path, ports) == 0
    ((rule, said),) = _said(rig)
    assert rule == "restart_refused" and "made for another change or name" in said
    assert _restarts(rig) == []


def test_the_change_of_a_restart_without_an_answer_is_no_longer_than_the_other() -> None:
    # A specification at its size limit restarts with the one wherever it did with the other.
    from physgate.orchestrator import autopilot

    longest = len(json.dumps(autopilot.RESTART_NOTE))
    assert len(json.dumps(autopilot.UNCHANGED_NOTE)) <= longest


# -- what the re-plan is told --------------------------------------------------------------------

GATE_SAID = "the stall current exceeds the driver's rating"
REVIEW_SAID = "The review's finding: the gain changed silently"


def _blocked(run_dir: Path, *, gate: Sequence[str], reviews: Sequence[str]) -> Rig:
    """s1 merges, then s2 fails its every attempt, by the gate or by its review."""
    run_dir.mkdir(parents=True)
    rig = Rig(
        run_dir,
        gate=FakeGate(verdicts=["pass", *gate]),
        reviewer=FakeReviewer(verdicts=["pass", *reviews]),
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={**ACT, "brief_sha256": BRIEF_SHA256, "autonomy": "level5"},
    )
    loop = rig.open()
    loop.start(plan("s1", "s2"))
    _layer(loop)
    loop.run()
    loop.close()
    return rig


@pytest.mark.parametrize(
    ("gate", "reviews", "told", "untold"),
    [
        pytest.param(["fail"] * 5, [], GATE_SAID, REVIEW_SAID, id="the gate every time"),
        pytest.param(["pass", *["fail"] * 4], ["fail"], GATE_SAID, REVIEW_SAID, id="the gate last"),
        pytest.param([*["fail"] * 4, "pass"], ["fail"], REVIEW_SAID, GATE_SAID, id="a review last"),
    ],
)
def test_a_module_the_gate_blocked_is_replanned_with_the_gate_s_finding(
    tmp_path: Path, gate: list[str], reviews: list[str], told: str, untold: str
) -> None:
    rig = _blocked(tmp_path / "run", gate=gate, reviews=reviews)
    store = Issued(head_at=_head(rig))
    endpoint = Endpoint(answers=[{"spec": KEPT}])
    assert _command(rig, tmp_path, _ports(rig, endpoint, store)) == 0
    prompt = endpoint.sent[0]["input"]
    assert told in prompt and untold not in prompt
    if told == GATE_SAID:
        assert "Attempt 5 was rejected by the physics gate." in prompt
        assert "Failing check: magnitude" in prompt and "Computed value: 3.4 A" in prompt
        assert "Quantity: motor.left stall_current = 3.4 A" in prompt
    else:
        # A review's finding is said once, as code writes it from the verdict.
        assert "was rejected by" not in prompt
        assert "Attempt 5 did not pass its review." in prompt
    assert "is the last" not in prompt


@pytest.mark.parametrize("by_review", [False, True], ids=["the gate", "a review"])
def test_a_finding_of_an_earlier_attempt_is_not_called_the_last_attempt_s(
    tmp_path: Path, by_review: bool
) -> None:
    # Attempt 5 passes the gate, and its review gives no verdict each time it is asked.
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True)
    none = {
        n: ReviewUnavailableError("no verdict", cause="invalid_verdict")
        for n in (range(6, 12) if by_review else range(2, 8))
    }
    rig = Rig(
        run_dir,
        gate=FakeGate(verdicts=["pass", *([] if by_review else ["fail"] * 4)]),
        reviewer=FakeReviewer(
            verdicts=["pass", *(["fail"] * 4 if by_review else [])], unavailable=none
        ),
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={**ACT, "brief_sha256": BRIEF_SHA256, "autonomy": "level5"},
    )
    loop = rig.open()
    loop.start(plan("s1", "s2"))
    _layer(loop)
    loop.run()
    loop.close()
    attempts = replay(read_events(run_dir / "events.jsonl")).subtasks["s2"].attempts
    assert [a.number for a in attempts] == [1, 2, 3, 4, 5]
    assert attempts[-1].rejected is None and attempts[-1].review is None

    endpoint = Endpoint(answers=[{"spec": KEPT}])
    _command(rig, tmp_path, _ports(rig, endpoint, Issued(head_at=_head(rig))))
    prompt = endpoint.sent[0]["input"]
    said = "did not pass its review" if by_review else "was rejected by the physics gate"
    assert f"Attempt 4 {said}." in prompt
    assert "Attempt 5 is the last: no check rejected it, and no review gave a verdict" in prompt
    assert "last attempt" not in prompt


def test_a_module_review_s_criterion_is_named_as_the_module_specification_s(
    tmp_path: Path,
) -> None:
    from physgate.orchestrator import decompose
    from physgate.orchestrator.protocols import CriterionVerdict, ReviewResult

    result = ReviewResult(
        verdict="fail",
        finding="the gain changed silently",
        reviewer_model="claude-opus-5-5",
        session_id="rev-1",
        usage=(),
        criteria=(CriterionVerdict(criterion="1", result="unmet", evidence="no unit"),),
    )
    of_plan = decompose.replan_findings(result).text
    assert "The brief's criterion 1 is unmet: no unit" in of_plan
    of_module = decompose.replan_findings(result, of="module specification").text
    assert "The module specification's criterion 1 is unmet: no unit" in of_module
    assert "brief" not in of_module


def test_a_replan_is_sent_each_contract_as_the_run_branch_holds_it_now(tmp_path: Path) -> None:
    # The modules merged since the specification was issued moved the branch, and the contracts.
    rig = _rejected(tmp_path / "run")
    store, material = Issued(head_at=_head(rig)), FakeMaterial()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replan, "issued_at", lambda *_a: "f" * 40)
        _replan(rig, store, Endpoint(), material=material)
    assert store.read_at == [_head(rig)]
    assert f"the bus as commit {_head(rig)} holds it" in material.shown[-1]
