"""A call is one turn with no tool, and gives an answer only from a finished call.

Each turn of an interview is one call through the pinned binary: no tool but the structured
answer, one turn, no tool server, a fresh folder of the call's own, the prompt on standard
input. Its stream is written into that folder, sealed, and only then judged: an answer is taken
only from a call that finished in time, whose answer the binary did not refuse, whose model did
not decline, whose stream holds nothing after its result, and that the model asked for
answered. Anything else is a call that gave no answer, recorded under its cause.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import uuid
from pathlib import Path
from typing import Any

import pytest
from collaborator_rig import (
    BINARY,
    BRIEF,
    BRIEF_SHA256,
    FIRST_MESSAGE,
    KEY,
    MODEL,
    SECOND_MESSAGE,
    VERSION,
    ask,
    hold,
    propose,
    stand_in_binary,
    stream,
)

from physgate.collaborator import call
from physgate.collaborator.call import CAUSES, CallSettings
from physgate.collaborator.record import RECORD_NAME, read_ended_record
from physgate.collaborator.schema import answer_schema
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.exceptions import InvocationError
from physgate.orchestrator.invocation import NO_TOOL_SERVERS
from physgate.orchestrator.trajectory import read_sealed

SETTINGS = CallSettings(
    model=MODEL,
    effort="high",
    claude_version=VERSION,
    max_output_tokens=32_000,
    max_retries=0,
    wall_clock_s=600.0,
)


def _asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Any, **changed: Any) -> Any:  # noqa: ANN401
    binary = stand_in_binary(monkeypatch, answer)
    given: dict[str, Any] = {
        "schema": answer_schema(),
        "settings": SETTINGS,
        "workdir": tmp_path / "0001",
        "credential": Credential(mode="api_key", secret=KEY),
        "base_url": None,
        "session_id": str(uuid.uuid4()),
    }
    given.update(changed)
    return call.ask("the prompt\n", **given), binary


def test_the_call_is_made_as_the_run_s_one_decomposition_call_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = str(uuid.uuid4())
    answered, binary = _asked(tmp_path, monkeypatch, stream(ask()), session_id=session)

    (spawn,) = binary.spawns
    argv = spawn["argv"]
    assert argv[:2] == [BINARY, "-p"]
    for flag, value in (
        ("--tools", ""),
        ("--max-turns", "1"),
        ("--setting-sources", ""),
        ("--mcp-config", NO_TOOL_SERVERS),
        ("--json-schema", answer_schema()),
        ("--model", MODEL),
        ("--effort", "high"),
        ("--session-id", session),
    ):
        assert argv[argv.index(flag) + 1] == value
    assert "--strict-mcp-config" in argv
    assert not {"--resume", "--continue", "--permission-mode", "--add-dir"} & set(argv)
    # The prompt is on standard input and in no argument.
    assert spawn["input"] == "the prompt\n" and "the prompt" not in " ".join(argv)
    workdir = tmp_path / "0001"
    assert spawn["cwd"] == workdir / "cwd" and spawn["timeout"] == 600.0
    env = spawn["env"]
    assert env["HOME"] == str(workdir / "home")
    assert env["CLAUDE_CONFIG_DIR"] == str(workdir / "config")
    assert env["CLAUDE_CODE_MAX_RETRIES"] == "0"
    assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "32000"
    settings = json.loads((workdir / "settings.json").read_text())
    assert settings == {"permissions": {"deny": ["WebFetch", "WebSearch"]}}
    assert answered.cause is None and answered.answer == ask()
    assert answered.session_id == session and answered.claude_version == VERSION
    assert answered.prompt_sha256 == hashlib.sha256(b"the prompt\n").hexdigest()


def test_the_stream_is_written_into_the_call_s_folder_and_sealed_over_those_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = stream(ask())
    answered, _ = _asked(tmp_path, monkeypatch, given)

    written = tmp_path / "0001" / "stdout.jsonl"
    assert written.read_text() == given
    assert read_sealed(written, answered.stream) == given.encode()
    assert sorted(p.name for p in (tmp_path / "0001").iterdir()) == [
        "config",
        "cwd",
        "home",
        "settings.json",
        "stdout.jsonl",
    ]


def test_a_call_is_never_made_into_a_folder_that_is_already_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "0001").mkdir()

    with pytest.raises(FileExistsError):
        _asked(tmp_path, monkeypatch, stream(ask()))


def test_a_binary_of_another_version_or_a_prompt_too_long_is_refused_before_any_spawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = CallSettings(**{**SETTINGS.__dict__, "claude_version": "2.1.301"})
    with pytest.raises(InvocationError):
        _asked(tmp_path, monkeypatch, stream(ask()), settings=other)

    binary = stand_in_binary(monkeypatch, stream(ask()))
    with pytest.raises(InvocationError):
        call.ask(
            "x" * (call.MAX_PROMPT_BYTES + 1),
            schema=answer_schema(),
            settings=SETTINGS,
            workdir=tmp_path / "0002",
            credential=Credential(mode="api_key", secret=KEY),
            base_url=None,
            session_id="s",
        )
    assert binary.spawns == [] and not (tmp_path / "0001").exists()


def _refusal_stream() -> str:
    """A stream whose answer the binary's schema check refused: the call ran out of turns."""
    user = {
        "type": "user",
        "message": {
            "content": [
                {"type": "tool_result", "content": "Output does not match required schema: x"}
            ]
        },
    }
    return json.dumps(user) + "\n" + stream(None, is_error=True, terminal_reason="max_turns")


