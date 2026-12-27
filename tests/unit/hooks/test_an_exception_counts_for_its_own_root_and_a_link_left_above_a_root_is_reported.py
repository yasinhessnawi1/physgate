"""What the sentinel's record says of how it was made, and the two checks that rest on it.

A place inside one protected folder where writing is allowed is that folder's alone: another
protected folder that lies in it is watched, put back and logged. A folder above a protected one
that is moved, with a link to it left in its place, leaves every file as it was, so the link is
reported by itself. A session whose record was made before either goes on as it began.
"""

from __future__ import annotations

import inspect
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from hook_helpers import SESSION, bash, make_store

from physgate.hooks import sentinel
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.exceptions import HookError, RecordFormError
from physgate.hooks.settings import InstallRequest, build_config, worktree_identity
from physgate.hooks.settings import current_installation as installation
from physgate.hooks.state import LOG_NAME

FILES = {
    "tiers/version/task.json": "{}\n",
    "tiers/work/worktree/.claude/settings.json": "{}\n",
    "tiers/work/worktree/src/physgate/gate/check.py": "CHECK = True\n",
    "tiers/work/worktree/knowledge/motor.md": "torque\n",
    "tiers/work/worktree/knowledge/staging/new.md": "a candidate\n",
    "tiers/work/home/.config/git/config": "[user]\n",
}
WORK = "tiers/work"
WORKTREE = f"{WORK}/worktree"
SETTINGS = f"{WORKTREE}/.claude/settings.json"
GATE = f"{WORKTREE}/src/physgate/gate/check.py"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for rel, content in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    make_store(tmp_path / "store")
    return tmp_path


def _config(root: Path, **more: Any) -> SessionConfig:  # noqa: ANN401 - the request's own fields
    """A session that works in the one place it may write of a folder protected whole."""
    around: dict[str, Any] = {
        "extra_protected": (str(root / "tiers"),),
        "extra_protected_exceptions": (str(root / WORK),),
    }
    config = build_config(
        InstallRequest(
            profile="role",
            role="electrical",
            worktree=str(root / WORKTREE),
            own_branch=None,
            store_root=str(root / "store"),
            state_dir=str(root / WORK / "state"),
            target_dir=str(root / WORK / "session"),
            claude_config_dir=str(root / WORK / "cfg"),
            user_home=str(root / WORK / "home"),
            token_ceiling=1000,
            **(around | more),
        ),
        installation(),
    )
    here = worktree_identity(str(root / WORKTREE))
    return config.model_copy(update={"worktree_identity": here})


def _alone(root: Path) -> SessionConfig:
    """The same session with nothing protected around it."""
    return _config(root, extra_protected=(), extra_protected_exceptions=())


def _check(root: Path, config: SessionConfig, name: str = "PostToolUse") -> str:
    hook_input = HookInput.model_validate(
        bash("x", cwd=str(root / WORKTREE)) | {"hook_event_name": name}
    )
    decision = sentinel.check(hook_input, config)
    return "allow" if decision.allow else decision.reason


def _sentinel_dir(root: Path, config: SessionConfig) -> Path:
    assert Path(config.state_dir).is_relative_to(root)
    return Path(config.state_dir) / "sessions" / SESSION / "sentinel"


def _record(root: Path, config: SessionConfig) -> Path:
    return _sentinel_dir(root, config) / "baseline.json"


def _decisions(config: SessionConfig) -> list[tuple[str, list[str]]]:
    path = Path(config.state_dir) / LOG_NAME
    lines = path.read_text().splitlines() if path.exists() else []
    return [(e["decision"], e["paths"]) for e in map(json.loads, lines)]


def _quarantined(root: Path, config: SessionConfig) -> list[Path]:
    place = _sentinel_dir(root, config) / "quarantine"
    return sorted(place.iterdir()) if place.exists() else []


def _moved_behind_a_link(folder: Path, to: Path) -> None:
    folder.rename(to)
    folder.symlink_to(to)


# An exception is its own root's.


def test_a_protected_folder_in_another_one_s_exception_is_put_back_and_logged(root: Path) -> None:
    config = _config(root)
    assert _check(root, config, "SessionStart") == "allow"
    settings, planted = root / SETTINGS, (root / SETTINGS).with_name("planted.json")
    settings.write_text('{"disableAllHooks": true}\n')
    planted.write_text("{}\n")
    told = _check(root, config)
    assert "were put back" in told and str(settings) in told
    assert settings.read_text() == "{}\n"
    assert not planted.exists() and len(_quarantined(root, config)) == 1
    ((decision, paths),) = _decisions(config)
    assert decision == "put back" and {str(settings), str(planted)} <= set(paths)
    assert _check(root, config) == "allow"


