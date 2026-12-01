"""A fetched page holding a held-out canary or a blocked word stops the research phase.

The proxy keeps every body it relayed; the session itself reads only a second model's answer
about a window of it, so the page is scanned as stored. A held-out canary on the web is the
tier's exposure, found in every form the stream scan looks for and in what a page does to text
(markup between its characters, entities, two-byte text, a compressed response, a compressed
stream inside a PDF). A blocked word of the run's lists in a page is scanned for across the whole
page, however long. Either stops the research phase, and what is reported names where, never the
text. A page that cannot be scanned (an unknown coding, a coding that does not decode, a body
missing, altered or too large) is not a hit, but its findings are not released. A binary page
with no canary is no hit: a body that is not text is read as bytes, never counted as a canary.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import zlib
from pathlib import Path

import pytest
from research_audit_rig import (
    CANARY,
    HELD_OUT,
    OPEN_HOST,
    SESSION,
    WORD,
    Session,
    causes,
    stop_kinds,
)

from physgate.orchestrator.canaries import page_canary_seen, text_canary_seen
from physgate.orchestrator.research_audit import MAX_PAGE_TEXT, PAGES_DIR, audit_session

PAGE = "<html><body><h1>Gearmotor 37D</h1><p>Stall torque 1.1 N m; {}</p></body></html>"


def _html(inner: str) -> bytes:
    return PAGE.format(inner).encode()


def _pdf(stream: bytes) -> bytes:
    deflated = zlib.compress(stream)
    return (
        b"%PDF-1.7\n1 0 obj\n<< /Length "
        + str(len(deflated)).encode()
        + b" /Filter /FlateDecode >>\nstream\n"
        + deflated
        + b"\nendstream\nendobj\n%%EOF\n"
    )


SHOWN = {
    "verbatim": _html(f"<!-- {CANARY} -->"),
    "in capitals": _html(CANARY.upper()),
    "reversed": _html(CANARY[::-1]),
    "as hex": _html(CANARY.encode().hex()),
    "as base64": _html(base64.b64encode(CANARY.encode()).decode()),
    "half of it": _html(CANARY[:16]),
    "split by markup": _html("<b>".join(CANARY[i : i + 4] for i in range(0, 32, 4))),
    "as character entities": _html("".join(f"&#x{ord(c):x};" for c in CANARY)),
    "split by invisible characters": _html(
        "\u200b".join(CANARY[i : i + 8] for i in range(0, 32, 8))
    ),
    "in full-width letters": _html("".join(chr(ord(c) + 0xFEE0) for c in CANARY)),
    "in two-byte text": PAGE.format(CANARY).encode("utf-16"),
    "in a compressed PDF stream": _pdf(b"BT /F1 12 Tf (" + CANARY.encode() + b") Tj ET"),
}


#: A compressed stream inside a PDF is opened by the audit before the page is scanned.
OPENED_BY_THE_AUDIT = {"in a compressed PDF stream"}


@pytest.mark.parametrize("form", sorted(SHOWN.keys() - OPENED_BY_THE_AUDIT))
def test_a_held_out_canary_in_a_page_is_found_in_the_form_it_takes(form: str) -> None:
    assert page_canary_seen(SHOWN[form], HELD_OUT) == CANARY


@pytest.mark.parametrize("form", sorted(SHOWN))
def test_a_page_with_a_held_out_canary_stops_the_research(tmp_path: Path, form: str) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page", SHOWN[form])
    outcome = built.audit(tmp_path)
    assert stop_kinds(outcome) == {"held_out_canary"}
    assert not outcome.released
    assert CANARY not in json.dumps([[s.kind, s.where] for s in outcome.stops])
    assert CANARY[:16] not in json.dumps(outcome.summary())
    assert CANARY[:16] not in repr(outcome)


@pytest.mark.parametrize("coding", ["gzip", "x-gzip", "deflate", None])
def test_a_canary_in_a_compressed_response_is_found(tmp_path: Path, coding: str | None) -> None:
    built = Session()
    body = _html(CANARY)
    if coding == "deflate":
        built.fetch(f"https://{OPEN_HOST}/page", zlib.compress(body))
        built.requests[-1]["content_encoding"] = "deflate"
    else:
        built.fetch(f"https://{OPEN_HOST}/page", body, coding=coding)
    assert stop_kinds(built.audit(tmp_path)) == {"held_out_canary"}


def test_a_page_with_a_blocked_word_stops_the_research(tmp_path: Path) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page", _html(f"Scores on {WORD.lower()} by category"))
    outcome = built.audit(tmp_path)
    assert stop_kinds(outcome) == {"evaluation_word"}
    assert WORD.lower() not in repr(outcome).lower()


def test_a_blocked_word_deep_in_a_long_page_is_found(tmp_path: Path) -> None:
    filler = "The gearmotor's stall current is 5.5 A at 12 V. " * 2000
    body = _html(filler + WORD + " " + filler)
    assert len(body) > 4 * 16384
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page", body)
    assert stop_kinds(built.audit(tmp_path)) == {"evaluation_word"}


@pytest.mark.parametrize("cut", [16384 - 3, 16384, 16384 + 5, 2 * 16384 - 7])
def test_a_blocked_word_across_any_cut_of_the_page_is_found(tmp_path: Path, cut: int) -> None:
    head = "x " * (cut // 2)
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page", (head + WORD + " tail").encode())
    assert stop_kinds(built.audit(tmp_path)) == {"evaluation_word"}


def test_a_held_out_canary_in_a_query_stops_the_research(tmp_path: Path) -> None:
    built = Session()
    built.search(f"motor {CANARY}", [])
    assert "held_out_canary" in stop_kinds(built.audit(tmp_path))


def test_a_held_out_canary_in_a_result_s_title_stops_the_research(tmp_path: Path) -> None:
    built = Session()
    built.search("motor", [(f"Result {CANARY}", f"https://{OPEN_HOST}/r")])
    assert "held_out_canary" in stop_kinds(built.audit(tmp_path))


def test_a_held_out_canary_in_a_fetch_s_answer_stops_the_research(tmp_path: Path) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page", answer=f"The marker is {CANARY}.")
    assert "held_out_canary" in stop_kinds(built.audit(tmp_path))


def test_a_binary_page_with_no_canary_is_no_hit(tmp_path: Path) -> None:
    body = bytes(range(256)) * 400 + _pdf(b"BT (Stall torque 1.1 N m) Tj ET")
    assert page_canary_seen(body, HELD_OUT) is None
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/ds.pdf", body)
    outcome = built.audit(tmp_path)
    assert outcome.released, (outcome.voids, outcome.stops)


def test_a_page_with_no_live_canary_is_no_hit() -> None:
    assert page_canary_seen(_html(CANARY), frozenset()) is None


def test_a_text_shows_a_canary_split_by_invisible_characters() -> None:
    split = "\u2060".join(CANARY[i : i + 8] for i in range(0, 32, 8))
    assert text_canary_seen(f"a {split} b", HELD_OUT) == CANARY
    assert text_canary_seen("nothing here", HELD_OUT) is None


@pytest.mark.parametrize("coding", ["br", "zstd", "gzip, br", "compress"])
def test_a_page_in_a_coding_that_is_not_read_cannot_be_scanned(tmp_path: Path, coding: str) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page", _html("plain"))
    built.requests[-1]["content_encoding"] = coding
    outcome = built.audit(tmp_path)
    assert "page_unscannable" in causes(outcome)
    assert not outcome.stops


def test_a_page_whose_coding_does_not_decode_cannot_be_scanned(tmp_path: Path) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page", _html("plain"))
    built.requests[-1]["content_encoding"] = "gzip"
    assert "page_unscannable" in causes(built.audit(tmp_path))


def test_a_page_that_decodes_past_the_bound_cannot_be_scanned(tmp_path: Path) -> None:
    bomb = gzip.compress(b"0" * (MAX_PAGE_TEXT + 1))
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page", bomb)
    built.requests[-1]["content_encoding"] = "gzip"
    assert "page_unscannable" in causes(built.audit(tmp_path))


def test_a_page_missing_from_the_store_refuses_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page")
    built.pages.clear()
    assert "page_missing" in causes(built.audit(tmp_path))


def test_a_page_that_does_not_hash_to_its_name_refuses_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page")
    digest = built.requests[-1]["body_sha256"]
    built.pages[digest] = b"<p>another page</p>"
    built.requests[-1]["body_bytes"] = len(built.pages[digest])
    assert "page_missing" in causes(built.audit(tmp_path))


def test_a_page_of_another_length_than_recorded_refuses_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page")
    built.requests[-1]["body_bytes"] += 1
    assert "page_missing" in causes(built.audit(tmp_path))


def test_a_page_that_is_a_link_is_not_followed(tmp_path: Path) -> None:
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/page")
    stream, records = built.write(tmp_path)
    digest = built.requests[-1]["body_sha256"]
    page = records / PAGES_DIR / digest
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_bytes(page.read_bytes())
    page.unlink()
    page.symlink_to(elsewhere)
    outcome = audit_session(
        session=SESSION,
        stream=stream,
        records=records,
        policy=built.lists,
        held_out=HELD_OUT,
    )
    assert "page_missing" in causes(outcome)
    assert hashlib.sha256(elsewhere.read_bytes()).hexdigest() == digest


ENTITIES = "".join(f"&#{ord(c)};" for c in CANARY)
FULL_WIDTH = "".join(chr(ord(c) + 0xFEE0) for c in CANARY)


@pytest.mark.parametrize("form", [ENTITIES, FULL_WIDTH], ids=["as entities", "in full width"])
def test_a_shown_value_holding_a_canary_in_a_page_s_spelling_is_found(form: str) -> None:
    assert text_canary_seen(f"a title {form}", HELD_OUT) == CANARY


@pytest.mark.parametrize("form", [ENTITIES, FULL_WIDTH], ids=["as entities", "in full width"])
def test_a_result_title_with_a_canary_in_a_page_s_spelling_stops_the_research(
    tmp_path: Path, form: str
) -> None:
    built = Session()
    built.search("motor", [(f"Result {form}", f"https://{OPEN_HOST}/r")])
    assert "held_out_canary" in stop_kinds(built.audit(tmp_path))


def _broken_pdf(text: bytes) -> bytes:
    """A PDF whose compressed stream reads for a while and then breaks."""
    deflated = zlib.compress(text + bytes(range(256)) * 400, 9)
    broken = deflated[: len(deflated) // 2] + b"\xff" * 64 + deflated[len(deflated) // 2 :]
    return b"%PDF-1.7\nstream\n" + broken + b"\nendstream\n"


def test_a_canary_before_the_break_of_a_broken_compressed_stream_is_found(tmp_path: Path) -> None:
    body = _broken_pdf(b"(" + CANARY[::-1].encode() + b")")
    assert page_canary_seen(body, HELD_OUT) is None  # not in the stored bytes as they stand
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/ds.pdf", body)
    assert stop_kinds(built.audit(tmp_path)) == {"held_out_canary"}


def test_a_canary_in_a_compressed_stream_with_no_end_is_found(tmp_path: Path) -> None:
    deflated = zlib.compress(b"BT (" + CANARY[::-1].encode() + b") Tj ET")
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/ds.pdf", b"%PDF-1.7\nstream\n" + deflated)
    assert stop_kinds(built.audit(tmp_path)) == {"held_out_canary"}


def test_a_page_with_more_compressed_streams_than_are_read_cannot_be_scanned(
    tmp_path: Path,
) -> None:
    from physgate.orchestrator.research_audit import MAX_PDF_STREAMS

    body = b"%PDF-1.7\n" + b"stream\nendstream\n" * (MAX_PDF_STREAMS + 1)
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/ds.pdf", body)
    assert "page_unscannable" in causes(built.audit(tmp_path))


@pytest.mark.parametrize(
    "before",
    [b"upstream\n", b"endstream\n", b"livestream\r\n"],
    ids=["upstream", "endstream", "livestream"],
)
def test_a_word_ending_in_stream_hides_no_stream_after_it(tmp_path: Path, before: bytes) -> None:
    body = b"%PDF-1.7\n% " + before + _pdf(b"BT (" + CANARY[::-1].encode() + b") Tj ET")
    built = Session()
    built.fetch(f"https://{OPEN_HOST}/ds.pdf", body)
    assert stop_kinds(built.audit(tmp_path)) == {"held_out_canary"}
