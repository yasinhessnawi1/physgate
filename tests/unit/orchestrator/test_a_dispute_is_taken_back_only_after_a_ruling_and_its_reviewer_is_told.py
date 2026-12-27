"""A role takes a dispute back by stating the value the graph holds, and only after a ruling.

No tool of a session deletes a dispute's file, so a file written again with the graph's own value is
the withdrawal. It counts as one only where an earlier attempt's dispute of the quantity was ruled:
a first dispute is recorded and ruled whatever value it states, so a first worry is never lost, and
a dispute the gate decided was never weighed. A withdrawal left as it was stays one when sizing
writes another value later. Both values stay on the record: the dispute on its own line, the
withdrawal on the change check's, where the replay holds it to the lines before it. The attempt's
reviewer is told both values and never the reason. A log written before any of this replays as it
did, and a run it left is told the present words.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from arbitration_runs import (  # noqa: E402
    BIG,
    BUS,
    CANARIES,
    CLOSING,
    NODE,
    RAIL,
    TWO,
    JournalGraph,
    bus,
    dispute,
    driven,
    events_of,
    refusal,
    resume,
    rig_of,
    run,
)
from loop_fakes import Rig  # noqa: E402
from test_a_person_chooses_a_position_only_on_an_arbitration_item import chose  # noqa: E402

from physgate import roles  # noqa: E402
from physgate.orchestrator.arbitration import Held  # noqa: E402
from physgate.orchestrator.events import (  # noqa: E402
    ArbitrationDecided,
    AttemptRejected,
    AttemptReturned,
    DisputeRecorded,
    Escalated,
    Event,
    Incident,
    Merged,
    ProposalsChecked,
    ReviewRan,
    StageEntered,
    parse_events,
)
from physgate.orchestrator.protocols import Artefact, QuantityRef  # noqa: E402
from physgate.orchestrator.repair import Finding  # noqa: E402
from physgate.orchestrator.replay import RunState, replay  # noqa: E402
from physgate.reviewers.packet import withdrawn_text  # noqa: E402
from physgate.state.store import JournalLine  # noqa: E402

pytestmark = pytest.mark.usefixtures("before_the_budget_was_recorded")

#: What the graph holds, as the domain's own files.
SAME_RAIL = dispute("peak_current", 3, "A")
SAME_BUS = dispute("supply_voltage", BIG, "V")
SAME = (SAME_RAIL, SAME_BUS)


@pytest.fixture(autouse=True)
def _sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def of(events: list[Event], kind: type[Any], attempt: int | None = None) -> list[Any]:
    return [
        e
        for e in events
        if isinstance(e, kind)
        and getattr(e, "subtask_id", None) == "s1"
        and (attempt is None or getattr(e, "attempt", None) == attempt)
    ]


def levels(events: list[Event]) -> list[tuple[int, str]]:
    return [(e.attempt, e.level) for e in of(events, ArbitrationDecided)]


def withdrawn(events: list[Event], attempt: int) -> list[str]:
    checks = of(events, ProposalsChecked, attempt)
    assert checks, attempt
    return [w.position.name for w in checks[-1].withdrawn]


def reviewed(rig: Rig) -> list[Artefact]:
    return [a for a in rig.reviewer.seen if a.subtask_id == "s1"]


# --- when a dispute is taken back ----------------------------------------------------------------


def test_a_first_dispute_that_states_the_graph_s_value_is_recorded_and_ruled(
    tmp_path: Path,
) -> None:
    rig = rig_of(tmp_path / "run", script=[(SAME_RAIL,), ()])
    driven(rig)
    events = events_of(rig)
    assert withdrawn(events, 1) == []
    assert [e.position.value for e in of(events, DisputeRecorded, 1)] == [3]
    assert levels(events) == [(1, "sizing")]
    assert '"withdrawn"' not in (rig.run_dir / "events.jsonl").read_text()


def test_another_quantity_s_ruling_takes_back_nothing(tmp_path: Path) -> None:
    rig = rig_of(tmp_path / "run", script=[(BUS,), (SAME_RAIL, SAME_BUS), ()])
    driven(rig)
    events = events_of(rig)
    assert withdrawn(events, 2) == ["supply_voltage"]
    assert levels(events) == [(1, "sizing"), (2, "sizing")]
    assert [e.position.name for e in of(events, DisputeRecorded, 2)] == ["peak_current"]


def test_a_dispute_the_gate_decided_was_never_weighed_so_the_next_is_still_ruled(
    tmp_path: Path,
) -> None:
    rig = rig_of(tmp_path / "run", gate=["fail"], script=[(RAIL,), (SAME_RAIL,), (SAME_RAIL,)])
    driven(rig)
    events = events_of(rig)
    assert levels(events) == [(1, "gate"), (2, "sizing")]
    assert (withdrawn(events, 2), withdrawn(events, 3)) == ([], ["peak_current"])
    # The reviewer is told what was wanted, not the later statement of the graph's own value.
    told = [(w.attempt, w.disputed.value, w.held.value) for w in reviewed(rig)[0].withdrawn]
    assert told == [(1, 5, 3)]


@pytest.mark.parametrize(
    ("again", "taken_back"),
    [
        (dispute("peak_current", 4, "A"), False),
        (dispute("peak_current", 3, "ampere"), True),
        (dispute("peak_current", 3000, "mA"), False),
        (dispute("peak_current", 3, "mA"), False),
    ],
    ids=["another number", "the unit's long name", "another number for it", "another unit"],
)
def test_only_the_graph_s_own_number_in_its_unit_takes_a_dispute_back(
    tmp_path: Path, again: Any, taken_back: bool
) -> None:
    rig = rig_of(tmp_path / "run", script=[(RAIL,), (again,)])
    driven(rig)
    events = events_of(rig)
    assert bool(withdrawn(events, 2)) is taken_back
    assert bool(of(events, Escalated)) is not taken_back
    assert bool(of(events, ReviewRan, 2)) is taken_back
    assert refusal(events) is None


def test_a_dispute_taken_back_beside_one_that_stands_leaves_the_other_to_its_ruling(
    tmp_path: Path,
) -> None:
    rig = rig_of(tmp_path / "run", script=[TWO, (SAME_RAIL, BUS)])
    driven(rig)
    events = events_of(rig)
    assert withdrawn(events, 2) == ["peak_current"]
    assert [e.position.name for e in of(events, DisputeRecorded, 2)] == ["supply_voltage"]
    assert levels(events)[2:] == [(2, "queue")]
    assert not reviewed(rig)


def _sized_again(rig: Rig, node: dict[str, Any]) -> list[Event]:
    """Attempt 2 takes the current back and its review rejects it; then sizing writes ``node``.

    Attempt 3 repeats the voltage's dispute, a person chooses its value, and sizing's closing pass
    writes the node before attempt 3 returns to its check.
    """
    assert isinstance(rig.diff, JournalGraph)
    rig.diff.writes["zc"] = [node]
    driven(rig, lambda r: run(r, plan=CLOSING))
    assert withdrawn(events_of(rig), 2) == ["peak_current"]
    chose(rig.run_dir, "domain", "take it")
    driven(rig, resume)
    return events_of(rig)


@pytest.mark.parametrize(
    ("last", "taken_back"),
    [
        (None, True),
        (SAME_RAIL, True),
        (SAME_RAIL.model_copy(update={"reason": "I still want 3 A"}), False),
    ],
    ids=["its file gone", "left as it was", "another reason"],
)
def test_a_withdrawal_left_as_it_was_stands_when_sizing_writes_another_value(
    tmp_path: Path, last: Any, taken_back: bool
) -> None:
    third = (last, BUS) if last else (BUS,)
    rig = rig_of(tmp_path / "run", review=["pass", "fail"], script=[TWO, (SAME_RAIL,), third])
    events = _sized_again(rig, bus(24, 9))
    assert withdrawn(events, 3) == (["peak_current"] if taken_back and last else [])
    # Once back at its check: the voltage's choice, and the current's dispute where it is one again.
    back = next(i for i, e in enumerate(events) if isinstance(e, AttemptReturned))
    assert levels(events[back:]) == [*([] if taken_back else [(3, "queue")]), (3, "person")]
    held = [(w.disputed.value, w.held.value) for a in reviewed(rig) for w in a.withdrawn]
    assert held == ([(5, 3), (5, 9)] if taken_back else [(5, 3)])
    assert refusal(events) is None


def test_a_quantity_sizing_no_longer_writes_is_left_out_of_what_the_reviewer_is_told(
    tmp_path: Path,
) -> None:
    rig = rig_of(tmp_path / "run", review=["pass", "fail"], script=[TWO, (SAME_RAIL,), (BUS,)])
    node = bus(24, 9)
    del node["quantities"]["peak_current"]
    events = _sized_again(rig, node)
    assert [e.detail for e in events if isinstance(e, Incident)] == []
    assert [[w.held.name for w in a.withdrawn] for a in reviewed(rig)] == [["peak_current"], []]
    assert of(events, Merged)
    assert refusal(events) is None


def test_a_quantity_disputed_again_after_a_withdrawal_goes_to_a_person_and_ends_the_note(
    tmp_path: Path,
) -> None:
    rig = rig_of(tmp_path / "run", review=["pass", "fail"], script=[(RAIL,), (SAME_RAIL,), (RAIL,)])
    driven(rig)
    events = events_of(rig)
    assert levels(events) == [(1, "sizing"), (3, "queue")]
    assert _state(events).withdrawn("s1") == ()


def test_a_value_a_person_chose_is_ruled_as_theirs_and_is_no_withdrawal(tmp_path: Path) -> None:
    # The closing pass writes the domain's two values, and the disputed attempt returns.
    rig = rig_of(tmp_path / "run", script=[TWO])
    driven(rig, lambda r: run(r, plan=CLOSING))
    chose(rig.run_dir, "domain", "take them")
    driven(rig, resume)
    events = events_of(rig)
    assert levels(events)[-2:] == [(2, "person"), (2, "person")]
    assert withdrawn(events, 2) == []
    assert refusal(events) is None


def test_a_dispute_a_person_settled_for_sizing_is_taken_back_by_the_ordered_attempt(
    tmp_path: Path,
) -> None:
    rig = rig_of(tmp_path / "run", script=[TWO, TWO, SAME])
    driven(rig)
    chose(rig.run_dir, "sizing", None)
    driven(rig, resume)
    events = events_of(rig)
    assert withdrawn(events, 3) == ["peak_current", "supply_voltage"]
    assert of(events, Merged)
    assert refusal(events) is None


# --- the graph's value cannot be read ------------------------------------------------------------


def test_a_run_that_halts_while_the_graph_s_value_is_read_writes_no_change_check(
    tmp_path: Path,
) -> None:
    rig = rig_of(tmp_path / "run", script=[TWO, SAME])
    graph, check = rig.diff, rig.changes.check
    assert isinstance(graph, JournalGraph)

    def lost(subtask_id: str, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401 - the port's types
        found = check(subtask_id, *args, **kwargs)
        if subtask_id == "s1" and rig.changes.checked == 2:  # type: ignore[attr-defined]
            setattr(graph, "records_after", lambda revision: [])  # noqa: B010 - the lines are gone
        return found

    setattr(rig.changes, "check", lost)  # noqa: B010
    driven(rig)
    events = events_of(rig)
    assert [e.cause for e in events if isinstance(e, Incident)] == ["foreign_journal_line"]
    assert of(events, ProposalsChecked, 1) and not of(events, ProposalsChecked, 2)
    assert refusal(events) is None


@pytest.mark.parametrize(
    ("moved", "said"),
    [
        (bus(BIG, 9), "does not hold the value its withdrawal holds"),
        (None, "the canonical journal ends before"),
    ],
    ids=["another value", "its line gone"],
)
def test_a_withdrawal_whose_value_the_journal_does_not_hold_halts_the_run_before_a_review(
    tmp_path: Path, moved: dict[str, Any] | None, said: str
) -> None:
    # The journal line the withdrawal read is not the same by the time the reviewer is told.
    rig = rig_of(tmp_path / "run", script=[TWO, SAME])
    graph = rig.diff
    assert isinstance(graph, JournalGraph)
    records = graph.records_after

    def changed(revision: int) -> list[Any]:
        if not of(events_of(rig), ProposalsChecked, 2):
            return records(revision)
        lines = [graph.journal[0]]
        if moved is not None:
            lines.append(JournalLine(rev=2, op="write", node_id=NODE, version=2, payload=moved))
        return [line for line in lines if line.rev > revision]

    setattr(graph, "records_after", changed)  # noqa: B010 - the journal is not the one read
    # The bytes still fit the run's fingerprint, so the withdrawal's own check is what answers.
    setattr(  # noqa: B010
        graph, "journal_bytes", lambda: JournalGraph(journal=graph.journal).journal_bytes()
    )
    driven(rig)
    events = events_of(rig)
    halted = [e for e in events if isinstance(e, Incident)]
    assert [e.cause for e in halted] == ["foreign_journal_line"]
    assert said in halted[0].detail
    assert not reviewed(rig)
    assert refusal(events) is None


# --- the replay ----------------------------------------------------------------------------------


def _forged(events: list[Event], attempt: int, **update: Any) -> list[Event]:  # noqa: ANN401
    """The lines up to ``attempt``'s change check, that line's fields changed by ``update``."""
    at = events.index(of(events, ProposalsChecked, attempt)[-1])
    return [*events[:at], events[at].model_copy(update=update)]


def _state(events: list[Event]) -> RunState:
    data = b"".join(e.model_dump_json().encode() + b"\n" for e in events)
    return replay(parse_events(data, log="events.jsonl"))


def test_replay_holds_a_withdrawal_to_the_lines_before_it(tmp_path: Path) -> None:
    rig = rig_of(tmp_path / "run", script=[TWO, SAME])
    driven(rig)
    events = events_of(rig)
    honest = of(events, ProposalsChecked, 2)[0].withdrawn
    rail, volts = honest
    assert refusal(_forged(events, 2, withdrawn=honest)) is None

    def moved(**update: Any) -> Any:  # noqa: ANN401 - a held value's fields
        return rail.model_copy(update={"held": rail.held.model_copy(update=update)})

    other = rail.held.position.model_copy(update={"value": 4})
    voltage = volts.held.position
    kilos = rail.held.position.model_copy(update={"unit": "kg"})
    cases: dict[str, tuple[dict[str, Any], int, str]] = {
        "before any ruling": ({"withdrawn": honest}, 1, "only after a ruling"),
        "another held value": ({"withdrawn": (moved(position=other),)}, 2, "only after a ruling"),
        "another quantity held": ({"withdrawn": (moved(position=voltage),)}, 2, "it was disputed"),
        "a revision no line put": ({"withdrawn": (moved(revision=1),)}, 2, "a withdrawal's held"),
        "a unit of mass": ({"withdrawn": (moved(position=kilos),)}, 2, "a withdrawal's held"),
        "out of order": ({"withdrawn": (volts, rail)}, 2, "once, in order"),
        "twice": ({"withdrawn": (rail, rail)}, 2, "once, in order"),
        "on a refused check": (
            {"withdrawn": honest, "refused_by": "proposal", "reason": "no"}, 2, "",
        ),
        "words the parser refuses": (
            {"withdrawn": (rail.model_copy(update={"reason": "a\u202eb"}), volts)}, 2, "",
        ),
    }  # fmt: skip
    for case, (update, attempt, said) in cases.items():
        told = refusal(_forged(events, attempt, **update))
        assert told is not None and said in told, (case, told)


def test_replay_refuses_a_dispute_of_a_quantity_the_same_attempt_took_back(tmp_path: Path) -> None:
    rig = rig_of(tmp_path / "run", script=[TWO, SAME])
    driven(rig)
    events = events_of(rig)
    line = of(events, DisputeRecorded, 1)[0].model_copy(update={"attempt": 2})
    upto = _forged(events, 2)
    told = refusal([*upto, line])
    assert told is not None and "withdrew" in told, told


# --- what older logs do --------------------------------------------------------------------------


def _before_withdrawals(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loop as it was: no dispute is taken back, and a finding tells to delete the file."""
    built = Finding.from_arbitration
    monkeypatch.setattr(RunState, "withdraws", lambda *_: False)
    monkeypatch.setattr(
        Finding, "from_arbitration", lambda sized, deleting=True: built(sized, deleting=True)
    )