def test_a_protected_place_in_the_session_s_home_there_is_put_back_too(root: Path) -> None:
    # Outside the worktree, where each root is put back from a folder of its own.
    config = _config(root)
    assert _check(root, config, "SessionStart") == "allow"
    git = root / WORK / "home" / ".config" / "git" / "config"
    git.write_text("[alias]\n")
    assert "were put back" in _check(root, config)
    assert git.read_text() == "[user]\n"
    assert _check(root, config) == "allow"


def test_each_root_is_compared_with_its_own_entries_alone(root: Path) -> None:
    # What lies in the outer folder's exception is not missing from the outer folder.
    config = _config(root)
    before = {p: p.lstat().st_ino for p in (root / WORKTREE).rglob("*")}
    for name in ("SessionStart", "PreToolUse", "PostToolUse", "Stop", "SessionEnd"):
        assert _check(root, config, name) == "allow", name
    assert {p: p.lstat().st_ino for p in (root / WORKTREE).rglob("*")} == before
    # Nor once the outer folder does have something to put back.
    (root / "tiers" / "version" / "task.json").write_text("forged\n")
    assert "were put back" in _check(root, config)
    assert {p: p.lstat().st_ino for p in (root / WORKTREE).rglob("*")} == before
    assert _decisions(config) == [("put back", [str(root / "tiers" / "version" / "task.json")])]


def test_the_outer_folder_and_its_exception_are_as_before(root: Path) -> None:
    config = _config(root)
    assert _check(root, config, "SessionStart") == "allow"
    own = [
        root / WORK / "notes.txt",
        root / WORKTREE / "driver.py",
        root / WORKTREE / "knowledge" / "staging" / "second.md",
    ]
    for path in own:
        path.write_text("the session's own\n")
    assert _check(root, config) == "allow"
    task = root / "tiers" / "version" / "task.json"
    task.write_text("forged\n")
    assert "were put back" in _check(root, config)
    assert task.read_text() == "{}\n"
    assert all(path.read_text() == "the session's own\n" for path in own)
    assert _quarantined(root, config) == []


# A folder above a root, moved, with a link left in its place.

ABOVE = {
    "in the worktree": f"{WORKTREE}/src/physgate",
    "higher in the worktree": f"{WORKTREE}/src",
    "in the session's home": f"{WORK}/home/.config",
    "the session's home itself": f"{WORK}/home",
    "above the worktree": WORK,
    "above everything": "tiers",
}


@pytest.mark.parametrize("above", ABOVE.values(), ids=ABOVE)
def test_a_folder_moved_with_a_link_left_in_its_place_is_reported_at_once(
    root: Path, above: str
) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    _moved_behind_a_link(root / above, root / "moved")
    told = _check(root, config)
    assert told != "allow"
    assert told == sentinel.MOVED_BEHIND_A_LINK.format(paths=root / above)
    assert _decisions(config) == [("anchor not held", [str(root / above)])]
    assert "anchor not held" in sentinel.HALTING
    # To the session's end, whatever is done about it after.
    (root / above).unlink()
    (root / "moved").rename(root / above)
    assert _check(root, config) == told
    assert (root / GATE).read_text() == "CHECK = True\n" and _quarantined(root, config) == []


def test_a_change_made_with_the_move_is_put_back_and_on_record_beside_it(root: Path) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    _moved_behind_a_link(root / WORK / "home", root / "moved")
    (root / SETTINGS).write_text("forged\n")
    assert "a link now stands above it" in _check(root, config)
    assert (root / SETTINGS).read_text() == "{}\n"
    assert _decisions(config) == [
        ("put back", [str(root / SETTINGS)]),
        ("anchor not held", [str(root / WORK / "home")]),
    ]


def test_a_file_changed_behind_the_link_hides_nothing(root: Path) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    above, settings = root / WORKTREE / "src" / "physgate", root / SETTINGS
    _moved_behind_a_link(above, root / "moved")
    (root / GATE).write_text("CHECK = False\n")
    settings.write_text("forged\n")
    told = sentinel.MOVED_BEHIND_A_LINK.format(paths=above)
    try:
        said = _check(root, config)
    except OSError as error:
        pytest.fail(f"the link is not named: {error}")
    assert said == told
    assert settings.read_text() == "{}\n"
    assert _decisions(config) == [
        ("put back", [str(settings)]),
        ("unrestorable", [str(root / GATE)]),
        ("anchor not held", [str(above)]),
    ]
    above.unlink()
    (root / "moved").rename(above)
    assert _check(root, config) == told


