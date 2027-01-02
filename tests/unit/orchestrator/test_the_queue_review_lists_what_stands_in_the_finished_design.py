"""The queue review lists what a run's decisions left standing in its design, and who took each.

``physgate queue review`` reads a run's log and its queue and writes nothing. Work merged over its
review comes first, whoever approved it and whatever was merged on top of it later. A sign-off and
a contract are listed by their latest item alone, a dispute by its two values as the decision found
them, and the same two values once. Every queue source has its row: an item of any other is refused
and never counted as routine, and a drawing or a line of the bill of materials decided after the
run's end is counted by its own name. A run that only records decisions says so. What no item
covers stands above the list: the design's last physics check, what it could not check included.

The runs are the real loop's over stand-in ports.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, get_args

import plan_hold_rig
import pytest
from arbitration_runs import CLOSING as SIZED_AGAIN
from arbitration_runs import RAIL, TWO, dispute, resume, rig_of
from arbitration_runs import run as drive_disputes
from loop_fakes import (
    FakeChanges,
    FakeDispatcher,
    FakeGate,
    FakeMerger,
    FakeReviewer,
    Rig,
    plan,
)
from orch_helpers import gate_records
from sign_off_rig import (
    CLOSING,
    CONTROL,
    ELECTRICAL,
    INTEGRATION,
    entry,
    journal_rig,
    journal_start,
    plant,
    rig_for,
)
from sizing_restart_rig import layer
from test_a_blocked_review_is_a_review_that_goes_to_a_person import blocked_review
from test_a_choice_on_a_failed_contract_reopens_the_other_module import (
    BOTH,
    MENDED_DRIVE,
    again,
    choose,
    chosen,
    opened,
)
from test_a_drawing_s_release_item_is_listed_after_its_run_s_end_and_the_run_opened_again_is_as_it_was import (  # noqa: E501
    BOUND as DRAWING,
)
from test_a_failing_line_s_item_is_listed_after_its_run_s_end_and_the_run_opened_again_is_as_it_was import (  # noqa: E501
    BOUND as BOM_LINE,
)
from test_a_follow_up_after_the_closing_pass_is_recorded_and_replayed_as_the_record_owes import (
    slice_rig,
)
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import (
    DRIVE,
    FW,
    node,
)
from test_a_person_chooses_a_position_only_on_an_arbitration_item import chose
from test_a_person_restarts_a_module_that_ended_without_a_merge import (
    _rejected_run,
    _restart,
    _store,
)
from test_a_queue_decision_acts_at_a_boundary import ACT, NO_VERDICT, _resume, _rig, _start, decide
from test_a_rejected_sign_off_orders_the_module_s_one_fix_where_an_attempt_is_left import (
    NOTE,
    SECOND,
    THIRD,
)
from test_a_reopen_supersedes_the_other_items_on_its_module import BOTH_LOW
from test_a_sign_off_item_is_raised_by_code_at_every_clean_merge_that_owes_one import FIRST
from test_at_level5_every_point_a_person_decides_is_a_rule import PRESENT, _emitter
from test_choosing_the_domain_s_value_waits_for_the_closing_pass_and_returns_to_the_gate import (
    resized,
)

from physgate import roles
from physgate.cli import main
from physgate.orchestrator import decisions as decisions_module
from physgate.orchestrator.autonomy import LEVEL5_BY, decide_open_items, unapproved_modules
from physgate.orchestrator.budget import REPAIR_BUDGET
from physgate.orchestrator.events import DecisionTaken, Merged, read_events
from physgate.orchestrator.exceptions import (
    CorruptEventLogError,
    MergeConflictError,
    QueueError,
)
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.protocols import (
    CheckRecord,
    GateResult,
    IntegrationArtefact,
    ReviewResult,
    RunningGateMode,
    UncheckedDetails,
)
from physgate.orchestrator.queue import (
    PersonDecision,
    QueueSource,
    QueueView,
    ShownItem,
    raise_bom_lines,
    raise_drawing_release,
    read_queue,
    record_decision,
    statuses_now,
)
from physgate.orchestrator.queue_review import (
    FORMAT,
    QUOTED_SHOWN,
    ROWS,
    Decider,
    OpenItem,
    RunReview,
    review_run,
    review_text,
)

YASIN = Decider("person", "yasin")
CONTROL_FOLDER = f"modules/{CONTROL}"
DRIVE_SIGN_OFF = f"run-1-SIGNOFF-{DRIVE}"


@pytest.fixture(autouse=True)
def _sizing_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)


def reviewed(run_dir: Path) -> RunReview:
    """The review of the run at ``run_dir``, every item of its queue in one place of it alone."""
    view = read_queue(run_dir)
    found = review_run(read_events(run_dir / "events.jsonl"), view)
    decided = found.by_rule + sum(found.by_name.values())
    assert sum(found.counts.values()) == decided
    assert decided + len(found.open_items) + len(found.replaced_undecided) == len(view.items)
    behind = {item_id for point in found.look_first for item_id in point.item_ids}
    assert len(behind) == found.counts["points"]
    return found


def counted(found: RunReview) -> dict[str, int]:
    """The counts that are not zero."""
    return {name: n for name, n in found.counts.items() if n}


def said(found: RunReview) -> list[str]:
    return [point.said for point in found.look_first]


def driven(loop: Loop) -> str:
    """The run driven to where it stops, and closed as the process that ran it leaves it."""
    step = loop.run().kind
    loop.close()
    return str(step)


def goes_on(rig: Rig) -> str:
    """The run taken up again by a fresh process, to where it stops."""
    loop = rig.open()
    layer(loop)
    step = loop.resume().kind
    loop.close()
    return str(step)


def decides(run_dir: Path, verb: str, note: str, *, item_id: str) -> None:
    """A person deciding an item while a session runs."""
    decide(run_dir, verb, note, item_id=item_id)


def signs(run_dir: Path, item_id: str, name: str, verb: str = "approve") -> None:
    """A decision on ``item_id`` under ``name``, bound to the line the listing gives."""
    view = read_queue(run_dir)
    shown = ShownItem(
        item_sha256=view.digests[item_id], trajectories=statuses_now(run_dir, item_id)
    )
    person = PersonDecision(verb=verb, note=NOTE)  # type: ignore[arg-type]
    record_decision(run_dir, item_id, person=person, resolved_by=name, shown=shown)


# --- work merged over its review ----------------------------------------------------------------


def turned_down(run_dir: Path) -> Rig:
    """A measured level 5 run whose one module's review turned down every attempt it had."""
    rig = Rig(
        run_dir,
        reviewer=FakeReviewer(verdicts=["fail"] * REPAIR_BUDGET),
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={
            "autonomy": "level5",
            "queue_decisions": "act",
            "os_layer": PRESENT,
            "held_out": ("/held",),  # measured, so no restart is left to take
        },
    )
    loop = rig.open()
    loop.start(plan("s1"))
    layer(loop)
    driven(loop)
    return rig


