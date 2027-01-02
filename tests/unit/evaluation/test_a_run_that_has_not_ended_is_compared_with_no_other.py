"""A comparison and a variance are refused where a run they read has not ended.

A run that pauses on the account's usage limit ends its command with 75, and the command that
makes a run again stopped on 2 alone: the paused run was compared as if it were whole, and called
not reproduced for steps it had not come to. One function says for both the comparison and the
variance over repeats that a run has not ended, names the run, and says what to do about it. A run
that is over is compared however it ended, one whose plan call failed among them.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

import design_review_rig as review_rig
from knowledge_fixture import build_fixture_library
from observe_rig import (
    HARNESS,
    FakeSession,
    config,
    drive,
    fake_driver,
    fake_run,
    start,
    target_repo,
)

import physgate.cli
import physgate.orchestrator.decompose as decompose
from physgate.cli import main
from physgate.evaluation.observe.cost import require_ended
from physgate.evaluation.observe.exceptions import NotEndedError, ObserveError
from physgate.evaluation.observe.manifest import read_manifest
from physgate.evaluation.observe.rerun import RerunPlan, compare_runs, rerun, through_the_command
from physgate.evaluation.observe.variance import measure_variance, repeat_run
from physgate.orchestrator.budget import SessionEnd
from physgate.orchestrator.decompose import Outcome, start_run
from physgate.orchestrator.ports import SessionReport, SessionRequest, SpawnHook
from physgate.orchestrator.usage_limit import UsageLimit
from physgate.oslayer.probe import Present

BRIEF = "Build two modules.\n"
TESTS = Path(__file__).resolve().parents[2]
RESETS_AT = "2026-11-13T12:20:00.000000Z"
LIMIT = UsageLimit(resets="1:20pm (Europe/Oslo)", resets_at=RESETS_AT)


@pytest.fixture(autouse=True)
def scripted_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return target_repo(tmp_path)


@pytest.fixture
def brief(tmp_path: Path) -> Path:
    path = tmp_path / "brief.md"
    path.write_text(BRIEF)
    return path


def whole(root: Path, repo: Path, run_id: str) -> Path:
    digest = hashlib.sha256(BRIEF.encode()).hexdigest()
    return fake_run(root, run_id, repo, overrides={"brief_sha256": digest})


def on_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """From here every stand-in session ends on the account's usage limit."""
    real = FakeSession.run

    def limited(
        self: FakeSession, request: SessionRequest, on_spawn: SpawnHook | None = None
    ) -> SessionReport:
        self.infra = {self.calls + 1}
        report = real(self, request, on_spawn)
        end = SessionEnd(outcome="infrastructure", cause="usage_limit")
        return report.model_copy(update={"end": end, "usage_limit": LIMIT})

    monkeypatch.setattr(FakeSession, "run", limited)


def paused(root: Path, repo: Path, run_id: str) -> Path:
    """A run the usage limit paused in its first session, as its command leaves it."""
    with pytest.MonkeyPatch.context() as patch:
        on_the_limit(patch)
        run = whole(root, repo, run_id)
    last = json.loads((run / "events.jsonl").read_text().splitlines()[-1])
    assert (last["kind"], last["reason"]) == ("halted", "usage_limit")
    return run


def cut(run: Path) -> Path:
    """The run as far as its first session's end: killed there, or still going."""
    log = run / "events.jsonl"
    kept = log.read_text().splitlines(keepends=True)
    ended = next(i for i, raw in enumerate(kept) if json.loads(raw)["kind"] == "session_ended")
    log.write_text("".join(kept[: ended + 1]))
    return run


def refusal(how: Callable[[], object]) -> ObserveError:
    with pytest.raises(ObserveError) as refused:
        how()
    assert "has not ended" in str(refused.value), refused.value
    return refused.value


@pytest.mark.parametrize("first", [True, False], ids=["the_recorded_run", "the_rerun"])
def test_a_comparison_with_a_paused_run_is_refused_and_the_run_is_named(
    tmp_path: Path, repo: Path, first: bool
) -> None:
    done, stopped = whole(tmp_path, repo, "run-a"), paused(tmp_path, repo, "run-b")
    said = refusal(lambda: compare_runs(*((stopped, done) if first else (done, stopped))))
    assert said.context["run_id"] == "run-b"
    assert said.context["run_dir"] == str(stopped)
    # In plain words: what stopped it, when it may go on and the command that takes it on.
    assert "usage limit" in str(said) and "physgate resume" in str(said)
    assert said.context["resume_after"] == RESETS_AT


