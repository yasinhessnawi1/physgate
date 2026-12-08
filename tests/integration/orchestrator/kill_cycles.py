"""Kill-and-recover cycles for the orchestrator: seeded kills per arm, then a recovery each.

R-OR-01's driver (arms A to C), extended for R-OR-03 (``experiments/R-OR-03/CRITERIA.md``):
arms D1, D2, E and F, the macOS session check, the Bash step read from the script, the
heartbeat under the OS layer, and the stamps. Run as a script, not collected as a test:

    python kill_cycles.py --arm <arm> --seeds 31-40 --out <dir>

- A, ``fake``: stand-in session; the orchestrator killed on an event-line count; resume.
- B, ``real``: real binary; the orchestrator killed while a request is held; resume.
- C, ``tool``: real binary; the orchestrator killed while the session's tool runs; resume.
- D1, ``session-request``: real binary; the session killed while a request is held; the
  orchestrator that runs it recovers by itself.
- D2, ``session-tool``: real binary; the session killed while its tool runs; likewise.
- E, ``torn``: stand-in session; the orchestrator killed with a torn line on disk; resume.
- F, ``detached``: real binary; the orchestrator killed while a detached tool that
  ignores TERM runs; resume.

Each cycle starts a fresh run of two subtasks through the decomposition's own start
(no model call: decomposition is outside the kill window), drives it with ``physgate
run`` in a child process, kills at a seeded point, recovers, and judges the result from
the files and the process table alone. Both commands run through the command's own
code, with a test gate and a test reviewer registered. No model is called in any arm:
real sessions talk to a scripted endpoint this parent process serves on ``127.0.0.1``,
which outlives the killed orchestrator.

The kill anchors, the landing rules and the points scored are the criteria's, §5 and §6;
each is named where it is drawn or checked below. The output stamps the run's commit,
whether the tree was clean, the sha256 of this file and of every harness file the arm
imports, whether ``src/`` is ``src/`` at the pinned commit, the binary's sha256, ``R``
and ``b``, the OS-layer state, the host and the load average; and per cycle, the seed,
the anchor and what the kill actually hit.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import platform
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO_ROOT / "tests"))

import r_or_04_procs as procs  # noqa: E402
import stand_in_roles  # noqa: E402
import r_or_04_torn_writer as torn_writer  # noqa: E402
from git_rig import DispatchPort, Gate, Reviewer, config, sh, target_repo  # noqa: E402
from scripted_endpoint import DUMMY_KEY, Script, serving, text, tool  # noqa: E402

import physgate.orchestrator.cli as orchestrator_cli  # noqa: E402
from physgate.cli import main as physgate_main  # noqa: E402
from physgate.knowledge import loader  # noqa: E402
from physgate.orchestrator.budget import SessionEnd  # noqa: E402
from physgate.orchestrator.decompose import (  # noqa: E402
    Outcome,
    Plan,
    PlannedModule,
    binary_version,
    mint_id,
    start_run,
)
from physgate.orchestrator.events import Event, read_events  # noqa: E402
from physgate.orchestrator.git import commit_all, head_of  # noqa: E402
from physgate.orchestrator.install import prepare_install  # noqa: E402
from physgate.orchestrator.invocation import session_search_path  # noqa: E402
from physgate.orchestrator.merge import RunGit, commit_attempt  # noqa: E402
from physgate.orchestrator.ports import SessionReport, SessionRequest  # noqa: E402
from physgate.orchestrator.processes import Proc, started_at, table, tree  # noqa: E402
from physgate.orchestrator.run_config import RunConfig, endpoint_of  # noqa: E402
from physgate.oslayer.probe import Absent, Present, judge_here  # noqa: E402
from physgate.state.schema import Node  # noqa: E402
from physgate.state.store import JournalLine, journal_records_after  # noqa: E402
from physgate.state.task_ledger import TaskLine  # noqa: E402

# The plan's role is the suite's ``electrical`` stand-in, which the shipped role register does
# not hold; registered here, so in the driver and in every child it starts.
stand_in_roles.register()

SEED = 1
MODULES = ("s1", "s2")
FILES = torn_writer.FILES
SUBTASKS = tuple(mint_id(SEED, i, name) for i, name in enumerate(MODULES))

#: Every arm, with its letter in the criteria.
ARMS = {
    "fake": "A",
    "real": "B",
    "tool": "C",
    "session-request": "D1",
    "session-tool": "D2",
    "torn": "E",
    "detached": "F",
}
#: The arms whose session is the stand-in, inside the orchestrator process.
STAND_IN = ("fake", "torn")
#: The arms whose session is the real binary.
REAL = ("real", "tool", "session-request", "session-tool", "detached")
#: The arms where the session is killed and the orchestrator that runs it recovers.
SESSION_KILLED = ("session-request", "session-tool")
#: The arms whose kill lands while the session's tool runs.
TOOL_ARMS = ("tool", "session-tool", "detached")
#: Where each arm's seeded generator starts (§5).
DRAW_BASE = {
    "fake": 40_000,
    "real": 50_000,
    "tool": 60_000,
    "session-request": 70_000,
    "session-tool": 80_000,
    "torn": 90_000,
    "detached": 100_000,
}
#: The landing point (C1 point 1) by arm.
LANDED = {
    "fake": "1 the kill landed",
    "real": "1 the kill landed mid-session",
    "tool": "1 the kill landed mid-tool",
    "session-request": "1 the kill landed mid-session",
    "session-tool": "1 the kill landed mid-tool",
    "torn": "1 the kill landed torn",
    "detached": "1 the kill landed mid-detached-tool",
}
#: Arm D's infrastructure-retry schedule (§5): one retry after 1.0 s. Every other arm keeps
#: the rig's empty schedule, so arms A, B and C stay R-OR-01's configuration.
D_INFRA_RETRY_S = (1.0,)


def ident(subtask_id: str) -> str:
    return subtask_id.replace("-", "_")


def node(node_id: str, kind: str = "component") -> dict[str, Any]:
    return {
        "id": node_id,
        "kind": kind,
        "domain": "electrical",
        "owner_role": "electrical",
        "quantities": {
            "i": {"value": 1.5, "unit": "A", "source": "datasheet", "written_by": "electrical"}
        },
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "sha256:0",
        "updated": "2026-09-26T00:00:00Z",
    }


def session_script() -> Script:
    """What every real session does, in whichever worktree it runs."""
    return Script(
        main=[
            *(
                tool("Read", file_path=f"{{cwd}}/{relative.as_posix()}")
                for relative in loader.always_loaded("electrical")
            ),
            tool("Read", file_path="{cwd}/.physgate/specs/{cwd_name}.md"),
            tool("Read", file_path="{cwd}/.physgate/interfaces/iface.bus.json"),
            tool(
                "Bash",
                command="sleep 1; mkdir -p modules/{cwd_name} && echo 'x = 1' > "
                "modules/{cwd_name}/impl.py",
            ),
            tool(
                "Write",
                file_path="{cwd}/.physgate/proposals/electrical.node_{cwd_ident}.json",
                content=json.dumps(node("electrical.node_{cwd_ident}")),
            ),
            text("done"),
        ]
    )


def script_shape(script: Script) -> tuple[int, int]:
    """``R``, the script's requests, and ``b``, the 1-based request that is its one Bash step.

    Read from the script at the run's commit (§5), never assumed: R-OR-01's script had
    four requests and its Bash step at 2; the knowledge reads added since moved it.
    """
    bash = [i + 1 for i, step in enumerate(script.main) if step.get("tool") == "Bash"]
    if len(bash) != 1:
        msg = f"the session script has {len(bash)} Bash steps, not one"
        raise ValueError(msg)
    return len(script.main), bash[0]


def build(root: Path, url: str, *, infra_retry_delays_s: tuple[float, ...] = ()) -> None:
    """A fresh target repository and a run started from a fixed plan, as decomposition starts it.

    ``infra_retry_delays_s`` is the run's infrastructure-retry schedule: empty, as the
    rig sets it, except in arm D (§5).
    """
    repo = target_repo(root)
    for relative in loader.always_loaded("electrical"):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {relative.name}\n\nFixture content for the kill-cycle tests.\n")
    commit_all(repo, "curated knowledge fixture\n")
    base = config()
    cfg = base.model_copy(
        update={
            "target_head": head_of(repo, "master"),
            "endpoint": endpoint_of(url),
            "bounds": base.bounds.model_copy(
                update={"infra_retry_delays_s": tuple(infra_retry_delays_s)}
            ),
        }
    )
    plan = Plan(
        modules=tuple(
            PlannedModule(
                name=name, role="electrical", module_dir=f"modules/{sid}", spec=f"Build {name}."
            )
            for name, sid in zip(MODULES, SUBTASKS, strict=True)
        ),
        interface_nodes=(Node.model_validate(node("iface.bus", kind="interface")),),
    )
    outcome = Outcome(
        session_id="no-call",
        ok=True,
        cause=None,
        detail="",
        plan=plan,
        usage=(),
        model="claude-sonnet-5",
        num_turns=1,
    )
    # The stand-in library is the fixture content just committed to the target, so
    # the copy at decomposition finds it identical and leaves it.
    start_run(outcome, config=cfg, run_dir=root / "run", target_repo=repo, library=repo).close()


class SlowFakeSession:
    """The stand-in session: after a pause, writes its module file and its proposal."""

    def __init__(self, run: RunGit) -> None:
        self.run = run

    def __call__(self, request: SessionRequest) -> SessionReport:
        time.sleep(0.5)
        worktree = self.run.open_subtask(request.subtask_id)
        module = worktree / request.module_dir
        module.mkdir(parents=True, exist_ok=True)
        (module / "impl.py").write_text("x = 1\n")
        node_id = f"electrical.node_{ident(request.subtask_id)}"
        proposal = worktree / ".physgate" / "proposals" / f"{node_id}.json"
        proposal.parent.mkdir(parents=True, exist_ok=True)
        proposal.write_text(json.dumps(node(node_id)))
        sid = f"fake-{uuid.uuid4().hex[:12]}"
        commit = commit_attempt(
            worktree, request.subtask_id, request.attempt, sid, repo=self.run.repo
        )
        return SessionReport(
            session_id=sid,
            end=SessionEnd(outcome="completed", cause=None),
            attempt_commit=commit,
            trajectory=f"sessions/{sid}/stdout.jsonl",
            worktree=str(worktree),
            reading_verified=True,
            node_files_halted=False,
            usage=(),
        )


class StandInPort(DispatchPort):
    """The stand-in session behind the command's dispatcher port, with the OS layer measured.

    At ``1c5e988`` the command asks its dispatcher for the OS layer's state before any
    spawn and records it (``OsLayerChecked``); the rig's port has no answer, and the
    command stops. The stand-in answers as the real dispatcher does, by judging this
    machine for the run's recorded binary version and the binary's session search path,
    so arms A and E record the OS-layer state each command measured (§2). No stand-in
    session runs a shell, so the state is recorded, not exercised.
    """

    def __init__(self, inner: SlowFakeSession, *, version: str, binary: str) -> None:
        super().__init__(inner)  # type: ignore[arg-type]
        self._version, self._binary = version, binary

    def os_layer(self) -> Present | Absent:
        return judge_here(
            claude_version=self._version, search_path=session_search_path(self._binary)
        )


def _fake_dispatcher(*, run: RunGit, config: RunConfig, binary: str, **_: object) -> DispatchPort:
    return StandInPort(SlowFakeSession(run), version=config.claude_version, binary=binary)


#: Where the command is told reviews are prepared. The test reviewer prepares none, so it is
#: never made; a fixed path outside the output, because the command refuses a review root
#: whose path holds a word that names what is measured, and the output's may.
REVIEW_ROOT = Path("/nonexistent/review-scratch")


def child(root: Path, arm: str, mode: str, install: str) -> int:
    """One orchestrator process: ``physgate run`` or ``physgate resume`` on ``root``'s run."""
    if arm in STAND_IN:
        # The command's own code, with only its session dispatcher swapped for the stand-in.
        setattr(orchestrator_cli, "ClaudeDispatcher", _fake_dispatcher)  # noqa: B010
    if arm == "torn":
        # Arm E: in this child only, the writer handles are wrapped (torn_writer.py).
        if mode == "run":
            torn_writer.install(root)
        else:
            torn_writer.record_drops(root)
    registrations = orchestrator_cli.Registrations(
        gate=Gate(), reviewers={"electrical": Reviewer()}
    )
    argv = [mode, "--run-dir", str(root / "run"), "--target", str(root / "target")]
    return physgate_main(
        [*argv, "--install", install, "--review-root", str(REVIEW_ROOT)], registrations
    )


