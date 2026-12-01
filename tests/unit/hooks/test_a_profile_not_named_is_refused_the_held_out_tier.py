"""A kind of session added later is refused the held-out tier until it is named as allowed.

The refusal of a read of the held-out tier is asked the safe way round: every profile but the
ones named as allowed is refused, so a profile with a new name meets the refusal before anyone
thinks to add it. The only allowed readers are the orchestrator's own harness sessions, as
before; the three kinds always refused a read stay refused, and no session writes the tier.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from physgate.hooks import paths
from physgate.hooks.config import SessionConfig
from physgate.hooks.reasons import HELD_OUT_REASON
from physgate.hooks.settings import InstallRequest, build_config, current_installation


def _config(tmp_path: Path, profile: str) -> SessionConfig:
    worktree = tmp_path / "worktree"
    worktree.mkdir(exist_ok=True)
    return build_config(
        InstallRequest(
            profile=profile,  # type: ignore[arg-type]
            role="control" if profile == "role" else None,
            worktree=str(worktree),
            own_branch=None,
            store_root=None,
            state_dir=str(tmp_path / "s" / "state"),
            target_dir=str(tmp_path / "s" / "settings"),
            claude_config_dir=str(tmp_path / "s" / "config"),
            user_home=str(tmp_path / "s" / "home"),
            token_ceiling=1000,
            held_out=(str(tmp_path / "held"),),
            # A reviewer handed the tier among what it reads: the worst placement.
            read_roots=(str(tmp_path / "held"),) if profile == "reviewer" else (),
        ),
        current_installation(),
    )


@pytest.fixture
def task(tmp_path: Path) -> str:
    held = tmp_path / "held" / "tier-1"
    held.mkdir(parents=True)
    (held / "task.json").write_text("{}\n")
    return str(held / "task.json")


def test_the_only_profile_allowed_a_read_is_the_orchestrator_s() -> None:
    assert paths.HELD_OUT_READERS_ALLOWED == ("orchestrator",)
    assert paths.HELD_OUT_READERS_REFUSED == ("role", "reviewer", "baseline")


@pytest.mark.parametrize("made_up", ["visitor", "researcher_2", "Orchestrator", ""])
def test_a_profile_with_a_name_never_seen_is_refused_a_read_and_a_write(
    tmp_path: Path, task: str, made_up: str
) -> None:
    # The schema refuses the name, so the stand-in is the orchestrator's configuration with its
    # profile changed: the one profile allowed a read, so the refusal comes from the name alone.
    allowed = _config(tmp_path, "orchestrator")
    assert paths.protection(task, "/", allowed, writing=False) is None
    unknown = allowed.model_copy(update={"profile": made_up})
    assert paths.protection(task, "/", unknown, writing=False) == HELD_OUT_REASON
    assert paths.protection(task, "/", unknown, writing=True) == HELD_OUT_REASON


@pytest.mark.parametrize("profile", ["role", "reviewer", "baseline"])
def test_each_profile_always_refused_a_read_is_still_refused_a_read_and_a_write(
    tmp_path: Path, task: str, profile: str
) -> None:
    config = _config(tmp_path, profile)
    assert paths.protection(task, "/", config, writing=False) == HELD_OUT_REASON
    assert paths.protection(task, "/", config, writing=True) == HELD_OUT_REASON


def test_the_orchestrator_s_sessions_still_read_the_tier_and_never_write_it(
    tmp_path: Path, task: str
) -> None:
    config = _config(tmp_path, "orchestrator")
    assert paths.protection(task, "/", config, writing=False) is None
    assert paths.protection(task, "/", config, writing=True) == HELD_OUT_REASON