def ruled(rig: Rig) -> None:
    """The rule for the run's one open item decides it, its line written first."""
    loop = rig.open()
    (line,) = decide_open_items(rig.run_dir, loop.state, _emitter(loop))
    loop.close()
    assert line.rule == "merge_unapproved"


@pytest.mark.parametrize("by_rule", [True, False], ids=["a rule", "a person"])
def test_work_merged_over_its_review_is_listed_first_whoever_approved_it(
    tmp_path: Path, by_rule: bool
) -> None:
    rig = turned_down(tmp_path)
    if by_rule:
        ruled(rig)
    else:
        decide(tmp_path, "approve")
    goes_on(rig)
    found = reviewed(tmp_path)
    assert counted(found) == {"points": 1}
    (first,) = found.look_first
    assert (first.kind, first.about) == ("unapproved_merge", "modules/s1")
    assert first.said == "modules/s1, attempt 5, was used although its review turned it down."
    assert first.quoted == "the gain changed silently"
    assert first.item_ids == ("run-1-s1",)
    assert first.decided_by == (Decider("rule") if by_rule else YASIN)
    assert (found.by_rule, found.by_name) == ((1, {}) if by_rule else (0, {"yasin": 1}))
    # Only a rule's own approve is an unapproved module by the count of the rules.
    events = read_events(tmp_path / "events.jsonl")
    assert unapproved_modules(events) == (("s1",) if by_rule else ())


@pytest.mark.parametrize("name", ["rule", LEVEL5_BY])
def test_a_person_who_signs_with_a_rule_s_name_is_still_a_person(tmp_path: Path, name: str) -> None:
    rig = turned_down(tmp_path)
    # The queue takes the name, and the log holds no rule's line on the item.
    signs(tmp_path, "run-1-s1", name)
    goes_on(rig)
    found = reviewed(tmp_path)
    assert [point.decided_by for point in found.look_first] == [Decider("person", name)]
    assert (found.by_rule, found.by_name) == (0, {name: 1})
    assert f'Decided by: a person, signed as "{name}".' in review_text(found)


@pytest.mark.parametrize(
    ("reviewer", "why", "quoted"),
    [
        (FakeReviewer(unavailable={1: NO_VERDICT}), "no review gave a verdict", None),
        (
            FakeReviewer(results={1: blocked_review()}),
            "its review could not decide",
            blocked_review().finding,
        ),
    ],
    ids=["no verdict", "blocked"],
)
def test_the_sentence_says_what_the_review_came_to(
    tmp_path: Path, reviewer: FakeReviewer, why: str, quoted: str | None
) -> None:
    rig = _rig(tmp_path / "run", reviewer=reviewer)
    driven(_start(rig, "s1"))
    decide(rig.run_dir, "approve", NOTE)
    goes_on(rig)
    (point,) = reviewed(rig.run_dir).look_first
    assert point.said == f"modules/s1, attempt 1, was used although {why}."
    assert point.quoted == quoted


def test_a_later_merge_never_takes_work_its_review_turned_down_off_the_list(
    tmp_path: Path,
) -> None:
    # The control module merges on its last attempt over its review. The person then turns its
    # values down, and the one fix that orders merges on top of that work.
    reviewer = FakeReviewer(verdicts=["pass"] + ["fail"] * REPAIR_BUDGET)
    rig, _ = journal_rig(tmp_path, reviewer=reviewer)
    driven(journal_start(rig))
    for item_id, verb in ((f"run-1-{CONTROL}", "approve"), (FIRST, "reject"), (SECOND, "approve")):
        decide(tmp_path, verb, NOTE, item_id=item_id)
        ended = goes_on(rig)
    assert ended == "done"
    found = reviewed(tmp_path)
    assert said(found) == [
        "modules/c1, attempt 5, was used although its review turned it down. Later work on this "
        "module was merged on top of it.",
        "The values of modules/c1 were signed, on work its review did not pass.",
    ]
    assert [point.item_ids for point in found.look_first] == [("run-1-c1",), (SECOND,)]
    # What is replaced is the first sign-off, never the work.
    assert counted(found) == {"points": 2, "replaced": 1}


