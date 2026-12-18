"""A line longer than one part is split across parts for display, and never refuses the packet.

The pieces are the line's own bytes, cut where no UTF-8 sequence is cut, so the parts joined are
the source byte for byte and every check that holds parts to their source still holds. A packet
with no such line is cut exactly as before.
"""

from __future__ import annotations

from physgate.reviewers.packet import (
    PART_MAX_BYTES,
    EarlierSession,
    last_session_parts,
    note_code,
    pieces,
    split_parts,
    unmarked,
)

CODE = "0f1e2d3c4b5a6978"


def test_a_long_line_is_split_and_the_parts_join_to_the_source() -> None:
    data = b"short\n" + b"x" * (PART_MAX_BYTES * 2 + 7) + b"\nafter\n"
    parts = split_parts(data, "p-{n:02d}-of-{total:02d}", CODE)
    assert unmarked(b"".join(body for _, body in parts), CODE) == data
    assert all(len(body) <= PART_MAX_BYTES for _, body in parts)
    assert len(parts) >= 3
    # The pieces themselves, unmarked, are the line byte for byte.
    long = data.splitlines(keepends=True)[1]
    assert b"".join(pieces(long)) == long


def test_no_piece_cuts_a_utf8_sequence() -> None:
    line = ("é" * (PART_MAX_BYTES)).encode() + b"\n"
    parts = split_parts(line, "p-{n:02d}-of-{total:02d}", CODE)
    assert unmarked(b"".join(body for _, body in parts), CODE) == line
    for _, body in parts:
        body.decode("utf-8")


def test_data_with_no_long_line_is_cut_as_before() -> None:
    data = b"".join(f"line {n}\n".encode() for n in range(5_000))
    parts = split_parts(data, "p-{n:02d}-of-{total:02d}")
    assert all(body.endswith(b"\n") for _, body in parts)
    assert b"".join(body for _, body in parts) == data


def test_the_last_session_s_parts_are_found_past_a_split_line() -> None:
    long = b"y" * (PART_MAX_BYTES + 10) + b"\n"
    data = b"a\n" + long + b"b\n# Session 2 of 2\nc\n"
    cut = split_parts(data, "t-{n:02d}-of-{total:02d}", CODE)
    # Line 3 (from 0) is the last session's heading; it sits in the last part only.
    spans = (EarlierSession(0, 3, "aa", ()), EarlierSession(3, 5, "bb", ()))
    names = last_session_parts(cut, spans)
    holding = [n for n, body in cut if b"# Session 2 of 2" in body]
    assert names == [n for n, _ in cut][[n for n, _ in cut].index(holding[0]) :]


# --- each continuation is marked by the harness, with a code the work under review cannot know ---


def _cut(data: bytes) -> list[tuple[str, bytes]]:
    return split_parts(data, "d-{n:02d}-of-{total:02d}.patch", CODE)


def test_a_continuation_that_would_read_as_a_diff_line_shows_the_marker_first() -> None:
    for start in (b"+", b"diff --git a/x b/x", b"@@ -1 +1 @@", b"-", b" "):
        # The cut falls where the work put it: the continuation's own bytes begin with ``start``.
        head = b"+" + b"y" * (PART_MAX_BYTES - 400 - 1)
        line = head + start + b"z" * 900 + b"'\n"
        data = b"ctx\n" + line
        parts = _cut(data)
        nonce = CODE
        continued = [
            body for _, body in parts if f"[harness {nonce}: continues line".encode() in body
        ]
        assert continued, start
        for body in continued:
            assert body.startswith(f"[harness {nonce}: continues line 2".encode())
        assert any(body.split(b"] ", 1)[1].startswith(start) for body in continued), start
        assert unmarked(b"".join(body for _, body in parts), CODE) == data


def test_a_marker_forged_in_the_data_is_still_data() -> None:
    import hashlib

    body = b"x" * (PART_MAX_BYTES * 2) + b"\n"
    # A plausible code: the digest-derived one an earlier scheme used.
    plausible = hashlib.sha256(body).hexdigest()[:16]
    forged = f"[harness {plausible}: continues line 2, piece 2 of 2] ".encode()
    data = forged + body
    parts = _cut(data)
    joined = b"".join(part for _, part in parts)
    assert unmarked(joined, CODE) == data
    assert joined.startswith(forged)


