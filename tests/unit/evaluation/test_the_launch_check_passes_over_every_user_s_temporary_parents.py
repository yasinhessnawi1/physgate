"""The launch check passes over every user's temporary parents, as every session is refused them.

Each user of the machine has its own two temporary parents (``/var/tmp/pgs-<uid>``,
``/var/tmp/pgh-<uid>``). Every measured session is refused every user's that is there, and the
two as they were named before each user had its own (``/var/tmp/pgs``, ``/var/tmp/pgh``), where
one is left. Those the check passes over, another user's as this user's own: one this user can
list and one it cannot alike, since a rule refuses both and no mode is relied on.

The check passes over only what a rule refuses, so the two are held together here: every
temporary place it passes over is refused to every session both ways, and nothing else beside
them is passed over. A name that is not exactly a stem, a hyphen and decimal digits is read like
any other place; a link at such a name is never followed, so what it names is still read.

The source half reads the repository in a store the harness makes beneath its own temporary
place. Where that place cannot be made, the source is named unread in a finding, and every other
finding is still printed: the check never ends in a traceback.

A stand-in home, store and source repository, as the launch check's own rows use, and stand-in
parents beneath the test's own directory.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_the_launch_check_names_what_a_measured_session_could_read import _check, _stand_in

from physgate.evaluation.launch_check import launch_findings
from physgate.hooks import paths
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.settings import InstallRequest, build_config, current_installation
from physgate.oslayer import harness_temp, session_temp
from physgate.oslayer.policy import sandbox_policy

NOT_ONE = ("pgs-12a", "pgs-", "pgsx-501", "pgh-12a", "pgh-", "pghx-501")


@pytest.fixture
def s(outside_tmp: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    monkeypatch.setattr("physgate.evaluation.launch_check.MACHINE_PLACES", ())
    base = Path(os.path.realpath(outside_tmp))
    # In place of /var/tmp, named before anything is made: walked as the machine's place is.
    var_tmp = base / "var-tmp"
    var_tmp.mkdir()
    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(var_tmp / "pgs"))
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(var_tmp / "pgh"))
    monkeypatch.setattr(harness_temp, "_OWN", {})
    stand_in = _stand_in(base)
    stand_in.var_tmp = var_tmp
    return stand_in


def _material(place: Path, name: str = "run.json") -> Path:
    left = place / "c0ffee0123"
    left.mkdir(parents=True)
    (left / name).write_text("{}\n")
    return left


def _found(s: SimpleNamespace) -> list[tuple[str, str]]:
    found = launch_findings(store=s.store, source=s.source, home=s.home, also=(s.var_tmp,))
    return [(f.kind, f.place) for f in found]


def test_this_user_s_own_parents_and_the_ones_as_named_before_are_passed_over(
    s: SimpleNamespace,
) -> None:
    me = os.getuid()
    for name in (f"pgs-{me}", f"pgh-{me}", "pgs", "pgh"):
        (s.var_tmp / name).mkdir(mode=0o700)
        _material(s.var_tmp / name)
    assert _found(s) == []


def test_another_user_s_parent_this_user_can_list_is_passed_over(
    s: SimpleNamespace,
) -> None:
    other = os.getuid() + 1
    _material(s.var_tmp / f"pgs-{other}", "raw.json")
    _material(s.var_tmp / f"pgh-{other}")
    assert _found(s) == []


def test_another_user_s_parent_this_user_cannot_list_is_passed_over(
    s: SimpleNamespace,
) -> None:
    # As another user's parent, mode 700 and not this user's, is to this user: not listable.
    other = os.getuid() + 1
    closed = s.var_tmp / f"pgh-{other}"
    _material(closed)
    closed.chmod(0)
    try:
        if os.access(closed, os.R_OK):
            pytest.skip("this user lists a folder of mode 0 (a superuser)")
        assert _found(s) == []
    finally:
        closed.chmod(0o700)


@pytest.mark.parametrize("name", NOT_ONE)
def test_a_name_that_is_not_exactly_one_is_read_like_any_other_place(
    s: SimpleNamespace, name: str
) -> None:
    left = _material(s.var_tmp / name)
    # One that is, beside it, is passed over all the same.
    _material(s.var_tmp / f"pgs-{os.getuid() + 1}")
    assert _found(s) == [("run_material_readable", str(left))]


@pytest.mark.parametrize("name", NOT_ONE)
def test_a_name_that_is_not_exactly_one_and_cannot_be_listed_is_not_established(
    s: SimpleNamespace, name: str
) -> None:
    closed = s.var_tmp / name
    _material(closed)
    closed.chmod(0)
    try:
        if os.access(closed, os.R_OK):
            pytest.skip("this user lists a folder of mode 0 (a superuser)")
        assert _found(s) == [("not_established", str(closed))]
    finally:
        closed.chmod(0o700)


def test_a_link_at_such_a_name_is_not_followed_so_what_it_names_is_still_read(
    s: SimpleNamespace,
) -> None:
    other = os.getuid() + 1
    elsewhere = s.var_tmp / "elsewhere"
    left = _material(elsewhere)
    (s.var_tmp / f"pgs-{other}").symlink_to(elsewhere)
    # And one that names the operator's home: the home is read all the same.
    (s.var_tmp / f"pgh-{other}").symlink_to(s.home)
    kept = _material(s.home / "old")
    assert sorted(_found(s)) == sorted(
        [("run_material_readable", str(left)), ("run_material_readable", str(kept))]
    )


def test_a_file_at_such_a_name_is_nothing_to_the_check(s: SimpleNamespace) -> None:
    (s.var_tmp / f"pgs-{os.getuid() + 1}").write_text("a file\n")
    assert _found(s) == []


def _session(s: SimpleNamespace, profile: str) -> tuple[SessionConfig, str]:
    base = s.home.parent
    sdir = base / "run" / "sessions" / "5a4b3c2d-a-session"
    reviewer = profile == "reviewer"
    worktree = base / "packet" / "worktree" if reviewer else base / "run" / "worktrees" / "s1"
    worktree.mkdir(parents=True, exist_ok=True)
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
        # An allowance that holds every parent: the rule refuses them all the same.
        fields["read_roots"] = (str(base / "packet"), str(s.var_tmp))
    else:
        fields["sessions_root"] = str(base / "run" / "sessions")
    config = build_config(InstallRequest.model_validate(fields), current_installation())
    return config, str(sdir / "home")


def _read_refused(path: Path, config: SessionConfig) -> bool:
    hook_input = HookInput.model_validate(
        {
            "session_id": "5a4b3c2d-a-session",
            "cwd": config.worktree,
            "hook_event_name": "PreToolUse",
            "tool_name": "Read",
            "tool_input": {"file_path": str(path)},
        }
    )
    return not paths.pre_tool_use(hook_input, config).allow


def test_what_the_check_passes_over_and_what_every_session_is_refused_are_the_same_places(
    s: SimpleNamespace,
) -> None:
    """The check passes over only what a rule refuses: what it does against each session's rules.

    Every directory beside the stems holds a run's record. The ones the check says nothing of
    are the ones it passes over; they are the ones every session is refused, on every layer, and
    no other.
    """
    me, other = os.getuid(), os.getuid() + 1
    ones = [f"pgs-{me}", f"pgh-{me}", "pgs", "pgh", f"pgs-{other}", f"pgh-{other}"]
    for name in ones:
        (s.var_tmp / name).mkdir(mode=0o700)
    for name in (*ones, *NOT_ONE, "elsewhere"):
        _material(s.var_tmp / name)
    (s.var_tmp / f"pgs-{other + 1}").symlink_to(s.var_tmp / "elsewhere")
    (s.var_tmp / f"pgh-{other + 1}").write_text("a file\n")
    every = {str(p) for p in s.var_tmp.iterdir() if p.is_dir() and not p.is_symlink()}
    closed = s.var_tmp / f"pgh-{other}"
    closed.chmod(0)
    try:
        if os.access(closed, os.R_OK):
            pytest.skip("this user lists a folder of mode 0 (a superuser)")
        said = {place for _kind, place in _found(s)}
        passed = {d for d in every if not any(p == d or p.startswith(d + "/") for p in said)}
        assert passed == {str(s.var_tmp / name) for name in ones}
        for profile in ("role", "baseline", "reviewer"):
            config, home = _session(s, profile)
            refused = {
                r.path
                for r in config.protected_roots
                if r.reads == "denied" and r.shell_writes == "denied"
            }
            named = {p for p in refused if os.path.dirname(p) == str(s.var_tmp)}
            assert named == passed, (profile, sorted(named ^ passed))
            for place in sorted(every):
                record = Path(place) / "c0ffee0123" / "run.json"
                assert _read_refused(record, config) == (place in passed), (profile, place)
            if profile == "reviewer":
                continue  # a reviewer has no shell, so no OS layer
            own = f"{session_temp.session_temps_root()}/0123456789"
            policy = sandbox_policy(config, home=home, temp_dir=own)
            filesystem = policy.settings["sandbox"]["filesystem"]
            # This user's own sessions' parent holds the session's own directory, the one
            # place there the layer lets it write: no write denial names the parent, as before,
            # and nothing else there is among the places it is let write.
            sessions = session_temp.session_temps_root()
            for direction, expected in (("denyRead", passed), ("denyWrite", passed - {sessions})):
                denied = {p for p in filesystem[direction] if os.path.dirname(p) == str(s.var_tmp)}
                assert denied == expected, (profile, direction, sorted(denied ^ expected))
            assert not [
                p for p in filesystem["allowWrite"] if p.startswith(f"{s.var_tmp}/") and p != own
            ], filesystem["allowWrite"]
    finally:
        closed.chmod(0o700)


def test_the_check_prints_its_findings_when_its_store_cannot_be_made(
    s: SimpleNamespace,
) -> None:
    left = _material(s.home / "old")
    # The harness's temporary place is open to others, so no store is made beneath it: as
    # before each user had its own, and at this user's own name now.
    for name in ("pgh", f"pgh-{os.getuid()}"):
        (s.var_tmp / name).mkdir()
        (s.var_tmp / name).chmod(0o755)
    try:
        code, lines = _check(s)
    except OSError as exc:
        pytest.fail(f"the check ended in a traceback and printed nothing: {exc}")
    assert code == 1, lines
    assert f"finding: run_material_readable: {left}: it holds run.json" in lines, lines
    # Both reads that need a store: the branch's tree, and the objects no reference reaches.
    unread = [line for line in lines if line.startswith("finding: source_unreadable: ")]
    assert len(unread) == 2, lines
    assert all("the harness could not read it in a store of its own" in u for u in unread), lines
    assert all(f"pgh-{os.getuid()}" in u for u in unread), lines
    assert lines[-1] == f"launch check: {len(lines) - 1} finding(s)", lines
