"""A restarted run, over real git: the command, the real change check, the readers, a rerun.

A fake-session run that acts on decisions, over a real target repository, the real change
checker, merger and store: its first module fails every attempt, and a person rejects it, so the
run ends ``incomplete``. ``physgate restart-role`` is run as a person runs it, the dry run first;
the real call is killed after it wrote its line and before it moved the run branch, and the
move the next drive makes first (as ``run`` and ``resume`` do) finishes it. The resumed run
gives the successor a session whose change check reads the successor's directory from the
restart line, merges it, and ends ``done``. ``physgate trace`` and ``physgate cost`` read the run,
successor's session and all; a rerun of it is refused.

A restart while the module's item is still open to a person is refused, and says so.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from observe_rig import FakeSession, Gate, Reviewer, start, target_repo

from physgate.cli import main
from physgate.evaluation.observe.exceptions import RerunError
from physgate.evaluation.observe.rerun import rerun
from physgate.orchestrator.apply import GitChangeChecker, StoreKeeper
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.cli import module_dirs_of
from physgate.orchestrator.escalation import bind
from physgate.orchestrator.events import (
    IntegrationGateRan,
    OsLayerChecked,
    SessionEnded,
    SubtaskRestarted,
    read_events,
)
from physgate.orchestrator.git import head_of
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.merge import GitMerger, RunGit
from physgate.orchestrator.queue import (
    PersonDecision,
    ShownItem,
    read_queue,
    record_decision,
    statuses_now,
)
from physgate.orchestrator.replay import replay
from physgate.orchestrator.restart import GitSpecs, finish_move
from physgate.orchestrator.run_config import RunConfig
from physgate.orchestrator.waiting import printed_step
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")
BRIEF = "Build two modules.\n"
NOTE = "Keep the gain below 2; the brief's 20 is a typo."


def _drive(root: Path, cfg: RunConfig, repo: Path, reviewer: Reviewer, *, first: bool) -> str:
    """One process over the real ports, its change checker's map built as the command builds it."""
    run_dir = root / cfg.run_id
    run = RunGit(repo=repo, run_dir=run_dir, run_id=cfg.run_id)
    # As ``run`` and ``resume`` do before anything else: a restart's owed move is made first.
    finish_move(GitSpecs(run), run_dir)
    keeper = StoreKeeper(run, run_dir / "store")
    loop = Loop(
        config=cfg,
        run_dir=run_dir,
        gate=Gate(),
        reviewers={name: reviewer for name in cfg.models.reviewers},
        dispatcher=FakeSession(run),
        changes=GitChangeChecker(
            run, run_dir / "store", module_dirs_of(read_events(run_dir / "events.jsonl"))
        ),
        merger=GitMerger(run, removal_timeout_s=60.0),
        graph=keeper,
        escalation=bind("rules"),
        material=CanaryCheck(held_out=frozenset(), review_material=frozenset()),
        sleep=lambda _: None,
    )
    loop.record.emit(OsLayerChecked(**loop.record.envelope(), state=PRESENT, as_recorded=True))
    try:
        return (loop.run() if first else loop.resume()).kind
    finally:
        loop.close()
        keeper.close()


def _reject(run_dir: Path) -> None:
    view = read_queue(run_dir)
    item = view.open_items()[0]
    record_decision(
        run_dir,
        item.item_id,
        person=PersonDecision(verb="reject", note="not this way"),
        resolved_by="person",
        shown=ShownItem(
            item_sha256=view.digests[item.item_id],
            trajectories=statuses_now(run_dir, item.item_id),
        ),
    )


def _main(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict[str, Any]]:
    capsys.readouterr()
    status = main(argv)
    captured = capsys.readouterr()
    text = captured.out if status == 0 else captured.err
    return status, json.loads(text) if text.strip() else {}


