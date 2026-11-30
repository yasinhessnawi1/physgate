"""A canary ends the command non-zero, with the words for the person who marks the version exposed.

A set is no run: it writes no record a register command reads, so nothing a register scans ever
shows that a set's stream held a canary. The command therefore says it itself, on its error
stream: that the set was stopped because held-out material showed, which alternative, where the
stream is kept, and that a person marks the tier version exposed in the exposure register, as
the evaluation's own command help says how. The stream stays where the call wrote it, the record
says the set stopped on a canary, and the command's own lines never repeat the canary.

The words name the help, never the register's commands: no product module carries those.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from concepts_command_rig import params_of, run_command
from concepts_rig import FIRST, SECOND, stream

import physgate.concepts.cli as command
import physgate.concepts.propose as propose_module
from physgate.concepts.record import read_set
from physgate.orchestrator.canaries import CanaryCheck

HELD_OUT = "0123456789abcdef0123456789abcdef"
RUBRIC = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
MARK = "marks that version exposed in the exposure register, by hand, at a terminal"
HELP = "the help of the evaluation's own command for the tier store's versions says how"


def test_a_held_out_canary_ends_the_command_with_one_and_says_a_person_marks_the_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = run_command(
        tmp_path,
        monkeypatch,
        capsys,
        stream(FIRST),
        stream(SECOND, said=f"it read {HELD_OUT}"),
        stream(FIRST),
        params=params_of(held_out_canaries=[HELD_OUT]),
    )
    assert ran.code == 1 and len(ran.binary.spawns) == 2
    said = ran.error
    assert "stopped because held-out material showed" in said["error"]
    assert MARK in said["error"] and HELP in said["error"]
    assert "held-out tier" in said["error"] and "no scan of the register finds" in said["error"]
    assert (said["alternative"], said["canary"]) == ("02", "held_out")
    # The stream is kept where the call wrote it, whole, and the line names that place.
    kept = Path(said["stream"])
    assert kept == ran.folder / "alternatives" / "02" / "stdout.jsonl"
    assert HELD_OUT.encode() in kept.read_bytes()
    # The record says the set was stopped for it, and which alternative was withheld.
    record = read_set(ran.folder)
    assert record.stopped_on == "canary_seen" and ran.said["stopped_on"] == "canary_seen"
    assert [one.status for one in record.alternatives] == ["proposed", "withheld"]
    assert record.alternatives[1].canary == "held_out"
    # Neither line of the command, nor the record, repeats the canary.
    assert HELD_OUT not in ran.out and HELD_OUT not in ran.err
    assert HELD_OUT.encode() not in (ran.folder / "concepts.json").read_bytes()


def test_a_canary_of_the_reviewers_material_is_said_as_that_and_marks_no_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    check = CanaryCheck(held_out=frozenset({HELD_OUT}), review_material=frozenset({RUBRIC}))
    monkeypatch.setattr(command, "material_check", lambda config: check)
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST, said=f"it read {RUBRIC}"))
    assert ran.code == 1
    said = ran.error
    assert "reviewers' material" in said["error"] and "exposure register" not in said["error"]
    assert (said["alternative"], said["canary"]) == ("01", "review_material")
    assert Path(said["stream"]).is_file()
    assert RUBRIC not in ran.err


def test_a_sentence_that_showed_a_canary_is_said_as_never_sent_and_names_no_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    check = CanaryCheck(held_out=frozenset({HELD_OUT}), review_material=frozenset({RUBRIC}))
    monkeypatch.setattr(command, "material_check", lambda config: check)
    monkeypatch.setattr(
        propose_module, "added_sentence", lambda earlier: f"differ from {RUBRIC}" if earlier else ""
    )
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), stream(SECOND))
    assert ran.code == 1 and len(ran.binary.spawns) == 1
    said = ran.error
    assert "never sent" in said["error"] and MARK in said["error"] and HELP in said["error"]
    assert set(said) == {"error"}
    assert read_set(ran.folder).stopped_on == "canary_seen"


def test_a_set_that_stops_on_nothing_says_nothing_on_its_error_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), stream(None))
    assert ran.code == 0 and ran.err == ""


def test_the_words_name_the_help_and_never_a_command_of_the_register() -> None:
    assert MARK in command.BY_A_PERSON and HELP in command.BY_A_PERSON
    for words in (command.HELD_OUT_SEEN, command.SENTENCE_SEEN):
        assert command.BY_A_PERSON in words
    assert command.BY_A_PERSON not in command.REVIEW_MATERIAL_SEEN
    # No command of the register, by its word or its subcommands, is in anything said.
    named = re.compile(r"physgate\s+\w+|mark-exposed|scan-exposures|--\w+")
    for words in (command.HELD_OUT_SEEN, command.REVIEW_MATERIAL_SEEN, command.SENTENCE_SEEN):
        assert named.search(words) is None, words
