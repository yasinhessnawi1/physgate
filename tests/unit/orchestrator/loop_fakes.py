"""Scripted stand-ins for the loop's ports, recording every call."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from orch_helpers import gate_records, make_config, ticking_clock

from physgate.orchestrator.budget import InfraCause, SessionEnd
from physgate.orchestrator.common import GateMode
from physgate.orchestrator.declaration import Declaration
from physgate.orchestrator.dispute import Dispute
from physgate.orchestrator.escalation import EscalationInterface, bind
from physgate.orchestrator.exceptions import ReviewUnavailableError, WorktreeMisplacedError
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.managed import FlagCache, ObservedTraffic
from physgate.orchestrator.ports import (
    ChangeCheck,
    Leftover,
    MaterialSeen,
    SessionReport,
    SessionRequest,
    SpawnHook,
    WorktreeRemoval,
)
from physgate.orchestrator.protocols import (
    Artefact,
    GateResult,
    IntegrationArtefact,
    MessageUsage,
    NumericOutput,
    QuantityRef,
    ReviewResult,
    RunningGateMode,
    Usage,
)
from physgate.orchestrator.record import PlanEntry
from physgate.orchestrator.trajectory import seal
from physgate.series.seal import SeriesCheck, SessionSeries
from physgate.state.divergence import Divergence
from physgate.state.task_ledger import TaskLedger


def sha(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()  # noqa: S324 - a stand-in commit id


def usage(n: int) -> Usage:
    return Usage(
        input_tokens=n, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0
    )


class KilledError(Exception):
    """Stands in for the orchestrator being killed inside a port call."""


@dataclass
class FakeDispatcher:
    """Completes every session, unless told to fail or be killed on a given call."""

    infra: dict[int, InfraCause] = field(default_factory=dict)
    #: The calls among those whose work was committed: a session that spent its attempt at its own
    #: limit leaves its commit, as a refused attempt does.
    spent: set[int] = field(default_factory=set)
    #: Per call: the series records the session left.
    series: dict[int, SessionSeries] = field(default_factory=dict)
    unread: set[int] = field(default_factory=set)
    halted: set[int] = field(default_factory=set)
    kill_on: int | None = None
    #: Per call: what changed in the managed-settings tier during the session.
    drift: dict[int, str] = field(default_factory=dict)
    #: Per call: why the stream is not the runtime's alone (a forged tail).
    tampered: dict[int, str] = field(default_factory=dict)
    #: Per call: the digest of the policy limits the session's invocation received.
    policy: dict[int, str] = field(default_factory=dict)
    #: Per call: the served catalog and feature flags the session's debug log showed.
    traffic: dict[int, ObservedTraffic] = field(default_factory=dict)
    #: Per call: the remote feature flags the session's binary held when it ended.
    flag_caches: dict[int, FlagCache] = field(default_factory=dict)
    #: The calls no model answered before the session ended: the binary wrote only its own
    #: messages, as a connection dropped before the first request does.
    unanswered: set[int] = field(default_factory=set)
    #: Per call: a canary of reviewer material found in the session's stream.
    material: dict[int, str] = field(default_factory=dict)
    #: Per call: a held-out task's canary found in the session's stream.
    held_out: dict[int, str] = field(default_factory=dict)
    #: Per call: what the OS layer's placeholder sweep refused in the worktree.
    placeholders: dict[int, str] = field(default_factory=dict)
    #: Per call: what the held-out and answer-key tripwire found before the commit.
    withheld: dict[int, str] = field(default_factory=dict)
    #: Per call: the tool calls whose command the OS layer's bubblewrap aborted.
    aborted: dict[int, tuple[str, ...]] = field(default_factory=dict)
    unverified: dict[int, tuple[str, ...]] = field(default_factory=dict)
    #: Per call: the graph journal appends the session's hook log recorded.
    appends: dict[int, tuple[str, ...]] = field(default_factory=dict)
    #: The calls whose sentinel found the graph journal rewritten or replaced.
    rewritten: set[int] = field(default_factory=set)
    #: Per call: why the session's worktree may not hold a sandboxed session.
    misplaced: dict[int, str] = field(default_factory=dict)
    #: Where to write real, sealed trajectory files; None keeps them notional.
    trajectories: Path | None = None
    #: Per call: something done while the session runs.
    during: dict[int, Callable[[], None]] = field(default_factory=dict)
    requests: list[SessionRequest] = field(default_factory=list)

    def environment(self) -> None:
        return None

    def stop_leftovers(self) -> list[Leftover]:
        return []

    def end_leftovers(self) -> None:
        return None

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        self.requests.append(request)
        call = len(self.requests)
        if call == self.kill_on:
            raise KilledError
        if call in self.during:
            self.during[call]()
        if call in self.misplaced:
            raise WorktreeMisplacedError(self.misplaced[call], subtask_id=request.subtask_id)
        sid = f"sess-{call}"
        if call in self.infra:
            infra_trajectory, infra_seal = None, None
            if self.trajectories is not None:
                # A session that ran and then ended for infrastructure leaves its stream.
                path = self.trajectories / sid / "stdout.jsonl"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'{"type": "result", "session": "' + sid.encode() + b'"}\n')
                infra_trajectory, infra_seal = str(path), seal(path.read_bytes())
            return SessionReport(
                session_id=sid,
                end=SessionEnd(outcome="infrastructure", cause=self.infra[call]),
                attempt_commit=sha(f"{request.subtask_id}-{request.attempt}-{call}")
                if call in self.spent
                else None,
                trajectory=infra_trajectory,
                trajectory_seal=infra_seal,
                worktree=None,
                reading_verified=False,
                node_files_halted=False,
                usage=(MessageUsage(message_id=f"m{call}", usage=usage(3)),),
                series=self.series.get(call, SessionSeries()),
                os_layer_aborted=self.aborted.get(call, ()),
                reaper_unverified=self.unverified.get(call, ()),
                journal_rewritten=call in self.rewritten,
                hook_journal_appends=self.appends.get(call, ()),
                policy_limits_sha256=self.policy.get(call),
                model_answered=call not in self.unanswered,
            )
        trajectory = f"sessions/{sid}/stdout.jsonl"
        sealed = None
        if self.trajectories is not None:
            path = self.trajectories / sid / "stdout.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'{"type": "result", "session": "' + sid.encode() + b'"}\n')
            trajectory, sealed = str(path), seal(path.read_bytes())
        return SessionReport(
            session_id=sid,
            end=SessionEnd(outcome="completed", cause=None),
            attempt_commit=sha(f"{request.subtask_id}-{request.attempt}-{call}"),
            trajectory=trajectory,
            trajectory_seal=sealed,
            trajectory_tampered=self.tampered.get(call),
            worktree=f"worktrees/{request.subtask_id}",
            reading_verified=call not in self.unread,
            node_files_halted=call in self.halted,
            managed_drift=self.drift.get(call),
            policy_limits_sha256=self.policy.get(call),
            observed_traffic=self.traffic.get(call),
            flag_cache=self.flag_caches.get(call),
            review_material_seen=self.material.get(call),
            held_out_seen=self.held_out.get(call),
            series=self.series.get(call, SessionSeries()),
            placeholders_refused=self.placeholders.get(call),
            withheld_problems=self.withheld.get(call),
            os_layer_aborted=self.aborted.get(call, ()),
            reaper_unverified=self.unverified.get(call, ()),
            journal_rewritten=call in self.rewritten,
            hook_journal_appends=self.appends.get(call, ()),
            model_answered=call not in self.unanswered,
            usage=(
                MessageUsage(message_id=f"m{call}a", usage=usage(10)),
                MessageUsage(message_id=f"m{call}a", usage=usage(10)),
                MessageUsage(message_id=f"m{call}b", usage=usage(20)),
            ),
        )


@dataclass
class FakeChanges:
    refuse: dict[int, tuple[str, str]] = field(default_factory=dict)
    #: Per call: the node ids the attempt proposed.
    proposed: dict[int, tuple[str, ...]] = field(default_factory=dict)
    calls: int = 0
    #: Per call: the series the loop handed the check.
    seen: list[SessionSeries | None] = field(default_factory=list)
    #: The parts each check was told the session may write a find record for.
    find_nodes: list[frozenset[str]] = field(default_factory=list)
    #: Per call: the quantities' checks against their records the check reports.
    series_checks: dict[int, tuple[SeriesCheck, ...]] = field(default_factory=dict)
    #: What each subtask's checks read as its declaration, unless ``declared`` names the call.
    #: Read on a refused check too, as a checker that refuses after reading it would: the loop
    #: records a declaration only after an accepted check.
    declares: dict[str, Declaration] = field(default_factory=dict)
    #: Per call: the declaration that check reads, in place of the subtask's.
    declared: dict[int, Declaration | None] = field(default_factory=dict)
    #: Per commit: what ``declaration_at`` reads there; otherwise what the declaring subtask's
    #: last check read, as its merged commit holds that. An exception there is raised.
    held: dict[str, Declaration | Exception | None] = field(default_factory=dict)
    read: dict[str, Declaration | None] = field(default_factory=dict)
    #: Every ``declaration_at`` call: the commit and the declaring subtask.
    read_at: list[tuple[str, str]] = field(default_factory=list)
    #: What each subtask's checks read as its disputes; read on a refused check too, as a
    #: checker that refuses after reading them would: the loop records them only after an
    #: accepted check.
    disputes: dict[str, tuple[Dispute, ...]] = field(default_factory=dict)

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
        self.calls += 1
        self.find_nodes.append(find_nodes)
        self.seen.append(series)
        refused = self.refuse.get(self.calls)
        declaration = self.declared.get(self.calls, self.declares.get(subtask_id))
        self.read[subtask_id] = declaration
        return ChangeCheck(
            refused_by=refused[0] if refused else None,  # type: ignore[arg-type]
            reason=refused[1] if refused else None,
            graph_root="scratch/graph",
            proposed=self.proposed.get(self.calls, ()),
            series_checks=self.series_checks.get(self.calls, ()),
            declaration=declaration,
            disputes=self.disputes.get(subtask_id, ()),
        )

    def declaration_at(self, commit: str, declaring: str) -> Declaration | None:
        self.read_at.append((commit, declaring))
        found = self.held[commit] if commit in self.held else self.read.get(declaring)
        if isinstance(found, Exception):
            raise found
        return found


def failing_gate_result(mode: RunningGateMode) -> GateResult:
    return GateResult(
        verdict="fail",
        mode=mode,
        finding="the stall current exceeds the driver's rating",
        failing_check="magnitude",
        numeric_output=NumericOutput(value=3.4, unit="A"),
        quantities=(QuantityRef(node_id="motor.left", name="stall_current", value=3.4, unit="A"),),
        checks=gate_records(mode, "magnitude"),
        catalogue_sha256="c" * 64,
    )


@dataclass
class FakeGate:
    verdicts: list[str] = field(default_factory=list)
    seen: list[Artefact] = field(default_factory=list)
    integration_verdict: str = "pass"
    integrations: list[IntegrationArtefact] = field(default_factory=list)

    def check_integration(
        self, artefact: IntegrationArtefact, *, mode: RunningGateMode
    ) -> GateResult:
        self.integrations.append(artefact)
        if self.integration_verdict == "fail":
            return failing_gate_result(mode)
        return passing_gate_result(mode)

    #: The release's calls, kept apart from the attempts' so an attempt's verdicts keep their
    #: places: each artefact the release was judged by, and what each call answers in turn.
    releases: list[Artefact] = field(default_factory=list)
    release_results: list[Callable[[RunningGateMode], GateResult]] = field(default_factory=list)
    #: Per attempt call (counted from one), a whole result in place of the verdict's.
    results: dict[int, Callable[[RunningGateMode], GateResult]] = field(default_factory=dict)

    def check(self, artefact: Artefact, *, mode: RunningGateMode) -> GateResult:
        if artefact.subtask_id == "parts":
            self.releases.append(artefact)
            n = len(self.releases)
            if n <= len(self.release_results):
                return self.release_results[n - 1](mode)
            return passing_gate_result(mode)
        self.seen.append(artefact)
        if len(self.seen) in self.results:
            return self.results[len(self.seen)](mode)
        verdict = (
            self.verdicts[len(self.seen) - 1] if len(self.seen) <= len(self.verdicts) else "pass"
        )
        if verdict == "fail":
            return failing_gate_result(mode)
        return passing_gate_result(mode)


def passing_gate_result(mode: RunningGateMode) -> GateResult:
    return GateResult(
        verdict="pass",
        mode=mode,
        finding="every check passed",
        failing_check=None,
        numeric_output=None,
        quantities=(),
        checks=gate_records(mode, None),
        catalogue_sha256="c" * 64,
    )


@dataclass
class FakeReviewer:
    model: str = "claude-opus-5-5"
    verdicts: list[str] = field(default_factory=list)
    seen: list[Artefact] = field(default_factory=list)
    kill_on: int | None = None
    #: Per call: a review that is not a verdict, raised instead of answering.
    unavailable: dict[int, ReviewUnavailableError] = field(default_factory=dict)
    #: Per call: the whole result to answer with, in place of the verdict list's.
    results: dict[int, ReviewResult] = field(default_factory=dict)

    def review(self, artefact: Artefact) -> ReviewResult:
        self.seen.append(artefact)
        if len(self.seen) == self.kill_on:
            raise KilledError
        n = len(self.seen)
        if n in self.unavailable:
            raise self.unavailable[n]
        if n in self.results:
            return self.results[n]
        verdict = self.verdicts[n - 1] if n <= len(self.verdicts) else "pass"
        return ReviewResult(
            verdict=verdict,  # type: ignore[arg-type]
            finding="the change is sound" if verdict == "pass" else "the gain changed silently",
            reviewer_model=self.model,
            session_id=f"rev-{n}",
            usage=(MessageUsage(message_id=f"r{n}", usage=usage(7)),),
        )


@dataclass
class FakeMerger:
    ledger_path: Path | None = None
    merges: list[tuple[str, int, str]] = field(default_factory=list)
    ledger_at_merge: list[Any] = field(default_factory=list)

    messages: list[str] = field(default_factory=list)
    #: Per merge: how often the subtask had been reopened, which names its branch.
    reopens: list[int] = field(default_factory=list)

    def merge(
        self,
        subtask_id: str,
        attempt: int,
        attempt_commit: str,
        message: str,
        reopen: int = 0,
        contracts: Mapping[str, str] | None = None,
        records: Mapping[str, str] | None = None,
    ) -> str:
        self.messages.append(message)
        self.reopens.append(reopen)
        if self.ledger_path is not None:
            fresh = TaskLedger(self.ledger_path)
            self.ledger_at_merge.append(fresh.find(subtask_id))
            fresh.close()
        if (subtask_id, attempt, attempt_commit) not in self.merges:
            self.merges.append((subtask_id, attempt, attempt_commit))
        return sha(f"merge-{attempt_commit}")

    def run_branch_moved(self, expected: str, pending: str | None) -> str | None:
        return None

    def review_base(self, attempt_commit: str) -> str:
        return "0" * 40

    def module_text(self, attempt_commit: str, module_dir: str) -> str:
        return f"attempt {attempt_commit[:8]}\n"

    def module_unread(self, attempt_commit: str, module_dir: str) -> tuple[str, ...]:
        return ()

    def artefact_diff(self, attempt_commit: str) -> str:
        return f"diff --git a/x b/x\n+ attempt {attempt_commit[:8]}\n"

    removed: list[str] = field(default_factory=list)

    def remove_worktree(self, subtask_id: str, reopen: int = 0) -> WorktreeRemoval:
        self.removed.append(subtask_id)
        path = f"worktrees/{subtask_id}" + (f".reopen-{reopen}" if reopen else "")
        return WorktreeRemoval(path=path, outcome="removed", seconds=0.01, detail=None)


@dataclass
class FakeMaterial:
    """Sees material in a text that holds one of its markers; records every text it was shown."""

    held_out: tuple[str, ...] = ()
    review_material: tuple[str, ...] = ()
    shown: list[str] = field(default_factory=list)

    def seen(self, text: str) -> MaterialSeen | None:
        self.shown.append(text)
        if any(marker in text for marker in self.held_out):
            return "held_out"
        if any(marker in text for marker in self.review_material):
            return "review_material"
        return None


@dataclass
class FakeGraph:
    """A graph port with an empty journal, reporting divergences on chosen diff calls."""

    divergent: dict[int, tuple[Divergence, ...]] = field(default_factory=dict)
    calls: list[tuple[int, str]] = field(default_factory=list)
    reopened: int = 0
    root: Path = Path("store")

    def records_after(self, revision: int) -> list[Any]:
        return [one for one in self._ledgered() if one.rev > revision]

    def journal_bytes(self) -> bytes:
        """What a journal of these records would hold: line n is revision n, blank where none."""
        held = {
            one.rev: json.dumps([one.op, one.node_id, one.payload], sort_keys=True)
            for one in self.records_after(0)
        }
        last = max([self.head, *held])
        return "".join(held.get(rev, "") + "\n" for rev in range(1, last + 1)).encode()

    def records_in(self, data: bytes, revision: int) -> list[Any]:
        return self.records_after(revision)

    def _ledgered(self) -> list[Any]:
        """The nodes declared, as a journal would hold them: by earlier processes too, if kept.

        The nodes the decomposition wrote, where a test names them (``before``), are the lines
        up to the head.
        """
        written = [
            SimpleNamespace(rev=n, op="create", node_id=one["id"], payload=one)
            for n, one in enumerate(self.before, start=1)
        ]
        if self.ledger is None:
            return written + [
                SimpleNamespace(rev=self.head + n, op="create", node_id=one["id"], payload=one)
                for n, one in enumerate(self.declared, start=1)
            ]
        if not self.ledger.exists():
            return []
        found = [json.loads(raw) for raw in self.ledger.read_text().splitlines()]
        return written + [
            SimpleNamespace(rev=one["rev"], op="create", node_id=one["id"], payload=one["payload"])
            for one in found
        ]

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

    #: The journal's head as the decomposition recorded it, and the nodes declared since.
    head: int = 1
    declared: list[dict[str, Any]] = field(default_factory=list)
    #: The nodes the decomposition wrote, at revisions 1 to the head, where a test names them.
    before: list[dict[str, Any]] = field(default_factory=list)

    #: Where a rig that spans processes keeps what it declared, in place of the journal.
    ledger: Path | None = None

    def declare(self, payload: dict[str, Any], item_ids: tuple[str, ...]) -> int:
        self.declared.append(payload)
        if self.ledger is None:
            return self.head + len(self.declared)
        revision = self.head + len(self._ledgered()) + 1
        with self.ledger.open("a") as handle:
            line = {"rev": revision, "id": payload["id"], "payload": payload}
            handle.write(json.dumps(line) + "\n")
        return revision

    def withdraw(self, payload: dict[str, Any]) -> int:
        return self.declare(payload, ())

    def divergences(
        self, since: int, acting_role: str, admitted: frozenset[int] = frozenset()
    ) -> tuple[Divergence, ...]:
        self.calls.append((since, acting_role))
        return self.divergent.get(len(self.calls), ())

    def reopen(self) -> tuple[int, tuple[str, ...]]:
        self.reopened += 1
        return 0, ()


@dataclass
class Rig:
    """A loop over fakes in one run directory, rebuildable as a fresh process would."""

    run_dir: Path
    gate_mode: GateMode = "on"
    gate: FakeGate | None = field(default_factory=FakeGate)
    reviewer: FakeReviewer = field(default_factory=FakeReviewer)
    dispatcher: FakeDispatcher = field(default_factory=FakeDispatcher)
    changes: FakeChanges = field(default_factory=FakeChanges)
    merger: FakeMerger = field(default_factory=FakeMerger)
    diff: FakeGraph = field(default_factory=FakeGraph)
    delays: tuple[float, ...] = ()
    slept: list[float] = field(default_factory=list)
    config_overrides: dict[str, Any] = field(default_factory=dict)
    #: The escalation interface the loop asks; the run's binding, through the register.
    escalation: EscalationInterface = field(default_factory=lambda: bind("rules"))
    #: What a person's words are held to before they reach a session.
    material: FakeMaterial = field(default_factory=lambda: FakeMaterial())

    def open(self) -> Loop:
        from orch_helpers import SCRIPTED_BOUNDS

        self.merger.ledger_path = self.run_dir / "ledger.jsonl"
        bounds = SCRIPTED_BOUNDS.model_copy(update={"infra_retry_delays_s": self.delays})
        # The rig's loops run over fakes, and record no OS-layer line unless a test does:
        # development, which the allowance is for. A test of the refusal names ``refuse``.
        overrides = {"os_layer_absent": "allow", **self.config_overrides}
        config = make_config(gate_mode=self.gate_mode, bounds=bounds, **overrides)
        sleeper: Callable[[float], None] = self.slept.append
        return Loop(
            config=config,
            run_dir=self.run_dir,
            gate=self.gate,
            # One reviewer for every role the run names: ``electrical`` alone, unless a test's
            # own model strings name more.
            reviewers=dict.fromkeys(config.models.roles, self.reviewer),
            dispatcher=self.dispatcher,
            changes=self.changes,
            merger=self.merger,
            graph=self.diff,
            escalation=self.escalation,
            material=self.material,
            sleep=sleeper,
            clock=ticking_clock(),
        )


def plan(*ids: str) -> list[PlanEntry]:
    return [
        PlanEntry(
            subtask_id=i,
            spec_path=f"specs/{i}.md",
            assigned_role="electrical",
            module_dir=f"modules/{i}",
        )
        for i in ids
    ]