def test_a_restarted_run_runs_its_successor_through_the_real_change_check_and_is_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = target_repo(tmp_path)
    digest = hashlib.sha256(BRIEF.encode()).hexdigest()
    cfg = start(
        tmp_path,
        "run-r",
        repo,
        brief_sha256=digest,
        queue_decisions="act",
        os_layer=PRESENT,
    )
    run_dir = tmp_path / cfg.run_id
    # The first module's five reviews fail and it goes to a person; every later review passes.
    reviewer = Reviewer(model="claude-opus-5-5", fails=5)
    assert _drive(tmp_path, cfg, repo, reviewer, first=True) == "done"
    state = replay(read_events(run_dir / "events.jsonl"))
    first, second = state.order
    assert state.subtasks[first].status == "escalated"
    restart = ["restart-role", "--run-dir", str(run_dir), "--target", str(repo)]
    restart += ["--subtask", first, "--note", NOTE, "--by", "a person"]

    # While the module's item is open to a person, a restart is refused, and says why.
    status, said = _main(capsys, [*restart, "--dry-run"])
    assert status == 2 and "decision" in said["error"]

    _reject(run_dir)
    assert _drive(tmp_path, cfg, repo, reviewer, first=False) == "done"
    state = replay(read_events(run_dir / "events.jsonl"))
    assert state.subtasks[first].status == "rejected"
    printed, code = printed_step("done", state)
    assert (printed["step"], code) == ("incomplete", 1)

    # The dry run prints what it would do and its digest, and says a person rejected it.
    status, said = _main(capsys, [*restart, "--dry-run"])
    assert status == 0, said
    shown = said["would_restart"]
    assert shown["ended"].startswith("rejected by a person")
    assert shown["rejected_with"] == json.dumps("not this way")
    # The real call is killed between its line and its move of the run branch.
    head = head_of(repo, f"physgate/{cfg.run_id}/run")
    real_move = GitSpecs.move

    def killed(self: GitSpecs, parent: str, commit: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(GitSpecs, "move", killed)
    with pytest.raises(KeyboardInterrupt):
        main([*restart, "--sha256", shown["sha256"]])
    monkeypatch.setattr(GitSpecs, "move", real_move)
    (line,) = [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, SubtaskRestarted)]
    assert head_of(repo, f"physgate/{cfg.run_id}/run") == head == line.parent

    # The next drive makes the owed move, then runs the successor through the real change check.
    assert _drive(tmp_path, cfg, repo, reviewer, first=False) == "done"
    assert head_of(repo, f"physgate/{cfg.run_id}/run") != line.parent
    state = replay(read_events(run_dir / "events.jsonl"))
    assert [state.subtasks[s].status for s in state.order] == ["done", "done"]
    assert state.order == [line.successor, second]
    assert isinstance(state.integration, IntegrationGateRan)
    assert printed_step("done", state) == ({"step": "done"}, 0)
    issued = (run_dir / "worktrees" / "_integration" / line.spec_path).read_text()
    assert json.dumps(NOTE) in issued
    ended = [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, SessionEnded)]
    assert line.successor in {e.subtask_id for e in ended}

    # The readers read it whole: the successor's session is traced, and priced at its role.
    status, traced = _main(capsys, ["trace", "--run-dir", str(run_dir)])
    assert status == 0, traced
    assert line.successor in json.dumps(traced["sessions"])
    capsys.readouterr()
    priced = main(["cost", "--run-dir", str(run_dir), "--prices", "2026-09-27"])
    err = capsys.readouterr().err
    assert priced in (0, 1), err  # 1 says a lower bound, as any fake-session run's; 2 refuses

    # A rerun cannot make the person's change again: it is refused, before anything runs.
    with pytest.raises(RerunError, match="restarted"):
        rerun(
            run_dir,
            brief=tmp_path / "no-brief",
            run_id="run-again",
            run_dir=tmp_path / "run-again",
            target=repo,
            install=tmp_path / "install",
            review_root=tmp_path / "reviews",
        )
