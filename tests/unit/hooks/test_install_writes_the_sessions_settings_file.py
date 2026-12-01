"""The generator writes the session's settings and configuration outside the worktree.

Nothing it writes may be changeable from inside the session: a settings file in
the worktree was measured to be switchable off with one write.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, get_args

import pytest

# A role session's settings without the OS layer are written only for a run whose recorded
# configuration allows that; the orchestrator's test helpers build one.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
from orch_helpers import make_config  # noqa: E402

from physgate.hooks.config import Profile, digest
from physgate.hooks.lean import load_config
from physgate.hooks.runtime import ALLOW, Decision, HookSpec
from physgate.hooks.settings import (
    PROFILE_TOOLS,
    InstallRequest,
    build_config,
    current_installation,
    install,
    render_settings,
)
from physgate.hooks.views import ConfigView, InputView
from physgate.oslayer.session_temp import session_temps_root


def _allow(_: InputView, __: ConfigView) -> Decision:
    return ALLOW


REGISTRY = {
    "alpha": HookSpec("alpha", {"PreToolUse": _allow, "SessionStart": _allow}),
    "beta": HookSpec("beta", {"PreToolUse": _allow, "PostToolUseFailure": _allow}),
}


#: The session's own temporary directory, as the dispatcher makes one.
OWN_TEMP = f"{session_temps_root()}/0123456789"


def _request(tmp: Path, **overrides: Any) -> InstallRequest:  # noqa: ANN401 - test fields
    worktree = tmp / "worktree"
    worktree.mkdir(exist_ok=True)
    fields: dict[str, Any] = {
        "profile": "role",
        "role": "electrical",
        "worktree": str(worktree),
        "own_branch": "subtask/e1",
        "store_root": str(tmp / "store"),
        "state_dir": str(tmp / "state"),
        "target_dir": str(tmp / "session"),
        "claude_config_dir": str(tmp / "claude-config"),
        "user_home": str(tmp / "home"),
        "token_ceiling": 4000,
        "sessions_root": str(tmp / "sessions"),
    }
    if "os_layer_temp_dir" not in overrides:
        fields["temp_dir"] = OWN_TEMP
    fields.update(overrides)
    if fields["profile"] == "reviewer" and "read_roots" not in overrides:
        fields["read_roots"] = (str(worktree),)
    return InstallRequest(**fields)


def test_the_settings_name_every_hook_for_every_event_it_handles(tmp_path: Path) -> None:
    done = install(_request(tmp_path), REGISTRY)
    settings = json.loads(done.settings_path.read_text())
    assert settings["disableAllHooks"] is False
    wired = {
        event: shlex.split(groups[0]["hooks"][0]["command"])
        for event, groups in settings["hooks"].items()
    }
    assert set(wired) == {"PreToolUse", "SessionStart", "PostToolUseFailure"}
    assert wired["PreToolUse"][wired["PreToolUse"].index("--hooks") + 1] == "alpha,beta"
    assert wired["SessionStart"][wired["SessionStart"].index("--hooks") + 1] == "alpha"
    assert settings["hooks"]["PreToolUse"][0]["matcher"] == "*"
    assert "matcher" not in settings["hooks"]["SessionStart"][0]


def test_each_command_is_trampolined_isolated_and_carries_the_configs_digest(
    tmp_path: Path,
) -> None:
    done = install(_request(tmp_path), REGISTRY)
    settings = json.loads(done.settings_path.read_text())
    installation = current_installation()
    for groups in settings["hooks"].values():
        hook = groups[0]["hooks"][0]
        argv = shlex.split(hook["command"])
        assert argv[:4] == [
            "/bin/sh",
            str(Path(installation.package_dir) / "hooks" / "trampoline.sh"),
            "5",
            installation.interpreter,
        ]
        assert argv[4:7] == ["-I", "-m", "physgate.hooks"]
        assert argv[-4:] == [
            "--config",
            str(done.config_path),
            "--config-sha256",
            digest(done.config_path.read_bytes()),
        ]
        assert hook["timeout"] == 30
    config = load_config(str(done.config_path), digest(done.config_path.read_bytes()))
    assert config.watchdog_seconds + 10 <= config.hook_timeout_seconds


def test_a_second_run_writes_the_same_bytes(tmp_path: Path) -> None:
    first = install(_request(tmp_path), REGISTRY)
    before = (first.settings_path.read_bytes(), first.config_path.read_bytes())
    second = install(_request(tmp_path), REGISTRY)
    assert (second.settings_path.read_bytes(), second.config_path.read_bytes()) == before


def test_the_order_a_request_lists_its_paths_in_does_not_change_the_bytes(tmp_path: Path) -> None:
    # The spawner builds its lists from whatever it read them from; a session is
    # the same session whichever order they arrive in, and its digest must be too.
    paths = {
        name: tuple(str(tmp_path / f"{name}-{n}") for n in range(3))
        for name in (
            "extra_protected",
            "extra_protected_refuse_only",
            "held_out",
            "required_reading",
            "always_loaded",
        )
    }
    outputs = []
    for reverse in (False, True):
        listed = {name: tuple(reversed(v)) if reverse else v for name, v in paths.items()}
        done = install(_request(tmp_path, **listed), REGISTRY)
        outputs.append((done.settings_path.read_bytes(), done.config_path.read_bytes()))
    assert outputs[0] == outputs[1]


def test_the_session_is_spawned_with_no_worktree_settings_and_this_file_by_flag(
    tmp_path: Path,
) -> None:
    done = install(_request(tmp_path), REGISTRY)
    assert done.spawn_args == ("--setting-sources", "", "--settings", str(done.settings_path))
    assert done.spawn_env == {
        "CLAUDE_CONFIG_DIR": str(tmp_path / "claude-config"),
        "CLAUDE_CODE_TMPDIR": OWN_TEMP,
        # And every program it runs, a tool of the environment among them: where it really is.
        "TMPDIR": os.path.realpath(OWN_TEMP),
        "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
        # Where zsh looks for its startup files: an empty directory among the session's files.
        "ZDOTDIR": str(done.settings_path.parent / "zdotdir"),
    }
    assert not (tmp_path / "worktree" / ".claude").exists()


@pytest.mark.parametrize("field", ["target_dir", "state_dir", "claude_config_dir"], ids=lambda f: f)
def test_a_session_file_inside_the_worktree_is_refused(tmp_path: Path, field: str) -> None:
    request = _request(tmp_path, **{field: str(tmp_path / "worktree" / "inside")})
    with pytest.raises(ValueError, match="inside the worktree"):
        build_config(request, current_installation())


def test_a_hook_installation_inside_the_worktree_is_refused(tmp_path: Path) -> None:
    here = current_installation()
    inside = here.model_copy(update={"package_dir": str(tmp_path / "worktree" / "src")})
    with pytest.raises(ValueError, match="the hook package"):
        build_config(_request(tmp_path), inside)


def test_everything_that_decides_a_refusal_is_a_protected_path(tmp_path: Path) -> None:
    config = build_config(_request(tmp_path), current_installation())
    installation = current_installation()
    must = {
        installation.package_dir,
        installation.environment_root,
        installation.base_prefix,
        str(tmp_path / "session"),
        str(tmp_path / "state"),
        str(tmp_path / "claude-config"),
        str(tmp_path / "store"),
        str(tmp_path / "home" / ".claude"),
        str(tmp_path / "home" / ".claude" / "settings.json"),
        str(tmp_path / "home" / ".claude.json"),
        str(tmp_path / "worktree" / ".claude"),
        str(tmp_path / "worktree" / "src" / "physgate" / "gate"),
        str(tmp_path / "worktree" / "src" / "physgate" / "hooks"),
        str(tmp_path / "worktree" / ".env"),
    }
    assert must <= {root.path for root in config.protected_roots}
    assert all(root.reason for root in config.protected_roots)


@pytest.mark.parametrize("profile", ["role", "reviewer", "orchestrator"])
def test_each_profile_gets_its_closed_tool_list(tmp_path: Path, profile: str) -> None:
    config = build_config(_request(tmp_path, profile=profile), current_installation())
    assert config.tools_allowed == tuple(sorted(PROFILE_TOOLS[profile]))  # type: ignore[index]
    for refused in ("Agent", "Workflow", "CronCreate", "WebFetch", "WebSearch"):
        assert refused not in config.tools_allowed


#: The web tools: each brings in text nobody reviewed.
WEB_TOOLS = {"WebFetch", "WebSearch"}
#: Every profile but the one made to read the web, whose own rows say what its settings deny.
NOT_THE_RESEARCHER = tuple(p for p in get_args(Profile) if p != "researcher")


def test_the_one_profile_whose_settings_leave_it_the_web_is_the_researcher() -> None:
    from physgate.hooks.settings import PROFILE_DENIED  # noqa: PLC0415

    assert set(get_args(Profile)) - set(NOT_THE_RESEARCHER) == {"researcher"}
    leaves_the_web = {p for p, denied in PROFILE_DENIED.items() if not WEB_TOOLS <= set(denied)}
    assert leaves_the_web == {"researcher"}
    assert "ToolSearch" in PROFILE_DENIED["researcher"]


@pytest.mark.parametrize("profile", NOT_THE_RESEARCHER)
def test_the_settings_layer_denies_the_web_tools_to_every_profile(
    tmp_path: Path, profile: str
) -> None:
    # The tools hook refuses them already; the settings deny them too, so a session whose hooks
    # did not run still cannot fetch. ``network: none`` binds the shell alone, not the WebFetch
    # tool, on the pinned binary (measured, 11.11.2026). A deny rule binds in bypassPermissions.
    done = install(_request(tmp_path, profile=profile), REGISTRY)
    settings = json.loads(done.settings_path.read_text())
    permissions = settings.get("permissions")
    assert isinstance(permissions, dict), settings
    assert set(permissions.get("deny", ())) >= WEB_TOOLS
    assert "allow" not in permissions


@pytest.mark.parametrize("profile", NOT_THE_RESEARCHER)
def test_the_settings_as_rendered_deny_the_web_tools_to_every_profile(
    tmp_path: Path, profile: str
) -> None:
    # As rendered, before any layer is merged in and before the install's own last check of the
    # deny: the rule is in the settings from the start, not put there by a later step.
    config = build_config(_request(tmp_path, profile=profile), current_installation())
    settings = render_settings(config, "/outside/config.json", "0" * 64, REGISTRY)
    assert settings.get("permissions") == {"deny": ["WebFetch", "WebSearch", "ToolSearch"]}


@pytest.mark.parametrize("profile", NOT_THE_RESEARCHER)
def test_the_settings_deny_the_binary_s_tool_search_to_every_profile(
    tmp_path: Path, profile: str
) -> None:
    # With its search tool denied the binary offers every tool server's tools directly instead
    # of deferring them behind a search step the closed list refuses (measured on both pins,
    # with tool search turned on as against the live host). Rendered, and as installed.
    config = build_config(_request(tmp_path, profile=profile), current_installation())
    rendered = render_settings(config, "/outside/config.json", "0" * 64, REGISTRY)
    permissions = rendered.get("permissions")
    assert isinstance(permissions, dict), rendered
    assert "ToolSearch" in permissions["deny"], permissions
    done = install(_request(tmp_path, profile=profile), REGISTRY)
    installed = json.loads(done.settings_path.read_text())["permissions"]
    assert "ToolSearch" in installed["deny"], installed


def test_a_run_records_the_search_tool_s_setting_from_the_profiles_deny(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # What the run's configuration records is read from the deny the sessions get, never taken
    # from the parameters: denied while every profile denies it, offered otherwise.
    from physgate.hooks import settings as module

    recorded = getattr(module, "session_tool_search", lambda: None)
    assert recorded() == "denied"
    monkeypatch.setitem(module.PROFILE_DENIED, "baseline", ("WebFetch", "WebSearch"))
    assert recorded() == "offered"


def _allowing_run(tmp_path: Path) -> str:
    """A run configuration that allows role sessions without the OS layer, for development."""
    from physgate.orchestrator.run_config import write_run_config  # noqa: PLC0415

    path = tmp_path / "run.json"
    if not path.exists():
        write_run_config(path, make_config(os_layer_absent="allow"))
    return f"--run-config={path}"


def test_the_command_line_writes_the_files_and_prints_the_spawn_arguments(tmp_path: Path) -> None:
    (tmp_path / "worktree").mkdir()
    proc = subprocess.run(
        [
            "uv",
            "run",
            "--no-sync",
            "physgate",
            "hooks",
            "install",
            "--profile=role",
            "--role=control",
            f"--worktree={tmp_path / 'worktree'}",
            f"--state-dir={tmp_path / 'state'}",
            f"--target={tmp_path / 'session'}",
            f"--claude-config-dir={tmp_path / 'cfg'}",
            f"--user-home={tmp_path / 'home'}",
            "--ceiling=8000",
            f"--sessions-root={tmp_path / 'sessions'}",
            f"--temp={OWN_TEMP}",
            _allowing_run(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    printed = json.loads(proc.stdout)
    assert printed["spawn_args"][:2] == ["--setting-sources", ""]
    config = json.loads(Path(printed["config"]).read_text())
    assert (config["profile"], config["role"], config["token_ceiling"]) == ("role", "control", 8000)


def test_two_processes_with_different_hash_seeds_write_the_same_bytes(tmp_path: Path) -> None:
    # The spawner regenerates these files in a fresh process at every spawn, and
    # a set's iteration order changes with the hash seed between processes. A
    # same-process rerun cannot see an ordering that depends on it.
    (tmp_path / "worktree").mkdir()
    outputs = []
    for seed in ("1", "2"):
        target = tmp_path / f"session-{seed}"
        subprocess.run(
            [
                "uv",
                "run",
                "--no-sync",
                "physgate",
                "hooks",
                "install",
                "--profile=role",
                "--role=control",
                f"--worktree={tmp_path / 'worktree'}",
                f"--store-root={tmp_path / 'store'}",
                f"--state-dir={tmp_path / 'state'}",
                f"--target={tmp_path / 'session'}",
                f"--claude-config-dir={tmp_path / 'cfg'}",
                f"--user-home={tmp_path / 'home'}",
                f"--protect={tmp_path / 'p1'}",
                f"--protect={tmp_path / 'p2'}",
                "--ceiling=8000",
                f"--sessions-root={tmp_path / 'sessions'}",
                f"--temp={OWN_TEMP}",
                _allowing_run(tmp_path),
            ],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        )
        target.mkdir()
        for name in ("settings.json", "session-config.json"):
            (target / name).write_bytes((tmp_path / "session" / name).read_bytes())
        outputs.append(
            ((target / "settings.json").read_bytes(), (target / "session-config.json").read_bytes())
        )
    assert outputs[0] == outputs[1]


def test_an_interpreter_installed_inside_the_worktree_is_refused(tmp_path: Path) -> None:
    here = current_installation()
    inside = here.model_copy(update={"base_prefix": str(tmp_path / "worktree" / "python")})
    with pytest.raises(ValueError, match="own installation"):
        build_config(_request(tmp_path), inside)


def test_a_configuration_that_does_not_read_back_through_the_schema_is_never_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The generator validates the shape where it writes it, on the bytes
    # themselves, through the schema. Bytes that would read back as another
    # configuration are refused before any file exists.
    from physgate.hooks import settings

    real = settings._dump

    def drifted(value: object) -> bytes:
        if isinstance(value, dict) and "token_ceiling" in value:
            value = {**value, "token_ceiling": value["token_ceiling"] + 1}
        return real(value)

    monkeypatch.setattr(settings, "_dump", drifted)
    with pytest.raises(ValueError, match="read back"):
        install(_request(tmp_path), REGISTRY)
    assert not (tmp_path / "session" / "session-config.json").exists()


def test_a_refuse_only_root_is_protected_and_never_put_back(tmp_path: Path) -> None:
    # The orchestrator's run records and the sessions' captured streams: no tool may
    # write them, but the runtime writes a session's own stream while it runs, so the
    # sentinel must not revert them.
    written = str(tmp_path / "run" / "sessions")
    reverted = str(tmp_path / "run" / "events.jsonl")
    done = install(
        _request(tmp_path, extra_protected=(reverted,), extra_protected_refuse_only=(written,)),
        REGISTRY,
    )
    roots = {
        r["path"]: r["watch"] for r in json.loads(done.config_path.read_text())["protected_roots"]
    }
    assert roots[written] == "none" and roots[reverted] == "revert"


def test_a_refuse_only_root_that_contains_the_worktree_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="contains the worktree"):
        install(_request(tmp_path, extra_protected_refuse_only=(str(tmp_path),)), REGISTRY)
