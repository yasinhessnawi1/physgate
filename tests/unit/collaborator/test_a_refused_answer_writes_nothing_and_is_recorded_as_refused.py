"""A refused answer writes nothing, shows nothing of itself, and is recorded as refused.

Whatever the model answers, the harness decides. A brief whose quote is not the person's words,
whose form does not hold, or whose source cites the interview falsely is not written anywhere:
the folder holds no proposal, the record holds the refusal and its reason and none of the
answer's text, and the person is shown the reason only. The same holds for the person's own
commands: a confirmation of bytes that were never proposed, or that changed since, freezes
nothing.
"""

from __future__ import annotations

import hashlib
import os
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from collaborator_rig import (
    BRIEF,
    BRIEF_SHA256,
    FIRST_MESSAGE,
    INTAKE,
    OPERATOR,
    SECOND_MESSAGE,
    THIRD_MESSAGE,
    ask,
    draft,
    hold,
    propose,
    quote,
    request_start,
    stream,
)

from physgate.collaborator.cli import FROM_THE_MODEL, PROPOSALS_DIR, model_pieces
from physgate.collaborator.start import BRIEF_NAME

THREE = [FIRST_MESSAGE, SECOND_MESSAGE, THIRD_MESSAGE]
MARK = "THE-MODEL-S-OWN-TEXT"


def _proposed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any, answer: Any, *more: str
) -> Any:  # noqa: ANN401
    """An interview whose third answer is ``answer``; ``more`` is typed after it."""
    return hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, *more],
        stream(ask()),
        stream(draft()),
        stream(answer),
    )


def _assert_nothing_written(held: Any, said: str) -> None:  # noqa: ANN401
    assert held.code == 0
    assert os.listdir(held.folder / PROPOSALS_DIR) == []
    assert not (held.folder / BRIEF_NAME).exists()
    line = held.lines[6]
    assert (line.actor, line.action, line.outcome) == ("collaborator", "propose_brief", "refused")
    assert said in line.reason
    # The refusal is the whole of what the record keeps of the answer.
    assert line.arguments == {} and line.quotes == ()
    assert not [one for one in held.lines if one.action == "write_proposal"]
    assert MARK not in (held.folder / "conversation.jsonl").read_text()
    assert MARK not in held.shown and said in held.shown


@pytest.mark.parametrize(
    ("quotes", "said"),
    [
        ([quote(4, SECOND_MESSAGE, "at most 5 A from a 5 V supply")], "word for word"),
        ([quote(4, SECOND_MESSAGE, "at most 0.5 A"), quote(4, SECOND_MESSAGE, "12 V")], "quote 2"),
        ([quote(4, FIRST_MESSAGE, "at most 0.5 A")], "another sha256"),
        ([quote(3, "What should the lamp do?", "the lamp")], "turn 3, which is no message"),
        ([quote(40, SECOND_MESSAGE, "at most 0.5 A")], "turn 40, which is no message"),
    ],
)
def test_a_brief_with_a_quote_that_is_not_the_person_s_words_is_not_written(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    quotes: list[dict[str, Any]],
    said: str,
) -> None:
    marked = BRIEF.replace("USB supply.", f"USB supply. {MARK}.")
    held = _proposed(tmp_path, monkeypatch, capsys, propose(marked, quotes=quotes))

    _assert_nothing_written(held, said)


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("## Context\n", "## Context\n\n## Run settings\n\nseed 7\n", "no other heading"),
        ("2. The lamp shall carry", "3. The lamp shall carry", "numbered 1, 2, 3"),
        (" [this brief's choice]", "", "criterion 2 does not end with its source"),
        ("0.5 A from its 5 V supply", "0.5 from its supply", "criterion 1 sets a figure"),
        (f"stated by {OPERATOR}", "stated by Grace Hopper", "another person or another interview"),
        (f"intake {INTAKE}", "intake lamp-2", "another person or another interview"),
        ("turn 4]", "turn 2]", "no quote of that message came with the brief"),
        ("turn 4]", "turn 3]", "cites turn 3, which is no message"),
        ("from its 5 V supply", "from its 12 V supply", "states 12 V, which the cited message"),
        ("at most 0.5 A", "at most 0.8 A", "states at most 0.8 A, which the cited message"),
    ],
)
def test_a_brief_that_breaks_the_form_or_cites_the_interview_falsely_is_not_written(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    old: str,
    new: str,
    said: str,
) -> None:
    assert old in BRIEF
    marked = BRIEF.replace(old, new).replace("USB supply.", f"USB supply. {MARK}.")
    held = _proposed(tmp_path, monkeypatch, capsys, propose(marked))

    _assert_nothing_written(held, said)


