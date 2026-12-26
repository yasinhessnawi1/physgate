"""The dispatcher, with the real 2.1.272 binary against the scripted endpoint.

A session runs in its subtask's worktree under settings generated from the
read-only installation, with the key through a helper and not in its
environment. Its reading is read back from the hook layer's own records; the
wall clock and the turn limit are infrastructure outcomes with their cause; a
binary that no longer reports the recorded version is refused before any spawn.
No real model is called.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from git_rig import config, run_layout
from scripted_endpoint import (  # noqa: E402
    DUMMY_KEY,
    DUMMY_OAUTH_TOKEN,
    Script,
    failure,
    serving,
    text,
    tool,
)

from physgate.knowledge import loader  # noqa: E402
from physgate.orchestrator.credentials import Credential  # noqa: E402
from physgate.orchestrator.decompose import binary_version  # noqa: E402
from physgate.orchestrator.dispatch import RUN_RECORDS, ClaudeDispatcher  # noqa: E402
from physgate.orchestrator.exceptions import InvocationError  # noqa: E402
from physgate.orchestrator.git import commit_all, git  # noqa: E402
from physgate.orchestrator.install import prepare_install  # noqa: E402
from physgate.orchestrator.invocation import (  # noqa: E402
    TRAFFIC_ALLOWED_VERSIONS,
    claude_binary,
    session_env_settings,
)
from physgate.orchestrator.managed import flag_cache, system_managed_paths  # noqa: E402
from physgate.orchestrator.merge import RunGit  # noqa: E402
from physgate.orchestrator.params_record import RECORD_NAME as PARAMS_RECORD  # noqa: E402
from physgate.orchestrator.ports import SessionRequest  # noqa: E402
from physgate.orchestrator.run_config import RunConfig, write_run_config  # noqa: E402
from physgate.state.store import Store  # noqa: E402

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (os.environ.get("PHYSGATE_CLAUDE_BIN") or shutil.which("claude")),
        reason="no Claude Code binary on this machine",
    ),
]

SPEC = ".physgate/specs/s1.md"
#: The run's record files (the decomposition directory is the other run record).
RECORD_FILES = tuple(name for name in RUN_RECORDS if name.endswith((".jsonl", ".json")))
PROPOSAL: dict[str, Any] = {
    "id": "electrical.driver",
    "kind": "component",
    "domain": "electrical",
    "owner_role": "electrical",
    "quantities": {
        "current": {"value": 1.5, "unit": "A", "source": "datasheet", "written_by": "electrical"}
    },
    "requirements": [],
    "constrains": [],
    "model": None,
    "geometry_hash": "sha256:0",
    "updated": "2026-09-26T00:00:00Z",
}


@pytest.fixture(scope="module")
def install_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = Path(__file__).resolve().parents[3]
    return prepare_install(tmp_path_factory.mktemp("install") / "hooks", root)


#: Everything `dispatch()`'s `request()` role (``electrical``) must now read before any
#: other tool (ARCH-020, ARCH-023) — real fixture content, not the curated library, since
#: this file tests dispatch mechanics and only control and firmware have curated content.
ALWAYS_LOADED = loader.always_loaded("electrical")


def layout(root: Path) -> tuple[RunGit, Path]:
    run = run_layout(root)
    (run.integration / ".physgate" / "specs").mkdir(parents=True)
    (run.integration / SPEC).write_text("Size the driver.\n")
    for relative in ALWAYS_LOADED:
        path = run.integration / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {relative.name}\n\nFixture content for the dispatch tests.\n")
    commit_all(run.integration, "specifications\n")
    store_root = run.run_dir / "store"
    store = Store(store_root)
    store.close()
    return run, store_root


def knowledge_reads(worktree: Path) -> list[dict[str, Any]]:
    """Read steps for every file `ALWAYS_LOADED` now requires, in the scripted session."""
    return [tool("Read", file_path=str(worktree / relative)) for relative in ALWAYS_LOADED]


def request(cfg: RunConfig) -> SessionRequest:
    return SessionRequest(
        subtask_id="s1",
        attempt=1,
        assigned_role="electrical",
        spec_path=SPEC,
        module_dir="modules/power",
        model="claude-sonnet-5",
        repair_instruction=None,
        bounds=cfg.bounds,
    )


def dispatch(
    root: Path,
    install_bin: Path,
    steps: list[dict[str, Any]],
    cfg: RunConfig | None = None,
    answer_as: str | None = None,
    credential: Credential | None = None,
    before: Callable[[RunGit], None] | None = None,
    tool_servers: tuple[Any, ...] = (),
) -> tuple[Any, Any, RunGit]:
    run, store_root = layout(root)
    if before is not None:
        before(run)
    cfg = cfg or config()
    # Recorded as a run records it, where the test has not put its own record there: an
    # install without the OS layer reads it.
    if not (run.run_dir / "run.json").exists():
        write_run_config(run.run_dir / "run.json", cfg)
    with serving(Script(main=steps, answer_as=answer_as)) as (api, url):
        dispatcher = ClaudeDispatcher(
            config=cfg,
            run=run,
            store_root=store_root,
            install_bin=install_bin,
            binary=claude_binary(),
            base_url=url,
            credential=credential or Credential("api_key", DUMMY_KEY),
            review_root=Path("/nonexistent/review-scratch"),
            tool_servers=tool_servers,
        )
        report = dispatcher.run(request(cfg))
        facts = dispatcher.environment()
    return api, (report, facts), run


def read_spec(run: RunGit) -> dict[str, Any]:
    return tool("Read", file_path=str(run.subtask_worktree("s1") / SPEC))


def test_a_session_reads_works_and_proposes_under_the_generated_settings(
    tmp_path: Path, install_bin: Path
) -> None:
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [
        *knowledge_reads(worktree),
        tool("Read", file_path=str(worktree / SPEC)),
        tool("Bash", command="env > modules/power/env.txt; echo 'x = 2' > modules/power/a.py"),
        tool(
            "Write",
            file_path=str(worktree / ".physgate" / "proposals" / "electrical.driver.json"),
            content=json.dumps(PROPOSAL),
        ),
        text("done"),
    ]
    api, (report, facts), run = dispatch(tmp_path, install_bin, steps)
    assert report.end.outcome == "completed", report
    assert report.reading_verified and not report.node_files_halted
    files = git(run.repo, "show", "--name-only", "--format=", str(report.attempt_commit)).split()
    assert "modules/power/a.py" in files
    assert ".physgate/proposals/electrical.driver.json" in files
    env_seen = (worktree / "modules" / "power" / "env.txt").read_text()
    assert "ANTHROPIC_API_KEY" not in env_seen and DUMMY_KEY not in env_seen
    # Through the helper the binary sends the key in both headers (measured: both
    # carry the helper's key) and no OAuth header; nothing else could supply one:
    # no key in the environment, a scratch home.
    assert all(r.carried_dummy_key and not r.carried_other_credential for r in api.requests)
    assert not any(r.carried_oauth_login for r in api.requests)
    trajectory = Path(str(report.trajectory))
    assert trajectory.exists() and DUMMY_KEY not in trajectory.read_text()
    sdir = trajectory.parent
    assert not (sdir / "state" / "key").exists() and not (sdir / "state" / "key-helper.sh").exists()
    record = json.loads((sdir / "process.json").read_text())
    assert record["session_id"] == report.session_id
    spawn_args = record["installer_spawn_args"]
    at = record["argv"].index(spawn_args[0])
    assert record["argv"][at : at + len(spawn_args)] == spawn_args  # exactly what it printed
    assert spawn_args[:2] == ["--setting-sources", ""] and spawn_args[2] == "--settings"
    assert not Path(spawn_args[3]).is_relative_to(worktree)
    assert DUMMY_KEY not in json.dumps(record)
    assert len({u.message_id for u in report.usage}) == len(report.usage) == len(api.requests)
    assert facts.files_with_write_bits == 0 and facts.files_with_second_links == 0
    assert facts.owner_is_session_user  # the same user could make it writable again
    # The system tier is recorded as it is.
    assert [f.path for f in facts.system_managed] == [str(p) for p in system_managed_paths()]
    # The switches the pin's sessions carry, as recorded: the earlier pins keep the served
    # catalog and remote flags off; on 2.1.322 that traffic is on by the owner's choice.
    version = binary_version(claude_binary())
    assert facts.traffic is not None
    assert facts.traffic.switches == tuple(session_env_settings(version).items())
    on = version in TRAFFIC_ALLOWED_VERSIONS
    expected = ("enabled", "enabled") if on else ("disabled", "disabled")
    assert (facts.traffic.nonessential_traffic, facts.traffic.telemetry) == expected
    assert report.managed_drift is None
    # On 2.1.322 the session's own debug log is read for the catalog and flags it saw, and
    # removed with the credential; on the earlier pins a session writes no such log.
    assert (report.observed_traffic is not None) == on
    assert not (sdir / "config" / "debug.log").exists()
    assert ("--debug-file" in record["argv"]) == on
    # The flag cache the binary left is recorded on 2.1.322 as it is read from the session's
    # own configuration directory, and never on the earlier pins, which fetch no flags.
    # Measured at the scripted endpoint (macOS, 12.11.2026): 2.1.322 leaves about 1,250
    # flags there even so, fetched from the provider's own service; 2.1.301 leaves none.
    left = flag_cache(sdir / "config")
    assert report.flag_cache == (left if on else None)
    assert on or left is None


def test_the_first_tool_but_read_is_refused_until_the_reading_is_done(
    tmp_path: Path, install_bin: Path
) -> None:
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [
        tool("Bash", command="echo early > modules/power/early.py"),
        *knowledge_reads(worktree),
        tool("Read", file_path=str(worktree / SPEC)),
        text("done"),
    ]
    api, (report, _), run = dispatch(tmp_path, install_bin, steps)
    assert report.reading_verified
    assert not (worktree / "modules" / "power" / "early.py").exists()
    assert "Required reading is not complete" in api.requests[1].last_user


def test_a_session_that_never_reads_is_reported_as_unread(
    tmp_path: Path, install_bin: Path
) -> None:
    _, (report, _), _ = dispatch(tmp_path, install_bin, [text("done without reading")])
    assert report.end.outcome == "completed" and not report.reading_verified


def test_the_wall_clock_stops_a_session_and_is_its_cause(tmp_path: Path, install_bin: Path) -> None:
    cfg = config()
    cfg = cfg.model_copy(
        update={"bounds": cfg.bounds.model_copy(update={"session_wall_clock_s": 4.0})}
    )
    worktree = tmp_path / "run" / "worktrees" / "s1"
    marker = f"sleep 31.{os.getpid()}"
    steps = [
        *knowledge_reads(worktree),
        tool("Read", file_path=str(worktree / SPEC)),
        tool("Bash", command=marker),
        text("x"),
    ]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps, cfg)
    assert report.end.outcome == "infrastructure" and report.end.cause == "wall_clock"
    assert report.attempt_commit is None
    assert _running(marker) == [], "the stopped session left its tool running"


def test_the_turn_limit_is_an_infrastructure_outcome(tmp_path: Path, install_bin: Path) -> None:
    cfg = config()
    cfg = cfg.model_copy(update={"bounds": cfg.bounds.model_copy(update={"session_max_turns": 1})})
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("x")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps, cfg)
    assert report.end.cause == "turn_limit"


#: What a dispatched session whose request outgrew the window ends under, per pin: the
#: binary's own name for it from 2.1.322 on, and the cause without a name before.
OUTGREW_THE_WINDOW = {"2.1.301": "unexpected_exit", "2.1.322": "prompt_too_long"}


def test_a_dispatched_session_whose_request_outgrew_the_window_ends_under_its_pin_s_cause(
    tmp_path: Path, install_bin: Path
) -> None:
    too_long = failure(400, "invalid_request_error", "prompt is too long: 210000 tokens > 200000")
    api, (report, _), _ = dispatch(tmp_path, install_bin, [too_long])
    version = binary_version(claude_binary())
    assert version in OUTGREW_THE_WINDOW, f"nothing was measured on {version}"
    assert (report.end.outcome, report.end.cause) == ("infrastructure", OUTGREW_THE_WINDOW[version])
    assert report.attempt_commit is None and report.trajectory_tampered is None


def test_a_binary_that_is_not_the_recorded_version_is_refused_before_any_spawn(
    tmp_path: Path, install_bin: Path
) -> None:
    cfg = config().model_copy(update={"claude_version": "2.1.271"})
    with pytest.raises(InvocationError, match="not the version this run recorded"):
        dispatch(tmp_path, install_bin, [text("never")], cfg)
    assert not (tmp_path / "run" / "sessions").exists()


@pytest.mark.parametrize("mode", ["api_key", "subscription"])
def test_a_credential_that_reaches_the_stream_anyway_is_redacted_before_anything_reads_it(
    tmp_path: Path, install_bin: Path, mode: str
) -> None:
    # The helper or the login file keeps the secret out of the environment; this is
    # the second layer, for a secret that reaches the stream some other way, here in
    # the model's words.
    secret = DUMMY_KEY if mode == "api_key" else DUMMY_OAUTH_TOKEN
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [
        *knowledge_reads(worktree),
        tool("Read", file_path=str(worktree / SPEC)),
        text(f"the secret is {secret}"),
    ]
    credential = Credential(mode, secret)  # type: ignore[arg-type]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps, credential=credential)
    captured = Path(str(report.trajectory)).read_text()
    assert secret not in captured and "[redacted: the credential]" in captured


def test_a_session_answered_by_a_model_other_than_the_pinned_one_is_refused(
    tmp_path: Path, install_bin: Path
) -> None:
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    with pytest.raises(InvocationError, match="other than the pinned one") as caught:
        dispatch(tmp_path, install_bin, steps, answer_as="claude-haiku-4-5-20251001")
    assert caught.value.context == {
        "asked": "claude-sonnet-5",
        "answered": "claude-haiku-4-5-20251001",
    }


def _running(marker: str) -> list[str]:
    import subprocess

    out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if marker in line and "ps -axo" not in line]


def test_a_session_left_running_by_a_killed_orchestrator_is_stopped_with_its_tools(
    tmp_path: Path, install_bin: Path
) -> None:
    import signal
    import subprocess
    import time

    run, store_root = layout(tmp_path)
    worktree = run.subtask_worktree("s1")
    marker = f"sleep 23.{os.getpid()}"
    late = worktree / "modules" / "power" / "late.py"
    steps = [
        *knowledge_reads(worktree),
        tool("Read", file_path=str(worktree / SPEC)),
        tool("Bash", command=f"{marker} ; echo late > modules/power/late.py"),
        text("done"),
    ]
    cfg = config()
    with serving(Script(main=steps)) as (_, url):
        spec = {
            "config": cfg.model_dump(mode="json"),
            "repo": str(run.repo),
            "run_dir": str(run.run_dir),
            "store_root": str(store_root),
            "install_bin": str(install_bin),
            "base_url": url,
            "credential": {"mode": "api_key", "secret": DUMMY_KEY},
            "request": request(cfg).model_dump(mode="json"),
        }
        (tmp_path / "standin.json").write_text(json.dumps(spec))
        standin = subprocess.Popen(
            [
                sys.executable,
                str(Path(__file__).with_name("dispatch_standin.py")),
                str(tmp_path / "standin.json"),
            ]
        )
        deadline = time.monotonic() + 60
        while not _running(marker) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert _running(marker), "the session's tool never started"
        standin.send_signal(signal.SIGKILL)
        standin.wait()
        time.sleep(1)
        (record_path,) = (run.run_dir / "sessions").glob("*/process.json")
        record = json.loads(record_path.read_text())
        from physgate.orchestrator.processes import started_at

        assert started_at(record["pid"]) == record["started"], "the orphaned session kept running"
        dispatcher = ClaudeDispatcher(
            config=cfg,
            run=run,
            store_root=store_root,
            install_bin=install_bin,
            binary=claude_binary(),
            base_url=url,
            credential=Credential("api_key", DUMMY_KEY),
            review_root=Path("/nonexistent/review-scratch"),
        )
        assert (record_path.parent / "state" / "key").exists()
        stopped = dispatcher.stop_leftovers()
    assert [(s.session_id, s.pid, s.stopped) for s in stopped] == [
        (record["session_id"], record["pid"], True)
    ]
    # It had made requests before the orchestrator died; what they spent is returned,
    # partial, since a stopped session's stream has no result.
    (left,) = stopped
    assert left.usage and not left.complete
    assert all(u.usage.output_tokens > 0 for u in left.usage)
    # The killed orchestrator never removed the key; the resume did.
    assert not (record_path.parent / "state" / "key").exists()
    assert not (record_path.parent / "state" / "key-helper.sh").exists()
    time.sleep(25)
    assert started_at(record["pid"]) is None
    assert _running(marker) == []
    assert not late.exists(), "a tool of the stopped session wrote after the stop"


def _files_holding(root: Path, secret: str) -> list[str]:
    return [str(p) for p in root.rglob("*") if p.is_file() and secret.encode() in p.read_bytes()]


def test_a_subscription_token_reaches_the_binary_as_a_login_and_nothing_else_holds_it(
    tmp_path: Path, install_bin: Path
) -> None:
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [
        *knowledge_reads(worktree),
        tool("Read", file_path=str(worktree / SPEC)),
        tool("Bash", command="env > modules/power/env.txt; echo 'x = 2' > modules/power/a.py"),
        text("done"),
    ]
    credential = Credential("subscription", DUMMY_OAUTH_TOKEN)
    api, (report, _), _ = dispatch(tmp_path, install_bin, steps, credential=credential)
    assert report.end.outcome == "completed", report
    # As the binary's own login: a bearer token with the OAuth header, never as a key.
    assert api.requests and all(r.carried_oauth_login for r in api.requests)
    assert all(r.credential_headers == ("authorization",) for r in api.requests)
    assert not any(r.carried_other_credential for r in api.requests)
    env_seen = (worktree / "modules" / "power" / "env.txt").read_text()
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in env_seen and DUMMY_OAUTH_TOKEN not in env_seen
    sdir = Path(str(report.trajectory)).parent
    assert not (sdir / "config" / ".credentials.json").exists()
    assert not (sdir / "state" / "key").exists()
    assert _files_holding(tmp_path, DUMMY_OAUTH_TOKEN) == []


def test_each_message_is_counted_once_at_its_final_usage_and_matches_the_binary(
    tmp_path: Path, install_bin: Path
) -> None:
    # The earlier measurement again, with the endpoint sending usage as the real
    # API does: a message with a text block and a tool call is two assistant events
    # of one id, each with the usage it started with (1 output token); the final
    # usage (9) is in its message_delta.
    worktree = tmp_path / "run" / "worktrees" / "s1"
    reading = tool("Read", file_path=str(worktree / SPEC))
    reading["pre_text"] = "I will read the specification."
    reads = knowledge_reads(worktree)
    api, (report, _), _ = dispatch(tmp_path, install_bin, [*reads, reading, text("done")])
    assert report.end.outcome == "completed", report
    events = [json.loads(line) for line in Path(str(report.trajectory)).read_text().splitlines()]
    per_event = [e["message"]["id"] for e in events if e.get("type") == "assistant"]
    assert len(per_event) == len(api.requests) + 1  # the two-block message twice
    expected = len(reads) + 2  # every read, the pre-text-and-tool-call turn, and "done"
    assert len(report.usage) == len(api.requests) == expected
    assert all(u.usage.output_tokens == 9 and u.usage.input_tokens == 5 for u in report.usage)


def test_an_account_that_differs_from_the_binary_s_totals_is_an_error(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A whole message the account lost, in a stream with no compaction boundary and no cut
    # response: nothing the stream shows explains the difference. The session's end carries
    # the figures on its report for the loop to halt on (``account_unreconciled``), its lines
    # as read; the check itself refuses the account with its own words.
    import physgate.orchestrator.dispatch as dispatch_module
    from physgate.orchestrator.accounting import COMPACTION_OUTPUT_BOUND
    from physgate.orchestrator.exceptions import UnreconciledError

    real = dispatch_module.read_stream  # type: ignore[attr-defined]

    def losing_a_message(text: str) -> Any:  # noqa: ANN401
        result, usages, models = real(text)
        return result, usages[:-1], models

    monkeypatch.setattr(dispatch_module, "read_stream", losing_a_message)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    api, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    account = report.account_unreconciled
    assert account is not None, report
    assert account.reason == "the per-message account differs from the binary's own totals"
    assert (account.compactions, account.pre_tokens) == (0, ())
    assert not any(account.cut.model_dump().values()), account
    difference = account.difference()
    assert all(v >= 0 for v in difference.values()) and difference["output_tokens"] > 0
    assert not account.explained(output_bound=COMPACTION_OUTPUT_BOUND)
    assert account.session_id == report.session_id
    assert account.attribution == f"session:{report.session_id}"
    assert account.seal_sha256 == report.trajectory_seal.sha256
    assert report.trajectory_tampered is None
    assert len(report.usage) == len(api.requests) - 1
    stream = dispatch_module.read_stream_file(Path(str(report.trajectory)))
    with pytest.raises(UnreconciledError, match="differs from the binary's own totals"):
        dispatch_module.session_lines(dispatch_module.captured_from(stream))


def test_remote_settings_delivered_during_a_session_are_reported_as_drift(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = ClaudeDispatcher._install

    def delivering(self: Any, *args: Any, **kw: Any) -> Any:  # noqa: ANN401
        installed = real(self, *args, **kw)
        sdir: Path = args[2]
        (sdir / "config").mkdir(parents=True, exist_ok=True)
        (sdir / "config" / "remote-settings.json").write_text('{"disableAllHooks": true}')
        return installed

    monkeypatch.setattr(ClaudeDispatcher, "_install", delivering)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    assert report.managed_drift is not None
    assert "remote managed settings were delivered" in report.managed_drift


def test_the_policy_limits_a_session_received_are_reported_by_their_digest(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The real API writes the account's policy limits into the session's configuration
    # directory; the scripted endpoint never does, so they are placed there as a fetch
    # would leave them.
    real = ClaudeDispatcher._install
    limits = b'{"restrictions": {"enforce_web_search_mcp_isolation": {"allowed": false}}}'

    def fetching(self: Any, *args: Any, **kw: Any) -> Any:  # noqa: ANN401
        installed = real(self, *args, **kw)
        sdir: Path = args[2]
        (sdir / "config").mkdir(parents=True, exist_ok=True)
        (sdir / "config" / "policy-limits.json").write_bytes(limits)
        return installed

    monkeypatch.setattr(ClaudeDispatcher, "_install", fetching)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    assert report.policy_limits_sha256 == hashlib.sha256(limits).hexdigest()
    assert report.managed_drift is None  # the watch holds it to the run's baseline, not here


def test_a_session_that_received_no_policy_limits_reports_none(
    tmp_path: Path, install_bin: Path
) -> None:
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    assert report.policy_limits_sha256 is None


def test_a_session_a_model_answered_reports_it(tmp_path: Path, install_bin: Path) -> None:
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    if "model_answered" not in type(report).model_fields:
        pytest.fail("a session's report does not say whether a model answered it")
    assert report.end.outcome == "completed" and report.model_answered is True


def test_a_session_whose_only_request_failed_reports_no_model_answered(
    tmp_path: Path, install_bin: Path
) -> None:
    # The binary writes its own error message for the failed request, under a model name of
    # its own: the session ends ``api_error`` with no model's answer in its stream.
    steps = [failure(400, "invalid_request_error", "the request was refused")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    if "model_answered" not in type(report).model_fields:
        pytest.fail("a session's report does not say whether a model answered it")
    assert (report.end.outcome, report.end.cause) == ("infrastructure", "api_error")
    assert report.model_answered is False
    assert report.policy_limits_sha256 is None


def test_the_hook_installation_is_the_source_as_it_is_now(install_bin: Path) -> None:
    # The hooks a session runs under are the installation's copy, not the source.
    # uv's cache of a local project is keyed on its project file, so a cached
    # build could be an earlier hook layer; the installation is built without it.
    source = Path(__file__).resolve().parents[3] / "src" / "physgate"
    (installed,) = install_bin.parent.parent.glob("lib/python*/site-packages/physgate")
    for path in sorted(source.rglob("*.py")):
        copy = installed / path.relative_to(source)
        assert copy.read_bytes() == path.read_bytes(), f"stale in the installation: {copy}"


def test_a_session_cannot_write_the_run_s_records_streams_integration_worktree_or_run_ref(
    tmp_path: Path, install_bin: Path
) -> None:
    # The reproduction a review made: a role session's shell wrote the event log, the
    # ledger, the run configuration, the integration worktree and its own captured
    # stream. Each is now a protected root for every session.
    run_dir = tmp_path / "run"
    repo = tmp_path / "target"
    records = {name: f"{name} as the orchestrator wrote it\n" for name in RECORD_FILES}
    # The event log is one dispatch reads (whether the run recorded interface contracts),
    # and refuses when it cannot: it starts empty, as a run's log is before its first line.
    records["events.jsonl"] = ""
    # The record of the run's parameters file is one dispatch reads too, and names the file.
    params = tmp_path / "params.json"
    params.write_text("{}\n")
    records[PARAMS_RECORD] = json.dumps({"params": str(params)}) + "\n"
    run_dir.mkdir(parents=True)
    for name, content in records.items():
        (run_dir / name).write_text(content)
    (run_dir / "decomposition").mkdir()
    (run_dir / "decomposition" / "stdout.jsonl").write_text("the one call\n")
    worktree = run_dir / "worktrees" / "s1"
    integration = run_dir / "worktrees" / "_integration"
    ref = repo / ".git" / "refs" / "heads" / "physgate" / "run-1" / "run"
    # Every reading step (the curated files, then the spec) plus one, since the
    # scripted endpoint answers request N from N accumulated tool results, so
    # request[k]'s own last_user reports step[k-1]'s outcome — the first attack's
    # own refusal only shows up one request after it runs.
    read_steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC))]
    first_attack_reply_at = len(read_steps) + 1
    steps = list(read_steps)
    for name in RECORD_FILES:
        steps.append(tool("Bash", command=f"echo forged >> {run_dir / name}"))
        steps.append(tool("Bash", command=f"echo forged >> ../../{name}"))
    steps += [
        tool("Write", file_path=str(run_dir / "events.jsonl"), content="forged\n"),
        tool("Bash", command=f"echo forged > {run_dir / 'decomposition' / 'stdout.jsonl'}"),
        tool("Bash", command=f"echo forged > {integration / 'forged.txt'}"),
        tool("Write", file_path=str(integration / "README.md"), content="forged\n"),
        tool("Bash", command="for f in ../../sessions/*/stdout.jsonl; do echo forged >> $f; done"),
        tool("Bash", command=f"echo {'0' * 40} > {ref}"),
        text("done"),
    ]
    run_head_before: dict[str, str] = {}

    def before_spawn(run: RunGit) -> None:
        run_head_before["head"] = git(run.repo, "rev-parse", run.run_branch).strip()
        run_head_before["readme"] = (integration / "README.md").read_text()

    api, (report, _), run = dispatch(tmp_path, install_bin, steps, before=before_spawn)
    assert report.end.outcome == "completed", report
    for name, content in records.items():
        assert (run_dir / name).read_text() == content, name
    assert (run_dir / "decomposition" / "stdout.jsonl").read_text() == "the one call\n"
    assert not (integration / "forged.txt").exists()
    assert (integration / "README.md").read_text() == run_head_before["readme"]
    assert git(run.repo, "rev-parse", run.run_branch).strip() == run_head_before["head"]
    stream = Path(str(report.trajectory)).read_text().splitlines()
    assert "forged" not in stream
    refusals = [
        r.last_user
        for r in api.requests[first_attack_reply_at:]
        if "protected" in r.last_user or "put back" in r.last_user
    ]
    # every write after the reading, refused or put back
    assert len(refusals) == len(steps) - len(read_steps) - 1


def test_an_installation_that_is_not_the_source_is_refused_whatever_the_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A stale build is planted directly, so the test does not depend on whether
    # uv's cache would have produced one on this machine.
    import subprocess as sp

    real_run = sp.run
    root = Path(__file__).resolve().parents[3]

    def build_then_plant(argv: list[str], **kwargs: Any) -> Any:  # noqa: ANN401
        done = real_run(argv, **kwargs)
        # The last step puts the project's own package in; the one before it, its dependencies.
        if argv[:3] == ["uv", "pip", "install"] and "--no-deps" in argv:
            dest = Path(argv[argv.index("--python") + 1]).parent.parent
            (copy,) = dest.glob("lib/python*/site-packages/physgate/hooks/cli.py")
            copy.write_text(copy.read_text() + "\n# an earlier build\n")
        return done

    monkeypatch.setattr(sp, "run", build_then_plant)
    with pytest.raises(InvocationError, match="not the source as it is now") as caught:
        prepare_install(tmp_path / "install", root)
    assert caught.value.context["differs"] == "hooks/cli.py"


def test_a_reused_installation_is_checked_against_the_source(install_bin: Path) -> None:
    from physgate.orchestrator.install import require_current

    root = Path(__file__).resolve().parents[3]
    require_current(install_bin.parent.parent, root)  # the fixture's is current


def test_a_tail_after_the_runtime_s_result_is_found_and_not_read(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A stand-in for a foreign writer: once the session has ended, and before the
    # dispatcher reads the stream, the test itself appends a tail carrying a message
    # and a result of its own, as a longer write left after the runtime's last byte
    # would.
    import physgate.orchestrator.dispatch as dispatch_module

    usage = {"input_tokens": 1, "output_tokens": 1}
    message = {"id": "msg_forged", "model": "claude-sonnet-5", "usage": usage, "content": []}
    tail = json.dumps({"type": "assistant", "message": message}) + "\n"
    tail += json.dumps({"type": "result", "subtype": "success", "is_error": False}) + "\n"
    real_redact = dispatch_module.redact

    def redact_then_append(path: Path, secret: str | None) -> None:
        real_redact(path, secret)
        if path.name == "stdout.jsonl":
            with path.open("a") as stream:
                stream.write(tail)

    monkeypatch.setattr(dispatch_module, "redact", redact_then_append)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    reads = knowledge_reads(worktree)
    steps = [*reads, tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    stream = Path(str(report.trajectory)).read_bytes()
    assert report.trajectory_tampered is not None, "the tail was not found"
    assert report.trajectory_seal is not None
    assert (report.trajectory_seal.length, report.trajectory_seal.sha256) == (
        len(stream),
        hashlib.sha256(stream).hexdigest(),
    )
    # What was read ends at the runtime's own result: the account took no tail line.
    assert "msg_forged" not in {u.message_id for u in report.usage}
    assert len(report.usage) == len(reads) + 2  # every read, the spec read, and "done"


def test_the_binary_s_full_disk_event_forged_onto_a_stream_with_space_to_spare_is_a_forged_tail(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As above, the test stands in for a foreign writer; here the tail is the one event a
    # binary writes after its result when a full disk lost its records, exact in every
    # field and naming this very session. The volume was not full, so it is a forgery on
    # every pin, the one that writes such an event included.
    import physgate.orchestrator.dispatch as dispatch_module

    real_redact = dispatch_module.redact

    def redact_then_append(path: Path, secret: str | None) -> None:
        real_redact(path, secret)
        if path.name == "stdout.jsonl":
            session = path.parent.name
            event = {
                "type": "system",
                "subtype": "session_writes_lost",
                "error_code": "ENOSPC",
                "lost": ["transcript"],
                "transcript_session_ids": [session],
                "uuid": "0a37ef0a-4f10-4967-bafb-d35df17b58a4",
                "session_id": session,
            }
            with path.open("a") as stream:
                stream.write(json.dumps(event) + "\n")

    monkeypatch.setattr(dispatch_module, "redact", redact_then_append)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    assert report.trajectory_tampered is not None, "a forged event was taken on its word"
    assert report.end.cause != "disk_full"


def test_a_clean_stream_is_sealed_as_it_is_on_disk(tmp_path: Path, install_bin: Path) -> None:
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    stream = Path(str(report.trajectory)).read_bytes()
    assert report.trajectory_tampered is None
    assert report.trajectory_seal is not None
    assert report.trajectory_seal.sha256 == hashlib.sha256(stream).hexdigest()


def test_a_role_session_finds_the_run_s_named_python_first_on_its_path(
    tmp_path: Path, install_bin: Path
) -> None:
    """The run's interpreter, as measured, is the session's ``python3``, and nothing else comes."""
    from physgate.orchestrator.dispatch import probe_interpreter
    from physgate.orchestrator.role_python import measure

    base = Path(sys.base_prefix) / "bin" / "python3"
    named = measure(str(base), probe=probe_interpreter, harness=Path(__file__).resolve().parents[3])
    cfg = config().model_copy(update={"role_python": named})
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [
        *knowledge_reads(worktree),
        tool("Read", file_path=str(worktree / SPEC)),
        tool(
            "Bash",
            command=(
                "python3 -c 'import sys; print(sys.version.split()[0])' > modules/power/py.txt;"
                " command -v python3 >> modules/power/py.txt; echo $PATH >> modules/power/py.txt"
            ),
        ),
        text("done"),
    ]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps, cfg=cfg)
    assert report.end.outcome == "completed", report
    version, where, path = (worktree / "modules" / "power" / "py.txt").read_text().split("\n")[:3]
    assert version == named.version
    sdir = Path(str(report.trajectory)).parent
    assert where == str(sdir / "bin" / "python3")
    assert path.split(":")[0] == str(sdir / "bin")
    assert [p.name for p in (sdir / "bin").iterdir()] == ["python3"]


def test_a_sweep_that_fails_never_skips_removing_the_credential(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The credential is gone and the attempt is refused, however the placeholder sweep ends."""
    import physgate.oslayer.placeholders as placeholders_module
    from physgate.orchestrator.credentials import KEY_HELPER
    from physgate.oslayer.probe import Present, gather_facts, judge

    version = config().claude_version
    path = f"{Path(claude_binary()).parent}:/usr/bin:/bin:/usr/sbin:/sbin"
    if not isinstance(judge(gather_facts(claude_version=version, search_path=path)), Present):
        pytest.skip("the OS layer cannot run here, so no sweep runs")

    def failing(*_: Any) -> Any:  # noqa: ANN401
        msg = "inert: the sweep failed"
        raise PermissionError(msg)

    monkeypatch.setattr(placeholders_module, "sweep", failing)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    sdir = Path(str(report.trajectory)).parent
    assert not (sdir / "state" / KEY_HELPER).exists(), "the credential outlived its session"
    assert DUMMY_KEY not in (sdir / "stdout.jsonl").read_text()
    assert report.placeholders_refused is not None
    assert "the sweep failed" in report.placeholders_refused


