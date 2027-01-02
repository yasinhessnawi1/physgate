"""`physgate rerun RUN --compare-only RERUN` compares a rerun that is already on disk.

The command made a new run each time and compared that one, so a rerun that paused on the usage
limit and was taken to its end got no verdict. Here the two are compared from their records: the
checks a new rerun gets before it is made are made of the two records, nothing is run, and neither
directory is written into.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from observe_rig import FakeSession, Gate, drive, fake_run, start, target_repo

import physgate.orchestrator.decompose as decompose
from physgate.cli import main
from physgate.evaluation.observe.manifest import read_manifest
from physgate.orchestrator.budget import SessionEnd
from physgate.orchestrator.events import RestartReplanned
from physgate.orchestrator.ports import SessionReport, SessionRequest, SpawnHook
from physgate.orchestrator.role_python import RolePython
from physgate.orchestrator.run_config import HarnessState, RunAccount
from physgate.orchestrator.trajectory import Seal
from physgate.orchestrator.usage_limit import UsageLimit
from physgate.oslayer.probe import Present
from physgate.toolenv.record import Distribution, ToolEnvironment

BRIEF_SHA = hashlib.sha256(b"Build two modules.\n").hexdigest()
TOOLS = ToolEnvironment(
    interpreter="/opt/tools/bin/python3",
    resolved="/opt/tools/bin/python3.12",
    python_version="3.12.7",
    prefix="/opt/tools",
    distributions=(Distribution(name="numpy", version="2.1.0"),),
    native_tools=(),
    roots=("/opt/tools",),
    manifest_digest="d" * 64,
    entries=3,
    total_bytes=30,
)
PYTHON = RolePython(
    path="/opt/role/python3",
    resolved="/opt/role/python3.12",
    version="3.12.7",
    prefix="/opt/role",
    distributions=("numpy",),
)


@pytest.fixture(autouse=True)
def nothing_is_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """The binary is asked nothing, and no endpoint is named: the records say it all."""

    def asked(*_: object, **__: object) -> str:
        raise AssertionError("the binary was asked")

    monkeypatch.setattr(decompose, "binary_version", asked)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return target_repo(tmp_path)


def made(root: Path, repo: Path, run_id: str, **kwargs: Any) -> Path:  # noqa: ANN401
    overrides = {"brief_sha256": BRIEF_SHA, **kwargs.pop("overrides", {})}
    return fake_run(root, run_id, repo, overrides=overrides, **kwargs)


def paused_and_resumed(
    root: Path,
    repo: Path,
    run_id: str,
    resumed: dict[str, Any] | None = None,
    **overrides: Any,  # noqa: ANN401
) -> Path:
    """A run the usage limit paused in its first session, then taken on as ``resumed`` says."""
    cfg = start(root, run_id, repo, brief_sha256=BRIEF_SHA, **overrides)
    real = FakeSession.run

    def limited(
        self: FakeSession, request: SessionRequest, on_spawn: SpawnHook | None = None
    ) -> SessionReport:
        self.infra = {self.calls + 1}
        report = real(self, request, on_spawn)
        end = SessionEnd(outcome="infrastructure", cause="usage_limit")
        limit = UsageLimit(resets="1:20pm", resets_at="2026-11-13T12:20:00.000000Z")
        return report.model_copy(update={"end": end, "usage_limit": limit})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(FakeSession, "run", limited)
        assert drive(root, cfg, repo) == "halted"
    assert drive(root, cfg, repo, resume=True, **(resumed or {})) == "done"
    return root / run_id


def compared(
    capsys: pytest.CaptureFixture[str], recorded: Path, rerun: Path, more: tuple[str, ...] = ()
) -> tuple[int, dict[str, Any]]:
    capsys.readouterr()
    try:
        code = main(["rerun", str(recorded), "--compare-only", str(rerun), *more])
    except SystemExit as exc:
        pytest.fail(f"the command line was refused with {exc.code}: {capsys.readouterr().err}")
    except ValueError as exc:  # one that is no refusal leaves the command as Python's own error
        raise AssertionError("the command ended on an error of its own") from exc
    shown = capsys.readouterr()
    assert (shown.out == "") is (code == 2), shown
    return code, json.loads(shown.err if code == 2 else shown.out)


def everything(*roots: Path) -> dict[str, tuple[int, bytes]]:
    return {
        str(p): (p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else b"")
        for root in roots
        for p in sorted(root.rglob("*"))
    }


def test_a_rerun_on_disk_gets_its_verdict_and_nothing_is_written(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, again = made(tmp_path, repo, "run-a"), made(tmp_path, repo, "run-b")
    before = everything(run, again, repo)
    code, shown = compared(capsys, run, again)
    assert (code, shown["reproduced"], shown["rule"], shown["first"]) == (0, True, "exact", None)
    assert shown["recorded_manifest_id"] == read_manifest(run).manifest_id
    assert shown["rerun_manifest_id"] == read_manifest(again).manifest_id
    assert shown["rerun_ended"] is True
    assert everything(run, again, repo) == before


def test_a_rerun_on_disk_that_parts_is_not_reproduced(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = made(tmp_path, repo, "run-a")
    other = made(tmp_path, repo, "run-b", session_content={1: "x = 2\n"})
    code, shown = compared(capsys, run, other)
    assert (code, shown["reproduced"], shown["rule"]) == (1, False, "exact")
    assert shown["first"] is not None


def test_a_rerun_that_paused_and_was_resumed_is_judged_by_the_exact_rule_there_is(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """That rule counts the pause as a difference, and the answer says that nothing else parts."""
    run = made(tmp_path, repo, "run-a")
    code, shown = compared(capsys, run, paused_and_resumed(tmp_path, repo, "run-b"))
    assert (code, shown["rule"], shown["reproduced"]) == (1, "exact_to_resume", False)
    assert shown["decisions"]["rerun"] == '"infrastructure"'
    assert shown["same_beside_stops"] is True
    note = " ".join(n for n in shown["notes"] if "the same decision steps" in n)
    # What the sentence covers is said in it: the other records are scored at the exact level alone.
    assert "the ledger, the queue, the journal and the git trees" in note


def test_a_rerun_on_a_real_model_that_paused_and_was_resumed_is_reproduced_and_it_is_said(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real: dict[str, Any] = {"endpoint": "default"}
    run = made(tmp_path, repo, "run-a", overrides=real)
    code, shown = compared(capsys, run, paused_and_resumed(tmp_path, repo, "run-b", **real))
    assert (code, shown["rule"], shown["reproduced"]) == (0, "decisions", True)
    assert [p["kind"] for p in shown["pauses_rerun"]] == ["usage_limit"]
    assert any("left out" in note and "usage limit" in note for note in shown["notes"])
    # Nothing is left that only a stop explains, so the sentence on that is not said.
    assert not any("the same decision steps" in note for note in shown["notes"])


def test_a_resumed_rerun_that_wrote_other_bytes_is_not_said_to_part_at_its_pause_alone(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """It decided the same. Without its pause the exact rule would not call it reproduced either."""
    other = {"session_content": {1: "x = 2\n"}}
    run = made(tmp_path, repo, "run-a")
    code, shown = compared(capsys, run, paused_and_resumed(tmp_path, repo, "run-b", resumed=other))
    assert (code, shown["rule"]) == (1, "exact_to_resume")
    assert shown["exact"]["git"] is not None
    assert shown["same_beside_stops"] is False
    assert not any("the same decision steps" in note for note in shown["notes"])


def test_a_resumed_rerun_that_decided_otherwise_is_not_said_to_part_at_its_pause_alone(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real = {"endpoint": "default"}
    run = made(tmp_path, repo, "run-a", overrides=real, gate=Gate(fail_on={1}))
    code, shown = compared(
        capsys, run, paused_and_resumed(tmp_path, repo, "run-b", endpoint="default")
    )
    assert (code, shown["same_beside_stops"]) == (1, False)
    assert not any("the same decision steps" in note for note in shown["notes"])


@pytest.mark.parametrize("how", ["itself", "a_link_to_itself", "a_copy", "a_copy_renamed"])
def test_a_run_is_not_compared_with_itself_or_a_copy_of_itself(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    run, other = made(tmp_path, repo, "run-a"), tmp_path / "other"
    if how == "itself":
        other = run
    elif how == "a_link_to_itself":
        other.symlink_to(run)
    else:
        shutil.copytree(run, other, symlinks=True)
    if how == "a_copy_renamed":
        # Another run id throughout its records, as a hand could write it.
        config = (other / "run.json").read_bytes().replace(b"run-a", b"run-z")
        old = hashlib.sha256((run / "run.json").read_bytes()).hexdigest()
        (other / "run.json").write_bytes(config)
        log = (other / "events.jsonl").read_text().replace("run-a", "run-z")
        log = log.replace(old, hashlib.sha256(config).hexdigest())
        (other / "events.jsonl").write_text(log)
    code, said = compared(capsys, run, other)
    assert code == 2
    expected = {
        "itself": "with itself",
        "a_link_to_itself": "with itself",
        "a_copy": "hold one run",
        "a_copy_renamed": "is a copy of the recorded one",
    }
    assert expected[how] in said["error"]


#: What a rerun is held to, by what the second run has of it that the recorded one has not.
OTHER: dict[str, tuple[dict[str, Any], str]] = {
    "brief": ({"brief_sha256": "b" * 64}, "its brief is another"),
    "harness": (
        {"harness": HarnessState(commit="1" * 40, clean=True, uncommitted_sha256=None)},
        "its harness checkout is another",
    ),
    "target": ({"target_head": "2" * 40}, "its target's head is another"),
    "endpoint": ({"endpoint": "http://127.0.0.1:10"}, "its endpoint is another"),
    "binary": ({"claude_version": "2.1.301"}, "its binary's version is another"),
    "tools": ({"tool_environment": TOOLS}, "its tool environment is another"),
    "python": ({"role_python": PYTHON}, "its role interpreter is another"),
    "seed": ({"seed": 2}, "its seed is another"),
    "parameter": ({"token_ceiling": 90_000}, "other parameters"),
}


def rewritten(run: Path, fields: dict[str, Any]) -> Path:
    """The run with ``fields`` of its configuration changed, its first line naming the new one."""
    config = read_manifest(run).config.model_copy(update=fields)
    (run / "run.json").write_bytes(config.canonical_bytes())
    log = run / "events.jsonl"
    first, rest = log.read_text().split("\n", 1)
    line = {**json.loads(first), "config_sha256": config.sha256()}
    log.write_text(json.dumps(line, separators=(",", ":")) + "\n" + rest)
    return run


@pytest.mark.parametrize("what", OTHER)
def test_a_second_run_from_other_inputs_is_no_rerun(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str], what: str
) -> None:
    fields, says = OTHER[what]
    run, again = made(tmp_path, repo, "run-a"), made(tmp_path, repo, "run-b")
    code, said = compared(capsys, run, rewritten(again, fields))
    assert code == 2 and says in said["error"], said
    if what == "parameter":
        assert said["changed"] == "token_ceiling"


def test_what_the_records_do_not_hold_is_named_and_what_they_hold_is_not(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, again = (made(tmp_path, repo, name) for name in ("run-a", "run-b"))
    code, shown = compared(capsys, run, again)
    assert code == 0
    names = ("tool environment", "role interpreter", "account")
    assert [n for n in names if any(n in one for one in shown["not_recorded"])] == list(names)
    assert any("do not hold" in note and "role interpreter" in note for note in shown["notes"])
    held = {
        "role_python": PYTHON,
        "account": RunAccount(name="main", token_sha256_prefix="a" * 12),
    }
    code, shown = compared(capsys, rewritten(run, held), rewritten(again, held))
    assert code == 0
    assert [n for n in names if any(n in one for one in shown["not_recorded"])] == [names[0]]


def test_a_harness_with_no_commit_is_named_as_not_recorded(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, again = (made(tmp_path, repo, name) for name in ("run-a", "run-b"))
    for commit in (None, "1" * 40):
        state = HarnessState(commit=commit, clean=commit is not None, uncommitted_sha256=None)
        for one in (run, again):
            rewritten(one, {"harness": state})
        _, shown = compared(capsys, run, again)
        assert ("the harness's commit" in shown["not_recorded"]) is (commit is None)


@pytest.mark.parametrize("which", ["recorded", "rerun"])
def test_a_run_a_person_restarted_a_module_of_is_refused_on_either_side(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str], which: str
) -> None:
    runs = {"recorded": made(tmp_path, repo, "run-a"), "rerun": made(tmp_path, repo, "run-b")}
    log = runs[which] / "events.jsonl"
    last = json.loads(log.read_text().splitlines()[-1])
    line = RestartReplanned(
        ts=last["ts"],
        seq=last["seq"] + 1,
        run_id=last["run_id"],
        gate_mode=last["gate_mode"],
        subtask_id="s1-af41ca",
        number=1,
        session_id="again",
        model=None,
        num_turns=0,
        prompt_sha256="a" * 64,
        prompt_bytes=1,
        stream_seal=Seal(sha256="a" * 64, length=1),
        brief_sha256=BRIEF_SHA,
        proposal_sha256="a" * 64,
        by="a person",
        note_sha256="a" * 64,
        cause="no_result",
        detail="the call gave none",
    )
    with log.open("a") as out:
        out.write(line.model_dump_json() + "\n")
    code, said = compared(capsys, runs["recorded"], runs["rerun"])
    assert code == 2 and "restarted a module" in said["error"]
    assert said["run_id"] == ("run-a" if which == "recorded" else "run-b")


def test_what_a_new_rerun_is_made_from_is_refused_beside_it(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, again = made(tmp_path, repo, "run-a"), made(tmp_path, repo, "run-b")
    for flag in ("--brief", "--run-id", "--run-dir", "--target", "--install", "--review-root"):
        code, said = compared(capsys, run, again, (flag, "x"))
        assert (code, said.get("refused")) == (2, flag)


def test_a_new_rerun_still_needs_every_option_it_is_made_from(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = made(tmp_path, repo, "run-a")
    with pytest.raises(SystemExit) as left:
        main(["rerun", str(run), "--brief", "b", "--run-id", "r", "--target", "t"])
    assert left.value.code == 2
    assert "required: --run-dir, --install, --review-root" in capsys.readouterr().err


def test_the_help_says_the_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["rerun", "--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert "0, reproduced; 1, not reproduced; 2, no verdict" in said


def test_what_a_rerun_measures_again_is_said_and_not_refused(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, again = made(tmp_path, repo, "run-a"), made(tmp_path, repo, "run-b")
    layers = [Present(mechanism="seatbelt", claude_version=v) for v in ("2.1.272", "2.1.273")]
    rewritten(run, {"os_layer": layers[0]})
    code, shown = compared(capsys, run, rewritten(again, {"os_layer": layers[1]}))
    assert code == 1  # at the exact level the configurations are compared whole
    assert shown["measured_otherwise"] == ["the OS layer"]
    assert any("the OS layer" in note and "measures again" in note for note in shown["notes"])


def test_an_account_is_held_by_its_name_and_not_by_its_credential(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real = {"endpoint": "default"}
    run, again = (made(tmp_path, repo, name, overrides=real) for name in ("run-a", "run-b"))
    rewritten(run, {"account": RunAccount(name="main", token_sha256_prefix="a" * 12)})
    code, shown = compared(capsys, run, again)  # one record names it and the other does not
    assert (code, "the account" in shown["not_recorded"]) == (0, True)
    rewritten(again, {"account": RunAccount(name="main", token_sha256_prefix="b" * 12)})
    assert compared(capsys, run, again)[0] == 0
    rewritten(again, {"account": RunAccount(name="other", token_sha256_prefix="a" * 12)})
    code, said = compared(capsys, run, again)
    assert (code, said.get("changed")) == (2, "account")


def test_a_copy_with_no_session_in_it_is_known_by_when_it_began(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("run-a", "run-b"):
        start(tmp_path, name, repo, brief_sha256=BRIEF_SHA)
    first, second = (tmp_path / name / "events.jsonl" for name in ("run-a", "run-b"))
    began = json.loads(first.read_text().splitlines()[0])["ts"]
    other = json.loads(second.read_text().splitlines()[0])["ts"]
    assert "has not ended" in compared(capsys, first.parent, second.parent)[1]["error"]
    second.write_text(second.read_text().replace(other, began, 1))
    code, said = compared(capsys, first.parent, second.parent)
    assert code == 2 and "is a copy of the recorded one" in said["error"]


MEASURED_AGAIN = ("the git program", "the OS layer", "the binary's own bytes")


def test_what_a_rerun_measures_again_and_a_record_lacks_is_not_said_to_differ(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, again = made(tmp_path, repo, "run-a"), made(tmp_path, repo, "run-b")
    lacking = {"git_binary": None, "os_layer": None, "binary": None}
    for one in (run, again):
        rewritten(one, lacking)
    _, shown = compared(capsys, run, again)
    assert [n for n in shown["not_recorded"] if n in MEASURED_AGAIN] == list(MEASURED_AGAIN)
    layer = Present(mechanism="seatbelt", claude_version="2.1.272")
    _, shown = compared(capsys, run, rewritten(again, {"os_layer": layer}))
    assert "the OS layer" in shown["not_recorded"] and shown["measured_otherwise"] == []
    _, shown = compared(capsys, rewritten(run, {"os_layer": layer}), again)
    assert "the OS layer" not in shown["not_recorded"]
    # An open network has no limit to enforce, and its record lacks nothing.
    limit = "whether the network limit is enforced"
    assert limit not in shown["not_recorded"]
    for one in (run, again):
        rewritten(one, {**lacking, "network": "none"})
    assert limit in compared(capsys, run, again)[1]["not_recorded"]


def test_a_line_cut_short_at_the_end_of_an_ended_run_s_log_is_no_part_of_it(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, again = made(tmp_path, repo, "run-a"), made(tmp_path, repo, "run-b")
    with (again / "events.jsonl").open("ab") as out:
        out.write(b'{"kind":"resu')
    assert compared(capsys, run, again)[0] == 0


@pytest.mark.parametrize(
    ("record", "cut"),
    [("ledger.jsonl", b'{"kind":"'), ("ledger.jsonl", b"\xff"), ("store/journal.jsonl", b"\xff")],
    ids=["a_ledger_cut_short", "a_ledger_not_text", "a_journal_not_text"],
)
def test_a_record_that_cannot_be_read_gives_no_verdict(
    tmp_path: Path, repo: Path, capsys: pytest.CaptureFixture[str], record: str, cut: bytes
) -> None:
    """An error that left the command as it is would exit 1, which says not reproduced."""
    run, again = made(tmp_path, repo, "run-a"), made(tmp_path, repo, "run-b")
    with (again / record).open("ab") as out:
        out.write(cut)
    code, said = compared(capsys, run, again)
    assert code == 2 and said["path"] == str(again / record)
