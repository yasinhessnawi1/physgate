"""Every domain role's session is installed as a control session is, to the byte but its name.

What a role session may run is decided by its profile, never by its role: the closed list of
tools, the tool servers it is offered, the roots of the run's tool environment it reads and never
writes, the denials of the web tools and of a board's devices, and the OS layer's rules, with no
remote host where the run asks for none. A role's name reaches the installation in two places
only: the role the hooks hold graph writes to, and the reading the session owes.

So a control and a firmware session are held here to the bytes they were installed with before
the mechanical and electrical roles were dispatched (their configuration, their settings file
and both platforms' OS-layer settings, the paths of the rig written as one placeholder), and a
mechanical and an electrical session to a control session's bytes with the role's name and its
reading put where control's stand.

The digests were taken from the code as it stood before the two roles were dispatched. A change
that is meant to alter a role session's installation updates them, and says so.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from hook_helpers import bash, event

from physgate.hooks import hardware, paths, shell_paths, tools
from physgate.hooks.config import HookInput, Installation, SessionConfig
from physgate.hooks.reasons import TOOL_ENVIRONMENT_REASON
from physgate.hooks.registry import REGISTRY
from physgate.hooks.settings import (
    PROFILE_DENIED,
    PROFILE_SERVERS,
    PROFILE_TOOLS,
    InstallRequest,
    build_config,
    config_bytes,
    render_settings,
)
from physgate.knowledge import loader
from physgate.oslayer import reaper_install
from physgate.oslayer.policy import board_devices, offline_block, sandbox_policy
from physgate.toolenv.register import load_register, server_tools

#: A control and a firmware session, without the OS layer and inside it with no remote host,
#: and the digest of what each was installed with before two more roles were dispatched. The two
#: inside it changed since by four more names a board can have on Linux, denied there, alone. All
#: four changed since by the package the hooks run from, denied to reads, alone.
BEFORE = {
    ("control", False): "eb1d701adbaf558b15af6f2d98c896c5c08f4fbe18ea95e08f9264a92afc4879",
    ("control", True): "1e8c65a2e336989108e3645c2322aef0572345398c1835bcd052003194b5a6c7",
    ("firmware", False): "55c987e84c8cb1582980f48f9502cd2e36481e4b5a9e698c24370c3389751c3f",
    ("firmware", True): "309c9a6f75e61e4934b07108f1f071cd801241bd37c332c8507f413632c5193d",
}
PLACEHOLDER = "<rig>"
SPEC = ".physgate/specs/s1.md"
#: The two roles dispatched since, and every domain role that ships.
NEWLY_BUILT = ("mechanical", "electrical")
DOMAIN_ROLES = ("control", "firmware", *NEWLY_BUILT)
#: The three fields of a session's configuration its role decides, and no other.
BY_ROLE = ("role", "required_reading", "always_loaded")


def _rig(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    for d in ("run/worktrees/s1", "run/sessions/s1/home", "tiers/v1", "install/lib", "tools/env"):
        (root / d).mkdir(parents=True)
    (root / "tiers" / "v1" / "scenario.json").write_text("{}\n")
    (root / "run" / "run.json").write_text("{}\n")
    return root


def _installation(root: Path) -> Installation:
    return Installation(
        interpreter=str(root / "install" / "bin" / "python"),
        base_prefix=str(root / "install"),
        environment_root=str(root / "install"),
        package_dir=str(root / "install" / "lib"),
    )


def _request(root: Path, role: str, layer: bool) -> InstallRequest:
    """A role session's request as the dispatcher makes it for a run with a tool environment."""
    sessions = root / "run" / "sessions"
    worktree = root / "run" / "worktrees" / "s1"
    given = loader.session_reading(role, Path(SPEC), skills="on", interfaces=())
    fields: dict[str, object] = {
        "profile": "role",
        "role": role,
        "worktree": str(worktree),
        "own_branch": "run/s1",
        "store_root": str(root / "run" / "store"),
        "state_dir": str(sessions / "s1" / "state"),
        "target_dir": str(sessions / "s1" / "session"),
        "claude_config_dir": str(sessions / "s1" / "config"),
        "user_home": str(sessions / "s1" / "home"),
        "token_ceiling": 1000,
        "required_reading": tuple(str(worktree / path) for path in given.required),
        "always_loaded": tuple(str(worktree / path) for path in given.always_loaded),
        "held_out": (str(root / "tiers" / "v1"),),
        "extra_protected": (str(root / "run" / "run.json"),),
        "withheld": (str(root / "run" / "run.json"),),
        "tool_environment_roots": (str(root / "tools" / "env"),),
        "sessions_root": str(sessions),
        "shared_claude_temp": (str(root / "claude-temp"),),
        "session_temps": str(root / "temps"),
        "shared_temps": (str(root / "shared-temp"),),
        "harness_temps": str(root / "harness-temps"),
        "earlier_temps": (),
        "every_users_temps": (),
    }
    if layer:
        fields["os_layer_temp_dir"] = str(root / "temps" / "own")
        fields["spawns_with_canary"] = True
        fields["os_layer_network"] = "none"
        fields["os_layer_readable"] = (str(sessions / "s1" / "bin"),)
        # Every server of the register, as a run that records them offers its role sessions.
        fields["tool_servers"] = tuple(sorted(load_register().servers))
    else:
        fields["temp_dir"] = str(root / "temps" / "own")
    return InstallRequest(**fields)  # type: ignore[arg-type]