def test_a_variance_over_a_paused_run_is_refused_in_the_same_words(
    tmp_path: Path, repo: Path
) -> None:
    done, stopped = whole(tmp_path, repo, "run-a"), paused(tmp_path, repo, "run-b")
    compared = refusal(lambda: compare_runs(done, stopped))
    for runs in ([done, stopped], [stopped, done], [stopped]):
        said = refusal(lambda given=runs: measure_variance(given))  # type: ignore[misc]
        assert (type(said), str(said), said.context) == (
            type(compared),
            str(compared),
            compared.context,
        )


def test_a_run_cut_midway_is_not_compared(tmp_path: Path, repo: Path) -> None:
    done, killed = whole(tmp_path, repo, "run-a"), cut(whole(tmp_path, repo, "run-b"))
    for how in (lambda: compare_runs(done, killed), lambda: measure_variance([done, killed])):
        assert refusal(how).context["run_id"] == "run-b"


def test_no_rerun_is_made_of_a_run_that_has_not_ended(
    tmp_path: Path, repo: Path, brief: Path
) -> None:
    stopped = paused(tmp_path, repo, "run-a")
    driven: list[RerunPlan] = []
    given: dict[str, Any] = {
        "brief": brief,
        "target": repo,
        "install": tmp_path / "install",
        "review_root": tmp_path / "reviews",
        "driver": driven.append,
    }
    said = refusal(lambda: rerun(stopped, run_id="run-r", run_dir=tmp_path / "run-r", **given))
    assert said.context["run_id"] == "run-a"
    refusal(lambda: repeat_run(stopped, n=3, runs_dir=tmp_path / "repeats", **given))
    assert driven == []