def lines(path: Path) -> int:
    return path.read_bytes().count(b"\n") if path.exists() else 0


def spawn(
    root: Path, arm: str, mode: str, env: dict[str, str], install: str
) -> subprocess.Popen[bytes]:
    with (root / f"{mode}.out").open("ab") as out:
        return subprocess.Popen(
            [sys.executable, str(Path(__file__)), "child", str(root), arm, mode, install],
            stdout=out,
            stderr=out,
            env=env,
        )


def left_running(run_dir: Path, mode: str = procs.GETSID) -> list[str]:
    """Every recorded session not marked ended or still alive, and every live process of its own.

    A session is spawned as its own session leader, so every process of its session carries
    its pid as session id. That id is read with ``getsid`` (``mode`` ``getsid``), or, where it
    cannot be read for other processes, the process group stands in (``pgid``): §6, "How
    point 7 is read on macOS". ``ps -o sess``, which R-OR-01 read, prints 0 on macOS.
    """
    found: list[str] = []
    live = table()
    sessions = procs.members(mode, sorted(live))
    for record_path in sorted((run_dir / "sessions").glob("*/process.json")):
        record = json.loads(record_path.read_text())
        pid = int(record["pid"])
        if not (record_path.parent / "ended.json").exists():
            found.append(f"{record['session_id']}: not marked ended")
        if record.get("started") and started_at(pid) == record["started"]:
            found.append(f"{record['session_id']}: pid {pid} alive")
        alive = [p for p in sessions.get(pid, []) if p in live and p != pid]
        if alive:
            found.append(f"{record['session_id']}: {len(alive)} process(es) of its session alive")
    return found


