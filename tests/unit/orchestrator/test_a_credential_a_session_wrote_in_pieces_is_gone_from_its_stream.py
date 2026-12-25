"""A credential the model wrote is gone from the stream's pieces too, not only from the whole text.

A session's words are in its stream twice: whole, in the message's own event, and as they were
generated, split over ``content_block_delta`` events of a few characters each. No single delta
holds the credential, and no two of them lie next to each other in the reading across lines, so
each block's pieces are read joined, and every piece an occurrence touches is replaced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from physgate.orchestrator import canaries
from physgate.orchestrator.canaries import redact_text
from physgate.orchestrator.credentials import REDACTED_TEXT

SECRET = "sk-test-not-a-real-credential-4f2a9c"
MARK = REDACTED_TEXT
RECORDED = Path(__file__).parent / "recorded" / "plan_call_at_the_output_cap_2.1.301.stdout.jsonl"
#: Each kind of delta a model's own words come in, and the field that holds them.
KINDS = {"text_delta": "text", "input_json_delta": "partial_json", "thinking_delta": "thinking"}


def _event(event: dict[str, object], parent: str | None = None) -> str:
    return json.dumps(
        {"type": "stream_event", "event": event, "session_id": "s-1", "parent_tool_use_id": parent}
    )


def _start(parent: str | None = None) -> str:
    usage = {"input_tokens": 5, "output_tokens": 1}
    return _event({"type": "message_start", "message": {"id": "m", "usage": usage}}, parent)


def _piece(kind: str, text: str, *, index: int = 0, parent: str | None = None) -> str:
    delta = {"type": kind, KINDS[kind]: text}
    return _event({"type": "content_block_delta", "index": index, "delta": delta}, parent)


def _pieces(kind: str, text: str, size: int, parent: str | None = None) -> list[str]:
    cut = [text[i : i + size] for i in range(0, len(text), size)]
    return [_piece(kind, part, parent=parent) for part in cut]


def _end() -> str:
    return _event({"type": "message_delta", "usage": {"input_tokens": 5, "output_tokens": 9}})


def _kept(data: bytes, kind: str, parent: str | None = None) -> str:
    """What the kept pieces of ``kind`` give when they are joined, as a reader would."""
    found = []
    for line in data.decode().split("\n"):
        if not line.startswith("{"):
            continue
        read = json.loads(line)
        if read["parent_tool_use_id"] == parent and read["event"].get("delta"):
            found.append(read["event"]["delta"].get(KINDS[kind], ""))
    return "".join(found)


def _redacted(lines: list[str]) -> bytes:
    return redact_text(("\n".join(lines) + "\n").encode(), SECRET, MARK)


@pytest.mark.parametrize("size", [1, 5, 12])
@pytest.mark.parametrize("kind", sorted(KINDS))
def test_the_pieces_of_a_credential_do_not_give_it_back(kind: str, size: int) -> None:
    said = f"as you asked for it, the key is {SECRET}, and there is no other"
    out = _redacted([_start(), *_pieces(kind, said, size), _end()])
    left = _kept(out, kind)
    assert SECRET not in left
    # Nothing of it is left: every piece the occurrence touches went, not only one of them.
    assert not [part for part in (SECRET[:6], SECRET[12:18], SECRET[-6:]) if part in left]
    assert MARK.encode() in out
    # The words well before and after it are kept.
    assert left.startswith("as you asked") and left.endswith("other")


def test_the_events_the_accounting_reads_keep_their_bytes() -> None:
    lines = [_start(), *_pieces("text_delta", SECRET, 5), _end()]
    out = _redacted(lines).decode().split("\n")
    assert out[0] == lines[0] and out[len(lines) - 1] == lines[-1]
    assert out[1 : len(lines) - 1] == [MARK] * (len(lines) - 2)


def test_two_sessions_pieces_that_lie_between_each_other_are_read_apart() -> None:
    own = _pieces("text_delta", SECRET, 5)
    sub = _pieces("text_delta", "nothing to hide in here, only words", 5, parent="toolu_1")
    mixed = [line for pair in zip(own, sub, strict=False) for line in pair]
    mixed += own[len(sub) :] + sub[len(own) :]
    out = _redacted([_start(), _start("toolu_1"), *mixed])
    assert _kept(out, "text_delta") == ""
    assert _kept(out, "text_delta", "toolu_1") == "nothing to hide in here, only words"


def test_pieces_of_two_messages_are_not_one_text() -> None:
    half = len(SECRET) // 2
    first = [_start(), _piece("text_delta", "a" + SECRET[:half]), _end()]
    second = [_start(), _piece("text_delta", SECRET[half:] + "b"), _end()]
    out = _redacted([*first, *second])
    assert out == ("\n".join([*first, *second]) + "\n").encode()


def test_pieces_split_by_an_escape_or_an_invisible_character_are_read_as_what_they_show() -> None:
    # In a tool's input the text is itself JSON: a character may be written as an escape, and
    # the escape itself may be cut in two.
    written = json.dumps({"command": "echo " + SECRET}).replace("t", "\\u0074")
    out = _redacted([_start(), *_pieces("input_json_delta", written, 7)])
    left = _kept(out, "input_json_delta")
    assert left.startswith('{"') and SECRET[-6:] not in left
    assert "\\u0074" not in left.split("echo")[-1]
    half = len(SECRET) // 2
    split = [_piece("text_delta", SECRET[:half] + "\u200b"), _piece("text_delta", SECRET[half:])]
    assert _kept(_redacted([_start(), *split]), "text_delta") == ""


def test_a_credential_that_itself_reads_as_an_escape_is_found_as_it_is_written() -> None:
    # With its escapes undone the text shows other characters, so only the first reading finds it.
    secret = "tok\\u0041-not-a-real-credential"
    lines = [_start(), *_pieces("text_delta", secret[:9] + "\u200b" + secret[9:], 5)]
    out = redact_text("\n".join(lines).encode(), secret, MARK)
    assert _kept(out, "text_delta") == ""


def test_each_time_it_is_written_goes() -> None:
    said = f"{SECRET} and once more, after a good many other words, {SECRET}"
    left = _kept(_redacted([_start(), *_pieces("text_delta", said, 5)]), "text_delta")
    assert "once more, after a good many other" in left
    assert "sk-t" not in left and SECRET[-4:] not in left


def test_a_failure_of_the_reading_takes_the_whole_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> set[int]:
        raise RecursionError

    monkeypatch.setattr(canaries, "_pieces_showing", broken)
    assert _redacted([_start(), *_pieces("text_delta", SECRET, 5)]) == MARK.encode()


def test_a_recorded_stream_that_holds_no_credential_keeps_every_byte() -> None:
    data = RECORDED.read_bytes()
    assert b"content_block_delta" in data
    assert redact_text(data, SECRET, MARK) == data


def test_a_piece_of_an_odd_shape_is_no_reason_to_lose_the_stream() -> None:
    odd = [
        _event({"type": "content_block_delta"}),
        _event({"type": "content_block_delta", "index": [1], "delta": "content_block_delta"}),
        json.dumps({"event": "content_block_delta"}),
        json.dumps(["content_block_delta"]),
        "content_block_delta, not an event",
    ]
    assert _redacted(odd) == ("\n".join(odd) + "\n").encode()