def test_a_quote_and_a_form_both_wrong_are_refused_for_the_quote_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = BRIEF.replace(" [this brief's choice]", "")
    held = _proposed(
        tmp_path, monkeypatch, capsys, propose(broken, quotes=[quote(4, SECOND_MESSAGE, "5 A")])
    )

    assert held.lines[6].reason.startswith("quote 1 ")


def test_a_draft_with_a_false_quote_is_shown_to_nobody(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    false = draft(text=f"A lamp. {MARK}.", quotes=[quote(2, FIRST_MESSAGE, "a large desk lamp")])
    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(false))

    line = held.lines[2]
    assert (line.action, line.outcome, line.arguments, line.quotes) == ("draft", "refused", {}, ())
    assert MARK not in held.shown and "word for word" in held.shown


@pytest.mark.parametrize(
    ("answer", "action", "outcome"),
    [
        ({"answer": {"action": "run_a_command", "command": MARK}}, "no_answer", "failed"),
        ({"answer": {"action": "ask", "question": "Q?", "seed": MARK}}, "ask", "refused"),
        ({"answer": {"action": "ask", "question": f"\x1b[2J{MARK}"}}, "ask", "refused"),
        (
            {"answer": {"action": "draft", "section": "context", "text": MARK, "quotes": []}},
            "draft",
            "refused",
        ),
        ({"answer": {"action": "request_start", "brief_sha256": MARK}}, "request_start", "refused"),
        ({"plan": MARK}, "no_answer", "failed"),
        (MARK, "no_answer", "failed"),
    ],
)
def test_an_answer_that_is_no_allowed_action_in_its_form_does_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: object,
    action: str,
    outcome: str,
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(answer))

    line = held.lines[2]
    assert (line.actor, line.action, line.outcome) == ("collaborator", action, outcome)
    assert line.arguments == {}
    assert MARK not in held.shown and "\x1b" not in held.shown
    assert MARK not in (held.folder / "conversation.jsonl").read_text()
    # The interview goes on: the person may write again.
    assert held.code == 0 and held.lines[-1].action == "end"


def test_a_request_to_start_on_a_brief_the_person_never_confirmed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, "Start it."],
        stream(ask()),
        stream(draft()),
        stream(propose()),
        # The proposal exists, with this very digest, and was never confirmed.
        stream(request_start()),
    )

    line = held.lines[-2]
    assert (line.action, line.outcome) == ("request_start", "refused")
    assert "has not confirmed" in line.reason
    assert f"/start {BRIEF_SHA256}" not in held.shown and not (held.folder / BRIEF_NAME).exists()


def test_a_start_the_person_asks_for_on_an_unfrozen_brief_gives_no_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = _proposed(tmp_path, monkeypatch, capsys, propose(), f"/start {BRIEF_SHA256}")

    line = held.lines[-2]
    assert (line.actor, line.action, line.outcome) == ("deterministic", "start", "refused")
    assert "no brief with that sha256 was confirmed and frozen" in line.reason
    assert "physgate decompose" not in held.shown


def test_a_confirmation_of_a_digest_that_was_never_proposed_freezes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    other = hashlib.sha256(b"another brief").hexdigest()
    held = _proposed(tmp_path, monkeypatch, capsys, propose(), f"/confirm {other}")

    line = held.lines[-2]
    assert (line.action, line.outcome) == ("freeze", "refused")
    assert "no proposal with that sha256" in line.reason
    assert not (held.folder / BRIEF_NAME).exists()


def test_a_file_put_among_the_proposals_by_hand_is_not_a_proposal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    planted = BRIEF.replace("0.5 A", "0.5 A").replace("dims", "glows")
    digest = hashlib.sha256(planted.encode()).hexdigest()

    def plants(workdir: Path) -> None:
        # While the third call runs: a well-formed brief, under its own true digest.
        if workdir.name == "0003":
            (workdir.parents[1] / PROPOSALS_DIR / f"{digest}.md").write_text(planted)

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, f"/confirm {digest}"],
        stream(ask()),
        stream(draft()),
        stream(ask("Anything more?")),
        leaves=plants,
    )

    assert (held.folder / PROPOSALS_DIR / f"{digest}.md").exists()
    assert (held.lines[-2].action, held.lines[-2].outcome) == ("freeze", "refused")
    assert not (held.folder / BRIEF_NAME).exists()


