"""The plan's named parts reach the binary only where the run may research, through the real binary.

A run that may research what its knowledge layer does not cover asks its plan to name each
module's parts and standards (ARCH-021); every other run is sent what it was sent before the
plan could. Through the real binary against the scripted endpoint, what the endpoint receives
is held, byte for byte, to what the code before this change sent (the digests below were taken
from that code): the prompt as the last user turn and the schema of the one tool. With research
asked for, the endpoint receives the prompt with the one sentence and the schema with the field,
the binary refuses an answer without it, and an answer with it is a plan of the researching form.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest
from git_rig import config, target_repo
from scripted_endpoint import DUMMY_KEY, Script, serving, tool

from physgate import roles
from physgate.orchestrator import decompose
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.git import head_of
from physgate.orchestrator.run_config import ModelStrings

pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("no_law_table"),
    pytest.mark.skipif(
        not (os.environ.get("PHYSGATE_CLAUDE_BIN") or shutil.which("claude")),
        reason="no Claude Code binary on this machine",
    ),
]

BRIEF = "Build a robot.\n\nAcceptance criteria\n\n1. It balances.\n2. It drives.\n"
SPEC = "Do the work.\n\n## Acceptance criteria\n\n1. The first holds.\n2. The second holds.\n"
NODE: dict[str, Any] = {
    "id": "iface.drive",
    "kind": "interface",
    "domain": "control",
    "owner_role": "control",
    "quantities": {"v": {"value": 12, "unit": "V", "source": "brief", "written_by": "control"}},
    "requirements": [],
    "constrains": [],
    "model": None,
    "geometry_hash": "sha256:0",
    "updated": "2026-10-23T00:00:00Z",
}
DOMAIN_PLAN: dict[str, Any] = {
    "modules": [
        {"name": name, "role": role, "module_dir": f"modules/{name}", "spec": SPEC}
        for name, role in (("drive", "control"), ("fw", "firmware"))
    ],
    "interface_nodes": [NODE],
}
INTEGRATED_PLAN: dict[str, Any] = {
    "modules": [
        {"name": name, "role": role, "module_dir": f"modules/{name}", "spec": SPEC}
        for name, role in (("budget", "sizing"), ("drive", "control"), ("fw", "firmware"))
    ],
    "interface_nodes": [NODE],
    "interface_consumers": [{"interface": "iface.drive", "consumers": ["fw"]}],
    "system_requirements": [
        {"requirement": "2", "contributing": [{"module": "fw", "criterion": "2"}]}
    ],
}
#: For each set of roles: the plan answered, and the digests of the prompt and the schema a run
#: of those roles was sent before the plan could name parts.
RUNS: dict[tuple[str, ...], tuple[dict[str, Any], str, str]] = {
    ("control", "firmware"): (
        DOMAIN_PLAN,
        "662182bdd3109a2a2395b41a57848022fc9995c45c0677fdb92af876cc7922d3",
        "fae5d012d4633b0f2650310ffbe62ad712a16bf7764dc7757e54aa72b21f3357",
    ),
    ("control", "firmware", "integration", "sizing"): (
        INTEGRATED_PLAN,
        "788c2cd86ff0251cc673dbe30bef68320e621b067912a8fa819e9230c88f4002",
        "6f531bcd22eb1d69b563acd763ca4f73d80ecccd3ccf973c32962ba410882e08",
    ),
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _named(plan: dict[str, Any]) -> dict[str, Any]:
    named = [{"module": m["name"], "parts": []} for m in plan["modules"]]
    named[-1]["parts"] = [
        {"kind": "part", "name": "ESP32-S3-WROOM-1"},
        {"kind": "standard", "body": "IEC", "number": "61508-3"},
    ]
    return {**copy.deepcopy(plan), "named_parts": named}


@pytest.fixture(autouse=True)
def sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def _decompose(
    root: Path, run_roles: tuple[str, ...], answer: dict[str, Any], **switch: Any
) -> tuple[Any, decompose.Outcome]:
    repo = target_repo(root)
    base = config()
    models = ModelStrings(
        decomposition=base.models.decomposition,
        roles=dict.fromkeys(run_roles, "claude-sonnet-5"),
        reviewers=dict.fromkeys(run_roles, "claude-opus-5-5"),
    )
    cfg = base.model_copy(update={"models": models, "target_head": head_of(repo, "master")})
    with serving(Script(main=[tool("StructuredOutput", **answer)])) as (api, url):
        outcome = decompose.call(
            BRIEF,
            config=cfg,
            workdir=root / "run" / "decomposition",
            base_url=url,
            credential=Credential("api_key", DUMMY_KEY),
            **switch,
        )
    return api, outcome


@pytest.mark.parametrize("switch", [{}, {"research": False}], ids=["left out", "off"])
@pytest.mark.parametrize("run_roles", sorted(RUNS), ids=", ".join)
def test_without_research_the_endpoint_receives_what_it_received_before(
    tmp_path: Path, run_roles: tuple[str, ...], switch: dict[str, Any]
) -> None:
    answer, prompt, schema = RUNS[run_roles]
    api, outcome = _decompose(tmp_path, run_roles, answer, **switch)
    assert outcome.ok, outcome.detail
    assert not isinstance(outcome.plan, decompose.ResearchPlan)
    (request,) = api.requests
    offered = json.dumps(request.structured_schema, sort_keys=True, separators=(",", ":"))
    assert _sha(offered) == schema
    assert _sha(request.last_user) == prompt
    assert outcome.prompt_sha256 == prompt


@pytest.mark.parametrize("run_roles", sorted(RUNS), ids=", ".join)
def test_with_research_the_endpoint_is_asked_for_the_names_and_the_answer_holds_them(
    tmp_path: Path, run_roles: tuple[str, ...]
) -> None:
    answer, _, _ = RUNS[run_roles]
    api, outcome = _decompose(tmp_path, run_roles, _named(answer), research=True)
    assert outcome.ok, outcome.detail
    assert isinstance(outcome.plan, decompose.ResearchPlan)
    assert outcome.plan.named_parts[-1].names() == ("ESP32-S3-WROOM-1", "IEC 61508-3")
    (request,) = api.requests
    assert request.structured_schema is not None
    assert "named_parts" in request.structured_schema["required"]
    offered = json.dumps(request.structured_schema, sort_keys=True, separators=(",", ":"))
    assert offered == decompose.plan_schema(run_roles, BRIEF, research=True)
    assert request.last_user == decompose.prompt_for(BRIEF, run_roles, research=True)
    assert decompose.NAMED_PARTS_SENTENCE in request.last_user


@pytest.mark.parametrize("run_roles", sorted(RUNS), ids=", ".join)
def test_with_research_an_answer_without_the_names_is_refused_by_the_binary(
    tmp_path: Path, run_roles: tuple[str, ...]
) -> None:
    answer, _, _ = RUNS[run_roles]
    api, outcome = _decompose(tmp_path, run_roles, answer, research=True)
    assert len(api.requests) == 1
    assert not outcome.ok and outcome.cause == "schema_refused", outcome.detail
