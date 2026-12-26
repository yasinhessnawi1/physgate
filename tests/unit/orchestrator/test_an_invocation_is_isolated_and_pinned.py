"""How the binary is invoked: pinned version, isolated argv, environment from nothing."""

from __future__ import annotations

import inspect
import os
import shutil
from pathlib import Path

import pytest

from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.exceptions import InvocationError
from physgate.orchestrator.invocation import (
    claude_binary,
    decomposition_argv,
    isolated_env,
    require_pinned,
    session_search_path,
)


def test_only_the_pinned_versions_are_accepted() -> None:
    assert require_pinned("2.1.272 (Claude Code)\n") == "2.1.272"
    assert require_pinned("2.1.283 (Claude Code)\n") == "2.1.283"
    assert require_pinned("2.1.301 (Claude Code)\n") == "2.1.301"
    others = (
        "2.1.271 (Claude Code)",
        "2.1.280 (Claude Code)",
        "2.1.299 (Claude Code)",
        "2.1.302 (Claude Code)",
        "2.2.0",
        "",
        "Claude Code 2.1.272",
    )
    for other in others:
        with pytest.raises(InvocationError):
            require_pinned(other)


def test_the_decomposition_call_offers_no_tool_and_one_turn(tmp_path: Path) -> None:
    # The prompt goes on stdin, never as an argument: Linux caps one argument at 128 KiB.
    assert "prompt" not in inspect.signature(decomposition_argv).parameters
    argv = decomposition_argv(
        "/bin/claude",
        schema="{}",
        model="claude-sonnet-5",
        session_id="abc",
        settings=tmp_path / "settings.json",
        effort="low",
        debug_file=tmp_path / "debug.log",
    )
    pairs = {argv[i]: argv[i + 1] for i in range(1, len(argv) - 1) if argv[i].startswith("--")}
    assert pairs["--setting-sources"] == ""
    assert pairs["--settings"] == str(tmp_path / "settings.json")
    assert pairs["--tools"] == ""
    assert pairs["--max-turns"] == "1"
    assert pairs["--model"] == "claude-sonnet-5"
    assert pairs["--session-id"] == "abc"
    assert pairs["--json-schema"] == "{}"
    assert pairs["--effort"] == "low"  # the run's level, not the binary's catalog default
    assert argv[argv.index("--debug-file") + 1] == str(tmp_path / "debug.log")
    assert "--include-partial-messages" in argv  # each message's final usage
    assert "--resume" not in argv
    # The prompt goes on stdin: ``-p`` takes no argument, and none of the argv is a prompt.
    assert argv[:2] == ["/bin/claude", "-p"] and argv[2].startswith("--")


def test_the_environment_is_built_from_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PHYSGATE_LEAK_PROBE", "should not travel")
    env = isolated_env(
        home=tmp_path / "h",
        config_dir=tmp_path / "c",
        binary="/opt/bin/claude",
        claude_version="2.1.283",
        max_retries=0,
        max_output_tokens=64000,
        base_url=None,
        api_key=None,
    )
    assert "PHYSGATE_LEAK_PROBE" not in env
    assert env["CLAUDE_CODE_MAX_RETRIES"] == "0"
    assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "64000"
    assert env["HOME"] == str(tmp_path / "h") and env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "c")
    assert env["PATH"].startswith("/opt/bin:")
    assert "ANTHROPIC_BASE_URL" not in env and "ANTHROPIC_API_KEY" not in env
    with_endpoint = isolated_env(
        home=tmp_path,
        config_dir=tmp_path,
        binary="claude",
        claude_version="2.1.283",
        max_retries=2,
        max_output_tokens=1000,
        base_url="http://127.0.0.1:1",
        api_key="k",
    )
    assert with_endpoint["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:1"
    assert with_endpoint["CLAUDE_CODE_MAX_RETRIES"] == "2"
    assert with_endpoint["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "1000"
    assert "DISABLE_GROWTHBOOK" not in env


def test_a_version_silent_on_its_flags_carries_the_documented_setting(tmp_path: Path) -> None:
    def env_for(version: str) -> dict[str, str]:
        return isolated_env(
            home=tmp_path,
            config_dir=tmp_path,
            binary="claude",
            claude_version=version,
            max_retries=0,
            max_output_tokens=1,
            base_url=None,
            api_key=None,
        )

    assert env_for("2.1.301")["DISABLE_GROWTHBOOK"] == "1"
    for older in ("2.1.272", "2.1.283"):
        assert "DISABLE_GROWTHBOOK" not in env_for(older)


def _binary(tmp_path: Path, version: str) -> Path:
    script = tmp_path / "claude"
    script.write_text(f'#!/bin/sh\necho "{version} (Claude Code)"\n')
    script.chmod(0o755)
    return script


def test_the_reported_version_is_read_from_the_binary_itself(tmp_path: Path) -> None:
    from physgate.orchestrator.decompose import binary_version

    assert binary_version(str(_binary(tmp_path, "2.1.272"))) == "2.1.272"
    with pytest.raises(InvocationError):
        binary_version(str(_binary(tmp_path, "2.1.280")))


def test_a_binary_that_changed_since_the_run_recorded_it_is_refused_before_the_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from orch_helpers import make_config

    from physgate.orchestrator.decompose import call

    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(_binary(tmp_path, "2.1.272")))
    recorded_elsewhere = make_config(claude_version="2.1.271")
    with pytest.raises(InvocationError, match="not the version this run recorded"):
        call(
            "brief",
            config=recorded_elsewhere,
            workdir=tmp_path / "w",
            base_url=None,
            credential=Credential("api_key", "k"),
        )
    assert not (tmp_path / "w").exists()


@pytest.mark.parametrize("by", ["the variable", "the search path"])
def test_a_binary_named_by_a_relative_path_is_the_one_seen_from_where_the_command_was_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, by: str
) -> None:
    # Its version and digest are read from the operator's directory, and a session starts in its
    # worktree, where the same words name another file.
    operators, worktree = tmp_path / "operator", tmp_path / "worktree"
    for place in (operators, worktree):
        (place / "bin").mkdir(parents=True)
    _binary(operators / "bin", "2.1.301")
    shutil.copy(operators / "bin" / "claude", worktree / "bin" / "claude")
    monkeypatch.chdir(operators)
    if by == "the variable":
        monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", "bin/claude")
    else:
        monkeypatch.delenv("PHYSGATE_CLAUDE_BIN", raising=False)
        monkeypatch.setenv("PATH", "bin:/usr/bin:/bin")
    found = claude_binary()
    first = session_search_path(found).split(":")[0]
    monkeypatch.chdir(worktree)
    assert os.path.isabs(found) and os.path.isabs(first)
    assert os.path.samefile(found, operators / "bin" / "claude")


def test_a_binary_named_by_its_name_alone_is_looked_for_on_the_search_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _binary(tmp_path, "2.1.301")
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", made.name)
    assert claude_binary() == str(made)
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", "no-such-claude")
    with pytest.raises(InvocationError, match="no Claude Code binary found"):
        claude_binary()


def test_a_binary_named_by_its_whole_path_is_used_as_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = tmp_path / "claude-link"
    link.symlink_to(_binary(tmp_path, "2.1.301"))
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(link))
    assert claude_binary() == str(link)
