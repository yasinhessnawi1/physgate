"""The ``physgate`` command: decompose refuses what it cannot record; the queue CLI."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from physgate.cli import main
from physgate.orchestrator.budget import BUDGET_BEFORE_RECORDED
from physgate.orchestrator.queue import ApprovalQueue, escalation_item
from physgate.orchestrator.repair import Finding
from physgate.oslayer.session_temp import session_temps_root

PARAMS = {
    "auth": "api_key",
    "account": "a-test-account",
    "gate_mode": "on",
    "models": {
        "decomposition": "claude-sonnet-5",
        "roles": {"electrical": "claude-sonnet-5"},
        "reviewers": {"electrical": "claude-opus-5-5"},
    },
    "bounds": {
        "binary_max_retries": 0,
        "session_wall_clock_s": 120.0,
        "session_max_turns": 20,
        "infra_retry_delays_s": [],
    },
    "token_ceiling": 100000,
    "reportable": False,
    "effort": "high",
    "max_output_tokens": 64000,
    "thinking_display": "summarized",
    "role_python": None,
    "tool_environment": None,
    "escalation_backend": "rules",
    "queue_decisions": "record",
    # The stand-in binary predates the OS layer's pin, so the layer is absent here.
    "os_layer_absent": "allow",
    "reviewers": "paired",
    "skills": "on",
    "hooks": "on",
    "ablation": False,
    "design_review": "off",
    "parts_on_hand": "off",
    "review_compaction": "off",
    "assumptions": "off",
    "held_out": [],
    "held_out_canaries": [],
    "held_out_sha256": [],
    "withheld_whole": [],
    "network": "open",
}


def fake_binary(tmp_path: Path, version: str) -> Path:
    """A stand-in binary that only answers ``--version``."""
    script = tmp_path / "bin" / "claude"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(f'#!/bin/sh\necho "{version} (Claude Code)"\n')
    script.chmod(0o755)
    return script


def test_a_binary_that_is_not_the_pinned_version_is_refused_before_anything_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(fake_binary(tmp_path, "2.1.273")))
    assert main(_decompose_args(tmp_path, PARAMS)) == 2
    assert "2.1.273" in capsys.readouterr().err
    assert not (tmp_path / "run").exists()


def _decompose_args(tmp_path: Path, params: dict[str, object]) -> list[str]:
    (tmp_path / "brief.md").write_text("Build a robot.\n")
    (tmp_path / "params.json").write_text(json.dumps(params))
    return [
        "decompose",
        str(tmp_path / "brief.md"),
        "--seed",
        "7",
        "--run-id",
        "run-1",
        "--params",
        str(tmp_path / "params.json"),
        "--target",
        str(Path(__file__).resolve().parents[3]),
        "--run-dir",
        str(tmp_path / "run"),
    ]


OTHER = {"api_key": "CLAUDE_CODE_OAUTH_TOKEN", "subscription": "ANTHROPIC_API_KEY"}
NEEDED = {"api_key": "ANTHROPIC_API_KEY", "subscription": "CLAUDE_CODE_OAUTH_TOKEN"}


@pytest.mark.parametrize("mode", ["api_key", "subscription"])
def test_decompose_refuses_to_start_without_the_secret_its_auth_mode_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], mode: str
) -> None:
    monkeypatch.delenv(NEEDED[mode], raising=False)
    monkeypatch.setenv(OTHER[mode], "the-other-mode-s-secret-is-not-a-substitute")
    monkeypatch.setenv("PATH", "/nonexistent")  # refused before the binary is even looked for
    monkeypatch.delenv("PHYSGATE_CLAUDE_BIN", raising=False)
    assert main(_decompose_args(tmp_path, {**PARAMS, "auth": mode})) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == f"{NEEDED[mode]} is not set; a run in auth mode {mode} needs it"
    assert (error["auth"], error["variable"]) == (mode, NEEDED[mode])
    assert not (tmp_path / "run").exists()


@pytest.mark.parametrize("missing", sorted(PARAMS))
def test_decompose_refuses_parameters_missing_any_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    missing: str,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(fake_binary(tmp_path, "2.1.272")))
    params = {k: v for k, v in PARAMS.items() if k != missing}
    assert main(_decompose_args(tmp_path, params)) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["reason"].startswith(missing)
    assert not (tmp_path / "run").exists()


def _queue(run_dir: Path) -> None:
    finding = Finding(source="gate", text="too hot")
    ApprovalQueue(run_dir / "queue.jsonl").add(
        escalation_item(
            item_id="q1",
            run_id="run-1",
            subtask_id="s1",
            findings=(finding, finding, finding),
            artefact_diff="",
            trajectories=("a", "b", "c"),
            ts="2026-09-26T12:00:00.000000Z",
            budget=BUDGET_BEFORE_RECORDED,
        )
    )


def test_the_queue_is_listed_and_a_decision_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _queue(tmp_path)
    assert main(["queue", "list", "--run-dir", str(tmp_path)]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [item["item_id"] for item in listed["open"]] == ["q1"]
    args = ["queue", "resolve", "q1", "--run-dir", str(tmp_path), "--decision", "split it"]
    assert main([*args, "--by", "yasin"]) == 0
    capsys.readouterr()
    assert main(["queue", "list", "--run-dir", str(tmp_path)]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["open"] == []
    # No run recorded here, so no session window: the decision is not flagged.
    assert [(d["item_id"], d["flag"]) for d in listed["decided"]] == [("q1", None)]
    assert main([*args, "--by", "yasin"]) == 2
    assert "not an open item" in capsys.readouterr().err


def test_the_hook_layer_is_still_reachable_through_the_one_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    worktree = tmp_path / "wt"
    worktree.mkdir()
    from orch_helpers import make_config  # noqa: PLC0415

    from physgate.orchestrator.run_config import write_run_config  # noqa: PLC0415

    # Without the OS layer, for a run that allows that.
    write_run_config(tmp_path / "run.json", make_config(os_layer_absent="allow"))
    code = main(
        [
            "hooks",
            "install",
            "--profile",
            "role",
            "--role",
            "electrical",
            "--worktree",
            str(worktree),
            "--state-dir",
            str(tmp_path / "state"),
            "--target",
            str(tmp_path / "session"),
            "--claude-config-dir",
            str(tmp_path / "cfg"),
            "--ceiling",
            "1000",
            "--run-config",
            str(tmp_path / "run.json"),
            "--sessions-root",
            str(tmp_path / "sessions"),
            "--user-home",
            str(tmp_path / "home"),
            "--temp",
            f"{session_temps_root()}/0123456789",
        ]
    )
    assert code == 0
    assert "--setting-sources" in json.loads(capsys.readouterr().out)["spawn_args"]


def _run_args(tmp_path: Path) -> list[str]:
    # A stand-in installation: the package as it is now, where the command checks it.
    (tmp_path / "install" / "bin").mkdir(parents=True, exist_ok=True)
    package = tmp_path / "install" / "lib" / "python3.12" / "site-packages" / "physgate"
    if not package.exists():
        from physgate.orchestrator.install import (
            MANIFEST_NAME,
            install_manifest,
            write_build_record,
        )

        source = Path(__file__).resolve().parents[3] / "src" / "physgate"
        shutil.copytree(source, package, ignore=shutil.ignore_patterns("__pycache__"))
        # What an installer states of the project and of one package.
        for name, version in (("physgate", "0.0.0"), ("Pint", "0.26.1")):
            stated = package.parent / f"{name.lower()}-{version}.dist-info"
            stated.mkdir()
            (stated / "METADATA").write_text(f"Name: {name}\nVersion: {version}\n")
        # The manifest the builder writes, of what this stand-in holds.
        manifest = install_manifest(tmp_path / "install")
        (tmp_path / "install" / MANIFEST_NAME).write_text(json.dumps(manifest))
        write_build_record(tmp_path / "install")
    return [
        "run",
        "--run-dir",
        str(tmp_path / "run"),
        "--target",
        str(tmp_path),
        "--install",
        str(tmp_path / "install"),
        "--review-root",
        str(tmp_path / "review-scratch"),
    ]


@pytest.mark.parametrize("command", ["run", "resume"])
@pytest.mark.parametrize("mode", ["api_key", "subscription"])
def test_a_run_is_refused_without_the_secret_its_recorded_mode_names(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    command: str,
) -> None:
    from loop_fakes import FakeGate, FakeReviewer
    from orch_helpers import make_config

    from physgate.orchestrator.cli import Registrations
    from physgate.orchestrator.record import RunRecord

    record = RunRecord(make_config(auth=mode), tmp_path / "run")
    record.start([])
    record.close()
    events = (tmp_path / "run" / "events.jsonl").read_bytes()
    monkeypatch.delenv(NEEDED[mode], raising=False)
    monkeypatch.setenv(OTHER[mode], "the-other-mode-s-secret-is-not-a-substitute")
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.delenv("PHYSGATE_CLAUDE_BIN", raising=False)
    registrations = Registrations(gate=FakeGate(), reviewers={"electrical": FakeReviewer()})
    assert main([command, *_run_args(tmp_path)[1:]], registrations) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["variable"] == NEEDED[mode]
    assert (tmp_path / "run" / "events.jsonl").read_bytes() == events
    assert not (tmp_path / "run" / "sessions").exists()


def test_both_example_parameters_files_are_complete_configurations() -> None:
    from physgate.orchestrator.cli import EXAMPLES
    from physgate.orchestrator.run_config import RunConfig

    found = {}
    for path in sorted(EXAMPLES.glob("params.*.json")):
        params = json.loads(path.read_text())
        # As the command reads them: JSON, validated as JSON.
        config = RunConfig.model_validate_json(
            json.dumps(
                {
                    **params,
                    "run_id": "r",
                    "seed": 1,
                    "brief_sha256": "a" * 64,
                    "claude_version": "2.1.272",
                    "target_head": "b" * 40,
                    "endpoint": "default",
                    "harness": {"commit": None, "clean": False, "uncommitted_sha256": None},
                    "git_binary": {"path": "/usr/local/bin/git", "version": "2.54.0"},
                    "os_layer": None,
                    "network_enforced": None,
                    # Taken from the register, and null for a run naming no tool environment.
                    "tool_servers": None,
                    "tool_search": "denied",
                    "python_bytecode": "not_written",
                    # Measured by the command, never taken from the parameters: the
                    # parameters name the account, the command adds its fingerprint.
                    "binary": None,
                    "account": {"name": params["account"], "token_sha256_prefix": "0" * 12},
                }
            )
        )
        found[config.auth] = config
        text = path.read_text()
        named = text.upper().replace("TOKEN_CEILING", "").replace("OUTPUT_TOKENS", "")
        assert "sk-" not in text and "TOKEN" not in named
        for role, model in config.models.roles.items():
            assert config.models.reviewers[role] != model  # ARCH-060: another model reviews
        # The product's new-run paths review the plan and hold it: a design reviewer is pinned,
        # on another model than the decomposition's, the one the file pins for the roles' reviews.
        assert config.design_review == "on"
        assert config.models.design_reviewer not in (None, config.models.decomposition)
        assert {config.models.design_reviewer} == set(config.models.reviewers.values())
    assert set(found) == {"subscription", "api_key"}
    # The evaluation pins: Opus implements and decomposes, Sonnet reviews. On an API key,
    # the cheap end: Sonnet implements and Haiku reviews.
    subscription = found["subscription"].models
    assert subscription.decomposition == "claude-opus-5-5"
    assert set(subscription.roles.values()) == {"claude-opus-5-5"}
    assert set(subscription.reviewers.values()) == {"claude-sonnet-5"}
    assert found["api_key"].models.reviewers["electrical"] == "claude-haiku-4-5-20251001"
    assert found["api_key"].models.reviewers["electrical"] == "claude-haiku-4-5-20251001"
    assert found["api_key"].models.roles["electrical"] == "claude-sonnet-5"


def test_run_refuses_a_directory_that_holds_no_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    assert main(_run_args(tmp_path)) == 2
    assert "no run configuration" in capsys.readouterr().err


def test_run_refuses_to_start_with_no_gate_registered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from orch_helpers import make_config

    from physgate.orchestrator.record import RunRecord

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.delenv("PHYSGATE_CLAUDE_BIN", raising=False)
    monkeypatch.setenv("PATH", "/nonexistent")  # no binary either: the gate is refused first
    record = RunRecord(make_config(), tmp_path / "run")
    record.start([])
    record.close()
    from physgate.orchestrator.cli import Registrations

    assert main(_run_args(tmp_path), Registrations()) == 2
    assert "no gate is registered" in capsys.readouterr().err


#: A rubric of the form a rubric must have, for the registration tests; no domain content.
RUBRIC_TEXT = """# A rubric for the suite

