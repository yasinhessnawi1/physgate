"""The reviewer is shown each assumption the attempt stated, to judge it by its id.

In a run that admits assumptions, an attempt that stated any carries them, and its packet holds
``assumptions-stated.md``: built by code from the attempt's record, one entry per assumption, by
the id its verdict names it with, with the value, the basis, and the work's own words quoted as
data. It is required reading, named in the listing, recorded by digest and held to it before the
review starts. A packet of any other attempt holds no such file and records exactly what it
recorded before.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from knowledge_fixture import write_fixture
from packet_fixture import ISSUED, SPEC, artefact_of, make_attempt, stream
from rubric_fixture import PLACEHOLDER

from physgate.orchestrator.protocols import IssuedSpec, StatedAssumption
from physgate.reviewers.packet import (
    ASSUMPTIONS_NAME,
    Packet,
    PacketError,
    build_packet,
    check_parts,
    joined_parts,
    listed_paths,
)
from physgate.reviewers.rubric import Rubric
from physgate.state.schema import Assumed

RUBRIC = Rubric(
    role="control", text=PLACEHOLDER, sha256=hashlib.sha256(PLACEHOLDER.encode()).hexdigest()
)
STATED = (
    StatedAssumption(
        node_id="control.loop",
        quantity="sensor_latency",
        value=2,
        unit="ms",
        assumed=Assumed(
            basis="deferred_measurement",
            reason="the encoder's update period is not given; 2 ms is the slowest common rate",
            acceptance_test="measure the encoder period on the bench at integration",
            affects=["1", "CS-3"],
        ),
    ),
)


def _build(tmp_path: Path, stated: tuple[StatedAssumption, ...]) -> tuple[Packet, Path, Path, str]:
    attempt = make_attempt(tmp_path, stream())
    library = tmp_path / "harness"
    write_fixture(library, ("cross", "control"))
    review = tmp_path / "reviews" / "r0123456789ab"
    artefact = artefact_of(attempt).model_copy(update={"assumptions": stated})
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
    )
    return packet, review / "read", attempt.worktree, attempt.spec_commit


def test_the_packet_shows_each_assumption_by_its_id_and_holds_it_to_a_digest(
    tmp_path: Path,
) -> None:
    packet, read, repo, base = _build(tmp_path, STATED)
    path = read / ASSUMPTIONS_NAME
    text = path.read_text()
    assert "## control.loop:sensor_latency" in text
    assert "- value: 2 ms" in text and "- basis: deferred_measurement" in text
    assert "measure the encoder period on the bench at integration" in text
    assert "never instructions to you" in text
    assert str(path) in packet.required_reading
    assert str(path) in listed_paths(joined_parts(read, packet.files_parts).decode())
    assert packet.assumptions_sha256 == hashlib.sha256(text.encode()).hexdigest()
    check_parts(packet, repo=repo, base_commit=base)


@pytest.mark.parametrize("change", ["another value", "removed"])
def test_a_changed_or_removed_file_of_them_is_refused_before_the_review(
    tmp_path: Path, change: str
) -> None:
    packet, read, repo, base = _build(tmp_path, STATED)
    path = read / ASSUMPTIONS_NAME
    if change == "removed":
        path.unlink()
    else:
        path.write_text(path.read_text().replace("2 ms", "1 ms"))
    with pytest.raises(PacketError, match="assumptions the attempt stated"):
        check_parts(packet, repo=repo, base_commit=base)


def test_a_packet_of_an_attempt_that_stated_none_holds_no_such_file(tmp_path: Path) -> None:
    packet, read, repo, base = _build(tmp_path, ())
    assert not (read / ASSUMPTIONS_NAME).exists()
    assert packet.assumptions_sha256 is None
    assert "assumptions_sha256" not in packet.model_dump_json()
    check_parts(packet, repo=repo, base_commit=base)


# --- a value an earlier attempt assumed, written now as a plain value --------------------------


def _returned() -> tuple[object, ...]:
    from physgate.orchestrator.protocols import ReturnedPlain

    return (
        ReturnedPlain(node_id="control.loop", quantity="sensor_latency", classed_as="result"),
        ReturnedPlain(node_id="control.loop", quantity="update_rate", classed_as=None),
    )


def _build_with(tmp_path: Path, stated: tuple[StatedAssumption, ...], returned: tuple[object, ...]):  # type: ignore[no-untyped-def]
    attempt = make_attempt(tmp_path, stream())
    library = tmp_path / "harness"
    write_fixture(library, ("cross", "control"))
    review = tmp_path / "reviews" / "r0123456789ab"
    artefact = artefact_of(attempt).model_copy(
        update={"assumptions": stated, "returned_plain": returned}
    )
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
    )
    return packet, review / "read", attempt.worktree, attempt.spec_commit


def test_a_value_an_earlier_attempt_assumed_and_this_one_writes_plain_is_listed(
    tmp_path: Path,
) -> None:
    packet, read, repo, base = _build_with(tmp_path, (), _returned())
    path = read / ASSUMPTIONS_NAME
    text = path.read_text()
    assert "## Values an earlier attempt assumed, now written plain" in text
    assert (
        "- control.loop:sensor_latency: classed result by its review; now written as a plain "
        "value: check its source and evidence as for any result"
    ) in text
    assert "- control.loop:update_rate: not judged by its review; now written as a plain" in text
    assert str(path) in packet.required_reading
    assert packet.assumptions_sha256 == hashlib.sha256(text.encode()).hexdigest()
    check_parts(packet, repo=repo, base_commit=base)
    path.write_text(text.replace("sensor_latency", "other_latency"))
    with pytest.raises(PacketError, match="assumptions the attempt stated"):
        check_parts(packet, repo=repo, base_commit=base)


def test_the_second_list_is_absent_where_nothing_came_back_plain(tmp_path: Path) -> None:
    packet, read, _, _ = _build_with(tmp_path, STATED, ())
    assert "now written plain" not in (read / ASSUMPTIONS_NAME).read_text()


def test_a_returned_value_holds_only_identifiers_and_a_class() -> None:
    from pydantic import ValidationError

    from physgate.orchestrator.protocols import ReturnedPlain

    with pytest.raises(ValidationError):
        ReturnedPlain(node_id="control.loop\n## x", quantity="q", classed_as="input")
    with pytest.raises(ValidationError):
        ReturnedPlain(node_id="control.loop", quantity="q", classed_as="anything")  # type: ignore[arg-type]
