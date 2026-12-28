"""One real-model kill-and-resume cycle on the subscription: the close-out spot check.

Run as a script, never collected as a test, and never without saying which kind:

    python spot_check.py --variant a --dry-run --out <dir>   # scripted endpoint, dummy token
    python spot_check.py --variant a --real --out <dir>      # the real API, the subscription

Variant ``a`` starts the run from a fixed plan, as the kill harness does (no
decomposition call). Variant ``b`` makes the run's one real decomposition call
first, with a brief that prescribes the same plan.

The run is one electrical subtask whose specification says exactly which file
to write and which node to propose. ``physgate run`` is driven in a child
process and killed as soon as the role session's captured stream shows its
first tool result, if the session's pid is alive with its recorded start time
just before and just after the kill; otherwise the cycle is a harness miss and
nothing is repeated. ``physgate resume`` then runs in a new child process.

With ``--real`` the token is read from the env file (``CLAUDE_CODE_OAUTH_TOKEN``
only), held in memory, and handed to the orchestrator's child processes in
their environment. It is never printed, never put on a command line and never
written by this script; the orchestrator writes it only into a session's login
file. At the end every file this script's run left is scanned for it, and only
the count is printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))

from git_rig import Gate, Reviewer, config, sh, target_repo  # noqa: E402
from kill_cycles import left_running, node, printed_step  # noqa: E402
from scripted_endpoint import DUMMY_OAUTH_TOKEN, Script, serving, text, tool  # noqa: E402

import physgate.orchestrator.cli as orchestrator_cli  # noqa: E402
from physgate.cli import main as physgate_main  # noqa: E402
from physgate.knowledge import loader  # noqa: E402
from physgate.orchestrator.accounting import TokenAccount  # noqa: E402
from physgate.orchestrator.decompose import (  # noqa: E402
    Outcome,
    Plan,
    PlannedModule,
    binary_version,
    read_stream,
    start_run,
)
from physgate.orchestrator.events import read_events  # noqa: E402
from physgate.orchestrator.git import commit_all, head_of  # noqa: E402
from physgate.orchestrator.install import prepare_install  # noqa: E402
from physgate.orchestrator.processes import started_at, tree  # noqa: E402
from physgate.orchestrator.run_config import (  # noqa: E402
    ModelStrings,
    RunBounds,
    RunConfig,
    endpoint_of,
)
from physgate.state.schema import Node  # noqa: E402
from physgate.state.store import journal_records_after  # noqa: E402

VARIABLE = "CLAUDE_CODE_OAUTH_TOKEN"
MODEL = "claude-sonnet-5"
REVIEWER = "claude-opus-5-5"
MODULE_DIR = "modules/driver"
PROPOSAL = "electrical.driver"
REACH_S = 900.0
RESUME_S = 1800.0

SPEC = (
    f"Create the file {MODULE_DIR}/driver.py containing exactly these two lines:\n\n"
    "def current_limit_a() -> float:\n"
    "    return 1.5\n\n"
    f"Then propose one node by writing the JSON below, exactly, to "
    f".physgate/proposals/{PROPOSAL}.json:\n\n"
    f"{json.dumps(node(PROPOSAL), indent=1)}\n\n"
    "Do nothing else. When both files are written, reply with the single word done.\n"
)
INTERFACE = node("iface.bus", kind="interface")
BRIEF = (
    "Plan exactly one module: name 'driver', role 'electrical', module_dir "
    f"'{MODULE_DIR}', and use the text between the markers below, verbatim, as its "
    "specification.\n<<<\n"
    f"{SPEC}>>>\n"
    "Plan exactly one interface node, this one, verbatim:\n"
    f"{json.dumps(INTERFACE)}\n"
)


C1 = "1 credential accepted"
C2 = "2 kill mid-session"
C3 = "3 resume exited 0, run done"
C4 = "4 leftover stopped, nothing left running"
C5 = "5 a fresh session completed attempt 1"
C6 = "6 every request answered by the pinned model"
C7 = "7 routing tokens 0"
C8 = "8 the token in no file"
C9 = "9 one journal write per node, one merge"
C10 = "10 one decomposition request, pinned model, one module"
C11 = "11 the managed-settings tier unchanged under every invocation"


def applicable(variant: str) -> tuple[str, ...]:
    """The pass conditions a variant is judged by."""
    common = (C1, C2, C3, C4, C5, C6, C7, C8, C9, C11)
    return (*common, C10) if variant == "b" else common


def verdict(checks: dict[str, bool], variant: str) -> tuple[bool, list[str]]:
    """Passed only when every applicable condition was evaluated and holds.

    Returns the verdict and the conditions never reached: a run that stopped
    before a check has not passed it.
    """
    not_reached = [c for c in applicable(variant) if c not in checks]
    return not not_reached and all(checks[c] for c in applicable(variant)), not_reached


def managed_cache(config_dir: Path) -> dict[str, str | None]:
    """What the binary left of the managed tier in one invocation's configuration directory."""
    found: dict[str, str | None] = {}
    for name in ("remote-settings.json", "policy-limits.json"):
        path = config_dir / name
        found[name] = path.read_text()[:400] if path.exists() else None
    return found


