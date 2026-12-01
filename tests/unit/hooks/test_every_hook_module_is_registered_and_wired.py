"""A hook that exists but is never wired passes every other test and guards nothing.

So the package is walked: every module defining a ``HOOK`` must be in the
registry, and every registered hook must appear in the generated settings for
each event it handles: for a role session every hook but those wired for one
other profile alone, and each of those for that profile and no other.
"""

from __future__ import annotations

import importlib
import json
import pkgutil
import shlex
from pathlib import Path
from types import SimpleNamespace
from typing import get_args

import pytest
from researcher_rows import researcher_request

import physgate.hooks
from physgate.hooks.config import Profile
from physgate.hooks.registry import REGISTRY
from physgate.hooks.settings import PROFILE_HOOKS, InstallRequest, install, wired_hooks
from physgate.oslayer.session_temp import session_temps_root


def _hook_modules() -> dict[str, str]:
    found = {}
    for info in pkgutil.iter_modules(physgate.hooks.__path__, "physgate.hooks."):
        if info.name.endswith("__main__"):
            continue
        module = importlib.import_module(info.name)
        spec = getattr(module, "HOOK", None)
        if spec is not None:
            found[spec.name] = info.name
    return found


def test_every_module_defining_a_hook_is_registered() -> None:
    found = _hook_modules()
    assert found, "the walk found no hook modules at all"
    assert set(found) == set(REGISTRY)


def test_every_registered_hook_is_named_in_the_settings_for_each_of_its_events(
    tmp_path: Path,
) -> None:
    (tmp_path / "w").mkdir()
    done = install(
        InstallRequest(
            profile="role",
            role="control",
            worktree=str(tmp_path / "w"),
            own_branch=None,
            store_root=None,
            state_dir=str(tmp_path / "state"),
            target_dir=str(tmp_path / "session"),
            claude_config_dir=str(tmp_path / "cfg"),
            user_home=str(tmp_path / "home"),
            token_ceiling=1000,
            sessions_root=str(tmp_path / "sessions"),
            temp_dir=f"{session_temps_root()}/0123456789",
        ),
        REGISTRY,
    )
    wired = _wired(done.settings_path)
    assert REGISTRY
    # The hooks of one profile alone: the web hook, which only a researcher has a call for.
    assert PROFILE_HOOKS == {"web": ("researcher",)}
    for name, spec in REGISTRY.items():
        for event in spec.handlers:
            if name in PROFILE_HOOKS:
                assert name not in wired.get(event, set()), f"{name} is wired for a role"
                continue
            assert name in wired.get(event, set()), f"{name} is not wired for {event}"


def _wired(settings_path: Path) -> dict[str, set[str]]:
    settings = json.loads(settings_path.read_text())
    wired: dict[str, set[str]] = {}
    for event, groups in settings["hooks"].items():
        argv = shlex.split(groups[0]["hooks"][0]["command"])
        wired[event] = set(argv[argv.index("--hooks") + 1].split(","))
    return wired


def test_every_registered_hook_is_wired_for_a_researcher_s_session(tmp_path: Path) -> None:
    done = install(researcher_request(tmp_path), REGISTRY)
    wired = _wired(done.settings_path)
    for name, spec in REGISTRY.items():
        for event in spec.handlers:
            assert name in wired.get(event, set()), f"{name} is not wired for {event}"


@pytest.mark.parametrize("profile", [p for p in get_args(Profile) if p != "researcher"])
@pytest.mark.parametrize("hooks", ["on", "off"])
def test_a_hook_of_one_profile_alone_is_wired_for_no_other(profile: str, hooks: str) -> None:
    asked = SimpleNamespace(profile=profile, hooks=hooks)
    wired = wired_hooks(asked, REGISTRY)  # type: ignore[arg-type]
    for name, profiles in PROFILE_HOOKS.items():
        assert profile not in profiles
        assert name not in wired, f"{name} is wired for a {profile} session"
