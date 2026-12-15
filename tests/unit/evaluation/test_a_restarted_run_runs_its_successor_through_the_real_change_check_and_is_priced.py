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
import subprocess
from pathlib import Path
from typing import Any

import pytest
from observe_rig import FakeSession, Gate, Reviewer, start, target_repo

from physgate.cli import main
from physgate.evaluation import evidence
from physgate.evaluation.observe.cost import CostLine
from physgate.evaluation.observe.exceptions import RerunError
from physgate.evaluation.observe.rerun import rerun
from physgate.orchestrator import stop_signals
from physgate.orchestrator.apply import GitChangeChecker, StoreKeeper
from physgate.orchestrator.budget import REPAIR_BUDGET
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
from physgate.orchestrator.run_config import RunConfig, load_run_config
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
    # The first module's every review fails and it goes to a person; every later review passes.
    reviewer = Reviewer(model="claude-opus-5-5", fails=REPAIR_BUDGET)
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

    # A tracked file changed in the integration worktree stops the branch's fast-forward, so the
    # restart is refused before anything is written; an untracked file there does not stop it.
    integration = run_dir / "worktrees" / "_integration"
    (integration / "left-by-a-gate.txt").write_text("untracked\n")
    tracked = (
        integration
        / subprocess.run(
            ["git", "ls-files"], cwd=integration, check=True, capture_output=True, text=True
        ).stdout.split()[0]
    )
    kept = tracked.read_bytes()
    tracked.write_bytes(kept + b"changed\n")
    status, said = _main(capsys, [*restart, "--dry-run"])
    assert status == 2 and "cannot be moved" in said["error"], said
    assert "(worktrees/_integration in the run directory)" in said["error"]
    tracked.write_bytes(kept)
    # The file's bytes are back and its time is not: a plain `git status` would rewrite the
    # worktree's index to refresh it. A dry run's look takes no optional lock and rewrites none.
    index = Path(
        subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-path", "index"],
            cwd=integration,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    )
    before = index.read_bytes()

    # The dry run prints what it would do and its digest, and says a person rejected it.
    status, said = _main(capsys, [*restart, "--dry-run"])
    assert status == 0, said
    assert index.read_bytes() == before
    shown = said["would_restart"]
    assert shown["ended"].startswith("rejected by a person")
    assert shown["rejected_with"] == json.dumps("not this way")
    # The real call is killed between its line and its move of the run branch.
    head = head_of(repo, f"physgate/{cfg.run_id}/run")
    real_move = GitSpecs.move

    resume = ["resume", "--run-dir", str(run_dir), "--target", str(repo)]
    resume += ["--install", str(tmp_path / "install"), "--review-root", str(tmp_path / "reviews")]
    refused: list[tuple[int, str]] = []

    def killed(self: GitSpecs, parent: str, commit: str) -> None:
        # While the restart holds the run's lock, a resume started now is refused before it
        # looks at the run: it cannot make the move first and leave this one moving a moved
        # branch.
        status = main(resume)
        refused.append((status, capsys.readouterr().err))
        assert head_of(repo, f"physgate/{cfg.run_id}/run") == parent
        raise KeyboardInterrupt

    monkeypatch.setattr(GitSpecs, "move", killed)
    monkeypatch.setattr(stop_signals, "DRIVER_WAIT_S", 0.2)
    with pytest.raises(KeyboardInterrupt):
        main([*restart, "--sha256", shown["sha256"]])
    monkeypatch.setattr(GitSpecs, "move", real_move)
    ((status, err),) = refused
    assert status == 2 and "another command is driving this run" in err, err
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
    printed_cost = capsys.readouterr()
    assert priced in (0, 1), printed_cost.err  # 1: a lower bound, as any fake-session run's
    # The command prints the line with two fields of its own: where it was appended, and its
    # basis in words.
    shown_line = json.loads(printed_cost.out)
    del shown_line["appended_to"], shown_line["basis_label"]
    line_of = CostLine.model_validate_json(json.dumps(shown_line))
    model_of = {c.attribution: c.model for c in line_of.calls}
    by_subtask = {e.session_id: e.subtask_id for e in ended}
    ran = {
        by_subtask[a.split(":", 1)[1]]: m for a, m in model_of.items() if a.startswith("session:")
    }
    assert ran[line.successor] == ran[first]  # priced at its role's model, as its predecessor
    # The Evidence screen groups the same line's sessions by role: the successor's under its own.
    log = list(read_events(run_dir / "events.jsonl"))
    grouped = evidence._spend(
        evidence._Run(0, cfg.run_id, run_dir, load_run_config(run_dir / "run.json"), log, "m"),
        line_of,
    )
    role = state.subtasks[line.successor].plan.assigned_role
    roles = grouped["roles"]
    assert isinstance(roles, list)
    (group,) = [g for g in roles if g["role"] == role]
    assert line.successor in {row["subtask_id"] for row in group["sessions"]}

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