def printed_json(path: Path) -> dict[str, Any]:
    """The JSON object a command printed, or an empty one."""
    text = path.read_text(errors="replace") if path.exists() else ""
    start = text.find("{")
    try:
        found = json.loads(text[start:]) if start >= 0 else {}
    except json.JSONDecodeError:
        return {}
    return found if isinstance(found, dict) else {}


def utc_ms() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def load_token(env_file: Path) -> str:
    """The token's value from the env file; only that line is read. Never printed."""
    for raw in env_file.read_text().splitlines():
        line = raw.strip().removeprefix("export ").strip()
        if line.startswith(f"{VARIABLE}="):
            value = line.split("=", 1)[1].strip().strip("'\"")
            if value:
                return value
    msg = f"{VARIABLE} is not set in {env_file}"
    raise SystemExit(msg)


def params() -> dict[str, Any]:
    """The run parameters, as a parameters file holds them."""
    return {
        "auth": "subscription",
        "account": "a-test-account",
        "gate_mode": "on",
        "models": ModelStrings(
            decomposition=MODEL, roles={"electrical": MODEL}, reviewers={"electrical": REVIEWER}
        ).model_dump(),
        "bounds": RunBounds(
            binary_max_retries=0,
            session_wall_clock_s=900.0,
            session_max_turns=20,
            infra_retry_delays_s=(),
        ).model_dump(mode="json"),
        "token_ceiling": 400_000,
        "reportable": False,
        "effort": "high",
        "max_output_tokens": 64000,
        "thinking_display": "summarized",
        "role_python": None,
        "tool_environment": None,
        "tool_servers": None,
        "tool_search": "denied",
        "python_bytecode": "not_written",
        "escalation_backend": "rules",
        "queue_decisions": "record",
        # A real run: inside the OS layer, or not at all.
        "os_layer_absent": "refuse",
        "reviewers": "paired",
        "skills": "on",
        "hooks": "on",
        "ablation": False,
        "design_review": "off",
        "parts_on_hand": "off",
        "review_compaction": "off",
        "assumptions": "off",
        "plan_review_effort": None,
        "plan_review_max_output_tokens": None,
        "review_repair_resumes": None,
        "sizing_restart": None,
        "accounting_mismatch": "halt",
        "review_input_bound": None,
        "review_earlier_sessions": None,
        "session_limit_end": None,
        "limits": {},
        "autonomy": "level4",
        "held_out": [],
        "held_out_canaries": [],
        "held_out_sha256": [],
        "withheld_whole": [],
        "network": "open",
    }


def start_fixed(root: Path, endpoint: str, version: str) -> None:
    """Variant (a): the run started from the fixed plan, with no model call."""
    repo = target_repo(root)
    seed_knowledge(repo)
    cfg = RunConfig.model_validate_json(
        json.dumps(
            {
                **config().model_dump(mode="json"),
                **params(),
                "target_head": head_of(repo, "master"),
                "endpoint": endpoint,
                "claude_version": version,
            }
        )
    )
    plan = Plan(
        modules=(
            PlannedModule(name="driver", role="electrical", module_dir=MODULE_DIR, spec=SPEC),
        ),
        interface_nodes=(Node.model_validate(INTERFACE),),
    )
    outcome = Outcome(
        session_id="no-call",
        ok=True,
        cause=None,
        detail="",
        plan=plan,
        usage=(),
        model=MODEL,
        num_turns=1,
    )
    # The stand-in library is the fixture content just committed to the target, so
    # the copy at decomposition finds it identical and leaves it.
    start_run(outcome, config=cfg, run_dir=root / "run", target_repo=repo, library=repo).close()