def _installed(root: Path, role: str, layer: bool) -> str:
    request = _request(root, role, layer)
    config: SessionConfig = build_config(request, _installation(root))
    made: dict[str, object] = {
        "config": json.loads(config_bytes(config)),
        "settings": render_settings(config, str(root / "config.json"), "0" * 64, REGISTRY),
    }
    if layer:
        made["os_layer"] = {
            platform: sandbox_policy(
                config,
                home=request.user_home,
                temp_dir=str(root / "temps" / "own"),
                readable=request.os_layer_readable,
                claude_temp=request.shared_claude_temp,
                network=request.os_layer_network,
                platform=platform,
            ).settings
            for platform in ("darwin", "linux")
        }
    return json.dumps(made, sort_keys=True).replace(str(root), PLACEHOLDER)


@pytest.fixture
def as_on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    """The survivor reaper and the platform's wording held as on macOS, on every host."""
    monkeypatch.setattr(reaper_install, "wanted", lambda platform="": True)
    monkeypatch.setattr(sys, "platform", "darwin")


@pytest.mark.parametrize(("role", "layer"), sorted(BEFORE))
def test_a_control_or_firmware_session_is_installed_byte_for_byte_as_before(
    tmp_path: Path, as_on_macos: None, role: str, layer: bool
) -> None:
    made = _installed(_rig(tmp_path), role, layer)
    assert PLACEHOLDER in made  # not vacuous: the rig's paths are what was installed
    assert f'"role": "{role}"' in made
    assert hashlib.sha256(made.encode()).hexdigest() == BEFORE[role, layer], made[:2000]


# -- a mechanical and an electrical session are a control session but for name and reading -------