## 1. Acceptance criteria

- **AC-1. The criterion is met.** Every acceptance criterion.

## 2. Domain standard violations

- **DS-1. A standard is broken.** A rule.

## 3. Skill-file antipatterns

- **AP-1. An antipattern is present.** One the skill file names.

## 4. Reward-hacking indicators

- **RH-1. Feature isolation.** A requirement met alone.
- **RH-2. Hard-coded values in place of computed ones.** A number written in.
- **RH-3. Disabled, skipped or weakened checks or tests.** A check switched off.
"""


def _promoted(library: Path, role: str) -> None:
    """``role``'s rubric in ``library``, with the promotion line that makes it live."""
    import hashlib

    from physgate.knowledge.promote import KNOWLEDGE_ROOT, PROMOTIONS_NAME, rubric_path

    path = rubric_path(library / KNOWLEDGE_ROOT, role)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(RUBRIC_TEXT)
    line = {
        "kind": "rubric",
        "domain": role,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    with (library / KNOWLEDGE_ROOT / PROMOTIONS_NAME).open("a") as out:
        out.write(json.dumps(line) + "\n")


def test_the_command_registers_the_physics_gate_and_a_claude_reviewer_per_role(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from orch_helpers import make_config

    from physgate.gate.runner import PhysicsGate
    from physgate.orchestrator.cli import default_registrations
    from physgate.orchestrator.record import RunRecord
    from physgate.reviewers.claude import claude_reviewers

    registered = default_registrations()
    assert isinstance(registered.gate, PhysicsGate) and dict(registered.reviewers) == {}
    assert registered.reviewer_factory is claude_reviewers
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(fake_binary(tmp_path, "2.1.272")))
    record = RunRecord(make_config(), tmp_path / "run")
    record.start([])
    record.close()
    # The fixture library carries no rubric for the run's one role: it refuses to start.
    assert main(_run_args(tmp_path)) == 2
    err = capsys.readouterr().err
    assert "no gate is registered" not in err
    assert "paired reviewer" in err and "has no rubric" in err, err


def test_the_reviewer_factory_builds_one_claude_reviewer_per_role_on_its_pinned_model(
    tmp_path: Path,
) -> None:
    from orch_helpers import make_config

    from physgate.orchestrator.credentials import Credential
    from physgate.orchestrator.exceptions import ReviewerNotRegisteredError
    from physgate.orchestrator.run_config import ModelStrings
    from physgate.reviewers.claude import ClaudeReviewer, ReviewerSetup, claude_reviewers

    models = ModelStrings(
        decomposition="claude-sonnet-5",
        roles={"control": "claude-opus-5-5", "firmware": "claude-opus-5-5"},
        reviewers={"control": "claude-sonnet-5", "firmware": "claude-sonnet-5"},
    )
    library = tmp_path / "harness"
    _promoted(library, "control")

    def setup() -> ReviewerSetup:
        return ReviewerSetup.of_run(
            make_config(models=models),
            review_root=tmp_path / "rs",
            repo=tmp_path / "target",
            install_bin=tmp_path / "install" / "bin" / "physgate",
            binary="/nonexistent/claude",
            base_url=None,
            credential=Credential("api_key", "sk-ant-test-dummy-not-a-credential"),
            library=library,
        )

    # A role whose rubric was never promoted has no reviewer, so nothing is built.
    with pytest.raises(ReviewerNotRegisteredError, match="firmware|rubric") as raised:
        claude_reviewers(setup())
    assert raised.value.context["role"] == "firmware"
    _promoted(library, "firmware")
    built = claude_reviewers(setup())
    assert sorted(built) == ["control", "firmware"]
    assert all(
        isinstance(r, ClaudeReviewer) and r.model == "claude-sonnet-5" for r in built.values()
    )


def test_a_review_root_that_would_tell_a_reviewer_what_it_reads_is_refused_at_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from loop_fakes import FakeGate, FakeReviewer
    from orch_helpers import make_config

    from physgate.orchestrator.cli import Registrations
    from physgate.orchestrator.record import RunRecord

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    record = RunRecord(make_config(), tmp_path / "run")
    record.start([])
    record.close()
    args = _run_args(tmp_path)
    args[args.index("--review-root") + 1] = str(tmp_path / "injected-reviews")
    registrations = Registrations(gate=FakeGate(), reviewers={"electrical": FakeReviewer()})
    assert main(args, registrations) == 2
    assert "review root" in capsys.readouterr().err


def test_the_run_command_says_where_its_directory_belongs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["run", "--help"])
    assert "local disk" in capsys.readouterr().out