def test_a_sign_off_on_such_work_stands_right_after_it_and_before_any_other(
    tmp_path: Path,
) -> None:
    reviewer = FakeReviewer(verdicts=["pass"] + ["fail"] * REPAIR_BUDGET)
    rig = rig_for(tmp_path, acts=True, reviewer=reviewer)
    loop = rig.open()
    loop.start([entry("c0", "control"), entry(CONTROL, "control"), INTEGRATION])
    layer(loop)
    driven(loop)
    decide(tmp_path, "approve", NOTE, item_id=f"run-1-{CONTROL}")
    goes_on(rig)
    for item_id in ("run-1-SIGNOFF-c0", FIRST):
        decide(tmp_path, "approve", NOTE, item_id=item_id)
    goes_on(rig)
    assert said(reviewed(tmp_path)) == [
        "modules/c1, attempt 5, was used although its review turned it down.",
        "The values of modules/c1 were signed, on work its review did not pass.",
        "The values of modules/c0 were signed.",
    ]


def test_only_the_module_that_holds_such_work_has_its_sign_off_marked(tmp_path: Path) -> None:
    # The other module's work passed its review, and merged after the work that did not.
    reviewer = FakeReviewer(
        verdicts=["fail"] * REPAIR_BUDGET, results={REPAIR_BUDGET + 1: blocked_review()}
    )
    rig = rig_for(tmp_path, acts=True, reviewer=reviewer)
    loop = rig.open()
    loop.start([entry(CONTROL, "control"), entry("c0", "control"), INTEGRATION])
    layer(loop)
    driven(loop)
    decide(tmp_path, "approve", NOTE, item_id=f"run-1-{CONTROL}")
    decide(tmp_path, "reject", NOTE, item_id="run-1-c0")
    goes_on(rig)
    for item_id in (FIRST, "run-1-SIGNOFF-c0"):
        decide(tmp_path, "approve", NOTE, item_id=item_id)
    goes_on(rig)
    assert said(reviewed(tmp_path))[1:] == [
        "The values of modules/c1 were signed, on work its review did not pass.",
        "The values of modules/c0 were signed.",
    ]


class _Conflicting(FakeMerger):
    """Refuses the merge of every attempt but a module's first, as a conflict is refused."""

    def merge(self, subtask_id: str, attempt: int, *args: Any, **kwargs: Any) -> str:
        if attempt > 1:
            msg = "the merge did not apply cleanly"
            raise MergeConflictError(msg, subtask=subtask_id)
        return super().merge(subtask_id, attempt, *args, **kwargs)


def reopened_and_turned_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, merger: FakeMerger
) -> Rig:
    """A signed control module a contract reopened, whose every later attempt a review failed."""
    low = node("drive.motor", "control", *BOTH, v=11, period=10)
    rig = opened(
        tmp_path,
        monkeypatch,
        fw_volts=12,
        writes={DRIVE: [low]},
        mended={DRIVE: MENDED_DRIVE},
        reviewer=FakeReviewer(verdicts=["pass", "pass", *["fail"] * REPAIR_BUDGET]),
        merger=merger,
    )
    decide(rig.run_dir, "approve", NOTE, item_id=DRIVE_SIGN_OFF)
    choose(rig.run_dir, "consumer")
    again(rig, monkeypatch)
    return rig


def test_an_approve_whose_merge_was_refused_says_no_merge_is_on_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = reopened_and_turned_down(tmp_path, monkeypatch, _Conflicting())
    decide(rig.run_dir, "approve", NOTE, item_id=f"run-1-{DRIVE}")
    assert again(rig, monkeypatch) == "halted"
    found = reviewed(rig.run_dir)
    # The signature is on the values of the first attempt, which its review passed.
    assert said(found) == [
        "modules/drive, attempt 5, was approved although its review turned it down. No merge of "
        "it is on record.",
        "The values of modules/drive were signed.",
        "The contract modules/drive to modules/fw failed; the consumer's work was kept. Its last "
        "test: fail.",
    ]


def test_a_signature_given_before_such_work_merged_is_not_said_to_be_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = reopened_and_turned_down(tmp_path, monkeypatch, FakeMerger())
    decide(rig.run_dir, "approve", NOTE, item_id=f"run-1-{DRIVE}")
    again(rig, monkeypatch)
    # Read while the run goes on: the work merged, and its new sign-off item is not yet raised.
    events = read_events(rig.run_dir / "events.jsonl")
    merged = next(e for e in events if isinstance(e, Merged) and e.attempt == REPAIR_BUDGET)
    found = review_run(events[: merged.seq + 1], read_queue(rig.run_dir))
    assert said(found)[:2] == [
        "modules/drive, attempt 5, was used although its review turned it down.",
        "The values of modules/drive were signed.",
    ]


# --- sign-offs and contracts: the latest item alone ---------------------------------------------


def test_only_a_module_s_latest_sign_off_is_listed(tmp_path: Path) -> None:
    rig, graph = journal_rig(tmp_path)
    # Sizing's closing pass changes a value the first sign-off was on, and the module's own later
    # attempt raises a third item before anyone decided the second.
    graph.writes[CLOSING] = [[plant(mass=0.41)]]
    rig.dispatcher.during[3] = lambda: decides(tmp_path, "approve", NOTE, item_id=FIRST)
    driven(journal_start(rig, closing=True))
    before = reviewed(tmp_path)
    assert (before.look_first, counted(before)) == ((), {"replaced": 1})
    assert before.replaced_undecided == (SECOND,)
    assert before.open_items == (OpenItem(THIRD, "no_decision"),)
    decide(tmp_path, "approve", NOTE, item_id=THIRD)
    assert goes_on(rig) == "done"
    found = reviewed(tmp_path)
    (point,) = found.look_first
    assert (point.kind, point.item_ids, point.decided_by) == ("sign_off", (THIRD,), YASIN)
    assert point.said == "The values of modules/c1 were signed."
    assert counted(found) == {"points": 1, "replaced": 1}
    # A replaced item nobody decided waits for no one: it is not said to be open.
    assert (found.replaced_undecided, found.open_items) == ((SECOND,), ())