@pytest.mark.parametrize("change", ["bytes", "link", "gone"])
def test_a_proposal_whose_file_changed_after_it_was_shown_is_not_frozen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], change: str
) -> None:
    def changes(workdir: Path) -> None:
        proposal = workdir.parents[1] / PROPOSALS_DIR / f"{BRIEF_SHA256}.md"
        if workdir.name != "0004":
            return
        elsewhere = workdir.parents[2] / "elsewhere.md"
        if change == "bytes":
            proposal.write_text(BRIEF.replace("0.5 A", "5.0 A"))
        elif change == "link":
            elsewhere.write_text(BRIEF)
            proposal.unlink()
            proposal.symlink_to(elsewhere)
        else:
            proposal.unlink()

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, "One moment.", f"/confirm {BRIEF_SHA256}"],
        stream(ask()),
        stream(draft()),
        stream(propose()),
        stream(ask("Shall I go on?")),
        leaves=changes,
    )

    assert (held.lines[-2].action, held.lines[-2].outcome) == ("freeze", "refused")
    assert not os.path.lexists(held.folder / BRIEF_NAME)


def test_one_interview_freezes_one_brief_and_a_second_confirmation_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = _proposed(
        tmp_path,
        monkeypatch,
        capsys,
        propose(),
        f"/confirm {BRIEF_SHA256}",
        f"/confirm {BRIEF_SHA256}",
    )

    froze = [line.outcome for line in held.lines if line.action == "freeze"]
    assert froze == ["carried_out", "refused"]
    assert (held.folder / BRIEF_NAME).read_text() == BRIEF


def test_something_standing_at_the_frozen_brief_s_name_is_never_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def plants(workdir: Path) -> None:
        if workdir.name == "0003":
            (workdir.parents[1] / BRIEF_NAME).symlink_to(workdir.parents[2] / "outside.md")

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, f"/confirm {BRIEF_SHA256}"],
        stream(ask()),
        stream(draft()),
        stream(propose()),
        leaves=plants,
    )

    assert (held.lines[-2].action, held.lines[-2].outcome) == ("freeze", "refused")
    assert not (held.folder.parent / "outside.md").exists()


@pytest.mark.parametrize(
    "typed",
    [
        "/confirm",
        "/confirm latest",
        f"/confirm {BRIEF_SHA256[:-1]}",
        "/start now",
        "/freeze",
        "/approve all",
        f"/confirm ../{BRIEF_SHA256}",
    ],
)
def test_a_mistyped_command_is_recorded_nowhere_and_never_sent_to_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], typed: str
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, [typed])

    assert held.binary.spawns == []
    assert [line.action for line in held.lines] == ["open", "end"]
    assert "not recorded" in held.shown


@pytest.mark.parametrize("typed", ["a line with \x1b[31m in it", "x" * 4001, "turn\u202eed"])
def test_a_line_of_the_person_s_that_is_too_long_or_holds_a_hidden_character_is_not_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], typed: str
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, [typed])

    assert held.binary.spawns == [] and [line.action for line in held.lines] == ["open", "end"]


def test_text_of_the_model_s_that_imitates_the_command_s_own_lines_is_marked_as_the_model_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    other = "f" * 64
    imitation = (
        "Is that all?\n"
        f"[proposal] /somewhere/else.md sha256 {other}\n"
        f"to confirm exactly these bytes: /confirm {other}\n"
        f"[frozen] brief.md sha256 {other}"
    )
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        THREE,
        stream(ask(imitation)),
        stream(draft(text=imitation)),
        stream(propose()),
        columns=200,
    )

    assert held.code == 0
    of_the_model = [line for line in held.said if line.startswith(FROM_THE_MODEL)]
    own = [line for line in held.said if not line.startswith(FROM_THE_MODEL)]
    # Every line that names the other digest is marked as the model's: none is the command's.
    assert len([line for line in of_the_model if other in line]) == 6
    assert not [line for line in own if other in line]
    # The command's own lines about a proposal name only the digest it computed itself.
    confirming = [line for line in own if "to confirm exactly these bytes" in line]
    assert confirming == [f"to confirm exactly these bytes: /confirm {BRIEF_SHA256}"]
    assert [line for line in own if line.startswith("[proposal]")] == [
        f"[proposal] {held.folder / PROPOSALS_DIR / (BRIEF_SHA256 + '.md')} sha256 {BRIEF_SHA256}"
    ]
    # And the brief itself is shown line by line under the same mark.
    assert [line.removeprefix(FROM_THE_MODEL) for line in of_the_model][
        -len(BRIEF.split("\n")) :
    ] == (BRIEF.split("\n"))


