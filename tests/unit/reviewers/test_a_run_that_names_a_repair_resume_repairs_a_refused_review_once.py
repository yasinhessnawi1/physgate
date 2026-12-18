"""A run that names ``review_repair_resumes`` repairs a refused review once; another, never.

A product review once answered a sound reject whose one assumption reason was longer than the
record holds; the check after the session refused the answer, and with no repair resume the review
was unavailable and every finding lost. A run's reviewers are built from its configuration
(``ReviewerSetup.of_run``). Where the run names ``review_repair_resumes: 1``, a review whose
verdict the check refused is resumed once, the same session told the check's own reason, and the
answer it gives then is judged whole and afresh, as the first was: the verdict is read only from
that validated answer, and a second refusal is no verdict. Where the run names none, nothing is
resumed and the review ends as it always did, its line recorded as before. The session is stood
in for: what each invocation answers is scripted.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ORCHESTRATOR_TESTS = Path(__file__).resolve().parents[1] / "orchestrator"
if str(ORCHESTRATOR_TESTS) not in sys.path:
    sys.path.insert(0, str(ORCHESTRATOR_TESTS))

from design_review_rig import outcome_of  # noqa: E402
from orch_helpers import make_config  # noqa: E402
from test_the_reviewer_judges_an_unissued_revision_by_the_one_line_contract import (  # noqa: E402
    REPO,
    ROLE,
    VERSION,
    _answer,
)

import physgate.reviewers.claude as claude  # noqa: E402
from physgate.orchestrator.credentials import Credential  # noqa: E402
from physgate.orchestrator.dispatch import Installed  # noqa: E402
from physgate.orchestrator.exceptions import ReviewUnavailableError  # noqa: E402
from physgate.orchestrator.protocols import ReviewResult  # noqa: E402
from physgate.orchestrator.run_config import RunConfig  # noqa: E402
from physgate.reviewers.claude import ClaudeReviewer, ReviewerSetup  # noqa: E402
from physgate.reviewers.contract import WRAPPER  # noqa: E402
from physgate.reviewers.rubric import load_rubric  # noqa: E402
from physgate.state.schema import ASSUMPTION_TEXT_MAX  # noqa: E402

#: The reviewer model ``make_config`` pins for the role.
REVIEWER = "claude-opus-5-5"
STATED = ("electrical.home_switch:contact_current_rating",)
#: The length seen: 739 characters, over the record's 500.
SEEN = 739


def _reason(length: int, words: str) -> str:
    return (words * (length // len(words) + 1))[:length]


def _with_line(result: str, reason: str, **change: Any) -> dict[str, Any]:  # noqa: ANN401
    """The unissued revision's clean answer, with one line on the stated assumption."""
    answer = copy.deepcopy(_answer(not_evaluable_item=False))
    answer["assumptions"] = [
        {"assumption": STATED[0], "classed_as": "input", "result": result, "reason": reason}
    ]
    answer.update(change)
    return answer


#: The first answer, as seen: a sound reject whose reason the record cannot hold.
LONG = _with_line(
    "rejected",
    _reason(SEEN, "No datasheet is named for the contact rating, and the bound is not shown. "),
    verdict="reject",
    failing_item=STATED[0],
    finding="the contact rating is assumed without a source",
)
#: What the resumed session answers: the same reject, its reason within the record.
SHORT = _with_line(
    "rejected",
    "No datasheet is named for the switch's contact rating, and no bound is shown to hold.",
    verdict="reject",
    failing_item=STATED[0],
    finding="the switch's contact rating is assumed without a source; name its datasheet",
)


def _config(**fields: Any) -> Any:  # noqa: ANN401 - a configuration, or why there is none
    return outcome_of(lambda: make_config(claude_version=VERSION, assumptions="on", **fields))