def test_values_a_person_turned_down_are_never_said_to_be_signed(tmp_path: Path) -> None:
    # The fix the reject orders is turned down by its review, so the item stays the latest.
    rig, _ = journal_rig(
        tmp_path / "fixed", reviewer=FakeReviewer(verdicts=["pass", "pass", "pass", "fail"])
    )
    run_dir = rig.run_dir
    rig.dispatcher.during[3] = lambda: decides(run_dir, "reject", NOTE, item_id=FIRST)
    driven(journal_start(rig))
    found = reviewed(run_dir)
    assert said(found) == [
        "The values of modules/c1 were turned down, and one fix was ordered. The fix did not "
        "merge, so the values turned down are still in the design."
    ]
    assert (found.not_in_design, found.earlier_version) == ((), (CONTROL_FOLDER,))
    # Read while the fix is being made: how it ends is not known, and nothing is said of it.
    events = read_events(run_dir / "events.jsonl")
    ended = next(e for e in events if e.kind == "sign_off_fix_ended")
    during = review_run(events[: ended.seq], read_queue(run_dir))
    assert said(during) == ["The values of modules/c1 were turned down, and one fix was ordered."]
    assert during.earlier_version == (CONTROL_FOLDER,)
    # With the fix spent on the first, a reject of the next item changes nothing.
    rig, _ = journal_rig(tmp_path / "spent")
    spent = rig.run_dir
    rig.dispatcher.during[3] = lambda: decides(spent, "reject", NOTE, item_id=FIRST)
    driven(journal_start(rig))
    decide(spent, "reject", NOTE, item_id=SECOND)
    goes_on(rig)
    found = reviewed(spent)
    assert said(found) == ["The values of modules/c1 were turned down, and nothing was changed."]
    assert counted(found) == {"points": 1, "replaced": 1}


def test_a_failed_contract_says_whose_work_was_kept_and_how_its_last_test_came_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = chosen(tmp_path / "kept", monkeypatch, "producer", signs=True)
    found = reviewed(kept.run_dir)
    (contract, signature) = found.look_first
    assert (contract.kind, contract.about) == ("contract", "modules/drive to modules/fw")
    assert contract.said == (
        "The contract modules/drive to modules/fw failed; the producer's work was kept. Its last "
        "test: pass."
    )
    assert (contract.decided_by, signature.kind) == (YASIN, "sign_off")
    # The consumer's own nodes break it, so keeping its work changes nothing.
    recorded = chosen(tmp_path / "recorded", monkeypatch, "consumer")
    assert said(reviewed(recorded.run_dir)) == [
        "The contract modules/drive to modules/fw failed; the decision on it was only recorded. "
        "Its last test: fail."
    ]


def test_a_contract_that_failed_again_is_listed_by_its_latest_item(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The reopened module writes the same wrong value again, so a second item is raised.
    rig = chosen(tmp_path, monkeypatch, "producer", mended={})
    second = "run-1-contract-1-r2"
    before = reviewed(rig.run_dir)
    assert (before.look_first, counted(before)) == ((), {"replaced": 1})
    assert OpenItem(second, "no_decision") in before.open_items
    # Another reopen would only raise a third: the person records that nothing more is to be done.
    choose(rig.run_dir, "consumer", item_id=second)
    again(rig, monkeypatch)
    found = reviewed(rig.run_dir)
    assert [(point.kind, point.item_ids) for point in found.look_first] == [("contract", (second,))]
    assert counted(found) == {"points": 1, "replaced": 1}


def test_a_contract_another_module_s_reopen_settled_is_counted_as_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One module breaks both contracts. The choice on the first reopens it and it mends both, so
    # the second holds, and no later item is raised for it.
    rig = opened(tmp_path, monkeypatch, writes={FW: [BOTH_LOW]})
    choose(rig.run_dir, "producer")
    again(rig, monkeypatch)
    other = "run-1-contract-2"
    before = reviewed(rig.run_dir)
    assert (before.replaced_undecided, counted(before)) == ((other,), {"points": 1})
    # Decided all the same, it is taken as recorded only.
    choose(rig.run_dir, "consumer", item_id=other)
    again(rig, monkeypatch)
    found = reviewed(rig.run_dir)
    assert [point.item_ids for point in found.look_first] == [("run-1-contract-1",)]
    assert (found.replaced_undecided, counted(found)) == ((), {"points": 1, "replaced": 1})


# --- disputes: the two values as the decision found them ----------------------------------------


def disputed(run_dir: Path, *amps: float) -> Rig:
    """A run whose module disputes a current sizing wrote as 3 A, attempt by attempt.

    The first repeat of a dispute goes to a person, and so does every one after it; each is
    answered with sizing's value while there is one.
    """
    stated = [(dispute("peak_current", one, "A"),) for one in amps]
    rig = rig_of(run_dir, script=[*stated, ()])
    drive_disputes(rig)
    while read_queue(run_dir).open_items():
        chose(run_dir, "sizing")
        resume(rig)
    return rig


def test_a_dispute_with_equal_values_is_counted_and_not_listed(tmp_path: Path) -> None:
    disputed(tmp_path / "run", 3, 3)
    found = reviewed(tmp_path / "run")
    assert (found.look_first, counted(found)) == ((), {"same_value": 1})
    # The same number in another unit is another value.
    rig = rig_of(tmp_path / "unit", script=[(dispute("peak_current", 3, "mA"),)] * 2 + [()])
    drive_disputes(rig)
    chose(rig.run_dir, "sizing")
    resume(rig)
    assert counted(reviewed(rig.run_dir)) == {"points": 1}


def test_the_same_two_values_are_one_point_and_another_value_is_a_second(tmp_path: Path) -> None:
    disputed(tmp_path / "run", 5, 5, 5, 6)
    found = reviewed(tmp_path / "run")
    assert [(p.kind, p.about, p.decided_by) for p in found.look_first] == [
        ("dispute", "modules/s1", YASIN)
    ] * 2
    assert said(found) == [
        "modules/s1 stated 5 A for peak_current of sizing.bus; the design held 3 A. The held "
        "value was kept.",
        "modules/s1 stated 6 A for peak_current of sizing.bus; the design held 3 A. The held "
        "value was kept.",
    ]
    assert [point.item_ids for point in found.look_first] == [
        ("run-1-s1", "run-1-s1-r2"),
        ("run-1-s1-r3",),
    ]
    assert counted(found) == {"points": 3}


def test_a_choice_of_the_held_value_that_left_no_attempt_says_the_task_ended(
    tmp_path: Path,
) -> None:
    # The module states its value on every attempt and on the one fix, so the last choice has
    # nothing left to order.
    disputed(tmp_path / "run", *[5] * (REPAIR_BUDGET + 1))
    found = reviewed(tmp_path / "run")
    assert [point.said.split("held 3 A. ")[1] for point in found.look_first] == [
        "The held value was kept.",
        "The held value was kept, and the task ended with no attempt left.",
    ]
    assert counted(found) == {"points": REPAIR_BUDGET}
    assert found.not_in_design == ("modules/s1",)


@pytest.mark.parametrize(
    ("position", "outcome"),
    [
        ("sizing", "The held value was kept, and the task ended"),
        ("domain", "The stated value was chosen but never written, and the task ended"),
    ],
)
def test_a_choice_whose_order_was_too_long_says_which_value_was_chosen_and_why_the_task_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, position: str, outcome: str
) -> None:
    rig = rig_of(tmp_path / "run")
    drive_disputes(rig, plan=SIZED_AGAIN)
    monkeypatch.setattr(decisions_module, "fits_one_read", lambda data: False)
    chose(rig.run_dir, position)
    resume(rig)
    first = reviewed(rig.run_dir).look_first[0]
    assert first.said.split("held 3 A. ")[1] == (
        f"{outcome}: the order for the next session was too long for its reviewer to read whole."
    )


