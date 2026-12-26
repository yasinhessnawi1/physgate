"""A re-plan's call is refused where a resume of its run is refused, and is then not spent.

``restart-role --replan`` and the level 5 rule make one paid call that is part of the run. A
resume refuses an account, an endpoint, a harness checkout or a binary other than the run
recorded. The call is held to the same four, by the resume's own checks, before its directory is
made: the person puts the shell right and asks again.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from orch_helpers import CLEAN_HARNESS, MEASURED_HARNESS
from test_a_person_s_restart_may_re_plan_its_module_once import Endpoint, _rejected, _replan, _store

import physgate.orchestrator.cli as orchestrator_cli
import physgate.orchestrator.replan as replan
from physgate.orchestrator import binaries
from physgate.orchestrator.autopilot import default_ports
from physgate.orchestrator.credentials import Credential, fingerprint
from physgate.orchestrator.events import CredentialReplaced, Resumed, read_events
from physgate.orchestrator.exceptions import RunConfigError

FIRST, SECOND = "sk-ant-scripted-first", "sk-ant-scripted-second"


def _print(secret: str) -> str:
    return fingerprint(Credential(mode="api_key", secret=secret))


class Reached(Exception):  # noqa: N818 - where the binary would be started
    """Every check passed: the call would be made now."""


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Any]:
    """Ask for the re-plan's call through the command's own caller, in the shell ``env`` gives.

    Gives why it was refused, or ``reached`` where the binary would be started.
    """
    binary = tmp_path / "claude"
    binary.write_text("the build the run recorded\n")
    binary.chmod(0o755)
    monkeypatch.setattr(orchestrator_cli, "claude_binary", lambda: str(binary))

    def reached(*_args: object, **_kwargs: object) -> object:
        raise Reached

    monkeypatch.setattr(orchestrator_cli, "invoke", reached)
    rig = _rejected(
        tmp_path / "run",
        account={"name": "seat-1", "token_sha256_prefix": _print(FIRST)},
        binary=binaries.measure(str(binary)),
        harness=MEASURED_HARNESS,
    )

    def ask(env: dict[str, str], *, ports: bool = False, change_binary: bool = False) -> str:
        if change_binary:
            binary.write_text("another build under the same version\n")
        given = {"ANTHROPIC_API_KEY": FIRST, **env}
        caller = (
            default_ports(tmp_path, rig.run_dir, given).caller
            if ports
            else orchestrator_cli._replan_caller(given, rig.run_dir)
        )
        store = _store(rig)
        shown = _replan(rig, store, Endpoint())
        before = (rig.run_dir / "events.jsonl").read_bytes()
        said = "not refused"
        try:
            _replan(rig, store, Endpoint(), dry_run=False, sha256=shown.bound.sha256, caller=caller)
        except Reached:
            said = "reached"
        except RunConfigError as refused:
            said = str(refused)
        # Nothing is spent by a refusal: no call's directory, and nothing on the log.
        assert not replan.call_dir(rig.run_dir, "s2", 1).exists()
        assert (rig.run_dir / "events.jsonl").read_bytes() == before
        return said

    return ask


@pytest.mark.parametrize("ports", [False, True], ids=["a person's command", "the level 5 rule"])
def test_the_call_is_reached_on_what_the_run_recorded(run: Callable[..., str], ports: bool) -> None:
    assert run({}, ports=ports) == "reached"


@pytest.mark.parametrize("ports", [False, True], ids=["a person's command", "the level 5 rule"])
@pytest.mark.parametrize(
    ("env", "changed", "why"),
    [
        pytest.param(
            {"ANTHROPIC_API_KEY": SECOND}, None, "credential is not the one", id="another account"
        ),
        pytest.param(
            {"ANTHROPIC_BASE_URL": "https://elsewhere.example"},
            None,
            "endpoint differs",
            id="another endpoint",
        ),
        pytest.param({}, "harness", "harness checkout differs", id="another checkout"),
        pytest.param({}, "binary", "binary differs", id="another build of the binary"),
    ],
)
def test_the_call_is_refused_where_a_resume_is_and_not_spent(
    run: Callable[..., str],
    monkeypatch: pytest.MonkeyPatch,
    ports: bool,
    env: dict[str, str],
    changed: str | None,
    why: str,
) -> None:
    if changed == "harness":
        monkeypatch.setattr(orchestrator_cli, "harness_state", lambda _root: CLEAN_HARNESS)
    assert why in run(env, ports=ports, change_binary=changed == "binary")


def test_the_account_is_the_one_a_person_s_word_put_in_place(
    run: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    word = CredentialReplaced(was=_print(FIRST), now=_print(SECOND), by="a person")
    resumed = Resumed.model_construct(credential_replaced=word)  # type: ignore[call-arg]
    monkeypatch.setattr(orchestrator_cli, "read_events", lambda path: [*read_events(path), resumed])
    assert run({"ANTHROPIC_API_KEY": SECOND}) == "reached"
    assert "credential is not the one" in run({"ANTHROPIC_API_KEY": FIRST})