def _review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: RunConfig,
    answers: list[dict[str, Any]],
) -> tuple[object, list[dict[str, Any]]]:
    """Review with the reviewer the run's configuration builds, each answer scripted."""
    read = tmp_path / "rs" / "review" / "read"
    read.mkdir(parents=True)
    packet = SimpleNamespace(read_root=str(read), indicators=(), sha256=lambda: "0" * 64)
    spawns: list[dict[str, Any]] = []
    streams: dict[Path, int] = {}

    def spawn(self: object, *args: object, **kwargs: Any) -> tuple[Path, int, bool]:  # noqa: ANN401
        spawns.append(kwargs)
        path = tmp_path / f"stream-{len(spawns)}.jsonl"
        path.write_text("")
        streams[path] = len(spawns) - 1
        return path, 0, False

    def captured(path: Path, data: bytes | None = None) -> object:
        result = {"type": "result", "structured_output": {WRAPPER: answers[streams[path]]}}
        return SimpleNamespace(result=result, usage=(), answered={REVIEWER}, tampered=None)

    monkeypatch.setattr(claude, "binary_version", lambda binary: VERSION)
    monkeypatch.setattr(claude, "review_dir", lambda root, sid: tmp_path / "rs" / "review")
    monkeypatch.setattr(ClaudeReviewer, "_prepare", lambda self, review, a, sid: packet)
    # The attempt under review stated one assumption, as a packet of a run that admits them says.
    monkeypatch.setattr(ClaudeReviewer, "_stated", lambda self, p: STATED)
    monkeypatch.setattr(
        ClaudeReviewer,
        "_install",
        lambda *_a: Installed(settings="s", config="c", spawn_args=(), spawn_env={}),
    )
    monkeypatch.setattr(ClaudeReviewer, "_spawn", spawn)
    monkeypatch.setattr(claude, "review_prompt", lambda *a, **k: "p")
    monkeypatch.setattr(claude, "remove_secrets", lambda *a: None)
    monkeypatch.setattr(claude, "redact", lambda *a: None)
    monkeypatch.setattr(claude, "read_captured", captured)
    monkeypatch.setattr(claude, "reconcile", lambda result, usage, **k: tuple(usage))
    monkeypatch.setattr(claude, "unavailable_end", lambda *a, **k: None)
    monkeypatch.setattr(claude, "read_in_full", lambda *a: True)
    monkeypatch.setattr(claude, "write_key_helper", lambda *a, **k: None)
    setup = ReviewerSetup.of_run(
        config,
        review_root=tmp_path / "rs",
        repo=tmp_path / "target",
        install_bin=tmp_path / "install" / "bin" / "x",
        binary="claude",
        base_url=None,
        credential=Credential(mode="api_key", secret="not-a-key"),
        library=tmp_path / "harness",
    )
    reviewer = ClaudeReviewer(role=ROLE, setup=setup, rubric=load_rubric(REPO / "knowledge", ROLE))
    try:
        return reviewer.review(SimpleNamespace()), spawns  # type: ignore[arg-type]
    except ReviewUnavailableError as exc:
        return exc, spawns


# --- named: one resume -------------------------------------------------------------------------


def test_the_reason_seen_is_repaired_by_one_resume_of_the_same_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(review_repair_resumes=1)
    assert isinstance(config, RunConfig), f"the run cannot name a repair resume: {config}"
    result, spawns = _review(tmp_path, monkeypatch, config, [LONG, SHORT])
    assert isinstance(result, ReviewResult), result
    assert (result.verdict, result.repair_resumes) == ("fail", 1)
    assert [s.get("resume", False) for s in spawns] == [False, True]
    # The resumed session is told the check's own reason, and nothing else is changed for it.
    told = spawns[1]["prompt"]
    assert "assumptions.0.reason" in told and str(ASSUMPTION_TEXT_MAX) in told
    assert spawns[1]["schema"] == spawns[0]["schema"]


