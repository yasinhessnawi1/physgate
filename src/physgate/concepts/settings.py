"""The configuration a set's calls are made with: a run's, built as a run's is, never written.

The decomposition call takes a run's configuration, so a set builds one from its parameters
file exactly as a new run's is built: the same measured facts (the checkout, the git and Claude
Code binaries, the OS layer, the account's fingerprint), overruling whatever the parameters say
of them, and the same validation of the whole configuration. A row holds the two equal, field
by field, but for the target's head.

Not everything a run is refused for refuses a set. Three checks a run makes after its
configuration is built are not made here: whether the OS layer may be absent, the run's start
requirements, and, for a run whose numbers may be reported, that the binary is the listed
build. None of them changes the one call a set makes, which has no tools and no role session.

Two fields have no truth for a set and are given a stated stand-in: there is no target
repository, so its head is git's null object id, and the run's name is the set's. The
interpreter and the tool environment a run's role sessions are given are left out: a set has no
role session, and the one call it makes has no tools. This configuration is an argument to the
call and nothing else: a set records the facts it shows in its own record and writes no run
configuration anywhere.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from physgate.hooks.settings import session_tool_search
from physgate.orchestrator import binaries
from physgate.orchestrator.credentials import Credential, fingerprint
from physgate.orchestrator.decompose import binary_version
from physgate.orchestrator.exceptions import RunConfigError
from physgate.orchestrator.git import harness_git
from physgate.orchestrator.invocation import (
    claude_binary,
    session_python_bytecode,
    session_search_path,
)
from physgate.orchestrator.run_config import (
    RunConfig,
    autonomy_named,
    endpoint_of,
    harness_root,
    harness_state,
    limits_named,
    network_enforced,
    plan_review_bounds_named,
    require_reportable,
    review_repairs_named,
    sizing_restart_named,
)
from physgate.oslayer.probe import judge_here

#: Git's null object id: the head of a target that does not exist.
NO_TARGET = "0" * 40


def call_config(
    # A parameters file as parsed: an untyped boundary, validated whole below.
    params: Mapping[str, Any],
    *,
    set_id: str,
    seed: int,
    brief_sha256: str,
    credential: Credential | None,
    base_url: str | None,
) -> RunConfig:
    """The configuration the set's calls are made with, from ``params`` and what is measured here.

    Raises:
        RunConfigError: the checkout cannot back what the parameters ask, or they name no
            escalation backend or account, as a new run's must.
        pydantic.ValidationError: the parameters are not a complete configuration.
        InvocationError: there is no pinned Claude Code binary to measure.
    """
    found_git = harness_git()
    harness = harness_state(harness_root())
    require_reportable(harness, reportable=params.get("reportable") is True)
    binary = claude_binary()
    version = binary_version(binary)
    layer = judge_here(claude_version=version, search_path=session_search_path(binary))
    fields: dict[str, Any] = {
        # A plan-review bound the file does not name is the run's own, as a run's is read, and so
        # are repair resumes.
        **autonomy_named(
            limits_named(
                sizing_restart_named(review_repairs_named(plan_review_bounds_named(dict(params))))
            )
        ),
        "run_id": set_id,
        "seed": seed,
        "brief_sha256": brief_sha256,
        "target_head": NO_TARGET,
        "claude_version": version,
        "endpoint": endpoint_of(base_url),
        "harness": harness.model_dump(),
        "git_binary": found_git.model_dump(),
        "os_layer": layer.model_dump(),
        "network_enforced": network_enforced(str(params.get("network")), layer),
        # No role session runs for a set: what one would compute and build with is left out.
        "role_python": None,
        "tool_environment": None,
        "tool_servers": None,
        "binary": binaries.measure(binary).model_dump(),
        "tool_search": session_tool_search(),
        "python_bytecode": session_python_bytecode(),
    }
    if "account" in params:
        # The name is the parameters'; the fingerprint is measured from the credential.
        named = params["account"]
        fields["account"] = (
            {"name": named, "token_sha256_prefix": fingerprint(credential)}
            if isinstance(named, str) and credential is not None
            else (None if named is None else "")
        )
    config = RunConfig.model_validate_json(json.dumps(fields))
    if config.escalation_backend is None:
        msg = "the parameters name an escalation backend, as a new run's do"
        raise RunConfigError(msg)
    if config.account is None:
        msg = "the parameters name the account the calls draw on, as a new run's do"
        raise RunConfigError(msg)
    return config
