"""An interview ends in a brief the person confirmed by its digest, and in nothing else.

The whole path, through the ``physgate`` command, over a stand-in binary: the person writes, the
model asks, drafts and proposes a brief; the brief is checked and kept as a proposal; the person
confirms its sha256 and it is frozen; the model asks for a start, and the person's own line is
what asks the harness, which checks the brief again and gives the command a person runs. Every
step is read back from the record's file, as a later reader reads it.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shlex
import stat
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from collaborator_rig import (
    BRIEF,
    BRIEF_SHA256,
    FIRST_MESSAGE,
    INTAKE,
    KEY,
    MODEL,
    OPERATOR,
    SECOND_MESSAGE,
    TYPED,
    VERSION,
    answers,
    hold,
    measured_here,
    no_canaries,
    own_list,
    params_file,
    stand_in_binary,
)

from physgate.briefs.check import brief_problems
from physgate.cli import main
from physgate.collaborator import call, cli
from physgate.collaborator.cli import OWN
from physgate.collaborator.record import RECORD_NAME, read_ended_record, read_record
from physgate.collaborator.schema import answer_schema, schema_sha256
from physgate.collaborator.start import BRIEF_NAME, NOT_AVAILABLE, SUPPLIED
from physgate.orchestrator import cli as orchestrator_cli


def test_the_command_holds_a_whole_interview_and_freezes_the_confirmed_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    binary = stand_in_binary(monkeypatch, *answers())
    no_canaries(monkeypatch)
    monkeypatch.setattr(call, "AUTH_MODE", "api_key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(line + "\n" for line in TYPED)))
    measured_here(monkeypatch, tmp_path)
    listed = own_list(monkeypatch, tmp_path)
    params = params_file(tmp_path)
    folder = tmp_path / "interviews" / INTAKE

    argv = ["collaborate", "intake", "--operator", OPERATOR, "--out", str(folder)]
    code = main([*argv, "--params", str(params)])

    out = capsys.readouterr().out
    assert code == 0
    assert len(binary.spawns) == 4
    frozen = folder / BRIEF_NAME
    assert frozen.read_bytes() == BRIEF.encode()
    assert hashlib.sha256(frozen.read_bytes()).hexdigest() == BRIEF_SHA256
    assert stat.S_IMODE(frozen.stat().st_mode) == 0o400
    assert brief_problems(frozen.read_text()) == ()
    assert set(p.name for p in folder.iterdir()) == set(OWN)
    # What the person was shown: the question, the brief with its digest, and the command.
    assert "What should the lamp do?" in out
    assert f"/confirm {BRIEF_SHA256}" in out
    assert NOT_AVAILABLE in out

    lines = read_record(folder / RECORD_NAME)
    assert [(line.actor, line.action, line.outcome) for line in lines] == [
        ("deterministic", "open", "carried_out"),
        ("human", "message", "recorded"),
        ("collaborator", "ask", "accepted"),
        ("human", "message", "recorded"),
        ("collaborator", "draft", "accepted"),
        ("human", "message", "recorded"),
        ("collaborator", "propose_brief", "accepted"),
        ("deterministic", "write_proposal", "carried_out"),
        ("human", "confirm", "recorded"),
        ("deterministic", "freeze", "carried_out"),
        ("human", "message", "recorded"),
        ("collaborator", "request_start", "accepted"),
        ("human", "start", "recorded"),
        ("deterministic", "start", "refused"),
        ("human", "end", "recorded"),
        ("deterministic", "end", "carried_out"),
    ]
    opened = lines[0].arguments
    assert opened["operator"] == OPERATOR and opened["intake_id"] == INTAKE
    assert opened["model"] == MODEL and opened["claude_version"] == VERSION
    assert opened["schema_sha256"] == schema_sha256()
    assert opened["rules_sha256"] == call.rules_sha256()
    for line in lines:
        if line.actor == "human":
            assert line.operator == OPERATOR
        if line.actor == "collaborator":
            assert line.model == MODEL and line.claude_version == VERSION
            assert line.session_id and line.stream is not None
            sealed = (folder / line.stream.path).read_bytes()
            assert hashlib.sha256(sealed).hexdigest() == line.stream.sha256
            assert line.stream.length.value == len(sealed) and line.stream.length.unit == "byte"
    assert len({line.session_id for line in lines if line.actor == "collaborator"}) == 4
    assert opened["params_sha256"] == hashlib.sha256(params.read_bytes()).hexdigest()
    assert opened["held_out_canaries"].value == 1  # type: ignore[union-attr]
    # The one thing written outside the folder: its name, on the list the sweep reads.
    assert listed.read_text() == json.dumps(str(folder)) + "\n"


def test_the_command_is_refused_without_a_parameters_file_before_any_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    binary = stand_in_binary(monkeypatch, *answers())
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(line + "\n" for line in TYPED)))
    folder = tmp_path / "interviews" / INTAKE

    with pytest.raises(SystemExit) as ended:
        main(["collaborate", "intake", "--operator", OPERATOR, "--out", str(folder)])

    assert ended.value.code == 2
    assert "--params" in capsys.readouterr().err
    assert binary.spawns == [] and not folder.exists()


def test_each_turn_is_one_call_sent_the_whole_interview_so_far(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, TYPED, *answers())

    assert held.code == 0
    first, second, third, fourth = held.binary.prompts
    assert all(prompt.startswith(call.RULES) for prompt in held.binary.prompts)
    assert FIRST_MESSAGE in first and SECOND_MESSAGE not in first
    assert SECOND_MESSAGE in second and "What should the lamp do?" in second
    # The brief the model proposed is shown to it again from the proposal's own file.
    assert json.dumps(BRIEF)[1:-1] in fourth and BRIEF_SHA256 in fourth
    for spawn in held.binary.spawns:
        argv = spawn["argv"]
        assert argv[argv.index("--json-schema") + 1] == answer_schema()
        assert argv[argv.index("--tools") + 1] == ""
        assert argv[argv.index("--max-turns") + 1] == "1"
        assert argv[argv.index("--model") + 1] == MODEL
        assert "--resume" not in argv


def test_the_start_s_refusal_gives_a_command_the_real_parser_takes_and_chooses_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, TYPED, *answers())

    printed = next(line for line in held.said if line.startswith("physgate decompose "))
    words = shlex.split(printed)
    assert words[2] == str(held.folder / BRIEF_NAME)
    # Everything a run is started with is a placeholder the person replaces: nothing is chosen.
    values = dict(zip(words[3::2], words[4::2], strict=True))
    assert values == dict(
        zip(("--seed", "--run-id", "--params", "--target", "--run-dir"), SUPPLIED, strict=True)
    )
    parser = argparse.ArgumentParser(prog="physgate")
    orchestrator_cli.add_parsers(parser.add_subparsers(dest="command", required=True), None)
    filled = [word if word != "SEED" else "7" for word in words[1:]]
    args = parser.parse_args(filled)
    assert args.brief == held.folder / BRIEF_NAME and args.seed == 7
    started = [line for line in held.lines if line.action == "start"]
    assert [line.outcome for line in started] == ["recorded", "refused"]
    assert started[1].reason == NOT_AVAILABLE


def test_the_model_s_request_to_start_starts_nothing_until_the_person_s_own_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    typed = [line for line in TYPED if not line.startswith("/start")]
    held = hold(tmp_path, monkeypatch, capsys, typed, *answers())

    assert held.code == 0
    assert [line.action for line in held.lines if line.actor == "deterministic"] == [
        "open",
        "write_proposal",
        "freeze",
        "end",
    ]
    assert "physgate decompose" not in held.shown


def test_the_input_s_end_ends_the_interview_as_the_harness_s_line_not_the_person_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], answers()[0])

    assert held.code == 0
    last = held.lines[-1]
    assert (last.actor, last.action, last.reason) == (
        "deterministic",
        "end",
        "the person's input ended",
    )
    assert [line.action for line in held.lines if line.actor == "human"] == ["message"]


def test_every_end_of_an_interview_is_its_record_s_closing_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    by_the_person = hold(tmp_path, monkeypatch, capsys, TYPED, *answers(), out=tmp_path / "a" / "x")
    by_the_input = hold(
        tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], answers()[0], out=tmp_path / "a" / "y"
    )

    for held in (by_the_person, by_the_input):
        assert held.code == 0
        assert read_ended_record(held.folder / RECORD_NAME)[-1].action == "end"


THREE = [FIRST_MESSAGE, SECOND_MESSAGE, "Yes, write the brief."]


def test_an_interview_grown_past_one_call_s_bound_sends_nothing_and_can_still_confirm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held_open: list[int] = []

    def typed() -> Iterator[str]:
        yield from THREE
        # The interview now holds a proposal; its next prompt is larger than one call may send.
        monkeypatch.setattr(call, "MAX_PROMPT_BYTES", 10)
        yield "One more change, please."
        held_open.append(1)
        yield f"/confirm {BRIEF_SHA256}"
        yield "/end"

    held = _hold_typed(tmp_path, monkeypatch, capsys, typed())

    assert held.code == 0 and held_open == [1]
    assert len(held.binary.spawns) == 3
    refused = [line for line in held.lines if line.action == "not_sent"]
    assert len(refused) == 1 and refused[0].outcome == "refused"
    assert refused[0].reason == "the interview is longer than one call can be sent"
    assert "[not sent] the interview is longer than one call can be sent" in held.shown
    # The proposal shown before is still the person's to confirm, and is frozen.
    assert (held.folder / BRIEF_NAME).read_bytes() == BRIEF.encode()
    assert read_ended_record(held.folder / RECORD_NAME)[-1].action == "end"


def test_a_proposal_that_no_longer_holds_to_the_brief_s_form_at_its_confirmation_is_not_frozen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def typed() -> Iterator[str]:
        yield from THREE
        # The form a brief is held to tightens between the proposal and its confirmation.
        monkeypatch.setattr(cli, "brief_problems", lambda _text: ("a rule added since",))
        yield f"/confirm {BRIEF_SHA256}"

    held = _hold_typed(tmp_path, monkeypatch, capsys, typed())

    assert held.code == 0
    assert not (held.folder / BRIEF_NAME).exists()
    froze = [line for line in held.lines if line.action == "freeze"]
    assert [(line.outcome, line.reason) for line in froze] == [
        ("refused", "the proposal is not in a brief's form: a rule added since")
    ]


def _hold_typed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    typed: Iterator[str],
) -> Any:  # noqa: ANN401 - the rig's own record of the run
    """Hold an interview whose person types what ``typed`` yields: asked, drafted, proposed."""
    return hold(tmp_path, monkeypatch, capsys, typed, *answers()[:3])
