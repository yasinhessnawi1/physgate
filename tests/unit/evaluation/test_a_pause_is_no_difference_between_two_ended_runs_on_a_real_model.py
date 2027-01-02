"""Two ended runs on a real model that decided the same are reproduced, also where one had paused.

A halt on the account's usage limit, on a refused credential or on a failed machine says nothing
of what a run decided, and a rerun that had waited out one was never reproduced. It is left out
with what the resume took again, and said beside the verdict. An incident, and a stop the record
does not clearly give one of those reasons for, stays a difference. So does everything at the
exact level. The run's own id at the head of a queue item's id, which no two runs share, is none.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from observe_rig import FakeSession, Gate, Reviewer, config, drive, fake_run, start, target_repo

import physgate.evaluation.observe.rerun as observe_rerun
from physgate.cli import main
from physgate.evaluation.observe.rerun import Comparison, compare_runs
from physgate.evaluation.observe.sequence import decisions, log_lines, scored_steps
from physgate.orchestrator.budget import InfraCause, SessionEnd, classify_session_end
from physgate.orchestrator.exceptions import ReviewUnavailableError
from physgate.orchestrator.ports import SessionReport, SessionRequest, SpawnHook
from physgate.orchestrator.protocols import Artefact, ReviewResult
from physgate.orchestrator.usage_limit import UsageLimit

LOGS = Path(__file__).parent / "whole" / "recorded_runs"
LIMIT = UsageLimit(resets="1:20pm", resets_at="2026-11-13T12:20:00.000000Z")
REAL = {"endpoint": "default"}
#: Each pause that is left out: what ended the session, its kind, and the words that name it.
PAUSES: dict[str, tuple[InfraCause, str, str]] = {
    "usage_limit": ("usage_limit", "usage_limit", "the account's usage limit"),
    "credential_refused": ("credential_refused", "credential_refused", "a refused credential"),
    "no_os_layer": ("sandbox_unavailable", "machine", "a failed machine (sandbox_unavailable)"),
}
#: Ends that are the session's own, or that the log does not clearly say the machine caused. An
#: API error is one: a service that was down and an answer cut at the output cap read the same.
DOUBTFUL: tuple[InfraCause, ...] = (
    "api_error",
    "no_result",
    "unexpected_exit",
    "turn_limit",
    "wall_clock",
    "prompt_too_long",
    "structured_output_retry_exhausted",
    "sentinel_lockout",
    "stalled_on_refusals",
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return target_repo(tmp_path)


def whole(root: Path, repo: Path, run_id: str, **kwargs: Any) -> Path:  # noqa: ANN401
    return fake_run(root, run_id, repo, overrides={**REAL, **kwargs.pop("over", {})}, **kwargs)


def paused(
    root: Path,
    repo: Path,
    run_id: str,
    cause: InfraCause = "usage_limit",
    *,
    call: int = 1,
    first: dict[str, Any] | None = None,
    then: dict[str, Any] | None = None,
    **over: Any,  # noqa: ANN401
) -> Path:
    """A run halted where its ``call``-th session ended on ``cause``, then taken to its end."""
    cfg = start(root, run_id, repo, **{**REAL, **over})
    real = FakeSession.run

    def run(
        self: FakeSession, request: SessionRequest, on_spawn: SpawnHook | None = None
    ) -> SessionReport:
        if self.calls + 1 != call:
            return real(self, request, on_spawn)
        self.infra = {call}
        report = real(self, request, on_spawn)
        end = SessionEnd(outcome="infrastructure", cause=cause)
        given = LIMIT if cause == "usage_limit" else None
        return report.model_copy(update={"end": end, "usage_limit": given})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(FakeSession, "run", run)
        assert drive(root, cfg, repo, **(first or {})) == "halted"
    assert drive(root, cfg, repo, resume=True, **(then or {})) == "done"
    return root / run_id


def said(compared: Comparison) -> str:
    return " ".join(n for n in compared.notes if "left out of the comparison" in n)


@pytest.mark.parametrize("what", PAUSES)
def test_a_rerun_that_paused_and_decided_the_same_is_reproduced_and_the_pause_is_said(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str], what: str
) -> None:
    cause, kind, words = PAUSES[what]
    run = whole(tmp_path, repo, "run-a")
    again = paused(tmp_path, repo, "run-b", cause)
    compared = compare_runs(run, again)
    assert (compared.reproduced, compared.rule, compared.first) == (True, "decisions", None)
    assert compared.pauses_recorded == ()
    ((left_kind, left_cause, seq),) = [(p.kind, p.cause, p.seq) for p in compared.pauses_rerun]
    assert (left_kind, left_cause) == (kind, cause)
    assert log_lines(again)[seq]["kind"] == "halted"
    assert words in said(compared) and "the rerun" in said(compared)
    assert "the recorded run" not in said(compared)
    capsys.readouterr()
    assert main(["rerun", str(run), "--compare-only", str(again)]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["pauses_rerun"][0]["kind"] == kind
    assert any(words in note for note in shown["notes"])


def test_a_pause_in_the_recorded_run_or_in_both_is_no_difference(
    tmp_path: Path, repo: Path
) -> None:
    plain = whole(tmp_path, repo, "run-a")
    limited = paused(tmp_path, repo, "run-b")
    refused = paused(tmp_path, repo, "run-c", "credential_refused", call=2)
    compared = compare_runs(limited, plain)
    assert compared.reproduced
    assert "the recorded run" in said(compared) and "the rerun" not in said(compared)
    compared = compare_runs(limited, refused)
    assert compared.reproduced
    assert [p.kind for p in compared.pauses_recorded] == ["usage_limit"]
    assert [p.kind for p in compared.pauses_rerun] == ["credential_refused"]
    assert "the recorded run" in said(compared) and "the rerun" in said(compared)


def test_two_runs_that_never_paused_are_not_said_to_have(tmp_path: Path, repo: Path) -> None:
    compared = compare_runs(whole(tmp_path, repo, "run-a"), whole(tmp_path, repo, "run-b"))
    assert compared.reproduced and said(compared) == ""


@pytest.mark.parametrize("which", ["recorded", "rerun"])
def test_a_decision_that_differs_after_a_pause_is_found_and_the_pause_is_still_said(
    tmp_path: Path, repo: Path, which: str
) -> None:
    plain = whole(tmp_path, repo, "run-a")
    # The gate fails the first attempt the resume takes, and the module passes at its second.
    other = paused(tmp_path, repo, "run-b", then={"gate": Gate(fail_on={1})})
    recorded, rerun = (other, plain) if which == "recorded" else (plain, other)
    compared = compare_runs(recorded, rerun)
    assert not compared.reproduced and said(compared) != ""
    first = compared.first
    assert first is not None and first.field == "failing_check"
    # Its place is the one among all the decisions of the recorded run, the left out ones counted.
    step = decisions(log_lines(recorded))[first.index]
    assert (step["step"], step["seq"]) == ("gate", first.seq)
    assert compared.same_beside_stops is False


def test_the_exact_level_leaves_no_pause_out(tmp_path: Path, repo: Path) -> None:
    scripted: dict[str, Any] = {"endpoint": "http://127.0.0.1:9"}
    run = whole(tmp_path, repo, "run-a", over=scripted)
    compared = compare_runs(run, paused(tmp_path, repo, "run-b", **scripted))
    assert (compared.reproduced, compared.rule) == (False, "exact_to_resume")
    assert compared.decisions is not None and compared.decisions.rerun == '"infrastructure"'
    assert (compared.pauses_rerun, said(compared)) == ((), "")


@pytest.mark.parametrize("cause", DOUBTFUL)
def test_a_halt_whose_record_does_not_say_the_machine_failed_is_a_difference(
    tmp_path: Path, repo: Path, cause: InfraCause
) -> None:
    run = whole(tmp_path, repo, "run-a")
    compared = compare_runs(run, paused(tmp_path, repo, "run-b", cause))
    assert not compared.reproduced and compared.pauses_rerun == ()
    assert compared.first is not None and compared.first.rerun == '"infrastructure"'
    assert compared.same_beside_stops is True
    assert any("the same decision steps" in note for note in compared.notes)


@pytest.mark.parametrize(
    ("session_cause", "reason"),
    [
        ("usage_limit", "usage_limit"),
        ("credential_refused", "credential_refused"),
        ("sandbox_unavailable", "os_layer_unavailable"),
        ("disk_full", "infrastructure_exhausted"),
        ("api_error", None),
        ("no_result", None),
        (None, None),
    ],
)
def test_a_pause_in_a_review_is_left_out_with_the_gate_s_verdict_the_resume_took_again(
    tmp_path: Path, repo: Path, session_cause: InfraCause | None, reason: str | None
) -> None:
    """A review's end writes no session line: only the halt's words say what ended it."""
    run = whole(tmp_path, repo, "run-a")
    cfg = start(tmp_path, "run-b", repo, **REAL)

    class Ended(Reviewer):
        def review(self, artefact: Artefact) -> ReviewResult:
            raise ReviewUnavailableError(
                "the review's session ended early",
                cause="infrastructure",
                session_id="rev-ended",
                reviewer_model=self.model,
                usage=(),
                session_cause=session_cause,
                usage_limit=LIMIT if session_cause == "usage_limit" else None,
            )

    ended: dict[str, Reviewer] = {name: Ended(model=m) for name, m in cfg.models.reviewers.items()}
    assert drive(tmp_path, cfg, repo, reviewers=ended) == "halted"
    halt = log_lines(tmp_path / "run-b")[-1]
    assert reason is None or halt["reason"] == reason
    assert drive(tmp_path, cfg, repo, resume=True) == "done"
    log = log_lines(tmp_path / "run-b")
    gates = [s for s in decisions(log) if s["step"] == "gate"]
    assert len(gates) == 3, "the resume did not take the gate again"
    compared = compare_runs(run, tmp_path / "run-b")
    assert compared.reproduced is (reason is not None)
    if reason is not None:
        assert [p.taken_again for p in compared.pauses_rerun] == [1]
        assert "1 decision step taken again" in said(compared)


Line = dict[str, Any]


def log(*lines: Line, run_id: str = "run-a") -> list[Line]:
    return [{"seq": i, "run_id": run_id, **line} for i, line in enumerate(lines)]


def at(kind: str, subtask: str = "s1", attempt: int = 1, **more: Any) -> Line:  # noqa: ANN401
    return {"kind": kind, "subtask_id": subtask, "attempt": attempt, **more}


def gate(verdict: str = "pass") -> Line:
    failing = None if verdict == "pass" else "magnitude"
    return at("gate_ran", result={"verdict": verdict, "failing_check": failing})


REVIEW = at("review_ran", result={"verdict": "pass"})
MERGED = at("merged")
DONE = at("session_ended", outcome="completed", cause=None)
LIMITED: Line = {"kind": "halted", "reason": "usage_limit", "detail": "it waits"}
INCIDENT: tuple[Line, ...] = (
    {"kind": "incident", "subtask_id": "s1", "cause": "account_unreconciled"},
    {"kind": "halted", "reason": "incident", "detail": "account_unreconciled"},
)
WHOLE = (DONE, gate(), REVIEW, MERGED)


def failed(cause: str, subtask: str = "s1", attempt: int = 1) -> Line:
    return at("session_ended", subtask, attempt, outcome="infrastructure", cause=cause)


def ran_out(cause: str) -> Line:
    detail = f"subtask s1 attempt 1: {cause} after 2 infrastructure retries"
    return {"kind": "halted", "reason": "infrastructure_exhausted", "detail": detail}


def resumed(point: str = "resolve") -> Line:
    return at("resumed", point=point)


def steps(*lines: Line) -> list[str]:
    return [s["step"] for _, s in scored_steps(log(*lines), "decisions")[0]]


def left_out(*lines: Line) -> int:
    return len(scored_steps(log(*lines), "decisions")[1])


SAME = ["gate", "review", "merged"]


@pytest.fixture
def compared_logs(tmp_path: Path, repo: Path, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: ANN401
    """Compares two logs of a few lines as two ended runs on a real model."""

    def manifest(run_dir: Path) -> SimpleNamespace:
        cfg = config(run_dir.name, repo, **REAL)
        return SimpleNamespace(manifest_id=run_dir.name, config=cfg)

    monkeypatch.setattr(observe_rerun, "read_manifest", manifest)
    monkeypatch.setattr(observe_rerun, "require_ended", lambda _: None)

    def compare(mine: list[Line], theirs: list[Line]) -> Comparison:
        made = []
        for lines in (mine, theirs):
            run = tmp_path / lines[0]["run_id"]
            run.mkdir(exist_ok=True)
            (run / "run.json").write_bytes(config(run.name, repo, **REAL).canonical_bytes())
            (run / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in lines))
            made.append(run)
        return compare_runs(*made)

    return compare


def test_an_incident_is_a_difference_alone_and_beside_a_pause(compared_logs: Any) -> None:  # noqa: ANN401
    plain = log(*WHOLE)
    alone = (*INCIDENT, resumed(), *WHOLE)
    beside = (failed("usage_limit"), LIMITED, resumed(), *alone)
    for lines, pauses in ((alone, 0), (beside, 1)):
        compared = compared_logs(plain, log(*lines, run_id="run-b"))
        assert not compared.reproduced and len(compared.pauses_rerun) == pauses
        assert compared.first is not None and compared.first.rerun == '"incident"'
        assert compared.same_beside_stops is True


def test_what_a_resume_took_again_after_an_incident_or_a_kill_is_a_difference() -> None:
    """Neither is one of the pauses, and a kill leaves no reason on the record at all."""
    killed = (DONE, gate(), resumed(), *WHOLE)
    assert steps(*killed) == ["gate", *SAME]
    assert steps(DONE, gate(), *INCIDENT, resumed(), *WHOLE)[0] == "gate"
    # A pause after the kill takes out what it interrupted, and not what the kill did.
    assert steps(DONE, gate(), resumed(), DONE, gate(), LIMITED, resumed(), *WHOLE) == [
        "gate",
        *SAME,
    ]
    # Nor does a pause that was taken on before the kill excuse what the kill did.
    then_killed = (DONE, gate(), LIMITED, resumed(), DONE, gate(), resumed(), *WHOLE)
    assert steps(*then_killed) == ["gate", *SAME]
    assert left_out(*then_killed) == 1
    # A halt found while a paused run was taken on is the one the resume took on from.
    found = (DONE, gate(), LIMITED, *INCIDENT, resumed(), *WHOLE)
    assert steps(*found) == ["gate", "halted", "incident", "halted", *SAME]
    assert left_out(*found) == 0


def test_a_halt_that_no_resume_took_on_is_no_pause() -> None:
    assert steps(DONE, gate(), LIMITED) == ["gate", "halted"]
    assert left_out(DONE, gate(), LIMITED) == 0


def test_a_resume_at_the_diff_took_nothing_again() -> None:
    at_the_diff = (DONE, gate(), REVIEW, LIMITED, resumed("diff"), MERGED)
    assert steps(*at_the_diff) == SAME
    ((pause,),) = [scored_steps(log(*at_the_diff), "decisions")[1]]
    assert pause.taken_again == 0


def test_an_attempt_that_had_ended_is_not_taken_out_by_a_later_pause() -> None:
    rejected = at("attempt_rejected", finding_key="k")
    lines = (DONE, gate("fail"), rejected, failed("usage_limit"), LIMITED, resumed(), *WHOLE)
    assert steps(*lines) == ["gate", "rejected", *SAME]


def test_only_the_failed_sessions_the_pause_was_for_are_left_out() -> None:
    limited = (failed("usage_limit"), LIMITED, resumed(), *WHOLE)
    assert steps(*limited) == SAME
    # As the loop halted before an OS layer that would not start had a reason of its own.
    exhausted = (ran_out("sandbox_unavailable"), resumed(), *WHOLE)
    assert steps(failed("sandbox_unavailable"), failed("sandbox_unavailable"), *exhausted) == SAME
    # One that ended for another cause, one the loop had tried again and got an answer from, one
    # of another attempt and one before an earlier resume: none of them is what the run paused on.
    for before in (
        (failed("unexpected_exit"), failed("sandbox_unavailable")),
        (failed("sandbox_unavailable"), DONE),
        (failed("sandbox_unavailable", attempt=2), failed("sandbox_unavailable")),
        (failed("sandbox_unavailable", "s2"), failed("sandbox_unavailable")),
        (failed("sandbox_unavailable"), resumed(), failed("sandbox_unavailable")),
    ):
        assert steps(*before, *exhausted) == ["infrastructure", *SAME]


def test_a_failed_session_the_loop_tried_again_with_no_halt_is_a_difference(
    compared_logs: Any,  # noqa: ANN401
) -> None:
    again = (failed("api_error"), *WHOLE)
    assert steps(*again) == ["infrastructure", *SAME]
    # No run stopped for it, so the sentence on what parts them names a failed session too.
    limited = (failed("usage_limit"), LIMITED, resumed(), *again)
    compared = compared_logs(log(*WHOLE), log(*limited, run_id="run-b"))
    assert (compared.reproduced, compared.same_beside_stops) == (False, True)
    assert any("or had a session fail" in note for note in compared.notes)


def test_an_answer_cut_at_the_output_cap_is_the_session_s_own_end_and_a_difference() -> None:
    """The log calls it an API error, as it calls a service that was down."""
    result = {
        **{"type": "result", "is_error": True, "terminal_reason": "api_error"},
        "api_error": "max_output_tokens",
    }
    cause = classify_session_end(result, exit_code=1, stopped_at_wall_clock=False).cause
    assert cause is not None
    lines = (failed(cause), failed(cause), ran_out(cause), resumed(), *WHOLE)
    assert steps(*lines) == ["infrastructure", "infrastructure", "halted", *SAME]
    assert left_out(*lines) == 0


OWED = "; the run halts infrastructure_exhausted, the review owed again at its resume"
LOST = "the binary could not save the session's own transcript (ENOSPC)"
TIMED_OUT = "the session ended with wall_clock"


def tried(said: str, attempt: int = 1, subtask: str = "s1") -> Line:
    return at("review_unavailable", subtask, attempt, retry=True, detail=said)


REVIEW_RAN_OUT: Line = {
    "kind": "halted",
    "reason": "infrastructure_exhausted",
    "detail": "subtask s1 attempt 1: review session r ended with disk_full after 2 infrastructure "
    "retries of its review; resume (its review is still owed)",
}


def test_a_review_s_halt_is_a_pause_only_where_every_try_ended_alike() -> None:
    """The halt names the last try's cause alone, and each try's own line says how it ended."""

    def after(*tries: Line) -> int:
        return left_out(DONE, gate(), *tries, REVIEW_RAN_OUT, resumed(), *WHOLE)

    last = tried(LOST + OWED)
    assert after(tried(LOST), tried(LOST), last) == 1
    # Another try of another attempt, or of another module, is not this review's.
    assert after(tried(TIMED_OUT, 2), tried(TIMED_OUT, 1, "s2"), tried(LOST), last) == 1
    assert after(tried(TIMED_OUT), tried(LOST), last) == 0
    assert after(tried(LOST), tried(TIMED_OUT), last) == 0
    # One taken before an earlier resume is not of this ladder.
    limited = (tried(TIMED_OUT), LIMITED, resumed(), DONE, gate())
    assert after(*limited, tried(LOST), last) == 2
    # A log that does not say how the last try ended leaves it in doubt.
    assert after() == 0
    assert after(tried(LOST), tried(LOST)) == 0


@pytest.mark.parametrize(
    "detail",
    [
        "it stopped",
        "subtask s1 attempt 1: sandbox_unavailable after 2 infrastructure retries\n",
        "subtask s1 attempt 1: sandbox_unavailable after 2 infrastructure retries, or so",
        "subtask s1 attempt 1: review session r ended with an infrastructure end after 2 "
        "infrastructure retries of its review; resume (its review is still owed)",
        "subtask s1 attempt 1: unknown after 2 infrastructure retries",
        "subtask s1 attempt 1: api_error after 2 infrastructure retries",
    ],
)
def test_a_halt_in_other_words_is_in_doubt_and_a_difference(detail: str) -> None:
    halt = {**ran_out("sandbox_unavailable"), "detail": detail}
    assert steps(halt, resumed(), *WHOLE) == ["halted", *SAME]


def raised(run_id: str, *, item: str = "1", other: str | None = None) -> list[Line]:
    """A run with a sign-off, a contract's item, a returned attempt and a builder held on one."""
    signed = {"item_id": f"{run_id}-SIGNOFF-s1", "module": "m"}
    return log(
        *WHOLE,
        at("sign_offs_raised", raised=[signed]),
        {"kind": "contract_item_raised", "item_id": f"{other or run_id}-CONTRACT-{item}"},
        at("attempt_returned", item_id=f"{run_id}-s1"),
        {
            **{"kind": "builder_held", "subtask_id": "s2", "designer": "s1", "nodes": ["n"]},
            **{"why": "escalated", "item_id": f"{run_id}-s1"},
        },
        run_id=run_id,
    )


