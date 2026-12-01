"""The record is appended, chained by digest, and read back as strictly as it is written.

``conversation.jsonl`` is the only account of an interview: what the person wrote, what the
model answered, what the harness did. Each line names its number and the sha256 of the line
before it. A reader takes nothing on trust: a line changed, taken out, put in, cut short, or
one the writer could not have written given the lines before it, refuses the whole record, and
so do bytes that are not UTF-8, not JSON or not a line's form. Every refusal is the record's own
error, never a raw one.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from physgate.collaborator.actions import ALLOWED_ACTIONS
from physgate.collaborator.record import (
    ACTIONS,
    CLOSING,
    FIRST,
    QUOTING,
    RECORD_NAME,
    Quantity,
    Quote,
    RecordError,
    StreamRef,
    append,
    messages,
    read_ended_record,
    read_record,
    sha256_of,
    write_whole,
)

AT = "2026-12-01T10:00:00.000000Z"
MESSAGE = "It must draw at most 0.5 A from a 5 V supply."
OF_THE_MODEL: dict[str, Any] = {
    "model": "claude-opus-5-5",
    "session_id": "s-1",
    "claude_version": "2.1.322",
    "prompt_sha256": "a" * 64,
    "stream": StreamRef(
        path="calls/0001/stdout.jsonl", sha256="b" * 64, length=Quantity(value=10, unit="byte")
    ),
}


def _opened(path: Path, operator: str = "Ada") -> None:
    append(
        path,
        at=AT,
        actor="deterministic",
        action="open",
        outcome="carried_out",
        arguments={"operator": operator, "intake_id": "i-1"},
    )


def _message(path: Path, text: str = MESSAGE, operator: str = "Ada") -> None:
    append(
        path,
        at=AT,
        actor="human",
        action="message",
        outcome="recorded",
        operator=operator,
        arguments={"text": text, "text_sha256": sha256_of(text)},
    )


def _record(tmp_path: Path) -> Path:
    path = tmp_path / RECORD_NAME
    _opened(path)
    _message(path)
    append(
        path,
        at=AT,
        actor="collaborator",
        action="draft",
        outcome="accepted",
        arguments={"section": "context", "text": "A lamp."},
        quotes=(Quote(turn=2, sha256=sha256_of(MESSAGE), text="at most 0.5 A"),),
        **OF_THE_MODEL,
    )
    return path


def _raw(path: Path) -> list[bytes]:
    return path.read_bytes().split(b"\n")[:-1]


def _rechained(lines: list[dict[str, Any]]) -> bytes:
    """``lines`` written as the writer writes them, each numbered and chained to the one before."""
    out, prev = b"", FIRST
    for seq, line in enumerate(lines, start=1):
        raw = json.dumps({**line, "seq": seq, "prev": prev}, sort_keys=True).encode("ascii")
        out += raw + b"\n"
        prev = hashlib.sha256(raw).hexdigest()
    return out


def test_what_is_appended_is_read_back_line_for_line_and_each_line_names_the_one_before(
    tmp_path: Path,
) -> None:
    path = _record(tmp_path)

    lines = read_record(path)
    raw = _raw(path)
    assert [line.seq for line in lines] == [1, 2, 3]
    assert lines[0].prev == FIRST
    assert [line.prev for line in lines[1:]] == [hashlib.sha256(r).hexdigest() for r in raw[:2]]
    assert messages(lines) == {2: MESSAGE}
    assert lines[2].quotes[0].text == "at most 0.5 A"
    # Plain ASCII on disk, whatever was said: nothing in the file can turn a terminal's text.
    assert all(byte < 0x80 for byte in path.read_bytes())


def test_an_append_reads_the_file_first_so_two_writers_never_fork_the_chain(tmp_path: Path) -> None:
    path = _record(tmp_path)
    # Another process's append, between two of this one's: the next line chains to it.
    _message(path, "And it dims.")
    _message(path, "By a knob.")

    assert [line.seq for line in read_record(path)] == [1, 2, 3, 4, 5]


def test_an_append_is_written_through_to_the_disk_before_it_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced: list[int] = []
    real = os.fsync

    def fsync(fd: int) -> None:
        synced.append(os.fstat(fd).st_size)
        real(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    path = tmp_path / RECORD_NAME
    _opened(path)
    _message(path)

    # Each append synced the file with its own line already in it.
    assert synced == [len(b"\n".join(_raw(path)[:1])) + 1, path.stat().st_size]


def test_the_record_is_never_opened_through_a_link(tmp_path: Path) -> None:
    path = _record(tmp_path)
    elsewhere = tmp_path / "elsewhere.jsonl"
    path.rename(elsewhere)
    path.symlink_to(elsewhere)

    with pytest.raises(RecordError):
        read_record(path)
    with pytest.raises(RecordError):
        _message(path, "written through a link")
    assert len(_raw(elsewhere)) == 3


@pytest.mark.parametrize(
    "change",
    [
        lambda raw: [raw[0], raw[1].replace(b"0.5 A", b"5.0 A"), raw[2]],
        # A change that leaves the line a line the writer could have written: only the chain
        # of digests can tell.
        lambda raw: [raw[0], raw[1].replace(b"T10:00:00", b"T11:00:00"), raw[2]],
        lambda raw: [raw[0], raw[2]],
        lambda raw: [raw[1], raw[2]],
        lambda raw: [raw[0], raw[1], raw[1], raw[2]],
        lambda raw: [raw[0], raw[2], raw[1]],
        lambda raw: [*raw, raw[1]],
    ],
    ids=[
        "a word changed",
        "a time changed",
        "a line taken out",
        "the opening taken out",
        "a line put in",
        "two lines swapped",
        "an old line appended again",
    ],
)
def test_a_line_changed_taken_out_or_put_in_refuses_the_record(tmp_path: Path, change: Any) -> None:  # noqa: ANN401
    path = _record(tmp_path)
    path.write_bytes(b"".join(line + b"\n" for line in change(_raw(path))))

    with pytest.raises(RecordError):
        read_record(path)
    with pytest.raises(RecordError):
        _message(path, "after the change")


def test_the_last_line_is_vouched_for_by_no_line_after_it(tmp_path: Path) -> None:
    # The limit of a chain with no signature, stated in the record's own words: a change to the
    # last line that leaves it a line the writer could have written is not seen until a line
    # follows it, and then every later append chains to the changed bytes.
    path = _record(tmp_path)
    raw = _raw(path)
    path.write_bytes(
        b"".join(line + b"\n" for line in [*raw[:2], raw[2].replace(b"A lamp.", b"A lamp!")])
    )

    assert read_record(path)[2].arguments["text"] == "A lamp!"
    # The same change one line earlier is refused: the last line names the bytes before it.
    path.write_bytes(
        b"".join(line + b"\n" for line in [raw[0], raw[1].replace(b"T10:00", b"T11:00"), raw[2]])
    )
    with pytest.raises(RecordError):
        read_record(path)


@pytest.mark.parametrize(
    "tail",
    [
        b"\xff\xfe\n",
        b"not json\n",
        b"[1, 2]\n",
        b'{"seq": 4}\n',
        b"{}\n",
        b'{"seq": 4',
        b"\n",
        b'"x"\n',
    ],
    ids=[
        "not UTF-8",
        "not JSON",
        "a list",
        "one field",
        "an empty object",
        "cut short",
        "an empty line",
        "a string",
    ],
)
def test_bytes_the_writer_never_wrote_refuse_the_record_with_its_own_error(
    tmp_path: Path, tail: bytes
) -> None:
    path = _record(tmp_path)
    with path.open("ab") as handle:
        handle.write(tail)

    with pytest.raises(RecordError):
        read_record(path)


def test_a_file_deeply_nested_is_refused_with_the_record_s_own_error(tmp_path: Path) -> None:
    path = tmp_path / RECORD_NAME
    path.write_bytes(b"[" * 200_000 + b"\n")

    with pytest.raises(RecordError):
        read_record(path)


def _lines(tmp_path: Path) -> list[dict[str, Any]]:
    return [json.loads(raw) for raw in _raw(_record(tmp_path))]


@pytest.mark.parametrize(
    ("at", "changed", "why"),
    [
        (1, {"operator": "Grace"}, "another person"),
        (
            1,
            {"arguments": {"text": MESSAGE, "text_sha256": sha256_of("other words")}},
            "not a line of this record",
        ),
        (1, {"arguments": {"text": MESSAGE}}, "not a line of this record"),
        (1, {"outcome": "accepted"}, "not a line of this record"),
        (1, {"action": "ask"}, "not a line of this record"),
        (1, {"model": "claude-opus-5-5"}, "not a line of this record"),
        (1, {"actor": "deterministic", "action": "open", "operator": None}, "opens"),
        (
            2,
            {"quotes": [{"turn": 2, "sha256": sha256_of(MESSAGE), "text": "at most 0.6 A"}]},
            "word for word",
        ),
        (2, {"quotes": [{"turn": 1, "sha256": sha256_of(MESSAGE), "text": "Ada"}]}, "no message"),
        (2, {"outcome": "refused"}, "not a line of this record"),
        (2, {"action": "ask"}, "not a line of this record"),
        (2, {"stream": None}, "not a line of this record"),
        (2, {"session_id": None}, "not a line of this record"),
        (2, {"action": "run_a_command"}, "not a line of this record"),
        (2, {"arguments": {"length": 5}}, "not a line of this record"),
        (2, {"arguments": {"length": {"value": 5}}}, "not a line of this record"),
        (2, {"unknown": "field"}, "not a line of this record"),
        (2, {"schema_version": 2}, "not a line of this record"),
        (
            2,
            {
                "stream": {
                    "path": "../../etc/passwd",
                    "sha256": "b" * 64,
                    "length": {"value": 1, "unit": "byte"},
                }
            },
            "not a line of this record",
        ),
    ],
)
def test_a_line_the_writer_could_not_have_written_is_refused_though_it_is_chained(
    tmp_path: Path, at: int, changed: dict[str, Any], why: str
) -> None:
    lines = _lines(tmp_path)
    lines[at] = {**lines[at], **changed}
    path = tmp_path / RECORD_NAME
    # Chained as the writer chains: only what the line says is wrong, so the chain cannot be
    # what refuses it.
    path.write_bytes(_rechained(lines))

    with pytest.raises(RecordError) as refused:
        read_record(path)
    assert why in str(refused.value)


def test_the_unchanged_lines_chained_the_same_way_are_read(tmp_path: Path) -> None:
    lines = _lines(tmp_path)
    path = tmp_path / RECORD_NAME
    path.write_bytes(_rechained(lines))

    assert len(read_record(path)) == 3


def test_a_line_that_cannot_follow_is_never_written(tmp_path: Path) -> None:
    path = _record(tmp_path)
    before = path.read_bytes()

    with pytest.raises(RecordError):
        _opened(path)
    with pytest.raises(RecordError):
        _message(path, operator="Grace")
    with pytest.raises(RecordError):
        _message(path, "a line with \u202e in it")
    with pytest.raises(RecordError):
        append(
            path,
            at=AT,
            actor="collaborator",
            action="draft",
            outcome="accepted",
            arguments={"section": "context", "text": "A lamp."},
            quotes=(Quote(turn=2, sha256=sha256_of(MESSAGE), text="at most 0.6 A"),),
            **OF_THE_MODEL,
        )
    with pytest.raises(RecordError):
        append(
            path,
            at=AT,
            actor="deterministic",
            action="delete_a_file",
            outcome="carried_out",
            arguments={},
        )
    assert path.read_bytes() == before


def test_the_model_s_recorded_actions_are_the_allowed_ones_and_a_call_that_gave_none() -> None:
    assert ACTIONS["collaborator"] == (*ALLOWED_ACTIONS, "no_answer")
    assert set(QUOTING) < set(ALLOWED_ACTIONS)


def test_a_file_written_whole_is_renamed_into_place_and_goes_through_no_link(
    tmp_path: Path,
) -> None:
    target = tmp_path / "a.md"
    outside = tmp_path / "outside"
    outside.write_bytes(b"untouched")
    # A link planted where the file is first written: it is removed, never written through.
    (tmp_path / ".a.md.part").symlink_to(outside)

    write_whole(target, b"the bytes")

    assert target.read_bytes() == b"the bytes" and not target.is_symlink()
    assert outside.read_bytes() == b"untouched"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.md", "outside"]


# ------------------------------------------------------------------- a record cut short at its end


def _ended(path: Path, action: str = "end") -> None:
    append(path, at=AT, actor="deterministic", action=action, outcome="carried_out", arguments={})


@pytest.mark.parametrize("closing", CLOSING)
def test_an_ended_record_is_read_whole_and_one_cut_short_by_whole_lines_is_refused(
    tmp_path: Path, closing: str
) -> None:
    path = _record(tmp_path)
    _message(path, "And a dimmer.")
    _ended(path, closing)
    whole = path.read_bytes()
    assert len(read_ended_record(path)) == 5

    for kept in range(1, 5):
        # Whole lines cut from the end leave a chain that holds: the plain reader takes it.
        path.write_bytes(b"".join(line + b"\n" for line in whole.split(b"\n")[:kept]))
        assert len(read_record(path)) == kept
        with pytest.raises(RecordError, match="not end, or the record was cut short"):
            read_ended_record(path)
    path.write_bytes(b"")
    with pytest.raises(RecordError, match="cut short"):
        read_ended_record(path)


def test_no_line_follows_the_line_that_ended_the_interview(tmp_path: Path) -> None:
    path = _record(tmp_path)
    _ended(path)

    with pytest.raises(RecordError, match="no line follows"):
        _message(path, "One more thing.")
    # Nor is one read that someone wrote there, chained as the writer chains.
    lines = [json.loads(raw) for raw in _raw(path)]
    extra = {**lines[1], "arguments": {"text": "x", "text_sha256": sha256_of("x")}}
    path.write_bytes(_rechained([*lines, extra]))
    with pytest.raises(RecordError, match="no line follows"):
        read_record(path)
