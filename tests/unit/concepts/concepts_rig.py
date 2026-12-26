"""A rig for the concept alternatives' tests: the real decomposition call over a stand-in binary.

Nothing here stands in for the call. The run's own ``decompose.call`` is made, with its own
validator; only the binary is replaced, at the place the call spawns it (``subprocess.run`` for
the binary's path, every other command passed on), by one that records what it was given and
answers with a stream written here. No model is called and no credential is read: the secret is
a dummy the call itself redacts.
"""

from __future__ import annotations

import copy
import functools
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

ORCHESTRATOR_TESTS = Path(__file__).resolve().parents[1] / "orchestrator"
if str(ORCHESTRATOR_TESTS) not in sys.path:
    sys.path.insert(0, str(ORCHESTRATOR_TESTS))

from knowledge_fixture import build_fixture_library  # noqa: E402
from orch_helpers import make_config  # noqa: E402

import physgate.orchestrator.decompose as decompose  # noqa: E402
from physgate.concepts.propose import MakeCall, SetRequest, open_folder, propose  # noqa: E402
from physgate.concepts.record import ConceptSet  # noqa: E402
from physgate.orchestrator.canaries import CanaryCheck  # noqa: E402
from physgate.orchestrator.credentials import Credential  # noqa: E402
from physgate.orchestrator.run_config import ModelStrings, RunConfig  # noqa: E402

BINARY = "/nonexistent/claude"
#: A pin whose sessions are not refused for the catalog and flags a debug log would show.
VERSION = "2.1.322"
MODEL = "claude-opus-5-5"
SECRET = "sk-ant-test-dummy-not-a-credential"
SEED = 11

BRIEF = (
    "Build a two-wheeled balancing robot.\n\n"
    "## Acceptance criteria\n\n"
    "1. It stands upright for 60 s.\n"
    "2. It recovers from a 5 N push.\n"
    "3. It reports its tilt at 100 Hz.\n"
)
DOMAIN_ROLES = ("control", "firmware")
INTEGRATED_ROLES = ("control", "firmware", "integration")


def _spec(criteria: int = 3) -> str:
    lines = "".join(f"{i}. Criterion {i} holds.\n" for i in range(1, criteria + 1))
    return f"Do the work.\n\n## Acceptance criteria\n\n{lines}"


def module(name: str, role: str) -> dict[str, str]:
    return {"name": name, "role": role, "module_dir": f"modules/{name}", "spec": _spec()}


def interface(node_id: str, owner: str, *quantities: str) -> dict[str, Any]:
    return {
        "id": node_id,
        "kind": "interface",
        "domain": owner,
        "owner_role": owner,
        "quantities": {
            name: {"value": 12, "unit": "V", "source": "brief", "written_by": owner}
            for name in (quantities or ("v",))
        },
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "sha256:0",
        "updated": "2026-10-23T00:00:00Z",
    }


#: Two plans a run without the integration role accepts, of different architectures.
FIRST: dict[str, Any] = {
    "modules": [module("drive", "control"), module("fw", "firmware")],
    "interface_nodes": [interface("iface.drive", "control")],
}
SECOND: dict[str, Any] = {
    "modules": [
        module("balance", "control"),
        module("steer", "control"),
        module("loop", "firmware"),
    ],
    "interface_nodes": [
        interface("iface.tilt", "firmware", "v", "w"),
        interface("iface.torque", "control"),
    ],
}


def integrated(answer: dict[str, Any], consumers: dict[str, list[str]], *rows: Any) -> Any:  # noqa: ANN401
    """``answer`` in the form a run with the integration role plans in."""
    given = copy.deepcopy(answer)
    given["interface_consumers"] = [
        {"interface": node, "consumers": readers} for node, readers in consumers.items()
    ]
    given["system_requirements"] = [
        {
            "requirement": requirement,
            "contributing": [{"module": m, "criterion": c} for m, c in contributing],
        }
        for requirement, contributing in rows
    ]
    return given


FIRST_INTEGRATED = integrated(
    FIRST,
    {"iface.drive": ["fw"]},
    ("2", [("drive", "1"), ("fw", "2")]),
    ("3", [("fw", "3")]),
)