def test_a_log_whose_repeat_stated_the_graph_s_value_replays_to_the_person_it_went_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = rig_of(tmp_path / "run", script=[TWO, SAME])
    with monkeypatch.context() as before:
        _before_withdrawals(before)
        driven(rig)
    events = events_of(rig)
    assert levels(events)[2:] == [(2, "queue"), (2, "queue")]
    state = _state(events)
    assert state.subtasks["s1"].status == "escalated"
    assert state.withdrawn("s1") == ()


def test_a_run_left_with_the_older_finding_goes_on_and_its_session_is_told_the_present_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = rig_of(tmp_path / "run", script=[TWO, SAME])
    second = lambda e: isinstance(e, StageEntered) and e.subtask_id == "s1" and e.attempt == 2  # noqa: E731
    with monkeypatch.context() as before:
        _before_withdrawals(before)
        assert run(rig, kill=second) == "killed"
    old = of(events_of(rig), AttemptRejected, 1)[0].finding.text
    assert old.endswith(
        "a quantity disputed again goes to a person; delete "
        ".physgate/disputes/sizing.bus.peak_current.json and "
        ".physgate/disputes/sizing.bus.supply_voltage.json to withdraw them."
    )
    driven(rig, resume)
    events = events_of(rig)
    told = [r for r in rig.dispatcher.requests if r.subtask_id == "s1" and r.attempt == 2]
    assert told and told[0].repair_instruction is not None
    assert "again with the Write tool" in told[0].repair_instruction
    assert "delete" not in told[0].repair_instruction
    assert withdrawn(events, 2) == ["peak_current", "supply_voltage"]
    assert of(events, Merged)