def judge(
    root: Path,
    snapshot: dict[str, bytes],
    ref: dict[str, Any],
    killed_at: int,
    point7: str = procs.GETSID,
) -> dict[str, Any]:
    """C1 points 3 to 7, and the C2 record of what the recovery wrote."""
    run_dir = root / "run"
    checks: dict[str, bool] = {}
    for name in FILES:
        before = snapshot[name]
        whole = before[: before.rfind(b"\n") + 1]
        checks[f"3 prefix kept: {name}"] = (run_dir / name).read_bytes().startswith(whole)
    events = read_events(run_dir / "events.jsonl")
    attempts = sorted({a for e in events if isinstance(a := getattr(e, "attempt", None), int)})
    checks["4 no attempt beyond 1"] = attempts in ([], [1])
    writes: dict[str, list[dict[str, Any]]] = {}
    for record in journal_records_after(run_dir / "store", 0):
        writes.setdefault(record.node_id, []).append(record.payload)
    checks["5 each node written once, as in the reference"] = (
        all(len(v) == 1 for v in writes.values())
        and {k: v[0] for k, v in writes.items()} == ref["payloads"]
    )
    merges = sh(root / "target", "log", "--merges", "--format=%H", "physgate/run-1/run").split()
    checks["6 one merge per subtask"] = len(merges) == len(SUBTASKS)
    running = left_running(run_dir, point7)
    checks["7 nothing left running"] = not running
    outcome: list[str] = []
    for e in events[killed_at:]:
        if e.kind == "resumed":
            outcome.append(f"resumed({e.subtask_id},{e.point})")
        elif e.kind == "leftover_stopped":
            outcome.append(f"leftover_stopped({e.session_id},killed={e.killed})")
        elif e.kind == "incident":
            outcome.append(f"incident({e.cause})")
        elif e.kind == "session_ended" and e.outcome == "infrastructure":
            outcome.append(f"session_ended({e.session_id},infrastructure,{e.cause})")
        elif e.kind in ("halted", "infra_retry_scheduled", "attempt_rejected", "escalated"):
            outcome.append(e.kind)
    return {
        "checks": checks,
        "recovery_outcome": outcome,
        "left_running": running,
        "attempts_seen": attempts,
        "journal_writes": {k: len(v) for k, v in writes.items()},
        "merges": len(merges),
        "os_layer": os_layer_states(events),
    }


def os_layer_states(events: list[Event]) -> list[dict[str, Any]]:
    """Every OS-layer state the run's commands recorded (``OsLayerChecked``), in order."""
    return [e.state.model_dump(mode="json") for e in events if e.kind == "os_layer_checked"]


def reference_run(out: Path, arm: str, env: dict[str, str], install: str) -> dict[str, Any]:
    """The workload once with no kill (§5): ``T``, the journal payloads, and (arm E) ``W_f``."""
    root = out / "reference"
    build(
        root,
        env["ANTHROPIC_BASE_URL"],
        infra_retry_delays_s=D_INFRA_RETRY_S if arm in SESSION_KILLED else (),
    )
    if arm == "torn":
        (root / torn_writer.SPEC).write_text(json.dumps({"mode": "count"}))
    code = spawn(root, arm, "run", env, install).wait(timeout=900)
    run_dir = root / "run"
    found: dict[str, Any] = {
        "exit": code,
        "step": printed_step(root / "run.out"),
        "T": lines(run_dir / "events.jsonl"),
        "payloads": {r.node_id: r.payload for r in journal_records_after(run_dir / "store", 0)},
        "os_layer": os_layer_states(read_events(run_dir / "events.jsonl")),
    }
    if arm == "torn":
        logged = torn_writer.writes(root)
        found["W"] = {name: sum(1 for w in logged if w["file"] == name) for name in FILES}
        found["line_lengths"] = {
            name: [w["length"] for w in logged if w["file"] == name] for name in FILES
        }
    return found


def utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def printed_step(path: Path) -> str | None:
    """The step the command printed last, if it printed one (its summary is indented JSON)."""
    if not path.exists():
        return None
    text = path.read_text(errors="replace")
    decoder = json.JSONDecoder()
    found: str | None = None
    for at in [i for i in range(len(text)) if text[i] == "{" and (i == 0 or text[i - 1] == "\n")]:
        try:
            payload, _ = decoder.raw_decode(text, at)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and "step" in payload:
            found = str(payload["step"])
    return found


def torn_tail(data: bytes) -> int:
    """How many bytes ``data`` holds past its last newline."""
    return len(data) - (data.rfind(b"\n") + 1)


def recover(
    root: Path, arm: str, env: dict[str, str], install: str
) -> tuple[int | None, str | None]:
    """``physgate resume`` as its own process; its exit and its printed step."""
    resume = spawn(root, arm, "resume", env, install)
    try:
        code: int | None = resume.wait(timeout=900)
    except subprocess.TimeoutExpired:
        resume.kill()
        code = None
    return code, printed_step(root / "resume.out")


def cycle_fake(
    out: Path, arm: str, seed: int, ref: dict[str, Any], env: dict[str, str], install: str
) -> dict[str, Any]:
    """Arm A (§5): the orchestrator is sent SIGKILL once its event log holds ``N`` lines."""
    root = out / f"seed-{seed}"
    started = utc()
    build(root, env["ANTHROPIC_BASE_URL"])
    anchor = random.Random(DRAW_BASE["fake"] + seed).randint(4, ref["T"] - 1)
    events = root / "run" / "events.jsonl"
    proc = spawn(root, arm, "run", env, install)
    deadline = time.monotonic() + 900
    while lines(events) < anchor and proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.002)
    alive = proc.poll() is None
    reached = lines(events)
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    snapshot = {name: (root / "run" / name).read_bytes() for name in FILES}
    killed_at = lines(events)
    code, step = recover(root, arm, env, install)
    verdict = judge(root, snapshot, ref, killed_at)
    checks = {
        LANDED["fake"]: alive and reached < ref["T"],
        "2 resume exited 0 with the run done": code == 0 and step == "done",
    }
    checks.update(verdict.pop("checks"))
    return {
        "seed": seed,
        "started_utc": started,
        "anchor_N": anchor,
        "lines_at_kill": reached,
        "lines_on_disk_after_kill": killed_at,
        "torn_bytes_at_kill": {n: torn_tail(b) for n, b in snapshot.items()},
        "resume_exit": code,
        "resume_step": step,
        "checks": checks,
        "clean": all(checks.values()),
        **verdict,
    }


# -- arm E: a torn line on disk at the kill ------------------------------------------------


def parses(name: str, data: bytes) -> tuple[bool, str]:
    """Whether every line of ``data`` is a whole record of the file ``name`` (point 15)."""
    if data and not data.endswith(b"\n"):
        return False, "the file does not end at a newline"
    rows = data.split(b"\n")[:-1] if data else []
    if name == "events.jsonl":
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch) / name
            copy.write_bytes(data)
            try:
                read = read_events(copy)
            except Exception as exc:  # noqa: BLE001 - any refusal is the answer
                return False, f"the event reader refused it: {exc!r}"[:300]
        if len(read) != len(rows):
            return False, f"{len(rows)} lines, {len(read)} events read"
        return True, ""
    model = TaskLine if name == "ledger.jsonl" else JournalLine
    for index, row in enumerate(rows):
        try:
            model.model_validate_json(row)
        except Exception as exc:  # noqa: BLE001 - any refusal is the answer
            return False, f"line {index + 1}: {exc!r}"[:300]
    return True, ""


def torn_kept(after: bytes, at_kill: bytes, c: int, length: int, dropped: list[int]) -> bool:
    """Point 14: past the kill's whole-line prefix, only whole lines, none of them torn bytes.

    Past the whole-line prefix at the kill the file holds only whole lines, and none of
    the ``c`` torn bytes is left as a line of its own or joined to another.

    A strict prefix of a record's line (``c < L``) does not parse alone or joined to the
    next line, so point 15's parse of each line, together with the file ending at a newline,
    decides it. Where ``c == L`` the torn bytes are a whole record without its newline, and a
    first line past the prefix equal to them is either the torn bytes kept or the resume
    writing the identical line again; it is read as kept unless the file's reader recorded
    dropping exactly ``c`` bytes at the resume.
    """
    whole = at_kill[: at_kill.rfind(b"\n") + 1]
    torn = at_kill[len(whole) :]
    if not after.startswith(whole):
        return False
    tail = after[len(whole) :]
    if tail and not tail.endswith(b"\n"):
        return False
    rows = tail.split(b"\n")[:-1]
    if c < length:
        return torn not in rows and not any(
            r.startswith(torn) and len(r) > len(torn) and not _is_json(r) for r in rows
        )
    return not (rows and rows[0] == torn) or (bool(dropped) and dropped[0] == c)