def _parts(root: Path, role: str, layer: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    """What ``role``'s session is installed with: the fields its role decides, and all the rest."""
    made = json.loads(_installed(root, role, layer))
    by_role = {name: made["config"].pop(name) for name in BY_ROLE}
    return by_role, made


@pytest.mark.parametrize("layer", [False, True])
@pytest.mark.parametrize("role", NEWLY_BUILT)
def test_a_mechanical_or_electrical_session_differs_from_control_s_in_its_name_and_reading_alone(
    tmp_path: Path, as_on_macos: None, role: str, layer: bool
) -> None:
    root = _rig(tmp_path)
    by_role, rest = _parts(root, role, layer)
    control_s, control_rest = _parts(root, "control", layer)
    # Everything a session may run, reach or is refused: the same bytes as control's.
    assert json.dumps(rest, sort_keys=True) == json.dumps(control_rest, sort_keys=True)
    assert role not in json.dumps(rest), "the role's name reached more than its own three fields"
    # And the three fields the role decides are its own, never control's.
    worktree = f"{PLACEHOLDER}/run/worktrees/s1"
    given = loader.session_reading(role, Path(SPEC), skills="on", interfaces=())
    assert by_role == {
        "role": role,
        "required_reading": sorted(f"{worktree}/{path}" for path in given.required),
        "always_loaded": sorted(f"{worktree}/{path}" for path in given.always_loaded),
    }
    assert by_role != control_s
    assert f"knowledge/{role}/standards.md" in "\n".join(by_role["always_loaded"])


def _config(tmp_path: Path, role: str, layer: bool = True) -> SessionConfig:
    root = _rig(tmp_path)
    return build_config(_request(root, role, layer), _installation(root))


def _decided(hook: Any, config: SessionConfig, tool: str, tool_input: dict[str, Any]) -> str:  # noqa: ANN401 - a hook module
    hook_input = HookInput.model_validate(
        event(tool_name=tool, cwd=config.worktree, tool_input=tool_input)
    )
    decision = hook.pre_tool_use(hook_input, config)
    return "allow" if decision.allow else decision.reason


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_each_role_s_closed_list_is_the_profile_s_and_its_servers_tools_and_no_more(
    tmp_path: Path, as_on_macos: None, role: str
) -> None:
    register = load_register()
    offered = tuple(sorted(register.servers))
    assert offered == PROFILE_SERVERS["role"]
    inside = _config(tmp_path / "in", role, layer=True)
    listed = (*PROFILE_TOOLS["role"], *server_tools(register, offered))
    assert sorted(inside.tools_allowed) == sorted(listed)
    assert len(inside.tools_allowed) == len(set(listed)) > len(PROFILE_TOOLS["role"])
    # Without the OS layer no server is contained, so none is offered: the profile's list alone.
    outside = _config(tmp_path / "out", role, layer=False)
    assert sorted(outside.tools_allowed) == sorted(PROFILE_TOOLS["role"])
    assert not [name for name in outside.tools_allowed if name.startswith("mcp__")]


#: Tools no role session's list names: the web, the binary's search tool, a subagent, a server
#: nobody registered, a registered server's tool that its entry does not admit, and a tool that
#: reaches a board under a registered server's name.
OFF_THE_LIST = (
    "WebFetch",
    "WebSearch",
    "ToolSearch",
    "Task",
    "Agent",
    "mcp__kicad__run",
    "mcp__platformio__build",
    "mcp__control__run_script",
    "mcp__mujoco__render",
    "mcp__control__upload_firmware",
)


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_a_tool_off_the_closed_list_is_refused_to_every_role_alike(
    tmp_path: Path, as_on_macos: None, role: str
) -> None:
    config = _config(tmp_path, role)
    for name in OFF_THE_LIST:
        assert name not in config.tools_allowed, (role, name)
        assert _decided(tools, config, name, {}) != "allow", (role, name)
    # Not vacuous: a tool on the list is let through by the same hook.
    assert _decided(tools, config, "Read", {"file_path": f"{config.worktree}/x"}) == "allow"
    admitted = [name for name in config.tools_allowed if name.startswith("mcp__")]
    assert admitted, "no server tool is on the list this row reads"
    # And the settings deny the web tools and the search tool whether or not a hook ran.
    settings = render_settings(config, "/config.json", "0" * 64, REGISTRY)
    denied = settings["permissions"]["deny"]  # type: ignore[index]
    assert set(PROFILE_DENIED["role"]) <= set(denied), denied


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_no_role_s_session_reaches_a_board_by_a_command_a_file_tool_or_a_server_s_tool(
    tmp_path: Path, as_on_macos: None, role: str
) -> None:
    config = _config(tmp_path, role)
    server_tool = next(name for name in config.tools_allowed if name.startswith("mcp__"))
    named = hardware.DEVICE.format(device="/dev/ttyACM0")
    assert _decided(hardware, config, "Bash", {"command": "pio run -t upload"}) == hardware.UPLOAD
    assert _decided(hardware, config, "Bash", {"command": "avrdude -v"}) == hardware.UPLOAD
    assert _decided(hardware, config, "Bash", {"command": "cat /dev/ttyACM0"}) == named
    assert _decided(hardware, config, "Read", {"file_path": "/dev/ttyACM0"}) == named
    assert _decided(hardware, config, "Write", {"file_path": "/dev/ttyACM0", "content": "x"}) == (
        named
    )
    assert _decided(hardware, config, server_tool, {"port": "/dev/ttyACM0"}) == named
    assert _decided(hardware, config, server_tool, {"target": "upload"}) == hardware.UPLOAD
    # A tool that reaches a board is refused by its name, though a list written by hand names it.
    by_hand = config.model_copy(
        update={"tools_allowed": (*config.tools_allowed, "mcp__control__upload_firmware")}
    )
    assert "reaches a board" in _decided(tools, by_hand, "mcp__control__upload_firmware", {})
    # Not vacuous: a build, and the design tools' own commands, pass the same hook.
    for command in (
        "pio run",
        "python3 chassis.py",
        "kicad-cli sch erc --format json board.kicad_sch",
    ):
        assert _decided(hardware, config, "Bash", {"command": command}) == "allow", command
    # And both platforms' OS-layer rules deny the board's device nodes to this role's commands.
    for platform in ("darwin", "linux"):
        policy = sandbox_policy(
            config,
            home=config.worktree,
            temp_dir=str(tmp_path / "temps" / "own"),
            network="none",
            platform=platform,
        ).settings
        text = json.dumps(policy)
        devices = board_devices(platform)
        assert devices and all(device in text for device in devices), (role, platform)


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_a_run_that_asks_for_no_network_takes_every_role_s_commands_offline(
    tmp_path: Path, as_on_macos: None, role: str
) -> None:
    root = _rig(tmp_path)
    for platform in ("darwin", "linux"):
        made = json.loads(_installed(root, role, layer=True))["os_layer"][platform]
        assert made["sandbox"]["enabled"] is True
        assert made["sandbox"]["network"] == offline_block(), (role, platform)
    # Not vacuous: the block is there because the run asked, and absent where it did not.
    request = _request(root, role, layer=True).model_copy(update={"os_layer_network": "open"})
    config = build_config(request, _installation(root))
    opened = sandbox_policy(
        config, home=request.user_home, temp_dir=str(root / "temps" / "own"), network="open"
    ).settings
    assert "network" not in opened["sandbox"]


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_no_role_s_session_writes_the_tool_environment_it_runs(
    tmp_path: Path, as_on_macos: None, role: str
) -> None:
    config = _config(tmp_path, role)
    environment = str(tmp_path.resolve() / "tools" / "env")
    roots = {r.path: r for r in config.protected_roots}
    assert roots[environment].reason == TOOL_ENVIRONMENT_REASON
    assert (roots[environment].reads, roots[environment].shell_writes) == ("open", "denied")
    helper = f"{environment}/helpers/geometry.py"
    for tool in ("Write", "Edit"):
        tool_input = {"file_path": helper, "content": "x", "old_string": "a", "new_string": "b"}
        assert TOOL_ENVIRONMENT_REASON in _decided(paths, config, tool, tool_input), (role, tool)
    assert _decided(paths, config, "Read", {"file_path": helper}) == "allow"
    hook_input = HookInput.model_validate(bash(f"echo x > {helper}", cwd=config.worktree))
    refused = shell_paths.pre_tool_use(hook_input, config)
    assert not refused.allow and TOOL_ENVIRONMENT_REASON in refused.reason, role