# --- what the reviewer is told -------------------------------------------------------------------


def test_the_reviewer_of_each_later_attempt_is_told_both_values_and_never_why(
    tmp_path: Path,
) -> None:
    # Attempt 3's commit holds no dispute at all: what was taken back is still told.
    rig = rig_of(tmp_path / "run", review=["pass", "fail"], script=[TWO, SAME, ()])
    driven(rig)
    seen = reviewed(rig)
    assert [a.attempt for a in seen] == [2, 3]
    for artefact in seen:
        assert [(w.attempt, w.disputed, w.held) for w in artefact.withdrawn] == [
            (1, RAIL.position, SAME_RAIL.position),
            (1, BUS.position, SAME_BUS.position),
        ]
        text = withdrawn_text(artefact.withdrawn).decode()
        assert not [c for c in CANARIES if c in text + artefact.model_dump_json()]


def test_an_attempt_that_took_nothing_back_carries_nothing(tmp_path: Path) -> None:
    rig = rig_of(tmp_path / "run", script=[TWO, ()])
    driven(rig)
    (artefact,) = reviewed(rig)
    assert artefact.withdrawn == ()
    assert "withdrawn" not in json.loads(artefact.model_dump_json())


# --- the words -----------------------------------------------------------------------------------


def _finding(unit: str) -> str:
    position = QuantityRef(node_id=NODE, name="peak_current", value=3, unit=unit)
    held = Held(position=position, source="datasheet", written_by="sizing", revision=2)
    return Finding.from_arbitration([(held, ("z0", "sizing"))]).text


def test_a_unit_that_could_not_be_written_as_shown_is_said_to_be_copied() -> None:
    copy = 'for "peak_current", copy the unit from the node\'s own file instead'
    assert copy not in _finding("A")
    # Longer in the registry's names than a dispute's unit may be.
    assert copy in _finding("N*m*s/rad")


def test_what_is_said_of_a_unit_is_said_once_for_a_name_two_nodes_share() -> None:
    long, sized = "N*m*s/rad", []
    for node in ("sizing.bus", "sizing.other"):
        position = QuantityRef(node_id=node, name="damping", value=3, unit=long)
        held = Held(position=position, source="datasheet", written_by="sizing", revision=2)
        sized.append((held, None))
    assert Finding.from_arbitration(sized).text.count("copy the unit") == 1


def test_a_unit_the_gate_refuses_is_said_not_to_be_withdrawable() -> None:
    text = _finding("UNITWORD")
    assert "so its dispute cannot be withdrawn" in text
    assert "UNITWORD" not in text and "copy the unit" not in text