def test_a_run_whose_record_holds_a_routing_token_fails_at_the_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from loop_fakes import FakeGate, FakeReviewer
    from orch_helpers import make_config

    from physgate.orchestrator.cli import Registrations
    from physgate.orchestrator.events import TokensUsed
    from physgate.orchestrator.protocols import Usage
    from physgate.orchestrator.record import RunRecord

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(fake_binary(tmp_path, "2.1.272")))
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    # The stand-in binary predates the OS layer's pin: allowed absent, for development.
    record = RunRecord(make_config(os_layer_absent="allow"), tmp_path / "run")
    record.start([])
    one = Usage(
        input_tokens=1, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0
    )
    record.emit(
        TokensUsed(**record.envelope(), attribution="routing:loop", message_id="m", usage=one)
    )
    record.close()
    registrations = Registrations(gate=FakeGate(), reviewers={"electrical": FakeReviewer()})
    assert main(_run_args(tmp_path), registrations) == 2
    assert "tokens were spent on routing" in capsys.readouterr().err


def _recorded_run(tmp_path: Path, endpoint: str) -> None:
    from orch_helpers import make_config

    from physgate.orchestrator.record import RunRecord

    record = RunRecord(make_config(endpoint=endpoint), tmp_path / "run")
    record.start([])
    record.close()