def child(root: Path, mode: str, install: str) -> int:
    """One orchestrator process: ``physgate decompose``, ``run`` or ``resume``."""
    if mode == "decompose":
        # The real library carries no ``electrical`` content: the stand-in library is
        # the fixture content committed to the target, so the copy leaves it as it is.
        target = root / "target"
        orchestrator_cli._library_root = lambda: target
        return physgate_main(
            [
                "decompose",
                str(root / "brief.md"),
                "--seed",
                "1",
                "--run-id",
                "run-1",
                "--params",
                str(root / "params.json"),
                "--target",
                str(root / "target"),
                "--run-dir",
                str(root / "run"),
            ]
        )
    registrations = orchestrator_cli.Registrations(
        gate=Gate(), reviewers={"electrical": Reviewer(model=REVIEWER)}
    )
    argv = [mode, "--run-dir", str(root / "run"), "--target", str(root / "target")]
    return physgate_main(
        [*argv, "--install", install, "--review-root", str(Path(install).parent / "rs")],
        registrations,
    )


def spawn(root: Path, mode: str, env: dict[str, str], install: str) -> subprocess.Popen[bytes]:
    with (root / f"{mode}.out").open("ab") as out:
        return subprocess.Popen(
            [sys.executable, str(Path(__file__)), "child", str(root), mode, install],
            stdout=out,
            stderr=out,
            env=env,
        )


def stream_stats(path: Path) -> dict[str, Any]:
    """Requests, the answering model of each, and tokens from one captured stream.

    Tokens are each message's final usage, read as the orchestrator reads them.
    """
    text = path.read_text(errors="replace") if path.exists() else ""
    _, usages, _ = read_stream(text)
    model_of: dict[str, str | None] = {}
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "assistant":
            message = event.get("message") or {}
            if message.get("id"):
                model_of.setdefault(message["id"], message.get("model"))
    fields = (
        "input_tokens",
        "output_tokens",
        "cache_read_input_tokens",
        "cache_creation_input_tokens",
    )
    return {
        "requests": len(usages),
        "models": [model_of.get(u.message_id) for u in usages],
        "tokens": {f: sum(int(getattr(u.usage, f)) for u in usages) for f in fields},
    }


def live_session(run_dir: Path) -> tuple[dict[str, Any], Path] | None:
    """The role session not yet marked ended, and its captured stream."""
    for record_path in sorted((run_dir / "sessions").glob("*/process.json")):
        if not (record_path.parent / "ended.json").exists():
            return json.loads(record_path.read_text()), record_path.parent / "stdout.jsonl"
    return None


def has_tool_result(stream: Path) -> bool:
    if not stream.exists():
        return False
    for line in stream.read_text(errors="replace").splitlines():
        if '"tool_result"' in line and '"type":"user"' in line.replace(" ", ""):
            return True
    return False


def files_holding(root: Path, secret: str) -> int:
    needle = secret.encode()
    return sum(1 for p in root.rglob("*") if p.is_file() and needle in p.read_bytes())


def seed_knowledge(repo: Path) -> None:
    """Commit fixture-only curated content for the ``electrical`` role into ``repo``.

    The reading hook now requires it before any other tool, for a real session
    as much as a scripted one.
    """
    for relative in loader.always_loaded("electrical"):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {relative.name}\n\nFixture content for the spot-check driver.\n")
    commit_all(repo, "curated knowledge fixture\n")


def session_script() -> Script:
    """The dry run's stand-in for the model: what the specification asks, with a pause."""
    return Script(
        main=[
            *(
                tool("Read", file_path=f"{{cwd}}/{relative.as_posix()}")
                for relative in loader.always_loaded("electrical")
            ),
            tool("Read", file_path="{cwd}/.physgate/specs/{cwd_name}.md"),
            tool("Read", file_path=f"{{cwd}}/.physgate/interfaces/{INTERFACE['id']}.json"),
            tool(
                "Bash",
                command=f"sleep 3; mkdir -p {MODULE_DIR} && printf 'def current_limit_a() "
                f"-> float:\\n    return 1.5\\n' > {MODULE_DIR}/driver.py",
            ),
            tool(
                "Write",
                file_path=f"{{cwd}}/.physgate/proposals/{PROPOSAL}.json",
                content=json.dumps(node(PROPOSAL), indent=1),
            ),
            text("done"),
        ]
    )