def _after_a_check(root: Path, config: SessionConfig, name: str = "PostToolUse") -> str:
    """What the check answers, or that it failed: a refusal in words is what is asked for here."""
    try:
        return _check(root, config, name)
    except (OSError, RecursionError) as error:
        return f"failed: {type(error).__name__}"


NODE = "store/nodes/electrical.motor.json"


def _everything_else_changed(root: Path) -> None:
    journal, node = root / "store" / "journal.jsonl", root / NODE
    kept = journal.read_bytes()
    journal.write_bytes(b"#" + kept[1:])
    node.write_text(node.read_text().replace("motor", "rotor"))


ENDS = ("a link and a file that is not put back", "a way that cannot be held", "a link alone")


def _the_way_changed(root: Path, how: str) -> None:
    if how == "a way that cannot be held":
        # Other bytes behind it, so that nothing is taken for the folder that was there.
        (root / "elsewhere" / "git").mkdir(parents=True)
        above = root / WORK / "home" / ".config"
        above.rename(root / "moved")
        above.symlink_to(root / "elsewhere")
        return
    _moved_behind_a_link(root / WORKTREE / "src" / "physgate", root / "moved")
    if how == "a link and a file that is not put back":
        (root / GATE).write_text("CHECK = False\n")


@pytest.mark.parametrize("how", ENDS)
def test_a_session_that_ends_on_its_way_has_every_other_change_on_record(
    root: Path, how: str
) -> None:
    # It is refused to its end, so nothing would look at the rest again.
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    _the_way_changed(root, how)
    _everything_else_changed(root)
    told = _after_a_check(root, config)
    assert not told.startswith("failed") and told != "allow"
    decisions = [decision for decision, _ in _decisions(config)]
    assert {"anchor not held", "journal changed", "node mismatch"} <= set(decisions)
    assert decisions.index("anchor not held") < decisions.index("journal changed")
    link = f"{WORK}/home/.config" if how == ENDS[1] else f"{WORKTREE}/src/physgate"
    assert str(root / link) in dict(_decisions(config))["anchor not held"]
    assert _check(root, config) == told
    assert [decision for decision, _ in _decisions(config)] == decisions