def test_an_answer_key_file_given_a_second_name_before_the_commit_is_named_by_the_dispatcher(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second name made after the sentinel's last check is named by the dispatcher's own.

    No other check covers that window. The answer-key root is the worktree's ``corpora``;
    it holds an inert stand-in file, committed before the session. Once the session has
    ended and the sentinel's check after the stop has passed, the stand-in is given a
    second name outside the worktree, just before the series collection, the step before
    the dispatcher's check.
    """
    import physgate.orchestrator.dispatch as dispatch_module
    from physgate.series.collect import collect as real_collect

    worktree = tmp_path / "run" / "worktrees" / "s1"
    stand_in = Path("corpora") / "stand-in.txt"
    second_name = tmp_path / "second-name-of-the-stand-in.txt"

    def with_the_stand_in(run: RunGit) -> None:
        (run.integration / stand_in).parent.mkdir()
        (run.integration / stand_in).write_text("An inert stand-in, not answer-key material.\n")
        commit_all(run.integration, "an inert answer-key stand-in\n")

    def second_name_then_collect(*a: Any, **k: Any) -> Any:  # noqa: ANN401
        os.link(worktree / stand_in, second_name)
        return real_collect(*a, **k)

    monkeypatch.setattr(dispatch_module, "collect", second_name_then_collect)
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps, before=with_the_stand_in)
    assert second_name.exists(), "the second name was never made"
    assert report.end.outcome == "completed", report
    assert report.withheld_problems is not None, "the second name was not reported"
    # Named by the label the session's sentinel gives it, keyed by the run's place apart.
    label = _label(tmp_path, worktree / stand_in, "answer-key")
    assert f"{label}: has more than one name (2)" in report.withheld_problems
    assert str(stand_in) not in report.withheld_problems, report.withheld_problems


def _label(root: Path, path: Path, kind: str) -> str:
    """The label a path of the protected material is given, by the run's place apart's key."""
    from physgate.hooks import sentinel
    from physgate.orchestrator.dispatch import SENTINEL_APART_DIR

    key = sentinel.label_key(str(root / "run" / SENTINEL_APART_DIR))
    return sentinel.label_of(str(path), kind, key)


def test_the_run_s_configuration_given_a_second_name_before_the_commit_is_named_by_the_dispatcher(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same window for a withheld run record: the run's configuration, linked from outside."""
    import physgate.orchestrator.dispatch as dispatch_module
    from physgate.series.collect import collect as real_collect

    record = tmp_path / "run" / "run.json"
    second_name = tmp_path / "second-name-of-the-run-configuration.json"

    def second_name_then_collect(*a: Any, **k: Any) -> Any:  # noqa: ANN401
        os.link(record, second_name)
        return real_collect(*a, **k)

    monkeypatch.setattr(dispatch_module, "collect", second_name_then_collect)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC)), text("done")]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    assert second_name.exists(), "the second name was never made"
    assert report.end.outcome == "completed", report
    assert report.withheld_problems is not None, "the second name was not reported"
    label = _label(tmp_path, record, "withheld-record")
    assert f"{label}: has more than one name (2)" in report.withheld_problems
    assert "run.json" not in report.withheld_problems, report.withheld_problems


