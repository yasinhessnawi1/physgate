"""A mechanical or an electrical session writes its own nodes, and no other role's.

The ownership rule of the graph hook reads the session's role from its configuration and a
node's owner from the store, and names no role itself. The rows beside this file hold control
and firmware as the acting session; these hold mechanical and electrical, now that sessions of
both are dispatched: a write to the role's own node lands and a new node it owns is created; a
write to a node of any other role, the cross quantities sizing alone writes among them, is
refused as a cross-role write, and so is a new node naming another role as its owner.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hook_helpers import make_store, node, write_config

from physgate.hooks import graph
from physgate.hooks.config import HookInput, SessionConfig
from physgate.state.protocol import REJECT_CROSS_ROLE

ACTING = ("mechanical", "electrical")
OWNERS = ("mechanical", "electrical", "control", "firmware", "sizing")


def _write(config: SessionConfig, name: str, content: object) -> str:
    target = Path(config.worktree) / graph.PROPOSALS_DIR / name
    hook_input = HookInput.model_validate(
        {
            "session_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
            "cwd": config.worktree,
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": str(target), "content": json.dumps(content)},
        }
    )
    decision = graph.pre_tool_use(hook_input, config)
    return "allow" if decision.allow else decision.reason


def _config(tmp_path: Path, role: str) -> SessionConfig:
    make_store(tmp_path / "store", *(node(f"{owner}.held", owner) for owner in OWNERS))
    return write_config(tmp_path, role=role)[2]


@pytest.mark.parametrize("role", ACTING)
def test_a_session_of_the_role_writes_its_own_node_and_creates_one_it_owns(
    tmp_path: Path, role: str
) -> None:
    config = _config(tmp_path, role)
    assert _write(config, f"{role}.held.json", node(f"{role}.held", role)) == "allow"
    assert _write(config, f"{role}.new.json", node(f"{role}.new", role)) == "allow"


@pytest.mark.parametrize(
    ("role", "owner"), [(role, owner) for role in ACTING for owner in OWNERS if owner != role]
)
def test_a_session_of_the_role_writes_no_node_of_another_role(
    tmp_path: Path, role: str, owner: str
) -> None:
    config = _config(tmp_path, role)
    told = _write(config, f"{owner}.held.json", node(f"{owner}.held", owner))
    assert REJECT_CROSS_ROLE in told
    assert f"owned by the {owner} role" in told
    assert f"this session is the {role} role" in told
    told = _write(config, f"{owner}.new.json", node(f"{owner}.new", owner))
    assert REJECT_CROSS_ROLE in told
    assert f"must name this session's role, {role}, as its owner" in told