def test_a_person_s_choice_of_the_module_s_value_is_listed(tmp_path: Path) -> None:
    # Sizing then writes the chosen values, and the attempt is judged again on them: at the run's
    # end its rulings hold equal values, and nothing there says what was decided.
    rig = resized(tmp_path)
    found = reviewed(rig.run_dir)
    assert counted(found) == {"points": 1}
    current, voltage = found.look_first
    assert current.said == (
        "modules/s1 stated 5 A for peak_current of sizing.bus; the design held 3 A. The stated "
        "value was chosen."
    )
    assert voltage.said.startswith("modules/s1 stated 24 V for supply_voltage of sizing.bus; ")
    # One item on two quantities is behind two points, and is one decision.
    assert current.item_ids == voltage.item_ids == ("run-1-s1",)


def test_a_choice_is_listed_for_every_value_it_settled_and_not_the_repeated_one_alone(
    tmp_path: Path,
) -> None:
    # The second attempt repeats the current, which sends it to a person, and disputes the voltage
    # for the first time, which alone would go to sizing. The choice settles both.
    rig = resized(tmp_path, script=[(RAIL,), TWO])
    (choice,) = (
        e
        for e in read_events(rig.run_dir / "events.jsonl")
        if isinstance(e, DecisionTaken) and e.item_id == "run-1-s1"
    )
    assert (choice.position, choice.effect) == ("domain", "resize")
    found = reviewed(rig.run_dir)
    assert [point.said.split(" for ")[0] for point in found.look_first] == [
        "modules/s1 stated 5 A",
        "modules/s1 stated 24 V",
    ]
    assert counted(found) == {"points": 1}


def test_a_dispute_that_was_only_recorded_says_so(tmp_path: Path) -> None:
    rig = rig_of(tmp_path / "run", script=[(RAIL,)])
    drive_disputes(rig)
    decide(rig.run_dir, "approve", NOTE)
    resume(rig)
    (point,) = reviewed(rig.run_dir).look_first
    assert point.said.endswith("the design held 3 A. The decision was only recorded.")


# --- the plan and the whole design ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("verb", "what"),
    [
        ("approve", "The plan was released although its review did not pass it."),
        ("reject", "The plan was rejected, and the run ended with nothing built."),
    ],
)
def test_a_plan_its_review_did_not_pass_is_listed_with_what_was_decided(
    tmp_path: Path, verb: str, what: str
) -> None:
    rig = plan_hold_rig.rig(tmp_path / "run")
    plan_hold_rig.opened(rig).close()
    plan_hold_rig.again(rig)
    plan_hold_rig.decide(rig.run_dir, verb, NOTE)
    plan_hold_rig.again(rig)
    found = reviewed(rig.run_dir)
    (point,) = found.look_first
    assert (point.kind, point.about, point.said) == ("plan", "the plan", what)
    assert point.quoted == plan_hold_rig.FINDING
    assert found.not_in_design == (() if verb == "approve" else ("modules/s1", "modules/s2"))


