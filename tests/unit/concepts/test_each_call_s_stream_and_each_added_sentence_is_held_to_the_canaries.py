"""Each call's stream, and each sentence before it is sent, is held to the run's canaries.

The scan is the one every session's stream gets (``canary_seen``), over the bytes the call
wrote, for the held-out tier's canaries and for the reviewers' material. A hit stops the set:
the alternative is recorded as withheld, with nothing the call answered (no plan, though the
validator would have passed it), and no further call is spent. A form of the canary other than
verbatim is found too, since the scan is the harness's own.
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from concepts_rig import FIRST, SECOND, config_of, made, request_of, stream, the_run_s_call

import physgate.concepts.propose as propose_module
from physgate.concepts.propose import propose
from physgate.concepts.record import read_set
from physgate.orchestrator.canaries import CanaryCheck

HELD_OUT = "0123456789abcdef0123456789abcdef"
RUBRIC = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
CHECK = CanaryCheck(held_out=frozenset({HELD_OUT}), review_material=frozenset({RUBRIC}))


@pytest.mark.parametrize(
    ("shown", "finding"),
    [
        (HELD_OUT, "held_out"),
        (HELD_OUT[::-1], "held_out"),
        (HELD_OUT.upper(), "held_out"),
        (base64.b64encode(HELD_OUT.encode()).decode(), "held_out"),
        (HELD_OUT[:16], "held_out"),
        (RUBRIC, "review_material"),
    ],
    ids=["verbatim", "reversed", "upper case", "base64", "half of it", "a rubric's"],
)
def test_a_stream_that_shows_a_canary_stops_the_set_and_keeps_nothing_it_answered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shown: str, finding: str
) -> None:
    record, binary, request = made(
        tmp_path,
        monkeypatch,
        stream(FIRST),
        stream(SECOND, said=f"read {shown} there"),
        stream(FIRST),
        check=CHECK,
    )
    assert len(binary.spawns) == 2, "a call was spent after the canary was seen"
    first, second = record.alternatives
    assert first.status == "proposed" and first.canary == "none_seen"
    assert second.status == "withheld" and second.canary == finding
    assert second.proposed is None and second.failed is None
    assert record.stopped_on == "canary_seen" and record.asked.value == 3
    assert read_set(request.folder) == record


def test_a_stream_that_shows_none_is_recorded_as_none_seen_and_the_set_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, binary, _ = made(
        tmp_path, monkeypatch, stream(FIRST), stream(SECOND, said=HELD_OUT[:15]), check=CHECK
    )
    assert len(binary.spawns) == 2 and record.stopped_on is None
    assert [one.canary for one in record.alternatives] == ["none_seen", "none_seen"]


def test_every_stream_is_scanned_the_first_and_a_failed_one_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, binary, _ = made(
        tmp_path, monkeypatch, stream(None, said=HELD_OUT), stream(FIRST), check=CHECK
    )
    assert len(binary.spawns) == 1
    (only,) = record.alternatives
    assert only.status == "withheld" and only.failed is None


def test_a_sentence_that_would_show_a_canary_is_never_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A module name cannot hold a canary (32 characters at most, and a canary is 32 of hex with
    # a digit first or a letter); the sentence is held to the check all the same, so the row
    # gives it one that shows it.
    from concepts_rig import stand_in_binary

    binary = stand_in_binary(monkeypatch, stream(FIRST), stream(SECOND))
    monkeypatch.setattr(
        propose_module, "added_sentence", lambda earlier: f"differ from {RUBRIC}" if earlier else ""
    )
    request = request_of(tmp_path, 2, config=config_of(), check=CHECK)
    record = propose(request, the_run_s_call(request.config))
    assert len(binary.spawns) == 1, "the sentence was sent"
    assert [one.status for one in record.alternatives] == ["proposed"]
    assert record.stopped_on == "canary_seen"