def _declined_stream() -> str:
    return json.dumps({"type": "system", "subtype": "model_refusal"}) + "\n" + stream(None)


@pytest.mark.parametrize(
    ("given", "cause"),
    [
        ("", "no_result"),
        ("not a stream at all\n", "no_result"),
        (stream(ask()) + stream(ask()), "forged_tail"),
        (stream(ask()) + json.dumps({"type": "assistant", "message": {}}) + "\n", "forged_tail"),
        (_refusal_stream(), "schema_refused"),
        (_declined_stream(), "declined"),
        (stream(ask(), stop_reason="refusal"), "declined"),
        (stream(ask(), is_error=True, terminal_reason="api_error"), "error_result"),
        (stream(ask(), is_error=True), "error_result"),
        (stream(ask(), terminal_reason="max_turns"), "error_result"),
        (stream(ask(), model="claude-sonnet-5"), "model_mismatch"),
        (stream(None), "no_structured_output"),
        (subprocess.TimeoutExpired(cmd="claude", timeout=600.0, output=b"partial"), "wall_clock"),
    ],
)
def test_a_call_that_did_not_finish_as_asked_gives_no_answer_under_its_cause(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    given: Any,
    cause: str,  # noqa: ANN401
) -> None:
    answered, _ = _asked(tmp_path, monkeypatch, given)

    assert cause in CAUSES
    assert (answered.cause, answered.answer) == (cause, None)
    assert (tmp_path / "0001" / "stdout.jsonl").exists()


def test_a_call_with_no_answer_is_recorded_under_its_cause_and_the_interview_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE, "Are you there?"],
        stream(ask(), model="claude-sonnet-5"),
        stream(ask()),
    )

    assert held.code == 0
    failed, _, accepted = held.lines[2:5]
    assert (failed.action, failed.outcome, failed.reason) == (
        "no_answer",
        "failed",
        "model_mismatch",
    )
    # The line names the model that was asked for, and the one that answered beside it.
    assert failed.model == MODEL and failed.arguments == {"answered_by": "claude-sonnet-5"}
    assert "What should the lamp do?" not in held.said[1]
    assert (accepted.action, accepted.outcome) == ("ask", "accepted")
    # The next prompt shows the failed call by its cause alone.
    assert '"reason": "model_mismatch"' in held.binary.prompts[1]


def test_the_account_s_usage_limit_ends_the_interview_with_the_waiting_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    limited = stream(
        None,
        is_error=True,
        terminal_reason="api_error",
        api_error_status=429,
        result="You've hit your limit · resets 1:20pm (Europe/Oslo)",
    )
    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE, "never sent"], limited)

    assert held.lines[2].reason == "usage_limit"
    assert "it resets 1:20pm (Europe/Oslo)" in held.shown
    assert held.code == 75 and len(held.binary.spawns) == 1
    # An end the account's limit makes is written as the record's closing line.
    last = read_ended_record(held.folder / RECORD_NAME)[-1]
    assert (last.action, last.reason) == ("end", "the account's usage limit was reached")


