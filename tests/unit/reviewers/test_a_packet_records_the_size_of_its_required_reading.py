"""A packet records how much its review must read, by kind, and the review's line carries it.

What a review must read in full before its verdict is the whole trajectory, the diff, the
library and the rest. Its size was never recorded, so a review that outgrew its context could
not be told from one that read little. The packet now records, in ``packet.json``, the bytes of
its required reading on disk by kind (transcript, earlier attempts, diff, knowledge, rest),
their sum, the sessions the transcript holds and an estimate in tokens (the bytes over
:data:`~physgate.orchestrator.protocols.BYTES_PER_TOKEN`, rounded up). The review's own line
carries it, a verdict's and a review with none alike, and ``physgate trace`` prints it by
review session (``test_trace_prints_each_review_s_required_reading``).
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from knowledge_fixture import write_fixture
from packet_fixture import ISSUED, SPEC, artefact_of, make_attempt, stream
from rubric_fixture import PLACEHOLDER

from physgate.orchestrator.protocols import BYTES_PER_TOKEN, IssuedSpec, ReadingSize
from physgate.reviewers.packet import KNOWLEDGE_NAME, Packet, build_packet
from physgate.reviewers.rubric import Rubric

RUBRIC = Rubric(
    role="control", text=PLACEHOLDER, sha256=hashlib.sha256(PLACEHOLDER.encode()).hexdigest()
)


def _build(tmp_path: Path) -> tuple[Packet, Path]:
    attempt = make_attempt(tmp_path, stream())
    library = tmp_path / "harness"
    write_fixture(library, ("cross", "control"))
    review = tmp_path / "reviews" / "r0123456789ab"
    packet = build_packet(
        review,
        artefact_of(attempt),
        repo=attempt.worktree,
        base_commit=attempt.spec_commit,
        rubric=RUBRIC,
        library=library,
        spec=IssuedSpec(
            commit=attempt.spec_commit,
            path=SPEC,
            sha256=hashlib.sha256(ISSUED.encode()).hexdigest(),
        ),
    )
    return packet, review


def test_the_record_holds_the_bytes_by_kind_and_their_sum_is_the_files_on_disk(
    tmp_path: Path,
) -> None:
    packet, review = _build(tmp_path)
    recorded = json.loads((review / "packet.json").read_text())
    size = ReadingSize.model_validate(recorded["reading_size"])
    assert size == packet.reading_size
    read = Path(packet.read_root)
    on_disk = sum(Path(p).stat().st_size for p in packet.required_reading)
    assert size.total == on_disk
    assert size.transcript == sum((read / p.name).stat().st_size for p in packet.transcript_parts)
    assert size.diff == sum((read / p.name).stat().st_size for p in packet.diff_parts)
    knowledge = [p for p in packet.required_reading if f"/{KNOWLEDGE_NAME}/" in p]
    assert size.knowledge == sum(Path(p).stat().st_size for p in knowledge) > 0
    assert size.earlier == 0
    assert size.rest > 0
    assert size.sessions == 1
    assert size.estimated_tokens == math.ceil(size.total / BYTES_PER_TOKEN)