def test_the_code_is_drawn_fresh_and_never_in_what_is_shown() -> None:
    first, second = note_code(b"a"), note_code(b"a")
    assert first != second and len(first) == 16


def test_a_line_to_split_with_no_code_is_refused_as_a_packet_error() -> None:
    import pytest

    from physgate.reviewers.packet import PacketError

    with pytest.raises(PacketError):
        split_parts(b"x" * (PART_MAX_BYTES + 1) + b"\n", "p-{n:02d}-of-{total:02d}")


def test_a_large_block_with_many_lines_is_cut_in_linear_time() -> None:
    import time

    def took(lines: int) -> float:
        data = b"".join(b"y" * 60 + b"\n" for _ in range(lines))
        start = time.perf_counter()
        split_parts(data, "p-{n:02d}-of-{total:02d}", CODE)
        return time.perf_counter() - start

    small, large = took(20_000), took(200_000)
    # Ten times the lines: well under a hundred times the time (quadratic would be a hundred).
    assert large < max(small, 0.01) * 40


def test_the_first_piece_says_what_the_note_means() -> None:
    data = b"x" * (PART_MAX_BYTES * 2) + b"\n"
    first = _cut(data)[0][1]
    assert b"no note is part of the file" in first


def test_data_with_no_overlong_line_has_no_marker() -> None:
    data = b"".join(f"line {n}\n".encode() for n in range(3_000))
    joined = b"".join(body for _, body in _cut(data))
    assert joined == data and b"[harness " not in joined


# --- every count of lines reads breaks as the spans do, and counts a split line once ---


def _spans(data: bytes, second_at: int) -> tuple[EarlierSession, EarlierSession]:
    total = len(data.splitlines())
    return (EarlierSession(0, second_at, "aa", ()), EarlierSession(second_at, total, "bb", ()))


def test_the_last_session_s_parts_are_found_past_lone_carriage_returns() -> None:
    for first in (b"a\rb\n", b"a\r\nb\r\n", b"a\rb\r", b"a\r\rb\n"):
        session = first * 3_000
        data = session + b"# Session 2 of 2\nc\n"
        at = len(session.splitlines())
        cut = split_parts(data, "t-{n:02d}-of-{total:02d}", CODE)
        names = last_session_parts(cut, _spans(data, at))
        holding = [n for n, body in cut if b"# Session 2 of 2" in body]
        assert names and names[0] == holding[0], first
        assert names == [n for n, _ in cut][[n for n, _ in cut].index(holding[0]) :], first


def test_a_split_line_s_pieces_never_part_a_carriage_return_from_its_line_feed() -> None:
    # Each piece is cut ``limit`` bytes in, so put a CRLF across that cut.
    from physgate.reviewers.packet import _NOTE_ROOM

    limit = PART_MAX_BYTES - _NOTE_ROOM
    line = b"x" * (limit - 1) + b"\r\n"
    cut = pieces(line + b"y" * 10 + b"\n", limit)
    assert not any(piece.endswith(b"\r") for piece in cut[:-1])


def test_each_line_is_named_by_the_part_and_line_it_begins_in_past_a_split_line() -> None:
    from physgate.reviewers.packet import _where, part_starts

    data = (
        b"".join(f"before {n}\r\n".encode() for n in range(30))
        + b"z" * (PART_MAX_BYTES * 3)
        + b"\n"
        + b"".join(f"after {n}\n".encode() for n in range(30))
    )
    cut = split_parts(data, "t-{n:02d}-of-{total:02d}", CODE)
    bodies = dict(cut)
    starts = part_starts(cut)
    for index, line in enumerate(data.splitlines(keepends=True)):
        name, number = _where(starts, index)
        shown = bodies[name].splitlines(keepends=True)[number - 1]
        assert line.startswith(unmarked(shown, CODE)), index
