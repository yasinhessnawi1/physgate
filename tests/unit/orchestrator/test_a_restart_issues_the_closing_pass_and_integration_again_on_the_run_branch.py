"""A restart issues sizing's closing pass and integration's subtask again, on the run branch.

Over a run the real decomposition started in a real target repository: the closing pass and
integration's specifications list each domain module by id, so a restart's successors of the two
are issued the same text with the restarted module's listing line, and the closing pass's in
integration's list, written again by the same writer for the successor; nothing else changes. A
listing line the writer did not render is refused, and so is a text that names the old id
anywhere else.

The restart's commit is made as objects on the run branch's head, with no ref moved; the branch
is then moved to it only from the head it was made on, in its integration worktree, so the
next merge there starts from it.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_sizing_opens_and_closes_the_domain_work_and_integration_ends_it import (
    BOTH,
    BUDGET,
    DRIVE,
    FW,
    git,
    integrated,
    planned,
    sizing_registered,  # noqa: F401 - the autouse fixture, by name
    started,
)

from physgate.orchestrator.decompose import respecified
from physgate.orchestrator.events import SubtaskPlanned
from physgate.orchestrator.exceptions import DecompositionError, RunStateError
from physgate.orchestrator.merge import RunGit
from physgate.orchestrator.record import PlanEntry
from physgate.orchestrator.restart import GitSpecs
from physgate.reviewers.contract import issued_criteria

BRANCH = "physgate/run-a/run"


def _entry(line: SubtaskPlanned, *, new: str | None = None) -> PlanEntry:
    subtask = new or line.subtask_id
    return PlanEntry(
        subtask_id=subtask,
        spec_path=f".physgate/specs/{subtask}.md" if new else line.spec_path,
        assigned_role=line.assigned_role,
        module_dir=line.module_dir,
    )


def _run(tmp_path: Path) -> tuple[Path, Path, list[SubtaskPlanned]]:
    run_dir, repo = started(tmp_path, integrated([BUDGET, DRIVE, FW]), BOTH)
    return run_dir, repo, planned(run_dir)


def _issued(repo: Path, line: SubtaskPlanned) -> str:
    return git(repo, "show", f"{BRANCH}:{line.spec_path}")


def test_the_passes_are_issued_again_with_the_successor_s_lines_alone(tmp_path: Path) -> None:
    _, repo, lines = _run(tmp_path)
    budget, drive, fw, closing, integration = lines
    assert closing.module_dir == budget.module_dir and integration.assigned_role == "integration"
    successor = "drive-0a0b0c"
    renamed = {drive.subtask_id: (_entry(drive), _entry(drive, new=successor))}

    closing_was = _issued(repo, closing)
    closing_now = respecified(closing_was, renamed)
    assert f"`{drive.subtask_id}`" in closing_was and f"`{drive.subtask_id}`" not in closing_now
    assert f"`{successor}`" in closing_now
    changed = [
        (a, b)
        for a, b in zip(closing_was.split("\n"), closing_now.split("\n"), strict=True)
        if a != b
    ]
    assert len(changed) == 1
    assert issued_criteria(closing_now) == issued_criteria(closing_was)

    # Integration lists the closing pass as well: both are written again, with their paths.
    closing_new = "budget-0d0e0f"
    renamed[closing.subtask_id] = (_entry(closing), _entry(closing, new=closing_new))
    integration_was = _issued(repo, integration)
    integration_now = respecified(integration_was, renamed)
    changed = [
        (a, b)
        for a, b in zip(integration_was.split("\n"), integration_now.split("\n"), strict=True)
        if a != b
    ]
    assert len(changed) == 2
    assert all(f".physgate/specs/{successor}.md" in b or closing_new in b for _, b in changed)
    assert f"`{fw.subtask_id}`" in integration_now
    assert issued_criteria(integration_now) == issued_criteria(integration_was)


def test_a_listing_line_the_writer_did_not_render_is_refused(tmp_path: Path) -> None:
    _, repo, lines = _run(tmp_path)
    _, drive, _, closing, _ = lines
    renamed = {drive.subtask_id: (_entry(drive), _entry(drive, new="drive-0a0b0c"))}
    text = _issued(repo, closing)
    prefix = f"- `{drive.subtask_id}`: module "
    edited = text.replace(prefix + '"drive"', prefix + '"drive", and more')
    assert edited != text
    with pytest.raises(DecompositionError, match="renders"):
        respecified(edited, renamed)
    with pytest.raises(DecompositionError, match="other than on its listing line"):
        respecified(text + f"\nSee `{drive.subtask_id}`.\n", renamed)
    with pytest.raises(DecompositionError):
        respecified("no listing at all\n", renamed)


def test_the_restart_s_commit_moves_the_branch_only_from_its_parent(tmp_path: Path) -> None:
    run_dir, repo, lines = _run(tmp_path)
    _, drive, *_ = lines
    run = RunGit(repo=repo, run_dir=run_dir, run_id="run-a")
    specs = GitSpecs(run)
    parent = specs.head()
    assert parent == git(repo, "rev-parse", BRANCH).strip()
    path = f".physgate/specs/{drive.subtask_id}-x.md"
    commit = specs.commit(parent, {path: "the successor's text\n"}, "restart\n")
    # Objects only: the branch has not moved, and the commit holds the old tree and the new file.
    assert git(repo, "rev-parse", BRANCH).strip() == parent
    assert git(repo, "rev-parse", f"{commit}^").strip() == parent
    assert specs.read(commit, path) == "the successor's text\n"
    assert specs.read(commit, drive.spec_path) == specs.read(parent, drive.spec_path)
    with pytest.raises(RunStateError, match="moved"):
        specs.move("f" * 40, commit)
    specs.move(parent, commit)
    assert specs.head() == commit
    # The integration worktree moved with it, clean, so the next merge starts from the commit.
    assert (run.integration / path).read_text() == "the successor's text\n"
    assert git(run.integration, "status", "--porcelain").strip() == ""
    with pytest.raises(RunStateError, match="moved"):
        specs.move(parent, commit)