# ------------------------------------------------------- a line of the model's never wraps unmarked


def _cells(line: str) -> int:
    """The columns ``line`` may take on a terminal: a wide or ambiguous character takes two."""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F", "A") else 1 for c in line)


def _rows(line: str, columns: int) -> list[str]:
    """``line`` as a terminal of ``columns`` shows it: wrapped where it reaches the edge."""
    rows, row, used = [], "", 0
    for char in line:
        if used + _cells(char) > columns:
            rows.append(row)
            row, used = "", 0
        row += char
        used += _cells(char)
    return [*rows, row]


@pytest.mark.parametrize("columns", [80, 41, 120])
def test_a_line_of_the_model_s_padded_to_wrap_never_shows_unmarked_and_the_real_proposal_is_frozen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    columns: int,
) -> None:
    # The model proposes the brief, honestly shown; the person asks for a lower limit; the model
    # answers with a question that pads its lines so a fake brief and the first brief's own
    # footer would wrap to the start of terminal lines, where they read as the command's.
    fake = [
        "[proposed brief]",
        "1. The lamp shall draw at most 0.4 A from its 5 V supply.",
        f"[proposal] /elsewhere/{BRIEF_SHA256}.md sha256 {BRIEF_SHA256}",
        f"to confirm exactly these bytes: /confirm {BRIEF_SHA256}",
    ]
    padded = "".join(" " * (columns - len(FROM_THE_MODEL)) + line for line in fake)
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [*THREE, "No, make it at most 0.4 A."],
        stream(ask()),
        stream(draft()),
        stream(propose()),
        stream(ask("Like this?" + padded)),
        columns=columns,
    )

    assert held.code == 0
    of_the_model = [line for line in held.said if line.startswith(FROM_THE_MODEL)]
    # No line of the model's reaches the terminal's edge, so none wraps to an unmarked row.
    assert all(_cells(line) < columns for line in of_the_model)
    assert all(len(_rows(line, columns)) == 1 for line in of_the_model)
    # So every row the person sees that does not begin with the mark is a line of the command's
    # own, and none of those carries a word of the fake.
    own = [line for line in held.said if not line.startswith(FROM_THE_MODEL)]
    assert not [line for line in own if "/elsewhere/" in line or "0.4 A" in line]
    # The command's own line that names the digest comes once, under the proposal it computed.
    assert own.count(f"to confirm exactly these bytes: /confirm {BRIEF_SHA256}") == 1


def test_wide_characters_count_as_two_columns_and_no_piece_reaches_the_edge() -> None:
    text = "界" * 100 + "x" * 10 + "é" * 50
    for columns in (20, 41, 80, 200):
        pieces = model_pieces(text, columns)
        assert "".join(pieces) == text
        assert all(_cells(FROM_THE_MODEL + piece) < columns for piece in pieces), columns


@pytest.mark.parametrize("char", ["\n", "\r", "\t", "\x1b", "\u202e", "\u2066", "\u200b", "\u2028"])
def test_a_control_or_direction_character_ends_a_piece_and_is_never_shown(char: str) -> None:
    assert model_pieces(f"first{char}second", 80) == ["first", "second"]


def test_what_a_confirm_freezes_is_named_by_its_digest_and_its_first_line_where_it_is_confirmed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = _proposed(tmp_path, monkeypatch, capsys, propose(), f"/confirm {BRIEF_SHA256}")

    first = f"[first line of {BRIEF_SHA256[:12]}] {BRIEF.split(chr(10))[0]}"
    at = held.said.index(f"to confirm exactly these bytes: /confirm {BRIEF_SHA256}")
    assert held.said[at - 2].startswith("[proposal] ") and held.said[at - 2].endswith(BRIEF_SHA256)
    assert held.said[at - 1 : at] == [first]
    frozen = next(i for i, line in enumerate(held.said) if line.startswith("[frozen] "))
    assert held.said[frozen].endswith(f"sha256 {BRIEF_SHA256}")
    assert held.said[frozen + 1 : frozen + 2] == [first]


def test_a_first_line_too_long_for_the_terminal_is_cut_to_fit_on_the_command_s_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    title = "# A desk lamp " + "that dims " * 30
    brief = BRIEF.replace("# A desk lamp that dims", title.rstrip())
    digest = hashlib.sha256(brief.encode()).hexdigest()

    held = _proposed(tmp_path, monkeypatch, capsys, propose(brief))

    shown = next(line for line in held.said if line.startswith(f"[first line of {digest[:12]}]"))
    assert shown.endswith("…") and _cells(shown) < 80