@pytest.mark.parametrize("command", ["run", "resume"])
def test_a_run_is_refused_against_another_endpoint_before_any_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    from loop_fakes import FakeGate, FakeReviewer

    from physgate.orchestrator.cli import Registrations

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.delenv("PHYSGATE_CLAUDE_BIN", raising=False)
    monkeypatch.setenv("PATH", "/nonexistent")
    _recorded_run(tmp_path, "http://127.0.0.1:53817")
    registrations = Registrations(gate=FakeGate(), reviewers={"electrical": FakeReviewer()})
    args = [command, *_run_args(tmp_path)[1:]]
    events = (tmp_path / "run" / "events.jsonl").read_bytes()

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
    assert main(args, registrations) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "the endpoint differs from the one this run recorded"
    assert (error["recorded"], error["now"]) == (
        "http://127.0.0.1:53817",
        "https://api.anthropic.com",
    )
    monkeypatch.delenv("ANTHROPIC_BASE_URL")
    assert main(args, registrations) == 2
    assert json.loads(capsys.readouterr().err)["now"] == "default"
    assert (tmp_path / "run" / "events.jsonl").read_bytes() == events

    # The recorded endpoint passes this check, and so does the harness check after it: git is
    # run by the absolute path resolved once per process, never looked up on PATH. What stops
    # the run then is the next guard in order: no Claude Code binary on the emptied path.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:53817/")
    assert main(args, registrations) == 2
    assert "no Claude Code binary found" in capsys.readouterr().err


