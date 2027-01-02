"""A part whose values a person stated is judged by the gate's one call at the parts' release.

Such a part is written before any session, by no try, so no try's gate call judged it. The call at
the release did, and it is in the log. These tests hold the design page's reading to it, and hold
the printed gate events, the listed gate checks and the catch count to the bytes they had before
the page read that call.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from synthetic_ledger import Log, record, result

from physgate.orchestrator.catches import catches
from physgate.orchestrator.common import render_jsonl
from physgate.orchestrator.events import (
    Event,
    GateRan,
    Merged,
    PartsGateRan,
    PartsWriteDone,
    parse_events,
)
from physgate.orchestrator.gate_events import (
    NodeGate,
    gate_checks,
    gate_events,
    node_gates,
    release_checks,
)
from physgate.orchestrator.protocols import CheckRecord, PropagationDetails, UncheckedDetails

A, B, GIVEN = "electrical.battery", "electrical.driver", "iface.bus"
MANIFEST = "e" * 64
UNIT = Path(__file__).parents[1]

#: The first 16 digits of the sha256 of what each recorded log printed before the page read the
#: release check: its gate events, its gate checks and its catch count, one after the other.
PRINTED = {
    "evaluation/whole/recorded_runs/acts_rejected_a_sign_off_owed.jsonl": "5f922ff2c0745665",
    "evaluation/whole/recorded_runs/acts_rejected_and_integration_escalated.jsonl": (
        "069ebe1f41776df0"
    ),
    "evaluation/whole/recorded_runs/acts_signed.jsonl": "a51d2d64b43d8002",
    "evaluation/whole/recorded_runs/finished.jsonl": "56f033d6644062ae",
    "evaluation/whole/recorded_runs/"
    "records_a_sign_off_owed_and_a_call_failed_under_observe.jsonl": "23999eb0e1772db7",
    "orchestrator/recorded/run_done_with_a_rejected_role/events.jsonl": "3e9a6fabb5fd045b",
    "orchestrator/recorded/run_incomplete_after_a_rejected_first_sizing_pass/events.jsonl": (
        "8b5c866f89dd01c3"
    ),
    "orchestrator/assumptions_off_golden/merged/events.jsonl": "9a166e8e005e48f8",
    "orchestrator/records_of_a_reopen_the_loop_could_not_carry_out/"
    "run_ended_at_a_reopen_it_could_not_carry_out.jsonl": "387397fa1b287edd",
    "manual/assembly_fixture/events.jsonl": hashlib.sha256(b"").hexdigest()[:16],
}
#: The one recorded log that holds a release check.
WITH_A_RELEASE = UNIT / "manual/assembly_fixture/events.jsonl"


def _warned(node: str) -> CheckRecord:
    return record("fail", node).model_copy(update={"outcome": "warn", "blocking": False})


def _unchecked(node: str) -> CheckRecord:
    return record("fail", node).model_copy(
        update={
            "outcome": "unchecked",
            "blocking": False,
            "details": UncheckedDetails(quantities=("current_draw",)),
        }
    )


class Run(Log):
    """A log with the lines of the parts' release beside a try's."""

    def stated(self, node: str, revision: int) -> None:
        self.lines.append(PartsWriteDone(**self.env(), node_id=node, revision=revision))

    def release(self, *records: CheckRecord) -> int:
        """The release's gate line with ``records``, or a pass over one thing; its number."""
        checks = tuple(
            r.model_copy(update={"gate_mode": self.mode})
            for r in records or (record("pass", None),)
        )
        line = PartsGateRan(**self.env(), base_revision=0, result=result(checks, self.mode))
        self.lines.append(line)
        return line.seq

    def tried(self, subtask: str, writes: dict[str, int], *records: CheckRecord) -> int:
        """One try from its session to its merge; its gate line's number."""
        self.session(subtask, 1)
        seq = self.refused(subtask, *(records or (record("pass", None),)))
        for node, revision in writes.items():
            self.wrote(subtask, 1, node, revision)
        self.lines.append(
            Merged(
                **self.env(),
                subtask_id=subtask,
                attempt=1,
                attempt_commit="a" * 40,
                merge_commit="b" * 40,
            )
        )
        return seq

    def refused(self, subtask: str, *records: CheckRecord) -> int:
        line = GateRan(
            **self.env(), subtask_id=subtask, attempt=1, result=result(records, self.mode)
        )
        self.lines.append(line)
        return line.seq

    def of(self, design: dict[str, int], head: int | None = None) -> dict[str, NodeGate]:
        return node_gates(self.lines, design, max(design.values()) if head is None else head)