def _is_json(row: bytes) -> bool:
    try:
        json.loads(row)
    except ValueError:
        return False
    return True


def cycle_torn(
    out: Path, seed: int, ref: dict[str, Any], env: dict[str, str], install: str
) -> dict[str, Any]:
    """Arm E (§5): the kill lands while file ``f`` holds part of a line and no newline."""
    root = out / f"seed-{seed}"
    started = utc()
    build(root, env["ANTHROPIC_BASE_URL"])
    f, n, _ = torn_writer.draw(seed, ref["W"])
    name = FILES[f]
    marker = root / "torn_marker.json"  # outside the run directory
    spec = {"mode": "tear", "seed": seed, "counts": ref["W"], "marker": str(marker)}
    (root / torn_writer.SPEC).write_text(json.dumps(spec))
    proc = spawn(root, "torn", "run", env, install)
    deadline = time.monotonic() + 900
    while not marker.exists() and proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.002)
    appeared = marker.exists()
    alive = proc.poll() is None
    kill_utc = utc_ms()
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    snapshot = {n_: (root / "run" / n_).read_bytes() for n_ in FILES}
    killed_at = lines(root / "run" / "events.jsonl")
    torn = json.loads(marker.read_text()) if appeared else {}
    c, length = torn.get("c"), torn.get("L")
    code, step = recover(root, "torn", env, install)
    verdict = judge(root, snapshot, ref, killed_at)
    drops = torn_writer.drops(root)
    after = {n_: (root / "run" / n_).read_bytes() for n_ in FILES}
    dropped_f = [d["torn_tail_bytes"] for d in drops if d["file"] == name]
    parsed = {n_: parses(n_, after[n_]) for n_ in FILES}
    checks = {
        LANDED["torn"]: appeared and alive and c is not None and torn_tail(snapshot[name]) == c,
        "2 resume exited 0 with the run done": code == 0 and step == "done",
    }
    checks.update(verdict.pop("checks"))
    checks["14 the torn bytes are gone and only whole lines follow"] = (
        c is not None
        and length is not None
        and torn_kept(after[name], snapshot[name], c, length, dropped_f)
    )
    checks["15 every line of all three files parses"] = all(ok for ok, _ in parsed.values())
    return {
        "seed": seed,
        "started_utc": started,
        "anchor": {"f": f, "file": name, "n": n, "c": c, "L": length, "W_f": ref["W"][name]},
        "harness_miss": not checks[LANDED["torn"]],
        "marker": torn,
        "kill_utc": kill_utc,
        "orchestrator_alive_at_kill": alive,
        "lines_on_disk_after_kill": killed_at,
        "torn_bytes_at_kill": {n_: torn_tail(b) for n_, b in snapshot.items()},
        "torn_tail_at_kill_hex": {
            n_: b[len(b) - torn_tail(b) :][-64:].hex() for n_, b in snapshot.items()
        },
        "after_resume": {
            "file": name,
            "size": len(after[name]),
            "last_bytes_hex": after[name][-64:].hex(),
            "parse": {n_: why for n_, (ok, why) in parsed.items() if not ok},
        },
        "reader_drops_at_resume": drops,
        "resume_exit": code,
        "resume_step": step,
        "checks": checks,
        "clean": all(checks.values()),
        **verdict,
    }


# -- the real binary ------------------------------------------------------------------------

#: How long the endpoint holds the anchored request, at most, and how long the
#: harness waits for it to be reached.
HOLD_S = 300.0
REACH_S = 600.0
#: How long the harness waits for the swapped command's process to appear, how long after
#: the recovery's exit it watches the heartbeat for growth (point 13), and how long a killed
#: session has to be gone (arm D's landing rules).
SEEN_S = 120.0
QUIET_S = 3.0
GONE_S = 5.0


def utc_ms() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Anchor:
    """The endpoint side of a held-request kill: fire on one request, hold it open."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.target: tuple[str, int] | None = None
        self.fired = threading.Event()
        self.release = threading.Event()
        self.fired_utc: str | None = None

    def arm(self, subtask_id: str, request: int) -> None:
        with self._lock:
            self.target = (subtask_id, request)
            self.fired_utc = None
        self.fired.clear()
        self.release.clear()

    def __call__(self, thread: str, cwd: str, results: int) -> dict[str, Any] | None:
        with self._lock:
            hit = self.target == (Path(cwd).name, results + 1) and thread == "main"
            if hit:
                self.target = None
                self.fired_utc = utc_ms()
        if hit:
            self.fired.set()
            self.release.wait(timeout=HOLD_S)
        return None


class ToolAnchor:
    """The endpoint side of a tool kill: serve a long command, once, in place of one step."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.target: tuple[str, int] | None = None
        self.step: dict[str, Any] | None = None
        self.fired = threading.Event()
        self.fired_utc: str | None = None

    def arm(self, subtask_id: str, request: int, step: dict[str, Any] | None) -> None:
        with self._lock:
            self.target = (subtask_id, request) if step is not None else None
            self.step = step
            self.fired_utc = None
        self.fired.clear()

    def __call__(self, thread: str, cwd: str, results: int) -> dict[str, Any] | None:
        with self._lock:
            hit = self.target == (Path(cwd).name, results + 1) and thread == "main"
            if not hit:
                return None
            self.target = None
            self.fired_utc = utc_ms()
            step = self.step
        self.fired.set()
        return step


def session_of(run_dir: Path, subtask_id: str) -> dict[str, Any] | None:
    """The recorded session of ``subtask_id`` not yet marked ended, if there is one."""
    for record_path in sorted((run_dir / "sessions").glob("*/process.json")):
        if (record_path.parent / "ended.json").exists():
            continue
        record: dict[str, Any] = json.loads(record_path.read_text())
        if any(f"subtask {subtask_id} " in part for part in record["argv"]):
            return record
    return None


def commands(pids: list[int]) -> dict[int, str]:
    """The command line of each of ``pids`` still running, from one ``ps`` call."""
    if not pids:
        return {}
    out = subprocess.run(
        ["ps", "-ww", "-o", "pid=,command=", "-p", ",".join(str(p) for p in pids)],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
    ).stdout
    found: dict[int, str] = {}
    for row in out.splitlines():
        pid, _, command = row.strip().partition(" ")
        if pid.isdigit():
            found[int(pid)] = command.strip()
    return found


def carrying(marker: str) -> list[int]:
    """Every process on the machine whose command line carries ``marker``."""
    out = subprocess.run(
        ["ps", "-axww", "-o", "pid=,command="],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
    ).stdout
    me = os.getpid()
    return [
        int(pid)
        for pid, _, command in (row.strip().partition(" ") for row in out.splitlines())
        if pid.isdigit() and int(pid) != me and marker in command
    ]


def heartbeat(data: bytes) -> dict[str, Any]:
    """A heartbeat's size, its line count, how many lines parse, and its latest stamp.

    The latest is the largest stamp that parses, not the last line's: point 12 asks
    whether any line is stamped later than the stop.
    """
    rows = [r for r in data.split(b"\n") if r.strip()]
    stamps: list[float] = []
    for row in rows:
        try:
            stamps.append(float(row))
        except ValueError:
            continue
    return {
        "size": len(data),
        "lines": data.count(b"\n"),
        "parsed": len(stamps),
        "last": max(stamps) if stamps else None,
    }