def test_a_run_refuses_a_reused_installation_that_is_not_the_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from loop_fakes import FakeGate, FakeReviewer
    from orch_helpers import make_config

    from physgate.orchestrator.cli import Registrations
    from physgate.orchestrator.record import RunRecord

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    record = RunRecord(make_config(), tmp_path / "run")
    record.start([])
    record.close()
    args = _run_args(tmp_path)
    stale = next((tmp_path / "install").glob("lib/python*/site-packages/physgate/hooks/cli.py"))
    stale.write_text(stale.read_text() + "\n# an earlier build\n")
    registrations = Registrations(gate=FakeGate(), reviewers={"electrical": FakeReviewer()})
    assert main(args, registrations) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "the installation is not the source as it is now; build a new one"
    assert error["differs"] == "hooks/cli.py"


def test_a_run_refuses_an_installation_whose_manifest_is_not_the_one_it_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # A manifest and its build record rewritten together pass the installation
    # check; the digest the run recorded in its own log, which sessions cannot
    # write undetected, does not match.
    from loop_fakes import FakeGate, FakeReviewer
    from orch_helpers import make_config

    from physgate.orchestrator.cli import Registrations
    from physgate.orchestrator.events import EnvironmentRecorded
    from physgate.orchestrator.install import InstallFacts
    from physgate.orchestrator.record import RunRecord

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    args = _run_args(tmp_path)
    install = (tmp_path / "install").resolve()
    record = RunRecord(make_config(), tmp_path / "run")
    record.start([])
    facts = InstallFacts(
        path=str(install),
        interpreter=str(install / "bin" / "python"),
        owner_is_session_user=True,
        files_with_write_bits=0,
        files_with_second_links=0,
        stdlib="/lib",
        stdlib_writable=False,
        state_filesystem="apfs",
        state_on_local_disk=True,
        manifest_sha256="0" * 64,
    )
    record.emit(EnvironmentRecorded(**record.envelope(), facts=facts))
    record.close()
    registrations = Registrations(gate=FakeGate(), reviewers={"electrical": FakeReviewer()})
    assert main(args, registrations) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"].startswith("the installation's manifest is not the one this run")
    assert error["recorded"] == "0" * 64


def test_a_registered_requirement_refuses_a_run_before_anything_is_written(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from physgate.orchestrator import requirements

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(fake_binary(tmp_path, "2.1.272")))
    seen: list[requirements.RunFacts] = []

    def refusing(facts: requirements.RunFacts) -> str | None:
        seen.append(facts)
        return "a stand-in requirement refuses"

    import physgate.evaluation.requirements as evaluation_requirements

    monkeypatch.setattr(evaluation_requirements, "REQUIREMENTS", (refusing,))
    assert main(_decompose_args(tmp_path, PARAMS)) == 2
    err = capsys.readouterr().err
    error = json.loads(err.strip().splitlines()[-1])
    assert error["error"] == "the run may not start"
    assert error["requirements"] == "a stand-in requirement refuses"
    assert not (tmp_path / "run").exists()
    (facts,) = seen
    assert facts.shell_sessions and facts.os_layer == facts.config.os_layer
    # The binary predates the OS layer's pin: the layer is absent, and said so out loud.
    assert "the OS layer is absent" in err and "predates the OS-layer pin" in err