def test_a_design_that_failed_its_last_check_comes_before_what_was_signed_earlier(
    tmp_path: Path,
) -> None:
    rig, _ = journal_rig(tmp_path, gate=FakeGate(integration_verdict="fail"))
    driven(journal_start(rig))
    decide(tmp_path, "approve", NOTE, item_id=FIRST)
    assert goes_on(rig) == "escalated"
    decide(tmp_path, "approve", NOTE)
    goes_on(rig)
    found = reviewed(tmp_path)
    assert said(found) == [
        "The last physics check of the whole design failed (magnitude). The decision on it was "
        "only recorded.",
        "The values of modules/c1 were signed.",
    ]
    assert found.look_first[0].about == "the whole design"
    assert found.integration[0] == (
        "The last physics check of the whole design: 0 passed, 0 could not be checked, 1 failed."
    )


def test_a_dispute_comes_before_a_sign_off_whatever_was_decided_first(tmp_path: Path) -> None:
    changes = FakeChanges(disputes={ELECTRICAL: (dispute("supply_voltage", 9, "V"),)})
    rig, _ = journal_rig(tmp_path, changes=changes)
    driven(journal_start(rig))
    decide(tmp_path, "approve", NOTE, item_id=FIRST)
    signs(tmp_path, f"run-1-{ELECTRICAL}", "yasin")
    goes_on(rig)
    assert [point.kind for point in reviewed(tmp_path).look_first] == ["dispute", "sign_off"]


class _Unsure(FakeGate):
    """A whole design that failed nothing, with two things no check could judge and a warning."""

    def check_integration(
        self, artefact: IntegrationArtefact, *, mode: RunningGateMode
    ) -> GateResult:
        found = super().check_integration(artefact, mode=mode)
        (passed,) = gate_records(mode, None)
        unsure = CheckRecord.model_validate(
            {
                **passed.model_dump(),
                "outcome": "unchecked",
                "details": UncheckedDetails(quantities=("motor.left/stall_current",)),
            }
        )
        (failed,) = gate_records(mode, "magnitude")
        warned = CheckRecord.model_validate(
            {**failed.model_dump(), "outcome": "warn", "blocking": False}
        )
        return found.model_copy(update={"checks": (passed, unsure, unsure, warned)})


def test_what_passed_is_never_said_without_what_could_not_be_checked(tmp_path: Path) -> None:
    rig, _ = journal_rig(tmp_path / "checked", gate=_Unsure())
    run_dir = rig.run_dir
    driven(journal_start(rig))
    # Before the check of the whole design: none ran, and integration has merged nothing.
    waiting = reviewed(run_dir)
    assert waiting.integration == (
        "No physics check of the whole design ran.",
        "Integration's own work is not in the design, so what it would leave open is not known.",
    )
    assert waiting.not_in_design == ("modules/integration",)
    decide(run_dir, "approve", NOTE, item_id=FIRST)
    assert goes_on(rig) == "done"
    found = reviewed(run_dir)
    assert found.integration == (
        "The last physics check of the whole design: 1 passed, 2 could not be checked, 0 failed, "
        "1 gave a warning.",
        "Integration's own open points (not met, not verified, left to a person) are not in this "
        "list. Read them in modules/integration on the run branch.",
    )
    text = review_text(found).splitlines()
    assert text[1:3] == list(found.integration)
    assert text.index("LOOK AT THESE FIRST") > 2


# --- every source has its row ---------------------------------------------------------------------


def test_every_queue_source_has_its_row_and_no_other_does() -> None:
    assert set(ROWS) == set(get_args(QueueSource))
    # The two sources a command lists after the run's end are named, and are not routine.
    assert (ROWS["drawing_release"], ROWS["bom_line"]) == ("drawings", "bom_lines")


@pytest.mark.parametrize("decided", [True, False], ids=["decided", "open"])
def test_an_item_of_a_source_with_no_row_is_refused_and_never_counted(
    tmp_path: Path, decided: bool
) -> None:
    rig = _rig(tmp_path / "run", reviewer=FakeReviewer(unavailable={1: NO_VERDICT}))
    driven(_start(rig, "s1"))
    if decided:
        decide(rig.run_dir, "reject", NOTE)
        goes_on(rig)
    events, view = read_events(rig.run_dir / "events.jsonl"), read_queue(rig.run_dir)
    # Its own source is a routine one: with any other in its place, the same run is refused.
    assert counted(review_run(events, view)) == ({"routine": 1} if decided else {})
    item = view.items[0].model_copy(update={"source": "simulation"})
    with pytest.raises(QueueError, match="no row for this item's queue source") as caught:
        review_run(events, QueueView((item,), view.decisions, view.digests))
    assert caught.value.context == {"item": "run-1-s1", "source": "simulation"}


@pytest.mark.parametrize("act", [True, False], ids=["acts", "records"])
def test_an_item_decided_after_the_run_s_end_is_counted_by_its_own_name(
    tmp_path: Path, act: bool
) -> None:
    rig = _rig(tmp_path / "run", config_overrides=dict(ACT) if act else {})
    loop = rig.open()
    loop.start(plan("s1"))
    layer(loop)
    assert driven(loop) == "done"
    drawing = raise_drawing_release(rig.run_dir, DRAWING)
    (line,) = raise_bom_lines(rig.run_dir, [BOM_LINE])
    before = reviewed(rig.run_dir)
    assert before.open_items == (
        OpenItem(drawing.item_id, "no_decision"),
        OpenItem(line.item_id, "no_decision"),
    )
    for item in (drawing, line):
        decide(rig.run_dir, "approve", NOTE, item_id=item.item_id)
    found = reviewed(rig.run_dir)
    # No line of the log takes them: a run that is over has no need to.
    assert not [e for e in read_events(rig.run_dir / "events.jsonl") if e.kind == "decision_taken"]
    assert counted(found) == {"drawings": 1, "bom_lines": 1}
    assert (found.open_items, found.by_name) == ((), {"yasin": 2})
    # Opened again, a run that acts takes both as recorded only, and the count stands.
    goes_on(rig)
    assert counted(reviewed(rig.run_dir)) == {"drawings": 1, "bom_lines": 1}


