"""A target whose ignore rules would leave out a file the harness commits is refused at the start.

The harness commits into a run's worktrees with ``git add``, which leaves out whatever the
target's ignore rules match, without a word: a ``lib/`` line (common in a Python project) drops
the series writer, ``*.json`` every interface contract and node proposal, ``*.net`` a module's
netlist. Each was seen only after the calls were paid. ``decompose`` asks git first, by the rules
of the commit the run starts from, and refuses with each path and the rule that drops it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
from orch_helpers import CLEAN_HARNESS

from physgate.cli import main
from physgate.orchestrator import git as git_module
from physgate.orchestrator.exceptions import GitError, RunStateError
from physgate.orchestrator.git import commit_all, common_dir, git, ignored_paths
from physgate.orchestrator.merge import RunGit, committed_paths, require_nothing_ignored

EXAMPLES = Path(__file__).resolve().parents[3] / "src" / "physgate" / "orchestrator" / "examples"
WRITER = ".physgate/lib/series_writer.py"
LIBRARY = [Path(WRITER), Path("knowledge/electrical/standards.md")]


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


def _target(root: Path, files: dict[str, str]) -> tuple[Path, str]:
    """A repository of one commit holding ``files``, and that commit."""
    repo = root / "target"
    repo.mkdir()
    for name, text in {"README.md": "a target\n", **files}.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    _git(repo, "init", "-q", "-b", "master")
    _git(repo, "add", "--force", "-A")
    _git(repo, "commit", "-q", "-m", "a target")
    return repo, _git(repo, "rev-parse", "HEAD")


def _dropped(repo: Path, commit: str) -> dict[str, str]:
    """What the start check says is dropped, by path, or nothing."""
    try:
        require_nothing_ignored(repo, commit, LIBRARY)
    except RunStateError as exc:
        lines = exc.context["ignored"].split("; ")
        return dict(line.split(" by ", 1) for line in lines)
    return {}


# --- what is asked of git -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rule", "dropped"),
    [
        ("lib/", WRITER),
        ("*.py", WRITER),
        ("standards.md", "knowledge/electrical/standards.md"),
        (".physgate/", ".physgate/specs/"),
        ("specs", ".physgate/specs/"),
        ("*.json", ".physgate/interfaces/"),
        ("*.json", ".physgate/proposals/"),
        ("*.json", ".physgate/completion/declaration.json"),
        ("decisions.json", ".physgate/completion/decisions.json"),
        ("disputes/", ".physgate/disputes/"),
        ("find", ".physgate/find/"),
        ("*.net", ".net"),
        ("*.csv", ".csv"),
        ("*.step", ".step"),
        ("*.STL\n*.stl", ".stl"),
        ("exports/", "/exports/"),
        ("modules/", "modules/"),
    ],
)
def test_a_rule_that_drops_a_path_the_harness_commits_is_refused_by_that_path_and_rule(
    tmp_path: Path, rule: str, dropped: str
) -> None:
    repo, commit = _target(tmp_path, {".gitignore": f"# a project's own\n{rule}\n"})
    found = {path: by for path, by in _dropped(repo, commit).items() if dropped in path}
    assert found, f"{rule} was not refused for {dropped}"
    assert all(rule.splitlines()[-1] in by and ".gitignore" in by for by in found.values()), found


@pytest.mark.parametrize(
    "rules",
    [
        "",
        "__pycache__/\n*.pyc\n.venv/\ndist/\n",
        "/lib/\n",  # a folder of the target's own, at its top alone
        "lib/\n!.physgate/lib/\n",  # taken back by a later rule
        "*.json\n!.physgate/**/*.json\n!modules/**/*.json\n",
    ],
)
def test_a_target_whose_rules_drop_none_of_them_passes(tmp_path: Path, rules: str) -> None:
    repo, commit = _target(tmp_path, {".gitignore": rules})
    assert _dropped(repo, commit) == {}


@pytest.mark.parametrize(
    "rules", ["lib/\n", "specs\n", ".physgate/\n", ".physgate\n", ".*\n!.gitignore\n"]
)
def test_the_lines_the_refusal_names_take_the_harness_s_folder_back(
    tmp_path: Path, rules: str
) -> None:
    # git looks at nothing below an ignored folder, so the folder is taken back first.
    repo, commit = _target(tmp_path, {".gitignore": rules})
    with pytest.raises(RunStateError) as refused:
        require_nothing_ignored(repo, commit, LIBRARY)
    lines = re.findall(r"!\.physgate/\S*", str(refused.value))
    (repo / ".gitignore").write_text(rules + "".join(f"{line}\n" for line in lines))
    _git(repo, "commit", "-q", "-a", "-m", "what the refusal says")
    assert _dropped(repo, _git(repo, "rev-parse", "HEAD")) == {}, lines


def test_a_rule_below_the_top_and_one_in_the_repository_s_own_exclude_file_are_read(
    tmp_path: Path,
) -> None:
    repo, commit = _target(tmp_path, {".physgate/.gitignore": "lib\n"})
    assert set(_dropped(repo, commit)) == {WRITER}
    (repo / ".physgate" / ".gitignore").write_text("")
    _git(repo, "commit", "-q", "-a", "-m", "no rule")
    commit = _git(repo, "rev-parse", "HEAD")
    assert _dropped(repo, commit) == {}
    # Every worktree of the repository reads this file, the run's among them.
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text("series_writer.py\n")
    assert set(_dropped(repo, commit)) == {WRITER}


def test_the_rules_are_the_start_commit_s_and_not_the_target_s_checkout_s(tmp_path: Path) -> None:
    # The run's worktrees hold the start commit's rules, whatever lies in the target's checkout.
    repo, commit = _target(tmp_path, {".gitignore": "lib/\n"})
    (repo / ".gitignore").write_text("")
    assert set(_dropped(repo, commit)) == {WRITER}
    _git(repo, "commit", "-q", "-a", "-m", "no rule")
    (repo / ".gitignore").write_text("lib/\n")
    assert _dropped(repo, _git(repo, "rev-parse", "HEAD")) == {}


def test_a_file_the_commit_already_holds_is_not_dropped(tmp_path: Path) -> None:
    # git goes on tracking a file its rules match, so a target that ships the writer holds it.
    repo, commit = _target(tmp_path, {".gitignore": "lib/\n", WRITER: "the writer\n"})
    assert _dropped(repo, commit) == {}


def test_the_check_says_what_the_harness_s_own_commit_then_does(tmp_path: Path) -> None:
    # Held against the real commit: every asked path written in the run's worktree is left out of
    # the commit exactly where the check named it.
    rules = "lib/\n*.net\n!modules/a/exports/*.net\nspecs/*\n!specs/*.md\ndisputes\n"
    repo, commit = _target(tmp_path, {".gitignore": rules})
    run = RunGit(repo=repo, run_dir=tmp_path / "run", run_id="r1")
    run.open_run_branch(commit)
    asked = committed_paths(LIBRARY)
    named = {one.path for one in ignored_paths(repo, commit, asked)}
    for path in asked:
        (run.integration / path).parent.mkdir(parents=True, exist_ok=True)
        (run.integration / path).write_text("x\n")
    made = commit_all(run.integration, "all of it\n", linked=True, common=common_dir(repo))
    held = set(git(repo, "ls-tree", "-r", "--name-only", made).splitlines())
    assert named == set(asked) - held
    assert named and named != set(asked)


@pytest.mark.parametrize("answer", ["", "\0\0\0.physgate/lib/other.py\0"])
def test_a_question_git_does_not_answer_whole_is_an_error_and_not_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    # git's exit code says "none ignored" and "failed" alike to a caller that takes both.
    repo, commit = _target(tmp_path, {".gitignore": "lib/\n"})
    real = git_module.git

    def cut_short(cwd: Path, *args: str, **kwargs: Any) -> str:  # noqa: ANN401
        return answer if args[0] == "check-ignore" else real(cwd, *args, **kwargs)

    monkeypatch.setattr(git_module, "git", cut_short)
    raised: Exception | None = None
    try:
        ignored_paths(repo, commit, [WRITER])
    except GitError as exc:
        raised = exc
    assert raised is not None, "an answer cut short was read as nothing ignored"
    assert "did not say" in str(raised)


# --- the command --------------------------------------------------------------------------------


def _command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Path, **changed: object
) -> tuple[list[str], list[object]]:
    """A decompose of ``repo``, and the list its model call would be noted in, never made."""
    params = json.loads((EXAMPLES / "params.api_key.json").read_text())
    # The stand-in binary below predates the OS layer's pin: allowed absent, for development.
    params["os_layer_absent"] = "allow"
    params["design_review"] = "off"  # no reviewer is built, so the call is the next thing paid
    (tmp_path / "params.json").write_text(json.dumps(params | changed))
    (tmp_path / "brief.md").write_text("a brief\n")
    binary = tmp_path / "bin" / "claude"
    binary.parent.mkdir()
    binary.write_text('#!/bin/sh\necho "2.1.283 (Claude Code)"\n')
    binary.chmod(0o755)
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(binary))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-not-a-key")
    called: list[object] = []

    def paid(*args: object, **_kwargs: object) -> None:
        called.append(args)
        msg = "the model call was made"
        raise RunStateError(msg)

    monkeypatch.setattr("physgate.orchestrator.cli.decompose_in_rounds", paid)
    argv = ["decompose", str(tmp_path / "brief.md"), "--seed", "1", "--run-id", "r1"]
    argv += ["--params", str(tmp_path / "params.json"), "--target", str(repo)]
    argv += ["--run-dir", str(tmp_path / "run")]
    return argv, called


def test_decompose_refuses_the_target_before_its_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, _ = _target(tmp_path, {".gitignore": "lib/\n"})
    argv, called = _command(tmp_path, monkeypatch, repo)
    assert main(argv) == 2
    said = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert called == [], said
    assert "ignore rules" in said["error"], said
    assert WRITER in said["ignored"] and "lib/" in said["ignored"]
    assert not (tmp_path / "run").exists()
    # The same target without the rule goes on to the call.
    (repo / ".gitignore").write_text("dist/\n")
    _git(repo, "commit", "-q", "-a", "-m", "no such rule")
    main(argv)
    assert len(called) == 1, capsys.readouterr().err


@pytest.mark.parametrize("skills", ["on", "off"])
def test_a_rule_on_the_skill_files_is_refused_only_where_the_run_commits_them(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    skills: str,
) -> None:
    # What an ablation run asks of its machine (a clean checkout, the OS layer, a reviewer) is held
    # by tests of its own; here it is taken as met, so that the target's check is reached.
    monkeypatch.setattr("physgate.orchestrator.cli.harness_state", lambda _root: CLEAN_HARNESS)
    monkeypatch.setattr("physgate.orchestrator.cli.refusals", lambda _facts: [])
    # Under skills: off decomposition leaves the skill files out itself, so no commit loses one.
    repo, _ = _target(tmp_path, {".gitignore": "skill.md\n"})
    argv, called = _command(tmp_path, monkeypatch, repo, skills=skills, ablation=skills == "off")
    main(argv)
    said = capsys.readouterr().err
    assert len(called) == (1 if skills == "off" else 0), said
    assert ("ignore rules" in said) == (skills == "on"), said
