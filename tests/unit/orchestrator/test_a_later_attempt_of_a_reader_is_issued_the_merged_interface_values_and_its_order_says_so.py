"""A later attempt of a reader is issued the interface values that have merged, and told so.

A module that reads an interface sizing produces can be dispatched while sizing's attempt waits
for a person: the two read each other, so the reader is not held. Its first attempt then builds
on the plan's estimate, which is all there is. Sizing's merge revises the interface, on the run
branch; the reader's worktree was cut before that merge and keeps the estimate, and a retry, a
repair or a fix runs in that same worktree.

So when a later attempt of a reader is spawned, what has merged is read from the run's record
then: the interface as merged is handed to the session in place of its worktree's older copy, and
its order names, one line each, the interface, the quantity, the estimate and the merged value.
While the producer has not merged the order says the interface still holds the plan's estimate.
Where nothing differs, for a first attempt, and for a module no pair names as a reader, nothing is
added and nothing is handed over: the session is issued exactly what it was before.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from loop_fakes import FakeReviewer, Rig
from merged_values_rig import (
    BACK,
    BUS,
    CONTROL,
    ESTIMATE,
    FIRMWARE,
    NOTE,
    OUT,
    SIZED,
    SIZING,
    Case,
    made,
)
from sign_off_rig import before_the_sign_off_rule  # noqa: F401 - the fixture, by name
from test_a_choice_on_a_failed_contract_reopens_the_other_module import choose
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import entry
from test_a_queue_decision_acts_at_a_boundary import decide

from physgate import roles
from physgate.orchestrator.budget import REPAIR_BUDGET
from physgate.orchestrator.events import Event
from physgate.orchestrator.queue import read_queue
from physgate.orchestrator.repair import Finding, repair_instruction

#: Rows about what a session is issued, not about the sign-off a merge owes.
pytestmark = pytest.mark.usefixtures("before_the_sign_off_rule")

#: What the automated repair after the stand-in reviewer's rejection says, and nothing more.
PLAIN = repair_instruction(
    1, Finding(source="review", text="the gain changed silently"), budget=REPAIR_BUDGET
)
DIFFERS = (
    f'Interface "{OUT}", quantity "v": issued to this module as the plan\'s estimate '
    f'{ESTIMATE} "volt"; merged since as {SIZED} "volt".'
)
STILL = (
    f'Interface "{OUT}": its values are still the plan\'s estimate; the module that produces it '
    "has not merged."
)


@pytest.fixture(autouse=True)
def _sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def merged(request: Any) -> list[tuple[str, str]]:  # noqa: ANN401 - a session request
    """Each merged interface the request hands its session: its id and its contract's text."""
    return [(m.interface, m.contract.text) for m in getattr(request, "merged_interfaces", ())]


def order(request: Any) -> str:  # noqa: ANN401 - a session request
    return str(request.repair_instruction or "")


def the_reproduction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **fields: Any) -> Case:  # noqa: ANN401
    """Sizing blocked for a person; control released, rejected; sizing approved meanwhile."""
    case = Case(tmp_path, **fields)
    # Sessions in order: sizing's, (firmware's,) control's first. The person approves sizing's
    # item while control's first session runs; the loop takes it once that attempt is rejected.
    case.approve_during(len(case.order()) + len(case.firmware) if case.two else 2)
    case.first(monkeypatch)
    return case


# --- the run that showed it -----------------------------------------------------------------------


def test_a_reader_released_while_its_producer_waited_is_issued_the_merged_value_at_its_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = the_reproduction(tmp_path, monkeypatch)
    rows = case.rows()
    kinds = [(r["kind"], r.get("subtask_id"), r.get("attempt")) for r in rows]
    # The shape itself: control's first session before sizing's merge, its second after it.
    spawns = [i for i, r in enumerate(rows) if r["kind"] == "stage_entered"
              and r["subtask_id"] == CONTROL and r["stage"] == "spawn"]  # fmt: skip
    assert len(spawns) == 2
    assert spawns[0] < kinds.index(("merged", SIZING, 1)) < spawns[1]
    first, second = case.requests(CONTROL)
    assert (first.attempt, second.attempt) == (1, 2)
    # The first attempt had only the estimate: nothing is added to what it is issued.
    assert (first.repair_instruction, merged(first)) == (None, [])
    # The second is handed the interface as sizing's merge left it, which is what the store holds.
    assert merged(second) == [(OUT, case.contract())]
    assert f'"value": {SIZED}' in merged(second)[0][1]
    # And its order names the interface, the quantity, the estimate and the merged value, once.
    assert order(second).startswith(PLAIN + "\n\n")
    assert order(second).count(DIFFERS) == 1
    assert [line for line in order(second).splitlines() if OUT in line] == [DIFFERS]


