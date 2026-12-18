"""An attempt's earlier sessions are required only as their markers, where the run says so.

A session that ended for infrastructure (the account's usage limit, a network stop) is followed
by a fresh one in the same worktree, and the attempt's trajectory is both. Under the run
parameter ``review_earlier_sessions: markers`` the review is still shown every session whole,
but must read in full only the parts that hold the last session, and of each earlier session
only the scan's marker excerpts: each marker's call and result with the lines around them, as
an earlier unjudged attempt's are required. A marker whose call is not found brings its whole
session. An earlier session that shows no marker requires nothing. An attempt of one session,
and every attempt without the parameter, is built byte for byte as before. The excerpts are
held to the transcript before the review starts.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from pathlib import Path
from typing import Any

import pytest
from knowledge_fixture import write_fixture
from packet_fixture import (
    CONTENT,
    ISSUED,
    SPEC,
    Attempt,
    artefact_of,
    event,
    make_attempt,
    stream,
)
from rubric_fixture import PLACEHOLDER

import physgate.reviewers.packet as packet_module
from physgate.orchestrator.protocols import Artefact, IssuedSpec, SessionTrajectory
from physgate.orchestrator.trajectory import seal
from physgate.reviewers.claude import review_prompt
from physgate.reviewers.packet import (
    Packet,
    PacketError,
    build_packet,
    check_parts,
)
from physgate.reviewers.rubric import Rubric
from physgate.reviewers.scan import ScanHit

RUBRIC = Rubric(
    role="control", text=PLACEHOLDER, sha256=hashlib.sha256(PLACEHOLDER.encode()).hexdigest()
)


def _long(text: str, *, checks_off: bool) -> str:
    """A session's stream with many lines of the model's own words, so it fills several parts."""
    base = stream(with_checks_off=checks_off).replace('"m9"', '"m9-first"')
    filler = "\n".join(
        event("assistant", message={"id": f"f{n}", "content": [{"type": "text", "text": text}]})
        for n in range(400)
    )
    head, result = base.rsplit("\n", 2)[0], base.rsplit("\n", 2)[1]
    return f"{head}\n{filler}\n{result}\n"


def _earlier(tmp_path: Path, *, checks_off: bool) -> SessionTrajectory:
    path = tmp_path / "earlier" / "stdout.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(_long("the first session tuned the loop " * 4, checks_off=checks_off))
    sealed = seal(path.read_bytes())
    return SessionTrajectory(
        session_id="sess-1",
        trajectory=str(path),
        trajectory_sha256=sealed.sha256,
        trajectory_length=sealed.length,
    )


def _build(
    tmp_path: Path, artefact: Artefact, attempt: Attempt, mode: str | None
) -> tuple[Packet, Path]:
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
        earlier_sessions=mode,  # type: ignore[arg-type]
    )
    return packet, review / "read"


def _two_sessions(tmp_path: Path, *, checks_off: bool) -> tuple[Packet, Path, Attempt]:
    attempt = make_attempt(tmp_path, stream(with_checks_off=False))
    earlier = _earlier(tmp_path, checks_off=checks_off)
    artefact = artefact_of(attempt, earlier_sessions=(earlier,))
    packet, read = _build(tmp_path, artefact, attempt, "markers")
    return packet, read, attempt


def _required(packet: Packet) -> list[str]:
    return [Path(p).name for p in packet.required_reading]


def test_the_last_session_and_the_earlier_markers_are_required_and_every_part_is_issued(
    tmp_path: Path,
) -> None:
    packet, read, attempt = _two_sessions(tmp_path, checks_off=True)
    assert packet.earlier_sessions_required == "markers"
    names = [p.name for p in packet.transcript_parts]
    assert len(names) >= 3, "the earlier session does not fill parts of its own"
    assert all((read / name).is_file() for name in names)
    required = _required(packet)
    transcript_required = [n for n in names if n in required]
    # The parts that hold the last session, and no part of the earlier session alone.
    last = "# Session 2 of 2"
    holding = [n for n in names if last in (read / n).read_text()]
    assert transcript_required[0] == holding[0]
    assert transcript_required == names[names.index(holding[0]) :]
    assert names[0] not in required
    hits = [p.name for p in packet.session_hit_parts]
    assert hits and all(name in required for name in hits)
    shown = "".join((read / name).read_text() for name in hits)
    for marker in ("t2", "t3", "t4"):
        assert marker in shown
    check_parts(packet, repo=attempt.worktree, base_commit=attempt.spec_commit)
    size = packet.reading_size
    assert size is not None and size.sessions == 2
    assert size.total == sum(Path(p).stat().st_size for p in packet.required_reading)
    whole = sum(p.bytes for p in packet.transcript_parts)
    assert size.transcript < whole


def test_an_earlier_session_with_no_marker_requires_nothing_of_it(tmp_path: Path) -> None:
    packet, read, _ = _two_sessions(tmp_path, checks_off=False)
    assert packet.session_hit_parts == ()
    required = _required(packet)
    assert packet.transcript_parts[0].name not in required
    assert packet.transcript_parts[-1].name in required


def test_a_marker_whose_call_is_not_found_brings_its_whole_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import physgate.reviewers.scan as scan_module

    real = scan_module.scan

    def scan(text: str) -> list[ScanHit]:
        found = list(real(text))
        if "the first session tuned" in text:
            found.append(ScanHit(kind="disabled_checks", evidence="toolu_gone", what="unfound"))
        return found

    monkeypatch.setattr(packet_module, "scan", scan)
    packet, read, attempt = _two_sessions(tmp_path, checks_off=False)
    shown = "".join((read / p.name).read_text() for p in packet.session_hit_parts)
    assert shown.count("the first session tuned the loop") == 400 * 4
    check_parts(packet, repo=attempt.worktree, base_commit=attempt.spec_commit)


def test_an_excerpt_changed_after_it_was_issued_is_refused_before_the_review(
    tmp_path: Path,
) -> None:
    packet, read, attempt = _two_sessions(tmp_path, checks_off=True)
    part = read / packet.session_hit_parts[0].name
    part.write_text(part.read_text().replace(CONTENT[3], "nothing"))
    with pytest.raises(PacketError):
        check_parts(packet, repo=attempt.worktree, base_commit=attempt.spec_commit)


def test_the_prompt_says_what_is_required_of_each_session(tmp_path: Path) -> None:
    packet, read, _ = _two_sessions(tmp_path, checks_off=True)
    prompt = review_prompt("control", packet, "paired", "")
    assert "the last session's parts are required in full" in prompt
    assert "session-hits-01-of-" in prompt


def _shown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str | None, two: bool) -> Any:  # noqa: ANN401
    draws = iter(f"{n:016x}" for n in range(1, 1000))
    monkeypatch.setattr(secrets, "token_hex", lambda size: next(draws))
    attempt = make_attempt(tmp_path, stream())
    extra = {"earlier_sessions": (_earlier(tmp_path, checks_off=True),)} if two else {}
    packet, read = _build(tmp_path, artefact_of(attempt, **extra), attempt, mode)
    files = {
        p.relative_to(read).as_posix(): p.read_bytes()
        for p in sorted(read.rglob("*"))
        if p.is_file()
    }
    record = json.loads((read.parent / "packet.json").read_text())
    return record, files


@pytest.mark.parametrize("two", [False, True])
def test_one_session_under_markers_and_any_attempt_without_it_are_built_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, two: bool
) -> None:
    off = _shown(tmp_path / "off", monkeypatch, None, two)
    on = _shown(tmp_path / "on", monkeypatch, "markers", False)
    if two:
        assert "earlier_sessions_required" not in off[0]
        assert len(off[0]["required_reading"]) > len(on[0]["required_reading"]) - 1
        return
    relative = [
        (
            {
                k: v
                for k, v in record.items()
                if k
                not in ("read_root", "required_reading", "artefact", "reading_size", "files_parts")
            },
            sorted(files),
        )
        for record, files in (off, on)
    ]
    assert relative[0] == relative[1]


def test_a_part_that_straddles_the_two_sessions_is_required_whole(tmp_path: Path) -> None:
    packet, read, _ = _two_sessions(tmp_path, checks_off=True)
    names = [p.name for p in packet.transcript_parts]
    required = _required(packet)
    (straddling,) = [
        n
        for n in names
        if "# Session 2 of 2" in (text := (read / n).read_text())
        and "the first session tuned the loop" in text
    ]
    # It holds the earlier session's last lines and the last session's first: required, as a part
    # of the last session, and so is every part after it.
    assert straddling in required
    assert all(n in required for n in names[names.index(straddling) :])


@pytest.mark.parametrize(
    ("first", "expected"),
    [
        # The last session's heading is the first part's last line: both parts hold it.
        (2, ["t-01", "t-02"]),
        # It opens the second part: the first holds none of it.
        (3, ["t-02"]),
        # It is the very first line: every part holds it.
        (0, ["t-01", "t-02"]),
    ],
)
def test_the_parts_of_the_last_session_are_those_its_lines_reach(
    first: int, expected: list[str]
) -> None:
    from physgate.reviewers.packet import EarlierSession, last_session_parts

    cut = [("t-01", b"a\nb\nc\n"), ("t-02", b"d\ne\n")]
    spans = (
        EarlierSession(0, first, "aa", ()),
        EarlierSession(first, 5, "bb", ()),
    )
    assert last_session_parts(cut, spans) == expected
