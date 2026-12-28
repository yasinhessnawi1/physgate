"""A real git repository and run layout for the orchestrator's git tests."""

from __future__ import annotations

import functools
import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from physgate.orchestrator.budget import SessionEnd
from physgate.orchestrator.cli import _harness_root
from physgate.orchestrator.decompose import binary_version
from physgate.orchestrator.git import head_of
from physgate.orchestrator.merge import RunGit, commit_attempt, write_scope_violations
from physgate.orchestrator.ports import (
    ChangeCheck,
    Leftover,
    SessionReport,
    SessionRequest,
    SpawnHook,
)
from physgate.orchestrator.protocols import (
    Artefact,
    CheckRecord,
    GateResult,
    IntegrationArtefact,
    MagnitudeDetails,
    MessageUsage,
    NumericOutput,
    PassDetails,
    ReviewResult,
    RunningGateMode,
    Usage,
)
from physgate.orchestrator.record import PlanEntry
from physgate.orchestrator.run_config import (
    ModelStrings,
    RunBounds,
    RunConfig,
    RunLimits,
    harness_state,
)
from physgate.series.seal import SessionSeries
from physgate.state.divergence import Divergence

GITENV = {
    "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
    "HOME": "/nonexistent",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def sh(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, env=GITENV, capture_output=True, text=True, check=True
    ).stdout


def target_repo(root: Path) -> Path:
    """A target repository with one commit: a README and two module directories."""
    repo = root / "target"
    (repo / "modules" / "power").mkdir(parents=True)
    (repo / "modules" / "control").mkdir(parents=True)
    (repo / "README.md").write_text("target\n")
    (repo / "modules" / "power" / "base.py").write_text("x = 1\n")
    (repo / "modules" / "control" / "base.py").write_text("y = 1\n")
    sh(repo, "init", "-q", "-b", "master")
    sh(repo, "add", "-A")
    sh(repo, "commit", "-q", "-m", "initial")
    return repo


def run_layout(root: Path) -> RunGit:
    repo = target_repo(root)
    run = RunGit(repo=repo, run_dir=root / "run", run_id="run-1")
    run.open_run_branch(head_of(repo, "master"))
    return run


@dataclass
class GitDispatcher:
    """A session stand-in that writes into the real worktree and lets the orchestrator commit."""

    run: RunGit
    outside: set[int] = field(default_factory=set)
    repair: set[int] = field(default_factory=set)
    #: Per call: node proposals to write, by node id.
    proposals: dict[int, dict[str, dict[str, Any]]] = field(default_factory=dict)
    #: Per call: something done while the session runs, before the orchestrator commits.
    during: dict[int, Callable[[Path], None]] = field(default_factory=dict)
    #: Per call: something done to the worktree after the orchestrator committed.
    after_commit: dict[int, Callable[[Path], None]] = field(default_factory=dict)
    halted: set[int] = field(default_factory=set)
    requests: list[SessionRequest] = field(default_factory=list)

    def __call__(self, request: SessionRequest) -> SessionReport:
        self.requests.append(request)
        call = len(self.requests)
        worktree = self.run.open_subtask(request.subtask_id)
        seen = sorted(p.name for p in (worktree / request.module_dir).iterdir())
        target = worktree / request.module_dir / f"attempt{request.attempt}.py"
        target.write_text(f"# attempt {request.attempt}; saw {','.join(seen)}\n")
        if call in self.outside:
            (worktree / "README.md").write_text("changed outside the module\n")
        if call in self.repair:
            (worktree / "README.md").write_text("target\n")
        for node_id, payload in self.proposals.get(call, {}).items():
            path = worktree / ".physgate" / "proposals" / f"{node_id}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload))
        if call in self.during:
            self.during[call](worktree)
        sid = f"sess-{call}"
        commit = commit_attempt(
            worktree, request.subtask_id, request.attempt, sid, repo=self.run.repo
        )
        if call in self.after_commit:
            self.after_commit[call](worktree)
        return SessionReport(
            session_id=sid,
            end=SessionEnd(outcome="completed", cause=None),
            attempt_commit=commit,
            trajectory=f"sessions/{sid}/stdout.jsonl",
            worktree=str(worktree),
            reading_verified=True,
            node_files_halted=call in self.halted,
            usage=(
                MessageUsage(
                    message_id=f"m{call}",
                    usage=Usage(
                        input_tokens=5,
                        output_tokens=1,
                        cache_read_input_tokens=0,
                        cache_creation_input_tokens=0,
                    ),
                ),
            ),
        )


class DispatchPort:
    """Adapts ``GitDispatcher`` to the loop's ``Dispatcher`` Protocol."""

    def __init__(self, inner: GitDispatcher) -> None:
        self.inner = inner

    def environment(self) -> None:
        return None

    def stop_leftovers(self) -> list[Leftover]:
        return []

    def end_leftovers(self) -> None:
        return None

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        return self.inner(request)


@dataclass
class ScopeChecker:
    """The write-scope half of the change check, over the real repository."""

    run: RunGit
    module_dirs: dict[str, str]

    def check(
        self,
        subtask_id: str,
        attempt_commit: str,
        role: str,
        *,
        series: SessionSeries | None = None,
        follows: int | None = None,
        find_nodes: frozenset[str] = frozenset(),
    ) -> ChangeCheck:
        base = sh(self.run.repo, "merge-base", self.run.run_branch, attempt_commit).strip()
        found = write_scope_violations(
            self.run.repo, base, attempt_commit, self.module_dirs[subtask_id]
        )
        if found:
            reason = "the attempt changed paths outside its module: " + "; ".join(found)
            return ChangeCheck(refused_by="write_scope", reason=reason, graph_root="graph")
        return ChangeCheck(refused_by=None, reason=None, graph_root="graph")

    def declaration_at(self, commit: str, declaring: str) -> None:
        """No declaration: these runs plan no subtask of the role that owns completion."""
        return None


@dataclass
class Gate:
    verdicts: list[str] = field(default_factory=list)
    calls: int = 0
    integrations: int = 0
    integrated: list[IntegrationArtefact] = field(default_factory=list)

    def check_integration(
        self, artefact: IntegrationArtefact, *, mode: RunningGateMode
    ) -> GateResult:
        self.integrations += 1
        self.integrated.append(artefact)
        return GateResult(
            verdict="pass",
            mode=mode,
            finding="checked",
            failing_check=None,
            numeric_output=None,
            quantities=(),
            checks=(_record(mode, failed=False),),
            catalogue_sha256="c" * 64,
        )

    def check(self, artefact: Artefact, *, mode: RunningGateMode) -> GateResult:
        self.calls += 1
        verdict = self.verdicts[self.calls - 1] if self.calls <= len(self.verdicts) else "pass"
        return GateResult(
            verdict=verdict,  # type: ignore[arg-type]
            mode=mode,
            finding="checked" if verdict == "pass" else "the stall current is too high",
            failing_check=None if verdict == "pass" else "magnitude",
            numeric_output=None if verdict == "pass" else NumericOutput(value=3.4, unit="A"),
            quantities=(),
            checks=(_record(mode, failed=verdict != "pass"),),
            catalogue_sha256="c" * 64,
        )


def _record(mode: RunningGateMode, *, failed: bool) -> CheckRecord:
    """One magnitude record: a pass, or the stall current out of its range."""
    amps = NumericOutput(value=3.4, unit="A")
    details: PassDetails | MagnitudeDetails = (
        MagnitudeDetails(
            value=amps,
            low=NumericOutput(value=0.36, unit="A"),
            high=NumericOutput(value=2.0, unit="A"),
            source="a test table",
            table_sha256="0" * 64,
        )
        if failed
        else PassDetails(evaluated=1)
    )
    return CheckRecord(
        check=2,
        name="magnitude",
        scope="subtask",
        outcome="fail" if failed else "pass",
        blocking=True,
        node="motor.left" if failed else None,
        module=None,
        value=amps if failed else None,
        expected=None,
        tool="test",
        message="the stall current is too high" if failed else "in range",
        gate_mode=mode,
        details=details,
    )


@dataclass
class Reviewer:
    """A passing reviewer whose session's spawn is on the run's log, as the real reviewer's is."""

    model: str = "claude-opus-5-5"
    calls: int = 0
    hook: SpawnHook | None = None

    def record_spawns(self, hook: SpawnHook) -> None:
        self.hook = hook

    def review(self, artefact: Artefact) -> ReviewResult:
        self.calls += 1
        if self.hook is not None:
            # As the real reviewer's dispatcher does, while the session's process is held.
            self.hook(f"rev-{self.calls}", os.getpid(), "stand-in")
        return ReviewResult(
            verdict="pass",
            finding="sound",
            reviewer_model=self.model,
            session_id=f"rev-{self.calls}",
            usage=(),
        )


class EmptyGraph:
    """A graph port with an empty journal and no proposals."""

    root = Path("graph")

    def journal_bytes(self) -> bytes:
        return b""

    def records_in(self, data: bytes, revision: int) -> list[Any]:
        return []

    def hold(self) -> None:
        return None

    def commit(self, message: str) -> None:
        return None

    def proposals(self, subtask_id: str, attempt_commit: str, role: str) -> list[dict[str, Any]]:
        return []

    def write(self, payload: dict[str, Any], role: str) -> int:
        raise AssertionError("no proposal, so nothing is written")

    def follow(self, payload: dict[str, Any], role: str, joined: tuple[str, ...]) -> int:
        raise AssertionError("no proposal, so no interface is followed")

    def declare(self, payload: dict[str, Any], item_ids: tuple[str, ...]) -> int:
        raise AssertionError("no part is decided, so nothing is declared")

    def withdraw(self, payload: dict[str, Any]) -> int:
        raise AssertionError("no part is decided, so nothing is withdrawn")

    def divergences(
        self, since: int, acting_role: str, admitted: frozenset[int] = frozenset()
    ) -> tuple[Divergence, ...]:
        return ()

    def reopen(self) -> tuple[int, tuple[str, ...]]:
        return 0, ()


#: The harness as the command measures it, taken once at import (before any test
#: narrows ``PATH``): a run a test drives under another record is refused.
MEASURED_HARNESS = harness_state(_harness_root())

#: The fields a parameters file holds: chosen per run, never measured.
PARAMS = {
    "auth",
    "gate_mode",
    "models",
    "bounds",
    "token_ceiling",
    "reportable",
    "effort",
    "max_output_tokens",
    "thinking_display",
    "role_python",
    "tool_environment",
    "escalation_backend",
    "queue_decisions",
    "os_layer_absent",
    "design_review",
    "parts_on_hand",
    "review_compaction",
    "assumptions",
    "plan_review_effort",
    "plan_review_max_output_tokens",
    "review_repair_resumes",
    "sizing_restart",
    "accounting_mismatch",
    "review_input_bound",
    "review_earlier_sessions",
    "session_limit_end",
    "limits",
    "autonomy",
    "reviewers",
    "skills",
    "hooks",
    "ablation",
    "held_out",
    "held_out_canaries",
    "held_out_sha256",
    "withheld_whole",
    "network",
}


#: The account every run the rig starts names. The command records it with the fingerprint of
#: the stand-in credential the test sets.
TEST_ACCOUNT = "a-test-account"


def run_params(source: RunConfig) -> dict[str, Any]:
    """A parameters file for ``source``: its chosen fields, and the account the run names."""
    return {**source.model_dump(include=PARAMS), "account": TEST_ACCOUNT}


@functools.cache
def recorded_version() -> str:
    """The version a run started here records: the binary this machine's tests run.

    A run records the binary it started on, and every later call refuses a binary
    that reports another; the rig's runs record the one the tests are given, so
    the suite runs on whichever pinned binary is named, and refuses an unpinned one.
    """
    return binary_version()


def config(run_id: str = "run-1") -> RunConfig:
    return RunConfig(
        run_id=run_id,
        seed=1,
        brief_sha256="a" * 64,
        gate_mode="on",
        models=ModelStrings(
            decomposition="claude-sonnet-5",
            roles={"electrical": "claude-sonnet-5"},
            reviewers={"electrical": "claude-opus-5-5"},
        ),
        bounds=RunBounds(
            binary_max_retries=0,
            session_wall_clock_s=120.0,
            session_max_turns=20,
            infra_retry_delays_s=(),
        ),
        token_ceiling=100_000,
        claude_version=recorded_version(),
        target_head="b" * 40,
        endpoint="default",
        auth="api_key",
        reportable=False,
        harness=MEASURED_HARNESS,
        effort="high",
        max_output_tokens=64000,
        thinking_display="summarized",
        role_python=None,
        tool_environment=None,
        tool_servers=None,
        tool_search="denied",
        python_bytecode="not_written",
        git_binary=None,
        escalation_backend="rules",
        queue_decisions="record",
        # The rig also runs where the layer is absent (the hook suite's job has no sandbox).
        os_layer_absent="allow",
        reviewers="paired",
        skills="on",
        hooks="on",
        ablation=False,
        design_review="off",
        parts_on_hand="off",
        review_compaction="off",
        assumptions="off",
        plan_review_effort=None,
        plan_review_max_output_tokens=None,
        review_repair_resumes=None,
        sizing_restart=None,
        accounting_mismatch="halt",
        review_input_bound=None,
        review_earlier_sessions=None,
        session_limit_end=None,
        limits=RunLimits(),
        autonomy="level4",
        held_out=(),
        held_out_canaries=(),
        held_out_sha256=(),
        withheld_whole=(),
        network="open",
        network_enforced=None,
        binary=None,
        account=None,
        os_layer=None,
    )


def plan_entry(subtask_id: str, module_dir: str) -> PlanEntry:
    return PlanEntry(
        subtask_id=subtask_id,
        spec_path=f".physgate/specs/{subtask_id}.md",
        assigned_role="electrical",
        module_dir=module_dir,
    )