def test_the_resumed_answer_is_judged_whole_and_afresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(review_repair_resumes=1)
    assert isinstance(config, RunConfig), f"the run cannot name a repair resume: {config}"
    # Whole: the result is the second answer's, every field of it, nothing kept of the first.
    result, _ = _review(tmp_path / "whole", monkeypatch, config, [LONG, SHORT])
    assert isinstance(result, ReviewResult), result
    assert result.finding == SHORT["finding"]
    assert [a.reason for a in result.assumptions] == [SHORT["assumptions"][0]["reason"]]
    assert result.failing_item == STATED[0]
    # Afresh: a resumed answer that puts the reason right and breaks the verdict elsewhere is
    # refused for that, as a first answer would be; it is no verdict.
    accept_rejecting = _with_line("rejected", SHORT["assumptions"][0]["reason"])
    refused, spawns = _review(tmp_path / "fresh", monkeypatch, config, [LONG, accept_rejecting])
    assert isinstance(refused, ReviewUnavailableError), refused
    assert refused.cause == "invalid_verdict" and "after 1 repair resume" in str(refused)
    assert "an accept carries no rejecting finding" in str(refused)
    assert len(spawns) == 2


def test_a_second_refused_answer_is_still_no_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(review_repair_resumes=1)
    assert isinstance(config, RunConfig), f"the run cannot name a repair resume: {config}"
    refused, spawns = _review(tmp_path, monkeypatch, config, [LONG, LONG, SHORT])
    assert isinstance(refused, ReviewUnavailableError), refused
    assert refused.cause == "invalid_verdict"
    assert "assumptions.0.reason" in str(refused) and "after 1 repair resume" in str(refused)
    assert len(spawns) == 2  # one resume, never a second


# --- not named: nothing changes ----------------------------------------------------------------


def test_without_the_parameter_the_review_ends_as_it_always_did(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config()
    assert isinstance(config, RunConfig), config
    refused, spawns = _review(tmp_path / "refused", monkeypatch, config, [LONG, SHORT])
    assert isinstance(refused, ReviewUnavailableError), refused
    assert refused.cause == "invalid_verdict"
    assert str(refused).startswith(
        "assumptions.0.reason: String should have at most 500 characters"
    )
    assert "repair" not in str(refused)
    assert len(spawns) == 1
    # A verdict given at once is recorded as before: no count of resumes on its line.
    given, _ = _review(tmp_path / "given", monkeypatch, config, [SHORT])
    assert isinstance(given, ReviewResult), given
    assert given.repair_resumes is None
    assert "repair_resumes" not in given.model_dump(exclude_none=True)


# --- named: only a refusal for form is resumed ---------------------------------------------------


def _first_criterion_item() -> str:
    items = load_rubric(REPO / "knowledge", ROLE).items
    return next(i.id for i in items if i.section == "acceptance_criteria")


#: A clean accept whose stated assumption is accepted, within the record's length.
ACCEPT = _with_line("accepted", SHORT["assumptions"][0]["reason"])


def _accept_with_a_failing_item() -> dict[str, Any]:
    answer = copy.deepcopy(ACCEPT)
    answer["items"][_first_criterion_item()] = {
        "result": "unmet",
        "evidence": "design/nodes/n1.json: the rating exceeds the switch's",
    }
    return answer


def _reject_naming_nothing_unmet() -> dict[str, Any]:
    answer = copy.deepcopy(ACCEPT)
    answer.update(verdict="reject", failing_item=_first_criterion_item())
    return answer


@pytest.mark.parametrize(
    ("refused", "why"),
    [
        (_accept_with_a_failing_item, "an accept carries no rejecting finding"),
        (_reject_naming_nothing_unmet, "a reject names at least one unmet item"),
    ],
    ids=["accept-with-a-failing-item", "reject-naming-nothing-unmet"],
)
def test_an_answer_refused_for_what_it_says_is_never_resumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refused: Any, why: str
) -> None:
    config = _config(review_repair_resumes=1)
    assert isinstance(config, RunConfig), f"the run cannot name a repair resume: {config}"
    # The second answer would pass: were the session resumed, the refusal would be undone.
    result, spawns = _review(tmp_path, monkeypatch, config, [refused(), ACCEPT])
    assert isinstance(result, ReviewUnavailableError), result
    assert result.cause == "invalid_verdict" and why in str(result)
    assert "repair" not in str(result)
    assert [s.get("resume", False) for s in spawns] == [False]