def _together(seq: int) -> NodeGate:
    return NodeGate(seq=seq, named=False)


def _named(seq: int) -> NodeGate:
    return NodeGate(seq=seq, named=True)


# -- which call judged a stated part -----------------------------------------------------------


def test_a_stated_part_is_judged_by_the_release_check() -> None:
    run = Run()
    run.stated(A, 1)
    run.stated(B, 2)
    seq = run.release()
    assert run.of({A: 1, B: 2}) == {A: _together(seq), B: _together(seq)}


def test_a_finding_of_the_release_check_is_named_on_its_part() -> None:
    for found in (record("fail", A), _warned(A)):
        run = Run()
        run.stated(A, 1)
        run.stated(B, 2)
        seq = run.release(record("pass", None), found)
        judged = run.of({A: 1, B: 2})
        assert judged[A] == _named(seq)
        assert judged.get(B) == (None if found.outcome == "fail" else _together(seq))


def test_a_part_a_try_changed_after_its_release_is_that_try_s() -> None:
    run = Run()
    run.stated(A, 1)
    run.stated(B, 2)
    release = run.release(record("pass", None), _warned(A))
    seq = run.tried("s1", {A: 3})
    assert run.of({A: 3, B: 2}) == {A: _together(seq), B: _together(release)}
    assert run.of({A: 1, B: 2}) == {A: _named(release), B: _together(release)}, "as it was stated"


def test_a_try_s_part_with_no_call_known_is_never_given_the_release_s() -> None:
    """The try that changed it was not merged: the part reads as before, by no named call."""
    run = Run()
    run.stated(A, 1)
    run.release(_warned(A))
    run.session("s1", 1)
    run.refused("s1", record("pass", None))
    run.wrote("s1", 1, A, 2)
    assert run.of({A: 2}) == {}


def test_a_later_round_of_the_release_judges_every_stated_part_again() -> None:
    run = Run(mode="on")
    run.stated(A, 1)
    run.stated(B, 2)
    first = run.release(record("fail", A))
    run.stated(A, 3)
    seq = run.release()
    assert run.of({A: 3, B: 2}) == {A: _together(seq), B: _together(seq)}
    assert run.of({A: 1, B: 2})[A] == _named(first), "the design the first round judged"


def test_a_design_the_release_check_did_not_judge_is_not_given_it() -> None:
    run = Run()
    run.stated(A, 1)
    run.stated(B, 2)
    seq = run.release(record("pass", None), _warned(A))
    assert run.of({A: 1}, 1) == {}, "the call judged a part this design does not hold yet"
    run.stated(B, 3)
    assert run.of({A: 1, B: 3}) == {A: _named(seq)}, "nothing has judged the new values"


def test_a_later_accepted_call_s_finding_on_a_stated_part_is_not_lost() -> None:
    run = Run()
    run.stated(A, 1)
    release = run.release()
    seq = run.tried("s1", {B: 2}, _warned(A))
    assert run.of({A: 1, B: 2})[A] == _named(seq)
    assert run.of({A: 1})[A] == _together(release)
    whole = run.integration(record("fail", A)).seq
    assert run.of({A: 1, B: 2})[A] == _named(whole)


def test_a_refused_try_s_finding_on_a_stated_part_leaves_it_as_it_was() -> None:
    run = Run()
    run.stated(A, 1)
    run.release()
    run.session("s1", 1)
    run.refused("s1", record("fail", A))
    assert run.of({A: 1}) == {}


def test_a_finding_of_the_release_check_stays_where_a_later_call_leaves_doubt() -> None:
    """A later finding that names no part may be of any; the release's own is still shown."""
    unnamed = record("fail", None)
    run = Run()
    run.stated(A, 1)
    run.stated(B, 2)
    seq = run.release(_warned(A))
    run.tried("s1", {"electrical.fuse": 3}, unnamed)
    design = {A: 1, B: 2, "electrical.fuse": 3}
    assert run.of(design) == {A: _named(seq)}
    run.tried("s2", {"electrical.relay": 4}, unnamed, _warned(A))
    assert A not in run.of({**design, "electrical.relay": 4}), "the later record that names it"