def no_beat_after(beat: dict[str, Any], stop_epoch: float | None) -> bool:
    """Point 12: no heartbeat line stamped later than the stop. Fails with nothing to read.

    A heartbeat with no line that parses fails, not passes (§8c item 4): R-OR-01's check
    passed it by default.
    """
    return stop_epoch is not None and beat["last"] is not None and beat["last"] <= stop_epoch


def no_growth(size_at_exit: int, size_later: int, beat: dict[str, Any]) -> bool:
    """Point 13: the heartbeat's size is the same at the recovery's exit and 3 s later.

    Fails, as point 12 does, when the heartbeat has no line that parses.
    """
    return beat["parsed"] > 0 and size_at_exit == size_later


class Beat:
    """A heartbeat file, held open once found.

    So a directory removed after the kill (arm D2: the live orchestrator removes the
    session's temporary directory) does not take it away.
    """

    def __init__(self) -> None:
        self.path: str | None = None
        self.fd: int | None = None
        self.found_utc: str | None = None

    def attach(self, path: str) -> bool:
        if self.fd is not None:
            return True
        try:
            self.fd = os.open(path, os.O_RDONLY)
        except OSError:
            return False
        self.path, self.found_utc = path, utc_ms()
        return True

    def read(self) -> bytes:
        if self.fd is None:
            return b""
        size = os.fstat(self.fd).st_size
        return os.pread(self.fd, size, 0)

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def heartbeat_command(name: str) -> str:
    """Arms C and D2's long-running command (§5).

    A foreground loop that appends a sub-second stamp every 0.1 s, about five minutes at
    most, to a file named ``name`` (unique to the cycle; it marks the command's process) in
    the session's own temporary directory, where a sandboxed shell may write, outside the
    worktree. macOS's ``date`` has no ``%N``; Perl's ``Time::HiRes`` gives the stamp. The
    loop's output is redirected once, so the shell holds the file open while it runs.
    """
    stamp = "/usr/bin/perl -MTime::HiRes=time -e 'printf(\"%.6f\\n\", time)'"
    return (
        f'i=0; while [ $i -lt 2500 ]; do {stamp}; sleep 0.1; i=$((i+1)); done >> "$TMPDIR/{name}"'
    )


