"""What every kind of session that existed before the researcher is started with, as rows.

One row per thing a spawner hands the binary: the written configuration and the settings file of
each profile (as the installer builds them, for fixed requests on paths that exist nowhere), the
argument list of each builder, and the environment of each pin. Every value the installer takes
from the machine is passed in, and the platform is named, so the rows are the same on every
machine and can be held to the ones a commit before the researcher produced.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from physgate.hooks import settings
from physgate.hooks.config import Installation, digest
from physgate.hooks.registry import REGISTRY
from physgate.hooks.settings import InstallRequest
from physgate.orchestrator import invocation
from physgate.oslayer import reaper_install
from physgate.oslayer.policy import sandbox_policy

BASE = "/pg-rows"
PLATFORMS = ("darwin", "linux")
PINS = ("2.1.272", "2.1.283", "2.1.301", "2.1.322")

INSTALLATION = Installation(
    interpreter=f"{BASE}/install/bin/python",
    package_dir=f"{BASE}/install/lib/physgate",
    environment_root=f"{BASE}/install",
    base_prefix=f"{BASE}/python",
)

#: What the installer would take from the machine, given here instead.
MACHINE: dict[str, Any] = {
    "shared_claude_temp": (f"{BASE}/tmp/claude-501",),
    "session_temps": f"{BASE}/session-temps",
    "shared_temps": (f"{BASE}/tmp", f"{BASE}/var-tmp"),
    "harness_temps": f"{BASE}/harness-temps",
    "earlier_temps": (f"{BASE}/earlier-temps",),
    "every_users_temps": (f"{BASE}/users/502-temps",),
}


def _request(profile: str, **more: Any) -> InstallRequest:  # noqa: ANN401 - a request's fields
    session = f"{BASE}/run/sessions/s1"
    fields: dict[str, Any] = {
        "profile": profile,
        "role": "control" if profile == "role" else None,
        "worktree": f"{BASE}/run/worktrees/w1",
        "own_branch": "subtask/one" if profile == "role" else None,
        "store_root": f"{BASE}/run/store" if profile == "role" else None,
        "state_dir": f"{session}/state",
        "target_dir": f"{session}/session",
        "claude_config_dir": f"{session}/config",
        "user_home": f"{session}/home",
        "token_ceiling": 40960,
        "required_reading": (f"{BASE}/run/worktrees/w1/spec.md",),
        "always_loaded": (f"{BASE}/run/worktrees/w1/knowledge/control/standards.md",),
        "held_out": (f"{BASE}/held",),
        "answer_keys": (f"{BASE}/keys",),
        "extra_protected": (f"{BASE}/run/run.json",),
        "extra_protected_record": (f"{BASE}/run/events.jsonl",),
        "withheld": (f"{BASE}/run/config-withheld.json",),
        "harness_root": f"{BASE}/harness",
        "harness_site_packages": (f"{BASE}/harness-env/site-packages",),
        "sessions_root": f"{BASE}/run/sessions",
        "temp_dir": f"{BASE}/session-temps/t1",
        "api_key_helper": f"{session}/state/key.sh",
        **MACHINE,
    }
    fields.update(more)
    return InstallRequest(**fields)


def _layer(**more: Any) -> dict[str, Any]:  # noqa: ANN401 - a request's fields
    return {
        "temp_dir": None,
        "os_layer_temp_dir": f"{BASE}/session-temps/t1",
        "os_layer_readable": (f"{BASE}/run/sessions/s1/bin",),
        "spawns_with_canary": True,
        **more,
    }


def _requests() -> dict[str, InstallRequest]:
    servers = tuple(settings.PROFILE_SERVERS["role"])
    review = f"{BASE}/review/r1"
    reviewer: dict[str, Any] = {
        "worktree": f"{review}/worktree",
        "read_roots": (review,),
        "required_reading": (f"{review}/rubric.md", f"{review}/packet.md"),
        "always_loaded": (),
        "sessions_root": None,
        "sentinel_apart": f"{BASE}/run/apart/s1",
    }
    return {
        "role": _request("role"),
        "role, hooks off": _request("role", hooks="off"),
        "role, in the OS layer, offline, with the tool servers": _request(
            "role", **_layer(os_layer_network="none", tool_servers=servers)
        ),
        "role, in the OS layer, network open": _request("role", **_layer()),
        "role, hooks off, in the OS layer": _request("role", **_layer(hooks="off")),
        "reviewer": _request("reviewer", **reviewer),
        "reviewer that reads again after a compaction": _request(
            "reviewer",
            **reviewer,
            after_compaction=(f"{review}/rubric.md",),
            compaction_note="Read the rubric again in full.",
        ),
        "baseline": _request("baseline"),
        "baseline, in the OS layer, offline, with the tool servers": _request(
            "baseline", **_layer(os_layer_network="none", tool_servers=servers)
        ),
        "orchestrator": _request("orchestrator"),
    }


@contextmanager
def _on(platform: str) -> Iterator[None]:
    """The installer's two readings of the platform, set to ``platform``."""
    named = SimpleNamespace(platform=platform)
    with (
        mock.patch.object(settings, "sys", named),
        mock.patch.object(reaper_install, "wanted", lambda: platform == "darwin"),
    ):
        yield


