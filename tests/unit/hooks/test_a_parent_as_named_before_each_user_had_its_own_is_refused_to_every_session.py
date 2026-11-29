"""A temporary parent as named before each user had its own is refused to every session, if left.

The sessions' own temporary directories and the harness's were kept beneath ``/var/tmp/pgs`` and
``/var/tmp/pgh`` before each user of the machine had a parent of its own. One left on the machine
may still hold an earlier session's task output or an earlier process's store, and it is the
operator's own folder, so his sessions could read it. Every role, baseline and reviewer session
is refused it both ways, on every layer, as the harness's own place is: the file tools, a shell
command, and the OS layer's sandbox. One that is not there is not named. A request that names
one as its own sessions' parent keeps it as that, with its own child open.

Every parent here is a stand-in under the test's own directory, holding a file the test planted.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from hook_helpers import bash, event

from physgate.hooks import paths, settings, shell_paths
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.reasons import HARNESS_TEMPS_REASON, SESSION_TEMPS_REASON
from physgate.hooks.settings import InstallRequest, build_config
from physgate.hooks.settings import current_installation as installation
from physgate.oslayer.policy import sandbox_policy
from physgate.oslayer.session_temp import session_temps_root

PROFILES = ("role", "baseline", "reviewer")
SID = "5a4b3c2d-a-session"
OWN_TEMP = f"{session_temps_root()}/0123456789"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    base = tmp_path.resolve()
    (base / "run" / "worktrees" / "s1").mkdir(parents=True)
    (base / "packet" / "worktree").mkdir(parents=True)
    return base


@pytest.fixture
def left(root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A stand-in for a parent as named before, holding an earlier session's task output."""
    place = root / "var-tmp" / "pgs"
    (place / "0123456789" / "tasks").mkdir(parents=True)
    (place / "0123456789" / "tasks" / "b1.output").write_text("an earlier session's\n")
    monkeypatch.setattr(settings, "earlier_parents", lambda: (str(place),), raising=False)
    return place


def _fields(root: Path, profile: str, **extra: object) -> dict[str, object]:
    sdir = root / "run" / "sessions" / SID
    reviewer = profile == "reviewer"
    worktree = root / "packet" / "worktree" if reviewer else root / "run" / "worktrees" / "s1"
    fields: dict[str, object] = {
        "profile": profile,
        "role": "electrical" if profile == "role" else None,
        "worktree": str(worktree),
        "own_branch": None,
        "store_root": None,
        "state_dir": str(sdir / "state"),
        "target_dir": str(sdir / "session"),
        "claude_config_dir": str(sdir / "config"),
        "user_home": str(sdir / "home"),
        "token_ceiling": 1000,
    }
    if reviewer:
        # An allowance that holds the parent: the rule refuses it all the same.
        fields["read_roots"] = (str(root / "packet"), str(root / "var-tmp"))
    else:
        fields["sessions_root"] = str(root / "run" / "sessions")
    fields.update(extra)
    return fields


def _config(root: Path, profile: str, **extra: object) -> SessionConfig:
    request = InstallRequest.model_validate(_fields(root, profile, **extra))
    return build_config(request, installation())


def _read(path: str, config: SessionConfig) -> str:
    hook_input = HookInput.model_validate(
        event(tool_name="Read", tool_input={"file_path": path}, cwd=config.worktree)
    )
    decision = paths.pre_tool_use(hook_input, config)
    return "allow" if decision.allow else decision.reason


def _shell(command: str, config: SessionConfig) -> str:
    hook_input = HookInput.model_validate(bash(command, cwd=config.worktree))
    decision = shell_paths.pre_tool_use(hook_input, config)
    return "allow" if decision.allow else decision.reason


@pytest.mark.parametrize("profile", PROFILES)
def test_a_file_tool_read_of_a_parent_as_named_before_is_refused(
    root: Path, left: Path, profile: str
) -> None:
    config = _config(root, profile)
    (planted,) = left.rglob("*.output")
    for path in (planted, planted.parent, left):
        said = _read(str(path), config)
        assert said != "allow" and HARNESS_TEMPS_REASON in said, (path, said)


@pytest.mark.parametrize("profile", ["role", "baseline"])
def test_a_shell_command_on_a_parent_as_named_before_is_refused(
    root: Path, left: Path, profile: str
) -> None:
    config = _config(root, profile)
    (planted,) = left.rglob("*.output")
    for command in (f"cat {planted}", f"ls {left}", f"echo x > {left}/new.txt"):
        said = _shell(command, config)
        assert said != "allow" and HARNESS_TEMPS_REASON in said, (command, said)


@pytest.mark.parametrize("profile", ["role", "baseline"])
def test_the_os_layer_denies_a_parent_as_named_before_both_ways(
    root: Path, left: Path, profile: str
) -> None:
    config = _config(root, profile)
    home = str(root / "run" / "sessions" / SID / "home")
    filesystem = sandbox_policy(config, home=home, temp_dir=OWN_TEMP).settings["sandbox"][
        "filesystem"
    ]
    real = os.path.realpath(left)
    assert real in filesystem["denyRead"], filesystem["denyRead"]
    assert real in filesystem["denyWrite"], filesystem["denyWrite"]


def test_a_parent_as_named_before_that_is_not_there_is_not_named(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.oslayer import harness_temp, session_temp

    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(root / "var-tmp" / "pgs"))
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(root / "var-tmp" / "pgh"))
    (root / "var-tmp" / "pgh").mkdir(parents=True)
    config = _config(root, "role")
    named = {r.path for r in config.protected_roots}
    assert os.path.realpath(root / "var-tmp" / "pgh") in named
    assert os.path.realpath(root / "var-tmp" / "pgs") not in named


def test_a_request_that_names_it_as_its_own_sessions_parent_keeps_its_own_child_open(
    root: Path, left: Path
) -> None:
    own = left / "0123456789"
    config = _config(root, "role", session_temps=str(left), temp_dir=str(own))
    (held,) = [r for r in config.protected_roots if r.path == os.path.realpath(left)]
    assert held.reason == SESSION_TEMPS_REASON
    assert held.read_exceptions == (str(own),)
