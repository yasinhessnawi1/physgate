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
    split_parts,
)


def test_a_long_line_is_split_and_the_parts_join_to_the_source() -> None:
    data = b"short\n" + b"x" * (PART_MAX_BYTES * 2 + 7) + b"\nafter\n"
    parts = split_parts(data, "p-{n:02d}-of-{total:02d}")
    assert b"".join(body for _, body in parts) == data
    assert all(len(body) <= PART_MAX_BYTES for _, body in parts)
    assert len(parts) >= 3


def test_no_piece_cuts_a_utf8_sequence() -> None:
    line = ("é" * (PART_MAX_BYTES)).encode() + b"\n"
    parts = split_parts(line, "p-{n:02d}-of-{total:02d}")
    assert b"".join(body for _, body in parts) == line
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
    cut = split_parts(data, "t-{n:02d}-of-{total:02d}")
    # Line 3 (from 0) is the last session's heading; it sits in the last part only.
    spans = (EarlierSession(0, 3, "aa", ()), EarlierSession(3, 5, "bb", ()))
    names = last_session_parts(cut, spans)
    holding = [n for n, body in cut if b"# Session 2 of 2" in body]
    assert names == [n for n, _ in cut][[n for n, _ in cut].index(holding[0]) :]
