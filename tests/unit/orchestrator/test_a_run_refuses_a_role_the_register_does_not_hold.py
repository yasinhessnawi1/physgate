"""A run refuses, at its start, any role the role register does not hold.

Curated content and a promoted reviewer rubric can exist for a role the loop must not yet
dispatch: content existing is not a role being ready. So a run is held to the register
(``physgate.roles.ROLES``): decomposition refuses before its one model call, and the run,
its resume and the loop refuse before anything is dispatched. Reviewing is not dispatching:
the injected-error instrument dispatches no role session, so its reviewers are not held to
the register.

The suite plans ``electrical`` and ``mechanical`` stand-ins throughout, so ``conftest``
registers both for every test; the tests here put the shipped rows back, each of which is
dispatched, and refuse a role no row names.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from orch_helpers import make_config

from physgate import roles
from physgate.cli import main
from physgate.orchestrator.exceptions import RoleNotRegisteredError
from physgate.orchestrator.loop import refuse_unregistered

EXAMPLES = Path(__file__).resolve().parents[3] / "src" / "physgate" / "orchestrator" / "examples"


@pytest.fixture
def shipped(monkeypatch: pytest.MonkeyPatch) -> None:
    """The register as it ships: the suite's stand-in roles taken out, the shipped rows back."""
    for name in ("electrical", "mechanical"):
        monkeypatch.delitem(roles.ROLES, name, raising=False)
    for row in roles.SHIPPED:
        monkeypatch.setitem(roles.ROLES, row.name, row)


def test_the_register_ships_six_roles_and_each_is_dispatched(
    shipped: None,
) -> None:
    # Read from what the module ships, not from the register this suite has added to.
    names = ["control", "firmware", "sizing", "integration", "mechanical", "electrical"]
    assert [role.name for role in roles.SHIPPED] == names
    assert set(roles.ROLES) == set(names)
    assert [n for n in names if not roles.dispatchable(n)] == []


def test_an_unregistered_role_is_refused_by_name(shipped: None) -> None:
    with pytest.raises(RoleNotRegisteredError) as refused:
        roles.require_registered(["control", "pneumatic", "hydraulic"])
    assert refused.value.context["roles"] == "hydraulic,pneumatic"


def test_registered_roles_pass(shipped: None) -> None:
    roles.require_registered(["control", "firmware"])


def test_the_run_s_start_check_refuses_before_any_reviewer_is_looked_at(shipped: None) -> None:
    base = make_config(gate_mode="off")
    roles_with = {**base.models.roles, "hydraulic": "m-implementer"}
    config = base.model_copy(
        update={"models": base.models.model_copy(update={"roles": roles_with})}
    )
    # No reviewer at all: the register is checked first, so its refusal is the one raised.
    with pytest.raises(RoleNotRegisteredError):
        refuse_unregistered(config, None, {})


def test_decomposition_refuses_before_its_model_call(
    shipped: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    params = json.loads((EXAMPLES / "params.api_key.json").read_text())
    params["models"]["roles"]["hydraulic"] = params["models"]["roles"]["mechanical"]
    # The stand-in binary below predates the OS layer's pin: allowed absent, for development.
    params["os_layer_absent"] = "allow"
    (tmp_path / "params.json").write_text(json.dumps(params))
    (tmp_path / "brief.md").write_text("a brief\n")
    # A binary that answers only its version, the one the configuration's check accepts.
    binary = tmp_path / "bin" / "claude"
    binary.parent.mkdir()
    binary.write_text('#!/bin/sh\necho "2.1.283 (Claude Code)"\n')
    binary.chmod(0o755)
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(binary))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-not-a-key")

    def no_call(*_args: object, **_kwargs: object) -> None:
        pytest.fail("decomposition made its model call for a run it should refuse")

    monkeypatch.setattr("physgate.orchestrator.cli.call", no_call)
    # A target of the row's own: a git repository with one commit, so the row does not depend
    # on the checkout it runs in being one (a copy of the tree made for a mutant is not).
    target = tmp_path / "target"
    target.mkdir()
    (target / "README.md").write_text("a target\n")
    for args in (
        ["init", "-q", "-b", "master"],
        ["add", "README.md"],
        ["commit", "-q", "-m", "a target"],
    ):
        subprocess.run(
            [
                "git",
                "-c",
                "user.email=row@example.invalid",
                "-c",
                "user.name=row",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=target,
            check=True,
            capture_output=True,
        )
    code = main(
        [
            "decompose",
            str(tmp_path / "brief.md"),
            "--seed",
            "1",
            "--run-id",
            "r1",
            "--params",
            str(tmp_path / "params.json"),
            "--target",
            str(target),
            "--run-dir",
            str(tmp_path / "run"),
        ]
    )
    assert code != 0
    assert "register" in capsys.readouterr().err
    assert not (tmp_path / "run").exists()