def find_heartbeat(name: str, marked: list[int]) -> str | None:
    """Where the session's shell opened the heartbeat ``name``: its temporary directory."""
    for pattern in (f"/private/tmp/pg-*/{name}", f"/private/tmp/pg-*/*/{name}"):
        hits = glob.glob(pattern)
        if len(hits) == 1:
            return hits[0]
    for pid in marked:
        out = subprocess.run(
            ["/usr/sbin/lsof", "-a", "-p", str(pid), "-d", "1", "-Fn"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        for row in out.splitlines():
            if row.startswith("n") and row.endswith(f"/{name}"):
                return row[1:]
    return None


def epoch_of(ts: str) -> float:
    """An event line's timestamp as epoch seconds."""
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC).timestamp()


def fixture_dir(tag: str, seed: int) -> Path:
    """Arm F's directory for one cycle, under ``/tmp``.

    There the sandboxed shell may read, run and write, outside the worktree; its path is
    unique to the cycle and marks the run.
    """
    return Path("/private/tmp") / f"r-or-03-{tag}-seed-{seed}"


def place_fixture(tag: str, seed: int) -> Path:
    """Write arm F's fixture for one cycle; return its path, the cycle's marker."""
    where = fixture_dir(tag, seed)
    if where.exists():
        shutil.rmtree(where)
    where.mkdir(mode=0o755)
    fixture = where / f"r-or-03-fixture-{tag}-{seed}.pl"
    shutil.copyfile(HERE / "r_or_04_detached_fixture.pl", fixture)
    fixture.chmod(0o755)
    return fixture


def fixture_processes(named: dict[int, str], fixture: str) -> list[int]:
    """The pids whose own argv is arm F's fixture run by Perl, not a shell that names it."""
    return [pid for pid, command in named.items() if command.split() == ["/usr/bin/perl", fixture]]


def side_records(where: Path) -> dict[str, dict[str, Any]]:
    """Arm F's side file, by stage (``started``, ``detached``)."""
    path = where / "side.jsonl"
    found: dict[str, dict[str, Any]] = {}
    if path.exists():
        for row in path.read_text().splitlines():
            try:
                record = json.loads(row)
            except ValueError:
                continue
            found[str(record.get("stage"))] = record
    return found


def proc_facts(p: Proc, named: dict[int, str], marker: str) -> dict[str, Any]:
    """One process of the tree at the kill: pid, parent, start, group, session, marker."""
    return {
        "pid": p.pid,
        "ppid": p.ppid,
        "started": p.started,
        "pgid": procs.group_of(p.pid),
        "sid": procs.session_of(p.pid),
        "carries_marker": marker in named.get(p.pid, ""),
        "command": named.get(p.pid, "")[:200],
    }


def cycle_real(
    out: Path,
    arm: str,
    seed: int,
    ref: dict[str, Any],
    env: dict[str, str],
    install: str,
    hold: Anchor,
    serve: ToolAnchor,
    shape: tuple[int, int],
    point7: str,
) -> dict[str, Any]:
    """Arms B, C, D1, D2 and F (§5): one seeded kill of the orchestrator or of the session."""
    root = out / f"seed-{seed}"
    started = utc()
    requests, bash_at = shape
    session_killed = arm in SESSION_KILLED
    build(
        root,
        env["ANTHROPIC_BASE_URL"],
        infra_retry_delays_s=D_INFRA_RETRY_S if session_killed else (),
    )
    rng = random.Random(DRAW_BASE[arm] + seed)
    subtask = SUBTASKS[rng.randrange(2)]
    anchor: dict[str, Any] = {"subtask": subtask}
    tag = hashlib.sha256(str(out).encode()).hexdigest()[:8]
    beat = Beat()
    where: Path | None = None
    marker = ""
    if arm in TOOL_ARMS:
        delay = rng.randint(0, 20) / 10
        anchor |= {"request": bash_at, "delay_s": delay}
        if arm == "detached":
            fixture = place_fixture(tag, seed)
            where, marker = fixture.parent, str(fixture)
            # Not the last command, so no shell replaces itself with the fixture: one waits for it.
            command = f"/usr/bin/perl {fixture}; true"
        else:
            marker = f"r-or-03-heartbeat-{tag}-{arm}-seed-{seed}.log"
            command = heartbeat_command(marker)
        serve.arm(subtask, bash_at, tool("Bash", command=command))
        fired = serve.fired
    else:
        delay = 0.0
        request = rng.randint(1, requests)
        anchor |= {"request": request}
        hold.arm(subtask, request)
        fired = hold.fired
    events = root / "run" / "events.jsonl"
    proc = spawn(root, arm, "run", env, install)
    deadline = time.monotonic() + REACH_S
    while not fired.wait(timeout=0.05):
        if proc.poll() is not None or time.monotonic() > deadline:
            break
    reached = fired.is_set()
    reached_utc = serve.fired_utc if arm in TOOL_ARMS else hold.fired_utc
    session = session_of(root / "run", subtask) if reached else None
    pid = int(session["pid"]) if session else None
    recorded_start = session.get("started") if session else None

    def alive() -> bool:
        return pid is not None and recorded_start is not None and started_at(pid) == recorded_start

    seen_utc: str | None = None
    waited = 0.0
    if arm in TOOL_ARMS and pid is not None:
        until = time.monotonic() + SEEN_S
        while proc.poll() is None and time.monotonic() < until:
            in_tree = tree(pid)
            named_now = commands([p.pid for p in in_tree])
            marked_now = [p for p, c in named_now.items() if marker in c]
            # Arm F: the wait starts at the first process in the tree whose own argv is the
            # fixture's (§5, read literally; ruling of 4.12.2026), not at the shell whose
            # command line names it. A kill that lands before the fixture has detached
            # fails arm F's landing check and is a harness miss, as the criteria say.
            if where is not None:
                marked_now = fixture_processes(named_now, marker)
            if marked_now:
                seen_utc = utc_ms()
                seen_at = time.monotonic()
                break
            time.sleep(0.02)
        if seen_utc is not None:
            # The wait ``d`` (§5). Arm F's heartbeat is beside its fixture; C and D2's is in
            # the session's temporary directory, found and held open within the wait (D2's
            # directory is removed by the live orchestrator once the session has ended).
            while True:
                if beat.fd is None:
                    path = (
                        str(where / "heartbeat.log")
                        if where is not None
                        else find_heartbeat(marker, marked_now)
                    )
                    if path:
                        beat.attach(path)
                if time.monotonic() - seen_at >= delay:
                    break
                time.sleep(0.01)
            waited = time.monotonic() - seen_at
    orchestrator_alive = proc.poll() is None
    at_kill = tree(pid) if pid is not None and alive() else []
    named = commands([p.pid for p in at_kill])
    tree_facts = [proc_facts(p, named, marker) for p in at_kill] if marker else []
    marked = [p for p in at_kill if marker and marker in named.get(p.pid, "")]
    alive_before = alive()
    marked_before = bool(marked) and all(started_at(p.pid) == p.started for p in marked)
    ignored_at_kill: dict[int, list[str] | None] = {
        p.pid: procs.ignored_signals(p.pid) for p in marked
    }
    beats_at_kill = heartbeat(beat.read())["lines"]
    kill_utc = utc_ms()
    if session_killed:
        if pid is not None and alive_before:
            os.kill(pid, signal.SIGKILL)
    else:
        proc.send_signal(signal.SIGKILL)
        proc.wait()
    # The files as they stand at the kill: in arm D the orchestrator lives on and writes,
    # so this is read before anything else is waited for.
    snapshot = {name: (root / "run" / name).read_bytes() for name in FILES}
    killed_at = lines(events)
    alive_after = alive()
    marked_after = bool(marked) and all(started_at(p.pid) == p.started for p in marked)
    orchestrator_alive_after = proc.poll() is None
    gone_utc: str | None = None
    if session_killed:
        until = time.monotonic() + GONE_S
        while time.monotonic() < until and alive():
            time.sleep(0.02)
        gone_utc = None if alive() else utc_ms()
    if arm in TOOL_ARMS and beat.fd is None:
        until = time.monotonic() + GONE_S
        while time.monotonic() < until and beat.fd is None:
            path = (
                str(where / "heartbeat.log")
                if where is not None
                else find_heartbeat(marker, [p.pid for p in marked])
            )
            if path:
                beat.attach(path)
            else:
                time.sleep(0.02)
    died: list[str] = []

    def watch() -> None:
        # The held request is let go only once the session is gone: so a resume finds it
        # alive and has to stop it (B), and the killed session never reads its answer (D1).
        while alive() and not hold.release.is_set():
            time.sleep(0.05)
        died.append(utc_ms())
        hold.release.set()

    watcher = threading.Thread(target=watch, daemon=True)
    if arm not in TOOL_ARMS:
        watcher.start()
    if session_killed:
        # The orchestrator that was running at the kill recovers by itself; no resume.
        try:
            code: int | None = proc.wait(timeout=900)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            code = None
        step = printed_step(root / "run.out")
    else:
        code, step = recover(root, arm, env, install)
    hold.arm("", 0)  # disarm, and release anything still held
    hold.release.set()
    serve.arm("", 0, None)
    if arm not in TOOL_ARMS:
        watcher.join(timeout=10)
    recovered_utc = utc_ms()
    size_at_exit = len(beat.read())
    if arm in TOOL_ARMS:
        time.sleep(QUIET_S)
    data = beat.read()
    beat_facts = heartbeat(data)
    still_there = [p for p in at_kill if started_at(p.pid) == p.started]
    carriers = carrying(marker) if marker else []
    verdict = judge(root, snapshot, ref, killed_at, point7)
    all_events = read_events(events)
    after = all_events[killed_at:]
    killed_id = str(session["session_id"]) if session else None
    stopped = [e for e in after if e.kind == "leftover_stopped" and e.session_id == killed_id]
    fresh = [
        (i, e)
        for i, e in enumerate(after)
        if e.kind == "session_ended"
        and e.subtask_id == subtask
        and e.session_id != killed_id
        and e.attempt == 1
        and e.outcome == "completed"
    ]
    checks: dict[str, bool] = {}
    record: dict[str, Any] = {}
    exited_by_itself = code is not None and code >= 0
    if arm in ("real", "session-request"):
        landed = reached and orchestrator_alive and alive_before
        if session_killed:
            landed = (
                landed and gone_utc is not None and orchestrator_alive_after and exited_by_itself
            )
        else:
            landed = landed and alive_after
    else:
        landed = (
            reached
            and seen_utc is not None
            and orchestrator_alive
            and alive_before
            and marked_before
            and marked_after
        )
        if session_killed:
            landed = (
                landed and gone_utc is not None and orchestrator_alive_after and exited_by_itself
            )
        else:
            landed = landed and alive_after
    if arm == "detached":
        sides = side_records(where) if where is not None else {}
        detached = sides.get("detached", {})
        fixture_pid = detached.get("pid")
        at = {f["pid"]: f for f in tree_facts}
        own = at.get(fixture_pid, {}) if isinstance(fixture_pid, int) else {}
        binary = at.get(pid, {}) if pid is not None else {}
        shell = at.get(own.get("ppid"), {}) if own else {}
        kernel_ignored = ignored_at_kill.get(fixture_pid) if isinstance(fixture_pid, int) else None
        detached_ok = (
            bool(own)
            and own["carries_marker"]
            and own["pgid"] is not None
            and own["sid"] is not None
            and own["pgid"] == detached.get("pgid")
            # The fixture reads its session with getsid(2); where that read failed (-1), the
            # id its own setsid returned stands for it.
            and own["sid"]
            in {detached.get("sid"), detached.get("setsid") if detached.get("sid") == -1 else None}
            and own["pgid"] not in (binary.get("pgid"), shell.get("pgid"))
            and own["sid"] not in (binary.get("sid"), shell.get("sid"))
            and "TERM" in detached.get("ignored", [])
            and kernel_ignored is not None
            and "SIGTERM" in kernel_ignored
        )
        landed = landed and detached_ok
        record["fixture"] = {
            "path": marker,
            "side_file": sides,
            "pid": fixture_pid,
            "at_kill": own,
            "binary_at_kill": binary,
            "shell_at_kill": shell,
            "ignored_by_the_kernel_at_kill": kernel_ignored,
            "detached_as_required": detached_ok,
        }
    checks[LANDED[arm]] = landed
    if session_killed:
        checks["2-D the orchestrator exited 0 by itself with the run done"] = (
            code == 0 and step == "done"
        )
        checks = {
            **checks,
            **{k.replace("3 ", "3-D ", 1): v for k, v in verdict["checks"].items() if k[0] == "3"},
        }
        ended_lines = [
            (i, e)
            for i, e in enumerate(all_events)
            if e.kind == "session_ended" and e.session_id == killed_id
        ]
        retries = [
            (i, e)
            for i, e in enumerate(all_events)
            if e.kind == "infra_retry_scheduled" and e.subtask_id == subtask and e.attempt == 1
        ]
        bad = [e.kind for e in all_events if e.kind in ("attempt_rejected", "escalated", "halted")]
        checks["8-D the killed session's end is one infrastructure end, then one retry"] = (
            len(ended_lines) == 1
            and ended_lines[0][1].outcome == "infrastructure"
            and len(retries) == 1
            and retries[0][0] > ended_lines[0][0]
            and not bad
        )
        fresh_all = [
            (i, e)
            for i, e in enumerate(all_events)
            if e.kind == "session_ended"
            and e.subtask_id == subtask
            and e.session_id != killed_id
            and e.attempt == 1
            and e.outcome == "completed"
        ]
        checks["9-D a fresh session completed the same attempt after the retry"] = (
            len(fresh_all) == 1 and bool(retries) and fresh_all[0][0] > retries[0][0]
        )
        sdir = root / "run" / "sessions" / (killed_id or "none")
        record["killed_session"] = {
            "session_ended": [e.model_dump(mode="json") for _, e in ended_lines],
            "infra_retries": [e.model_dump(mode="json") for _, e in retries],
            "fresh_session": fresh_all[0][1].session_id if fresh_all else None,
            "ended_json": _json_or_none(sdir / "ended.json"),
            "after_stop_json": _json_or_none(sdir / "after_stop.json"),
            "stop_confirmed": killed_id is not None
            and (sdir / "ended.json").exists()
            and not (sdir / "after_stop.json").exists(),
            "attempt_rejected_escalated_halted": bad,
        }
        record["orchestrator"] = {"exit": code, "printed_step": step}
        stop_epoch = epoch_of(ended_lines[0][1].ts) if ended_lines else None
    else:
        checks["2 resume exited 0 with the run done"] = code == 0 and step == "done"
        checks.update({k: v for k, v in verdict["checks"].items() if k[0] == "3"})
        checks["8 the live session was stopped as a leftover"] = len(stopped) == 1
        checks["9 a fresh session on the same attempt completed"] = len(fresh) == 1
        stop_epoch = epoch_of(stopped[0].ts) if stopped else None
    checks.update({k: v for k, v in verdict.pop("checks").items() if k[0] != "3"})
    if arm in TOOL_ARMS:
        checks["10 every process of the tree at the kill is gone"] = (
            bool(at_kill) and not still_there
        )
        checks["11 no process carries the marker"] = not carriers
        twelve = "12-D" if session_killed else "12"
        checks[f"{twelve} no heartbeat stamped after the stop"] = no_beat_after(
            beat_facts, stop_epoch
        )
        checks["13 the heartbeat did not grow after the recovery"] = no_growth(
            size_at_exit, len(data), beat_facts
        )
    if arm == "detached":
        needed = stopped[0].killed if stopped else 0
        checks["16 the SIGKILL fallback ran"] = needed >= 1
    cleanup = _clean_up(at_kill, marker) if arm in TOOL_ARMS else []
    if where is not None:
        for name in ("side.jsonl", "heartbeat.log"):
            if (where / name).exists():
                shutil.copyfile(where / name, root / f"fixture-{name}")
        shutil.rmtree(where, ignore_errors=True)
    elif arm in TOOL_ARMS and data:
        (root / "heartbeat.log").write_bytes(data)
    beat.close()
    harness_miss = not landed or (arm == "detached" and not checks["16 the SIGKILL fallback ran"])
    return {
        "seed": seed,
        "started_utc": started,
        "R": requests,
        "b": bash_at,
        "anchor": anchor,
        "harness_miss": harness_miss,
        "anchor_reached_utc": reached_utc,
        "marker_seen_utc": seen_utc,
        "waited_s": round(waited, 3),
        "kill_utc": kill_utc,
        "killed": "session" if session_killed else "orchestrator",
        "orchestrator_alive_at_kill": orchestrator_alive,
        "orchestrator_alive_just_after_kill": orchestrator_alive_after,
        "session": {
            "session_id": killed_id,
            "pid": pid,
            "recorded_start": recorded_start,
            "alive_just_before_kill": alive_before,
            "alive_just_after_kill": alive_after,
            "seen_dead_utc": gone_utc or (died[0] if died else None),
            "processes_in_tree_at_kill": len(at_kill),
            "leftover_stopped": [{"pid": e.pid, "killed": e.killed, "ts": e.ts} for e in stopped],
        },
        "tree_at_kill": tree_facts,
        "marker": marker,
        "marker_alive_just_before_kill": marked_before,
        "marker_alive_just_after_kill": marked_after,
        "ignored_signals_at_kill": {str(k): v for k, v in ignored_at_kill.items()},
        "heartbeat": {
            "path": beat.path,
            "found_utc": beat.found_utc,
            "lines_at_kill": beats_at_kill,
            "lines_total": beat_facts["lines"],
            "lines_parsed": beat_facts["parsed"],
            "last_stamp": beat_facts["last"],
            "stop_stamp": stop_epoch,
            "size_at_recovery_exit": size_at_exit,
            "size_after_quiet": len(data),
        }
        if arm in TOOL_ARMS
        else None,
        "after_recovery": {
            "recovery_exit_utc": recovered_utc,
            "tree_processes_still_alive": [p.pid for p in still_there],
            "marker_carriers": carriers,
            "harness_cleanup_killed": cleanup,
        },
        "lines_on_disk_after_kill": killed_at,
        "torn_bytes_at_kill": {n: torn_tail(b) for n, b in snapshot.items()},
        "recovery_exit": code,
        "recovery_step": step,
        "fresh_session": fresh[0][1].session_id if fresh else None,
        **record,
        "checks": checks,
        "clean": all(checks.values()),
        **verdict,
    }


def _json_or_none(path: Path) -> Any:  # noqa: ANN401 - a record as written
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _clean_up(at_kill: list[Proc], marker: str) -> list[int]:
    """After everything is judged: stop what the recovery left, so the next cycle starts clean.

    Recorded, never scored: a process killed here was already counted by points 10 and 11.
    """
    killed = []
    for p in at_kill:
        if started_at(p.pid) == p.started:
            try:
                os.kill(p.pid, signal.SIGKILL)
                killed.append(p.pid)
            except ProcessLookupError:
                pass
    for pid in carrying(marker) if marker else []:
        try:
            os.kill(pid, signal.SIGKILL)
            killed.append(pid)
        except ProcessLookupError:
            pass
    return sorted(set(killed))


def seeds(spec: str) -> list[int]:
    first, _, last = spec.partition("-")
    return list(range(int(first), int(last or first) + 1))


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def src_matches(commit: str) -> bool:
    """Whether ``src/`` at ``HEAD`` is ``src/`` at ``commit``, both read as tree hashes.

    A hash that cannot be read (outside a checkout, a commit not in its history) is no
    match: two empty answers are not two equal trees.
    """
    here, pinned = _git("rev-parse", "HEAD:src"), _git("rev-parse", f"{commit}:src")
    return bool(here) and bool(pinned) and here == pinned


#: The orchestrator code under test: ``src/`` must be this commit's ``src/`` (§2).
SRC_COMMIT = "1c5e988"
#: The pinned runtime (§2): Claude Code 2.1.301, the darwin-arm64 release binary.
BINARY_SHA256 = "1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99"
#: Credentials the driver never passes on: only the dummy key reaches a session.
OTHER_CREDENTIALS = (
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_REFRESH_TOKEN",
    "ANTHROPIC_API_KEY",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


#: The harness files each arm imports or runs, besides this file (§8b: every one stamped).
COMMON_FILES = (
    "scripted_endpoint.py",
    "git_rig.py",
    "r_or_04_procs.py",
    "r_or_04_torn_writer.py",
)


def harness_files(arm: str) -> dict[str, str]:
    """The sha256 of every harness file the arm imports or runs, by path from the repository."""
    files = [HERE / "kill_cycles.py", *(HERE / n for n in COMMON_FILES)]
    files.append(REPO_ROOT / "tests" / "stand_in_roles.py")
    if arm == "detached":
        files.append(HERE / "r_or_04_detached_fixture.pl")
    return {str(p.relative_to(REPO_ROOT)): _sha256(p) for p in files}


def _machine() -> dict[str, Any]:
    found: dict[str, Any] = {
        "host": platform.node(),
        "platform": platform.platform(),
        "macos": platform.mac_ver()[0],
        "loadavg": list(os.getloadavg()),
    }
    for name in ("cpu.stat", "cpu.pressure"):
        cgroup = Path("/sys/fs/cgroup") / name
        if cgroup.is_file():
            found[f"cgroup_{name}"] = cgroup.read_text().strip()
    return found


def stamp_and_refusals(arm: str, seeds_spec: str, out: Path) -> tuple[dict[str, Any], list[str]]:
    """What every output carries, and why the driver refuses to run, if it does (§8b)."""
    binary = os.environ.get("PHYSGATE_CLAUDE_BIN", "")
    shape = script_shape(session_script())
    mode = procs.GETSID if procs.getsid_readable() else procs.PGID
    with tempfile.TemporaryDirectory(prefix="r-or-03-control-") as scratch:
        control = procs.positive_control(left_running, Path(scratch), mode)
    try:
        version: str | None = binary_version(binary) if binary else None
    except Exception as exc:  # noqa: BLE001 - recorded, and refused below for real arms
        version = f"unreadable: {exc!r}"[:200]
    stamp = {
        "experiment": "R-OR-03",
        "arm": arm,
        "arm_letter": ARMS[arm],
        "seeds": seeds_spec,
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "src_commit": SRC_COMMIT,
        "src_is_src_of": SRC_COMMIT if src_matches(SRC_COMMIT) else None,
        "harness_sha256": _sha256(Path(__file__)),
        "endpoint_sha256": _sha256(HERE / "scripted_endpoint.py"),
        "harness_files_sha256": harness_files(arm),
        "claude_bin": binary,
        "claude_bin_sha256": _sha256(Path(binary)) if binary else "",
        "claude_version": version,
        "R": shape[0],
        "b": shape[1],
        "infra_retry_delays_s": list(D_INFRA_RETRY_S) if arm in SESSION_KILLED else [],
        "point7_reads": mode,
        "point7_fallback_to_process_group": mode == procs.PGID,
        "point7_positive_control": control,
        "out": str(out),
        "machine": _machine(),
        "started_utc": utc(),
    }
    refused = []
    if not binary:
        # Every arm: the rig's run configuration records the binary's version, which must
        # be a pinned one, even where the stand-in session never starts it.
        refused.append("PHYSGATE_CLAUDE_BIN is not set")
    if stamp["dirty"]:
        refused.append("the tree is not clean")
    if stamp["src_is_src_of"] != SRC_COMMIT:
        refused.append(f"src/ is not src/ at {SRC_COMMIT}")
    if arm in REAL and stamp["claude_bin_sha256"] != BINARY_SHA256:
        refused.append("the Claude Code binary is not the pinned one")
    if out.exists():
        refused.append(f"the output directory {out} already exists")
    if not control["passed"]:
        refused.append("the point-7 positive control failed")
    return stamp, refused


def main() -> None:
    if sys.argv[1:2] == ["child"]:
        root, arm, mode, install = sys.argv[2:6]
        sys.exit(child(Path(root), arm, mode, install))
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=list(ARMS), required=True)
    parser.add_argument("--seeds", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve() / args.arm
    stamp, refused = stamp_and_refusals(args.arm, args.seeds, out)
    if refused:
        print(json.dumps({"refused": refused, **stamp}), flush=True)
        sys.exit(2)
    out.mkdir(parents=True)
    print(json.dumps(stamp), flush=True)
    install = out / "install"
    # Every arm: the command checks a reused installation against the source, and the
    # stand-in arms' sessions never use it.
    prepare_install(install, REPO_ROOT)
    script = session_script()
    shape = script_shape(script)
    hold = Anchor()
    serve = ToolAnchor()
    with serving(script) as (api, url):
        env = {
            **{k: v for k, v in os.environ.items() if k not in OTHER_CREDENTIALS},
            "ANTHROPIC_API_KEY": DUMMY_KEY,
            "ANTHROPIC_BASE_URL": url,
            "DISABLE_AUTOUPDATER": "1",
        }
        ref = reference_run(out, args.arm, env, str(install))
        print(
            json.dumps({"reference": {k: v for k, v in ref.items() if k != "payloads"}}),
            flush=True,
        )
        if (
            ref["exit"] != 0
            or ref["step"] != "done"
            or (args.arm == "torn" and min(ref["W"].values()) < 1)
        ):
            # Every cycle is judged against the reference (§5); a broken one judges nothing.
            stopped = {**stamp, "reference": {k: v for k, v in ref.items() if k != "payloads"}}
            stopped["stopped"] = (
                "the reference run did not end done, or (arm E) a file received no line "
                "from the orchestrator's process; no cycle was run"
            )
            (out / "results.json").write_text(json.dumps({"summary": stopped, "cycles": []}))
            print(json.dumps(stopped), flush=True)
            sys.exit(3)
        api.on_request = serve if args.arm in TOOL_ARMS else hold
        results = []
        for seed in seeds(args.seeds):
            if args.arm in REAL:
                result = cycle_real(
                    out,
                    args.arm,
                    seed,
                    ref,
                    env,
                    str(install),
                    hold,
                    serve,
                    shape,
                    str(stamp["point7_reads"]),
                )
            elif args.arm == "torn":
                result = cycle_torn(out, seed, ref, env, str(install))
            else:
                result = cycle_fake(out, args.arm, seed, ref, env, str(install))
            result["machine_at_end"] = _machine()
            results.append(result)
            print(json.dumps(result), flush=True)
        requests = list(api.requests)
        failures = list(api.failures)
    landed = LANDED[args.arm]
    layer = sorted({json.dumps(s, sort_keys=True) for r in results for s in r.get("os_layer", [])})
    summary = {
        **stamp,
        "reference": {k: v for k, v in ref.items() if k != "payloads"},
        "cycles": len(results),
        "kills_landed": sum(r["checks"][landed] for r in results),
        "harness_misses": sum(
            bool(r.get("harness_miss", not r["checks"][landed])) for r in results
        ),
        "clean": sum(r["clean"] for r in results),
        "not_clean": {
            str(r["seed"]): [k for k, v in r["checks"].items() if not v]
            for r in results
            if not r["clean"]
        },
        "os_layer_states_seen": [json.loads(s) for s in layer],
        "os_layer_one_state": len(layer) <= 1,
        "endpoint_requests": len(requests),
        "requests_with_another_credential": sum(r.carried_other_credential for r in requests),
        "endpoint_failures": failures,
        "machine_at_end": _machine(),
        "finished_utc": utc(),
    }
    (out / "results.json").write_text(json.dumps({"summary": summary, "cycles": results}, indent=1))
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