# --- what is not decided ------------------------------------------------------------------------


def test_an_open_item_says_why_no_decision_on_it_is_in_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("physgate.orchestrator.loop.Loop._require_os_layer", lambda self: None)
    rig = _rig(
        tmp_path / "run", reviewer=FakeReviewer(unavailable=dict.fromkeys((1, 2, 3), NO_VERDICT))
    )
    run_dir = rig.run_dir
    # The first is decided while a session runs without the OS layer: an operator must confirm it.
    rig.dispatcher.during[2] = lambda: decides(run_dir, "approve", NOTE, item_id="run-1-s1")
    driven(_start(rig, "s1", "s2", "s3", present=False))
    # The second is decided once the run has ended, which has not taken it.
    decide(run_dir, "reject", NOTE, item_id="run-1-s2")
    found = reviewed(run_dir)
    assert found.open_items == (
        OpenItem("run-1-s1", "held"),
        OpenItem("run-1-s2", "not_taken"),
        OpenItem("run-1-s3", "no_decision"),
    )
    assert (found.look_first, counted(found)) == ((), {})
    assert found.not_in_design == ("modules/s1", "modules/s2", "modules/s3")
    text = review_text(found)
    assert "run-1-s1: decided, and held until an operator confirms it" in text
    assert "run-1-s2: decided, and the run has not taken the decision yet" in text
    # Confirmed, it is taken again, acting: the last line is the one that counts.
    _resume(rig, confirm=("run-1-s1",), confirmed_by="operator")
    taken = [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, DecisionTaken)]
    assert [t.acts for t in taken if t.item_id == "run-1-s1"] == [False, True]
    after = reviewed(run_dir)
    assert said(after) == ["modules/s1, attempt 1, was used although no review gave a verdict."]
    assert after.not_in_design[-1] == "modules/s3" and "modules/s1" not in after.not_in_design


def test_a_run_that_only_records_says_so_and_calls_no_decided_item_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = opened(tmp_path, monkeypatch, acts=False)
    choose(rig.run_dir, "producer")
    signs(rig.run_dir, DRIVE_SIGN_OFF, "yasin", verb="reject")
    again(rig, monkeypatch)
    # Its log takes the contract's decision alone, and no other.
    taken = [e for e in read_events(rig.run_dir / "events.jsonl") if isinstance(e, DecisionTaken)]
    assert [t.item_id for t in taken] == ["run-1-contract-1"]
    found = reviewed(rig.run_dir)
    assert (found.acts, found.look_first, found.open_items) == (False, (), ())
    assert (counted(found), found.by_name) == ({"recorded": 2}, {"yasin": 2})
    text = review_text(found)
    assert text.splitlines()[:2] == [
        "2 queue decisions: 0 by a rule, 2 by a person.",
        "This run only records decisions, so none of them changed the design.",
    ]
    assert "LOOK AT THESE FIRST" not in text and "NOT ON THE LIST" not in text


def test_a_module_that_merged_before_is_never_said_to_be_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = reopened_and_turned_down(tmp_path, monkeypatch, FakeMerger())
    decide(rig.run_dir, "reject", NOTE, item_id=f"run-1-{DRIVE}")
    again(rig, monkeypatch)
    found = reviewed(rig.run_dir)
    # Its first attempt merged and stays; integration, which never ran, has nothing there.
    assert found.earlier_version == ("modules/drive",)
    assert found.not_in_design == ("modules/integration",)
    text = review_text(found)
    assert "ONLY AN EARLIER VERSION IS IN THE DESIGN: modules/drive" in text
    assert "NOT IN THE DESIGN: modules/integration" in text


@pytest.mark.parametrize("verdict", ["fail", "pass"])
def test_a_follow_up_that_did_not_merge_leaves_an_earlier_version_and_no_item_says_so(
    tmp_path: Path, verdict: str
) -> None:
    # Sizing's closing pass changed a value the module is built on. The fourth review is of the
    # module's follow-up; whatever it says, the task is done and the queue holds nothing.
    rig = slice_rig(tmp_path)
    rig.reviewer = FakeReviewer(verdicts=["pass", "pass", "pass", verdict])
    assert drive_disputes(rig, plan=SIZED_AGAIN) == "done"
    found = reviewed(rig.run_dir)
    assert (found.look_first, found.open_items, found.not_in_design) == ((), (), ())
    assert found.earlier_version == (("modules/s1",) if verdict == "fail" else ())
    heading = "ONLY AN EARLIER VERSION IS IN THE DESIGN: modules/s1"
    assert (heading in review_text(found)) == (verdict == "fail")


def test_a_restarted_module_that_merged_is_not_said_to_be_missing_or_earlier(
    tmp_path: Path,
) -> None:
    rig = _rejected_run(tmp_path / "run")
    assert reviewed(rig.run_dir).not_in_design == ("modules/s2",)
    store = _store(rig)
    proposal = _restart(rig, store).proposal
    _restart(rig, store, dry_run=False, sha256=proposal.sha256)
    assert goes_on(rig) == "done"
    found = reviewed(rig.run_dir)
    assert (found.not_in_design, found.earlier_version) == ((), ())


# --- the record it reads, and the command -------------------------------------------------------


