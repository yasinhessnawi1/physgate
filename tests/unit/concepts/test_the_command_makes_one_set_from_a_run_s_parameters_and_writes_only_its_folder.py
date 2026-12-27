"""The command makes one set from a run's parameters, and writes its folder and nothing else.

``python -m physgate.concepts propose`` takes a brief, a run's parameters file, how many
alternatives, a seed and a fresh folder, all explicit. Its calls are configured as a new run's
first call is: what can be measured is measured and overrules the parameters, the configuration
is a run's field by field, and parameters that are no complete configuration are refused before
anything is spent. The credential is read only from the environment the command is given. It
ends 0 when every call was made, 1 on a canary, the waiting status on the account's usage limit,
and 2 on a refusal. A set is never made in or beside a run's folder.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from concepts_command_rig import ENVIRON, measured_here, params_of, run_command
from concepts_rig import FIRST, FIRST_INTEGRATED, INTEGRATED_ROLES, SECOND, SECRET, SEED, stream

import physgate.concepts.cli as concepts_cli
import physgate.orchestrator.cli as run_command_line
import physgate.orchestrator.decompose as decompose
from physgate.concepts.record import RECORD_NAME, read_set
from physgate.concepts.settings import NO_TARGET, call_config
from physgate.orchestrator.credentials import LOGIN_FILE, Credential, fingerprint
from physgate.orchestrator.decompose import REGISTER_RECORDS
from physgate.orchestrator.run_config import harness_root, harness_state
from physgate.orchestrator.trajectory import seal
from physgate.orchestrator.usage_limit import UsageLimit
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT
from physgate.oslayer.probe import Absent

HELD_OUT = "0123456789abcdef0123456789abcdef"


def _tree(top: Path) -> set[str]:
    return {str(path.relative_to(top)) for path in top.rglob("*")}


def test_it_makes_the_set_prints_one_line_and_writes_only_the_set_s_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    measured_here(monkeypatch, tmp_path)
    (tmp_path / "brief.md").write_text("placeholder\n")
    (tmp_path / "params.json").write_text("{}\n")
    before = _tree(tmp_path)
    ran = run_command(
        tmp_path,
        monkeypatch,
        capsys,
        stream(FIRST_INTEGRATED),
        stream(None),
        params=params_of(INTEGRATED_ROLES),
    )
    assert ran.code == 0, ran.err
    assert _tree(tmp_path) - before - {"sets"} == {
        entry for entry in _tree(tmp_path) if entry.startswith("sets/")
    }
    record = read_set(ran.folder)
    assert record.set_id == "set-a" and record.seed == SEED
    assert record.brief_sha256 == hashlib.sha256(ran.brief.read_bytes()).hexdigest()
    assert record.params_sha256 == hashlib.sha256(ran.params.read_bytes()).hexdigest()
    assert record.model == "claude-opus-5-5" and record.roles == INTEGRATED_ROLES
    assert record.harness == harness_state(harness_root())
    assert [one.status for one in record.alternatives] == ["proposed", "failed"]
    assert record.alternatives[0].proposed is not None
    assert record.alternatives[0].proposed.coverage.state == "shown"
    assert ran.said == {
        "set_id": "set-a",
        "record": str(ran.folder / RECORD_NAME),
        "asked": 2,
        "alternatives": [
            {"index": 1, "status": "proposed", "session_id": record.alternatives[0].session_id},
            {"index": 2, "status": "failed", "session_id": record.alternatives[1].session_id},
        ],
        "stopped_on": None,
        "note": (
            "shown, not measured: a set of alternatives is not a run and no number in it is a "
            "result"
        ),
    }
    # The dummy secret is in no file the command left.
    for path in ran.folder.rglob("*"):
        if path.is_file():
            assert SECRET.encode() not in path.read_bytes(), path


def test_the_calls_are_configured_as_a_new_run_s_and_what_is_measured_overrules_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    measured_here(monkeypatch, tmp_path)
    credential = Credential(mode="api_key", secret=SECRET)
    claimed = params_of(
        claude_version="0.0.1",
        harness={"commit": "d" * 40, "clean": True, "uncommitted_sha256": None},
        target_head="e" * 40,
        run_id="another-name",
        seed=999,
        role_python="/usr/bin/python3",
    )
    config = call_config(
        claimed,
        set_id="set-a",
        seed=SEED,
        brief_sha256="a" * 64,
        credential=credential,
        base_url=None,
    )
    assert (config.run_id, config.seed, config.claude_version) == ("set-a", SEED, "2.1.322")
    assert config.harness == harness_state(harness_root())
    # No target and no role session: a stated stand-in and nothing measured for either.
    assert config.target_head == NO_TARGET == "0" * 40
    assert config.role_python is None and config.tool_environment is None
    assert config.account is not None
    assert config.account.token_sha256_prefix == fingerprint(credential)
    assert config.binary is not None and config.git_binary is not None
    assert config.os_layer is not None and config.endpoint == "default"


#: Parameters that claim, wrongly and validly, each fact a run measures for itself.
CLAIMED: dict[str, Any] = {
    "claude_version": "0.0.1",
    "harness": {"commit": "d" * 40, "clean": True, "uncommitted_sha256": None},
    "target_head": "e" * 40,
    "run_id": "another-name",
    "seed": 999,
    "brief_sha256": "f" * 64,
    "endpoint": "https://claimed.example",
    "git_binary": None,
    "os_layer": None,
    "network_enforced": True,
    "tool_servers": None,
    "binary": {"sha256": "1" * 64, "platform": "linux-x64"},
    "tool_search": "offered",
    "python_bytecode": "written",
    "account": "seat-9",
}


@pytest.mark.parametrize("claimed", [{}, CLAIMED], ids=["plain", "claiming every measured fact"])
def test_the_set_s_configuration_is_a_run_s_field_by_field_but_for_the_target_s_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, claimed: dict[str, Any]
) -> None:
    # Both are built from one parameters file, with the same stand-ins for what only the pinned
    # binary on this machine can be measured for. A field one of them measures, overrules or
    # leaves to the parameters and the other does not shows here as a difference.
    measured_here(monkeypatch, tmp_path)
    binary = tmp_path / "claude"
    monkeypatch.setattr(run_command_line, "claude_binary", lambda: str(binary))
    monkeypatch.setattr(run_command_line, "binary_version", lambda found=None: "2.1.322")
    monkeypatch.setattr(
        run_command_line,
        "judge_here",
        lambda **_: Absent(reason="no layer is probed in a unit row"),
    )
    monkeypatch.setattr(run_command_line, "head_of", lambda repo, ref: "9" * 40)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    credential = Credential(mode="api_key", secret=SECRET)
    params = params_of(**claimed)
    (tmp_path / "params.json").write_text(json.dumps(params))
    (tmp_path / "brief.md").write_text("a brief\n")
    a_run_s = run_command_line._config(
        argparse.Namespace(
            params=tmp_path / "params.json",
            run_id="set-a",
            seed=SEED,
            brief=tmp_path / "brief.md",
            target=tmp_path / "target",
            run_dir=tmp_path / "run",
        ),
        credential,
    ).model_dump(mode="json")
    the_set_s = call_config(
        params,
        set_id="set-a",
        seed=SEED,
        brief_sha256=hashlib.sha256(b"a brief\n").hexdigest(),
        credential=credential,
        base_url=None,
    ).model_dump(mode="json")
    # A set has no target: git's null id stands where a run records its target's head.
    assert (a_run_s.pop("target_head"), the_set_s.pop("target_head")) == ("9" * 40, NO_TARGET)
    differing = {
        name: (a_run_s.get(name), the_set_s.get(name))
        for name in sorted({*a_run_s, *the_set_s})
        if a_run_s.get(name) != the_set_s.get(name)
    }
    assert differing == {}
    # And nothing claimed was taken: each fact is the one measured.
    for name, value in claimed.items():
        if name not in ("git_binary", "os_layer", "tool_servers"):
            assert the_set_s.get(name, NO_TARGET) != value, name
    assert the_set_s["git_binary"] is not None and the_set_s["os_layer"] is not None


@pytest.mark.parametrize("claimed", [True, False])
def test_a_network_enforcement_the_parameters_claim_is_not_taken_and_the_set_is_made(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    claimed: bool,  # noqa: FBT001 - the parameter of the row
) -> None:
    # An open network is not one the OS layer enforces: the set's configuration records that,
    # measured, whatever the file says; a value taken from the file would be refused by the
    # configuration's own check and no set made.
    ran = run_command(
        tmp_path,
        monkeypatch,
        capsys,
        stream(FIRST),
        params=params_of(network="open", network_enforced=claimed),
    )
    assert ran.code == 0, ran.err
    assert ran.folder.is_dir()


@pytest.mark.parametrize("record", sorted(REGISTER_RECORDS))
def test_a_set_s_folder_in_or_beside_a_run_s_folder_is_refused_and_not_made(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    record: str,
) -> None:
    root = tmp_path / "runs"
    run = root / "r1-0001-1"
    run.mkdir(parents=True)
    (run / record).write_text("{}\n")
    for out in (root / "set-a", run / "set-a", run / "target" / "sets" / "set-a"):
        ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=out)
        assert "the set's folder lies" in _refused(ran), out
        assert "under no run root" in ran.error["error"] and not out.exists()
    # Through a link above it too: the disk follows it when the folder's ancestors are asked.
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "linked").symlink_to(root)
    linked = run_command(
        tmp_path, monkeypatch, capsys, stream(FIRST), out=tmp_path / "plain" / "linked" / "set-b"
    )
    assert "the set's folder lies" in _refused(linked) and not (root / "set-b").exists()


def test_a_set_s_folder_beside_other_sets_and_plain_folders_is_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    first = run_command(tmp_path, monkeypatch, capsys, stream(FIRST))
    (first.folder.parent / "notes").mkdir()
    second = run_command(
        tmp_path, monkeypatch, capsys, stream(SECOND), out=first.folder.parent / "set-b"
    )
    assert (first.code, second.code) == (0, 0), second.err


def _refused(ran: Any) -> str:  # noqa: ANN401 - the rig's run
    assert ran.code == 2, (ran.code, ran.out, ran.err)
    assert ran.binary.spawns == [], "a call was spent on a refused command"
    assert ran.out == ""
    return str(ran.error["error"])


@pytest.mark.parametrize("count", [0, 10, -1])
def test_a_count_outside_one_to_nine_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], count: int
) -> None:
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), count=count)
    assert "1 to 9" in _refused(ran) and not ran.folder.exists()


def test_nine_is_taken_and_spends_nine_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = run_command(tmp_path, monkeypatch, capsys, *([stream(None)] * 9))
    assert ran.code == 0 and len(ran.binary.spawns) == 9
    assert len(read_set(ran.folder).alternatives) == 9


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"gate_mode": None}, "not a complete configuration"),
        ({"reviewers": "committee"}, "not a complete configuration"),
        ({"auth": "password"}, "not a complete configuration"),
        ({"escalation_backend": None}, "escalation backend"),
        ({"account": None}, "account"),
    ],
)
def test_parameters_that_are_no_complete_configuration_of_a_new_run_are_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    changed: dict[str, Any],
    said: str,
) -> None:
    given = params_of(**changed)
    if changed == {"gate_mode": None}:
        del given["gate_mode"]
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), params=given)
    assert said in _refused(ran) and not ran.folder.exists()


def test_a_role_the_register_does_not_hold_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = run_command(
        tmp_path, monkeypatch, capsys, stream(FIRST), params=params_of(("control", "alchemy"))
    )
    assert "role register" in _refused(ran) and not ran.folder.exists()


def test_the_credential_is_read_only_from_the_environment_the_command_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-the-process-s-own-never-read")
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), environ={})
    assert "ANTHROPIC_API_KEY is not set" in _refused(ran)
    assert not ran.folder.exists()


@pytest.mark.parametrize("name", ["set a", "set.json", "x" * 65, "sets/"])
def test_a_folder_not_named_as_a_run_is_named_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    out = tmp_path / "elsewhere" / name if name != "sets/" else tmp_path / "bad.name"
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=out)
    assert "named as a run is" in _refused(ran) and not out.exists()


def test_a_folder_that_holds_something_is_refused_and_left_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    first = run_command(tmp_path, monkeypatch, capsys, stream(FIRST))
    assert first.code == 0
    kept = (first.folder / RECORD_NAME).read_bytes()
    again = run_command(tmp_path, monkeypatch, capsys, stream(SECOND))
    assert "written once" in _refused(again)
    assert (first.folder / RECORD_NAME).read_bytes() == kept
    link = tmp_path / "sets" / "linked"
    link.symlink_to(first.folder)
    linked = run_command(tmp_path, monkeypatch, capsys, stream(SECOND), out=link)
    assert "a link or a file" in _refused(linked)


def test_an_empty_folder_is_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "ready"
    out.mkdir()
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=out)
    assert ran.code == 0 and (out / RECORD_NAME).is_file()


def test_what_a_killed_set_left_of_its_credential_is_removed_before_the_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "killed"
    left = out / "alternatives" / "01" / "config" / LOGIN_FILE
    left.parent.mkdir(parents=True)
    left.write_text(json.dumps({"token": SECRET}))
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=out)
    assert "written once" in _refused(ran)
    assert not left.exists(), "the credential a killed call left is still on disk"
    assert left.parent.is_dir()


def test_a_file_error_ends_the_command_as_refused_and_never_with_the_status_of_a_canary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    closed = tmp_path / "closed"
    closed.mkdir()
    closed.chmod(0o500)
    try:
        ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=closed / "a-set")
    except OSError as error:
        pytest.fail(f"the file error ended the command by itself: {error}")
    finally:
        closed.chmod(0o700)
    assert "Permission denied" in _refused(ran)


def test_a_disk_that_fails_after_the_calls_ends_as_refused_and_says_what_was_not_cleared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def full(*_: object, **__: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(concepts_cli, "propose", full)
    monkeypatch.setattr(concepts_cli, "remove_own", lambda folder: 1)
    try:
        ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST))
    except OSError as error:
        pytest.fail(f"the file error ended the command by itself: {error}")
    assert "No space left" in _refused(ran)
    assert ran.error["calls_not_cleared"] == "1"


def test_a_canary_in_a_stream_ends_the_command_with_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = run_command(
        tmp_path,
        monkeypatch,
        capsys,
        stream(FIRST, said=f"it read {HELD_OUT}"),
        stream(SECOND),
        params=params_of(held_out_canaries=[HELD_OUT]),
    )
    assert ran.code == 1 and len(ran.binary.spawns) == 1
    assert ran.said["stopped_on"] == "canary_seen"
    assert [one["status"] for one in ran.said["alternatives"]] == ["withheld"]
    assert read_set(ran.folder).alternatives[0].canary == "held_out"


def test_the_account_s_usage_limit_stops_the_set_and_ends_as_a_run_waiting_for_it_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real = decompose.call
    made: list[str] = []

    def limited(brief: str, **given: Any) -> decompose.Outcome:  # noqa: ANN401 - the call's own
        outcome = real(brief, **given)
        made.append(outcome.session_id)
        if len(made) < 2:
            return outcome
        # The second call as one the limit stopped: the call's own record of that end.
        data = (given["workdir"] / "stdout.jsonl").read_bytes()
        return outcome.model_copy(
            update={
                "ok": False,
                "cause": "usage_limit",
                "detail": "the call ended on the account's usage limit",
                "plan": None,
                "usage_limit": UsageLimit(resets="1:20pm (Europe/Oslo)"),
                "stream_seal": seal(data),
            }
        )

    monkeypatch.setattr(decompose, "call", limited)
    ran = run_command(
        tmp_path, monkeypatch, capsys, stream(FIRST), stream(SECOND), stream(FIRST), count=3
    )
    assert ran.code == EXIT_WAITING_FOR_LIMIT
    assert len(made) == 2 and len(ran.binary.spawns) == 2, "a call was spent after the limit"
    record = read_set(ran.folder)
    assert record.stopped_on == "usage_limit" and record.asked.value == 3
    assert [one.status for one in record.alternatives] == ["proposed", "failed"]
    assert record.alternatives[1].failed is not None
    assert record.alternatives[1].failed.cause == "usage_limit"


def test_the_environment_given_is_a_dummy_and_no_real_variable_is_named() -> None:
    assert ENVIRON == {"ANTHROPIC_API_KEY": SECRET} and "dummy" in SECRET
