"""The reviewer of an attempt built on a merged interface is shown what its session was issued.

A later session of a module can be handed an interface as a merge revised it, to read in place
of its worktree's older copy, and told in its order which values moved. The attempt's commit
still holds the older copy, and that commit is what the packet exports. So the packet carries
``interfaces-as-issued.md``, built by code from the run's record: the lines the session's order
ended with and each interface it read as merged, whole. It is required reading, named in the
listing, recorded by digest and held to it before the review starts. A person's order shown to
the reviewer quotes those lines too, as the session was told them. A packet of any other attempt
holds no such file and records exactly what it recorded before.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from knowledge_fixture import write_fixture
from packet_fixture import ISSUED, SPEC, artefact_of, make_attempt, stream
from rubric_fixture import PLACEHOLDER

from physgate.orchestrator import merged_values
from physgate.orchestrator.protocols import (
    InterfacesIssued,
    IssuedSpec,
    IssuedState,
    MergedInterface,
    PersonOrder,
)
from physgate.reviewers.packet import (
    INTERFACES_ISSUED_NAME,
    PERSON_ORDER_NAME,
    Packet,
    PacketError,
    build_packet,
    check_parts,
    joined_parts,
    listed_paths,
)
from physgate.reviewers.rubric import Rubric

RUBRIC = Rubric(
    role="control", text=PLACEHOLDER, sha256=hashlib.sha256(PLACEHOLDER.encode()).hexdigest()
)
PLANT = "sizing.plant"
MERGED = json.dumps(
    {"id": PLANT, "quantities": {"supply_voltage": {"value": 11.5, "unit": "V"}}}, indent=1
)
DIFFERS = merged_values.differs_line(
    PLANT, "supply_voltage", {"value": 12, "unit": "V"}, {"value": 11.5, "unit": "V"}
)
STILL = merged_values.estimate_line("sizing.thermal")


def _handed() -> MergedInterface:
    data = MERGED.encode()
    return MergedInterface(
        interface=PLANT,
        contract=IssuedState(
            text=MERGED, sha256=hashlib.sha256(data).hexdigest(), length=len(data)
        ),
    )


ISSUED_OF = {
    "both": InterfacesIssued(lines=(DIFFERS, STILL), merged=(_handed(),)),
    "lines": InterfacesIssued(lines=(STILL,)),
    "handed": InterfacesIssued(merged=(_handed(),)),
}


def _build(
    tmp_path: Path, issued: InterfacesIssued | None, order: PersonOrder | None = None
) -> tuple[Packet, Path, Path, str]:
    attempt = make_attempt(tmp_path, stream())
    library = tmp_path / "harness"
    write_fixture(library, ("cross", "control"))
    review = tmp_path / "reviews" / "r0123456789ab"
    artefact = artefact_of(attempt).model_copy(
        update={"interfaces_issued": issued, "ordered_by_person": order}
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


def test_the_packet_shows_the_lines_and_the_interface_as_merged_and_holds_them_to_a_digest(
    tmp_path: Path,
) -> None:
    packet, read, repo, base = _build(tmp_path, ISSUED_OF["both"])
    path = read / INTERFACES_ISSUED_NAME
    text = path.read_text()
    # The lines the session's order ended with, word for word, and the merged contract whole.
    assert DIFFERS in text.splitlines() and STILL in text.splitlines()
    assert MERGED in text and '"value": 11.5' in text
    # And where the reviewer's export holds the older copy.
    assert f'## Interface "{PLANT}", as merged' in text
    assert "under worktree/ in this packet" in text and "that copy is the older one" in text
    assert str(path) in packet.required_reading
    assert str(path) in listed_paths(joined_parts(read, packet.files_parts).decode())
    assert packet.interfaces_issued_sha256 == hashlib.sha256(text.encode()).hexdigest()
    check_parts(packet, repo=repo, base_commit=base)


@pytest.mark.parametrize("which", ["lines", "handed"])
def test_the_packet_shows_whichever_of_the_two_the_session_was_issued(
    tmp_path: Path, which: str
) -> None:
    packet, read, repo, base = _build(tmp_path, ISSUED_OF[which])
    text = (read / INTERFACES_ISSUED_NAME).read_text()
    assert (STILL in text.splitlines()) == (which == "lines")
    assert ("as merged" in text) == (which == "handed")
    assert (MERGED in text) == (which == "handed")
    check_parts(packet, repo=repo, base_commit=base)


@pytest.mark.parametrize("change", ["another value", "removed"])
def test_a_changed_or_removed_file_of_them_is_refused_before_the_review(
    tmp_path: Path, change: str
) -> None:
    packet, read, repo, base = _build(tmp_path, ISSUED_OF["both"])
    path = read / INTERFACES_ISSUED_NAME
    if change == "removed":
        path.unlink()
    else:
        path.write_text(path.read_text().replace("11.5", "12.0"))
    with pytest.raises(PacketError, match="interfaces the session was issued"):
        check_parts(packet, repo=repo, base_commit=base)


def test_a_file_of_them_beside_an_attempt_that_was_issued_none_is_refused(tmp_path: Path) -> None:
    packet, read, repo, base = _build(tmp_path, None)
    (read / INTERFACES_ISSUED_NAME).write_text("Interface values\n")
    with pytest.raises(PacketError, match="whose session was issued none"):
        check_parts(packet, repo=repo, base_commit=base)


def test_a_packet_of_an_attempt_issued_none_holds_no_such_file_and_records_as_before(
    tmp_path: Path,
) -> None:
    packet, read, repo, base = _build(tmp_path, None)
    assert not (read / INTERFACES_ISSUED_NAME).exists()
    recorded = json.loads(packet.model_dump_json())
    assert "interfaces_issued_sha256" not in recorded
    assert recorded["artefact"] is not None and "interfaces_issued" not in recorded["artefact"]
    assert not [p for p in packet.required_reading if "interfaces" in Path(p).name]
    check_parts(packet, repo=repo, base_commit=base)


def test_a_person_s_order_in_the_packet_quotes_the_lines_the_session_was_told_after_it(
    tmp_path: Path,
) -> None:
    said = "Attempt 1 was rejected by a person: hold the loop to the plant's supply."
    told = merged_values.ordered(said, (DIFFERS,))
    assert told is not None
    order = PersonOrder(kind="retry_after_reject", item_id="q-1", of_attempt=1, instruction=told)
    packet, read, repo, base = _build(tmp_path, InterfacesIssued(lines=(DIFFERS,)), order)
    shown = (read / PERSON_ORDER_NAME).read_text()
    assert said in shown and DIFFERS in shown.splitlines()
    assert shown.index(said) < shown.index(DIFFERS)
    check_parts(packet, repo=repo, base_commit=base)


@pytest.mark.parametrize("which", sorted(ISSUED_OF))
def test_the_file_says_nothing_about_being_evaluated(which: str) -> None:
    from physgate.reviewers.packet import interfaces_issued_text
    from physgate.reviewers.rubric import evaluation_words

    assert evaluation_words(interfaces_issued_text(ISSUED_OF[which]).decode()) == []
    assert evaluation_words(merged_values.HEAD + merged_values.TAIL + DIFFERS + STILL) == []


def test_an_attempt_carries_no_record_of_interfaces_issued_that_holds_nothing() -> None:
    with pytest.raises(ValueError, match="issued nothing of its interfaces"):
        InterfacesIssued()
    assert merged_values.shown(merged_values.Issue()) is None
