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

import pytest

from physgate.hooks.config import Installation, SessionConfig
from physgate.hooks.registry import REGISTRY
from physgate.hooks.settings import InstallRequest, build_config, config_bytes, render_settings
from physgate.knowledge import loader
from physgate.oslayer import reaper_install
from physgate.oslayer.policy import sandbox_policy
from physgate.toolenv.register import load_register

#: A control and a firmware session, without the OS layer and inside it with no remote host,
#: and the digest of what each was installed with before two more roles were dispatched.
BEFORE = {
    ("control", False): "edfce03fcb890ee18bc238dde0d3f1f632153b2477be4d4d8dbdc898d728b1f0",
    ("control", True): "9eaba820ba5ff466a8f0e20dbae83b9bc3668e0b43674fca06ffb6a9a78f54be",
    ("firmware", False): "bcbf9b9f70b0278ba3f103dcba77ea0b8566711c4a5c31f544a6dbe199ee755a",
    ("firmware", True): "461ab45c9233d7692edf3ddad608598ead023cd2122ede65aafe9087804e8911",
}
PLACEHOLDER = "<rig>"
SPEC = ".physgate/specs/s1.md"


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
