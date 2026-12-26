"""A session installed without the whole-root options is installed exactly as before them.

The options that withhold a root whole but for the session's own place in it (given together, a
protected trial's or a blind check's raw session) change code every kind of session shares: the
hook layer's rules, the configuration the installer builds and the OS layer's profile. A session
given neither is held here to what that code made for it before the options existed, for every
profile kind and both platforms' profiles: its configuration (the hook rules), its settings file
and its OS-layer settings, byte for byte, the paths of the rig written as one placeholder.

The digests were taken from the code as it stood before the options were added. A change that is
meant to alter a session's installation updates them, and says so.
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
from physgate.oslayer import reaper_install
from physgate.oslayer.policy import sandbox_policy

#: Each profile kind, without the OS layer and with it, and the digest of what it was installed
#: with before the options.
BEFORE = {
    # The tool layer changed every profile's installation in three ways and no other: the
    # hardware hook joins the pre-tool hooks, the binary's search tool joins the denied tools,
    # and both platforms' OS-layer profiles deny a board's device nodes to reads and writes.
    # Since then Linux's profile denies four more names a board can have there (``/dev/serial*``
    # and three kinds of built-in port). Taken out again, every digest is the one before.
    # Since then, for the role and raw sessions alone: the package the hooks run from is denied to
    # reads (its root of the configuration, and one more path in both platforms' denials).
    ("role", False): "c72bcc8275fc8521c69e20414ca59fb3a776a1c5b89cb5a41f510ae2660ea204",
    ("reviewer", False): "cf0ac0b0be669fcf8e0d5125aef833d7dd320e07a31c23a20a5268088444ea7c",
    ("orchestrator", False): "aca96092b287b4b0fc3c6f3f2b14ecc75db02c29ec76d9e94503522b1ef3c8ef",
    ("baseline", False): "a0bfdad1c79a6a1273f457e536138abe53dddd76cd4c7993b0e94fc68761bd72",
    # Inside the layer the configuration now says so (``"os_layer": true``), so that a command's
    # read of the harness checkout is left to the layer there and refused where it is absent.
    # That key is the only change from the digests taken before the options, beside the tool
    # layer's three.
    # Since then, for the role, raw and reviewer sessions alone: the machine's shared temporary
    # directories and the harness's own temporary place are refused both ways (two roots of the
    # configuration, named in both platforms' denials), and a shared directory is no longer
    # writable to a sandboxed command. Each named by the rig here, not taken from the machine.
    ("role", True): "b314a2b3341cca33dba5ede84e02ede82e7260ba0e9a83b40626a406ceb7e6b9",
    ("reviewer", True): "bbd6c0d29261497ffe583a626f9080681cb79f2afcc61581a91bcbfea51f2e73",
    ("orchestrator", True): "70b1ef263674f8b0cc1a0934f58cfc3228e3a2187b4d35fd64c0b21716695f9d",
    ("baseline", True): "816e9e7d9a99221a4769dc185b403ca2e459b74ff270df5aad9249bdad255225",
}
PLACEHOLDER = "<rig>"


def _rig(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    for d in ("run/worktrees/s1", "run/sessions/s1/home", "tiers/v1", "review", "install/lib"):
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


def _request(root: Path, profile: str, layer: bool) -> InstallRequest:
    sessions = root / "run" / "sessions"
    fields: dict[str, object] = {
        "profile": profile,
        "role": "electrical" if profile == "role" else None,
        "worktree": str(root / "run" / "worktrees" / "s1"),
        "own_branch": None,
        "store_root": None,
        "state_dir": str(sessions / "s1" / "state"),
        "target_dir": str(sessions / "s1" / "session"),
        "claude_config_dir": str(sessions / "s1" / "config"),
        "user_home": str(sessions / "s1" / "home"),
        "token_ceiling": 1000,
        "held_out": (str(root / "tiers" / "v1"),),
        "extra_protected": (str(root / "run" / "run.json"),),
        "withheld": (str(root / "run" / "run.json"),),
        "shared_claude_temp": (str(root / "claude-temp"),),
        "session_temps": str(root / "temps"),
        "shared_temps": (str(root / "shared-temp"),),
        "harness_temps": str(root / "harness-temps"),
        # None left from before each user had its own parents: those are the subject of their
        # own rows, and the machine's own are not this table's.
        "earlier_temps": (),
        # And no user's own parents, for the same reason.
        "every_users_temps": (),
    }
    if layer:
        fields["os_layer_temp_dir"] = str(root / "temps" / "own")
        fields["spawns_with_canary"] = True
    else:
        fields["temp_dir"] = str(root / "temps" / "own")
    if profile in ("role", "baseline"):
        fields["sessions_root"] = str(sessions)
    if profile == "reviewer":
        fields["read_roots"] = (str(root / "review"),)
    return InstallRequest(**fields)  # type: ignore[arg-type]


def _installed(root: Path, profile: str, layer: bool) -> str:
    config: SessionConfig = build_config(_request(root, profile, layer), _installation(root))
    made = {
        # As the installer writes it: the fields only a compacting reviewer has are left out
        # when empty, so a session given neither option keeps its bytes.
        "config": json.loads(config_bytes(config)),
        "settings": render_settings(config, str(root / "config.json"), "0" * 64, REGISTRY),
        "os_layer": {
            platform: sandbox_policy(
                config,
                home=str(root / "run" / "sessions" / "s1" / "home"),
                temp_dir=str(root / "temps" / "own"),
                platform=platform,
            ).settings
            for platform in ("darwin", "linux")
        },
    }
    return json.dumps(made, sort_keys=True).replace(str(root), PLACEHOLDER)


@pytest.mark.parametrize(("profile", "layer"), sorted(BEFORE))
def test_a_session_given_neither_option_is_installed_byte_for_byte_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, profile: str, layer: bool
) -> None:
    # The survivor reaper is wanted on one platform only, and the series outbox's reason is worded
    # for the platform's mechanism: both held as on macOS, where the digests were taken, so the
    # row holds the same bytes on every host (each OS-layer profile is built for both platforms).
    monkeypatch.setattr(reaper_install, "wanted", lambda platform="": True)
    monkeypatch.setattr(sys, "platform", "darwin")
    made = _installed(_rig(tmp_path), profile, layer)
    assert PLACEHOLDER in made  # not vacuous: the rig's paths are what was installed
    assert hashlib.sha256(made.encode()).hexdigest() == BEFORE[profile, layer], made[:2000]