def test_the_merged_interface_handed_over_is_held_to_its_digest_and_length(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    case = the_reproduction(tmp_path, monkeypatch)
    handed: tuple[Any, ...] = getattr(case.requests(CONTROL)[1], "merged_interfaces", ())
    (one,) = handed
    data = one.contract.text.encode()
    assert (one.contract.sha256, one.contract.length) == (
        hashlib.sha256(data).hexdigest(),
        len(data),
    )


# --- the producer has still not merged ------------------------------------------------------------


def test_while_the_producer_has_not_merged_the_order_says_the_value_is_still_the_plan_s_estimate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = Case(tmp_path)
    # Nobody decides sizing's item: control's second attempt is spawned beside it, still open.
    case.first(monkeypatch)
    assert [i.subtask_id for i in read_queue(case.rig.run_dir).open_items()] == [SIZING]
    assert [r["subtask_id"] for r in case.rows() if r["kind"] == "merged"] == [CONTROL]
    first, second = case.requests(CONTROL)
    assert (first.repair_instruction, merged(first)) == (None, [])
    assert merged(second) == []
    assert order(second).startswith(PLAIN + "\n\n")
    assert [line for line in order(second).splitlines() if OUT in line] == [STILL]


# --- a run that only records decisions ------------------------------------------------------------


def _unclocked(row: Any) -> Any:  # noqa: ANN401 - a log line's JSON
    """A log line without what a clock measured: when it was written, how long a backend took."""
    if isinstance(row, dict):
        return {k: _unclocked(v) for k, v in row.items() if k not in ("ts", "latency_ms")}
    return [_unclocked(v) for v in row] if isinstance(row, list) else row


def _issued(case: Case) -> dict[str, Any]:
    """Everything the run issued: each session's request and prompt, each review's attempt, the log.

    With the run's own directory named ``<run>``, so two runs in two places compare byte for byte.
    """
    from physgate.orchestrator.dispatch import merged_interfaces_dir, role_prompt

    root = str(case.tmp_path)
    sdir = case.tmp_path / "sessions" / "one"
    requests = case.rig.dispatcher.requests
    return {
        "requests": [r.model_dump_json().replace(root, "<run>") for r in requests],
        "prompts": [
            role_prompt(r, None, merged_interfaces_dir(sdir)).replace(root, "<run>")
            for r in requests
        ],
        "reviewed": [a.model_dump_json().replace(root, "<run>") for a in case.rig.reviewer.seen],
        "log": [json.dumps(_unclocked(row)).replace(root, "<run>") for row in case.rows()],
    }


def _as_before_the_change(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loop as it was before any of this: nothing is read of what merged, for any session."""
    from physgate.orchestrator import merged_values

    nothing = merged_values.Issue()
    monkeypatch.setattr(merged_values, "issue", lambda *_a, **_k: nothing)
    monkeypatch.setattr(merged_values, "told", lambda *_a, **_k: nothing)


@pytest.mark.parametrize(
    "fields",
    [
        # Sizing's opening pass ends with a person and stays there: its reader is rejected and
        # retried beside the open item, twice.
        {"control": ("fail", "fail")},
        # Sizing merges another value than the plan's at once; its reader is rejected and retried.
        {"blocked": False, "control": ("fail", "fail")},
        # Sizing is rejected once and merges at its retry; its reader is rejected and retried.
        {"blocked": False, "sizing": ("fail",), "control": ("fail",)},
        # A reader of two producers, one that waits for a person and one that merged.
        {"two": True, "control": ("fail",)},
        # The reader's first session ends for infrastructure beside the open item and starts again.
        {"control": (), "infra": 2},
    ],
    ids=["beside_an_open_item", "after_the_merge", "after_a_retried_merge", "two", "started_again"],
)
def test_a_run_that_only_records_decisions_issues_every_session_what_it_did_before_the_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fields: dict[str, Any]
) -> None:
    def run(root: Path) -> Case:
        fields_ = dict(fields)
        infra = fields_.pop("infra", None)
        case = Case(root, acts=False, **fields_)
        if infra is not None:
            case.rig.delays = (0.0,)
            case.rig.dispatcher.infra[infra] = "api_error"
        case.first(monkeypatch)
        return case

    now = run(tmp_path / "now")
    with monkeypatch.context() as patched:
        _as_before_the_change(patched)
        before = run(tmp_path / "before")
    assert "queue_decisions" not in now.rows()[0]
    assert now.requests(CONTROL)[1:], "the reader had a later session"
    assert _issued(now) == _issued(before)
    for request in now.rig.dispatcher.requests:
        assert merged(request) == [] and "Interface" not in order(request)
    for artefact in now.rig.reviewer.seen:
        assert artefact.interfaces_issued is None
        assert "interfaces_issued" not in artefact.model_dump()


def test_the_same_run_acting_on_decisions_does_differ_so_the_comparison_can_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = Case(tmp_path / "now")
    now.first(monkeypatch)
    with monkeypatch.context() as patched:
        _as_before_the_change(patched)
        before = Case(tmp_path / "before")
        before.first(monkeypatch)
    one, other = _issued(now), _issued(before)
    assert one["log"] == other["log"]
    assert one["requests"] != other["requests"] and one["prompts"] != other["prompts"]
    assert one["reviewed"] != other["reviewed"]


def test_a_record_whose_producer_merged_after_its_reader_began_issues_nothing_unless_the_run_acts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No run that only records can write this record: there no decision merges a producer that
    # waits for a person. Held all the same, on the reading itself: the record of the run that
    # showed the fault, read as a run that does not act would read it.
    from physgate.orchestrator import merged_values
    from physgate.orchestrator.events import read_events
    from physgate.orchestrator.replay import replay

    case = the_reproduction(tmp_path, monkeypatch)
    events = read_events(case.rig.run_dir / "events.jsonl")
    state = replay(events)
    assert state.acts
    spawned = next(
        e.seq
        for e in events
        if e.kind == "stage_entered" and (e.subtask_id, e.attempt, e.stage) == (CONTROL, 2, "spawn")
    )
    at_the_spawn = [e for e in events if e.seq < spawned]
    acting = merged_values.issue(at_the_spawn, state, CONTROL, 2)
    assert acting.lines == (DIFFERS,) and [m.interface for m in acting.merged] == [OUT]
    assert merged_values.told(events, state, CONTROL, 2) == acting
    state.acts = False
    for subtask, attempt in [(CONTROL, 1), (CONTROL, 2), (SIZING, 1)]:
        assert merged_values.issue(at_the_spawn, state, subtask, attempt) == merged_values.Issue()
        assert merged_values.told(events, state, subtask, attempt) == merged_values.Issue()


# --- nothing differs ------------------------------------------------------------------------------


def test_a_merge_that_left_the_estimate_as_it_was_adds_no_line_and_hands_nothing_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = the_reproduction(tmp_path, monkeypatch, sized=ESTIMATE)
    assert [r["subtask_id"] for r in case.rows() if r["kind"] == "merged"][0] == SIZING
    first, second = case.requests(CONTROL)
    assert (order(first), merged(first)) == ("", [])
    assert (order(second), merged(second)) == (PLAIN, [])


def test_a_reader_first_spawned_after_the_merge_was_never_issued_an_estimate_and_is_told_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Sizing merges at once, with another value than the plan's: control's worktree is cut after.
    case = Case(tmp_path, blocked=False)
    case.first(monkeypatch)
    rows = case.rows()
    spawned = next(
        i for i, r in enumerate(rows) if (r.get("subtask_id"), r.get("stage")) == (CONTROL, "spawn")
    )
    assert [r["subtask_id"] for r in rows[:spawned] if r["kind"] == "merged"] == [SIZING]
    first, second = case.requests(CONTROL)
    assert (order(first), merged(first)) == ("", [])
    assert (order(second), merged(second)) == (PLAIN, [])


def test_an_interface_fixed_at_decomposition_is_never_called_an_estimate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Sizing reads control's interface, which no merge revises; sizing is rejected once and
    # retried while control has not merged, or even been spawned.
    case = Case(tmp_path, blocked=False, sizing=("fail",))
    case.first(monkeypatch)
    rows = case.rows()
    again = next(
        i
        for i, r in enumerate(rows)
        if (r.get("subtask_id"), r.get("attempt"), r.get("stage")) == (SIZING, 2, "spawn")
    )
    assert not [r for r in rows[:again] if r["kind"] == "merged"]
    first, second = case.requests(SIZING)
    assert (order(first), merged(first)) == ("", [])
    assert (order(second), merged(second)) == (PLAIN, [])


# --- a first attempt started again ----------------------------------------------------------------


def test_a_first_attempt_started_again_after_the_merge_is_issued_the_merged_value_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Control's first session ends for infrastructure, the person having approved sizing's item
    # while it ran; the attempt's next session runs in the worktree the first one was given.
    case = Case(tmp_path, control=())
    case.rig.delays = (0.0,)
    case.rig.dispatcher.infra[2] = "api_error"
    case.approve_during(2)
    case.first(monkeypatch)
    rows = case.rows()
    spawns = [
        i for i, r in enumerate(rows) if (r.get("subtask_id"), r.get("stage")) == (CONTROL, "spawn")
    ]
    merge = next(
        (i for i, r in enumerate(rows) if (r["kind"], r.get("subtask_id")) == ("merged", SIZING)),
        len(rows),
    )
    first, second = case.requests(CONTROL)[:2]
    assert (first.attempt, second.attempt) == (1, 1)
    assert (order(first), merged(first)) == ("", [])
    # The decision is taken between the attempt's two sessions, and sizing merges there.
    assert spawns[0] < merge < spawns[1]
    assert merged(second) == [(OUT, case.contract())]
    assert [line for line in order(second).splitlines() if OUT in line] == [DIFFERS]
    # No repair is ordered, so the lines are the whole order.
    assert order(second).startswith("Interfaces this module reads")


# --- two producers --------------------------------------------------------------------------------


def test_a_reader_of_two_producers_is_told_of_each_interface_by_how_its_own_producer_stands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = the_reproduction(tmp_path, monkeypatch, two=True)
    merges = [r["subtask_id"] for r in case.rows() if r["kind"] == "merged"]
    assert merges.index(FIRMWARE) < merges.index(SIZING) < merges.index(CONTROL)
    first, second = case.requests(CONTROL)
    assert (order(first), merged(first)) == ("", [])
    # Sizing's interface moved at its merge; firmware's is fixed at decomposition, and control's
    # own is not one it reads: only sizing's is handed over and named.
    assert merged(second) == [(OUT, case.contract())]
    named = [line for line in order(second).splitlines() if "Interface" in line]
    assert named[-1:] == [DIFFERS]
    assert BUS not in order(second) and BACK not in order(second)


def test_a_reader_of_two_producers_one_merged_one_not_is_told_which_still_holds_an_estimate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = Case(tmp_path, two=True)
    case.first(monkeypatch)
    merges = [r["subtask_id"] for r in case.rows() if r["kind"] == "merged"]
    assert FIRMWARE in merges and SIZING not in merges
    second = case.requests(CONTROL)[1]
    assert merged(second) == []
    assert [line for line in order(second).splitlines() if "Interface" in line][-1:] == [STILL]
    assert BUS not in order(second)


# --- a kill between the merge and the spawn -------------------------------------------------------


def test_a_run_killed_between_the_merge_and_the_spawn_resumes_to_the_same_issue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = the_reproduction(tmp_path / "whole", monkeypatch)
    wanted = whole.requests(CONTROL)[1]

    def before_the_second_spawn(event: Event, written: list[Event]) -> bool:
        return (
            event.kind == "stage_entered"
            and (event.subtask_id, event.attempt, event.stage) == (CONTROL, 2, "spawn")
            and any(e.kind == "merged" and e.subtask_id == SIZING for e in written)
        )

    case = Case(tmp_path / "killed")
    case.approve_during(2)
    assert case.first(monkeypatch, kill=before_the_second_spawn) == "killed"
    assert len(case.requests(CONTROL)) == 1, "the process was killed before the second session"
    case.again(monkeypatch)
    second = case.requests(CONTROL)[1]
    assert merged(second) == merged(wanted) == [(OUT, case.contract())]
    assert order(second) == order(wanted)
    assert order(second).count(DIFFERS) == 1


# --- a reopened module ----------------------------------------------------------------------------


def test_a_module_reopened_after_the_merge_is_told_the_difference_and_reads_its_fresh_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Control passes its first review on the estimate and merges; sizing is approved and merges;
    # the contract from sizing to control fails, and a person keeps sizing's work.
    case = Case(tmp_path, control=())
    graph: Any = case.rig.diff
    graph.writes[CONTROL] = [
        made("drive.main", "control", BACK, OUT, v=(ESTIMATE, "V"), period=(10, "ms"))
    ]
    case.rig.changes.writes = graph.writes  # type: ignore[attr-defined]
    case.first(monkeypatch)
    (item,) = read_queue(case.rig.run_dir).open_items()
    decide(case.rig.run_dir, "approve", NOTE, item_id=item.item_id)
    case.again(monkeypatch)
    (contract,) = read_queue(case.rig.run_dir).open_items()
    assert contract.source == "contract", contract.source
    graph.writes[CONTROL] = [
        made("drive.main", "control", BACK, OUT, v=(SIZED, "V"), period=(10, "ms"))
    ]
    choose(case.rig.run_dir, "producer", item_id=contract.item_id)
    case.again(monkeypatch)
    first, reopened = case.requests(CONTROL)
    assert (reopened.attempt, reopened.reopened) == (2, 1)
    # Its worktree is cut from the run branch as merged, so its own copy is the merged one and
    # nothing is handed over in its place; the order still says what the earlier work stood on.
    assert merged(reopened) == []
    assert order(reopened).count(DIFFERS) == 1
    assert order(first) == ""


# --- what the attempt's reviewer is shown ---------------------------------------------------------


def reviewed(case: Case, subtask: str) -> list[Any]:
    return [a for a in case.rig.reviewer.seen if a.subtask_id == subtask]


def test_the_reviewer_of_the_later_attempt_is_carried_the_lines_and_the_interface_as_merged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = the_reproduction(tmp_path, monkeypatch)
    first, second = reviewed(case, CONTROL)
    assert (first.attempt, second.attempt) == (1, 2)
    # The first attempt is recorded exactly as before: nothing of it in the dump.
    assert first.interfaces_issued is None and "interfaces_issued" not in first.model_dump()
    shown = second.interfaces_issued
    assert shown is not None and shown.lines == (DIFFERS,)
    assert [(m.interface, m.contract.text) for m in shown.merged] == [(OUT, case.contract())]
    # Exactly what its session was handed and told.
    request = case.requests(CONTROL)[1]
    assert shown.merged == request.merged_interfaces
    assert order(request).count(DIFFERS) == 1
    # An automated repair is no person's order, and stays none.
    assert second.ordered_by_person is None
    # Sizing reads no interface that moves: its own reviewer is carried nothing.
    assert all(a.interfaces_issued is None for a in reviewed(case, SIZING))


def test_the_reviewer_is_carried_what_the_session_was_told_whatever_merged_while_it_ran(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Control's second session is told the interface still holds the estimate; the person
    # approves sizing's item while that session runs. Its reviewer is told what the session was.
    case = Case(tmp_path, control=("fail", "fail"))
    case.approve_during(3)
    case.first(monkeypatch)
    second = case.requests(CONTROL)[1]
    assert [line for line in order(second).splitlines() if OUT in line] == [STILL]
    shown = reviewed(case, CONTROL)[1].interfaces_issued
    assert shown is not None and (shown.lines, shown.merged) == ((STILL,), ())
    # Its third session, spawned after the merge, is told the difference, and so is its reviewer.
    third = case.requests(CONTROL)[2]
    assert merged(third) == [(OUT, case.contract())]
    last = reviewed(case, CONTROL)[2].interfaces_issued
    assert last is not None and last.lines == (DIFFERS,)
    assert last.merged == third.merged_interfaces


def test_a_person_s_order_shown_to_the_reviewer_quotes_the_lines_its_session_was_told_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = Case(tmp_path, control=())
    graph: Any = case.rig.diff
    graph.writes[CONTROL] = [
        made("drive.main", "control", BACK, OUT, v=(ESTIMATE, "V"), period=(10, "ms"))
    ]
    case.rig.changes.writes = graph.writes  # type: ignore[attr-defined]
    case.first(monkeypatch)
    (item,) = read_queue(case.rig.run_dir).open_items()
    decide(case.rig.run_dir, "approve", NOTE, item_id=item.item_id)
    case.again(monkeypatch)
    (contract,) = read_queue(case.rig.run_dir).open_items()
    graph.writes[CONTROL] = [
        made("drive.main", "control", BACK, OUT, v=(SIZED, "V"), period=(10, "ms"))
    ]
    choose(case.rig.run_dir, "producer", item_id=contract.item_id)
    case.again(monkeypatch)
    reopened = case.requests(CONTROL)[1]
    carried = reviewed(case, CONTROL)[1]
    assert carried.ordered_by_person is not None
    assert carried.ordered_by_person.kind == "contract_conform"
    # The order the reviewer is shown is the whole of what the session was told.
    assert carried.ordered_by_person.instruction == reopened.repair_instruction
    assert carried.ordered_by_person.instruction.count(DIFFERS) == 1
    assert carried.interfaces_issued is not None
    assert (carried.interfaces_issued.lines, carried.interfaces_issued.merged) == ((DIFFERS,), ())


# --- a spawn line no session followed -------------------------------------------------------------


def test_a_reader_whose_first_spawn_line_no_session_followed_is_told_nothing_it_was_never_issued(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The process dies after control's first spawn line and before any session of it: whether
    # its worktree was cut, the record cannot say. Sizing is approved and merges before the
    # run is taken over.
    def after_the_first_spawn_line(event: Event, written: list[Event]) -> bool:
        last = written[-1] if written else None
        return (
            last is not None
            and last.kind == "stage_entered"
            and (last.subtask_id, last.stage) == (CONTROL, "spawn")
        )

    case = Case(tmp_path, control=())
    assert case.first(monkeypatch, kill=after_the_first_spawn_line) == "killed"
    assert case.requests(CONTROL) == []
    decide(case.rig.run_dir, "approve", NOTE)
    case.again(monkeypatch)
    rows = case.rows()
    spawns = [
        i for i, r in enumerate(rows) if (r.get("subtask_id"), r.get("stage")) == (CONTROL, "spawn")
    ]
    merge = next(
        i for i, r in enumerate(rows) if (r["kind"], r.get("subtask_id")) == ("merged", SIZING)
    )
    assert len(spawns) == 2 and spawns[0] < merge < spawns[1]
    (only,) = case.requests(CONTROL)
    # Nothing was issued to the module before, so its order says nothing of an estimate.
    assert only.repair_instruction is None
    # The merged interface is still handed to it: the dispatcher leaves it out where the
    # worktree it finds already holds those bytes.
    assert merged(only) == [(OUT, case.contract())]
    (seen,) = reviewed(case, CONTROL)
    assert seen.interfaces_issued is not None
    assert (seen.interfaces_issued.lines, seen.interfaces_issued.merged) == (
        (),
        only.merged_interfaces,
    )


# --- what does not move ---------------------------------------------------------------------------


def test_no_first_attempt_and_no_session_of_a_module_that_is_no_reader_is_issued_anything_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Firmware, which reads no interface, is rejected once too: its retry is an ordinary repair.
    case = the_reproduction(tmp_path, monkeypatch, two=True, firmware=("fail",))
    seen = [(r.subtask_id, r.attempt) for r in case.rig.dispatcher.requests]
    assert seen[:5] == [(SIZING, 1), (FIRMWARE, 1), (FIRMWARE, 2), (CONTROL, 1), (CONTROL, 2)]
    for request in case.rig.dispatcher.requests:
        if (request.subtask_id, request.attempt) == (CONTROL, 2):
            continue
        assert merged(request) == [], request.subtask_id
        assert "Interface" not in order(request), request.subtask_id
        if request.attempt == 1:
            assert request.repair_instruction is None
    assert order(case.requests(FIRMWARE)[1]) == PLAIN


def test_a_run_of_one_control_module_that_reads_no_interface_issues_its_retry_what_it_always_did(
    tmp_path: Path,
) -> None:
    """Green before the change and after it: no pair, no reader, so nothing may move."""
    from physgate.orchestrator.run_config import ModelStrings

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    models = ModelStrings(
        decomposition="claude-sonnet-5",
        roles={"control": "claude-sonnet-5"},
        reviewers={"control": "claude-opus-5-5"},
    )
    rig = Rig(
        run_dir, reviewer=FakeReviewer(verdicts=["fail"]), config_overrides={"models": models}
    )
    loop = rig.open()
    loop.start([entry(CONTROL, "control", "drive")])
    loop.run()
    loop.close()
    first, second = rig.dispatcher.requests
    assert second.model_dump(exclude={"merged_interfaces"}) == {
        **first.model_dump(exclude={"merged_interfaces"}),
        "attempt": 2,
        "repair_instruction": PLAIN,
    }
    assert merged(first) == merged(second) == []
