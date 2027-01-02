"""A part whose values a person stated may be left in doubt by the gate's check at the release.

The check ran and is in the log, but it failed on another part, or has a finding that names no
part. Then the part was not shown to be right, and no fault was found on it either. These tests
hold which parts are told so, and which writes of the log hold values a person stated.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from synthetic_ledger import Log, record, result

from physgate.orchestrator.change_sets import stated_by, stated_writes
from physgate.orchestrator.events import (
    LEVEL5_BY,
    DecisionTaken,
    GateRan,
    Merged,
    PartsGateRan,
    PartsWriteDone,
    PartsWriteIntended,
    StatedPart,
    WriteDone,
    parse_events,
)
from physgate.orchestrator.gate_events import left_open, node_gates
from physgate.orchestrator.protocols import CheckRecord, PassDetails, PropagationDetails

A, B, GIVEN = "electrical.battery", "electrical.driver", "iface.bus"
UNIT = Path(__file__).parents[1]
RECORDED = [
    path
    for folder in ("evaluation/whole/recorded_runs", "orchestrator", "manual/assembly_fixture")
    for path in sorted((UNIT / folder).rglob("*.jsonl"))
    if path.name == "events.jsonl" or folder.endswith("recorded_runs")
]


def _warned(node: str | None) -> CheckRecord:
    return record("fail", node).model_copy(update={"outcome": "warn", "blocking": False})


class Run(Log):
    """A log with the lines of the parts' release beside a try's."""

    def stated(self, node: str, revision: int) -> None:
        self.lines.append(PartsWriteDone(**self.env(), node_id=node, revision=revision))

    def decided(self, item_id: str, by: str) -> None:
        self.lines.append(
            DecisionTaken(
                **self.env(),
                subtask_id=None,
                item_id=item_id,
                verb="choose",
                position="have",
                note=None,
                resolved_by=by,
                decided_ts=self.env()["ts"],
                decision_offset=0,
                shown_sha256=None,
                attempt=None,
                attempt_commit=None,
                effect="declare",
                acts=True,
                why_not=None,
                parts_sha256="b" * 64,
            )
        )

    def intended(
        self,
        node: str,
        revision: int,
        stated: StatedPart | None,
        item_id: str = "run-1-parts-1",
    ) -> None:
        self.lines.append(
            PartsWriteIntended(
                **self.env(),
                node_id=node,
                item_id=item_id,
                parts=stated,
                actor_role="electrical",
                payload_sha256="a" * 64,
                expected_revision=revision,
            )
        )
        self.stated(node, revision)

    def release(self, *records: CheckRecord) -> None:
        checks = tuple(r.model_copy(update={"gate_mode": self.mode}) for r in records)
        self.lines.append(
            PartsGateRan(**self.env(), base_revision=0, result=result(checks, self.mode))
        )

    def merged(self, subtask: str, node: str, revision: int, *records: CheckRecord) -> None:
        self.session(subtask, 1)
        self.lines.append(
            GateRan(**self.env(), subtask_id=subtask, attempt=1, result=result(records, self.mode))
        )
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

    def open(self, design: dict[str, int], head: int | None = None) -> tuple[str, ...]:
        return left_open(self.lines, design, max(design.values()) if head is None else head)


def _two(*records: CheckRecord) -> Run:
    run = Run()
    run.stated(A, 1)
    run.stated(B, 2)
    run.release(*records)
    return run


PASS = record("pass", None)
LISTING = record("fail", A, "propagation").model_copy(
    update={
        "outcome": "warn",
        "blocking": False,
        "details": PropagationDetails(unwritten=(f"{A}->{B}",)),
    }
)


@pytest.mark.parametrize(
    ("records", "want"),
    [
        ((PASS, record("fail", A)), (B,)),
        ((PASS, _warned(None)), (A, B)),
        ((record("fail", None),), (A, B)),
        ((PASS, _warned(None), _warned(A)), (B,)),
        ((PASS, LISTING), (B,)),
        ((PASS,), ()),
        ((PASS, _warned(A)), ()),
    ],
    ids=[
        "it failed on another part",
        "a warning names no part",
        "a failure names no part",
        "a warning names no part and one names the other",
        "a warning on another part lists this one",
        "nothing was found",
        "a warning on another part alone",
    ],
)
def test_a_part_the_release_check_left_in_doubt_is_named(
    records: tuple[CheckRecord, ...], want: tuple[str, ...]
) -> None:
    run = _two(*records)
    design = {A: 1, B: 2}
    assert run.open(design) == want
    assert not set(want) & set(node_gates(run.lines, design, 2)), "never beside a judging call"


def test_a_part_with_no_release_check_of_its_values_is_not_named() -> None:
    run = Run()
    run.stated(A, 1)
    assert run.open({A: 1}) == (), "no check ran"
    run.release(PASS, _warned(None))
    run.stated(B, 2)
    assert run.open({A: 1, B: 2}) == (A,), "the second part was stated after the check"
    assert run.open({A: 1}, 1) == (A,), "the design it judged"
    off = Run()
    off.stated(A, 1)
    off.lines.append(
        PartsGateRan(**{**off.env(), "gate_mode": "off"}, base_revision=0, result=None)
    )
    assert off.open({A: 1}) == ()
    nothing = PASS.model_copy(update={"details": PassDetails(evaluated=0)})
    assert _two(nothing).open({A: 1, B: 2}) == (), "it looked at nothing, so it checked nothing"


def test_only_a_part_whose_present_values_a_person_stated_is_named() -> None:
    run = Run()
    run.stated(A, 2)
    run.release(PASS, _warned(None))
    assert run.open({GIVEN: 1, A: 2}) == (A,), "the release judges the stated values alone"
    assert run.open({A: 3}) == (), "no line says who wrote these values"
    run.merged("s1", A, 3, PASS)
    assert run.open({GIVEN: 1, A: 3}) == (), "a try has changed it since"
    assert run.open({GIVEN: 1, A: 2}) == (A,), "as it was stated"


def test_a_later_clean_round_of_the_release_leaves_no_part_open() -> None:
    run = _two(record("fail", A))
    run.stated(A, 3)
    run.release(PASS)
    assert run.open({A: 3, B: 2}) == ()
    assert run.open({A: 1, B: 2}) == (B,), "the design the first round judged"


def test_a_doubt_a_later_call_raised_is_not_laid_on_the_release_check() -> None:
    run = _two(PASS)
    run.merged("s1", "electrical.fuse", 3, PASS, _warned(None))
    design = {A: 1, B: 2, "electrical.fuse": 3}
    assert A not in node_gates(run.lines, design, 3)
    assert run.open(design) == ()


def test_a_node_whose_stated_values_were_taken_off_is_no_stated_write() -> None:
    run = Run()
    run.intended(A, 1, StatedPart(declared={}, texts=("three cells",)))
    run.intended(B, 2, StatedPart(declared={}, texts=()))
    run.intended(A, 3, None)
    run.release(_warned(None))
    assert stated_writes(run.lines) == {1: A, 2: B}
    assert run.open({A: 3, B: 2}) == (B,), "there are no stated values left to be right or wrong"


def test_a_revision_two_lines_claim_is_no_person_s() -> None:
    run = Run()
    run.stated(A, 1)
    run.stated(B, 1)
    run.stated(A, 2)
    run.wrote("s1", 1, A, 2)
    run.stated(B, 3)
    assert stated_writes(run.lines) == {3: B}


def test_each_stated_write_is_by_whoever_decided_its_part_before_it() -> None:
    values = StatedPart(declared={}, texts=("three cells",))
    run = Run()
    run.decided("parts-1", LEVEL5_BY)
    run.decided("parts-2", "kari")
    run.intended(A, 1, values, "parts-1")
    run.intended(B, 2, values, "parts-2")
    run.decided("parts-1", "kari")
    run.intended(A, 3, values, "parts-1")
    run.intended("electrical.fuse", 4, values, "parts-3")
    assert stated_by(run.lines) == {1: "rule", 2: "person", 3: "person"}, "none decided parts-3"
    run.intended(B, 5, None, "parts-2")
    run.wrote("s1", 1, A, 3)
    assert stated_by(run.lines) == {1: "rule", 2: "person"}, "taken off, and claimed twice"


def test_every_recorded_log_names_its_stated_writes_and_leaves_no_part_open() -> None:
    assert len(RECORDED) > 8
    held = 0
    for path in RECORDED:
        events = parse_events(path.read_bytes(), log=path.name)
        stated = {e.revision: e.node_id for e in events if isinstance(e, PartsWriteDone)}
        held += len(stated)
        assert stated_writes(events) == stated, path.name
        assert stated_by(events) == dict.fromkeys(stated, "person"), path.name
        design = {e.node_id: e.revision for e in events if isinstance(e, WriteDone)}
        design |= {node: revision for revision, node in stated.items()}
        assert left_open(events, design, max(design.values(), default=0)) == (), path.name
    assert held == 4, "the one recorded log in which a person stated parts"
