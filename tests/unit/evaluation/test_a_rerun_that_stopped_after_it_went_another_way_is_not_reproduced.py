"""A rerun that stopped short is not reproduced where it had already gone another way.

A rerun that comes out otherwise can stop there: it waits for a person, or halts. It was refused
as not ended, so the difference was reported nowhere. It is now judged on the decision steps that
both runs hold and nothing else. A step it has yet to take, the attempt it was in, a pause and
what a resume did again are no difference, and a rerun with none still gets no verdict.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from observe_rig import FakeSession, Gate, drive, fake_driver, fake_run, start, target_repo

TESTS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TESTS / "unit" / "orchestrator"))

import design_review_rig as review_rig  # noqa: E402

from physgate.cli import main  # noqa: E402
from physgate.evaluation.observe.exceptions import NotEndedError  # noqa: E402
from physgate.evaluation.observe.rerun import Comparison, compare_runs, rerun  # noqa: E402
from physgate.evaluation.observe.variance import repeat_run  # noqa: E402
from physgate.orchestrator.budget import SessionEnd  # noqa: E402
from physgate.orchestrator.ports import SessionReport, SessionRequest, SpawnHook  # noqa: E402
from physgate.orchestrator.usage_limit import UsageLimit  # noqa: E402
from physgate.oslayer.probe import Present  # noqa: E402

BRIEF = "Build two modules.\n"
REAL = {"endpoint": "default", "brief_sha256": hashlib.sha256(BRIEF.encode()).hexdigest()}
LOGS = TESTS / "unit" / "evaluation" / "whole" / "recorded_runs"
ENDS = {
    "usage_limit": SessionEnd(outcome="infrastructure", cause="usage_limit"),
    "credential_refused": SessionEnd(outcome="infrastructure", cause="credential_refused"),
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return target_repo(tmp_path)


def stopping(patch: pytest.MonkeyPatch, call: int, cause: str) -> None:
    """The ``call``-th stand-in session of each process ends on ``cause``."""
    real = FakeSession.run

    def run(
        self: FakeSession, request: SessionRequest, on_spawn: SpawnHook | None = None
    ) -> SessionReport:
        if self.calls + 1 != call:
            return real(self, request, on_spawn)
        self.infra = {call}
        report = real(self, request, on_spawn)
        limit = UsageLimit(resets="1:20pm", resets_at="2026-11-13T12:20:00.000000Z")
        given = limit if cause == "usage_limit" else None
        return report.model_copy(update={"end": ENDS[cause], "usage_limit": given})

    patch.setattr(FakeSession, "run", run)


def stopped(
    root: Path,
    repo: Path,
    run_id: str,
    *,
    call: int,
    gate: Gate | None = None,
    cause: str = "usage_limit",
    **overrides: Any,  # noqa: ANN401
) -> Path:
    cfg = start(root, run_id, repo, **{**REAL, **overrides})
    with pytest.MonkeyPatch.context() as patch:
        stopping(patch, call, cause)
        assert drive(root, cfg, repo, gate=gate) == "halted"
    return root / run_id


def whole(
    root: Path,
    repo: Path,
    run_id: str,
    gate: Gate | None = None,
    **overrides: Any,  # noqa: ANN401
) -> Path:
    return fake_run(root, run_id, repo, overrides={**REAL, **overrides}, gate=gate)


def no_verdict(recorded: Path, again: Path) -> NotEndedError:
    with pytest.raises(NotEndedError) as refused:
        compare_runs(recorded, again)
    return refused.value


def verdict(recorded: Path, again: Path) -> Comparison:
    try:
        return compare_runs(recorded, again)
    except NotEndedError as exc:
        pytest.fail(f"no verdict was given: {exc}")


@pytest.mark.parametrize("cause", ENDS)
@pytest.mark.parametrize("endpoint", ["default", "http://127.0.0.1:9"])
def test_a_rerun_that_parted_and_then_stopped_is_not_reproduced(
    tmp_path: Path, repo: Path, cause: str, endpoint: str
) -> None:
    run = whole(tmp_path, repo, "run-a", endpoint=endpoint)
    # The gate fails its first attempt, whole; its second attempt is where it stops.
    again = stopped(
        tmp_path, repo, "run-b", call=2, gate=Gate(fail_on={1}), cause=cause, endpoint=endpoint
    )
    compared = verdict(run, again)
    assert (compared.reproduced, compared.rule) == (False, "decisions_to_stop")
    assert compared.stopped_on == ("usage_limit" if cause == "usage_limit" else "fault")
    first = compared.first
    assert first is not None and first == compared.decisions
    assert (first.field, first.recorded, first.rerun) == ("failing_check", "null", '"magnitude"')
    assert (first.subtask_id, first.attempt, first.stage) == ("s1-af41ca", 1, "gate")
    # The line the recorded run took the step on, at its place among that run's decisions.
    line = json.loads((run / "events.jsonl").read_text().splitlines()[first.seq or 0])
    assert (line["kind"], first.index) == ("gate_ran", 2)
    assert compared.exact == {}  # lines it has yet to write are not reported as differences


def test_a_rerun_that_only_paused_gets_no_verdict(tmp_path: Path, repo: Path) -> None:
    run = whole(tmp_path, repo, "run-a")
    for call in (1, 2):
        again = stopped(tmp_path, repo, f"run-{call}", call=call)
        assert no_verdict(run, again).context["run_id"] == f"run-{call}"


def test_an_attempt_the_rerun_was_in_is_not_judged(tmp_path: Path, repo: Path) -> None:
    """Its gate had come out the other way, and the process was stopped before the attempt ended."""
    run = whole(tmp_path, repo, "run-a")
    again = stopped(tmp_path, repo, "run-b", call=2, gate=Gate(fail_on={1}))
    log = again / "events.jsonl"
    lines = [json.loads(raw) for raw in log.read_text().splitlines()]
    gate = next(i for i, e in enumerate(lines) if e["kind"] == "gate_ran")
    halt = {**lines[-1], "seq": gate + 1, "reason": "os_layer_unavailable", "detail": "gone"}
    halt.pop("usage_limit")
    kept = [*lines[: gate + 1], halt]
    log.write_text("".join(json.dumps(e, separators=(",", ":")) + "\n" for e in kept))
    assert no_verdict(run, again).context["stopped_on"] == "fault"


def test_what_a_resume_did_again_and_a_pause_taken_on_from_are_no_difference(
    tmp_path: Path, repo: Path
) -> None:
    run = whole(tmp_path, repo, "run-a")
    again = stopped(tmp_path, repo, "run-b", call=1)
    cfg = start(tmp_path, "run-c", repo, **REAL)
    with pytest.MonkeyPatch.context() as patch:
        stopping(patch, 1, "usage_limit")
        assert drive(tmp_path, cfg, repo) == "halted"
    with pytest.MonkeyPatch.context() as patch:
        # The resume merges the first module and pauses in the second one's session.
        stopping(patch, 2, "usage_limit")
        assert drive(tmp_path, cfg, repo, resume=True) == "halted"
    assert no_verdict(run, tmp_path / "run-c").context["run_id"] == "run-c"
    assert no_verdict(run, again).context["run_id"] == "run-b"


def test_a_recorded_run_that_has_not_ended_is_refused_whatever_the_rerun_did(
    tmp_path: Path, repo: Path
) -> None:
    paused = stopped(tmp_path, repo, "run-a", call=2, gate=Gate(fail_on={1}))
    for again in (whole(tmp_path, repo, "run-b"), stopped(tmp_path, repo, "run-c", call=2)):
        assert no_verdict(paused, again).context["run_id"] == "run-a"


def test_a_rerun_killed_or_still_going_gets_no_verdict_though_it_parted(
    tmp_path: Path, repo: Path
) -> None:
    run = whole(tmp_path, repo, "run-a")
    again = stopped(tmp_path, repo, "run-b", call=2, gate=Gate(fail_on={1}))
    log = again / "events.jsonl"
    log.write_text("".join(log.read_text().splitlines(keepends=True)[:-1]))  # no halt was written
    assert no_verdict(run, again).context["stopped_on"] == "midway"


def held(root: Path, name: str, verdict: str, **overrides: Any) -> Path:  # noqa: ANN401
    """A run held on its reviewed plan: over where it records only, and waiting where it acts."""
    (root / name).mkdir()
    return review_rig.started(
        root / name,
        "on",
        review=lambda where: review_rig.reviewed(where, result=review_rig.result(verdict)),
        endpoint="default",
        claude_version="2.1.301",
        **overrides,
    )


def test_a_rerun_that_waits_for_a_person_is_judged_on_what_it_did(tmp_path: Path) -> None:
    acts = {
        "queue_decisions": "act",
        "os_layer": Present(mechanism="seatbelt", claude_version="2.1.301"),
    }
    run = held(tmp_path, "a", "fail")
    compared = verdict(run, held(tmp_path, "b", "blocked", **acts))
    assert (compared.reproduced, compared.stopped_on) == (False, "person")
    assert compared.first is not None
    assert (compared.first.recorded, compared.first.rerun) == ('"fail"', '"blocked"')
    said = no_verdict(run, held(tmp_path, "c", "fail", **acts))
    assert said.context["stopped_on"] == "person"


def log_of(root: Path, name: str, run_id: str) -> Path:
    """A recorded log an earlier version wrote, as the run ``run_id``."""
    made = root / run_id
    made.mkdir()
    text = (LOGS / f"{name}.jsonl").read_text()
    (made / "events.jsonl").write_text(text.replace('"run-1', f'"{run_id}'))
    return made


def test_a_queue_item_s_id_holds_the_run_s_own_and_is_no_difference(tmp_path: Path) -> None:
    """An older log that waits on a sign-off, and the same run with the sign-off given."""
    signed = log_of(tmp_path, "acts_signed", "run-x")
    waits = log_of(tmp_path, "acts_waiting_on_a_sign_off", "run-y")
    raised = [e for e in (waits / "events.jsonl").read_text().splitlines() if "run-y-SIGNOFF" in e]
    assert raised, "the log raises no item"
    assert no_verdict(signed, waits).context["stopped_on"] == "person"


def test_the_steps_of_an_older_log_settle_to_themselves_where_it_never_stopped() -> None:
    from physgate.evaluation.observe.sequence import STOPS, decisions, settled_steps

    kept = json.loads((Path(__file__).parent / "decisions_of_the_recorded_logs.json").read_text())
    for path in kept:
        log = [json.loads(raw) for raw in (TESTS / path).read_text().splitlines()]
        steps, before = decisions(log), copy.deepcopy(log)
        settled = settled_steps(log, ended=True)
        assert log == before
        assert not any(s["step"] in STOPS for s in steps)
        assert not any(e["kind"] == "resumed" for e in log)
        said = json.dumps(steps).replace('"run-1-', '"<run>-')
        assert json.dumps([s for _, s in settled]) == said, path
        assert [i for i, _ in settled] == list(range(len(steps)))


def test_the_command_exits_1_and_says_that_the_rerun_has_not_ended(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = whole(tmp_path, repo, "run-a")
    parted = stopped(tmp_path, repo, "run-b", call=2, gate=Gate(fail_on={1}))
    same = stopped(tmp_path, repo, "run-c", call=2)
    capsys.readouterr()
    assert main(["rerun", str(run), "--compare-only", str(parted)]) == 1
    shown = json.loads(capsys.readouterr().out)
    assert (shown["reproduced"], shown["rerun_ended"]) == (False, False)
    assert shown["rule"] == "decisions_to_stop" and shown["first"]["rerun"] == '"magnitude"'
    assert any("the rerun has not ended" in note for note in shown["notes"])
    assert main(["rerun", str(run), "--compare-only", str(same)]) == 2
    said = capsys.readouterr()
    assert said.out == "" and "No decision step that both runs hold differs" in said.err


def test_a_rerun_just_made_is_judged_the_same_and_a_repeat_is_not(
    tmp_path: Path, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A variance reads no run that has not ended, and pays for no repeat after one."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    run = whole(tmp_path, repo, "run-a", endpoint="http://127.0.0.1:9")
    (tmp_path / "brief.md").write_text(BRIEF)
    given: dict[str, Any] = {
        "brief": tmp_path / "brief.md",
        "target": repo,
        "install": tmp_path / "install",
        "review_root": tmp_path / "reviews",
        "driver": fake_driver(tmp_path / "made", repo, gate=Gate(fail_on={1})),
    }
    stopping(monkeypatch, 2, "usage_limit")
    try:
        compared = rerun(run, run_id="run-r", run_dir=tmp_path / "made" / "run-r", **given)
    except NotEndedError as exc:
        pytest.fail(f"no verdict was given: {exc}")
    assert (compared.reproduced, compared.rule) == (False, "decisions_to_stop")
    given["driver"] = fake_driver(tmp_path / "made", repo, gate=Gate(fail_on={1}))
    with pytest.raises(NotEndedError, match="No more repeats"):
        repeat_run(run, n=3, runs_dir=tmp_path / "made", **given)
    assert not (tmp_path / "made" / "run-a-repeat-2").exists()


def test_a_line_cut_short_by_a_kill_does_not_take_the_verdict_away(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A resume killed while it wrote its first line leaves one that no reader of the log counts."""
    run = whole(tmp_path, repo, "run-a")
    parted = stopped(tmp_path, repo, "run-b", call=2, gate=Gate(fail_on={1}))
    with (parted / "events.jsonl").open("ab") as out:
        out.write(b'{"kind":"resumed","detail":"\xc3')
    capsys.readouterr()
    try:
        code = main(["rerun", str(run), "--compare-only", str(parted)])
    except ValueError as exc:
        raise AssertionError("the command ended on an error of its own") from exc
    assert code == 1
    assert json.loads(capsys.readouterr().out)["rule"] == "decisions_to_stop"


def test_a_note_says_where_a_person_answered_otherwise_and_the_verdict_stands(
    tmp_path: Path, repo: Path
) -> None:
    compared = verdict(
        whole(tmp_path, repo, "run-a"),
        stopped(tmp_path, repo, "run-b", call=2, gate=Gate(fail_on={1})),
    )
    assert compared.answered_otherwise == ()
    assert not any("a person answered" in note for note in compared.notes)
    told = compared.model_copy(update={"answered_otherwise": ("<run>-s1",)})
    assert any("a person answered" in n and "<run>-s1" in n for n in told.notes)
    assert (told.reproduced, told.first) == (compared.reproduced, compared.first)
