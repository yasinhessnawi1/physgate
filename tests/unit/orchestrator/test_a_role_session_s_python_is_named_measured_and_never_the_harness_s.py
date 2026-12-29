"""The Python a role session finds is named by the run, measured, and never the harness's own.

A run names an interpreter by its path; what is recorded is what it measures: the
resolved path, the version, the prefix and the distributions it can import. An
interpreter that can import the harness, or that lies inside the harness checkout or
the hooks' installation, is refused, so a role session is never handed the
orchestrator's code. A configuration that names none records exactly what it did
before the field existed.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from physgate.orchestrator import binaries
from physgate.orchestrator.binaries import ClaudeBinary
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.dispatch import probe_interpreter
from physgate.orchestrator.exceptions import RunConfigError
from physgate.orchestrator.role_python import RolePython, measure, require_same, session_bin
from physgate.orchestrator.run_config import RunConfig

REPO = Path(__file__).resolve().parents[3]
#: The interpreter the harness's own environment is built on: a standard Python with no
#: harness installed into it.
BASE = Path(sys.base_prefix) / "bin" / "python3"


#: What the command measures of the binary and reads of the credential: not this test's subject.
STAND_IN_BINARY = ClaudeBinary(sha256="a" * 64, platform="linux-x64")
CREDENTIAL = Credential(mode="api_key", secret="sk-ant-test-dummy-not-a-credential")


def test_a_standard_interpreter_is_measured_and_recorded() -> None:
    found = measure(str(BASE), probe=probe_interpreter, harness=REPO)
    assert found.path == str(BASE) and found.resolved == str(BASE.resolve())
    assert found.version == ".".join(str(n) for n in sys.version_info[:3])
    assert "physgate" not in found.distributions


def test_the_harness_s_own_interpreter_is_refused() -> None:
    with pytest.raises(RunConfigError, match="inside the harness checkout|can import the harness"):
        measure(sys.executable, probe=probe_interpreter, harness=REPO)


def test_an_interpreter_that_can_import_the_harness_is_refused_wherever_it_lies() -> None:
    with pytest.raises(RunConfigError, match="can import the harness"):
        measure(sys.executable, probe=probe_interpreter, harness=None)


def test_an_interpreter_inside_the_hooks_installation_is_refused(tmp_path: Path) -> None:
    install = tmp_path / "install"
    (install / "bin").mkdir(parents=True)
    (install / "bin" / "python3").symlink_to(BASE)
    with pytest.raises(RunConfigError, match="inside the hooks' installation"):
        measure(
            str(install / "bin" / "python3"), probe=probe_interpreter, harness=REPO, install=install
        )


@pytest.mark.parametrize("named", ["python3", "/nonexistent/python3"])
def test_a_relative_or_missing_path_is_refused(named: str) -> None:
    with pytest.raises(RunConfigError):
        measure(named, probe=probe_interpreter, harness=REPO)


def test_something_that_is_not_a_python_is_refused(tmp_path: Path) -> None:
    fake = tmp_path / "python3"
    fake.write_text("#!/bin/sh\necho not-python\n")
    os.chmod(fake, 0o755)
    with pytest.raises(RunConfigError, match="did not answer"):
        measure(str(fake), probe=probe_interpreter, harness=REPO)


def test_a_session_is_given_only_python3_linked_to_the_recorded_one(tmp_path: Path) -> None:
    found = measure(str(BASE), probe=probe_interpreter, harness=REPO)
    directory = session_bin(tmp_path / "session", found)
    assert [p.name for p in directory.iterdir()] == ["python3"]
    assert (directory / "python3").readlink() == Path(found.path)
    require_same(found, probe=probe_interpreter, harness=REPO, install=None)
    with pytest.raises(RunConfigError, match="not the one this run recorded"):
        require_same(
            found.model_copy(update={"version": "2.7.0"}),
            probe=probe_interpreter,
            harness=REPO,
            install=None,
        )


def test_a_configuration_that_names_none_records_what_it_did_before() -> None:
    from orch_helpers import make_config

    cfg = make_config()
    assert cfg.role_python is None
    assert b"role_python" not in cfg.canonical_bytes()
    measured = measure(str(BASE), probe=probe_interpreter, harness=REPO)
    named = cfg.model_copy(update={"role_python": measured})
    assert b"role_python" in named.canonical_bytes()
    # Read back as a recorded run is: a field left out of the bytes as ``None`` reads as ``None``.
    recorded = {
        **json.loads(named.canonical_bytes()),
        "git_binary": None,
        "os_layer": None,
        "held_out": [],
        "held_out_canaries": [],
        "held_out_sha256": [],
        "withheld_whole": [],
        "network": "open",
        "network_enforced": None,
        "binary": None,
        "account": None,
        "queue_decisions": "record",
        "os_layer_absent": "refuse",
        "reviewers": "paired",
        "skills": "on",
        "hooks": "on",
        "ablation": False,
        "design_review": "off",
        "tool_environment": None,
        "tool_servers": None,
        "tool_search": "denied",
        "python_bytecode": "not_written",
        "parts_on_hand": "off",
        "review_compaction": "off",
        "assumptions": "off",
        "plan_review_effort": None,
        "plan_review_max_output_tokens": None,
        "review_repair_resumes": None,
        "sizing_restart": None,
        "accounting_mismatch": "halt",
        "review_input_bound": None,
        "review_earlier_sessions": None,
        "session_limit_end": None,
        "limits": {},
        "autonomy": "level4",
    }
    assert RunConfig.model_validate_json(json.dumps(recorded)).role_python == named.role_python
    assert isinstance(named.role_python, RolePython)


def _params(tmp_path: Path, role_python: object) -> object:
    import argparse
    import json

    from orch_helpers import make_config

    cfg = make_config()
    params = {
        "auth": cfg.auth,
        "gate_mode": cfg.gate_mode,
        "models": cfg.models.model_dump(),
        "bounds": cfg.bounds.model_dump(mode="json"),
        "token_ceiling": cfg.token_ceiling,
        "reportable": False,
        "effort": cfg.effort,
        "max_output_tokens": cfg.max_output_tokens,
        "thinking_display": cfg.thinking_display,
        "role_python": role_python,
        "tool_environment": None,
        "tool_servers": None,
        "tool_search": "denied",
        "python_bytecode": "not_written",
        "escalation_backend": "rules",
        "queue_decisions": "record",
        # The machine's layer is not this test's subject: allowed absent, for development.
        "os_layer_absent": "allow",
        "reviewers": "paired",
        "skills": "on",
        "hooks": "on",
        "ablation": False,
        "design_review": "off",
        "parts_on_hand": "off",
        "review_compaction": "off",
        "assumptions": "off",
        "held_out": [],
        "held_out_canaries": [],
        "held_out_sha256": [],
        "withheld_whole": [],
        "network": "open",
        "account": "a-test-account",
    }
    (tmp_path / "params.json").write_text(json.dumps(params))
    (tmp_path / "brief.md").write_text("brief\n")
    return argparse.Namespace(
        params=tmp_path / "params.json",
        brief=tmp_path / "brief.md",
        run_id="run-1",
        seed=7,
        target=tmp_path,
    )


def test_the_run_records_what_it_measured_never_what_the_parameters_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import physgate.orchestrator.cli as cli
    from physgate.oslayer.probe import Absent

    monkeypatch.setattr(cli, "binary_version", lambda: "2.1.283")
    monkeypatch.setattr(cli, "head_of", lambda *_: "c" * 40)
    # The OS layer is measured too, against the binary; not what this test is about.
    absent = Absent(reason="stand-in: not measured here")
    monkeypatch.setattr(cli, "judge_here", lambda **_: absent)
    monkeypatch.setattr(cli, "claude_binary", lambda: "/nonexistent/claude")
    monkeypatch.setattr(binaries, "measure", lambda _: STAND_IN_BINARY)
    cfg = cli._config(_params(tmp_path, str(BASE)), CREDENTIAL)  # type: ignore[arg-type]
    assert cfg.role_python == measure(str(BASE), probe=probe_interpreter, harness=REPO)
    claimed = {"path": str(BASE), "resolved": str(BASE), "version": "9.9", "prefix": "/"}
    with pytest.raises(RunConfigError, match="by its path"):
        cli._config(_params(tmp_path, claimed), CREDENTIAL)  # type: ignore[arg-type]
    with pytest.raises(RunConfigError):
        cli._config(_params(tmp_path, sys.executable), CREDENTIAL)  # type: ignore[arg-type]