FUSE = "electrical.fuse"


@pytest.mark.parametrize(
    ("found", "later"),
    [
        (_warned(A), _unchecked(A)),
        (record("fail", A), _unchecked(A)),
        (record("fail", A), _warned(A)),
    ],
    ids=["warned then unchecked", "failed then unchecked", "failed then warned"],
)
def test_a_finding_of_the_release_check_gives_way_to_no_milder_record(
    found: CheckRecord, later: CheckRecord
) -> None:
    """The page would read the later record instead, and the release's finding would be gone."""
    merged = Run()
    merged.stated(A, 1)
    seq = merged.release(found)
    merged.tried("s1", {FUSE: 2}, record("fail", None), later)
    assert merged.of({A: 1, FUSE: 2}) == {A: _named(seq)}
    refused = Run()
    refused.stated(A, 1)
    seq = refused.release(found)
    refused.session("s1", 1)
    refused.refused("s1", record("fail", A))
    refused.session("s2", 1)
    refused.refused("s2", later)
    assert refused.of({A: 1}) == {A: _named(seq)}, "the page reads the last record, not the gravest"


def test_a_finding_of_the_release_check_gives_way_to_a_graver_record() -> None:
    run = Run()
    run.stated(A, 1)
    run.release(_warned(A))
    run.session("s1", 1)
    run.refused("s1", _unchecked(A), record("fail", A))
    assert run.of({A: 1}) == {}, "the page reads the later failure"


def test_a_given_part_is_shown_a_finding_of_the_release_check_and_never_a_clean_one() -> None:
    """The release judges the stated values alone, so its silence says nothing of a given one."""
    run = Run()
    run.stated(A, 2)
    seq = run.release(record("pass", None), _warned(GIVEN))
    assert run.of({GIVEN: 1, A: 2}) == {GIVEN: _named(seq), A: _together(seq)}
    run = Run()
    run.stated(A, 2)
    seq = run.release()
    assert run.of({GIVEN: 1, A: 2}) == {A: _together(seq)}


def test_a_given_part_a_try_changed_is_not_shown_the_finding_on_its_old_values() -> None:
    run = Run()
    run.stated(A, 2)
    seq = run.release(record("pass", None), _warned(GIVEN))
    run.tried("s1", {GIVEN: 3}, record("fail", None), record("fail", GIVEN))
    assert GIVEN not in run.of({GIVEN: 3, A: 2}), "in doubt, and no longer what was released"
    assert run.of({GIVEN: 1, A: 2}) == {GIVEN: _named(seq), A: _together(seq)}, "before the try"


def test_a_given_part_a_try_changed_is_not_shown_it_where_no_later_call_names_the_part() -> None:
    """The release judged the values before the try, so its finding says nothing of the new ones."""
    for later in ((record("fail", None),), (record("fail", None), _unchecked(GIVEN))):
        run = Run()
        run.stated(A, 2)
        run.release(record("pass", None), _warned(GIVEN))
        run.tried("s1", {GIVEN: 3}, *later)
        assert GIVEN not in run.of({GIVEN: 3, A: 2})


def test_a_call_on_a_later_design_takes_no_finding_from_an_earlier_one() -> None:
    run = Run()
    run.stated(A, 2)
    seq = run.release(record("pass", None), _warned(GIVEN))
    run.tried("s1", {FUSE: 3})
    run.integration(_warned(GIVEN))
    assert run.of({GIVEN: 1, A: 2})[GIVEN] == _named(seq), "the whole design held the fuse"
    assert GIVEN not in run.of({GIVEN: 1, A: 2, FUSE: 3}), "the design that call judged"


def test_a_given_part_named_by_the_whole_design_s_call_is_read_from_that() -> None:
    run = Run()
    run.stated(A, 2)
    run.release(record("pass", None), _warned(GIVEN))
    run.integration(_warned(GIVEN))
    assert GIVEN not in run.of({GIVEN: 1, A: 2})