def test_a_run_that_raised_items_is_reproduced_under_two_run_ids(compared_logs: Any) -> None:  # noqa: ANN401
    compared = compared_logs(raised("run-a"), raised("run-b"))
    assert (compared.reproduced, compared.first) == (True, None)


def test_the_rest_of_an_item_s_id_and_another_run_s_id_are_compared(compared_logs: Any) -> None:  # noqa: ANN401
    for theirs in (raised("run-b", item="2"), raised("run-b", other="run-a")):
        compared = compared_logs(raised("run-a"), theirs)
        assert not compared.reproduced
        assert compared.first is not None and compared.first.field == "item_id"


def test_a_name_that_begins_as_the_run_s_id_does_is_no_item_s_id(compared_logs: Any) -> None:  # noqa: ANN401
    """A module named as the run is: both runs have the name, and only one has the run id."""
    mine, theirs = (
        log(at("merged", "s1-motor"), at("attempt_rejected", finding_key="s1-k"), run_id=name)
        for name in ("s1", "s9")
    )
    assert compared_logs(mine, theirs).reproduced


def test_the_exact_level_replaces_the_item_s_id_too() -> None:
    """Its other records have the run's id replaced throughout, so nothing it found is lost."""
    mine, theirs = (scored_steps(raised(name), "exact") for name in ("run-a", "run-b"))
    assert mine == theirs and len(mine[0]) == len(decisions(raised("run-a")))


def test_a_log_an_earlier_version_wrote_with_items_is_the_same_under_another_run_id() -> None:
    for path in sorted(LOGS.glob("*.jsonl")):
        text = path.read_text()
        sides = [
            [json.loads(raw) for raw in text.replace('"run-1', f'"{name}').splitlines()]
            for name in ("run-x", "run-y")
        ]
        mine, theirs = (scored_steps(side, "decisions") for side in sides)
        assert mine == theirs and mine[1] == (), path.name
        # It never stopped, so every step it decided is still compared, at its own place.
        assert [i for i, _ in mine[0]] == list(range(len(decisions(sides[0])))), path.name
