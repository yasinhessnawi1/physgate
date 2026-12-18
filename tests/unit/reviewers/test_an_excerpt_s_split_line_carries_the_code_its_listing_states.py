"""An excerpt's split line carries the packet's one note code, the code its listing states.

An excerpt of an earlier session shows a line longer than half a part in pieces. Every note on
those pieces carries the code the packet records and its listing, read first, states; the
session's own fence nonce stays on its fences only. So the reviewer reads every real note as the
harness's, the parts joined without the notes stated are the excerpts' slices, and a note with
any other code is data.

A rendered transcript cuts its lines at :data:`~physgate.reviewers.transcript.WIDTH` characters,
so a line this long reaches an excerpt only where that width is wider; the tests widen it.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from knowledge_fixture import write_fixture
from packet_fixture import (
    ISSUED,
    SPEC,
    Attempt,
    artefact_of,
    event,
    make_attempt,
    stream,
)
from rubric_fixture import PLACEHOLDER

import physgate.reviewers.transcript as transcript_module
from physgate.orchestrator.protocols import IssuedSpec, SessionTrajectory
from physgate.orchestrator.trajectory import seal
from physgate.reviewers.packet import (
    NOTE_CODE_HEAD,
    PART_MAX_BYTES,
    Packet,
    build_packet,
    check_parts,
    unmarked,
)
from physgate.reviewers.rubric import Rubric

RUBRIC = Rubric(
    role="control", text=PLACEHOLDER, sha256=hashlib.sha256(PLACEHOLDER.encode()).hexdigest()
)
#: A line of the model's own words longer than half a part and shorter than one: an excerpt
#: splits it, the transcript's own parts do not.
LONG = "the first session tuned the loop and wrote it all on one line " * 220

_CODES = re.compile(rb"\[harness ([0-9a-f]{16}): ")


@pytest.fixture(autouse=True)
def _wide(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transcript_module, "WIDTH", PART_MAX_BYTES)


def _earlier(tmp_path: Path) -> SessionTrajectory:
    base = stream(with_checks_off=True).replace('"m9"', '"m9-first"')
    head, result = base.rsplit("\n", 2)[0], base.rsplit("\n", 2)[1]
    filler = "\n".join(
        event(
            "assistant",
            message={"id": f"f{n}", "content": [{"type": "text", "text": LONG if n == 0 else "x"}]},
        )
        for n in range(400)
    )
    path = tmp_path / "earlier" / "stdout.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(f"{head}\n{filler}\n{result}\n")
    sealed = seal(path.read_bytes())
    return SessionTrajectory(
        session_id="sess-1",
        trajectory=str(path),
        trajectory_sha256=sealed.sha256,
        trajectory_length=sealed.length,
    )


def _packet(tmp_path: Path) -> tuple[Packet, Path, Attempt]:
    attempt = make_attempt(tmp_path, stream(with_checks_off=False))
    artefact = artefact_of(attempt, earlier_sessions=(_earlier(tmp_path),))
    library = tmp_path / "harness"
    write_fixture(library, ("cross", "control"))
    review = tmp_path / "reviews" / "r0123456789ab"
    packet = build_packet(
        review,
        artefact,
        repo=attempt.worktree,
        base_commit=attempt.spec_commit,
        rubric=RUBRIC,
        library=library,
        spec=IssuedSpec(
            commit=attempt.spec_commit,
            path=SPEC,
            sha256=hashlib.sha256(ISSUED.encode()).hexdigest(),
        ),
        earlier_sessions="markers",
    )
    return packet, review / "read", attempt


def test_an_excerpt_s_notes_carry_the_code_the_listing_states(tmp_path: Path) -> None:
    assert PART_MAX_BYTES // 2 < len(LONG.encode()) < PART_MAX_BYTES - 1_000
    packet, read, attempt = _packet(tmp_path)
    excerpts = b"".join((read / p.name).read_bytes() for p in packet.session_hit_parts)
    assert LONG[:200].encode() in excerpts
    found = set(_CODES.findall(excerpts))
    assert found, "the excerpt did not split the long line"
    # One code on every note, recorded in the packet, never the session's fence nonce.
    assert packet.note_code is not None
    assert found == {packet.note_code.encode()}
    assert packet.note_code not in packet.transcript_nonces
    # The listing, read first, states that very code.
    listing = b"".join((read / p.name).read_bytes() for p in packet.files_parts)
    assert NOTE_CODE_HEAD.format(code=packet.note_code).encode() in listing
    # Stripped under the code the listing states, no note is left: every note is the harness's.
    assert b"[harness " not in unmarked(excerpts, packet.note_code)
    check_parts(packet, repo=attempt.worktree, base_commit=attempt.spec_commit)


def test_a_note_under_a_session_s_fence_nonce_is_data(tmp_path: Path) -> None:
    packet, read, _ = _packet(tmp_path)
    assert packet.note_code is not None
    nonce = packet.transcript_nonces[0]
    forged = f"[harness {nonce}: continues line 2, piece 2 of 2] ".encode()
    assert unmarked(forged, packet.note_code) == forged


def test_an_excerpt_s_note_names_the_line_by_its_number_in_the_rendering(tmp_path: Path) -> None:
    packet, read, _ = _packet(tmp_path)
    assert packet.note_code is not None
    excerpts = b"".join((read / p.name).read_bytes() for p in packet.session_hit_parts)
    transcript = unmarked(
        b"".join((read / p.name).read_bytes() for p in packet.transcript_parts), packet.note_code
    )
    rendering = transcript.splitlines(keepends=True)
    numbers = {
        int(n)
        for n in re.findall(
            rb"\[harness " + packet.note_code.encode() + rb": continues line ([0-9]+),", excerpts
        )
    }
    assert numbers
    for number in numbers:
        assert LONG[:200].encode() in rendering[number - 1], number
