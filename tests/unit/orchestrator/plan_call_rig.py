"""The run's own decomposition call over a stand-in binary: what it was given, and its outcome.

Nothing of the call is stood in for: ``decompose.call`` is made with its own prompt, schema and
validator. Only the binary is replaced where the call spawns it (``subprocess.run`` for the
binary's path; every other command passes through), by one that records its arguments and its
standard input and answers with one scripted stream. No model is called and no credential is
read: the secret is a dummy the call itself redacts.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from orch_helpers import make_config

from physgate.orchestrator import decompose
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.run_config import ModelStrings
from physgate.oslayer.probe import Present

BINARY = "/nonexistent/claude"
#: A pin whose sessions are not refused for the catalog and flags a debug log would show.
VERSION = "2.1.322"
MODEL = "claude-opus-5-5"
SECRET = "sk-ant-test-dummy-not-a-credential"
#: The OS layer as a run that acts on its decisions records it.
PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")


def answered(answer: dict[str, Any]) -> str:
    """A call's stream: one assistant message, and a result that carries ``answer``."""
    usage = {
        "input_tokens": 120,
        "output_tokens": 340,
        "cache_read_input_tokens": 50,
        "cache_creation_input_tokens": 7,
    }
    message = {"id": "m1", "model": MODEL, "content": [{"type": "text", "text": "planned"}]}
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 2,
        "structured_output": answer,
    }
    lines = ({"type": "assistant", "message": {**message, "usage": usage}}, result)
    return "".join(json.dumps(line) + "\n" for line in lines)


@dataclass(frozen=True)
class Called:
    """What the stand-in binary was given, and what the call made of its answer."""

    stdin: str
    schema: str
    outcome: decompose.Outcome


def call(
    monkeypatch: pytest.MonkeyPatch,
    workdir: Path,
    brief: str,
    run_roles: tuple[str, ...],
    answer: dict[str, Any],
    *,
    parts: bool = False,
    **switch: Any,  # noqa: ANN401 - the call's own keywords, passed on as given
) -> Called:
    """Make the run's call for a run of ``run_roles``, the binary answering ``answer``."""
    spawned: list[dict[str, Any]] = []
    real = subprocess.run

    def ran(argv: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401 - subprocess's own
        if not isinstance(argv, list) or not argv or argv[0] != BINARY:
            return real(argv, *args, **kwargs)
        assert not spawned, "the call spawned the binary more than once"
        spawned.append({"argv": list(argv), **kwargs})
        return subprocess.CompletedProcess(argv, 0, stdout=answered(answer), stderr="")

    monkeypatch.setattr(decompose, "claude_binary", lambda: BINARY)
    monkeypatch.setattr(decompose, "binary_version", lambda binary=None: VERSION)
    monkeypatch.setattr(subprocess, "run", ran)
    models = ModelStrings(
        decomposition=MODEL,
        roles=dict.fromkeys(run_roles, MODEL),
        reviewers=dict.fromkeys(run_roles, "claude-sonnet-5"),
    )
    # A run that asks about parts acts on its decisions, inside the OS layer; one that does not
    # is made as the helper's run is.
    asked: dict[str, Any] = (
        {"parts_on_hand": "on", "queue_decisions": "act", "os_layer": PRESENT} if parts else {}
    )
    config = make_config(models=models, claude_version=VERSION, **asked)
    outcome = decompose.call(
        brief,
        config=config,
        workdir=workdir,
        base_url=None,
        credential=Credential(mode="api_key", secret=SECRET),
        **switch,
    )
    (spawn,) = spawned
    argv = spawn["argv"]
    return Called(
        stdin=spawn["input"], schema=argv[argv.index("--json-schema") + 1], outcome=outcome
    )
