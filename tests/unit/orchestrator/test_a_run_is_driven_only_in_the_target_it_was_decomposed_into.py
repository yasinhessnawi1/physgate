"""``run`` and ``resume`` refuse a target that is not the repository the run was decomposed into.

Another repository may hold a run branch of the same name: a second run of the same id, or an
older copy of the target. Asked there, the harness found the branch at another commit, took its
own run branch for moved, and halted the run with an incident no command resolves, though nothing
was wrong with the run. The run's own integration worktree says which repository it is of, so the
target is held to that first, before anything is moved, started or written.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeGate, FakeReviewer, Rig, plan
from test_the_physgate_command_starts_and_decides import _run_args, fake_binary

from physgate.cli import main
from physgate.orchestrator import cli
from physgate.orchestrator.cli import Registrations
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.merge import RunGit
from physgate.orchestrator.run_config import load_run_config


class WentOnError(Exception):
    """The command got as far as driving the run."""


def _git(repo: Path, *args: str) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.devnull,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    done = subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)
    return done.stdout.decode().strip()


def _repo(path: Path, text: str) -> Path:
    path.mkdir()
    (path / "README.md").write_text(text)
    _git(path, "init", "-q", "-b", "master")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "a target")
    return path


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RunGit:
    """A decomposed run whose run branch and integration worktree are of ``tmp_path/target-a``."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(fake_binary(tmp_path, "2.1.272")))
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)

    def driven(self: Loop, *_args: Any, **_kwargs: Any) -> Any:  # noqa: ANN401
        raise WentOnError

    monkeypatch.setattr(Loop, "run", driven)
    monkeypatch.setattr(Loop, "resume", driven)
    rig = Rig(tmp_path / "run")
    loop = rig.open()
    loop.start(plan("s1"))
    loop.close()
    layout = RunGit(
        repo=_repo(tmp_path / "target-a", "a\n").resolve(),
        run_dir=rig.run_dir.resolve(),
        run_id=load_run_config(rig.run_dir / "run.json").run_id,
    )
    layout.open_run_branch("HEAD")
    return layout


def _drive(tmp_path: Path, command: str, target: Path) -> int | str:
    """The command's exit code, or ``drove`` where it got as far as driving the run."""
    args = [command, *_run_args(tmp_path)[1:]]
    args[args.index("--target") + 1] = str(target)
    registrations = Registrations(gate=FakeGate(), reviewers={"electrical": FakeReviewer()})
    try:
        return main(args, registrations)
    except WentOnError:
        return "drove"


def _other(tmp_path: Path, run: RunGit, which: str) -> Path:
    if which == "a second run of the same id":
        other = _repo(tmp_path / "target-b", "b\n")
        RunGit(repo=other, run_dir=tmp_path / "run-b", run_id=run.run_id).open_run_branch("HEAD")
        return other
    if which == "an older copy of the target":
        shutil.copytree(run.repo, tmp_path / "copy")
        return tmp_path / "copy"
    if which == "a repository without the run branch":
        return _repo(tmp_path / "plain", "c\n")
    (tmp_path / "folder").mkdir()
    return tmp_path / "folder"


@pytest.mark.parametrize("command", ["run", "resume"])
@pytest.mark.parametrize(
    "which",
    [
        "a second run of the same id",
        "an older copy of the target",
        "a repository without the run branch",
        "no repository",
    ],
)
def test_another_target_is_refused_before_the_run_is_touched(
    tmp_path: Path,
    run: RunGit,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
    which: str,
) -> None:
    moves: list[object] = []
    monkeypatch.setattr(cli, "finish_move", lambda *args: moves.append(args))
    other = _other(tmp_path, run, which)
    log = (run.run_dir / "events.jsonl").read_bytes()
    assert _drive(tmp_path, command, other) == 2
    said = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert "not the repository this run was decomposed into" in said["error"], said
    assert said["target"] == str(other.resolve())
    assert moves == [], "a move was made in another repository"
    assert (run.run_dir / "events.jsonl").read_bytes() == log
    # The run is as it was: its own target drives it.
    assert _drive(tmp_path, command, run.repo) == "drove"


def test_a_linked_worktree_of_the_target_is_the_same_repository(
    tmp_path: Path, run: RunGit
) -> None:
    _git(run.repo, "worktree", "add", "-q", "--detach", str(tmp_path / "linked"))
    assert _drive(tmp_path, "resume", tmp_path / "linked") == "drove"


def test_a_run_whose_integration_worktree_is_gone_is_not_judged_by_it(
    tmp_path: Path, run: RunGit
) -> None:
    # A finished run's worktrees may have been removed: nothing then says whose it is.
    shutil.rmtree(run.integration)
    run.require_own_target()
    assert _drive(tmp_path, "resume", run.repo) == "drove"


def test_the_check_alone_refuses_another_repository(tmp_path: Path, run: RunGit) -> None:
    run.require_own_target()
    other = _other(tmp_path, run, "a second run of the same id")
    with pytest.raises(RunStateError, match="not the repository this run was decomposed into"):
        RunGit(repo=other, run_dir=run.run_dir, run_id=run.run_id).require_own_target()