def test_a_repeat_that_pauses_stops_the_repeats_and_no_variance_is_given(
    tmp_path: Path, repo: Path, brief: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, runs = whole(tmp_path, repo, "run-a"), tmp_path / "repeats"
    on_the_limit(monkeypatch)
    said = refusal(
        lambda: repeat_run(
            run,
            n=3,
            brief=brief,
            target=repo,
            install=tmp_path / "install",
            review_root=tmp_path / "reviews",
            runs_dir=runs,
            driver=fake_driver(runs, repo),
        )
    )
    assert said.context["run_id"] == "run-a-repeat-1"
    # The repeats are named by the command, so no run id is asked for: what reads them is named.
    assert "new run id" not in str(said) and "physgate variance --runs" in str(said)
    assert [p.name for p in runs.iterdir() if p.name.startswith("run-a")] == ["run-a-repeat-1"]


def halted_on(run: Path, reason: str) -> Path:
    """The run cut at its first session's end, and halted there for ``reason``."""
    log = cut(run) / "events.jsonl"
    last = json.loads(log.read_text().splitlines()[-1])
    halt = {k: last[k] for k in ("ts", "run_id", "gate_mode")}
    halt |= {"seq": last["seq"] + 1, "kind": "halted", "reason": reason, "detail": "it stopped"}
    with log.open("a") as out:
        out.write(json.dumps(halt) + "\n")
    return run


#: How a rerun can stop short, and whether its refusal offers another try and says it is kept.
#: One that stopped for a person may have parted there: trying again until one passes would hide it.
STOPPED: dict[str, tuple[Callable[[Path, Path, str], Path], bool, bool]] = {
    "on_the_usage_limit": (paused, True, False),
    "where_it_waits_for_a_person": (
        lambda root, _, run_id: held_on_its_plan(
            root / f"{run_id}-made", queue_decisions="act"
        ).rename(root / run_id),
        False,
        True,
    ),
    "on_a_refused_credential": (
        lambda root, repo, run_id: halted_on(whole(root, repo, run_id), "credential_refused"),
        False,
        False,
    ),
}


def held_on_its_plan(root: Path, **overrides: Any) -> Path:  # noqa: ANN401
    """A run whose plan's review failed: it ends there, or waits for a person where it acts."""
    root.mkdir(parents=True)
    given: dict[str, Any] = {
        "brief_sha256": hashlib.sha256(BRIEF.encode()).hexdigest(),
        "claude_version": "2.1.301",
        "endpoint": "http://127.0.0.1:9",
        "harness": HARNESS,
        "os_layer": Present(mechanism="seatbelt", claude_version="2.1.301"),
    }
    return review_rig.started(
        root,
        "on",
        review=lambda where: review_rig.reviewed(where, result=review_rig.result("fail")),
        **given,
        **overrides,
    )


@pytest.mark.parametrize("how", STOPPED)
def test_another_try_is_offered_for_a_rerun_the_usage_limit_paused_and_for_no_other(
    tmp_path: Path, repo: Path, brief: Path, how: str
) -> None:
    leaves, another, kept = STOPPED[how]
    # The run decided the same as the rerun does, so that only the stop is left between them.
    recorded = held_on_its_plan(tmp_path / "a") if kept else whole(tmp_path, repo, "run-a")
    made = tmp_path / "made"
    made.mkdir()
    given: dict[str, Any] = {
        "brief": brief,
        "target": tmp_path / "a" / "target" if kept else repo,
        "install": tmp_path / "install",
        "review_root": tmp_path / "reviews",
        "driver": lambda plan: leaves(made, repo, plan.run_id),
    }
    one = refusal(lambda: rerun(recorded, run_id="run-r", run_dir=made / "run-r", **given))
    assert ("make the rerun again under a new run id" in str(one)) is another
    assert ("is kept and is not replaced by another try" in str(one)) is kept
    assert "--compare-only" in str(one) and "only a rerun it has just made" not in str(one)
    # A repeat is named by the command, so its refusal never asks for a run id.
    repeat = refusal(lambda: repeat_run(recorded, n=3, runs_dir=made, **given))
    assert "run id" not in str(repeat) and "physgate variance --runs" in str(repeat)
    assert ("is kept and is not replaced by another try" in str(repeat)) is kept


def test_a_repeat_whose_plan_the_limit_stopped_is_not_said_to_be_taken_on(
    tmp_path: Path, repo: Path, brief: Path
) -> None:
    recorded, made = whole(tmp_path, repo, "run-a"), tmp_path / "made"
    made.mkdir()

    def stopped(plan: RerunPlan) -> None:
        _plan_failed(made, repo, plan.run_id, "usage_limit")

    said = refusal(
        lambda: repeat_run(
            recorded,
            n=2,
            brief=brief,
            target=repo,
            install=tmp_path / "install",
            review_root=tmp_path / "reviews",
            runs_dir=made,
            driver=stopped,
        )
    )
    assert "made again" in str(said) and "When this one has ended" not in str(said)
    assert "the repeats made before it" in str(said)


def test_the_commands_print_the_refusal_and_exit_2(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    done, stopped = whole(tmp_path, repo, "run-a"), paused(tmp_path, repo, "run-b")
    capsys.readouterr()
    assert main(["variance", "--runs", str(done), str(stopped)]) == 2
    out = capsys.readouterr()
    said = json.loads(out.err)
    assert out.out == "" and "has not ended" in said["error"] and said["run_id"] == "run-b"


def _plan_failed(root: Path, repo: Path, run_id: str, cause: str) -> Path:
    """A run whose plan call ended for ``cause``, as ``decompose`` leaves it."""
    failed = Outcome.model_validate(
        {
            "session_id": f"plan-{run_id}",
            "ok": False,
            "cause": cause,
            "detail": "the call ended with no plan",
            "plan": None,
            "usage": (),
            "model": "claude-sonnet-5",
            "num_turns": 1,
            "usage_limit": LIMIT if cause == "usage_limit" else None,
        }
    )
    library = root / "library"
    start_run(
        failed,
        config=config(run_id, repo),
        run_dir=root / run_id,
        target_repo=repo,
        library=library if library.exists() else build_fixture_library(library),
    ).close()
    return root / run_id


def test_a_run_whose_plan_call_failed_is_over_and_is_still_compared(
    tmp_path: Path, repo: Path
) -> None:
    a, b = (_plan_failed(tmp_path, repo, name, "no_result") for name in ("run-a", "run-b"))
    assert compare_runs(a, b).decisions is None
    assert measure_variance([a, b]).n == 2


def test_a_plan_the_usage_limit_stopped_is_made_again_and_not_resumed(
    tmp_path: Path, repo: Path
) -> None:
    a = _plan_failed(tmp_path, repo, "run-a", "no_result")
    b = _plan_failed(tmp_path, repo, "run-b", "usage_limit")
    for how in (lambda: compare_runs(a, b), lambda: measure_variance([a, b])):
        said = refusal(how)
        assert said.context["run_id"] == "run-b"
        assert "made again" in str(said) and "physgate resume" not in str(said)
        assert said.context["resume_after"] == RESETS_AT


def test_a_plan_the_limit_stopped_before_any_log_is_refused_the_same_way(
    tmp_path: Path, repo: Path, brief: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rounds of a reviewed plan that ended on the limit leave no run: only the exit says so."""
    recorded = read_manifest(whole(tmp_path, repo, "run-a")).config
    monkeypatch.setattr(decompose, "binary_version", lambda: recorded.claude_version)
    asked: list[str] = []

    def waiting(argv: list[str], registrations: object = None) -> int:
        asked.append(argv[0])
        return 75

    monkeypatch.setattr(physgate.cli, "main", waiting)
    plan = RerunPlan(
        recorded=recorded,
        brief=brief,
        run_id="run-r",
        run_dir=tmp_path / "run-r",
        target=repo,
        install=tmp_path / "install",
        review_root=tmp_path / "reviews",
    )
    said = refusal(lambda: through_the_command()(plan))
    assert asked == ["decompose"]
    assert said.context["run_id"] == "run-r" and "made again" in str(said)


def test_a_paused_run_resumed_to_its_end_is_compared(
    tmp_path: Path, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = whole(tmp_path, repo, "run-a")
    digest = hashlib.sha256(BRIEF.encode()).hexdigest()
    cfg = start(tmp_path, "run-b", repo, brief_sha256=digest)
    with pytest.MonkeyPatch.context() as patch:
        on_the_limit(patch)
        assert drive(tmp_path, cfg, repo) == "halted"
    assert drive(tmp_path, cfg, repo, resume=True) == "done"
    assert compare_runs(done, tmp_path / "run-b").rule == "exact_to_resume"
    assert measure_variance([done, tmp_path / "run-b"]).n == 2


@pytest.mark.parametrize(
    ("reason", "says"),
    [
        ("infrastructure_exhausted", "physgate resume"),
        ("credential_refused", "physgate resume"),
        ("disk_full", None),
    ],
)
def test_a_halt_a_resume_goes_on_from_is_no_end_and_one_that_nothing_lifts_is(
    tmp_path: Path, repo: Path, reason: str, says: str | None
) -> None:
    run = halted_on(whole(tmp_path, repo, "run-a"), reason)
    if says is None:
        require_ended(run)
    else:
        said = refusal(lambda: require_ended(run))
        assert reason in str(said) and says in str(said)


#: Logs earlier versions wrote, by the step each stands at, and whether that is an end.
OLDER = {
    "unit/evaluation/whole/recorded_runs/finished.jsonl": None,
    "unit/evaluation/whole/recorded_runs/records_a_sign_off_owed.jsonl": None,
    "unit/evaluation/whole/recorded_runs/acts_waiting_on_a_sign_off.jsonl": "wait",
    "unit/orchestrator/assumptions_off_golden/merged/events.jsonl": None,
    "unit/orchestrator/assumptions_off_golden/blocked/events.jsonl": None,
    "unit/orchestrator/recorded/run_done_with_a_rejected_role/events.jsonl": None,
    "unit/orchestrator/recorded/run_incomplete_after_a_rejected_first_sizing_pass/events.jsonl": (
        None
    ),
    "unit/manual/assembly_fixture/events.jsonl": "attempt",
}


@pytest.mark.parametrize("path", OLDER)
def test_a_log_an_earlier_version_wrote_is_read_and_its_end_known(
    tmp_path: Path, path: str
) -> None:
    shutil.copy(TESTS / path, tmp_path / "events.jsonl")
    if OLDER[path] is None:
        require_ended(tmp_path)
        return
    with pytest.raises(NotEndedError) as refused:
        require_ended(tmp_path)
    assert refused.value.context["next_step"] == OLDER[path]
    if OLDER[path] == "wait":
        assert "waits for a person" in str(refused.value)