def session_files(request: InstallRequest, platform: str) -> dict[str, str]:
    """The configuration and the settings file ``request`` is installed with, as their text.

    The installer's own steps, without the ones that write: the configuration built and dumped,
    the settings rendered for the hooks the session is wired with and the configuration's
    digest, the OS layer's policy merged where the request asks for the layer, and the deny
    checked last.
    """
    with _on(platform):
        config = settings.build_config(request, INSTALLATION)
        written = settings.config_bytes(config)
        config_path = f"{request.target_dir}/{settings.CONFIG_NAME}"
        rendered = settings.render_settings(
            config,
            config_path,
            digest(written),
            settings.wired_hooks(request, REGISTRY),
            request.api_key_helper,
        )
        temp = request.os_layer_temp_dir
        if temp is not None:
            full = (
                config
                if request.hooks == "on"
                else settings.build_config(settings.full_session(request), INSTALLATION)
            )
            policy = sandbox_policy(
                full,
                home=request.user_home,
                temp_dir=temp,
                readable=request.os_layer_readable,
                claude_temp=request.shared_claude_temp,
                network=request.os_layer_network,
                exists=lambda _path: False,
                children=lambda _path: (),
                platform=platform,
            )
            settings._merge(rendered, policy.settings)  # noqa: SLF001 - the installer's own step
        settings._require_denied(rendered, config.profile)  # noqa: SLF001
    return {"config": written.decode(), "settings": settings._dump(rendered).decode()}  # noqa: SLF001


def _argv_rows() -> dict[str, list[str]]:
    binary = f"{BASE}/bin/claude"
    spawn = ("--setting-sources", "", "--settings", f"{BASE}/run/sessions/s1/session/settings.json")
    role: dict[str, Any] = {
        "prompt": "Do the module.",
        "spawn_args": spawn,
        "model": "claude-opus-5-5",
        "session_id": "11111111-2222-3333-4444-555555555555",
        "max_turns": 120,
        "effort": "high",
        "thinking_display": "summarized",
    }
    wrapper = f"{BASE}/bin/contain"
    servers = json.dumps({"mcpServers": {"cad": {"command": wrapper, "args": ["--", "cad"]}}})
    review: dict[str, Any] = {
        "prompt": "Review the module.",
        "spawn_args": spawn,
        "schema": '{"type":"object"}',
        "model": "claude-sonnet-5",
        "session_id": "11111111-2222-3333-4444-666666666666",
        "max_turns": 60,
        "effort": "high",
    }
    debug = Path(f"{BASE}/run/sessions/s1/config/debug.log")
    return {
        "plan call": invocation.decomposition_argv(
            binary,
            schema='{"type":"object"}',
            model="claude-opus-5-5",
            session_id="11111111-2222-3333-4444-777777777777",
            settings=Path(f"{BASE}/plan/settings.json"),
            effort="high",
            debug_file=Path(f"{BASE}/plan/debug.log"),
        ),
        "role or raw session": invocation.role_argv(binary, **role),
        "role or raw session, with tool servers and a debug log": invocation.role_argv(
            binary, **role, tool_servers=servers, wrappers=(wrapper,), debug_file=debug
        ),
        "review session": invocation.reviewer_argv(binary, **review),
        "review session, resumed, with a debug log": invocation.reviewer_argv(
            binary, **review, resume=True, debug_file=debug
        ),
    }


def _env_rows() -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for pin in PINS:
        found[f"session on {pin}"] = invocation.isolated_env(
            home=Path(f"{BASE}/run/sessions/s1/home"),
            config_dir=Path(f"{BASE}/run/sessions/s1/config"),
            binary=f"{BASE}/bin/claude",
            claude_version=pin,
            max_retries=2,
            max_output_tokens=32000,
            base_url="http://127.0.0.1:9",
            api_key=None,
        )
        found[f"switches on {pin}"] = invocation.session_env_settings(pin)
    found["plan call with a key and no base URL"] = invocation.isolated_env(
        home=Path(f"{BASE}/plan/home"),
        config_dir=Path(f"{BASE}/plan/config"),
        binary=f"{BASE}/bin/claude",
        claude_version="2.1.301",
        max_retries=0,
        max_output_tokens=64000,
        base_url=None,
        api_key="row-key",
    )
    found["review session adds, compaction off"] = invocation.reviewer_env("off")
    found["review session adds, compaction on"] = invocation.reviewer_env("on")
    return found


def rows() -> dict[str, Any]:
    """Every row, as plain data."""
    return {
        "session files": {
            f"{name} ({platform})": session_files(request, platform)
            for name, request in _requests().items()
            for platform in PLATFORMS
        },
        "argv": _argv_rows(),
        "env": _env_rows(),
        "recorded": {
            "tool_search": settings.session_tool_search(),
            "python_bytecode": invocation.session_python_bytecode(),
            "web_tools": list(settings.WEB_TOOLS),
            "no_tool_server_args": list(invocation.NO_TOOL_SERVER_ARGS),
        },
    }


def held(found: dict[str, Any]) -> dict[str, Any]:
    """``found`` as it is kept beside the test: each session file by its digest and length."""
    files = {
        name: {
            what: {"sha256": digest(text.encode()), "bytes": len(text.encode())}
            for what, text in row.items()
        }
        for name, row in found["session files"].items()
    }
    return {**found, "session files": files}


if __name__ == "__main__":
    print(json.dumps(held(rows()), indent=1, sort_keys=True))