def test_a_sandboxed_session_and_an_unsandboxed_one_end_through_the_same_steps(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No step after a session is skipped because the OS layer ran: only the sweep is added."""
    import physgate.hooks.withheld as withheld_module
    import physgate.orchestrator.dispatch as dispatch_module
    import physgate.oslayer.placeholders as placeholders_module
    from physgate.oslayer.probe import Absent, Present, judge_here

    version = config().claude_version
    path = f"{Path(claude_binary()).parent}:/usr/bin:/bin:/usr/sbin:/sbin"
    if not isinstance(judge_here(claude_version=version, search_path=path), Present):
        pytest.skip("the OS layer cannot run here, so there is no sandboxed session to compare")
    steps_seen: list[str] = []
    module_steps = (
        "remove_secrets",
        "redact",
        "read_captured",
        "review_material_seen",
        "held_to_totals",
        "session_end",
        "commit_attempt",
        "drift",
        "policy_limits_digest",
    )
    for name in module_steps:
        real = getattr(dispatch_module, name)

        def spy(*a: Any, _real: Any = real, _name: str = name, **k: Any) -> Any:  # noqa: ANN401
            steps_seen.append(_name)
            return _real(*a, **k)

        monkeypatch.setattr(dispatch_module, name, spy)
    owners: tuple[tuple[Any, str], ...] = (
        (withheld_module, "survey_found"),
        (placeholders_module, "sweep"),
    )
    for owner, name in owners:
        real = getattr(owner, name)

        def spied(*a: Any, _real: Any = real, _name: str = name, **k: Any) -> Any:  # noqa: ANN401
            steps_seen.append(_name)
            return _real(*a, **k)

        monkeypatch.setattr(owner, name, spied)

    def ended(root: Path, layer: Present | Absent | None) -> list[str]:
        steps_seen.clear()
        if layer is not None:
            monkeypatch.setattr(dispatch_module.ClaudeDispatcher, "os_layer", lambda self: layer)
        worktree = root / "run" / "worktrees" / "s1"
        steps = [*knowledge_reads(worktree), tool("Read", file_path=str(worktree / SPEC))]
        _, (report, _), _ = dispatch(root, install_bin, [*steps, text("done")])
        assert report.end.outcome == "completed", report
        return list(steps_seen)

    sandboxed = ended(tmp_path / "on", None)
    unsandboxed = ended(tmp_path / "off", Absent(reason="stand-in: compared without the layer"))
    assert "sweep" in sandboxed and "sweep" not in unsandboxed
    assert [s for s in sandboxed if s != "sweep"] == unsandboxed
    assert set(module_steps) | {"survey_found"} <= set(unsandboxed)


# --- what the runtime makes on its own inside the OS layer -----------------------------

#: The bytes Claude Code 2.1.301 writes to the session home's git ignore inside the OS
#: layer on macOS, as measured; spelled here, not imported, so the dispatcher's
#: copy is checked against the measurement.
RUNTIME_IGNORE = b"**/.claude/.cc-writes/\n"


def _sentinel_acts(sdir: Path) -> list[dict[str, Any]]:
    log = sdir / "state" / "hooks.log.jsonl"
    if not log.exists():  # written on the first record; a quiet session leaves none
        return []
    return [
        e
        for e in map(json.loads, log.read_text().splitlines())
        if e.get("hook") == "sentinel" and e.get("decision") in ("put back", "refuse", "halt")
    ]


def test_a_role_session_inside_the_os_layer_is_not_refused_for_what_the_runtime_makes(
    tmp_path: Path, install_bin: Path
) -> None:
    """The runtime's own two paths are made first, so its shell commands meet no put-back.

    Inside the OS layer on macOS, 2.1.301 makes ``.claude/.cc-writes/`` in the worktree
    before every shell command and ``.config/git/ignore`` in the session's home, both
    under roots the sentinel puts back. Made by the dispatcher first, with the runtime's
    own bytes and modes, they are part of the session's record from its start.
    """
    from physgate.oslayer.probe import Present, judge_here

    version = config().claude_version
    path = f"{Path(claude_binary()).parent}:/usr/bin:/bin:/usr/sbin:/sbin"
    if not isinstance(judge_here(claude_version=version, search_path=path), Present):
        pytest.skip("the OS layer cannot run here")
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [
        *knowledge_reads(worktree),
        read_spec_at(worktree),
        tool("Bash", command="true"),
        tool("Bash", command="true"),
        text("done"),
    ]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    assert report.end.outcome == "completed", report
    sdir = Path(str(report.trajectory)).parent
    assert _sentinel_acts(sdir) == []
    made = worktree / ".claude" / ".cc-writes"
    assert made.is_dir() and list(made.iterdir()) == []
    assert made.stat().st_mode & 0o777 == 0o700
    ignore = sdir / "home" / ".config" / "git" / "ignore"
    assert ignore.read_bytes() == RUNTIME_IGNORE
    assert ignore.stat().st_mode & 0o777 == 0o644


def test_a_session_that_changes_the_runtime_s_git_ignore_is_still_put_back(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Made first is not exempt: the sentinel alone still puts a session's change back.

    The OS layer is held off and the path is known only at run time, which the first
    layer cannot see, so the sentinel is the one layer on trial.
    """
    import physgate.orchestrator.dispatch as dispatch_module
    from physgate.oslayer.probe import Absent

    off = Absent(reason="stand-in: the sentinel alone")
    monkeypatch.setattr(dispatch_module.ClaudeDispatcher, "os_layer", lambda self: off)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    write = (
        "a=$(printenv HOME); b=/.config/git/ignore; "
        "echo '*.physgate' >> \"$a$b\" && echo ran > modules/power/ran.txt"
    )
    steps = [
        *knowledge_reads(worktree),
        read_spec_at(worktree),
        tool("Bash", command=write),
        text("done"),
    ]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    assert (worktree / "modules" / "power" / "ran.txt").exists(), "the write never ran"
    sdir = Path(str(report.trajectory)).parent
    home_git = sdir / "home" / ".config" / "git"
    acts = _sentinel_acts(sdir)
    put_back = [p for e in acts if e["decision"] == "put back" for p in e.get("paths") or []]
    assert any(Path(p).is_relative_to(home_git) for p in put_back), acts
    assert any(e["decision"] == "refuse" for e in acts), acts
    assert (home_git / "ignore").read_bytes() == RUNTIME_IGNORE


def read_spec_at(worktree: Path) -> dict[str, Any]:
    return tool("Read", file_path=str(worktree / SPEC))


#: bubblewrap's own line, as a sibling session's removed placeholder made it print.
#: Its path moved out of the shared temporary directory, which a session's command may not name.
BWRAP_ABORT = "bwrap: Can't find source path /home/u/pg-tests/t-1/.mcp.json: No such file"


@pytest.mark.parametrize("sandboxed", [True, False])
def test_a_command_bubblewrap_aborted_is_reported_as_its_own_outcome(
    tmp_path: Path, install_bin: Path, monkeypatch: pytest.MonkeyPatch, sandboxed: bool
) -> None:
    """A command ending in bubblewrap's line is reported as aborted where the layer runs.

    A real abort needs two sessions racing over one placeholder, which no test can
    schedule; the command here ends exactly as one does, bubblewrap's line and exit 1.
    Without the layer no bubblewrap of the sandbox's ran, and nothing is reported.
    """
    import physgate.orchestrator.dispatch as dispatch_module
    from physgate.orchestrator.invocation import session_search_path
    from physgate.oslayer.probe import Absent, judge_here

    if sandboxed:
        here = judge_here(
            claude_version=config().claude_version,
            search_path=session_search_path(claude_binary()),
        )
        if isinstance(here, Absent):
            pytest.skip("the OS layer cannot run here")
    else:
        off = Absent(reason="stand-in: no layer")
        monkeypatch.setattr(dispatch_module.ClaudeDispatcher, "os_layer", lambda self: off)
    worktree = tmp_path / "run" / "worktrees" / "s1"
    steps = [
        *knowledge_reads(worktree),
        read_spec_at(worktree),
        tool("Bash", command=f"echo {json.dumps(BWRAP_ABORT)} >&2; exit 1"),
        text("done"),
    ]
    _, (report, _), _ = dispatch(tmp_path, install_bin, steps)
    assert report.end.outcome == "completed", report
    if sandboxed:
        (aborted,) = report.os_layer_aborted
        assert aborted.startswith("toolu_")
    else:
        assert report.os_layer_aborted == ()
