"""A canary ends the interview before anything of it is shown or written.

Every prompt before it is sent, every call's stream, and the brief at its freeze are held to the
canaries: the reviewers' material's, which the harness's rubric promotions recorded, and the
held-out tier's, which the run's parameters file names; a file that names none refuses the
interview before any call. One shown stops the
interview with status 1 and words for a person; the answer in that stream is shown to nobody and
written nowhere, and the stream is left where the call wrote it.

Every canary here is made up for the test.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from collaborator_rig import (
    BRIEF,
    BRIEF_SHA256,
    FIRST_MESSAGE,
    HELD_OUT_CANARY,
    SECOND_MESSAGE,
    THIRD_MESSAGE,
    ask,
    draft,
    hold,
    no_check,
    params_file,
    propose,
    stream,
)

from physgate.collaborator.cli import CANARY_SEEN, HELD_OUT_NAMED, HELD_OUT_NONE, PROPOSALS_DIR
from physgate.collaborator.record import append
from physgate.collaborator.start import BRIEF_NAME, request_start
from physgate.orchestrator.canaries import CanaryCheck

REVIEW = "canary-of-the-reviewers-material-7f3a"
HELD_OUT = HELD_OUT_CANARY
THREE = [FIRST_MESSAGE, SECOND_MESSAGE, THIRD_MESSAGE]


def test_a_canary_in_a_call_s_stream_withholds_the_answer_and_stops_the_interview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shown = propose(BRIEF.replace("USB supply.", f"USB supply, {REVIEW}."))
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, "never reached"],
        stream(ask()),
        stream(draft()),
        stream(shown),
        review_canaries=(REVIEW,),
    )

    assert held.code == 1 and len(held.binary.spawns) == 3
    assert os.listdir(held.folder / PROPOSALS_DIR) == []
    assert REVIEW not in held.shown and "[proposed brief]" not in held.shown
    assert REVIEW not in (held.folder / "conversation.jsonl").read_text()
    answered, stopped = held.lines[-2], held.lines[-1]
    assert (answered.action, answered.outcome) == ("no_answer", "failed")
    assert (stopped.actor, stopped.action) == ("deterministic", "stop_on_canary")
    assert stopped.arguments == {"canary": "review_material", "where": "calls/0003/stdout.jsonl"}
    assert held.error == {
        "error": CANARY_SEEN,
        "canary": "review_material",
        "where": "calls/0003/stdout.jsonl",
    }
    # The stream stays where the call wrote it, for the person who looks.
    assert REVIEW in (held.folder / "calls" / "0003" / "stdout.jsonl").read_text()


@pytest.mark.parametrize(
    "written",
    [REVIEW, REVIEW.upper(), REVIEW[::-1], REVIEW.encode().hex()],
    ids=["plain", "in capitals", "reversed", "in hex"],
)
def test_a_canary_the_person_s_own_words_show_is_never_sent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    written: str,
) -> None:
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [f"Use {written} as the limit."],
        stream(ask()),
        review_canaries=(REVIEW,),
    )

    assert held.code == 1 and held.binary.spawns == []
    assert held.lines[-1].arguments == {"canary": "review_material", "where": "conversation.jsonl"}


def test_the_held_out_tier_s_canaries_the_parameters_name_are_looked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = stream(ask(f"Do you mean {HELD_OUT}?"))

    named = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], answer)

    assert named.code == 1 and HELD_OUT not in named.shown
    assert named.lines[-1].arguments["canary"] == "held_out"
    assert named.lines[0].arguments["held_out_canaries"].value == 1  # type: ignore[union-attr]


def test_parameters_that_name_no_held_out_canary_refuse_the_interview_before_any_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    none = params_file(tmp_path, held_out_canaries=[])

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), params=none)

    assert held.code == 2 and held.binary.spawns == []
    assert "no held-out canary" in held.error["error"]
    assert "--nothing-held-out" in held.error["error"]
    assert not held.folder.exists()


def test_a_run_that_holds_nothing_out_is_interviewed_only_when_the_person_says_so_and_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    none = params_file(tmp_path, held_out_canaries=[])

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE],
        stream(ask()),
        params=none,
        nothing_held_out=True,
    )

    assert held.code == 0 and len(held.binary.spawns) == 1
    opened = held.lines[0].arguments
    assert opened["held_out"] == HELD_OUT_NONE
    assert opened["held_out_canaries"].value == 0  # type: ignore[union-attr]
    assert held.said[1] == f"[{HELD_OUT_NONE}] no held-out canary is looked for in this interview"


@pytest.mark.parametrize(
    "named",
    [
        {"held_out_canaries": [HELD_OUT_CANARY]},
        {"held_out_canaries": [], "held_out": ["/kept/apart"], "held_out_sha256": ["0" * 64]},
    ],
    ids=["a canary", "a root"],
)
def test_saying_nothing_is_held_out_is_refused_when_the_parameters_name_a_root_or_a_canary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    named: dict[str, object],
) -> None:
    some = params_file(tmp_path, **named)

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE],
        stream(ask()),
        params=some,
        nothing_held_out=True,
    )

    assert held.code == 2 and held.binary.spawns == []
    assert "name a held-out root or a held-out canary" in held.error["error"]
    assert not held.folder.exists()


def test_the_record_says_the_held_out_canaries_come_from_the_parameters_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()))

    assert held.lines[0].arguments["held_out"] == HELD_OUT_NAMED
    assert not [line for line in held.said if HELD_OUT_NONE in line]


def test_the_frozen_brief_is_held_to_the_canaries_again_before_any_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, f"/confirm {BRIEF_SHA256}"],
        stream(ask()),
        stream(draft()),
        stream(propose()),
    )
    assert (held.folder / BRIEF_NAME).exists()

    clean = request_start(held.folder, BRIEF_SHA256, no_check())
    seen = request_start(
        held.folder,
        BRIEF_SHA256,
        CanaryCheck(held_out=frozenset({"desk lamp"}), review_material=frozenset()),
    )

    assert clean.command is not None
    assert seen.command is None and "shows a canary (held_out)" in seen.reason


def test_a_start_is_refused_with_no_command_where_the_frozen_brief_is_not_the_confirmed_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, f"/confirm {BRIEF_SHA256}"],
        stream(ask()),
        stream(draft()),
        stream(propose()),
    )
    frozen = held.folder / BRIEF_NAME
    assert request_start(held.folder, BRIEF_SHA256, no_check()).command is not None
    assert request_start(held.folder, "0" * 64, no_check()).command is None

    frozen.chmod(0o600)
    frozen.write_text(BRIEF.replace("0.5 A", "5.0 A"))
    changed = request_start(held.folder, BRIEF_SHA256, no_check())
    assert changed.command is None and "not the bytes that were confirmed" in changed.reason

    frozen.unlink()
    frozen.symlink_to(held.folder / PROPOSALS_DIR / f"{BRIEF_SHA256}.md")
    assert request_start(held.folder, BRIEF_SHA256, no_check()).command is None

    frozen.unlink()
    frozen.write_text(BRIEF)
    record = held.folder / "conversation.jsonl"
    record.write_bytes(record.read_bytes().replace(b"0.5 A", b"5.0 A"))
    unread = request_start(held.folder, BRIEF_SHA256, no_check())
    assert unread.command is None and "record cannot be read" in unread.reason


def test_a_freeze_the_record_shows_no_confirmation_for_is_no_frozen_brief(tmp_path: Path) -> None:
    # A record in which the harness's line says a brief was frozen and no line of the person's
    # confirms that digest: lines the writing function takes, and no start is given on them.
    at = "2026-12-01T10:00:00.000000Z"
    folder = tmp_path / "forged"
    folder.mkdir()
    (folder / BRIEF_NAME).write_text(BRIEF)
    record = folder / "conversation.jsonl"
    append(
        record,
        at=at,
        actor="deterministic",
        action="open",
        outcome="carried_out",
        arguments={"operator": "Ada", "intake_id": "forged"},
    )
    append(
        record,
        at=at,
        actor="deterministic",
        action="freeze",
        outcome="carried_out",
        arguments={"brief_sha256": BRIEF_SHA256, "path": BRIEF_NAME},
    )
    assert request_start(folder, BRIEF_SHA256, no_check()).command is None

    # With the person's confirmation of another digest it is still none; with theirs of this
    # one, recorded before the freeze or after, the record says what the check asks.
    for digest, given in (("0" * 64, False), (BRIEF_SHA256, True)):
        append(
            record,
            at=at,
            actor="human",
            action="confirm",
            outcome="recorded",
            operator="Ada",
            arguments={"brief_sha256": digest},
        )
        assert (request_start(folder, BRIEF_SHA256, no_check()).command is not None) == given
