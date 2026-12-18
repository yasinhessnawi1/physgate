"""A tool server's answer is bounded by the run's own limit, told to every session it spawns.

25,000 tokens where the run names none, as before; up to 100,000 where it names more. The
recorded tool servers carry the same bound, and a run that recorded either starts its servers:
the bound on the record is the one every session is told.
"""

from __future__ import annotations

from pathlib import Path

from orch_helpers import make_config

from physgate.orchestrator.invocation import MAX_SERVER_OUTPUT_TOKENS, isolated_env
from physgate.orchestrator.run_config import RunLimits, ToolServers
from physgate.orchestrator.tool_environment import profile_launches, recorded_servers


def _env(tmp_path: Path, **given: int) -> dict[str, str]:
    return isolated_env(
        home=tmp_path,
        config_dir=tmp_path,
        binary="claude",
        claude_version="2.1.301",
        max_retries=0,
        max_output_tokens=64000,
        base_url=None,
        api_key=None,
        **given,
    )


def test_a_session_is_told_the_run_s_bound(tmp_path: Path) -> None:
    assert _env(tmp_path)["MAX_MCP_OUTPUT_TOKENS"] == str(MAX_SERVER_OUTPUT_TOKENS) == "25000"
    told = _env(tmp_path, tool_answer_tokens=100_000)
    assert told["MAX_MCP_OUTPUT_TOKENS"] == "100000"


def test_the_recorded_servers_carry_the_run_s_bound_and_still_start() -> None:
    recorded = recorded_servers(100_000)
    assert isinstance(recorded, ToolServers) and recorded.max_output_tokens == 100_000
    # No environment: nothing starts, and nothing is refused for the bound.
    assert profile_launches(recorded, None, "role") == ()


def test_a_reviewer_is_told_the_run_s_bound() -> None:
    from physgate.reviewers.claude import ReviewerSetup

    assert "tool_answer_tokens" in ReviewerSetup.__dataclass_fields__
    config = make_config(limits=RunLimits(tool_answer_tokens=100_000))
    assert config.limits.tool_answer_tokens == 100_000