LIMITED = stream(
    None,
    is_error=True,
    terminal_reason="api_error",
    api_error_status=429,
    result="You've hit your limit · resets 1:20pm (Europe/Oslo)",
)


@pytest.mark.parametrize("ends", ["/end", None])
def test_a_proposal_that_waits_can_still_be_confirmed_after_the_usage_limit_with_no_more_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ends: str | None,
) -> None:
    typed = [
        FIRST_MESSAGE,
        SECOND_MESSAGE,
        "Is that all?",
        "And this?",
        f"/confirm {BRIEF_SHA256}",
        f"/start {BRIEF_SHA256}",
        *([ends] if ends else []),
    ]
    held = hold(tmp_path, monkeypatch, capsys, typed, stream(ask()), stream(propose()), LIMITED)

    # The limit is met by the third message; the fourth is neither recorded nor sent.
    assert len(held.binary.spawns) == 3 and held.code == 75
    assert "[not recorded, not sent] the account's usage limit was reached" in held.shown
    assert "And this?" not in (held.folder / RECORD_NAME).read_text()
    assert (held.folder / "brief.md").read_text() == BRIEF
    done = [(line.actor, line.action, line.outcome) for line in held.lines]
    assert ("deterministic", "freeze", "carried_out") in done
    # One closing line, and it says why the interview ended with the waiting status.
    closing = [line for line in held.lines if line.action == "end" and line.actor != "human"]
    assert [line.reason for line in closing] == ["the account's usage limit was reached"]
    assert read_ended_record(held.folder / RECORD_NAME)[-1] == closing[0]


def test_a_brief_already_confirmed_keeps_no_interview_open_after_the_usage_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    typed = [FIRST_MESSAGE, SECOND_MESSAGE, f"/confirm {BRIEF_SHA256}", "More.", "never read"]
    held = hold(tmp_path, monkeypatch, capsys, typed, stream(ask()), stream(propose()), LIMITED)

    assert held.code == 75 and held.lines[-1].action == "end"
    assert "no more calls" not in held.shown


def test_a_refused_answer_is_shown_to_the_model_by_its_reason_and_never_by_its_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mark = "THE-REFUSED-ANSWER-S-TEXT"
    refused = {"answer": {"action": "ask", "question": mark, "seed": "7"}}
    held = hold(
        tmp_path, monkeypatch, capsys, [FIRST_MESSAGE, "Again."], stream(refused), stream(ask())
    )

    second = held.binary.prompts[1]
    assert mark not in second
    assert '"outcome": "refused"' in second and "extra_forbidden" in second


@pytest.mark.parametrize("ends", ["answers", "fails to start", "runs out of time"])
def test_the_call_itself_removes_the_token_and_every_debug_log_whichever_way_it_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ends: str
) -> None:
    token = "sk-ant-oat01-test-dummy-not-a-token"
    seen: list[bool] = []

    def leaves(workdir: Path) -> None:
        seen.append(token in (workdir / "config" / ".credentials.json").read_text())
        (workdir / "debug.log").write_text(token)
        (workdir / "config" / "debug.log").write_text(token)

    answer: Any = {
        "answers": stream(ask()),
        "fails to start": OSError("no such binary"),
        "runs out of time": subprocess.TimeoutExpired(cmd="claude", timeout=600.0),
    }[ends]
    binary = stand_in_binary(monkeypatch, answer, leaves=leaves)
    try:
        call.ask(
            "the prompt\n",
            schema=answer_schema(),
            settings=SETTINGS,
            workdir=tmp_path / "0001",
            credential=Credential(mode="subscription", secret=token),
            base_url=None,
            session_id="s",
        )
    except OSError:
        assert ends == "fails to start"

    # The token was a file while the binary ran, and is in no file once the call has returned:
    # by the call's own removal, before the command's.
    assert seen == [True] and len(binary.spawns) == 1
    left = [p for p in (tmp_path / "0001").rglob("*") if p.is_file() and token in p.read_text()]
    assert left == []
    assert not (tmp_path / "0001" / "config" / ".credentials.json").exists()