def stream(
    answer: object | None,
    *,
    model: str = MODEL,
    cost: float | None = 0.25,
    said: str = "planned",
    tokens: tuple[int, int, int, int] = (120, 340, 50, 7),
) -> str:
    """A call's stream: one assistant message, and a result that carries ``answer`` if any."""
    usage = dict(
        zip(
            (
                "input_tokens",
                "output_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
            ),
            tokens,
            strict=True,
        )
    )
    message = {
        "id": "m1",
        "model": model,
        "content": [{"type": "text", "text": said}],
        "usage": usage,
    }
    result: dict[str, Any] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 2,
    }
    if answer is not None:
        result["structured_output"] = answer
    if cost is not None:
        result["total_cost_usd"] = cost
    return "".join(
        json.dumps(line) + "\n" for line in ({"type": "assistant", "message": message}, result)
    )


@dataclass
class Binary:
    """The stand-in binary: what each spawn of it was given, and the streams it answers with."""

    streams: list[str]
    spawns: list[dict[str, Any]] = field(default_factory=list)

    @property
    def prompts(self) -> list[str]:
        """What each call put on the binary's standard input, in order."""
        return [spawn["input"] for spawn in self.spawns]


def stand_in_binary(monkeypatch: pytest.MonkeyPatch, *streams: str) -> Binary:
    """Replace the binary where the call spawns it; every other command runs as it is."""
    binary = Binary(list(streams))
    real = subprocess.run

    def ran(argv: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401 - subprocess's own
        if not isinstance(argv, list) or not argv or argv[0] != BINARY:
            return real(argv, *args, **kwargs)
        assert len(binary.spawns) < len(binary.streams), "a call was made that no stream answers"
        binary.spawns.append({"argv": list(argv), **kwargs})
        return subprocess.CompletedProcess(
            argv, 0, stdout=binary.streams[len(binary.spawns) - 1], stderr=""
        )

    monkeypatch.setattr(decompose, "claude_binary", lambda: BINARY)
    monkeypatch.setattr(decompose, "binary_version", lambda binary=None: VERSION)
    monkeypatch.setattr(decompose, "run_call", ran)
    return binary


def config_of(roles: tuple[str, ...] = DOMAIN_ROLES, **overrides: Any) -> RunConfig:  # noqa: ANN401
    """A run's configuration naming ``roles``, on the stand-in binary's pin."""
    models = ModelStrings(
        decomposition=MODEL,
        roles=dict.fromkeys(roles, MODEL),
        reviewers=dict.fromkeys(roles, "claude-sonnet-5"),
    )
    return make_config(models=models, claude_version=VERSION, **overrides)


def the_run_s_call(config: RunConfig) -> MakeCall:
    """The call as the command makes it, its configuration and a dummy credential bound."""

    def make_call(brief: str, *, workdir: Path, prompt: str, session_id: str) -> decompose.Outcome:
        return decompose.call(
            brief,
            config=config,
            workdir=workdir,
            base_url=None,
            credential=Credential(mode="api_key", secret=SECRET),
            prompt=prompt,
            session_id=session_id,
            sketch=True,
        )

    return make_call


@functools.cache
def _library(root: Path) -> Path:
    return build_fixture_library(root)


def request_of(
    tmp_path: Path,
    count: int,
    *,
    config: RunConfig | None = None,
    check: CanaryCheck | None = None,
    name: str = "set-1",
) -> SetRequest:
    """A request for ``count`` alternatives into a fresh folder, with the fixture library."""
    folder = tmp_path / name
    open_folder(folder)
    return SetRequest(
        folder=folder,
        brief=BRIEF,
        brief_sha256="a" * 64,
        params_sha256="b" * 64,
        config=config or config_of(),
        library=_library(tmp_path / "library"),
        count=count,
        seed=SEED,
        check=check or CanaryCheck(held_out=frozenset(), review_material=frozenset()),
    )


def made(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *streams: str,
    count: int | None = None,
    config: RunConfig | None = None,
    check: CanaryCheck | None = None,
) -> tuple[ConceptSet, Binary, SetRequest]:
    """Make a set through the run's own call, the binary answering with ``streams`` in order."""
    binary = stand_in_binary(monkeypatch, *streams)
    request = request_of(
        tmp_path, len(streams) if count is None else count, config=config, check=check
    )
    return propose(request, the_run_s_call(request.config)), binary, request