def test_a_revision_another_part_or_two_parts_claim_is_judged_by_no_release() -> None:
    run = Run()
    run.stated(A, 1)
    run.stated(B, 2)
    run.release()
    assert run.of({A: 2}) == {}, "the log says that revision is of another part"
    run = Run()
    run.stated(A, 1)
    run.stated(B, 1)
    run.release()
    assert run.of({A: 1, B: 1}) == {}, "two lines claim the revision"


def test_a_stated_part_a_warning_lists_beside_another_is_not_called_clean() -> None:
    warned = record("fail", A, "propagation").model_copy(
        update={
            "outcome": "warn",
            "blocking": False,
            "details": PropagationDetails(unwritten=(f"{A}->{B}",)),
        }
    )
    run = Run()
    run.stated(A, 1)
    run.stated(B, 2)
    seq = run.release(record("pass", None), warned)
    assert run.of({A: 1, B: 2}) == {A: _named(seq)}


def test_a_part_whose_last_write_the_log_does_not_name_is_given_no_finding() -> None:
    """The value shown is not the one the release judged, and nobody is known to have written it."""
    run = Run()
    run.stated(A, 1)
    run.release(_warned(A))
    assert run.of({A: 2}) == {}


def test_a_log_with_no_release_check_or_a_skipped_one_reads_as_before() -> None:
    run = Run()
    run.stated(A, 1)
    assert run.of({A: 1}) == {}
    off = PartsGateRan(**{**run.env(), "gate_mode": "off"}, base_revision=0, result=None)
    assert node_gates([*run.lines, off], {A: 1}, 1) == {}
    assert release_checks([*run.lines, off], MANIFEST) == []


# -- the release check beside the printed events -----------------------------------------------


def test_the_release_check_is_listed_as_the_gate_wrote_it() -> None:
    run = Run()
    run.stated(A, 1)
    seq = run.release(record("pass", None), _warned(A))
    clean, found = release_checks(run.lines, MANIFEST)
    assert (clean.event.seq, clean.event.node, clean.event.evaluated) == (seq, None, 1)
    assert (found.event.seq, found.event.node, found.event.outcome) == (seq, A, "warn")
    assert (found.event.subtask_id, found.event.attempt) == ("parts", None)
    assert found.event.reviewer_had_passed is None and found.event.manifest_id == MANIFEST
    assert (found.message, found.expected) == ("implausible", "0.36 A to 6.5 A")


def _printed(events: list[Event]) -> str:
    found = gate_events(events, MANIFEST)
    checks = gate_checks(events, MANIFEST)
    return "".join((render_jsonl(found), render_jsonl(checks), render_jsonl(catches(found))))


@pytest.mark.parametrize("name", PRINTED)
def test_what_a_recorded_log_prints_and_counts_has_not_changed_by_a_byte(name: str) -> None:
    path = UNIT / name
    events = parse_events(path.read_bytes(), log=path.name)
    before = _printed(events)
    assert hashlib.sha256(before.encode()).hexdigest()[:16] == PRINTED[name]
    # The same log with a release check that blocks prints and counts the same too.
    opening = events[0]
    failed = PartsGateRan(
        seq=len(events),
        ts=opening.ts,
        run_id=opening.run_id,
        gate_mode="observe",
        base_revision=0,
        result=result((record("fail", A),), "observe"),
    )
    for place in (1, len(events)):
        assert _printed([*events[:place], failed, *events[place:]]) == before
    held = [e.seq for e in events if isinstance(e, PartsGateRan)]
    listed = [c.event.seq for c in release_checks([*events, failed], MANIFEST)]
    assert listed == [*held, failed.seq], "the release's own checks, and no try's"


def test_the_recorded_log_with_a_release_check_judges_each_stated_part_by_it() -> None:
    events = parse_events(WITH_A_RELEASE.read_bytes(), log=WITH_A_RELEASE.name)
    (ran,) = [e for e in events if isinstance(e, PartsGateRan)]
    design = {e.node_id: e.revision for e in events if isinstance(e, PartsWriteDone)}
    assert len(design) == 4
    found = node_gates(events, {**design, GIVEN: 1}, max(design.values()))
    assert found == dict.fromkeys(design, _together(ran.seq))
    assert [c.event.seq for c in release_checks(events, MANIFEST)] == [ran.seq]
