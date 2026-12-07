"""The plan's review runs at the run's plan-review effort and output limit, and nothing else does.

A run may name ``plan_review_effort`` and ``plan_review_max_output_tokens``. Where it names
them, the design reviewer's session is spawned with that ``--effort`` and that
``CLAUDE_CODE_MAX_OUTPUT_TOKENS``; a paired role review and the decomposition call keep the
run's own. Where it names neither, the plan's review is spawned exactly as before, with the
run's own.

The session is a stand-in executable that writes what it was given; the decomposition call is
stopped at its spawn, where what it would have been given is read.
"""

from __future__ import annotations

import json
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from orch_helpers import make_config
from startup_stand_in import stand_in_spawn_env

import physgate.reviewers.claude as claude
from physgate.orchestrator import decompose
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.dispatch import Installed
from physgate.orchestrator.run_config import ModelStrings, RunConfig
from physgate.reviewers.claude import (
    ClaudeReviewer,
    ReviewerSetup,
    claude_reviewers,
    design_reviewer,
)
from physgate.reviewers.packet import WORKTREE_NAME, Packet
from physgate.reviewers.rubric import Rubric

#: The stand-in session: writes the arguments and the output limit it was spawned with.
STANDIN = r"""
import json, os, sys
config = os.environ["CLAUDE_CONFIG_DIR"]
with open(os.path.join(os.path.dirname(config), "given.json"), "w") as out:
    json.dump(
        {"argv": sys.argv[1:], "cap": os.environ.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS")}, out
    )
sys.exit(0)
"""

MODELS = ModelStrings(
    decomposition="claude-sonnet-5",
    roles={"electrical": "claude-sonnet-5"},
    reviewers={"electrical": "claude-opus-5-5", "design": "claude-opus-5-5"},
)


def _config(**bounds: Any) -> RunConfig:  # noqa: ANN401 - the plan review's bounds, if any
    return make_config(
        models=MODELS, design_review="on", effort="high", max_output_tokens=64000, **bounds
    )


def _setup(tmp_path: Path, config: RunConfig, monkeypatch: pytest.MonkeyPatch) -> ReviewerSetup:
    binary = tmp_path / "bin" / "claude"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text(f"#!{sys.executable}\n{STANDIN}")
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)

    def rubric(_library: Path, role: str) -> Rubric:
        return Rubric(role=role, text="r", sha256="0" * 64)

    monkeypatch.setattr(claude, "load_rubric", rubric)
    return ReviewerSetup.of_run(
        config,
        review_root=tmp_path / "rs",
        repo=tmp_path / "repo",
        install_bin=tmp_path / "install" / "bin" / "x",
        binary=str(binary),
        base_url=None,
        credential=Credential(mode="api_key", secret="not-a-key"),
        library=tmp_path / "harness",
    )


def _spawned(tmp_path: Path, reviewer: ClaudeReviewer, name: str) -> tuple[str, str | None]:
    """The ``--effort`` and the output limit ``reviewer``'s session was spawned with."""
    read = tmp_path / name / "read"
    (read / WORKTREE_NAME).mkdir(parents=True)
    sdir = tmp_path / name / "session"
    (sdir / "config").mkdir(parents=True)
    installed = Installed(settings="s", config="c", spawn_args=(), spawn_env=stand_in_spawn_env())
    packet = cast(Packet, SimpleNamespace(read_root=str(read)))
    reviewer._spawn(packet, sdir, installed, "sid", prompt="p", schema={})
    given = json.loads((sdir / "given.json").read_text())
    argv: list[str] = given["argv"]
    # The process record carries the argv it was spawned with: the effort is recorded there.
    process = json.loads((sdir / "process.json").read_text())
    assert process["argv"][1:] == argv
    return argv[argv.index("--effort") + 1], given["cap"]


def _plan_reviewer(setup: ReviewerSetup, config: RunConfig) -> ClaudeReviewer:
    built = design_reviewer(setup, config)
    assert built is not None
    return built


def test_a_run_that_names_neither_reviews_its_plan_at_the_run_s_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config()
    assert config.plan_review_effort is None and config.plan_review_max_output_tokens is None
    setup = _setup(tmp_path, config, monkeypatch)
    assert _spawned(tmp_path, _plan_reviewer(setup, config), "plan") == ("high", "64000")


def test_a_run_that_names_both_reviews_its_plan_at_them_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(plan_review_effort="medium", plan_review_max_output_tokens=128000)
    setup = _setup(tmp_path, config, monkeypatch)
    plan = _plan_reviewer(setup, config)
    assert _spawned(tmp_path, plan, "plan") == ("medium", "128000")
    # The paired role review is built from the same setup, after the plan's, and keeps the run's.
    role = claude_reviewers(setup)["electrical"]
    assert isinstance(role, ClaudeReviewer)
    assert _spawned(tmp_path, role, "role") == ("high", "64000")
    # The setup the run's reviewers share is not changed by building the plan's.
    assert (setup.effort, setup.max_output_tokens) == ("high", 64000)


@pytest.mark.parametrize(
    ("bounds", "expected"),
    [
        ({"plan_review_effort": "low"}, ("low", "64000")),
        ({"plan_review_max_output_tokens": 32000}, ("high", "32000")),
    ],
)
def test_each_bound_is_taken_alone_and_the_other_stays_the_run_s(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bounds: dict[str, Any],
    expected: tuple[str, str],
) -> None:
    config = _config(**bounds)
    setup = _setup(tmp_path, config, monkeypatch)
    assert _spawned(tmp_path, _plan_reviewer(setup, config), "plan") == expected


class _Spawned(Exception):  # noqa: N818 - not an error: the call stopped where it was spawned
    """The decomposition call, stopped at its spawn, with what it was given."""

    def __init__(self, argv: list[str], env: dict[str, str]) -> None:
        super().__init__("spawned")
        self.argv = argv
        self.env = env


def test_the_decomposition_call_keeps_the_run_s_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(plan_review_effort="low", plan_review_max_output_tokens=8000)

    def run(argv: list[str], **given: Any) -> object:  # noqa: ANN401 - subprocess.run's own
        raise _Spawned(argv, given["env"])

    monkeypatch.setattr(decompose, "claude_binary", lambda: str(tmp_path / "claude"))
    monkeypatch.setattr(decompose, "binary_version", lambda _binary: config.claude_version)
    monkeypatch.setattr(
        decompose,
        "subprocess",
        SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired),
    )
    with pytest.raises(_Spawned) as spawned:
        decompose.call(
            "Build a robot.\n",
            config=config,
            workdir=tmp_path / "call",
            base_url=None,
            credential=Credential(mode="api_key", secret="not-a-key"),
        )
    argv = spawned.value.argv
    assert argv[argv.index("--effort") + 1] == "high"
    assert spawned.value.env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "64000"
