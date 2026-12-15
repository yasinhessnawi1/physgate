"""A run under ``assumptions: off`` writes, byte for byte, what a run wrote before the switch.

The records under ``assumptions_off_golden`` were written by the loop before a run could state an
assumption (``assumptions_off_scenarios``). Each scenario is driven again here under ``off``: its
event log, task ledger, queue, recorded configuration and every role session's instruction are
the same bytes, but for the one field a run measures as it goes: how long the escalation backend
took to answer. A recorded run's log replays, and each of its lines reads and writes back as it
was.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from assumptions_off_scenarios import GOLDEN, SCENARIOS, run

from physgate.orchestrator.budget import REPAIR_BUDGET
from physgate.orchestrator.events import read_events
from physgate.orchestrator.replay import replay

ASSEMBLY = Path(__file__).resolve().parents[1] / "manual" / "assembly_fixture" / "events.jsonl"
#: The one measured field: the escalation backend's answer time, which no two runs share.
_LATENCY = re.compile(rb'"latency_ms":[0-9.e-]+')


#: The budget the records were written under (master's five); a run on this code records its own.
_BUDGET = re.compile(rb'"repair_budget":5\b')


def _unmeasured(data: bytes) -> bytes:
    return _LATENCY.sub(b'"latency_ms":0', data)


#: The repair instruction's count under that budget: "Attempt 1 of 5 ... 4 attempts remain".
_OF_FIVE = re.compile(rb"Attempt ([0-9]+) of 5 ")
_REMAIN = re.compile(rb"([0-9]+) attempts? remains? ")


def _left(match: re.Match[bytes]) -> bytes:
    n = int(match.group(1)) + REPAIR_BUDGET - 5
    return f"{n} {'attempt remains' if n == 1 else 'attempts remain'} ".encode()


def _at_this_budget(held: bytes) -> bytes:
    held = _BUDGET.sub(f'"repair_budget":{REPAIR_BUDGET}'.encode(), held)
    held = _OF_FIVE.sub(lambda m: b"Attempt " + m.group(1) + f" of {REPAIR_BUDGET} ".encode(), held)
    return _REMAIN.sub(_left, held)


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_each_record_is_the_one_written_before_the_switch(name: str, tmp_path: Path) -> None:
    made = run(name, tmp_path / name, assumptions="off")
    for record, data in made.items():
        held = (GOLDEN / name / record).read_bytes()
        assert _unmeasured(data) == _unmeasured(_at_this_budget(held)), f"{name}: {record}"


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_each_recorded_log_replays_and_writes_back_as_it_was(name: str) -> None:
    path = GOLDEN / name / "events.jsonl"
    events = read_events(path)
    replay(events)
    lines = path.read_bytes().splitlines()
    assert [e.model_dump_json().encode() for e in events] == lines


def test_a_recorded_run_of_the_suite_replays_and_writes_back_as_it_was() -> None:
    events = read_events(ASSEMBLY)
    state = replay(events)
    assert state.assumptions == "off"
    lines = ASSEMBLY.read_bytes().splitlines()
    assert [e.model_dump_json().encode() for e in events] == lines