def test_a_put_back_that_failed_without_a_name_is_on_record_beside_the_link(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    _moved_behind_a_link(root / WORKTREE / "src" / "physgate", root / "moved")

    def fails(*_: object) -> tuple[list[str], list[str], None, OSError]:
        return [], [], None, PermissionError(13, "Permission denied")

    monkeypatch.setattr(sentinel, "_revert_held", fails)
    assert "a link now stands above it" in _after_a_check(root, config)
    assert [d for d, _ in _decisions(config)] == ["unrestorable", "anchor not held"]


@pytest.mark.parametrize("journal_too", [False, True])
def test_the_link_is_named_where_a_file_was_not_put_back_and_nothing_raised(
    root: Path, monkeypatch: pytest.MonkeyPatch, journal_too: bool
) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    above = root / WORKTREE / "src" / "physgate"
    _moved_behind_a_link(above, root / "moved")
    if journal_too:
        _everything_else_changed(root)

    def leaves(*_: object) -> tuple[list[str], list[str], None, None]:
        return [], [str(root / GATE)], None, None

    monkeypatch.setattr(sentinel, "_revert_held", leaves)
    told = _after_a_check(root, config)
    assert "a link now stands above it" in told and str(above) in told
    assert json.loads(_record(root, config).read_text())["halted"] == told
    assert _decisions(config)[0] == ("unrestorable", [str(root / GATE)])


@pytest.mark.parametrize("how", ENDS)
def test_a_node_file_is_built_again_from_its_journal_though_the_session_ends(
    root: Path, how: str
) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    kept = (root / NODE).read_bytes()
    _the_way_changed(root, how)
    (root / NODE).write_text("forged\n")
    assert not _after_a_check(root, config).startswith("failed")
    assert (root / NODE).read_bytes() == kept
    assert ("node mismatch", [str(root / NODE)]) in _decisions(config)


def test_one_check_that_fails_keeps_no_other_from_the_record_of_a_session_that_ends(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    _moved_behind_a_link(root / WORKTREE / "src" / "physgate", root / "moved")
    kept = (root / NODE).read_bytes()
    (root / NODE).write_text("forged\n")
    forged = (root / NODE).read_bytes()

    def fails(*_: object) -> None:
        raise PermissionError(13, "Permission denied")

    with monkeypatch.context() as patched:
        patched.setattr(sentinel, "_check_journals", fails)
        with pytest.raises(PermissionError):
            _check(root, config)
    assert [d for d, _ in _decisions(config)] == ["anchor not held", "node mismatch"]
    # A journal that could not be read is none to build a node file from.
    assert (root / NODE).read_bytes() == forged != kept
    assert "a link now stands above it" in _after_a_check(root, config)


def test_a_second_name_for_a_withheld_file_is_still_told_first_where_a_link_ends_the_session(
    root: Path,
) -> None:
    withheld = root / "answers"
    withheld.mkdir()
    (withheld / "key.json").write_text("{}\n")
    config = _config(
        root, extra_protected=(), extra_protected_exceptions=(), answer_keys=(str(withheld),)
    )
    assert _check(root, config, "SessionStart") == "allow"
    _moved_behind_a_link(root / WORKTREE / "src", root / "moved")
    os.link(withheld / "key.json", root / "second.json")
    told = _after_a_check(root, config, "SessionEnd")
    # A reader of the record knows that halt by how it begins.
    assert told.startswith(sentinel.LINKED.split("{paths}", maxsplit=1)[0])
    assert "a link now stands above it" in told
    assert json.loads(_record(root, config).read_text())["halted"] == told
    assert [d for d, _ in _decisions(config)] == ["anchor not held", "withheld"]


def _behind_a_very_long_name(root: Path) -> Path:
    """The folder above the gate, moved behind a link whose name has some 380 parts."""
    above = root / WORKTREE / "src" / "physgate"
    above.rename(root / "moved")
    above.symlink_to("../../../../moved" + "/." * 380)
    assert (above / "gate" / "check.py").read_text() == "CHECK = True\n"
    return above


@pytest.fixture
def few_calls_deep() -> Iterator[None]:
    """Calls may go 250 deeper than here, not a thousand.

    A link's name may hold some 2000 parts on Linux and 500 on macOS. With this, one call for each
    part fails on both.
    """
    was = sys.getrecursionlimit()
    sys.setrecursionlimit(len(inspect.stack(0)) + 250)
    try:
        yield
    finally:
        sys.setrecursionlimit(was)


@pytest.mark.usefixtures("few_calls_deep")
def test_a_link_with_a_very_long_name_is_reported_and_so_is_what_changed_with_it(
    root: Path,
) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    above, settings = _behind_a_very_long_name(root), root / SETTINGS
    (root / GATE).write_text("CHECK = False\n")
    settings.write_text("forged\n")
    told = _after_a_check(root, config)
    assert "a link now stands above it" in told and str(above) in told
    assert settings.read_text() == "{}\n"
    found = dict(_decisions(config))
    assert found["put back"] == [str(settings)]
    assert found["unrestorable"] == [str(root / GATE)]
    assert str(above) in found["anchor not held"]
    assert _check(root, config) == told


@pytest.mark.usefixtures("few_calls_deep")
def test_a_link_with_a_very_long_name_from_the_start_refuses_nothing(root: Path) -> None:
    _behind_a_very_long_name(root)
    config = _alone(root)
    for name in ("SessionStart", "PostToolUse", "SessionEnd"):
        assert _after_a_check(root, config, name) == "allow", name
    assert _decisions(config) == []


@pytest.mark.parametrize("behind", [True, False], ids=["a file behind it too", "no file behind it"])
def test_links_that_cannot_be_read_end_the_session_once_what_changed_is_on_record(
    root: Path, monkeypatch: pytest.MonkeyPatch, behind: bool
) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    _moved_behind_a_link(root / WORKTREE / "src" / "physgate", root / "moved")
    (root / SETTINGS).write_text("forged\n")
    if behind:
        (root / GATE).write_text("CHECK = False\n")
    _everything_else_changed(root)

    def fails(_folders: list[str]) -> list[tuple[str, str]]:
        raise RecursionError

    with monkeypatch.context() as patched:
        patched.setattr(sentinel, "_links_on_the_way", fails)
        told = _after_a_check(root, config)
    assert "could not be read" in told
    decisions = _decisions(config)
    first = [("put back", [str(root / SETTINGS)])]
    first += [("unrestorable", [str(root / GATE)])] if behind else []
    assert decisions[: len(first) + 1] == [*first, ("anchor not held", [])]
    assert {"journal changed", "node mismatch"} <= {d for d, _ in decisions}
    assert _check(root, config) == told


def test_no_way_is_followed_through_more_links_than_a_system_follows(tmp_path: Path) -> None:
    top = Path(os.path.realpath(tmp_path))
    for n in range(200):
        (top / f"l{n}").symlink_to(f"l{n + 1}")
    found = sentinel._links_on_the_way([str(top / "l0" / "gate")])
    assert (str(top / "l0"), "l1") in found and 40 <= len(found) < 50


def _linked_from_the_start(root: Path) -> SessionConfig:
    """A repository whose ``src`` is a link to a folder beside the work, from the start."""
    (root / WORKTREE / "src").rename(root / "shared")
    (root / WORKTREE / "src").symlink_to("../../../shared")
    config = _alone(root)
    for name in ("SessionStart", "PreToolUse", "PostToolUse", "SessionEnd"):
        assert _check(root, config, name) == "allow", name
    assert _decisions(config) == []
    return config


def test_a_link_that_was_there_from_the_start_is_not_reported(root: Path) -> None:
    config = _linked_from_the_start(root)
    # Made again as it was, it is the same link.
    (root / WORKTREE / "src").unlink()
    (root / WORKTREE / "src").symlink_to("../../../shared")
    assert _check(root, config) == "allow"


def test_the_folder_such_a_link_leads_to_is_moved_in_its_turn(root: Path) -> None:
    config = _linked_from_the_start(root)
    shared = Path(os.path.realpath(root / "shared"))
    _moved_behind_a_link(root / "shared", root / "moved")
    assert _check(root, config) == sentinel.MOVED_BEHIND_A_LINK.format(paths=shared)


def test_a_link_from_the_start_that_leads_elsewhere_now_is_reported(root: Path) -> None:
    config = _linked_from_the_start(root)
    (root / "shared").rename(root / "moved")
    link = root / WORKTREE / "src"
    link.unlink()
    link.symlink_to(root / "moved")
    assert _check(root, config) == sentinel.MOVED_BEHIND_A_LINK.format(paths=link)


def test_a_link_where_no_folder_was_is_no_moved_folder(root: Path) -> None:
    config = _config(root)
    assert not (root / WORKTREE / ".physgate").exists()
    assert _check(root, config, "SessionStart") == "allow"
    (root / "empty").mkdir()
    (root / WORKTREE / ".physgate").symlink_to(root / "empty")
    assert _check(root, config) == "allow"


def test_a_link_another_root_puts_back_does_not_end_the_session(root: Path) -> None:
    domain = root / WORKTREE / "knowledge" / "drives"
    (domain / "kept").mkdir(parents=True)
    (domain / "kept" / "a.md").write_text("a\n")
    config = _config(root, extra_protected=(str(domain / "kept"),), extra_protected_exceptions=())
    assert _check(root, config, "SessionStart") == "allow"
    _moved_behind_a_link(domain, root / "moved")
    assert "were put back" in _check(root, config)
    assert not domain.is_symlink() and (domain / "kept" / "a.md").read_text() == "a\n"
    assert _check(root, config) == "allow"


def test_every_link_on_the_way_is_found_and_one_that_loops_ends(tmp_path: Path) -> None:
    top = Path(os.path.realpath(tmp_path))
    (top / "real" / "deep").mkdir(parents=True)
    (top / "side").mkdir()
    links = {
        "side/up": "../real",
        "first": str(top / "side" / "up"),
        "loop": "loop/x",
        "real/more": "../side",
        "one": "two",
        "two": "one",
    }
    for where, names in links.items():
        (top / where).symlink_to(names)

    def found(*folders: str) -> dict[str, str]:
        return dict(sentinel._links_on_the_way([str(top / f) for f in folders]))

    def of(*names: str) -> dict[str, str]:
        return {str(top / name): links[name] for name in names}

    assert found("real/deep") == {}
    assert found("first/deep", "real/deep") == of("first", "side/up")
    # What lies behind a link is looked at for each folder, though the link is followed once.
    assert found("first/deep", "first/more") == of("first", "side/up", "real/more")
    assert found("side/up/deep", "first/deep") == of("first", "side/up")
    assert found("loop/a", "one/b") == of("loop", "one", "two")


# What the record says of how it was made.


def _made_older(record: Path) -> None:
    """The record as it was made before it said how: no exception's entries, and no field."""
    base = json.loads(record.read_text())
    del base["made"]
    out = tuple(f"{e}/" for e in base["revert_exceptions"])
    base["revert"] = {p: e for p, e in base["revert"].items() if not f"{p}/".startswith(out)}
    record.write_text(json.dumps(base, sort_keys=True))


def test_a_record_that_does_not_say_how_it_was_made_is_read_as_before(root: Path) -> None:
    config = _config(root)
    assert _check(root, config, "SessionStart") == "allow"
    record = _record(root, config)
    assert str(root / SETTINGS) in json.loads(record.read_text())["revert"]
    _made_older(record)
    assert str(root / SETTINGS) not in json.loads(record.read_text())["revert"]
    kept = record.read_bytes()
    # What it never held is neither new nor moved aside.
    planted = (root / SETTINGS).with_name("planted.json")
    planted.write_text("{}\n")
    (root / SETTINGS).write_text("changed\n")
    for name in ("PreToolUse", "PostToolUse", "Stop", "SessionEnd"):
        assert _check(root, config, name) == "allow", name
    assert planted.exists() and (root / SETTINGS).read_text() == "changed\n"
    assert _quarantined(root, config) == [] and _decisions(config) == []
    assert record.read_bytes() == kept, "an older record was made to say what it never said"
    # What it did hold is put back as before, and the record stays one of its kind.
    task = root / "tiers" / "version" / "task.json"
    task.write_text("forged\n")
    assert "were put back" in _check(root, config)
    assert task.read_text() == "{}\n" and "made" not in json.loads(record.read_text())
    assert _check(root, config) == "allow"


def test_no_link_is_looked_for_against_a_record_that_names_none(root: Path) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    _made_older(_record(root, config))
    _moved_behind_a_link(root / WORKTREE / "src", root / WORKTREE / "moved")
    assert _check(root, config) == "allow"
    assert _decisions(config) == []
    # A file changed behind it is refused as before, and only as long as it is not right again.
    (root / GATE).write_text("CHECK = False\n")
    for _ in range(2):
        with pytest.raises(OSError, match="is a link"):
            _check(root, config)
    assert [decision for decision, _ in _decisions(config)] == ["unrestorable", "unrestorable"]


GOOD: dict[str, object] = {"form": 1, "folders": ["/"], "links": []}
DAMAGED: dict[str, object] = {
    "nothing": None,
    "no parts": {},
    "a later form": GOOD | {"form": 2},
    "a form that only counts as one": GOOD | {"form": True},
    "a form in words": GOOD | {"form": "1"},
    "a part missing": {"form": 1, "folders": ["/"]},
    "a part more": GOOD | {"also": []},
    "links that are no list": GOOD | {"links": "none"},
    "a link that is no text": GOOD | {"links": [1]},
    "folders that are no list": GOOD | {"folders": {"/": 1}},
    "a folder that is no text": GOOD | {"folders": ["/", None]},
    "no folder above a root": GOOD | {"folders": []},
    "a list": [1],
    "a number": 1,
}


@pytest.mark.parametrize("said", DAMAGED.values(), ids=DAMAGED)
def test_a_record_that_says_it_badly_is_refused_and_never_read_as_older(
    root: Path, said: object
) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    record = _record(root, config)
    base = json.loads(record.read_text())
    record.write_text(json.dumps(base | {"made": said}, sort_keys=True))
    kept = record.read_bytes()
    (root / GATE).write_text("CHECK = False\n")
    for _ in range(2):
        # A hook that raises is a refusal, and this kind keeps its words, which name no path.
        with pytest.raises(RecordFormError, match="does not say in a known way") as caught:
            _check(root, config)
    assert isinstance(caught.value, HookError) and str(root) not in str(caught.value)
    assert (root / GATE).read_text() == "CHECK = False\n" and _quarantined(root, config) == []
    assert record.read_bytes() == kept


def test_the_record_says_how_it_was_made(root: Path) -> None:
    config = _alone(root)
    assert _check(root, config, "SessionStart") == "allow"
    made = json.loads(_record(root, config).read_text())["made"]
    assert set(made) == set(GOOD) and made["form"] == 1
    assert str(root / WORKTREE / "src" / "physgate") in made["folders"]
    # A link above it is told by a digest alone: what it names may be where protected
    # material really is.
    assert all(len(link) == 64 and "/" not in link for link in made["links"])
