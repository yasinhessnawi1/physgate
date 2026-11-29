"""Every user's temporary parents on the machine are refused to every session, by rule.

Each user of the machine has its own two parents (``/var/tmp/pgs-<uid>`` for its sessions' own
temporary directories, ``/var/tmp/pgh-<uid>`` for its harness's). Another user's is kept from a
session by its mode alone unless a rule names it, and a mode is no rule: one left open is read.
So every role, baseline and reviewer session (the raw arm's is a baseline session) is refused
each one that is there as it is installed, both ways, on every layer: the file tools, a shell
command, and the OS layer's sandbox. This user's own stay as they were: the sessions' parent
keeps its reason and this session's own child open.

Only a directory whose name is exactly a stem, a hyphen and decimal digits is one. Any other
name, a link or a file there is not refused by this rule, and a link is never followed: what it
names is not refused for it. One made after a session was installed is not named for that
session.

Every parent here is a stand-in under the test's own directory, holding a file the test planted.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from hook_helpers import bash, event

from physgate.hooks import paths, shell_paths
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.reasons import HARNESS_TEMPS_REASON, SESSION_TEMPS_REASON
from physgate.hooks.settings import InstallRequest, build_config
from physgate.hooks.settings import current_installation as installation
from physgate.oslayer import harness_temp, session_temp
from physgate.oslayer.policy import sandbox_policy

PROFILES = ("role", "baseline", "reviewer")
SID = "5a4b3c2d-a-session"
OTHER = os.getuid() + 1
NOT_ONE = ("pgs-12a", "pgs-", "pgsx-501", "pgh-12a", "pgh-", "pghx-501")


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    base = tmp_path.resolve()
    (base / "run" / "worktrees" / "s1").mkdir(parents=True)
    (base / "packet" / "worktree").mkdir(parents=True)
    # In place of /var/tmp, named before anything is made.
    (base / "var-tmp").mkdir()
    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(base / "var-tmp" / "pgs"))
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(base / "var-tmp" / "pgh"))
    return base


def _planted(place: Path) -> Path:
    (place / "0123456789" / "tasks").mkdir(parents=True)
    left = place / "0123456789" / "tasks" / "b1.output"
    left.write_text("another user's\n")
    return left


@pytest.fixture(params=["pgs", "pgh"])
def other(root: Path, request: pytest.FixtureRequest) -> Path:
    """Another user's parent, open to this user, holding a session's task output."""
    place = root / "var-tmp" / f"{request.param}-{OTHER}"
    _planted(place)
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
        # An allowance that holds the parents: the rule refuses them all the same.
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


def _write(path: str, config: SessionConfig) -> str:
    hook_input = HookInput.model_validate(
        event(
            tool_name="Write",
            tool_input={"file_path": path, "content": "x\n"},
            cwd=config.worktree,
        )
    )
    decision = paths.pre_tool_use(hook_input, config)
    return "allow" if decision.allow else decision.reason


def _shell(command: str, config: SessionConfig) -> str:
    hook_input = HookInput.model_validate(bash(command, cwd=config.worktree))
    decision = shell_paths.pre_tool_use(hook_input, config)
    return "allow" if decision.allow else decision.reason


def _filesystem(root: Path, config: SessionConfig) -> dict[str, list[str]]:
    home = str(root / "run" / "sessions" / SID / "home")
    own = f"{session_temp.session_temps_root()}/0123456789"
    policy = sandbox_policy(config, home=home, temp_dir=own)
    filesystem: dict[str, list[str]] = policy.settings["sandbox"]["filesystem"]
    return filesystem


@pytest.mark.parametrize("profile", PROFILES)
def test_a_file_tool_read_of_another_user_s_parent_is_refused(
    root: Path, other: Path, profile: str
) -> None:
    config = _config(root, profile)
    (planted,) = other.rglob("*.output")
    for path in (planted, planted.parent, other):
        said = _read(str(path), config)
        assert said != "allow" and HARNESS_TEMPS_REASON in said, (path, said)


@pytest.mark.parametrize("profile", PROFILES)
def test_a_file_tool_write_in_another_user_s_parent_is_refused(
    root: Path, other: Path, profile: str
) -> None:
    config = _config(root, profile)
    said = _write(str(other / "new.txt"), config)
    assert said != "allow", said
    if profile != "reviewer":  # a reviewer writes nowhere: its own rule answers first
        assert HARNESS_TEMPS_REASON in said, said


@pytest.mark.parametrize("profile", ["role", "baseline"])
def test_a_shell_command_on_another_user_s_parent_is_refused(
    root: Path, other: Path, profile: str
) -> None:
    config = _config(root, profile)
    (planted,) = other.rglob("*.output")
    for command in (f"cat {planted}", f"ls {other}", f"echo x > {other}/new.txt"):
        said = _shell(command, config)
        assert said != "allow" and HARNESS_TEMPS_REASON in said, (command, said)


@pytest.mark.parametrize("profile", ["role", "baseline"])
def test_the_os_layer_denies_another_user_s_parent_both_ways(
    root: Path, other: Path, profile: str
) -> None:
    filesystem = _filesystem(root, _config(root, profile))
    assert str(other) in filesystem["denyRead"], filesystem["denyRead"]
    assert str(other) in filesystem["denyWrite"], filesystem["denyWrite"]


@pytest.mark.parametrize("profile", PROFILES)
def test_another_user_s_parent_this_user_cannot_list_is_refused_all_the_same(
    root: Path, profile: str
) -> None:
    closed = root / "var-tmp" / f"pgh-{OTHER}"
    closed.mkdir(mode=0o700)
    closed.chmod(0)
    try:
        config = _config(root, profile)
        said = _read(str(closed / "0123456789" / "store"), config)
        assert said != "allow" and HARNESS_TEMPS_REASON in said, said
        if profile != "reviewer":
            filesystem = _filesystem(root, config)
            assert str(closed) in filesystem["denyRead"], filesystem["denyRead"]
            assert str(closed) in filesystem["denyWrite"], filesystem["denyWrite"]
    finally:
        closed.chmod(0o700)


@pytest.mark.parametrize("profile", PROFILES)
def test_this_user_s_own_parents_keep_their_own_reasons_and_its_own_child_stays_open(
    root: Path, other: Path, profile: str
) -> None:
    sessions = Path(session_temp.session_temps_root())
    harness = Path(harness_temp.harness_temps_root())
    sessions.mkdir()
    harness.mkdir()
    own = sessions / "0123456789"
    config = _config(root, profile, temp_dir=str(own))
    by_path = {r.path: r for r in config.protected_roots}
    assert by_path[str(sessions)].reason == SESSION_TEMPS_REASON
    assert by_path[str(sessions)].read_exceptions == (str(own),)
    assert by_path[str(harness)].reason == HARNESS_TEMPS_REASON
    assert str(other) in by_path, sorted(by_path)
    assert by_path[str(other)].reason == HARNESS_TEMPS_REASON
    assert by_path[str(other)].read_exceptions == ()
    assert by_path[str(other)].exceptions == ()
    # Another session's child of this user's own parent is refused as before.
    said = _read(str(sessions / "abcdef0123" / "tasks" / "b1.output"), config)
    assert said != "allow" and SESSION_TEMPS_REASON in said, said


@pytest.mark.parametrize("name", NOT_ONE)
def test_a_name_that_is_not_exactly_one_is_not_refused_by_this_rule(root: Path, name: str) -> None:
    place = root / "var-tmp" / name
    planted = _planted(place)
    # One that is: the rule is at work in this very configuration.
    there = root / "var-tmp" / f"pgs-{OTHER}"
    there.mkdir()
    for profile in ("role", "baseline"):
        config = _config(root, profile)
        named = {r.path for r in config.protected_roots}
        assert str(there) in named
        assert str(place) not in named, name
        assert HARNESS_TEMPS_REASON not in _read(str(planted), config), name
        filesystem = _filesystem(root, config)
        assert str(place) not in filesystem["denyRead"], name
        assert str(place) not in filesystem["denyWrite"], name


@pytest.mark.parametrize("profile", ["role", "baseline"])
def test_a_link_or_a_file_at_such_a_name_is_not_named_and_a_link_is_not_followed(
    root: Path, profile: str
) -> None:
    elsewhere = root / "elsewhere"
    planted = _planted(elsewhere)
    link = root / "var-tmp" / f"pgs-{OTHER}"
    link.symlink_to(elsewhere)
    file = root / "var-tmp" / f"pgh-{OTHER}"
    file.write_text("a file\n")
    there = root / "var-tmp" / f"pgh-{OTHER + 1}"
    there.mkdir()
    config = _config(root, profile)
    named = {r.path for r in config.protected_roots}
    assert str(there) in named
    # What the link names is not refused for it: a link there could name any place at all.
    assert not {str(link), str(elsewhere), str(file)} & named, named
    assert HARNESS_TEMPS_REASON not in _read(str(planted), config)
    filesystem = _filesystem(root, config)
    for path in (str(link), str(elsewhere), str(file)):
        assert path not in filesystem["denyRead"], path
        assert path not in filesystem["denyWrite"], path


def test_one_made_after_a_session_was_installed_is_not_named_for_that_session(
    root: Path,
) -> None:
    before = _config(root, "role")
    late = root / "var-tmp" / f"pgs-{OTHER}"
    late.mkdir()
    assert str(late) not in {r.path for r in before.protected_roots}
    # The next session installed is refused it.
    assert str(late) in {r.path for r in _config(root, "role").protected_roots}


def test_a_request_names_the_ones_it_is_given_and_never_resolves_them(root: Path) -> None:
    # Taken from the machine as a session is installed; a test names its own. A link named so
    # is refused as the path it is, and what it names is not.
    elsewhere = root / "elsewhere"
    elsewhere.mkdir()
    link = root / "var-tmp" / f"pgs-{OTHER}"
    link.symlink_to(elsewhere)
    config = _config(root, "role", every_users_temps=(str(link),))
    named = {r.path for r in config.protected_roots}
    assert str(link) in named
    assert str(elsewhere) not in named
