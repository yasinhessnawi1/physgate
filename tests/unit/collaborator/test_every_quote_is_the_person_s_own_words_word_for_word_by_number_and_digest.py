"""Every quote is the person's own words, word for word, named by number and digest.

An answer that quotes the person names the message by its number in the record and by that
message's sha256, and gives the words. The words must be in that message exactly, as whole
words. Anything else is refused, the refusal names the quote by its place and never repeats it,
and the check reads the record from its file each time.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from physgate.collaborator import record
from physgate.collaborator.record import (
    RECORD_NAME,
    Quantity,
    Quote,
    RecordError,
    StreamRef,
    append,
    check_quotes,
    quote_refusal,
    read_record,
    sha256_of,
)

AT = "2026-12-01T10:00:00.000000Z"
FIRST = "I want a small desk lamp that dims."
SECOND = "It must draw at most 0.5 A from a 5 V supply. Not more."
QUESTION = "Should it draw at most 2 A?"


def _record(tmp_path: Path) -> Path:
    path = tmp_path / RECORD_NAME
    append(
        path,
        at=AT,
        actor="deterministic",
        action="open",
        outcome="carried_out",
        arguments={"operator": "Ada", "intake_id": "i-1"},
    )
    for text in (FIRST, SECOND):
        append(
            path,
            at=AT,
            actor="human",
            action="message",
            outcome="recorded",
            operator="Ada",
            arguments={"text": text, "text_sha256": sha256_of(text)},
        )
    append(
        path,
        at=AT,
        actor="collaborator",
        action="ask",
        outcome="accepted",
        arguments={"question": QUESTION},
        model="claude-opus-5-5",
        session_id="s-1",
        claude_version="2.1.322",
        prompt_sha256="a" * 64,
        stream=StreamRef(
            path="calls/0001/stdout.jsonl", sha256="b" * 64, length=Quantity(value=1, unit="byte")
        ),
    )
    append(
        path,
        at=AT,
        actor="human",
        action="confirm",
        outcome="recorded",
        operator="Ada",
        arguments={"brief_sha256": "c" * 64},
    )
    return path


def _quote(text: str, turn: int = 3, of: str = SECOND) -> Quote:
    return Quote(turn=turn, sha256=sha256_of(of), text=text)


@pytest.mark.parametrize(
    "text",
    [
        SECOND,
        "at most 0.5 A",
        "0.5 A",
        "0.5 A from a 5",
        "5 V supply.",
        "It",
        "Not more.",
        "supply. Not",
    ],
)
def test_words_that_are_in_the_message_exactly_as_whole_words_are_a_quote(
    tmp_path: Path, text: str
) -> None:
    assert check_quotes(_record(tmp_path), [_quote(text)]) is None


@pytest.mark.parametrize(
    ("quote", "said"),
    [
        (_quote("at most 0.6 A"), "not in the message at turn 3 word for word"),
        (_quote("at most  0.5 A"), "not in the message at turn 3 word for word"),
        (_quote("At most 0.5 A"), "not in the message at turn 3 word for word"),
        (_quote("at most 0.5 A from a 5 V supply. Not less"), "word for word"),
        (_quote("at most 0.5 A from a 12 V supply"), "word for word"),
        (_quote("mus"), "as whole words"),
        (_quote("t most 0.5 A"), "as whole words"),
        (_quote("5 A"), "as whole words"),
        (_quote(".5 A"), "as whole words"),
        (_quote("0.5 A from a 5 V supply. No"), "as whole words"),
        (_quote("a small desk lamp"), "word for word"),
        (_quote("a small desk lamp", turn=2, of=SECOND), "another sha256"),
        (_quote("at most 0.5 A", turn=2, of=FIRST), "word for word"),
        (_quote("at most 2 A", turn=4, of=QUESTION), "turn 4, which is no message of the person's"),
        (_quote("c" * 64, turn=5, of="c" * 64), "turn 5, which is no message of the person's"),
        (_quote("Ada", turn=1, of="Ada"), "turn 1, which is no message of the person's"),
        (_quote("at most 0.5 A", turn=9), "turn 9, which is no message of the person's"),
        (_quote(". "), "holds no word"),
    ],
)
def test_a_quote_that_is_not_the_person_s_words_is_refused_and_never_repeated(
    tmp_path: Path, quote: Quote, said: str
) -> None:
    refused = check_quotes(_record(tmp_path), [quote])

    assert refused is not None and said in refused
    assert refused.startswith("quote 1 ")
    assert quote.text not in refused


def test_a_number_cut_out_of_a_longer_number_is_no_quote_of_it(tmp_path: Path) -> None:
    path = tmp_path / RECORD_NAME
    append(
        path,
        at=AT,
        actor="deterministic",
        action="open",
        outcome="carried_out",
        arguments={"operator": "Ada", "intake_id": "i-1"},
    )
    text = "The limit is 150 mA, never 15."
    append(
        path,
        at=AT,
        actor="human",
        action="message",
        outcome="recorded",
        operator="Ada",
        arguments={"text": text, "text_sha256": sha256_of(text)},
    )

    assert check_quotes(path, [Quote(turn=2, sha256=sha256_of(text), text="50 mA")]) is not None
    assert check_quotes(path, [Quote(turn=2, sha256=sha256_of(text), text="is 15")]) is not None
    assert check_quotes(path, [Quote(turn=2, sha256=sha256_of(text), text="never 15")]) is None
    assert check_quotes(path, [Quote(turn=2, sha256=sha256_of(text), text="150 mA")]) is None


def _said(tmp_path: Path, text: str) -> Path:
    path = tmp_path / RECORD_NAME
    append(
        path,
        at=AT,
        actor="deterministic",
        action="open",
        outcome="carried_out",
        arguments={"operator": "Ada", "intake_id": "i-1"},
    )
    append(
        path,
        at=AT,
        actor="human",
        action="message",
        outcome="recorded",
        operator="Ada",
        arguments={"text": text, "text_sha256": sha256_of(text)},
    )
    return path


CUT = [
    ("The wheel turns at 1 200 rpm.", "200 rpm", "1 200 rpm"),
    ("The wheel turns at 1\u00a0200 rpm.", "200 rpm", "1\u00a0200 rpm"),
    ("The wheel turns at 1'200 rpm.", "200 rpm", "1'200 rpm"),
    ("It weighs 1/2 kg.", "2 kg", "1/2 kg"),
    ("It works at -20 °C.", "20 °C", "-20 °C"),
    ("It holds 5 × 10³ Pa.", "10³ Pa", "5 × 10³ Pa"),
    ("It draws .9 A.", "9 A", ".9 A"),
]


@pytest.mark.parametrize(("message", "cut", "whole"), CUT)
def test_no_part_of_a_number_is_a_quote_however_the_number_is_written(
    tmp_path: Path, message: str, cut: str, whole: str
) -> None:
    path = _said(tmp_path, message)

    refused = check_quotes(path, [Quote(turn=2, sha256=sha256_of(message), text=cut)])
    assert refused is not None and "as whole words" in refused
    assert check_quotes(path, [Quote(turn=2, sha256=sha256_of(message), text=whole)]) is None


def _drafted(path: Path, quote: Quote) -> None:
    append(
        path,
        at=AT,
        actor="collaborator",
        action="draft",
        outcome="accepted",
        arguments={"section": "context", "text": "It turns."},
        quotes=(quote,),
        model="claude-opus-5-5",
        session_id="s-1",
        claude_version="2.1.322",
        prompt_sha256="a" * 64,
        stream=StreamRef(
            path="calls/0001/stdout.jsonl", sha256="b" * 64, length=Quantity(value=1, unit="byte")
        ),
    )


def test_a_record_an_earlier_version_wrote_with_such_a_quote_is_still_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    message, cut, _ = CUT[0]
    path = _said(tmp_path, message)
    quote = Quote(turn=2, sha256=sha256_of(message), text=cut)
    # This version writes no such line.
    with pytest.raises(RecordError, match="as whole words"):
        _drafted(path, quote)
    assert len(read_record(path)) == 2
    # An earlier one did: its check knew only digits joined by a point or a comma.
    with monkeypatch.context() as earlier:
        earlier.setattr(record, "_NUMBER", re.compile(r"\d+(?:[.,]\d+)*"))
        _drafted(path, quote)

    try:
        read = read_record(path)
    except RecordError as refused:
        pytest.fail(f"the older record is no longer read: {refused}")
    assert read[-1].quotes == (quote,)
    # What the earlier version refused is refused in a record too.
    path.write_bytes(path.read_bytes().replace(b'"text": "200 rpm"', b'"text": "00 rpm"'))
    with pytest.raises(RecordError, match="as whole words"):
        read_record(path)


def test_one_false_quote_among_true_ones_refuses_and_is_named_by_its_place(tmp_path: Path) -> None:
    quotes = [_quote("at most 0.5 A"), _quote("5 V supply"), _quote("at most 5 A")]

    refused = check_quotes(_record(tmp_path), quotes)

    assert refused is not None and refused.startswith("quote 3 ")


def test_the_check_reads_the_record_s_file_each_time_and_not_what_was_read_before(
    tmp_path: Path,
) -> None:
    path = _record(tmp_path)
    lines = read_record(path)
    quote = _quote("at most 0.5 A")
    assert quote_refusal(lines, [quote]) is None and check_quotes(path, [quote]) is None

    path.write_bytes(path.read_bytes().replace(b"0.5 A", b"5.0 A"))

    # The lines read before still say what they said; the file no longer does.
    assert quote_refusal(lines, [quote]) is None
    with pytest.raises(RecordError):
        check_quotes(path, [quote])