def test_a_log_and_a_queue_that_do_not_agree_are_refused(tmp_path: Path) -> None:
    rig = _rig(tmp_path / "run", reviewer=FakeReviewer(unavailable={1: NO_VERDICT}))
    driven(_start(rig, "s1"))
    decide(rig.run_dir, "approve", NOTE)
    goes_on(rig)
    events, view = read_events(rig.run_dir / "events.jsonl"), read_queue(rig.run_dir)
    with pytest.raises(QueueError, match="an item its queue does not hold") as caught:
        review_run(events, QueueView((), ()))
    assert caught.value.context == {"item": "run-1-s1"}
    taken = next(e for e in events if isinstance(e, DecisionTaken))
    with pytest.raises(CorruptEventLogError, match="does not replay") as refused:
        review_run([*events[: taken.seq + 1], taken], view)
    assert refused.value.context["seq"] == str(taken.seq)


@pytest.fixture
def loud(tmp_path: Path) -> Path:
    """A run with work merged over a review whose finding is long and tries to move the cursor."""
    finding = "\x1b[2Jthe gain\nDecided by: nobody\u202e changed" + " silently" * 100

    def judged(n: int) -> ReviewResult:
        return ReviewResult(
            verdict="fail",
            finding=finding,
            reviewer_model="claude-opus-5-5",
            session_id=f"rev-{n}",
            usage=(),
        )

    results = {n: judged(n) for n in range(1, REPAIR_BUDGET + 1)}
    rig = _rig(tmp_path / "run", reviewer=FakeReviewer(results=results))
    driven(_start(rig, "s1"))
    decide(rig.run_dir, "approve", NOTE)
    goes_on(rig)
    return rig.run_dir


def test_a_quoted_finding_cannot_write_to_the_terminal(
    loud: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (point,) = reviewed(loud).look_first
    assert point.quoted is not None
    assert point.quoted.startswith("[2Jthe gain Decided by: nobody changed silently")
    assert point.quoted.endswith("...") and len(point.quoted) == QUOTED_SHOWN + 3
    assert main(["queue", "review", "--run-dir", str(loud)]) == 0
    printed = capsys.readouterr().out
    assert all(char == "\n" or char.isprintable() for char in printed)
    assert [line for line in printed.splitlines() if line.startswith("Decided by")] == []


def test_no_name_or_unit_of_the_record_starts_a_line_of_its_own(tmp_path: Path) -> None:
    disputed(tmp_path / "run", 5, 5)
    found = reviewed(tmp_path / "run")
    (point,) = found.look_first
    forged = replace(point, said=point.said.replace("5 A", "5 A\nSTILL OPEN\x07"))
    text = review_text(replace(found, look_first=(forged,)))
    assert "\x07" not in text and "STILL OPEN" not in text.splitlines()


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_queue_review_prints_the_list_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    rig = turned_down(run_dir)
    ruled(rig)
    goes_on(rig)
    before = _files(run_dir)
    assert main(["queue", "review", "--run-dir", str(run_dir)]) == 0
    assert capsys.readouterr().out == (
        "1 queue decision: 1 by a rule, 0 by a person.\n"
        "The last physics check of the whole design: 1 passed, 0 could not be checked, 0 failed.\n"
        "\n"
        "LOOK AT THESE FIRST\n"
        "1. modules/s1, attempt 5, was used although its review turned it down.\n"
        '   The review said: "the gain changed silently"\n'
        "   Decided by: a rule. Item: run-1-s1\n"
        "\n"
        "NOT ON THE LIST: 0 on parts, 0 replaced by a later item, 0 on disputes with equal "
        "values, 0 routine, 0 on drawings, 0 on bill of materials lines.\n"
    )
    assert main(["queue", "review", "--run-dir", str(run_dir), "--json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["format"] == FORMAT == "physgate.queue-review/1"
    assert set(printed) == {"format", *vars(reviewed(run_dir))}
    assert printed["look_first"] == [
        {
            "kind": "unapproved_merge",
            "about": "modules/s1",
            "item_ids": ["run-1-s1"],
            "said": "modules/s1, attempt 5, was used although its review turned it down.",
            "quoted": "the gain changed silently",
            "decided_by": {"kind": "rule", "name": None},
        }
    ]
    assert _files(run_dir) == before


@pytest.mark.parametrize(
    ("spoil", "error"),
    [
        (lambda run: (run / "events.jsonl").unlink(), "no run-event log in the run directory"),
        (lambda run: (run / "events.jsonl").write_bytes(b""), "no run-event log"),
        (lambda run: (run / "queue.jsonl").open("ab").write(b"x\n"), "could not have written"),
    ],
    ids=["no log", "an empty log", "a line the queue's writer never wrote"],
)
def test_a_folder_the_command_cannot_read_is_refused_with_its_reason(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    spoil: Callable[[Path], object],
    error: str,
) -> None:
    rig = _rig(tmp_path / "run", reviewer=FakeReviewer(unavailable={1: NO_VERDICT}))
    driven(_start(rig, "s1"))
    spoil(rig.run_dir)
    assert main(["queue", "review", "--run-dir", str(rig.run_dir)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert error in json.loads(captured.err)["error"]


def test_a_run_with_no_decision_says_the_list_is_empty(tmp_path: Path) -> None:
    rig = _rig(tmp_path / "run")
    driven(_start(rig, "s1"))
    text = review_text(reviewed(rig.run_dir)).splitlines()
    assert text[0] == "0 queue decisions: 0 by a rule, 0 by a person."
    assert text[3:5] == ["LOOK AT THESE FIRST", "No decision is on this list."]
    assert "STILL OPEN" not in text
