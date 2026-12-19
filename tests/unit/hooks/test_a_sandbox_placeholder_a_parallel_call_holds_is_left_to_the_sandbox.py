"""A placeholder the Linux sandbox holds at an absent denied path is no change to put back.

Measured in a shakedown run: three shell calls ran in parallel. While the sandbox of one held its
denied, absent paths with empty read-only placeholders (the home's ``.gitconfig`` and
``.inputrc``, the worktree's ``.env``, the answer-key corpus, the reviewers' material), the
sentinel's check before another call moved four of them aside, so bubblewrap found no source to
bind and aborted; the fifth appeared between the put-back's two walks and was taken as a path
that could not be put back, and every later call of the session was refused.

Inside the OS layer, and before the session's end, such a placeholder (an empty regular file
with no write bit and one name, at exactly a path the deny lists name, absent when the session
started) is left where it is. Anything else there is a change, as before, and at the session's
end even a placeholder is moved aside.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from hook_helpers import SESSION, bash, make_store

from physgate.hooks import sentinel
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.settings import InstallRequest, build_config
from physgate.hooks.settings import current_installation as installation
from physgate.hooks.snapshot import quarantine
from physgate.hooks.state import LOG_NAME

FILES = {
    "worktree/src/physgate/gate/check.py": "CHECK = True\n",
    "worktree/knowledge/electrical/rules.md": "rules\n",
    "outside/home/.claude/settings.json": "{}\n",
}
#: Each a path the OS layer's deny lists name, absent when the session starts.
REVIEW = "worktree/knowledge/reviewers"
ANSWERS = "worktree/corpora"
ENV = "worktree/.env"
GITCONFIG = "outside/home/.gitconfig"
PLACES = (REVIEW, ANSWERS, ENV, GITCONFIG)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for rel, content in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    make_store(tmp_path / "store")
    return tmp_path


def _config(root: Path, *, os_layer: bool = True) -> SessionConfig:
    config = build_config(
        InstallRequest(
            profile="role",
            role="electrical",
            worktree=str(root / "worktree"),
            own_branch=None,
            store_root=str(root / "store"),
            state_dir=str(root / "outside" / "state"),
            target_dir=str(root / "outside" / "session"),
            claude_config_dir=str(root / "outside" / "cfg"),
            user_home=str(root / "outside" / "home"),
            token_ceiling=1000,
        ),
        installation(),
    )
    return config.model_copy(update={"os_layer": os_layer})


def _check(root: Path, name: str = "PreToolUse", *, os_layer: bool = True) -> str:
    hook_input = HookInput.model_validate(
        bash("x", cwd=str(root / "worktree")) | {"hook_event_name": name}
    )
    decision = sentinel.check(hook_input, _config(root, os_layer=os_layer))
    return "allow" if decision.allow else decision.reason


def _log(root: Path) -> list[dict[str, object]]:
    path = root / "outside" / "state" / LOG_NAME
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def _quarantined(root: Path) -> list[str]:
    q = root / "outside" / "state" / "sessions" / SESSION / "sentinel" / "quarantine"
    return sorted(p.name for p in q.iterdir()) if q.exists() else []


def _placeholder(path: Path) -> None:
    """What the sandbox lays: an empty regular file, read-only, with one name."""
    path.write_bytes(b"")
    path.chmod(0o444)


def _started(root: Path, *, os_layer: bool = True) -> None:
    assert _check(root, "SessionStart", os_layer=os_layer) == "allow"


def test_a_placeholder_at_each_absent_denied_path_is_left_where_it_is(root: Path) -> None:
    _started(root)
    for rel in PLACES:
        _placeholder(root / rel)
    for event in ("PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop"):
        assert _check(root, event) == "allow"
    # Still there for the command whose sandbox binds them, and nothing was moved aside.
    assert all((root / rel).is_file() for rel in PLACES)
    assert _quarantined(root) == []
    left = [e for e in _log(root) if e.get("decision") == sentinel.SANDBOX_PLACEHOLDER]
    assert left, "each placeholder left alone is on the hook log"
    shown = json.dumps(left)
    # The reviewers' material and the answer key are named by their labels, never their paths.
    assert "reviewers" not in shown and "corpora" not in shown
    # The sandbox removes them after its command, and nothing is owed.
    for rel in PLACES:
        (root / rel).unlink()
    assert _check(root) == "allow"


def test_a_placeholder_still_there_at_the_session_s_end_is_moved_aside(root: Path) -> None:
    _started(root)
    _placeholder(root / REVIEW)
    assert _check(root) == "allow"
    told = _check(root, "SessionEnd")
    assert "put back" in told
    assert not (root / REVIEW).exists()
    assert _quarantined(root) == ["0001"]


def test_without_the_os_layer_a_placeholder_shaped_file_is_moved_aside_as_before(
    root: Path,
) -> None:
    _started(root, os_layer=False)
    _placeholder(root / REVIEW)
    assert "put back" in _check(root, os_layer=False)
    assert not (root / REVIEW).exists()


def _two_names(path: Path) -> None:
    other = path.parent / "elsewhere"
    other.write_bytes(b"")
    other.chmod(0o444)
    os.link(other, path)


@pytest.mark.parametrize(
    "plant",
    [
        pytest.param(lambda p: p.write_text("a planted rubric\n"), id="bytes"),
        pytest.param(lambda p: (p.write_bytes(b""), p.chmod(0o644)), id="writable"),
        pytest.param(_two_names, id="a-second-name"),
        pytest.param(lambda p: p.mkdir(), id="a-directory"),
        pytest.param(lambda p: p.symlink_to("/"), id="a-link"),
    ],
)
def test_anything_but_a_placeholder_at_the_reviewers_material_is_still_a_change(
    root: Path, plant: object
) -> None:
    _started(root)
    target = root / REVIEW
    plant(target)  # type: ignore[operator]
    told = _check(root)
    assert told != "allow"
    assert not os.path.lexists(target)
    assert _quarantined(root)


def test_a_placeholder_shaped_file_beneath_a_root_but_at_no_denied_path_is_moved_aside(
    root: Path,
) -> None:
    _started(root)
    planted = root / "worktree" / "knowledge" / "electrical" / "empty.md"
    _placeholder(planted)
    assert "put back" in _check(root)
    assert not planted.exists()


def test_a_recorded_file_swapped_for_an_empty_read_only_one_is_restored(root: Path) -> None:
    (root / ENV).write_text("KEY=value\n")
    _started(root)
    (root / ENV).unlink()
    _placeholder(root / ENV)
    assert "put back" in _check(root)
    assert (root / ENV).read_text() == "KEY=value\n"


def test_a_placeholder_laid_between_the_put_back_s_two_walks_halts_nothing(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _started(root)
    moved = quarantine

    def and_the_sandbox_lays_one(path: str, directory: str) -> str:
        # The sandbox of a parallel call lays its placeholder while this check moves a plant.
        done = moved(path, directory)
        if not (root / REVIEW).exists():
            _placeholder(root / REVIEW)
        return done

    monkeypatch.setattr(sentinel, "quarantine", and_the_sandbox_lays_one)
    (root / "worktree" / "src" / "physgate" / "gate" / "planted.py").write_text("x\n")
    told = _check(root)
    assert told.startswith("Protected paths changed during this session and were put back")
    assert "every call is refused" not in told
    monkeypatch.setattr(sentinel, "quarantine", moved)
    # Nothing halted: the next call goes through, the placeholder still left to the sandbox.
    assert _check(root) == "allow"
    assert (root / REVIEW).is_file()


def test_a_file_with_bytes_laid_between_the_two_walks_still_locks_out(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _started(root)
    moved = quarantine

    def and_a_write_lands(path: str, directory: str) -> str:
        done = moved(path, directory)
        if not (root / REVIEW).exists():
            (root / REVIEW).write_text("a planted rubric\n")
        return done

    monkeypatch.setattr(sentinel, "quarantine", and_a_write_lands)
    (root / "worktree" / "src" / "physgate" / "gate" / "planted.py").write_text("x\n")
    assert "could not be put back" in _check(root)
    monkeypatch.setattr(sentinel, "quarantine", moved)
    assert "every call is refused" in _check(root)