def run_cycle(
    root: Path,
    variant: str,
    env: dict[str, str],
    install: str,
    version: str,
    api: Any,  # noqa: ANN401
) -> dict[str, Any]:
    run_dir = root / "run"
    decomposition: dict[str, Any] | None = None
    if variant == "b":
        seed_knowledge(target_repo(root))
        (root / "brief.md").write_text(BRIEF)
        (root / "params.json").write_text(json.dumps(params()))
        code = spawn(root, "decompose", env, install).wait(timeout=900)
        decomposition = {
            "exit": code,
            **stream_stats(run_dir / "decomposition" / "stdout.jsonl"),
            "planned": [
                {"subtask": e.subtask_id, "module_dir": e.module_dir}
                for e in read_events(run_dir / "events.jsonl")
                if e.kind == "subtask_planned"
            ]
            if (run_dir / "events.jsonl").exists()
            else [],
            "cause": printed_json(root / "decompose.out").get("cause"),
            "managed_cache": managed_cache(run_dir / "decomposition" / "config"),
        }
        if api is not None:
            api.script = session_script()
        if code != 0:
            # What can be judged of a run that stopped at decomposition is judged;
            # every other condition is left unreached, never taken as passed.
            events = (
                read_events(run_dir / "events.jsonl") if (run_dir / "events.jsonl").exists() else []
            )
            account = TokenAccount.from_events(events)
            printed = printed_json(root / "decompose.out")
            stopped_checks = {
                C1: printed.get("cause") != "credential_refused",
                C6: bool(decomposition["models"])
                and all(m == MODEL for m in decomposition["models"]),
                C7: account.by_kind().get("routing") is None
                or account.by_kind()["routing"].total() == 0,
                C10: False,
                C11: printed.get("cause") != "managed_settings_changed",
            }
            return {
                "decomposition": decomposition,
                "decompose_printed": printed,
                "stopped": "decomposition did not start a run",
                "checks": stopped_checks,
            }
    else:
        start_fixed(root, endpoint_of(env.get("ANTHROPIC_BASE_URL")), version)

    proc = spawn(root, "run", env, install)
    deadline = time.monotonic() + REACH_S
    found: tuple[dict[str, Any], Path] | None = None
    while proc.poll() is None and time.monotonic() < deadline:
        found = live_session(run_dir)
        if found is not None and has_tool_result(found[1]):
            break
        time.sleep(0.02)
    orchestrator_alive = proc.poll() is None
    record = found[0] if found else None
    pid = int(record["pid"]) if record else None
    recorded_start = record.get("started") if record else None

    def alive() -> bool:
        return pid is not None and recorded_start is not None and started_at(pid) == recorded_start

    reached = found is not None and has_tool_result(found[1])
    alive_before = alive()
    tree_at_kill = len(tree(pid)) if pid is not None and alive_before else 0
    kill_utc = utc_ms()
    if orchestrator_alive:
        proc.send_signal(signal.SIGKILL)
    proc.wait()
    alive_after = alive()
    killed_at = (run_dir / "events.jsonl").read_bytes().count(b"\n")
    mid_task = reached and orchestrator_alive and alive_before and alive_after

    resume = spawn(root, "resume", env, install)
    try:
        code_resume: int | None = resume.wait(timeout=RESUME_S)
    except subprocess.TimeoutExpired:
        resume.kill()
        code_resume = None
    events = read_events(run_dir / "events.jsonl")
    after = events[killed_at:]
    killed_id = str(record["session_id"]) if record else None
    sessions = {
        p.parent.name: {
            **stream_stats(p.parent / "stdout.jsonl"),
            "managed_cache": managed_cache(p.parent / "config"),
        }
        for p in sorted((run_dir / "sessions").glob("*/process.json"))
    }
    ended = [e for e in events if e.kind == "session_ended"]
    stopped = [e for e in after if e.kind == "leftover_stopped" and e.session_id == killed_id]
    fresh = [
        e
        for e in after
        if e.kind == "session_ended"
        and e.session_id != killed_id
        and e.attempt == 1
        and e.outcome == "completed"
    ]
    writes: dict[str, int] = {}
    for line in journal_records_after(run_dir / "store", 0):
        writes[line.node_id] = writes.get(line.node_id, 0) + 1
    merges = sh(root / "target", "log", "--merges", "--format=%H", "physgate/run-1/run").split()
    account = TokenAccount.from_events(events)
    models = [m for s in sessions.values() for m in s["models"]]
    if decomposition is not None:
        models += decomposition["models"]
    refused = [e.cause for e in ended if e.cause == "credential_refused"]
    checks = {
        C1: not refused
        and not any(e.kind == "halted" and e.reason == "credential_refused" for e in events),
        C2: mid_task,
        C3: code_resume == 0 and printed_step(root / "resume.out") == "done",
        C4: len(stopped) == 1 and not left_running(run_dir),
        C5: len(fresh) >= 1,
        C6: bool(models) and all(m == MODEL for m in models),
        C7: account.by_kind().get("routing") is None or account.by_kind()["routing"].total() == 0,
        C9: all(n == 1 for n in writes.values()) and PROPOSAL in writes and len(merges) == 1,
        C11: not any(e.kind == "incident" and e.cause == "managed_settings_changed" for e in events)
        and (decomposition is None or decomposition.get("cause") != "managed_settings_changed"),
    }
    if decomposition is not None:
        planned = decomposition["planned"]
        checks[C10] = (
            decomposition["exit"] == 0
            and decomposition["requests"] == 1
            and decomposition["models"] == [MODEL]
            and len(planned) == 1
        )
    return {
        "decomposition": decomposition,
        "kill": {
            "reached_first_tool_result": reached,
            "orchestrator_alive_at_kill": orchestrator_alive,
            "kill_utc": kill_utc,
            "session_id": killed_id,
            "pid": pid,
            "recorded_start": recorded_start,
            "alive_just_before_kill": alive_before,
            "alive_just_after_kill": alive_after,
            "processes_in_tree_at_kill": tree_at_kill,
            "harness_miss": not mid_task,
        },
        "sessions": sessions,
        "session_ends": [
            {
                "session_id": e.session_id,
                "attempt": e.attempt,
                "outcome": e.outcome,
                "cause": e.cause,
            }
            for e in ended
        ],
        "resume_events": [
            e.kind + (f"({e.point})" if e.kind == "resumed" else "")
            for e in after
            if e.kind in ("leftover_stopped", "resumed", "halted", "incident", "session_ended")
        ],
        "resume_exit": code_resume,
        "journal_writes": writes,
        "merges": len(merges),
        "tokens_by_kind": {k: v.total() for k, v in account.by_kind().items()},
        "checks": checks,
    }


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def main() -> None:
    if sys.argv[1:2] == ["child"]:
        root, mode, install = sys.argv[2:5]
        sys.exit(child(Path(root), mode, install))
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", choices=["a", "b"], required=True)
    kind = parser.add_mutually_exclusive_group(required=True)
    kind.add_argument("--dry-run", action="store_true", help="scripted endpoint, dummy token")
    kind.add_argument("--real", action="store_true", help="the real API, on the subscription")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--env-file", type=Path, default=Path.home() / "dev" / "physgate" / ".env")
    args = parser.parse_args()
    root = args.out.resolve()
    root.mkdir(parents=True)
    version = binary_version()  # refused unless it is the pinned one
    token = DUMMY_OAUTH_TOKEN if args.dry_run else load_token(args.env_file)
    stamp = {
        "variant": args.variant,
        "kind": "dry-run" if args.dry_run else "real",
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "binary_version": version,
        "started_utc": utc_ms(),
    }
    print(json.dumps(stamp), flush=True)
    install = root / "install"
    prepare_install(install, REPO_ROOT)
    run_root = root / "cycle"
    run_root.mkdir()
    base = {
        k: v
        for k, v in os.environ.items()
        if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", VARIABLE)
    }
    env = {**base, VARIABLE: token, "DISABLE_AUTOUPDATER": "1"}
    if args.dry_run:
        first = (
            Script(
                main=[
                    tool(
                        "StructuredOutput",
                        modules=[
                            {
                                "name": "driver",
                                "role": "electrical",
                                "module_dir": MODULE_DIR,
                                "spec": SPEC,
                            }
                        ],
                        interface_nodes=[INTERFACE],
                    )
                ]
            )
            if args.variant == "b"
            else session_script()
        )
        with serving(first) as (api, url):
            env["ANTHROPIC_BASE_URL"] = url
            result = run_cycle(run_root, args.variant, env, str(install), version, api)
            result["endpoint_failures"] = list(api.failures)
    else:
        result = run_cycle(run_root, args.variant, env, str(install), version, None)
    result["files_holding_the_token"] = files_holding(root, token)
    checks = result.setdefault("checks", {})
    checks[C8] = result["files_holding_the_token"] == 0
    result["passed"], result["not_reached"] = verdict(checks, args.variant)
    result["finished_utc"] = utc_ms()
    out = {**stamp, **result}
    (root / "result.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1), flush=True)


if __name__ == "__main__":
    main()
